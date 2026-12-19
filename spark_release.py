"""Optional Spark DataFrame backend for the synthetic civic release fixture.

Validation and JSON serialization are intentionally shared with the reference
implementation. This is a parity backend, not a distributed-ingest benchmark.
"""
from __future__ import annotations

import argparse
from pathlib import Path


def materialize(events: list[dict], spark) -> list[dict]:
    from pyspark.sql import Window, functions as F, types as T

    schema = T.StructType(
        [
            T.StructField("event_id", T.StringType(), False),
            T.StructField("record_id", T.StringType(), False),
            T.StructField("revision", T.IntegerType(), False),
            T.StructField("op", T.StringType(), False),
            T.StructField("district", T.StringType(), True),
            T.StructField("minutes", T.IntegerType(), True),
        ]
    )
    rows = [
        (
            event["event_id"],
            event["record_id"],
            event["revision"],
            event["op"],
            event.get("district"),
            event.get("minutes"),
        )
        for event in events
    ]
    window = Window.partitionBy("record_id").orderBy(
        F.col("revision").desc(), F.col("event_id").asc()
    )
    live = (
        spark.createDataFrame(rows, schema)
        .dropDuplicates(["event_id"])
        .withColumn("winner_rank", F.row_number().over(window))
        .where((F.col("winner_rank") == 1) & (F.col("op") == "upsert"))
        .select("record_id", "revision", "district", "minutes")
    )
    return [
        {
            "record_id": row.record_id,
            "revision": row.revision,
            "district": row.district,
            "minutes": row.minutes,
        }
        for row in live.collect()
    ]


def main() -> None:
    from release import event_index, read_events, write_release

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=Path, required=True, help="Input JSONL file")
    parser.add_argument("--out", type=Path, required=True, help="Output release JSON file")
    parser.add_argument("--master", default="local[2]", help="Spark master (default: local[2])")
    args = parser.parse_args()
    try:
        events = read_events(args.events)
        event_index(events)  # Validate all conflicts before running Spark.
    except (ValueError, OSError) as error:
        parser.exit(1, f"release rejected: {error}\n")
    try:
        from pyspark.sql import SparkSession
    except ModuleNotFoundError as error:
        if error.name == "pyspark":
            parser.exit(2, "Spark backend requires PySpark. Install it in your environment.\n")
        raise

    spark = (
        SparkSession.builder.master(args.master)
        .appName("civic-release-integrity")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "4")
        .getOrCreate()
    )
    try:
        write_release(args.out, materialize(events, spark))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
