# Civic Release Integrity

A portfolio experiment in reproducing versioned data releases. The input is fictional municipal service records, not patient or genomic data. The question: **can a durable, batched updater publish the same bytes as a clean rebuild despite late revisions, duplicate deliveries and deletes?**

## How it works

- `release.py`: validate records, select the highest declared revision, then produce deterministic JSON with live records and district totals.
- `state.py`: apply updates to a transactional SQLite ledger and keep delete revisions, so an older arrival cannot resurrect a record.
- `main.nf`: run the builder and an independent replay verifier as two Nextflow DSL2 steps; publish only a verified release. The verifier shares schema parsing and output formatting but reconstructs winners separately. This is not a formally independent implementation of the whole stack.
- `spark_release.py`: optional PySpark DataFrame window backend using shared strict validation and output framing. CI checks exact parity. It ingests and collects through the driver; it is not a production distributed ingest path.
- `stress.py`: generate repeatable error cases at scale and run a clean-replay comparison. Tests cover contradictory event IDs/revisions, old corrections, tombstones and rollback.

Each event has a stable ID, a record ID, and a positive revision. Replaying a byte-equivalent canonical event is a no-op. Conflicting event IDs or inconsistent revisions fail closed, even if they aren't current. An invalid batch rolls back its own writes; earlier committed batches are retained. Use a fresh output path for each run; a failed run does not erase a previous release. This approach retains history, so storage grows with accepted events.

## Reproduce

Python 3.11+; Nextflow tested with 26.10.2. For Spark, use Python 3.12 and a compatible Java runtime, such as Temurin 21, and install `pyspark==4.0.1` in the active environment.

```sh
python3 -m unittest discover -s tests -v
python3 stress.py --records 20000 --seed 42 --batch-size 301
nextflow run . --events data/events.jsonl --backend python --outdir build/nxf-python
SPARK_LOCAL_IP=127.0.0.1 nextflow run . --events data/events.jsonl --backend spark --outdir build/nxf-spark
cmp build/nxf-python/release.json build/nxf-spark/release.json
```

## Measured evidence

Eight local tests passed, including 40 combinations of shuffled input and different batch sizes. With 20,000 synthetic records and 27,716 events per run, seeds 42 and 923 both produced byte-identical output under full replay and durable batching. The local trials favored clean rebuilds on elapsed time (about 0.14–0.15 seconds vs 0.82–1.32 seconds for durable batched replay). They include different persistence costs and establish correctness in the tested cases, not a speedup or production-scale performance. The Nextflow Python path produced the expected release and verification output locally; the malformed-input case exited nonzero without publishing new artifacts. See the Actions log for the current Spark/Nextflow CI result.

## Related work and boundaries

[dbt incremental models](https://docs.getdbt.com/best-practices/materializations/4-incremental-models), [Hudi record merging](https://hudi.apache.org/docs/record_merger/) and [Delta Lake merge](https://docs.delta.io/delta-update/) already address related replay, ordering and update problems. This project demonstrates an explicit, checkable release gate, not a novel algorithm or a replacement for those systems. No clinical analysis, distributed performance claim, access-control system or production deployment. Built with AI assistance; not a claim of professional Spark experience.

### Adversarial checks

A Google Co-Scientist Workbench review of this synthetic design identified three
failure modes that output parity alone cannot establish. The test suite now
checks a tombstone across a database reopen and whole-batch rollback on an
equal-revision conflict, strict schema rejection before any coercion, and
preservation of an existing single-file release on injected replacement failure.
The checks use independently stated expected outcomes. The publication test is
an exception-injection test, not evidence of power-loss durability or atomic
coordination between database state and multiple output files.

### Known-answer audit: do the engines agree, or are they right?

The CI run now checks Python, SQLite, and Spark against a hand-calculated
answer for the same fixture. It then shows how nine deliberately shared bad
outputs (including a consistent tombstone resurrection, a duplicate field,
and subtle JSON type changes) pass a parity-only check but fail the
independent audit. CI publishes a JSON report with each diagnostic. This is
a targeted fixture and simulated common-mode faults, not a guarantee for
arbitrary data or a measured error rate in production.

Locally: `python3 audit_release.py build/nxf-python/release.json` after
running the Nextflow workflow on `data/events.jsonl`.

See the [public NYC aggregate case study](case-study/) for a reproducible example where every pairwise total can agree while underlying counts differ.
