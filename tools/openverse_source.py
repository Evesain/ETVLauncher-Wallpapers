#!/usr/bin/env python3
"""Finds extra photo candidates for thin packs on Openverse (Flickr, the NPS and other open sources).

Only CC0, public domain, CC BY and CC BY-SA photos are taken, the same licences as the Commons sourcing. This writes the candidates and
a contact sheet into a work folder for a person to look at. Nothing is added to a pack until `add` is run on the ids that were chosen.

    python tools/openverse_source.py find  --work ../ov-work --pack "United States/Texas/Midland" --query "Midland Texas skyline" ...
    python tools/openverse_source.py add   --work ../ov-work --pack "United States/Texas/Midland" --day 3=Title|Subtitle --night 9=Title|Subtitle
"""
import argparse
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageStat

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from people import has_people

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://api.openverse.org/v1/images/"
LICENCES = "cc0,pdm,by,by-sa"
UA = {"User-Agent": "ETVLauncher-Wallpapers/1.0 (photo sourcing; open licences only)"}
WIDTH = 1920
MIN_WIDTH = 1900     # Flickr serves 2048 px at most without a key, so this is the sharpest we can ask for
MIN_RATIO, MAX_RATIO = 1.45, 2.4
NAMES = {"cc0": "CC0", "pdm": "Public domain", "by": "CC BY", "by-sa": "CC BY-SA"}


def get(url, timeout=20, budget=None):
    """The bytes at `url`, or None. A 429 or a missing file is not retried. The reason for a failure goes into `budget`."""
    why = "no reply"
    host = urllib.parse.urlsplit(url).netloc
    if budget is not None and host in budget["limited"]:
        budget["why"] = "%s rate limit" % host
        return None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            why = "HTTP %d from %s" % (e.code, host)
            if e.code == 429 and budget is not None:
                budget["limited"].add(host)
            if e.code < 500:
                break
        except Exception as e:
            why = "%s from %s" % (type(e).__name__, host)
        if attempt == 0:
            time.sleep(3)
    if budget is not None:
        budget["why"] = why
    return None


def blocked():
    path = os.path.join(ROOT, "tools", "blocklist.txt")
    return set(x.strip() for x in open(path, encoding="utf-8") if x.strip()) if os.path.exists(path) else set()


def used():
    out = set()
    for dirpath, _, files in os.walk(ROOT):
        if "place.json" in files:
            for p in json.load(open(os.path.join(dirpath, "place.json"), encoding="utf-8")).get("photos", []):
                out.add(p.get("source", ""))
    return out


def big(url):
    """Flickr's public size suffixes: _k is 2048 px, _h 1600 px, _b 1024 px."""
    m = re.match(r"(https://live\.staticflickr\.com/.+?_[0-9a-f]+)(_[a-z])?\.jpg$", url)
    return [m.group(1) + "_k.jpg", m.group(1) + "_h.jpg", url] if m else [url]


class Limited(Exception):
    """Openverse allows 10 anonymous searches a day (a page of results counts as one)."""


def search(query, pages=1):
    out = []
    for page in range(1, pages + 1):
        q = urllib.parse.urlencode({"q": query, "license": LICENCES, "page_size": 20, "page": page, "mature": "false"})
        try:
            data = urllib.request.urlopen(urllib.request.Request(API + "?" + q, headers=UA), timeout=40).read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise Limited("Openverse search limit reached, retry after %s s" % e.headers.get("retry-after", "?"))
            print("SEARCH FAILED: HTTP %d for %r" % (e.code, query), flush=True)
            break
        except Exception as e:
            print("SEARCH FAILED: %s for %r" % (type(e).__name__, query), flush=True)
            break
        out += json.loads(data).get("results", [])
    return out


def find(a):
    os.makedirs(a.work, exist_ok=True)
    skip = blocked() | used()
    seen, cands = set(), []
    budget = {"limited": set(), "why": ""}
    failed = unsuitable = 0

    def save():
        with open(os.path.join(a.work, "candidates.json"), "w", encoding="utf-8") as f:
            json.dump(cands, f, indent=1, ensure_ascii=False)

    save()
    for query in a.query:
        try:
            results = search(query)
        except Limited as e:
            print("STOPPED:", e)
            break
        print("%d result(s) for %r" % (len(results), query), flush=True)
        for r in results:
            page = r.get("foreign_landing_url") or ""
            if not page or page in skip or r["id"] in seen or r.get("license") not in NAMES:
                continue
            seen.add(r["id"])
            data = None
            for url in big(r["url"]):
                data = get(url, budget=budget)
                if data:
                    break
            if not data:
                failed += 1
                print("download failed (%s): %s" % (budget["why"], (r.get("title") or "")[:50]), flush=True)
                continue
            try:
                im = Image.open(io.BytesIO(data)).convert("RGB")
            except Exception:
                failed += 1
                print("not an image:", (r.get("title") or "")[:50], flush=True)
                continue
            w, h = im.size
            if w < MIN_WIDTH or not MIN_RATIO <= w / h <= MAX_RATIO:
                unsuitable += 1
                continue
            if has_people(im):
                print("skip (people):", (r.get("title") or "")[:50], flush=True)
                continue
            if w > WIDTH:
                im = im.resize((WIDTH, round(h * WIDTH / w)), Image.LANCZOS)
            n = len(cands) + 1
            im.save(os.path.join(a.work, "%d.jpg" % n), quality=84)
            small = im.resize((64, 36)).convert("L")
            ver = r.get("license_version") or ""
            cands.append({"id": n, "title": r.get("title") or "", "page": page, "creator": r.get("creator") or "unknown",
                          "licence": NAMES[r["license"]] + ((" " + ver) if ver and r["license"] in ("by", "by-sa") else ""),
                          "brightness": round(ImageStat.Stat(small).mean[0]), "width": w, "query": query,
                          "provider": r.get("provider")})
            save()
            print(n, cands[-1]["brightness"], r.get("provider"), cands[-1]["title"][:50], flush=True)
    W, H, C = 480, 270, 4
    for s in range(0, len(cands), 16):
        chunk = cands[s:s + 16]
        sheet = Image.new("RGB", (W * C, H * ((len(chunk) + C - 1) // C)), (15, 15, 15))
        for i, c in enumerate(chunk):
            im = Image.open(os.path.join(a.work, "%d.jpg" % c["id"])).resize((W, H))
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, W, 14), fill=(0, 0, 0))
            d.text((3, 2), "%d b%d %s" % (c["id"], c["brightness"], c["title"][:44]), fill=(255, 255, 0))
            sheet.paste(im, ((i % C) * W, (i // C) * H))
        sheet.save(os.path.join(a.work, "sheet%02d.jpg" % (s // 16)), quality=72)
    print("%d candidates, %d too small or the wrong shape, %d download(s) failed" % (len(cands), unsuitable, failed))


def add(a):
    pj = os.path.join(ROOT, a.pack, "place.json")
    place = json.load(open(pj, encoding="utf-8"))
    cands = {c["id"]: c for c in json.load(open(os.path.join(a.work, "candidates.json"), encoding="utf-8"))}
    for mode, spec in (("day", a.day), ("night", a.night)):
        os.makedirs(os.path.join(ROOT, a.pack, mode), exist_ok=True)
        for item in spec or []:
            cid, _, rest = item.partition("=")
            title, _, sub = rest.partition("|")
            c = cands[int(cid)]
            n = 1 + sum(1 for p in place["photos"] if p["mode"] == mode)
            name = "%s/%02d.jpg" % (mode, n)
            Image.open(os.path.join(a.work, "%d.jpg" % c["id"])).convert("RGB").save(
                os.path.join(ROOT, a.pack, name), quality=82, optimize=True, progressive=True)
            place["photos"].append({"mode": mode, "file": name, "title": title or c["title"],
                                    "subtitle": sub or place["city"] + ", " + place["region"],
                                    "credit": "Photo: %s, %s" % (c["creator"], c["licence"]), "source": c["page"]})
            print("added", a.pack, name, title or c["title"])
    json.dump(place, open(pj, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("--work", required=True)
    f.add_argument("--pack")
    f.add_argument("--query", action="append", required=True)
    d = sub.add_parser("add")
    d.add_argument("--work", required=True)
    d.add_argument("--pack", required=True)
    d.add_argument("--day", action="append")
    d.add_argument("--night", action="append")
    a = p.parse_args()
    find(a) if a.cmd == "find" else add(a)


if __name__ == "__main__":
    sys.exit(main())
