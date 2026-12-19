import json
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from release import atomic_write, build, canonical, event_index, parse_events, read_events, release_data, verify
from state import SCHEMA, apply_batch, publish

FIXTURE=Path(__file__).resolve().parents[1]/"data"/"events.jsonl"

class ReplayTest(unittest.TestCase):
    def setUp(self):
        self.events=read_events(FIXTURE)
        self.expected=canonical(release_data(event_index(self.events).values()))
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out=Path(self.tmp.name)/"release.json"

    def db(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(SCHEMA)
        return db

    def test_full_replay(self):
        build(FIXTURE,self.out)
        verify(FIXTURE,self.out)
        self.assertEqual(json.loads(self.out.read_bytes())["districts"],
                         [{"count":2,"district":"east","minutes":57},
                          {"count":1,"district":"south","minutes":0}])

    def test_repeated_reorders_and_batch_sizes(self):
        for seed in range(40):
            with self.subTest(seed=seed):
                rng=random.Random(seed)
                events=self.events[:]
                rng.shuffle(events)
                db=self.db()
                stride=1+seed%6
                for i in range(0,len(events),stride):
                    apply_batch(db,events[i:i+stride])
                apply_batch(db,events)
                publish(db,self.out)
                self.assertEqual(self.out.read_bytes(),self.expected)

    def test_late_update_cannot_resurrect_delete(self):
        db=self.db()
        delete=next(e for e in self.events if e["event_id"]=="e5")
        update=next(e for e in self.events if e["event_id"]=="e2")
        apply_batch(db,[delete, update])
        publish(db,self.out)
        self.assertEqual(json.loads(self.out.read_bytes())["records"],[])

    def test_duplicate_event_rolls_back_entire_batch(self):
        db=self.db()
        apply_batch(db,self.events)
        a=dict(self.events[0],event_id="new",record_id="new")
        b=dict(self.events[0],minutes=300)
        with self.assertRaisesRegex(ValueError,"event ID"):
            apply_batch(db,[a,b])
        self.assertEqual(db.execute("SELECT count(*) FROM events WHERE event_id='new'").fetchone()[0],0)
        publish(db,self.out)
        self.assertEqual(self.out.read_bytes(),self.expected)

    def test_same_revision_conflict_in_old_history(self):
        e=dict(self.events[0],event_id="alias",minutes=25)
        newest=dict(self.events[0],event_id="newer",revision=100,minutes=450)
        with self.assertRaisesRegex(ValueError,"ambiguous revision"):
            event_index([newest,*self.events,e])
        db=self.db()
        with self.assertRaisesRegex(ValueError,"ambiguous revision"):
            apply_batch(db,[newest,*self.events,e])
        self.assertEqual(db.execute("SELECT count(*) FROM heads").fetchone()[0],0)

    def test_reopen_database_then_reject_cross_batch_conflict(self):
        path = Path(self.tmp.name) / "persistent.db"
        original = dict(event_id="up", record_id="target", revision=1,
                        op="upsert", district="north", minutes=12)
        deleted = dict(event_id="del", record_id="target", revision=3, op="delete")
        with sqlite3.connect(path) as first:
            first.executescript(SCHEMA)
            apply_batch(first, [original, deleted])
        first.close()
        with sqlite3.connect(path) as second:
            self.addCleanup(second.close)
            stale = dict(original, event_id="stale", revision=2)
            apply_batch(second, [stale])
            valid = dict(original, event_id="other", record_id="other")
            conflict = dict(original, event_id="conflict", revision=3)
            with self.assertRaisesRegex(ValueError, "ambiguous revision"):
                apply_batch(second, [valid, conflict])
            for table in ("events", "revisions", "heads"):
                self.assertEqual(second.execute(f"SELECT count(*) FROM {table}").fetchone()[0],
                                 {"events": 3, "revisions": 3, "heads": 1}[table])
            publish(second, self.out)
            self.assertEqual(json.loads(self.out.read_bytes()),
                             {"schema_version": 1, "records": [], "districts": []})

    def test_strict_schema_rejects_coercions_and_boundaries(self):
        base = self.events[0]
        for edits in ({"revision": "1"}, {"revision": 1.0}, {"revision": 2**31},
                      {"minutes": True}, {"minutes": 1.0}, {"minutes": "1"},
                      {"minutes": 10081}, {"unexpected": 1}):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                list(parse_events([json.dumps(dict(base, **edits))]))
        accepted = dict(base, revision=2**31 - 1, minutes=10080)
        self.assertEqual(list(parse_events([json.dumps(accepted)])), [accepted])

    def test_interrupted_replace_preserves_previous_file_and_allows_retry(self):
        self.out.write_bytes(b'{"seed":1}\n')
        with patch.object(Path, "replace", side_effect=OSError("injected pre-replace failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                atomic_write(self.out, {"seed": 2})
        self.assertEqual(self.out.read_bytes(), b'{"seed":1}\n')
        self.assertEqual(set(self.out.parent.iterdir()), {self.out})
        atomic_write(self.out, {"seed": 2})
        self.assertEqual(self.out.read_bytes(), b'{"seed":2}\n')

    def test_reference_rejects_wrong_release(self):
        self.out.write_bytes(b'{}\n')
        with self.assertRaisesRegex(ValueError,"release mismatch"):
            verify(FIXTURE,self.out)

    def test_rejects_duplicate_keys(self):
        with self.assertRaisesRegex(ValueError,"duplicate JSON"):
            list(parse_events(['{"op":"delete","op":"upsert"}']))

    def test_rejects_bool_revision(self):
        with self.assertRaisesRegex(ValueError,"revision"):
            list(parse_events([json.dumps(dict(self.events[0],revision=True))]))

if __name__=="__main__":
    unittest.main()
