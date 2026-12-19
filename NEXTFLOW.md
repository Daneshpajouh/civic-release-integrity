# Run the release workflow

Prerequisites: Nextflow 24.10+ with a compatible Java runtime, Python 3, and the
core package dependencies installed on the execution machine. The Spark backend
also requires the repository's optional Spark dependencies. No container required.

From the repository root, replace `path/to/events.jsonl` with the input path:

```sh
nextflow run . --events path/to/events.jsonl --backend python --outdir results/python
nextflow run . --events path/to/events.jsonl --backend spark --outdir results/spark
cmp results/python/release.json results/spark/release.json
```

The first process builds a candidate; the second invokes the Python reference
verifier with the original events and the candidate. Only successful verification
publishes `release.json` and `verification.txt`. Use a fresh output directory for
each verification run when comparing runs: failed runs don't remove earlier files.
This verifies candidate output parity, not independent validation of the Python
reference algorithm. Run with `-resume` to reuse cached stages from the same
launch directory when the inputs and process definitions are unchanged.
