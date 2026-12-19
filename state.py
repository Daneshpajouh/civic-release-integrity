"""Transactional local replay state for the fictional event stream."""
import argparse
import json
import sqlite3
from release import canonical, read_events, write_release

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (event_id TEXT PRIMARY KEY, body BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS revisions (
    record_id TEXT NOT NULL, revision INTEGER NOT NULL, body BLOB NOT NULL,
    PRIMARY KEY (record_id, revision)
);
CREATE TABLE IF NOT EXISTS heads (
    record_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, body BLOB NOT NULL
);
"""

def apply_batch(db, events):
    with db:
        for event in events:
            eid, rid, rev = (event[k] for k in ("event_id","record_id","revision"))
            body = canonical(event)
            cursor = db.execute("INSERT OR IGNORE INTO events VALUES (?,?)", (eid, body))
            if cursor.rowcount == 0:
                if db.execute("SELECT body FROM events WHERE event_id=?", (eid,)).fetchone()[0] != body:
                    raise ValueError(f"conflicting reuse of event ID: {eid}")
                continue
            payload = canonical({k:v for k,v in event.items() if k != "event_id"})
            cursor = db.execute("INSERT OR IGNORE INTO revisions VALUES (?,?,?)", (rid, rev, payload))
            if cursor.rowcount == 0:
                if db.execute("SELECT body FROM revisions WHERE record_id=? AND revision=?", (rid,rev)).fetchone()[0] != payload:
                    raise ValueError(f"ambiguous revision: {rid} v{rev}")
            db.execute(
                "INSERT INTO heads VALUES (?,?,?) ON CONFLICT(record_id) DO UPDATE "
                "SET revision=excluded.revision, body=excluded.body WHERE excluded.revision > heads.revision",
                (rid,rev,payload),
            )

def publish(db, output):
    write_release(output, (json.loads(r[0]) for r in db.execute("SELECT body FROM heads")))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database",required=True)
    p.add_argument("--batch",required=True,action="append")
    p.add_argument("--out",required=True)
    a=p.parse_args()
    try:
        with sqlite3.connect(a.database) as db:
            db.executescript(SCHEMA)
            for batch in a.batch:
                apply_batch(db,read_events(batch))
            publish(db,a.out)
    except (ValueError,OSError,sqlite3.Error) as e:
        p.exit(1,f"incremental release rejected: {e}\n")

if __name__=="__main__":
    main()
