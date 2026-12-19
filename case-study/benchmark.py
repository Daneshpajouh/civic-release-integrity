"""Evaluate which release checks detect simulated defects in public 311 count cells."""
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from random import Random

def read(path):
    data = json.loads(path.read_bytes())
    out = {}
    for row in data:
        key = (row['day'][:10], row['agency'], row['borough'])
        assert key not in out
        out[key] = int(row['requests'])
    return out

def margins(cells, axis):
    result = Counter()
    for key, count in cells.items():
        result[key[axis]] += count
    return +result

def joint(cells, axes):
    result = Counter()
    for key, count in cells.items():
        result[tuple(key[a] for a in axes)] += count
    return +result

def corruption_rectangles(data, fixed_axis):
    varying = [i for i in range(3) if i != fixed_axis]
    buckets = {}
    for key, count in data.items():
        if count > 0:
            buckets.setdefault(key[fixed_axis], {}).setdefault(key[varying[0]], set()).add(key[varying[1]])
    found = []
    for anchor, sides in sorted(buckets.items()):
        for a,b in combinations(sorted(sides),2):
            for c,d in combinations(sorted(sides[a] & sides[b]),2):
                box = []
                for x,y in ((a,c),(a,d),(b,c),(b,d)):
                    k = [None] * 3
                    k[fixed_axis] = anchor
                    k[varying[0]],k[varying[1]]=x,y
                    box.append(tuple(k))
                found.append(tuple(box))
    return found

def changed(data, corners, move):
    result = data.copy()
    for key, sign in zip(corners,(1,-1,-1,1)):
        result[key] += sign * move
    assert min(result.values()) >= 0
    return result

def cube_trials(data, rng, trials):
    # Eight checkerboard adjustments cancel in every two-axis projection.
    axes = [sorted({key[i] for key in data}) for i in range(3)]
    projections = {pair: joint(data,pair) for pair in combinations(range(3),2)}
    hit, found, attempts = Counter(), 0, 0
    while found < trials and attempts < 300000:
        attempts += 1
        pairs = [rng.sample(axis,2) for axis in axes]
        corners = [(tuple(pairs[a][bit] for a,bit in enumerate(bits)),
                    1 if sum(bits)%2 == 0 else -1) for bits in product((0,1),repeat=3)]
        if any(not data.get(k) for k,_ in corners):
            continue
        found += 1
        move = rng.randint(1,min(data[k] for k,sign in corners if sign == -1))
        broken = data.copy()
        for k,sign in corners:
            broken[k] += move * sign
        hit["all_two_way_margins"] += any(joint(broken,pair)!=v for pair,v in projections.items())
        hit["keyed_full_comparison"] += broken != data
    if found != trials:
        raise RuntimeError("not enough complete cubes")
    return {"trials": found, "detected": dict(hit)}

def evaluate(data, rng, trials=250):
    total = sum(data.values())
    one = [margins(data,i) for i in range(3)]
    pairs = tuple(combinations(range(3),2))
    two = {pair: joint(data,pair) for pair in pairs}
    report = {}
    for fixed in range(3):
        cases = corruption_rectangles(data,fixed)
        counts = Counter()
        for _ in range(trials):
            corners = rng.choice(cases)
            move = rng.randint(1,min(data[corners[1]],data[corners[2]]))
            broken = changed(data,corners,move)
            counts['totals_only'] += sum(broken.values()) != total
            counts['all_one_way_margins'] += any(margins(broken,i) != m for i,m in enumerate(one))
            counts['only_agency_by_borough'] += joint(broken,(1,2)) != two[(1,2)]
            counts['all_two_way_margins'] += any(joint(broken,p)!=two[p] for p in pairs)
            counts['keyed_full_comparison'] += broken != data
        report[str(fixed)] = {'rectangles_available': len(cases),
                              'trials':trials, 'detected': dict(counts)}
    report["all_margins_preserved_cube"] = cube_trials(data, rng, trials)
    return report

if __name__ == '__main__':
    path = Path('monthly-cells.json')
    population=read(path)
    print(json.dumps({'scope':'NYC January 2026 public 311 aggregate, simulated reallocations only',
                      'axes':['day','agency','borough'],'input_sha256':sha256(path.read_bytes()).hexdigest(),
                      'cells':len(population),'requests':sum(population.values()),
                      'results':evaluate(population,Random(71))},indent=2))
