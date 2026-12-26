"""Cross-dataset concept linker using canonical Wikipedia IDs and titles.

Connects concepts and problems across independent problem book editions
(for example TheoremQA, MBPP, and KernelBench) without claiming equivalence.
"""
from __future__ import annotations

import collections
import html
import json
import pathlib
from typing import Any


def normalize_key(concept: str) -> str:
    raw = str(concept or "").strip()
    if raw.startswith("wiki:"):
        return raw
    return "title:" + " ".join(raw.casefold().replace("_", " ").replace("-", " ").split())


def link_editions(editions: list[dict[str, Any]]) -> dict[str, Any]:
    """Build cross-edition concept bridges from normalized edition payloads.

    Each edition dict should contain:
      - `name`: human edition name
      - `concepts`: mapping of concept key -> list of problem IDs
        OR `records`: list of dicts with `source_id` and `concepts` list.
    """
    index: dict[str, dict[str, list[str]]] = collections.defaultdict(lambda: collections.defaultdict(list))
    display_names: dict[str, str] = {}

    for ed in editions:
        ed_name = str(ed.get("name", "Unnamed Edition"))
        if isinstance(ed.get("concepts"), dict):
            for c_key, pids in ed["concepts"].items():
                norm = normalize_key(c_key)
                display_names.setdefault(norm, str(c_key))
                for pid in pids:
                    spid = str(pid)
                    if spid not in index[norm][ed_name]:
                        index[norm][ed_name].append(spid)
        for rec in ed.get("records") or []:
            pid = str(rec.get("source_id", rec.get("id", "")))
            for c_key in rec.get("concepts") or []:
                norm = normalize_key(c_key)
                display_names.setdefault(norm, str(c_key))
                if pid not in index[norm][ed_name]:
                    index[norm][ed_name].append(pid)

    bridges: list[dict[str, Any]] = []
    for norm_key, by_ed in sorted(index.items()):
        if len(by_ed) >= 2:
            bridges.append({
                "key": norm_key,
                "label": display_names.get(norm_key, norm_key),
                "edition_count": len(by_ed),
                "total_problems": sum(len(v) for v in by_ed.values()),
                "editions": {ed_name: sorted(pids) for ed_name, pids in sorted(by_ed.items())},
            })

    bridges.sort(key=lambda b: (-b["edition_count"], -b["total_problems"], b["label"].casefold()))
    return {
        "schema": 1,
        "edition_count": len(editions),
        "edition_names": [str(e.get("name", "Unnamed Edition")) for e in editions],
        "bridge_count": len(bridges),
        "bridges": bridges,
    }


def render_cross_links_html(report: dict[str, Any], title: str = "Cross-Edition Concept Bridges") -> str:
    """Render a minimal printable HTML index of cross-dataset links."""
    rows = []
    for b in report.get("bridges") or []:
        ed_cells = " · ".join(
            f"<strong>{html.escape(ed)}</strong> ({len(pids)}: {', '.join(html.escape(x) for x in pids[:6])}"
            f"{'…' if len(pids) > 6 else ''})"
            for ed, pids in b["editions"].items()
        )
        rows.append(
            f"<tr><td><code>{html.escape(b['label'])}</code></td>"
            f"<td>{b['edition_count']}</td><td>{ed_cells}</td></tr>"
        )
    body_rows = "\n".join(rows) or '<tr><td colspan="3">No shared concepts found across editions.</td></tr>'
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        f"<style>body{{margin:0 auto;padding:28px 20px;max-width:960px;font:15px/1.5 Georgia,serif;color:#162d38}}"
        f"h1{{margin:0 0 8px}}p.meta{{font:12px system-ui;color:#536b75;margin:0 0 20px}}"
        f"table{{border-collapse:collapse;width:100%;font:13px/1.45 system-ui}}"
        f"th,td{{border-bottom:1px solid #d5e0e4;padding:8px 10px;text-align:left;vertical-align:top}}"
        f"th{{background:#f3f6f7;font-weight:600}}</style></head><body>"
        f"<h1>{html.escape(title)}</h1>"
        f"<p class='meta'>{report.get('bridge_count', 0)} shared concepts across "
        f"{report.get('edition_count', 0)} editions ({', '.join(html.escape(n) for n in report.get('edition_names', []))}).</p>"
        f"<table><thead><tr><th>Concept</th><th>Editions</th><th>Linked Problems</th></tr></thead>"
        f"<tbody>{body_rows}</tbody></table></body></html>"
    )


def load_edition_file(path: str | pathlib.Path) -> dict[str, Any]:
    p = pathlib.Path(path)
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    if isinstance(data, dict) and ("concepts" in data or "records" in data):
        data.setdefault("name", p.stem)
        return data
    if isinstance(data, list):
        return {"name": p.stem, "records": data}
    raise ValueError(f"Unsupported edition JSON in {p.name}")
