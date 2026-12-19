"""Fixed-seed, non-biological correctness stress test; timings are descriptive."""
import argparse, json, random, sqlite3, tempfile, time
from pathlib import Path
from release import build, verify
from state import SCHEMA, apply_batch, publish

def scenario(n, seed):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        first = dict(event_id=f"base-{i}", record_id=f"r{i}", revision=1,
                     op="upsert", district=rng.choice(["north","south","east","west"]),
                     minutes=rng.randrange(250))
        out.append(first)
        if i % 4 == 0:
            out.append(dict(first,event_id=f"update-{i}",revision=2,minutes=500))
        if i % 13 == 0:
            out.append(dict(event_id=f"delete-{i}", record_id=f"r{i}",revision=3,op="delete"))
        if i % 17 == 0:
            out.append(first.copy())
    rng.shuffle(out)
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--records",type=int,default=10000)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--batch-size",type=int,default=301)
    a=p.parse_args()
    if not 1<=a.records<=100000 or not 1<=a.batch_size<=100000:
        p.error("records and batch size must be in range 1..100000")
    events=scenario(a.records,a.seed)
    with tempfile.TemporaryDirectory() as d:
        d=Path(d)
        source=d/"events.jsonl"; source.write_text("".join(json.dumps(x)+"\n" for x in events))
        t=time.perf_counter()
        build(source,d/"full.json")
        full=time.perf_counter()-t
        t=time.perf_counter()
        with sqlite3.connect(d/"state.sqlite3") as db:
            db.executescript(SCHEMA)
            for i in range(0,len(events),a.batch_size):
                apply_batch(db,events[i:i+a.batch_size])
            publish(db,d/"incremental.json")
        inc=time.perf_counter()-t
        verify(source,d/"incremental.json")
        if (d/"full.json").read_bytes() != (d/"incremental.json").read_bytes():
            raise SystemExit("comparison failed")
        print(json.dumps({"records":a.records,"events":len(events),"seed":a.seed,
                          "batch_size":a.batch_size,"identical":True,
                          "one_shot_full_seconds":round(full,3),
                          "durable_batched_seconds":round(inc,3)},sort_keys=True))

if __name__=="__main__":
    main()
