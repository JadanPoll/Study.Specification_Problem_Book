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


import re

IGNORED_SECTIONS = frozenset({
    "see also", "references", "external links", "further reading",
    "notes", "bibliography", "history", "etymology",
})

FORMULA_NOISE_CMDS = frozenset({
    "left", "right", "text", "mathrm", "mathbf", "mathit", "mathsf",
    "displaystyle", "textstyle", "scriptstyle", "quad", "qquad",
    "big", "Big", "bigg", "Bigg", "limits", "nolimits", "operatorname",
    "begin", "end", "cdot", "times", "ldots", "cdots", "vdots", "dots",
    "space", "hspace", "vspace", "phantom",
})

FORMULA_CMD_RE = re.compile(r"\\([A-Za-z]+)")
BARE_TITLE_RE = re.compile(r"\s*\([^)]*\)\s*$")


def _edge_weight(edge: dict[str, Any]) -> tuple[float, str]:
    """Score a Wikipedia link for prerequisite ordering using section context.

    Lead-section links carry the strongest definitional prerequisite signal;
    ``See also`` / ``References`` / ``History`` links are excluded from ordering.
    """
    sec_path = edge.get("section_path") or []
    if isinstance(sec_path, str):
        sec_path = [sec_path]
    section = str(edge.get("section") or (sec_path[0] if sec_path else "")).strip().casefold()
    if section in IGNORED_SECTIONS:
        return 0.0, "ignored_section"
    if not section or section in {"introduction", "lead", "definition", "definitions"}:
        return 2.0, "lead_definition"
    return 1.0, "body_link"


def extract_formula_operators(tex: str) -> frozenset[str]:
    """Extract normalized LaTeX operator skeleton commands (excluding layout noise)."""
    cmds = {m.group(1).casefold() for m in FORMULA_CMD_RE.finditer(str(tex or ""))}
    return frozenset(cmds - FORMULA_NOISE_CMDS)


def build_formula_index(wiki_graph: dict[str, Any] | None) -> dict[str, Any]:
    """Build an IDF-weighted inverted index over Wikipedia article LaTeX formulas."""
    pages = (wiki_graph or {}).get("pages") or {}
    page_ops: dict[str, frozenset[str]] = {}
    df: collections.Counter[str] = collections.Counter()

    for page_id, page in pages.items():
        ops: set[str] = set()
        for f in page.get("formulas") or []:
            tex = f.get("tex", "") if isinstance(f, dict) else str(f)
            ops.update(extract_formula_operators(tex))
        if ops:
            page_ops[page_id] = frozenset(ops)
            for op in ops:
                df[op] += 1

    n = max(1, len(page_ops))
    idf = {op: round(math.log((n + 1) / (cnt + 1)) + 1.0, 4) for op, cnt in df.items()}
    return {"page_ops": page_ops, "idf": idf}


def match_formulas(
    text: str,
    formula_index: dict[str, Any],
    min_score: float = 1.6,
    top_k: int = 3,
) -> list[dict[str, Any]]:
    """Match problem LaTeX operator skeletons against indexed Wikipedia formulas.

    Requires rare-operator IDF overlap so ubiquitous commands like ``\\frac``
    alone never emit false positives.
    """
    query_ops = extract_formula_operators(text)
    if not query_ops:
        return []
    page_ops: dict[str, frozenset[str]] = formula_index.get("page_ops") or {}
    idf: dict[str, float] = formula_index.get("idf") or {}

    hits: list[dict[str, Any]] = []
    for page_id, ops in page_ops.items():
        shared = sorted(query_ops & ops)
        if not shared:
            continue
        score = sum(idf.get(op, 0.5) for op in shared)
        # Single ubiquitous operator shouldn't trigger without strong IDF.
        if score >= min_score and (len(shared) >= 2 or idf.get(shared[0], 0.0) >= min_score):
            hits.append({"page_id": page_id, "score": round(score, 3), "shared_operators": shared})

    hits.sort(key=lambda h: (-h["score"], -len(h["shared_operators"]), h["page_id"]))
    return hits[:top_k]


def _bare_title(title: str) -> str:
    return BARE_TITLE_RE.sub("", str(title or "")).strip().casefold()


def disambiguate_by_cooccurrence(
    candidate_ids: set[str],
    wiki_graph: dict[str, Any] | None,
) -> tuple[set[str], list[dict[str, Any]]]:
    """Resolve polysemous Wikipedia candidates via 1-hop neighbor co-occurrence.

    Only drops a candidate when another candidate with the exact same bare
    title (e.g. ``Field (mathematics)`` vs ``Field (physics)``) has strictly
    higher 1-hop neighbor overlap with the rest of the problem's candidates.
    Ties are preserved so uncertainty stays visible.
    """
    pages = (wiki_graph or {}).get("pages") or {}
    edges = (wiki_graph or {}).get("edges") or []
    if not pages or len(candidate_ids) <= 1:
        return set(candidate_ids), []

    neighbors: dict[str, set[str]] = collections.defaultdict(set)
    for edge in edges:
        s, t = str(edge.get("source", "")), str(edge.get("target", ""))
        if s and t and s != t:
            neighbors[s].add(t)
            neighbors[t].add(s)

    by_bare: dict[str, list[str]] = collections.defaultdict(list)
    for cid in sorted(candidate_ids):
        if cid in pages:
            by_bare[_bare_title(pages[cid].get("title", cid))].append(cid)

    kept = set(candidate_ids)
    decisions: list[dict[str, Any]] = []
    for bare, group in by_bare.items():
        if len(group) < 2:
            continue
        scores = {
            cid: len((neighbors.get(cid) or set()) & (candidate_ids - {cid}))
            for cid in group
        }
        best = max(scores.values())
        if best == 0:
            continue
        winners = sorted(cid for cid, sc in scores.items() if sc == best)
        dropped = sorted(cid for cid, sc in scores.items() if sc < best)
        for d in dropped:
            kept.discard(d)
        if dropped:
            decisions.append({
                "bare_title": bare,
                "kept": winners,
                "dropped": dropped,
                "scores": scores,
                "method": "1hop_neighbor_cooccurrence",
            })
    return kept, decisions


def build_concept_dag(
    wiki_graph: dict[str, Any] | None = None,
    concept_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Construct a directed concept graph and bootstrapping topological order.

    Uses lead-section hyperlink asymmetry: if article A's lead definition links
    to B, B is oriented before A as a prerequisite candidate (``B -> A``).
    ``See also`` / ``History`` / ``References`` links are excluded from ordering.
    """
    concept_counts = concept_counts or {}
    nodes: dict[str, dict[str, Any]] = {}
    adj: dict[str, set[str]] = collections.defaultdict(set)
    indeg: dict[str, int] = collections.defaultdict(int)
    lead_cite_weight: collections.Counter[str] = collections.Counter()
    edge_meta: dict[tuple[str, str], dict[str, Any]] = {}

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
            if src not in nodes or dst not in nodes or src == dst:
                continue
            weight, kind = _edge_weight(edge)
            if weight <= 0.0:
                continue
            # Lead definition link: A defines itself using B => B precedes A.
            if kind == "lead_definition":
                lead_cite_weight[dst] += 1
                u, v = dst, src
            else:
                u, v = src, dst
            if v not in adj[u]:
                adj[u].add(v)
                indeg[v] += 1
                edge_meta[(u, v)] = {"weight": weight, "kind": kind}
            elif weight > edge_meta[(u, v)]["weight"]:
                edge_meta[(u, v)] = {"weight": weight, "kind": kind}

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

    # Kahn's algorithm with lead-citation hub tie-breaking + explicit cycle breaking.
    remaining = set(nodes)
    cur_indeg = {k: indeg.get(k, 0) for k in remaining}
    order: list[str] = []
    broken_cycle_edges: list[tuple[str, str]] = []

    while remaining:
        zeros = sorted(
            (k for k in remaining if cur_indeg.get(k, 0) == 0),
            key=lambda k: (-lead_cite_weight[k], -nodes[k]["problem_count"], nodes[k]["title"].casefold()),
        )
        if zeros:
            chosen = zeros[0]
        else:
            # Break cycle at lowest remaining in-degree, then most cited in lead definitions.
            chosen = min(
                remaining,
                key=lambda k: (cur_indeg.get(k, 0), -lead_cite_weight[k], -nodes[k]["problem_count"], nodes[k]["title"].casefold()),
            )
            broken_cycle_edges.append(("cycle_break", chosen))
        order.append(chosen)
        remaining.remove(chosen)
        for nxt in adj.get(chosen, ()):
            if nxt in remaining:
                cur_indeg[nxt] = max(0, cur_indeg[nxt] - 1)

    edges_out = [
        {
            "source": s,
            "target": d,
            "weight": edge_meta[(s, d)]["weight"],
            "kind": edge_meta[(s, d)]["kind"],
        }
        for s in sorted(adj)
        for d in sorted(adj[s])
    ]
    return {
        "schema": 2,
        "node_count": len(nodes),
        "edge_count": len(edges_out),
        "nodes": [dict(nodes[k], lead_citations=int(lead_cite_weight[k])) for k in order],
        "edges": edges_out,
        "bootstrapping_order": order,
        "cycle_breaks": [n for _, n in broken_cycle_edges],
        "note": "Lead-definition asymmetric link order; not a certified prerequisite proof.",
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
