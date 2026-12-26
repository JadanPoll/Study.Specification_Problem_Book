"""Quiet editorial ReportLab PDF renderer (raw-LaTeX fallback).

Used automatically by ``cli.py`` when neither ``tectonic`` nor ``pdflatex`` is
installed, so the compiler always produces a usable, spatially navigable PDF
rather than doing nothing. Features:

- Native PDF sidebar outline / bookmarks (sections + individual problems)
- Section-aware running headers and page numbers
- Clickable Topic x Difficulty / Complexity Matrix right after the cover
- Compact Final Answer Key strip before full worked Reference Answers
- Wrapped monospace code/tests blocks with explicit print truncation notes
- Bidirectional Problem <-> Answer links and Concept Index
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


def _difficulty_bucket(rec: dict[str, Any], comp: float | None, low_t: float, high_t: float) -> str:
    """Assign a transparent Easy / Medium / Hard bucket using source difficulty or heuristic complexity."""
    raw = str(rec.get("difficulty") or "").strip().lower()
    if raw:
        m = re.search(r"(\d+)", raw)
        if m:
            lvl = int(m.group(1))
            if lvl <= 2:
                return "Easy"
            if lvl == 3:
                return "Medium"
            return "Hard"
        if any(w in raw for w in ("easy", "intro", "basic", "elem")):
            return "Easy"
        if any(w in raw for w in ("hard", "adv", "expert", "olymp")):
            return "Hard"
        if "med" in raw or "inter" in raw:
            return "Medium"
    if comp is None:
        return "Medium"
    if comp <= low_t:
        return "Easy"
    if comp >= high_t:
        return "Hard"
    return "Medium"


def _short_answer_preview(rec: dict[str, Any], max_len: int = 44) -> str:
    """Return a concise single-line final answer for the compact Answer Key."""
    ans = str(rec.get("answer") or "").strip()
    if ans:
        # GSM8K-style "#### 42" trailer wins as compact answer.
        if "####" in ans:
            ans = ans.split("####")[-1].strip()
        ans = " ".join(ans.split())
        return ans if len(ans) <= max_len else ans[: max_len - 1] + "…"
    if rec.get("code"):
        return "[reference code]"
    if rec.get("solution"):
        return "[worked solution]"
    return "—"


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
    """Render a spatially navigable problem book PDF using ReportLab."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import inch
        from reportlab.platypus import (
            BaseDocTemplate,
            Flowable,
            Frame,
            HRFlowable,
            PageBreak,
            PageTemplate,
            Paragraph,
            Preformatted,
            Spacer,
            Table,
            TableStyle,
        )
    except ImportError:
        return (
            "skipped: neither tectonic/pdflatex nor reportlab installed "
            "(install with: pip install -r requirements.txt)"
        )

    section_state = {"name": "Overview"}

    class _OutlineBookmark(Flowable):
        """Zero-height flowable that registers a native PDF sidebar bookmark."""

        def __init__(self, key: str, label: str, level: int = 0, section: str | None = None) -> None:
            super().__init__()
            self.key = key
            self.label = label
            self.level = level
            self.section = section
            self.width = 0
            self.height = 0

        def wrap(self, availWidth: float, availHeight: float) -> tuple[float, float]:
            return (0, 0)

        def draw(self) -> None:
            if self.section:
                section_state["name"] = self.section
            self.canv.bookmarkPage(self.key)
            self.canv.addOutlineEntry(self.label, self.key, level=self.level, closed=(self.level == 0))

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
    st_h2 = ParagraphStyle("H2", parent=base["Heading2"], fontName="Times-Bold", fontSize=16, leading=20, textColor=accent, spaceBefore=10, spaceAfter=6, keepWithNext=True)
    st_h3 = ParagraphStyle("H3", parent=base["Heading3"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=ink, spaceBefore=10, spaceAfter=2, keepWithNext=True)
    st_meta = ParagraphStyle("Meta", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=11, textColor=muted, spaceAfter=5, keepWithNext=True)
    st_body = ParagraphStyle("Body", parent=base["Normal"], fontName="Times-Roman", fontSize=10, leading=14, textColor=ink, spaceAfter=5)
    st_label = ParagraphStyle("Label", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=10, textColor=muted, spaceBefore=4, spaceAfter=2, keepWithNext=True)
    st_code = ParagraphStyle("Code", parent=base["Code"], fontName="Courier", fontSize=7.8, leading=10.5, textColor=ink, backColor=paper, borderColor=rule, borderWidth=0.5, borderPadding=6, leftIndent=0, rightIndent=0, spaceAfter=6)
    st_toc = ParagraphStyle("TOC", parent=base["Normal"], fontName="Helvetica", fontSize=10, leading=16, textColor=link_col)
    st_cell = ParagraphStyle("Cell", parent=base["Normal"], fontName="Helvetica", fontSize=8.2, leading=11, textColor=ink)
    st_idx = ParagraphStyle("Idx", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=13, textColor=ink, spaceAfter=3)

    title = str(meta.get("title", "Specification Problem Book"))
    dataset = str(meta.get("dataset", "dataset"))
    core_set = set(curriculum.get("selected_indices") or [])
    inverted_index: dict[str, list[int]] = collections.defaultdict(list)

    # Precompute complexity terciles for Topic x Difficulty matrix.
    sorted_comp = sorted(complexity_scores) if complexity_scores else []
    if len(sorted_comp) >= 3:
        low_t = sorted_comp[len(sorted_comp) // 3]
        high_t = sorted_comp[(2 * len(sorted_comp)) // 3]
    elif sorted_comp:
        low_t, high_t = sorted_comp[0], sorted_comp[-1]
    else:
        low_t, high_t = 0.0, 0.0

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
        short_title = title if len(title) <= 50 else title[:47] + "..."
        canvas.drawString(0.75 * inch, letter[1] - 0.48 * inch, f"{short_title}  ·  {section_state['name']}")
        canvas.drawRightString(letter[0] - 0.75 * inch, 0.48 * inch, f"Page {doc.page}")
        canvas.restoreState()

    story: list[Any] = []

    # --- Cover Page ---
    story.append(_OutlineBookmark("bm_cover", "Cover", level=0, section="Cover"))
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
    tbl = Table(stat_rows, colWidths=[1.6 * inch, 5.4 * inch])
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
    story.append(Spacer(1, 0.30 * inch))
    story.append(HRFlowable(width="100%", thickness=0.6, color=rule, spaceAfter=12))
    story.append(Paragraph("Contents", st_h2))
    story.append(Paragraph('<a href="#matrix" color="#216b75">1. Topic × Difficulty Matrix</a>', st_toc))
    story.append(Paragraph('<a href="#problems" color="#216b75">2. Problems (Bootstrapping Order)</a>', st_toc))
    story.append(Paragraph('<a href="#answer_key" color="#216b75">3. Compact Final Answer Key</a>', st_toc))
    story.append(Paragraph('<a href="#answers" color="#216b75">4. Reference Answers &amp; Code</a>', st_toc))
    story.append(Paragraph('<a href="#concept_index" color="#216b75">5. Concept Index</a>', st_toc))
    story.append(PageBreak())

    # --- Precompute Matrix Data ---
    matrix: dict[str, dict[str, list[int]]] = collections.defaultdict(lambda: {"Easy": [], "Medium": [], "Hard": []})
    for pos, idx in enumerate(reading_order, start=1):
        rec = records[idx]
        topic = str(rec.get("topic") or "General").strip() or "General"
        comp = complexity_scores[idx] if (complexity_scores and idx < len(complexity_scores)) else None
        bucket = _difficulty_bucket(rec, comp, low_t, high_t)
        matrix[topic][bucket].append(pos)

    # --- Topic × Difficulty Matrix Page ---
    story.append(_OutlineBookmark("bm_matrix", "Topic × Difficulty Matrix", level=0, section="Topic Matrix"))
    story.append(Paragraph('<a name="matrix"/>Topic × Difficulty Matrix', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=8))
    story.append(Paragraph(
        "Click any problem number below to jump straight to that pocket. Buckets use source difficulty "
        "labels when supplied, otherwise heuristic complexity terciles.",
        st_meta,
    ))
    story.append(Spacer(1, 0.08 * inch))

    mat_rows: list[list[Any]] = [[
        Paragraph("<b>Topic</b>", st_cell),
        Paragraph("<b>Easy</b>", st_cell),
        Paragraph("<b>Medium</b>", st_cell),
        Paragraph("<b>Hard</b>", st_cell),
    ]]
    for topic in sorted(matrix, key=str.casefold):
        row_cells: list[Any] = [Paragraph(_xml_esc(topic), st_cell)]
        for bucket in ("Easy", "Medium", "Hard"):
            nums = matrix[topic][bucket]
            if nums:
                links = ", ".join(f'<a href="#q{n}" color="#216b75">{n}</a>' for n in nums[:18])
                if len(nums) > 18:
                    links += f" (+{len(nums) - 18})"
                row_cells.append(Paragraph(links, st_cell))
            else:
                row_cells.append(Paragraph('<font color="#9aaab0">—</font>', st_cell))
        mat_rows.append(row_cells)

    mtbl = Table(mat_rows, colWidths=[2.35 * inch, 1.55 * inch, 1.55 * inch, 1.55 * inch], repeatRows=1)
    mtbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), paper),
        ("GRID", (0, 0), (-1, -1), 0.5, rule),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(mtbl)
    story.append(PageBreak())

    # --- Problems ---
    story.append(_OutlineBookmark("bm_problems", "Problems", level=0, section="Problems"))
    story.append(Paragraph('<a name="problems"/>Problems', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=10))

    answer_entries: list[tuple[int, str, dict[str, Any]]] = []

    for pos, idx in enumerate(reading_order, start=1):
        rec = records[idx]
        pid = str(rec.get("source_id", idx))
        if concepts_by_index and idx < len(concepts_by_index):
            for ck in concepts_by_index[idx]:
                inverted_index[ck].append(pos)

        story.append(_OutlineBookmark(f"bm_q{pos}", f"Problem {pos} ({pid})", level=1, section="Problems"))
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

        assets = [str(a).strip() for a in (rec.get("assets") or []) if str(a).strip().startswith("https://")]

        def _link_images(text: str) -> str:
            markup = _prose_markup(text)
            if not assets:
                return markup
            def _sub(m: re.Match[str]) -> str:
                n = int(m.group(1))
                if 1 <= n <= len(assets):
                    return f'<a href="{html.escape(assets[n - 1], quote=True)}" color="#216b75">[Diagram {n} ↗]</a>'
                return m.group(0)
            return re.sub(r"&lt;image_(\d+)&gt;", _sub, markup)

        raw_prob = str(rec.get("problem") or "")
        if _looks_like_code(raw_prob):
            story.append(Preformatted(_wrap_code(raw_prob.rstrip()), st_code))
        else:
            story.append(Paragraph(_link_images(raw_prob), st_body))

        if rec.get("support"):
            story.append(Paragraph("SUPPORT", st_label))
            story.append(Paragraph(_link_images(str(rec["support"])), st_body))

        if assets:
            diag_links = "  ·  ".join(
                f'<a href="{html.escape(url, quote=True)}" color="#216b75">Diagram {i} ↗</a>'
                for i, url in enumerate(assets, start=1)
            )
            story.append(Paragraph(f"<b>DIAGRAMS:</b>  {diag_links}", st_meta))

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

    # --- Compact Final Answer Key ---
    story.append(PageBreak())
    story.append(_OutlineBookmark("bm_answer_key", "Final Answer Key", level=0, section="Answer Key"))
    story.append(Paragraph('<a name="answer_key"/>Compact Final Answer Key', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=8))
    story.append(Paragraph(
        "Check final answers here without spoiling worked derivations. Click any number to open the full solution.",
        st_meta,
    ))
    story.append(Spacer(1, 0.08 * inch))

    if not answer_entries:
        story.append(Paragraph("No reference answers mapped.", st_body))
    else:
        key_rows: list[list[Any]] = []
        cols = 2
        items_cells = [
            Paragraph(
                f'<b><a href="#a{pos}" color="#216b75">{pos}.</a></b>  {_xml_esc(_short_answer_preview(rec))}',
                st_cell,
            )
            for pos, _, rec in answer_entries
        ]
        while len(items_cells) % cols:
            items_cells.append(Paragraph("", st_cell))
        for i in range(0, len(items_cells), cols):
            key_rows.append(items_cells[i : i + cols])
        ktbl = Table(key_rows, colWidths=[3.5 * inch, 3.5 * inch])
        ktbl.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.4, rule),
            ("BACKGROUND", (0, 0), (-1, -1), colors.white),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ]))
        story.append(ktbl)

    # --- Reference Answers ---
    story.append(PageBreak())
    story.append(_OutlineBookmark("bm_answers", "Reference Answers", level=0, section="Reference Answers"))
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
    story.append(_OutlineBookmark("bm_index", "Concept Index", level=0, section="Concept Index"))
    story.append(Paragraph('<a name="concept_index"/>Concept Index', st_h2))
    story.append(HRFlowable(width="100%", thickness=0.8, color=accent, spaceAfter=10))
    if not inverted_index:
        story.append(Paragraph("No concepts indexed.", st_body))
    else:
        for ck in sorted(inverted_index, key=str.casefold):
            links = ", ".join(f'<a href="#q{p}" color="#216b75">{p}</a>' for p in inverted_index[ck])
            story.append(Paragraph(f"<b>{_xml_esc(ck)}</b> — {links}", st_idx))

    frame = Frame(
        0.75 * inch,
        0.72 * inch,
        letter[0] - 1.5 * inch,
        letter[1] - 1.5 * inch,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="main",
    )
    doc = BaseDocTemplate(
        str(out_file),
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.78 * inch,
        bottomMargin=0.72 * inch,
        title=title,
        author="Specification Problem Book Compiler",
    )
    doc.addPageTemplates([PageTemplate(id="book", frames=[frame], onPageEnd=draw_chrome)])
    doc.build(story)
    return "compiled-reportlab-raw-tex (install tectonic or pdflatex for typeset TeX math)"
