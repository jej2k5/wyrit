"""Read-only Overview projection of the records used by Runs."""

from ..worklets import REVIEW_STATES
from .monitoring import active_health, run_period_start, write_denied


def overview(monitor, host, config, *, now, app_servers=()):
    today = run_period_start("today", now)
    hour = run_period_start("hour", now)
    active = active_health(monitor.health.poll(), host.monitor_id)
    inventory = host.inventory()
    write_policy = {cap.id: not denied for cap, denied in host.catalog(None)
                    if cap.classification == "write"}
    servers, attention = [], []
    for server in config.servers:
        row = active.get(server.name)
        record = row["record"] if row else {}
        status = record.get("status", "pending") if server.enabled else "disabled"
        tools = inventory.get(server.name, (None, ()))[1]
        writable = [cap.adapter_metadata["tool_name"] for cap in tools
                    if write_policy.get(cap.id)]
        write_tools = sum(cap.id in write_policy for cap in tools)
        servers.append({
            "name": server.name, "transport": server.transport,
            "target": server.url if server.transport == "http" else server.command,
            "health": status, "deny_writes": server.deny_writes, "writable": writable, "write_tools": write_tools,
            "tools": record.get("capabilities", 0) if server.enabled else 0,
        })
        if status == "down":
            attention.append({"kind": "server", "name": server.name, "refs": [row["ref"]]})

    for server in app_servers:
        row = {"name": server["name"], "source": server["source"],
               "health": server["health"], "tools": server.get("exposed", 0),
               "writable": [tool["name"] for tool in server["tools"] if tool.get("can_write")],
               "write_tools": sum(tool.get("classification") == "write" for tool in server["tools"])}
        if "transport" in server:
            row["transport"] = server["transport"]
        if "last_seen" in server:
            row["last_seen"] = server["last_seen"]
        servers.append(row)
        if server["health"] == "down":
            attention.append({"kind": "server", "name": server["name"], "source": server["source"], "refs": []})

    worklets = [worklet for worklet in host.worklets() if worklet["state"] in REVIEW_STATES]
    attention.extend({"kind": "worklet", "name": worklet["name"], "state": worklet["state"]}
                     for worklet in worklets)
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
        if run["ended_at"] > hour:
            outcomes = {run["outcome"], *(action["outcome"] for action in run["actions"])}
            if "FAILED" in outcomes:
                failure_refs.append(row["ref"])
            if "UNKNOWN" in outcomes:
                unknown_refs.append(row["ref"])
    for kind, refs in (("writes", denial_refs), ("failure", failure_refs), ("unknown", unknown_refs)):
        if refs:
            attention.append({"kind": kind, "refs": refs})

    recent = sorted(reversed(runs), key=lambda row: row["record"]["ended_at"], reverse=True)
    last_runs = []
    for row in recent[:5]:
        run = row["record"]
        last_runs.append({
            "run_id": run.get("run_id"), "ended_at": run["ended_at"], "outcome": run["outcome"],
            "capabilities": [action.get("capability") for action in run["actions"]],
            "duration": max(0, run["ended_at"] - run["started_at"]),
        })
    activity = []
    for row in recent:
        run = row["record"]
        for action in reversed(run["actions"]):
            capability = action.get("capability")
            if not capability:
                continue
            activity.append({"time": run["ended_at"], "tool": capability,
                             "outcome": action["outcome"], "write_blocked": write_denied(action),
                             "classification": action.get("classification")})
            if len(activity) == 12:
                break
        if len(activity) == 12:
            break
    return {
        "activity": activity,
        "epoch": monitor.epoch, "servers": servers, "last_runs": last_runs, "attention": attention,
        "headlines": {
            "connected": sum(server["health"] == "connected" for server in servers),
            "exposed": sum(server["tools"] for server in servers if server["health"] == "connected"),
            "not_used": sum(server["health"] == "not_used" for server in servers),
            "not_running": sum(server["health"] == "not_running" for server in servers),
            "total": len(servers), "runs": count, "success_rate": succeeded / count if count else None,
            "writes_denied": writes, "worklets_waiting": len(worklets),
        },
    }
