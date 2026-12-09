"""Read-only admission what-if console for a bounded local policy snapshot."""
from copy import deepcopy
import argparse
import json
import sys
from lab import ident, pairs, read, receipt, shape


def admission(snapshot, reference, raw):
    shape(raw, "workload team priority units")
    name, team = ident(raw["workload"]), ident(raw["team"])
    if name in snapshot["workloads"]:
        raise ValueError("workload already exists in snapshot")
    model = deepcopy(snapshot)
    model["workloads"][name] = {key: raw[key] for key in ("team", "priority", "units")}
    result = receipt(model)
    plan = result["report"]
    old, new = set(reference["report"]["modeled_placements"]), set(plan["modeled_placements"])
    verdict = ("review" if plan["status"] == "held-for-review" else
               "modeled-admit" if name in new else "modeled-wait")
    return {"workload": name, "team": team, "verdict": verdict, "displaced_vs_reference": sorted(old-new),
            "added_vs_reference": sorted(new-old), "bound_violations": plan["bound_violations"],
            "receipt": result["digest"], "reference_receipt": reference["digest"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot")
    args = parser.parse_args()
    try:
        doc = read(args.snapshot)
        reference = receipt(doc)
        if len(doc["workloads"]) > 100 or len(doc["teams"]) > 30:
            raise ValueError("console supports at most 100 workloads and 30 teams")
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.exit(2, f"Invalid snapshot: {exc}\n")
    while True:
        line = sys.stdin.readline(8193)
        if not line:
            return 0
        try:
            if len(line) > 8192:
                while line and not line.endswith("\n"):
                    line = sys.stdin.readline(8193)
                raise ValueError("request exceeds 8192 characters")
            result = admission(doc, reference, json.loads(line, object_pairs_hook=pairs))
        except (ValueError, TypeError, RuntimeError, RecursionError) as exc:
            result = {"error": str(exc)}
        print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == "__main__":
    sys.exit(main())
