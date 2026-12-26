"""Quiet editorial ReportLab PDF renderer (raw-LaTeX fallback).

Used automatically by ``cli.py`` when neither ``tectonic`` nor ``pdflatex`` is
installed, so the compiler always produces a usable, navigable PDF rather than
doing nothing. Raw LaTeX notation is preserved verbatim and disclosed clearly
on the cover page.
"""
from __future__ import annotations

import collections
import html
import pathlib
import re
from typing import Any


def _looks_like_code(text: str) -> bool:
    s = str(text or "")
    return ("\n" in s) and ("def " in s or "return " in s or "class " in s or "import " in s)


def _xml_esc(text: str) -> str:
    """Escape text for ReportLab Paragraph XML markup safely."""
    return html.escape(str(text or ""), quote=False)


def _prose_markup(text: str) -> str:
    return _xml_esc(text).replace("\r\n", "\n").replace("\n", "<br/>")


def _wrap_code(text: str, width: int = 90, max_lines: int | None = None) -> str:
    """Wrap overly wide code/test lines so Preformatted blocks stay within margins."""
    out: list[str] = []
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if len(line) <= width:
            out.append(line)
            continue
        indent = len(line) - len(line.lstrip(" "))
        prefix = " " * min(indent + 2, 16)
        cur = line
        while len(cur) > width:
            split_at = cur.rfind(" ", width // 2, width)
            if split_at <= 0:
                split_at = cur.rfind(",", width // 2, width)
                if split_at > 0:
                    split_at += 1
            if split_at <= 0:
                split_at = width
            out.append(cur[:split_at].rstrip())
            rest = cur[split_at:].lstrip()
            cur = prefix + rest
        if cur.strip():
            out.append(cur)
    if max_lines is not None and len(out) > max_lines:
        omitted = len(out) - max_lines
        out = out[:max_lines] + [f"... [{omitted} additional line(s) omitted for print; see book.html or source dataset]"]
    return "\n".join(out)


def render_pdf(
    out_path: str | pathlib.Path,
    meta: dict[str, Any],
    records: list[dict[str, Any]],
    reading_order: list[int],
    curriculum: dict[str, Any],
    concepts_by_index: list[list[str]] | None = None,
    complexity_scores: list[float] | None = None,
    audit_report: dict[str, Any] | None = None,
) -> str:
    """Render a navigable problem book PDF using ReportLab.

    Returns a short status string. If ReportLab is not installed, returns an
    actionable install prompt instead of failing silently.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            HRFlowable,
            PageBreak,
            Paragraph,
            Preformatted,
            SimpleDocTemplate,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError:
        return (
            "skipped: neither tectonic/pdflatex nor reportlab installed "
            "(install with: pip install -r requirements.txt)"
        )

    out_file = pathlib.Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    accent = colors.HexColor("#183d49")
    link_col = colors.HexColor("#216b75")
    ink = colors.HexColor("#162d38")
    muted = colors.HexColor("#536b75")
    rule = colors.HexColor("#d5e0e4")
    paper = colors.HexColor("#f3f6f7")
    warn = colors.HexColor("#845232")

    base = getSampleStyleSheet()
    st_eyebrow = ParagraphStyle("Eyebrow", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=11, textColor=muted, spaceAfter=10)
    st_title = ParagraphStyle("BookTitle", parent=base["Title"], fontName="Times-Bold", fontSize=26, leading=30, textColor=ink, alignment=0, spaceAfter=10)
    st_sub = ParagraphStyle("Sub", parent=base["Normal"], fontName="Times-Roman", fontSize=12.5, leading=17, textColor=colors.HexColor("#2c4652"), spaceAfter=12)
    st_note = ParagraphStyle("Note", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, leading=12.5, textColor=warn, spaceBefore=10, spaceAfter=10)
    st_h2 = ParagraphStyle("H2", parent=base["Heading2"], fontName="Times-Bold", fontSize=16, leading=20, textColor=accent, spaceBefore=12, spaceAfter=6, keepWithNext=True)
    st_h3 = ParagraphStyle("H3", parent=base["Heading3"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=ink, spaceBefore=10, spaceAfter=2, keepWithNext=True)
    st_meta = ParagraphStyle("Meta", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=11, textColor=muted, spaceAfter=5, keepWithNext=True)
    st_body = ParagraphStyle("Body", parent=base["Normal"], fontName="Times-Roman", fontSize=10, leading=14, textColor=ink, spaceAfter=5)
    st_label = ParagraphStyle("Label", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=muted, spaceBefore=4, spaceAfter=2, keepWithNext=True)
    st_code = ParagraphStyle("Code", parent=base["Code"], fontName="Courier", fontSize=7.8, leading=10.5, textColor=ink, backColor=paper, borderColor=rule, borderWidth=0.5, borderPadding=6, leftIndent=0, rightIndent=0, spaceAfter=6)
    st_toc = ParagraphStyle("TOC", parent=base["Normal"], fontName="Helvetica", fontSize=10, leading=16, textColor=link_col)
    st_idx = ParagraphStyle("Idx", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=13, textColor=ink, spaceAfter=3)

    title = str(meta.get("title", "Specification Problem Book"))
    dataset = str(meta.get("dataset", "dataset"))
    core_set = set(curriculum.get("selected_indices") or [])
    inverted_index: dict[str, list[int]] = collections.defaultdict(list)

    def draw_chrome(canvas: Any, doc: Any) -> None:
        if doc.page == 1:
            canvas.saveState()
            canvas.setFillColor(accent)
            canvas.rect(0.75 * inch, letter[1] - 1.1 * inch, letter[0] - 1.5 * inch, 3, fill=1, stroke=0)
            canvas.restoreState()
            return
        canvas.saveState()
        canvas.setStrokeColor(rule)
        canvas.setLineWidth(0.5)
        canvas.line(0.75 * inch, letter[1] - 0.58 * inch, letter[0] - 0.75 * inch, letter[1] - 0.58 * inch)
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(muted)
        short_title = title if len(title) <= 68 else title[:65] + "..."
        canvas.drawString(0.75 * inch, letter[1] - 0.48 * inch, short_title)
        canvas.drawRightString(letter[0] - 0.75 * inch, 0.48 * inch, f"Page {doc.page}")
        canvas.restoreState()

    story: list[Any] = []

    # --- Cover Page ---
    story.append(Spacer(1, 0.65 * inch))
    story.append(Paragraph("SPECIFICATION PROBLEM BOOK  ·  RAW-TEX REPORTLAB EDITION", st_eyebrow))
    story.append(Paragraph(_xml_esc(title), st_title))
    story.append(Paragraph(
        f"{len(records)} problems  ·  {curriculum.get('selected_count', 0)} spanning-core problems  "
        f"({curriculum.get('coverage_fraction', 0.0) * 100:.1f}% feature coverage)",
        st_sub,
    ))
    story.append(Spacer(1, 0.12 * inch))
    stat_rows = [
        ["Dataset", dataset],
        ["Problems", str(len(records))],
        ["Spanning Core", f"{curriculum.get('selected_count', 0)} ({curriculum.get('mode', 'coverage')})"],
        ["F_Latex Audit", f"{(audit_report or {}).get('total_math_expressions', 0)} math exprs · {(audit_report or {}).get('finding_count', 0)} flagged"],
    ]
    tbl = Table(stat_rows, colWidths=[1.6 * inch, 4.9 * inch])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), paper),
        ("TEXTCOLOR", (0, 0), (0, -1), accent),
        ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
        ("FONTNAME", (1, 0), (1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("TEXTCOLOR", (1, 0), (1, -1), ink),
        ("GRID", (0, 0), (-1, -1), 0.5, rule),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 0.28 * inch))
    story.append(Paragraph(
        "Note: Neither tectonic nor pdflatex was available on the build machine, so this PDF was "
        "generated via the built-in ReportLab fallback renderer. Source LaTeX notation is preserved "
        "verbatim rather than skipped. For full typeset mathematics, install tectonic or pdflatex and "
        "recompile book.tex.",
        st_note,
    ))
    story.append(Spacer(1, 0.35 * inch))
    story.append(HRFlowable(width="100%", thickness=0.6, color=rule, spaceAfter=12))
    story.append(Paragraph("Contents", st_h2))
    story.append(Paragraph('<a href="#problems" color="#216b75">1. Problems (Bootstrapping Order)</a>', st_toc))
    story.append(Paragraph('<a href="#answers" color="#216b75">2. Reference Answers &amp; Code</a>', st_toc))
    story.append(Paragraph('<a href="#concept_index" color="#216b75">3. Concept Index</a>', st_toc))
    story.append(PageBreak())

    # --- Problems ---
    story.append(Paragraph('<a name="problems"/>Problems', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=10))

    answer_entries: list[tuple[int, str, dict[str, Any]]] = []

    for pos, idx in enumerate(reading_order, start=1):
        rec = records[idx]
        pid = str(rec.get("source_id", idx))
        if concepts_by_index and idx < len(concepts_by_index):
            for ck in concepts_by_index[idx]:
                inverted_index[ck].append(pos)

        badge = '  <font size="7.5" color="#183d49">[SPANNING CORE]</font>' if idx in core_set else ""
        story.append(Paragraph(
            f'<a name="q{pos}"/>Problem {pos}  '
            f'<font size="8.5" color="#637781">({_xml_esc(pid)})</font>{badge}',
            st_h3,
        ))
        meta_bits = [f"Source row {rec.get('provenance', {}).get('row', idx)}"]
        if rec.get("topic"):
            meta_bits.append(str(rec["topic"]))
        if complexity_scores and idx < len(complexity_scores):
            meta_bits.append(f"complexity {complexity_scores[idx]:.1f}")
        has_ans = bool(rec.get("solution") or rec.get("answer") or rec.get("code"))
        meta_line = _xml_esc("  ·  ".join(meta_bits))
        if has_ans:
            meta_line += f'  ·  <a href="#a{pos}" color="#216b75">Answer</a>'
            answer_entries.append((pos, pid, rec))
        story.append(Paragraph(meta_line, st_meta))

        raw_prob = str(rec.get("problem") or "")
        if _looks_like_code(raw_prob):
            story.append(Preformatted(raw_prob.rstrip(), st_code))
        else:
            story.append(Paragraph(_prose_markup(raw_prob), st_body))

        if rec.get("support"):
            story.append(Paragraph("SUPPORT", st_label))
            story.append(Paragraph(_prose_markup(str(rec["support"])), st_body))

        if rec.get("choices"):
            lines = [ln for c in rec["choices"] for ln in str(c).splitlines() if ln.strip()]
            labeled = "\n".join(
                ln if re.match(r"^[A-Z0-9]+\.\s", ln) else (f"{chr(65 + i)}. {ln}" if i < 26 else f"{i + 1}. {ln}")
                for i, ln in enumerate(lines)
            )
            story.append(Paragraph("CHOICES", st_label))
            story.append(Preformatted(_wrap_code(labeled), st_code))

        if rec.get("tests"):
            story.append(Paragraph("TESTS", st_label))
            story.append(Preformatted(_wrap_code("\n".join(str(t) for t in rec["tests"]), max_lines=36), st_code))

        story.append(HRFlowable(width="100%", thickness=0.4, color=rule, spaceBefore=4, spaceAfter=6))

    # --- Reference Answers ---
    story.append(PageBreak())
    story.append(Paragraph('<a name="answers"/>Reference Answers', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=10))

    if not answer_entries:
        story.append(Paragraph("No reference answers mapped.", st_body))
    else:
        for pos, pid, rec in answer_entries:
            story.append(Paragraph(
                f'<a name="a{pos}"/>Answer {pos}  '
                f'<font size="8.5" color="#637781">({_xml_esc(pid)})</font>',
                st_h3,
            ))
            story.append(Paragraph(f'<a href="#q{pos}" color="#216b75">Return to Problem {pos}</a>', st_meta))
            if rec.get("answer"):
                story.append(Paragraph(f"<b>Final answer:</b> {_prose_markup(str(rec['answer']))}", st_body))
            if rec.get("solution"):
                raw_sol = str(rec["solution"])
                if _looks_like_code(raw_sol):
                    story.append(Preformatted(_wrap_code(raw_sol.rstrip()), st_code))
                else:
                    story.append(Paragraph(_prose_markup(raw_sol), st_body))
            if rec.get("code"):
                story.append(Paragraph("REFERENCE CODE", st_label))
                story.append(Preformatted(_wrap_code(str(rec["code"]).rstrip()), st_code))
            story.append(HRFlowable(width="100%", thickness=0.4, color=rule, spaceBefore=4, spaceAfter=6))

    # --- Concept Index ---
    story.append(PageBreak())
    story.append(Paragraph('<a name="concept_index"/>Concept Index', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=10))
    if not inverted_index:
        story.append(Paragraph("No concepts indexed.", st_body))
    else:
        for ck in sorted(inverted_index, key=str.casefold):
            links = ", ".join(f'<a href="#q{p}" color="#216b75">{p}</a>' for p in inverted_index[ck])
            story.append(Paragraph(f"<b>{_xml_esc(ck)}</b> — {links}", st_idx))

    doc = SimpleDocTemplate(
        str(out_file),
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.78 * inch,
        bottomMargin=0.72 * inch,
        title=title,
        author="Specification Problem Book Compiler",
    )
    doc.build(story, onFirstPage=draw_chrome, onLaterPages=draw_chrome)
    return "compiled-reportlab-raw-tex (install tectonic or pdflatex for typeset TeX math)"
