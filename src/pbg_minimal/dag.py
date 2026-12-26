"""Wikipedia concept DAG, bootstrapping reading order, and SVG Knowledge Map.

Consumes the graph schema emitted by wiki_graph.py without asserting that
editorial cross-links are strict mathematical prerequisites. Cycles are broken
deterministically and reported explicitly.
"""
from __future__ import annotations

import collections
import html
import json
import math
import pathlib
from typing import Any


def build_concept_dag(
    wiki_graph: dict[str, Any] | None = None,
    concept_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Construct a directed concept graph and bootstrapping topological order."""
    concept_counts = concept_counts or {}
    nodes: dict[str, dict[str, Any]] = {}
    adj: dict[str, set[str]] = collections.defaultdict(set)
    indeg: dict[str, int] = collections.defaultdict(int)

    if wiki_graph and isinstance(wiki_graph.get("pages"), dict):
        pages = wiki_graph["pages"]
        for page_id, page in pages.items():
            title = str(page.get("title", page_id))
            nodes[page_id] = {
                "id": page_id,
                "title": title,
                "url": str(page.get("url", "")),
                "roots": list(page.get("roots") or []),
                "formula_count": len(page.get("formulas") or []),
                "problem_count": int(concept_counts.get(page_id, concept_counts.get(title, 0))),
            }
            indeg.setdefault(page_id, 0)

        for edge in wiki_graph.get("edges") or []:
            src = str(edge.get("source", ""))
            dst = str(edge.get("target", ""))
            if src in nodes and dst in nodes and src != dst:
                if dst not in adj[src]:
                    adj[src].add(dst)
                    indeg[dst] += 1

    # Add any evidenced concepts missing from the Wikipedia graph.
    for key, cnt in concept_counts.items():
        if key not in nodes:
            nodes[key] = {
                "id": key,
                "title": key.replace("_", " ").replace("wiki:", "").title(),
                "url": "",
                "roots": [],
                "formula_count": 0,
                "problem_count": int(cnt),
            }
            indeg.setdefault(key, 0)

    # Kahn's algorithm with deterministic tie-breaking + explicit cycle breaking.
    remaining = set(nodes)
    cur_indeg = {k: indeg.get(k, 0) for k in remaining}
    order: list[str] = []
    broken_cycle_edges: list[tuple[str, str]] = []

    while remaining:
        zeros = sorted(
            (k for k in remaining if cur_indeg.get(k, 0) == 0),
            key=lambda k: (-nodes[k]["problem_count"], nodes[k]["title"].casefold()),
        )
        if zeros:
            chosen = zeros[0]
        else:
            # Break cycle at lowest remaining in-degree, then highest problem count.
            chosen = min(
                remaining,
                key=lambda k: (cur_indeg.get(k, 0), -nodes[k]["problem_count"], nodes[k]["title"].casefold()),
            )
            broken_cycle_edges.append(("cycle_break", chosen))
        order.append(chosen)
        remaining.remove(chosen)
        for nxt in adj.get(chosen, ()):
            if nxt in remaining:
                cur_indeg[nxt] = max(0, cur_indeg[nxt] - 1)

    edges_out = [
        {"source": s, "target": d}
        for s in sorted(adj)
        for d in sorted(adj[s])
    ]
    return {
        "schema": 1,
        "node_count": len(nodes),
        "edge_count": len(edges_out),
        "nodes": [nodes[k] for k in order],
        "edges": edges_out,
        "bootstrapping_order": order,
        "cycle_breaks": [n for _, n in broken_cycle_edges],
        "note": "Link-derived reading order; not a certified prerequisite proof.",
    }


def order_problems_by_dag(
    records: list[dict[str, Any]],
    concepts_by_index: list[list[str]],
    dag: dict[str, Any],
    complexity_scores: list[float] | None = None,
) -> list[int]:
    """Return problem indices ordered along the DAG bootstrapping sequence.

    Within the same DAG layer, optional heuristic complexity scores break ties
    easy-to-hard.
    """
    rank = {nid: i for i, nid in enumerate(dag.get("bootstrapping_order") or [])}
    fallback = len(rank) + 1

    def sort_key(idx: int) -> tuple[int, float, int, str]:
        cs = concepts_by_index[idx] if idx < len(concepts_by_index) else []
        best_rank = min((rank.get(c, fallback) for c in cs), default=fallback)
        comp = complexity_scores[idx] if (complexity_scores and idx < len(complexity_scores)) else 0.0
        return (best_rank, comp, idx, str(records[idx].get("source_id", idx)))

    return sorted(range(len(records)), key=sort_key)


def render_knowledge_map_svg(
    dag: dict[str, Any],
    width: int = 860,
    height: int = 440,
    title: str = "Concept Knowledge Map",
) -> str:
    """Render a clean, self-contained editorial SVG knowledge map."""
    nodes = list(dag.get("nodes") or [])
    edges = list(dag.get("edges") or [])
    if not nodes:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">'
            f'<rect width="100%" height="100%" fill="#f7f9fa" rx="8"/>'
            f'<text x="{width // 2}" y="{height // 2}" text-anchor="middle" fill="#536b75" '
            f'font-family="system-ui, sans-serif" font-size="14">No concept nodes available for map.</text></svg>'
        )

    # Arrange nodes cleanly on a layered radial/grid layout bounded by canvas.
    cx, cy = width / 2, height / 2 + 12
    rx = max(120.0, width * 0.37)
    ry = max(90.0, height * 0.34)
    positions: dict[str, tuple[float, float]] = {}
    max_probs = max((n.get("problem_count", 0) for n in nodes), default=1) or 1

    if len(nodes) == 1:
        positions[nodes[0]["id"]] = (cx, cy)
    else:
        for i, node in enumerate(nodes):
            angle = -math.pi / 2 + (2 * math.pi * i) / len(nodes)
            positions[node["id"]] = (cx + rx * math.cos(angle), cy + ry * math.sin(angle))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-label="{html.escape(title)}">',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#8ca2aa"/></marker></defs>',
        f'<rect width="{width}" height="{height}" fill="#f7f9fa" rx="10" stroke="#d5e0e4"/>',
        f'<text x="24" y="30" fill="#162d38" font-family="Georgia, serif" font-size="17" font-weight="600">'
        f'{html.escape(title)}</text>',
        f'<text x="24" y="48" fill="#536b75" font-family="system-ui, sans-serif" font-size="11">'
        f'{len(nodes)} concepts · {len(edges)} links · dashed ring = gap (0 evidenced problems)</text>',
    ]

    for edge in edges:
        s, d = edge["source"], edge["target"]
        if s in positions and d in positions:
            x1, y1 = positions[s]
            x2, y2 = positions[d]
            parts.append(
                f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                f'stroke="#9bb0b8" stroke-width="1.2" stroke-opacity="0.7" marker-end="url(#arrow)"/>'
            )

    for node in nodes:
        nid = node["id"]
        x, y = positions[nid]
        cnt = int(node.get("problem_count", 0))
        radius = 12.0 + 18.0 * math.sqrt(cnt / max_probs) if cnt > 0 else 12.0
        fill = "#183d49" if cnt > 0 else "#ffffff"
        stroke = "#183d49" if cnt > 0 else "#a13b32"
        dash = "" if cnt > 0 else ' stroke-dasharray="4 2"'
        text_fill = "#162d38"
        label = str(node.get("title", nid))
        if len(label) > 22:
            label = label[:20] + "…"
        url = str(node.get("url", ""))
        group_open = f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">' if url else "<g>"
        group_close = "</a>" if url else "</g>"
        count_fill = "#ffffff" if cnt > 0 else "#a13b32"
        parts.append(
            f'{group_open}'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="1.8"{dash}/>'
            f'<text x="{x:.1f}" y="{y + 4:.1f}" text-anchor="middle" fill="{count_fill}" '
            f'font-family="system-ui, sans-serif" font-size="10" font-weight="600">{cnt}</text>'
            f'<text x="{x:.1f}" y="{y + radius + 14:.1f}" text-anchor="middle" fill="{text_fill}" '
            f'font-family="system-ui, sans-serif" font-size="11">{html.escape(label)}</text>'
            f'{group_close}'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def load_wiki_graph(path: str | pathlib.Path | None) -> dict[str, Any] | None:
    if not path:
        return None
    p = pathlib.Path(path)
    if not p.is_file():
        return None
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    return data if isinstance(data, dict) else None
