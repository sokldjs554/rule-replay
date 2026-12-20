"""Independent reachability oracle for all four-vertex comparison graphs."""

from itertools import combinations, product

from rule_replay.holdout.review_blocks import Block, ReviewedPair, review_blocks


def expected(rows):
    # Repeatedly close an undirected relation instead of traversing adjacency lists.
    vertices = {key for r in rows for key in (r.left, r.right)}
    reach = {(v, v) for v in vertices}
    distinct = set()
    deferred = set()
    for row in rows:
        if row.a == row.b == "same":
            reach.update([(row.left, row.right), (row.right, row.left)])
        elif row.a == row.b == "different":
            distinct.add((row.left, row.right))
        else:
            deferred.update([row.left, row.right])
    for k in vertices:
        reach.update(
            {(u, v) for u, v in product(vertices, repeat=2) if (u, k) in reach and (k, v) in reach}
        )
    result = []
    for start in sorted(vertices):
        group = tuple(sorted(v for v in vertices if (start, v) in reach))
        if start != group[0]:
            continue
        if any(a in group and b in group for a, b in distinct):
            result.append(Block(group, "conflict"))
        elif deferred.intersection(group):
            result.append(Block(group, "pending"))
        elif len(group) > 1:
            result.append(Block(group, "same"))
    return tuple(result)


def test_all_four_case_graphs_and_reversals():
    pairs = list(combinations("ABCD", 2))
    choices = [None, ("same", "same"), ("different", "different"), ("unsure", "different")]
    for state in product(choices, repeat=len(pairs)):
        rows = tuple(
            ReviewedPair(*pair, *votes) for pair, votes in zip(pairs, state, strict=True) if votes
        )
        reverse = tuple(ReviewedPair(r.right, r.left, r.b, r.a) for r in reversed(rows))
        assert review_blocks(rows) == expected(rows) == review_blocks(reverse), state
