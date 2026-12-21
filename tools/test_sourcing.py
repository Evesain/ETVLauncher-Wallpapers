import argparse
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

import process_requests as requests
import wallpaper_tool as wp


def candidate(i, night=False):
    return dict(id=i, page="source-%s" % i, name="Lake " + chr(65 + i), author=str(i),
                desc="", lat=0.1, lon=0, width=3200, height=1800, hint_night=night,
                brightness=60 if night else 140)


class SourcingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        root = patch.object(wp, "ROOT", self.root)
        root.start()
        self.addCleanup(root.stop)

    def run_auto(self, day, night, dry_run=False):
        with patch.object(wp, "gather", return_value=day + night), \
                patch.object(wp, "download", return_value=(day, night)), \
                patch.object(wp, "add_photos", return_value="A/B/C") as add:
            status, folder = wp.auto(0, 0, "C", self.root, explicit=dict(country="A", region="B", city="C"),
                                     dry_run=dry_run)
        return status, folder, add

    def test_distinct_across_modes_and_capped(self):
        day = [candidate(i) for i in range(10)]
        night = [candidate(i, True) for i in range(9, 19)]
        day[0]["page"] = night[0]["page"]
        status, folder, add = self.run_auto(day, night)
        self.assertEqual((status, folder), ("done", "A/B/C"))
        d, n = add.call_args.args[-2:]
        self.assertEqual((len(d), len(n)), (7, 7))
        self.assertFalse(any(item.startswith("0=") for item in d))
        self.assertIn("11 km from C, B", d[0])

    def test_single_dusk_and_empty(self):
        dusk = candidate(1, True)
        dusk["brightness"] = 98
        status, _, add = self.run_auto([dusk], [])
        self.assertEqual(status, "done")
        self.assertEqual(add.call_args.args[-2], [])
        self.assertEqual(len(add.call_args.args[-1]), 1)
        self.assertEqual(self.run_auto([], [])[0], "none")

    def test_preview_never_writes_pack(self):
        status, _, add = self.run_auto([candidate(1)], [], dry_run=True)
        self.assertEqual(status, "preview")
        add.assert_not_called()

    def test_existing_sources_and_capacity(self):
        os.makedirs(os.path.join(self.root, "A/B/C"))
        with open(os.path.join(self.root, "A/B/C/place.json"), "w") as stream:
            json.dump({"photos": [dict(mode="day", source="source-%s" % i, title="View %s" % i)
                                  for i in range(6)]}, stream)
        _, _, add = self.run_auto([candidate(1), candidate(6), candidate(7)], [])
        self.assertEqual(add.call_args.args[-2], ["6=Lake G|11 km from C, B"])

    def test_closest_covering_place(self):
        with open(os.path.join(self.root, "places.json"), "w") as stream:
            json.dump({"places": [dict(lat=0.2, lon=0), dict(lat=0.01, lon=0)]}, stream)
        self.assertEqual(wp.covered(0, 0)["lat"], 0.01)

    def test_worker_result(self):
        output = 'done: misleading (3 day, 4 night)\nRESULT={"status":"done","folder":"A/B/C (East)"}\n'
        self.assertEqual(requests.parse_result(output), ("done", "A/B/C (East)"))
        for invalid in ("RESULT=done", 'RESULT={"status":"done","folder":"A/../C"}',
                        'RESULT={"status":"preview"}', 'RESULT={"status":"done"}'):
            with self.assertRaises(ValueError):
                requests.parse_result(invalid)

    def test_request_to_review_body(self):
        photo = dict(candidate(1), licence="CC BY 4.0", thumb="unused")
        wp.Image.new("RGB", (64, 36), "white").save(os.path.join(self.root, "1.jpg"))
        args = argparse.Namespace(lat=0, lon=0, place="C", work=self.root, dry_run=False)
        output = io.StringIO()
        with patch.object(wp, "reverse", return_value=("A", "B", "C (East)")), \
                patch.object(wp, "gather", return_value=[photo]), redirect_stdout(output):
            wp.cmd_auto(args)
        status, folder = requests.parse_result(output.getvalue())
        self.assertEqual((status, folder), ("done", "A/B/C (East)"))
        with patch.object(requests, "ROOT", self.root):
            body = requests.pr_body(folder, "0.0,0.0")
        self.assertIn("day/01.jpg", body)
        self.assertIn("CC BY 4.0", body)
        self.assertIn("source-1", body)

    def test_batch_folders_and_body(self):
        output = 'x\nRESULT={"status":"done","folder":"A/B/C","folders":["A/B/C","A/B/D"]}\n'
        self.assertEqual(requests.parse_folders(output), ["A/B/C", "A/B/D"])
        self.assertEqual(requests.parse_folders('RESULT={"status":"none","folder":null,"folders":[]}'), [])
        with self.assertRaises(ValueError):
            requests.parse_folders('RESULT={"status":"done","folders":["A/../C"]}')
        for name in ("C", "D"):
            os.makedirs(os.path.join(self.root, "A", "B", name))
            with open(os.path.join(self.root, "A", "B", name, "place.json"), "w") as stream:
                json.dump({"photos": [dict(file="day/01.jpg", title="T" + name, credit="Photo: X, CC0", source="src-" + name)]}, stream)
        with patch.object(requests, "ROOT", self.root):
            body = requests.pr_body("A/B/C", "0.0,0.0", ["A/B/D"])
        self.assertIn("nearby: D", body)
        self.assertIn("src-C", body)
        self.assertIn("src-D", body)


if __name__ == "__main__":
    unittest.main()
