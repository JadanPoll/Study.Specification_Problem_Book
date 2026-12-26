"""Automated F_Latex audit contact sheet generator.

Implements the specification's F_L verification gate: collects every math
expression, automatic repair, unbalanced delimiter, and long unbreakable
equation, and emits a compact JSON + HTML side-by-side audit report.
"""
from __future__ import annotations

import html
import re
from typing import Any

from tex_layout import DISPLAY_MATH_RE, INLINE_MATH_RE, repair_math_fragment, wrap_long_display_math

FRAGILE_CMD_RE = re.compile(r"\\(?:begin\{(?:array|tabular|align|matrix|pmatrix|bmatrix|cases)\}|overset|underset|substack|operatorname)")


def audit_records(records: list[dict[str, Any]], max_display_chars: int = 72) -> dict[str, Any]:
    """Scan normalized records and build an F_Latex audit report."""
    findings: list[dict[str, Any]] = []
    total_math = 0
    total_repaired = 0
    total_wrapped = 0
    total_fragile = 0

    for idx, rec in enumerate(records):
        pid = str(rec.get("source_id", idx))
        for field in ("problem", "solution", "answer"):
            text = str(rec.get(field) or "")
            if not text:
                continue

            for m in DISPLAY_MATH_RE.finditer(text):
                raw = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
                total_math += 1
                fixed, repairs = repair_math_fragment(raw)
                wrapped, did_wrap = wrap_long_display_math(fixed, max_line_chars=max_display_chars)
                is_fragile = bool(FRAGILE_CMD_RE.search(raw))
                if repairs:
                    total_repaired += 1
                if did_wrap:
                    total_wrapped += 1
                if is_fragile:
                    total_fragile += 1
                if repairs or did_wrap or is_fragile:
                    severity = "high" if repairs else ("medium" if did_wrap else "info")
                    findings.append({
                        "record_index": idx,
                        "source_id": pid,
                        "field": field,
                        "mode": "display",
                        "severity": severity,
                        "raw": raw,
                        "repaired": wrapped,
                        "repairs": repairs,
                        "wrapped": did_wrap,
                        "fragile": is_fragile,
                    })

            for m in INLINE_MATH_RE.finditer(text):
                raw = (m.group(1) if m.group(1) is not None else m.group(2)).strip()
                total_math += 1
                fixed, repairs = repair_math_fragment(raw)
                is_fragile = bool(FRAGILE_CMD_RE.search(raw))
                if repairs:
                    total_repaired += 1
                if is_fragile:
                    total_fragile += 1
                if repairs or is_fragile:
                    findings.append({
                        "record_index": idx,
                        "source_id": pid,
                        "field": field,
                        "mode": "inline",
                        "severity": "high" if repairs else "info",
                        "raw": raw,
                        "repaired": fixed,
                        "repairs": repairs,
                        "wrapped": False,
                        "fragile": is_fragile,
                    })

    order = {"high": 0, "medium": 1, "info": 2}
    findings.sort(key=lambda f: (order.get(f["severity"], 9), f["record_index"], f["field"]))
    return {
        "schema": 1,
        "record_count": len(records),
        "total_math_expressions": total_math,
        "repaired_count": total_repaired,
        "wrapped_display_count": total_wrapped,
        "fragile_count": total_fragile,
        "finding_count": len(findings),
        "findings": findings,
    }


def render_audit_html(report: dict[str, Any], title: str = "F_Latex Audit Sheet") -> str:
    """Render a compact side-by-side HTML QA contact sheet for math verification."""
    rows = []
    for f in report.get("findings") or []:
        tags = [f["severity"].upper(), f["mode"]]
        if f["wrapped"]:
            tags.append("wrapped")
        if f["fragile"]:
            tags.append("fragile")
        for r in f["repairs"]:
            tags.append(r["kind"])
        badge_cls = "sev-" + f["severity"]
        rows.append(
            f"<tr>"
            f"<td><strong>{html.escape(f['source_id'])}</strong><div class='sub'>{html.escape(f['field'])}</div></td>"
            f"<td><span class='badge {badge_cls}'>{html.escape(' · '.join(tags))}</span></td>"
            f"<td><pre>{html.escape(f['raw'])}</pre></td>"
            f"<td><pre>{html.escape(f['repaired'])}</pre></td>"
            f"</tr>"
        )
    table_body = "\n".join(rows) or '<tr><td colspan="4">No LaTeX repairs or fragile expressions flagged.</td></tr>'
    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        f"<style>"
        f"body{{margin:0 auto;padding:28px 20px;max-width:1100px;font:14px/1.45 system-ui,sans-serif;color:#162d38;background:#fff}}"
        f"h1{{font:600 24px Georgia,serif;margin:0 0 6px}}"
        f".stats{{display:flex;gap:14px;flex-wrap:wrap;margin:14px 0 22px;padding:12px 14px;background:#f3f6f7;border-radius:8px;font-size:13px}}"
        f"table{{border-collapse:collapse;width:100%}}"
        f"th,td{{border-bottom:1px solid #d5e0e4;padding:8px 10px;text-align:left;vertical-align:top}}"
        f"th{{background:#eef2f4;font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:#4a6069}}"
        f"pre{{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.35 ui-monospace,monospace;background:#f9fbfb;padding:6px;border-radius:4px}}"
        f".sub{{color:#637781;font-size:11px}}.badge{{display:inline-block;padding:2px 6px;border-radius:4px;font-size:11px;font-weight:600}}"
        f".sev-high{{background:#fceae8;color:#a13b32}}.sev-medium{{background:#fdf4e3;color:#8a5a10}}.sev-info{{background:#e9f1f4;color:#216b75}}"
        f"</style></head><body>"
        f"<h1>{html.escape(title)}</h1>"
        f"<p class='sub'>Automated F_L verification gate: compare raw source expressions against normalized TeX before print.</p>"
        f"<div class='stats'>"
        f"<span><strong>{report.get('record_count', 0)}</strong> records</span>"
        f"<span><strong>{report.get('total_math_expressions', 0)}</strong> math expressions</span>"
        f"<span><strong>{report.get('repaired_count', 0)}</strong> repaired</span>"
        f"<span><strong>{report.get('wrapped_display_count', 0)}</strong> wrapped wide display</span>"
        f"<span><strong>{report.get('fragile_count', 0)}</strong> fragile commands</span>"
        f"</div>"
        f"<table><thead><tr><th>Problem</th><th>Flags</th><th>Raw Source</th><th>Normalized TeX</th></tr></thead>"
        f"<tbody>{table_body}</tbody></table></body></html>"
    )
