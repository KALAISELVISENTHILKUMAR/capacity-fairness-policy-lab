"""Verify trusted repository fixtures; no live scheduler or external input."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent


def run(fixture, *options, expected=0):
    result = subprocess.run(
        [sys.executable, "-B", str(ROOT / "lab.py"), str(fixture), *map(str, options)],
        cwd=ROOT, capture_output=True, text=True, timeout=10,
    )
    if result.returncode != expected:
        raise RuntimeError(f"Expected exit {expected}, got {result.returncode}: {result.stderr}")
    return result


def require(condition, description):
    if not condition:
        raise RuntimeError(description)


def main():
    fixture = ROOT / "workload.json"
    notes = []
    with TemporaryDirectory() as temporary:
        directory = Path(temporary)
        accepted = json.loads(run(fixture, "--fail-on-review").stdout)
        require(accepted["report"]["status"] == "within-bounds", "Allowed proposal did not pass")
        require(accepted["report"]["unused_units"] == 0, "Fixture capacity was not reconciled")
        notes.append("Allowed proposal passed and reconciled the full pool.")
        unchanged = directory / "receipt.json"
        unchanged.write_text(json.dumps(accepted), encoding="utf-8")
        run(fixture, "--verify", unchanged)
        altered = deepcopy(accepted)
        altered["report"]["unused_units"] = 1
        unchanged.write_text(json.dumps(altered), encoding="utf-8")
        rejected = run(fixture, "--verify", unchanged, expected=2)
        require("does not match deterministic replay" in rejected.stderr, "Unexpected receipt error")
        notes.append("Original receipt verified; changing one value was rejected.")
        config = json.loads(fixture.read_text(encoding="utf-8"))
        config["teams"]["tools"]["max_preemptions"] = 0
        path = directory / "held.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        held = json.loads(run(path, "--fail-on-review", expected=1).stdout)["report"]
        require(held["status"] == "held-for-review", "Disruption limit did not hold the plan")
        require(held["modeled_placements"] == sorted(config["baseline"]), "Baseline was not preserved")
        notes.append("Zero-preemption policy held the proposal and preserved the baseline.")
    output = "# Capacity fairness fixture checks\n\n" + "\n".join("- " + note for note in notes)
    print(output)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as target:
            target.write(output + "\n")


if __name__ == "__main__":
    main()
