"""Plan quota-aware allocations for fictional workloads, without operational writes."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")


def shape(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys.split()):
        raise ValueError(f"expected fields {keys}")


def integer(value, low=0):
    if type(value) is not int or not low <= value <= 10**7:
        raise ValueError(f"expected integer between {low} and 10000000")
    return value


def ident(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError(f"bad identifier: {value!r}")
    return value


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"repeated JSON key: {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs)


def parse(data):
    shape(data, "capacity teams workloads baseline")
    capacity = integer(data["capacity"], 1)
    groups, jobs, old = data["teams"], data["workloads"], data["baseline"]
    if not isinstance(groups, dict) or not groups or not isinstance(jobs, dict):
        raise ValueError("teams must be nonempty and workloads must be an object")
    for team, row in groups.items():
        ident(team)
        shape(row, "quota reservation weight max_preemptions max_new_placements")
        quota = integer(row["quota"], 1)
        reservation = integer(row["reservation"])
        integer(row["weight"], 1)
        integer(row["max_preemptions"])
        integer(row["max_new_placements"])
        if reservation > quota:
            raise ValueError(f"reservation exceeds quota for {team}")
    if sum(row["reservation"] for row in groups.values()) > capacity:
        raise ValueError("total reservations exceed capacity")
    for name, row in jobs.items():
        ident(name)
        shape(row, "team priority units")
        if ident(row["team"]) not in groups:
            raise ValueError(f"unknown team for {name}")
        integer(row["priority"])
        integer(row["units"], 1)
    if not isinstance(old, list):
        raise ValueError("baseline must be a workload ID array")
    old = list(map(ident, old))
    if len(set(old)) != len(old) or set(old) - jobs.keys():
        raise ValueError("baseline references unknown or repeated workloads")
    usage = Counter()
    for job in old:
        usage[jobs[job]["team"]] += jobs[job]["units"]
    if sum(usage.values()) > capacity or any(usage[t] > row["quota"] for t, row in groups.items()):
        raise ValueError("baseline exceeds capacity or a quota")
    return capacity, groups, jobs, set(old)


def plan(data):
    capacity, groups, jobs, old = parse(data)
    usage = Counter()
    remaining = capacity
    placed = set()
    trace = []
    for phase in ("reserve", "shared"):
        while remaining:
            eligible = []
            for name, row in jobs.items():
                team, units = row["team"], row["units"]
                ceiling = groups[team]["reservation"] if phase == "reserve" else groups[team]["quota"]
                if name not in placed and units <= remaining and usage[team] + units <= ceiling:
                    eligible.append(name)
            if not eligible:
                break

            def order(name):
                team = jobs[name]["team"]
                return (-jobs[name]["priority"], Fraction(usage[team], groups[team]["weight"]),
                        name not in old, team, name)

            name = min(eligible, key=order)
            row = jobs[name]
            team, units = row["team"], row["units"]
            placed.add(name)
            remaining -= units
            usage[team] += units
            trace.append({"phase": phase, "workload": name, "team": team, "units": units,
                          "remaining": remaining, "team_usage_after": usage[team]})

    changes, breaches = {}, []
    for team, row in sorted(groups.items()):
        preempted = sorted(name for name in old - placed if jobs[name]["team"] == team)
        added = sorted(name for name in placed - old if jobs[name]["team"] == team)
        changes[team] = {"preemptions": preempted, "new_placements": added}
        for field, observed in (("max_preemptions", len(preempted)), ("max_new_placements", len(added))):
            if observed > row[field]:
                breaches.append({"team": team, "bound": field, "limit": row[field], "observed": observed})
    effective = old if breaches else placed
    effective_usage = Counter()
    for name in effective:
        row = jobs[name]
        effective_usage[row["team"]] += row["units"]
    unserved = []
    spare = capacity - sum(effective_usage.values())
    for name in sorted(jobs.keys() - effective):
        team, units = jobs[name]["team"], jobs[name]["units"]
        reason = ("proposal-held" if breaches else "team-quota" if effective_usage[team] + units > groups[team]["quota"]
                  else "pool-capacity" if units > spare else "not-selected")
        unserved.append({"workload": name, "units": units, "reason": reason})
    if remaining < 0 or sum(usage.values()) + remaining != capacity:
        raise RuntimeError("proposal capacity invariant failed")
    if spare < 0 or sum(effective_usage.values()) + spare != capacity or effective & {row["workload"] for row in unserved}:
        raise RuntimeError("effective capacity or workload partition invariant failed")
    if len(effective) + len(unserved) != len(jobs):
        raise RuntimeError("workload accounting invariant failed")
    return {"status": "held-for-review" if breaches else "within-bounds",
            "capacity": capacity, "baseline": sorted(old), "proposed_placements": sorted(placed),
            "modeled_placements": sorted(effective), "unserved": unserved,
            "unused_units": spare, "effective_team_usage": {team: effective_usage[team] for team in sorted(groups)},
            "proposed_changes": changes, "bound_violations": breaches, "trace": trace}


def receipt(data):
    report = plan(data)
    raw = json.dumps({"policy_input": {**data, "baseline": sorted(data["baseline"])}, "report": report}, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return {"policy_version": 1, "digest": sha256(("v1:" + raw).encode()).hexdigest(), "report": report}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fixture")
    p.add_argument("--verify", help="recompute and compare an earlier JSON receipt from the same fixture")
    p.add_argument("--fail-on-review", action="store_true", help="exit 1 on a held proposal")
    args = p.parse_args(argv)
    try:
        result = receipt(read(args.fixture))
        if args.verify:
            prior = read(args.verify)
            # Canonical JSON compares types strictly (Python equality equates True to 1).
            if json.dumps(prior, sort_keys=True) != json.dumps(result, sort_keys=True):
                raise ValueError("receipt does not match deterministic replay")
    except (OSError, ValueError, RuntimeError, RecursionError) as exc:
        print(f"Allocation failed: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(args.fail_on_review and result["report"]["status"] == "held-for-review")


if __name__ == "__main__":
    sys.exit(main())
