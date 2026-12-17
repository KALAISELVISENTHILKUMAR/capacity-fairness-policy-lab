# Capacity Fairness Policy Lab

Model how a fictional shared capacity pool would balance quotas, reserved slices, priorities, weighted fairness, and disruption limits. Inspect a deterministic receipt before considering any policy change. This tool does not schedule, preempt, deploy, or write to any actual workload or service.

## Run

Python 3.10 or later. No dependencies, credentials or network.

```sh
python lab.py workload.json
python lab.py workload.json > demo-receipt.json
python lab.py workload.json --verify demo-receipt.json
python -m unittest -v
```

The sample fills 9 units, keeps allocations within all quotas, and proposes replacing low-priority `tools-old` with `tools-new`. In a copy of the fixture, set `tools.max_preemptions` to 0. The proposal is then held and the modeled placement set stays at the original baseline. `--fail-on-review` returns 1 for that held proposal. Success is 0; malformed inputs or mismatched receipts are 2.

## Policy

1. Read a capacity (whole units), fictional teams with quota/reservation/weight and count bounds, a pool of indivisible workloads, and an already valid baseline. Greater integer priority wins.
2. In the reserve phase, allocations must fit their team's reservation. In the shared phase, unused reservation capacity can be borrowed, but each quota remains a ceiling. A reservation cannot guarantee an oversized workload a slot.
3. Among eligible workloads in each phase, select by priority, then lowest team usage divided by team weight, then baseline membership, then team and workload ID. Fractions compare exactly. This is a policy heuristic, not an optimal knapsack scheduler or strict long-run proportional fairness guarantee.
4. Calculate proposed additions and preemptions. If any team bound is exceeded, reject the whole modeled change and preserve the baseline for review. Account for every requested workload and reconcile pool capacity in the effective result.
5. The receipt binds the normalized fixture and trace to a versioned SHA-256 digest. `--verify` recomputes both report and digest, including ordering. This verifies reproducibility against a supplied fixture, not authenticity or origin.

## Limits

A single abstract resource is modeled. No job duration, topology, affinity, CPU/memory separation, arrival stream, aging, workload execution or live metrics. A blocked proposal does not prove that no alternative would meet the limits. Synthetic fixtures and AI-assisted implementation, verified locally.

## Local admission desk

Run `python3 admission_console.py workload.json` and type a JSON line per pending request. For a command-line demonstration:

```sh
printf '%s\n' '{"workload":"new","team":"tools","priority":9,"units":2}' |
  python3 admission_console.py workload.json
```

The decision comes back before stdin closes. Against this snapshot, new is modeled-admit and displaces science-b relative to the reference recommendation. Requests include a unique workload name, existing team, integer priority, and positive units; responses distinguish admit, wait, and bounded-policy review, with content digests, never actual enforcement. Each request compares one independent candidate against the same fixed snapshot. Two modeled admits are not a guarantee they can both fit; reload the process to change the baseline. This favors a consistent comparison over stateful admission or reservation guarantees. Errors are per line and further requests still work; snapshot limit is 100 workloads/30 teams, request limit is 8192 characters.

## Hosted policy checks

[GitHub Actions run](https://github.com/KALAISELVISENTHILKUMAR/capacity-fairness-policy-lab/actions/runs/49979501827) passed nine tests and a separate CLI check: a valid allocation fills the modeled pool, a zero-preemption limit holds the proposal and preserves its baseline, and deterministic replay rejects a changed receipt. Reproduce with `python3 -B ci_capacity_gate.py`.

The workflow runs on relevant pushes to `main` and can be triggered manually on that branch. It evaluates the repository's fictional workload only. It does not connect to a scheduler or run continuously.
