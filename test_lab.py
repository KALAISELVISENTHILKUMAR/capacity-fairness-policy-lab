from collections import Counter
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from lab import receipt

ROOT = Path(__file__).resolve().parent


def cli(path="workload.json", *args):
    return subprocess.run([sys.executable, "lab.py", str(path), *args], cwd=ROOT,
                          capture_output=True, text=True, timeout=5)


def payload():
    return json.loads((ROOT / "workload.json").read_text(encoding="utf-8"))


class LabTests(unittest.TestCase):
    def test_demo(self):
        result = cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)["report"]
        self.assertEqual(report["status"], "within-bounds")
        self.assertEqual(report["unused_units"], 0)
        self.assertEqual(report["proposed_changes"]["tools"],
                         {"preemptions": ["tools-old"], "new_placements": ["tools-new"]})
        self.assertEqual([row["workload"] for row in report["trace"][:3]],
                         ["tools-new", "science-a", "ux-b"])

    def test_held_proposal_keeps_baseline(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "limit.json"
            data = payload()
            data["teams"]["tools"]["max_preemptions"] = 0
            path.write_text(json.dumps(data), encoding="utf-8")
            result = cli(path, "--fail-on-review")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)["report"]
        self.assertEqual(report["modeled_placements"], ["tools-old"])
        self.assertEqual(report["unused_units"], 6)
        self.assertEqual(report["bound_violations"],
                         [{"team": "tools", "bound": "max_preemptions", "limit": 0, "observed": 1}])
        self.assertTrue(all(row["reason"] == "proposal-held" for row in report["unserved"]))

    def test_new_placements_bound(self):
        data = payload()
        data["teams"]["science"]["max_new_placements"] = 1
        report = receipt(data)["report"]
        self.assertEqual(report["status"], "held-for-review")
        self.assertEqual(report["bound_violations"][0]["bound"], "max_new_placements")

    def test_replay_and_detect_tampered_receipt(self):
        with TemporaryDirectory() as tmp:
            prior = Path(tmp) / "prior.json"
            report = json.loads(cli().stdout)
            prior.write_text(json.dumps(report), encoding="utf-8")
            self.assertEqual(cli("workload.json", "--verify", prior).returncode, 0)
            report["report"]["unused_units"] += 1
            prior.write_text(json.dumps(report), encoding="utf-8")
            result = cli("workload.json", "--verify", prior)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("does not match", result.stderr)

    def test_order_independent(self):
        data = payload()
        data["baseline"].append("science-a")
        permuted = deepcopy(data)
        permuted["baseline"].reverse()
        for key in ("teams", "workloads"):
            permuted[key] = dict(reversed(list(permuted[key].items())))
        self.assertEqual(receipt(data), receipt(permuted))

    def test_weighted_fairness_after_equal_priority(self):
        data = payload()
        for row in data["teams"].values():
            row["reservation"] = 0
        for row in data["workloads"].values():
            row.update(priority=1, units=1)
        data["baseline"] = []
        trace = receipt(data)["report"]["trace"]
        self.assertEqual([r["team"] for r in trace], ["science", "tools", "ux", "science", "tools", "ux"])

    def test_rejects_overbooked_reservations(self):
        data = payload()
        for row in data["teams"].values():
            row["reservation"] = row["quota"]
        with self.assertRaisesRegex(ValueError, "total reservations"):
            receipt(data)

    def test_exhaustive_small_capacity_and_partition(self):
        for weights in product((1, 2, 3), repeat=2):
            for priority in product((0, 1), repeat=3):
                for capacity in range(1, 5):
                    data = {"capacity": capacity, "teams": {}, "workloads": {}, "baseline": []}
                    for team, weight in zip("ab", weights):
                        data["teams"][team] = {"quota": 2, "reservation": 0, "weight": weight,
                                               "max_preemptions": 0, "max_new_placements": 3}
                    for job, team, units, rank in zip("xyz", "aab", (2, 1, 1), priority):
                        data["workloads"][job] = {"team": team, "priority": rank, "units": units}
                    report = receipt(data)["report"]
                    allocated = set(report["modeled_placements"])
                    absent = {row["workload"] for row in report["unserved"]}
                    used = Counter()
                    for name in allocated:
                        row = data["workloads"][name]
                        used[row["team"]] += row["units"]
                    self.assertEqual(allocated | absent, set(data["workloads"]))
                    self.assertEqual(allocated & absent, set())
                    self.assertEqual(sum(used.values()) + report["unused_units"], capacity)
                    self.assertTrue(all(n <= 2 for n in used.values()))


if __name__ == "__main__":
    unittest.main()
