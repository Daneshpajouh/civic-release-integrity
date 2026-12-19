import json
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest

from release import build, canonical, event_index, parse_events, read_events, release_data, verify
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
