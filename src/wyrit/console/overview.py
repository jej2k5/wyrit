"""Read-only Overview projection of the records used by Runs."""

from datetime import datetime

from ..recipes import REVIEW_STATES
from .monitoring import WINDOWS, active_health, write_denied


def overview(monitor, host, config, *, now):
    today = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    active = active_health(monitor.health.poll(), host.monitor_id)
    servers, attention = [], []
    for server in config.servers:
        row = active.get(server.name)
        record = row["record"] if row else {}
        status = record.get("status", "pending") if server.enabled else "disabled"
        servers.append({
            "name": server.name, "transport": server.transport,
            "target": server.url if server.transport == "http" else server.command,
            "health": status, "tools": record.get("capabilities", 0) if server.enabled else 0,
        })
        if status == "down":
            attention.append({"kind": "server", "name": server.name, "refs": [row["ref"]]})

    recipes = [recipe for recipe in host.recipes() if recipe["state"] in REVIEW_STATES]
    attention.extend({"kind": "recipe", "name": recipe["name"], "state": recipe["state"]}
                     for recipe in recipes)
    runs = [row for row in monitor.runs.poll() if row["record"]["ended_at"] <= now]
    count = succeeded = writes = 0
    denial_refs, failure_refs, unknown_refs = [], [], []
    for row in runs:
        run = row["record"]
        denials = sum(write_denied(action) for action in run["actions"])
        if run["ended_at"] >= today:
            count += 1
            succeeded += run["outcome"] == "SUCCESS"
            writes += denials
            if denials:
                denial_refs.append(row["ref"])
        if run["ended_at"] > now - WINDOWS["hour"]:
            outcomes = {run["outcome"], *(action["outcome"] for action in run["actions"])}
            if "FAILED" in outcomes:
                failure_refs.append(row["ref"])
            if "UNKNOWN" in outcomes:
                unknown_refs.append(row["ref"])
    for kind, refs in (("writes", denial_refs), ("failure", failure_refs), ("unknown", unknown_refs)):
        if refs:
            attention.append({"kind": kind, "refs": refs})

    last_runs = []
    for row in sorted(reversed(runs), key=lambda row: row["record"]["ended_at"], reverse=True)[:5]:
        run = row["record"]
        last_runs.append({
            "ended_at": run["ended_at"], "outcome": run["outcome"],
            "capabilities": [action.get("capability") for action in run["actions"]],
            "duration": max(0, run["ended_at"] - run["started_at"]),
        })
    return {
        "epoch": monitor.epoch, "servers": servers, "last_runs": last_runs, "attention": attention,
        "headlines": {
            "connected": sum(server["health"] == "connected" for server in servers),
            "total": len(servers), "runs": count, "success_rate": succeeded / count if count else None,
            "writes_denied": writes, "recipes_waiting": len(recipes),
        },
    }
