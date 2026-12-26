"""Tufte-style margin glossary and formula callout builder.

Extracts concise reference entries (title, URL, lead section, key formulas)
from a wiki_graph.py cache and assigns each entry to the first problem in
reading order that uses that concept.
"""
from __future__ import annotations

import html
from typing import Any


def build_margin_glossary(
    wiki_graph: dict[str, Any] | None,
    concepts_by_index: list[list[str]],
    reading_order: list[int],
    max_formulas: int = 2,
) -> dict[str, Any]:
    """Map concepts to their first appearance problem for margin callouts."""
    pages = (wiki_graph or {}).get("pages") or {}
    entries: dict[str, dict[str, Any]] = {}
    first_appearance: dict[int, list[dict[str, Any]]] = {}

    for pos, idx in enumerate(reading_order):
        cs = concepts_by_index[idx] if idx < len(concepts_by_index) else []
        for c in cs:
            if c in entries:
                continue
            page = pages.get(c)
            if not page:
                # Try case-insensitive title match inside cached pages.
                for p_val in pages.values():
                    if str(p_val.get("title", "")).casefold() == str(c).casefold():
                        page = p_val
                        break
            if not page:
                continue
            formulas = [
                str(f.get("tex", "")).strip()
                for f in (page.get("formulas") or [])
                if str(f.get("tex", "")).strip()
            ][:max_formulas]
            sections = [
                str(s.get("title", "")).strip()
                for s in (page.get("sections") or [])
                if str(s.get("title", "")).strip()
            ][:4]
            entry = {
                "id": page.get("id", c),
                "title": str(page.get("title", c)),
                "url": str(page.get("url", "")),
                "revision": page.get("revision"),
                "first_problem_index": idx,
                "reading_position": pos + 1,
                "sections": sections,
                "formulas": formulas,
            }
            entries[c] = entry
            first_appearance.setdefault(idx, []).append(entry)

    return {
        "schema": 1,
        "entry_count": len(entries),
        "entries": list(entries.values()),
        "by_problem_index": {str(k): v for k, v in sorted(first_appearance.items())},
    }


def render_margin_callout_html(entry: dict[str, Any]) -> str:
    """Render a quiet Tufte-style margin glossary note in HTML."""
    title = html.escape(str(entry.get("title", "")))
    url = str(entry.get("url", ""))
    heading = f'<a href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{title}</a>' if url else title
    formulas_html = "".join(
        f'<div class="mg-formula"><code>{html.escape(f)}</code></div>'
        for f in (entry.get("formulas") or [])
    )
    sections = entry.get("sections") or []
    sec_html = f'<div class="mg-sections">{html.escape(" · ".join(sections))}</div>' if sections else ""
    return f'<aside class="margin-note"><strong>{heading}</strong>{sec_html}{formulas_html}</aside>'


def render_margin_callout_tex(entry: dict[str, Any]) -> str:
    """Render a compact LaTeX marginpar callout for a glossary entry."""
    title = str(entry.get("title", "")).replace("&", r"\&").replace("#", r"\#").replace("_", r"\_")
    url = str(entry.get("url", ""))
    head = f"\\href{{{url}}}{{{title}}}" if url else title
    formulas = [f"${f}$" for f in (entry.get("formulas") or [])[:1]]
    body = " ".join(formulas)
    return f"\\marginpar{{\\raggedright\\footnotesize\\textbf{{{head}}}" + (f"\\\\{body}" if body else "") + "}"
