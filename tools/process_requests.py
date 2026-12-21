#!/usr/bin/env python3
"""Run by the new-places workflow. Reads the places that TVs asked for from the Worker, finds photos for each one, opens a pull
request with the new pack, and tells the Worker what happened. Each job also adds packs for a few towns near the asked place
(BATCH_PER, 3 by default), so one queued place gives several packs. A person reviews and merges the pull request, unless
AUTO_MERGE=1 (the workflow sets it), when the pull request merges itself.

Environment: EVENTS_URL (the Worker's .../events address), SETUP_KEY, GH_TOKEN (the workflow's own token), GH_REPO,
and optionally BATCH_PER and AUTO_MERGE.
The Worker holds no GitHub key: this script pulls the queue (the same way the crash-reports workflow does).
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, "tools", "wallpaper_tool.py")


def run(*cmd, check=True):
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError("%s failed: %s" % (" ".join(cmd[:3]), (r.stderr or r.stdout)[-400:]))
    return r


def worker(base, key, path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                                          # Cloudflare turns away Python's default User-Agent with a 403.
                                          "User-Agent": "ETVLauncher-Wallpapers-workflow/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def pr_body(folder, key, more=()):
    lines = ["A TV asked for photos near cell `%s`. These were picked by the tool, not by a person. **Please check each one before merging:**" % key,
             "", "- it is a view or landmark of the place, not a street, a sign, a building interior or a person",
             "- the day photos look like day and the night photos look like night",
             "- there is no watermark and no text on the picture", "",
             "To remove a photo, delete its file and its entry in `place.json`, then run `python tools/wallpaper_tool.py index`."]
    if more:
        lines += ["", "The same job also added packs for %d town(s) nearby: %s." % (len(more), ", ".join(f.split("/")[-1] for f in more))]
    for f in [folder] + list(more):
        with open(os.path.join(ROOT, f, "place.json"), encoding="utf-8") as stream:
            place = json.load(stream)
        lines += ["", "### %s" % f, "", "| File | Title | Credit | Source |", "|---|---|---|---|"]
        for p in place["photos"]:
            lines.append("| %s | %s | %s | [Commons](%s) |" % (p["file"], p["title"], p["credit"], p["source"]))
    return "\n".join(lines)


def safe_folder(folder):
    return (isinstance(folder, str) and len(folder.split("/")) == 3 and not any(p in ("", ".", "..") for p in folder.split("/"))
            and "\\" not in folder and ":" not in folder)


def parse_result(output):
    # Only the final machine-readable line is authoritative. Titles and logs may contain "done:".
    line = output.rstrip().split("\n")[-1]
    if not line.startswith("RESULT="):
        raise ValueError("Missing wallpaper result")
    result = json.loads(line[len("RESULT="):])
    status, folder = result["status"], result.get("folder")
    if status not in ("done", "none", "covered"):
        raise ValueError("Unexpected wallpaper status")
    if status == "done" and not safe_folder(folder):
        raise ValueError("Invalid wallpaper folder")
    return status, folder


def parse_folders(output):
    """Every folder the job added (the asked place first), from the last line. Empty when none."""
    line = output.rstrip().split("\n")[-1]
    if not line.startswith("RESULT="):
        raise ValueError("Missing wallpaper result")
    folders = json.loads(line[len("RESULT="):]).get("folders") or []
    if not all(safe_folder(f) for f in folders):
        raise ValueError("Invalid wallpaper folder")
    return folders


def main():
    url, key = os.environ.get("EVENTS_URL", ""), os.environ.get("SETUP_KEY", "")
    if not url or not key:
        print("::notice::EVENTS_URL and SETUP_KEY are not set. Nothing to do.")
        return 0
    base = url[:-len("events")] if url.endswith("events") else url
    items = worker(base, key, "wallpapers/pending")["items"]
    if not items:
        print("No new places.")
        return 0
    run("git", "config", "user.name", "github-actions[bot]")
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    per = os.environ.get("BATCH_PER", "3")
    if not per.isdigit() or int(per) > 8:
        per = "3"
    acks = []
    for it in items:
        cell = str(it.get("key", ""))
        if not re.fullmatch(r"-?\d+\.\d,-?\d+\.\d", cell):
            continue
        branch = "place/" + cell.replace(",", "_")
        print("== %s (%s)" % (cell, it.get("place", "")))
        try:
            run("git", "checkout", "-q", "main")
            run("git", "pull", "-q", "--ff-only")
            if run("git", "ls-remote", "--exit-code", "--heads", "origin", branch, check=False).returncode == 0:
                print("a branch for this cell exists already")
                acks.append({"key": cell, "status": "done"})
                continue
            run("git", "checkout", "-q", "-B", branch)
            work = tempfile.mkdtemp(prefix="wp-")
            out = run(sys.executable, TOOL, "batch", "--lat", str(it["lat"]), "--lon", str(it["lon"]),
                      "--place", str(it.get("place", "")), "--per", per, "--work", work).stdout
            print(out[-1200:])
            status, folder = parse_result(out)
            folders = parse_folders(out)
            if folders:
                folder, more = folders[0], folders[1:]
                title = "Add photos for %s" % folder.split("/")[-1] + (" and %d nearby town%s" % (len(more), "" if len(more) == 1 else "s") if more else "")
                body = os.path.join(work, "body.md")
                with open(body, "w", encoding="utf-8") as stream:
                    stream.write(pr_body(folder, cell, more))
                run("git", "add", "-A")
                run("git", "commit", "-q", "-m", title)
                run("git", "push", "-q", "-u", "origin", branch)
                try:
                    run("gh", "pr", "create", "--title", title, "--body-file", body, "--base", "main", "--head", branch)
                except RuntimeError:
                    # No pull request means no review: take the branch away again, so the next run tries the whole place again.
                    run("git", "push", "-q", "origin", "--delete", branch, check=False)
                    raise
                if os.environ.get("AUTO_MERGE") == "1":
                    merged = False
                    for attempt in range(1, 6):
                        if run("gh", "pr", "merge", branch, "--squash", "--delete-branch", check=False).returncode == 0:
                            merged = True
                            break
                        time.sleep(attempt * 10)
                    if not merged:
                        print("::warning::%s: the pull request is open but did not merge. Merge it by hand." % branch)
                acks.append({"key": cell, "status": "done"})
            elif status == "covered":
                acks.append({"key": cell, "status": "done"})
            else:
                acks.append({"key": cell, "status": "none"})
        except Exception as e:  # leave it queued; the next run tries again
            print("::warning::%s: %s" % (cell, e))
        finally:
            run("git", "checkout", "-q", "-f", "main", check=False)
            run("git", "clean", "-fdq", check=False)
    if acks:
        print(worker(base, key, "wallpapers/ack", {"items": acks}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
