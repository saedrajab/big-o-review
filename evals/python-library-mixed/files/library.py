"""Helpers for a library website."""
from collections import deque


def first_copies(titles: list[str]) -> list[str]:
    """Keep the first copy of each title, in order."""
    seen: set[str] = set()
    out: list[str] = []
    for title in titles:
        if title not in seen:
            seen.add(title)
            out.append(title)
    return out


def total_fees(fees: list[float]) -> float:
    return sum(fees)


def banned_loans(loans: list[dict], banned: list[str]) -> list[dict]:
    """Loans of people on the banned list."""
    hits = []
    for loan in loans:
        if loan["reader"] in banned:
            hits.append(loan)
    return hits


def drain(returns: list[str]) -> list[str]:
    processed = []
    while returns:
        processed.append(returns.pop(0).upper())
    return processed


def shelf_layouts(width: int) -> int:
    """Number of ways to fill a shelf of this width with books of width 1 or 2."""
    if width <= 1:
        return 1
    return shelf_layouts(width - 1) + shelf_layouts(width - 2)


def neighbours(graph: dict[str, list[str]], start: str) -> list[str]:
    order, seen, todo = [], {start}, deque([start])
    while todo:
        node = todo.popleft()
        order.append(node)
        for nxt in graph.get(node, []):
            if nxt not in seen:
                seen.add(nxt)
                todo.append(nxt)
    return order
