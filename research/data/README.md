# Breakaway research data

Each study writes to its own folder here, such as `research/data/continuation/`.
Keep scripts, protocols and reports in `research/<study>/`. Run scripts from
the study directory as described in the [handoff](../RESUME.md). Reruns can
overwrite the saved results.

Git tracks summary tables, model JSON and selected evidence files. Keep
large intermediate files local. These include pickle and NumPy caches,
structural compressed exports, history/reclaim_events.csv (reclaim.py)
and pressure/test_events.csv.gz (assess.py). Put handoff ZIPs in `archives/`.

The shared market store stays in `bt_trace/breakaway/audit_store.db`.
The history writer keeps its logs and lock in `research/history/`.
