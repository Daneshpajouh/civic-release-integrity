"""Deterministic release publisher for synthetic municipal service events."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import tempfile

DISTRICTS = frozenset(("north", "south", "east", "west"))
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,95}\Z")

def canonical(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()

def atomic_write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(canonical(value))
            f.flush()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result

def read_events(path):
    with open(path, encoding="utf-8") as f:
        return list(parse_events(f))

def parse_events(lines):
    for i, line in enumerate(lines, 1):
        try:
            e = json.loads(line, object_pairs_hook=unique_object)
            if not isinstance(e, dict):
                raise ValueError("expected JSON object")
            op = e.get("op")
            common = {"event_id", "record_id", "revision", "op"}
            fields = common | ({"district", "minutes"} if op == "upsert" else set())
            if op not in ("upsert", "delete") or set(e) != fields:
                raise ValueError("invalid operation or fields")
            if any(not isinstance(e[k], str) or not ID.fullmatch(e[k])
                   for k in ("record_id", "event_id")):
                raise ValueError("invalid identifier")
            if type(e["revision"]) is not int or not 1 <= e["revision"] <= 2**31 - 1:
                raise ValueError("invalid revision")
            if op == "upsert" and (not isinstance(e["district"], str)
                                   or e["district"] not in DISTRICTS
                                   or type(e["minutes"]) is not int
                                   or not 0 <= e["minutes"] <= 10080):
                raise ValueError("invalid district or duration")
            yield e
        except (ValueError, TypeError) as exc:
            raise ValueError(f"line {i}: {exc}") from exc

def event_index(events):
    seen, versions, heads = {}, {}, {}
    for e in events:
        eid, rid, revision = e["event_id"], e["record_id"], e["revision"]
        if eid in seen:
            if seen[eid] != e:
                raise ValueError(f"conflicting reuse of event ID: {eid}")
            continue
        payload = {k: v for k, v in e.items() if k != "event_id"}
        key = (rid, revision)
        if key in versions and versions[key] != payload:
            raise ValueError(f"ambiguous revision: {rid} v{revision}")
        seen[eid], versions[key] = e, payload
        if rid not in heads or revision > heads[rid]["revision"]:
            heads[rid] = payload
    return heads

def release_data(records):
    live = []
    counts, durations = Counter(), Counter()
    for r in records:
        if r.get("op") == "delete":
            continue
        project = {k: r[k] for k in ("record_id","revision","district","minutes")}
        live.append(project)
        counts[r["district"]] += 1
        durations[r["district"]] += r["minutes"]
    return {
        "schema_version": 1,
        "records": sorted(live, key=lambda row: row["record_id"]),
        "districts": [{"district": d, "count": counts[d], "minutes": durations[d]}
                      for d in sorted(counts)],
    }

def write_release(path, records):
    atomic_write(path, release_data(records))

def build(events, dest):
    write_release(dest, event_index(read_events(events)).values())

def verify(events, existing):
    with open(events, encoding="utf-8") as f:
        items = list(parse_events(f))
    # Deliberately separate reference path: group, validate all aliases, then choose winners.
    unique = {}
    for e in items:
        unique.setdefault(e["event_id"], set()).add(canonical(e))
    if any(len(v) != 1 for v in unique.values()):
        raise ValueError("reference: conflicting event identifiers")
    by_record = {}
    for e in items:
        payload = {k: v for k, v in e.items() if k != "event_id"}
        by_record.setdefault(e["record_id"], {}).setdefault(e["revision"], set()).add(canonical(payload))
    out = []
    for revisions in by_record.values():
        if any(len(v) != 1 for v in revisions.values()):
            raise ValueError("reference: conflicting revisions")
        out.append(json.loads(next(iter(revisions[max(revisions)]))))
    expected = canonical(release_data(out))
    if Path(existing).read_bytes() != expected:
        raise ValueError("release mismatch against independent full replay")
    print(f"PASS independent full replay ({len(out)} record heads; byte-identical)")

def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    make = sub.add_parser("build")
    make.add_argument("--events", required=True); make.add_argument("--out", required=True)
    check = sub.add_parser("verify")
    check.add_argument("--events", required=True); check.add_argument("--release", required=True)
    a = cli.parse_args()
    try:
        if a.action == "build":
            build(a.events, a.out)
        else:
            verify(a.events, a.release)
    except (ValueError, OSError) as exc:
        cli.exit(1, f"release rejected: {exc}\n")

if __name__ == "__main__":
    main()
