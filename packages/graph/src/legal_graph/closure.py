"""Depth-bounded reachability over the provision graph.

For every node, the set of nodes reachable within ``CLOSURE_DEPTH`` steps
over the closure edge types, with the shortest depth. ``refers_to`` is walked
forwards only; the other types both ways (see ``vocab.CLOSURE_EDGE_TYPES``).
"""

from collections import defaultdict, deque
from collections.abc import Hashable, Iterable

from legal_graph.vocab import CLOSURE_DEPTH, CLOSURE_EDGE_TYPES

FORWARD_ONLY = frozenset({"refers_to"})


def closure[N: Hashable](
    nodes: Iterable[N], edges: Iterable[tuple[N, N, str]], depth: int = CLOSURE_DEPTH
) -> dict[N, dict[N, int]]:
    """``{node: {reachable: shortest depth}}``; a node never reaches itself."""
    neighbours: dict[N, set[N]] = defaultdict(set)
    for source, target, edge_type in edges:
        if edge_type not in CLOSURE_EDGE_TYPES or source == target:
            continue
        neighbours[source].add(target)
        if edge_type not in FORWARD_ONLY:
            neighbours[target].add(source)
    out: dict[N, dict[N, int]] = {}
    for start in nodes:
        seen: dict[N, int] = {start: 0}
        queue: deque[N] = deque([start])
        while queue:
            current = queue.popleft()
            if seen[current] == depth:
                continue
            for nxt in neighbours.get(current, ()):
                if nxt not in seen:
                    seen[nxt] = seen[current] + 1
                    queue.append(nxt)
        del seen[start]
        out[start] = seen
    return out
