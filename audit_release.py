"""Executable known-answer audit for the fictional checked-in fixture.

This tool intentionally imports no writer, aggregator, or replay code.
It must only be applied to the documented fixture.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

# Hand-calculated from data/events.jsonl: r1 revision 2, r3 revision 1,
# r5 revision 1; r2 and r4 remain deleted. No generated golden values.
EXPECTED = {
    "schema_version": 1,
    "records": [
        {"record_id": "r1", "revision": 2, "district": "east", "minutes": 40},
        {"record_id": "r3", "revision": 1, "district": "east", "minutes": 17},
        {"record_id": "r5", "revision": 1, "district": "south", "minutes": 0},
    ],
    "districts": [
        {"district": "east", "count": 2, "minutes": 57},
        {"district": "south", "count": 1, "minutes": 0},
    ],
}


def unique_fields(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError(f"duplicate output field: {key}")
        out[key] = value
    return out


def assert_same(actual, expected, path="$"):
    # Ordinary Python equality would accept integer 0, float 0.0 and False.
    if type(actual) is not type(expected):
        raise ValueError(f"{path}: incorrect type")
    if isinstance(expected, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"{path}: fields differ")
        for key, value in expected.items():
            assert_same(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"{path}: length differs")
        for i, (a, e) in enumerate(zip(actual, expected)):
            assert_same(a, e, f"{path}[{i}]")
    elif actual != expected:
        raise ValueError(f"{path}: value differs")


def audit(raw):
    assert_same(json.loads(raw, object_pairs_hook=unique_fields), EXPECTED)


def mutated_cases():
    for name, target, key, value in (
        ("truncated_duration", ("records", 0), "minutes", 4),
        ("stale_revision", ("records", 0), "revision", 1),
        ("wrong_district", ("records", 2), "district", "west"),
        ("inflated_count", ("districts", 0), "count", 3),
        ("integer_to_false", ("records", 2), "minutes", False),
        ("integer_to_float", ("records", 2), "minutes", 0.0),
        ("missing_schema", (), "schema_version", None),
    ):
        row = candidate = deepcopy(EXPECTED)
        for step in target:
            row = row[step]
        if value is None:
            del row[key]
        else:
            row[key] = value
        yield name, json.dumps(candidate).encode()
    candidate = deepcopy(EXPECTED)
    candidate["records"].insert(1, {"record_id": "r2", "revision": 1,
                                      "district": "west", "minutes": 5})
    candidate["districts"].append({"district": "west", "count": 1, "minutes": 5})
    yield "consistent_resurrection", json.dumps(candidate).encode()
    yield "duplicate_schema", json.dumps(EXPECTED).replace(
        '"schema_version": 1', '"schema_version": 0, "schema_version": 1', 1
    ).encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture_outputs", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.fixture_outputs:
        audit(path.read_bytes())
    report = []
    for name, raw in mutated_cases():
        # Model the common-mode condition by giving every comparator the
        # same mutated output. This is not a claim about mutant prevalence.
        replicas = (raw, raw, raw)
        parity_accepted = all(r == replicas[0] for r in replicas[1:])
        try:
            audit(raw)
        except ValueError as exc:
            report.append({"fault": name, "parity_accepted": parity_accepted,
                           "known_answer_rejected": True, "diagnostic": str(exc)})
        else:
            raise SystemExit(f"known-answer audit missed {name}")
    print(json.dumps({"verified_files": len(args.fixture_outputs),
                      "injected_common_mode_faults": report}, indent=2))


if __name__ == "__main__":
    main()
