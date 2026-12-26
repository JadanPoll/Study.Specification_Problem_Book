"""Unified Book Compiler CLI for Specification Problem Book.

Usage:
  python3 -m pbg_minimal.cli build --input data.json --out out/ [--recipe recipe.json] [--wiki-graph graph.json] [--curriculum-budget 20]
  python3 -m pbg_minimal.cli audit --input data.json --out out/
  python3 -m pbg_minimal.cli cross-link --inputs ed1.json ed2.json --out out/
  python3 -m pbg_minimal.cli sanitize-validation --dir validation/
"""
from __future__ import annotations

import argparse
import collections
import html
import json
import pathlib
import shutil
import subprocess
import sys
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from concepts import lift, strong  # noqa: E402
from cross_link import link_editions, load_edition_file, render_cross_links_html  # noqa: E402
from dag import (  # noqa: E402
    build_concept_dag,
    build_formula_index,
    disambiguate_by_cooccurrence,
    load_wiki_graph,
    match_formulas,
    order_problems_by_dag,
    render_knowledge_map_svg,
)
from entropy import cluster_drill_variants, estimate_complexity, select_spanning_curriculum  # noqa: E402
from glossary import build_margin_glossary, render_margin_callout_html, render_margin_callout_tex  # noqa: E402
from latex_audit import audit_records, render_audit_html  # noqa: E402
from recipe import load_bundle  # noqa: E402
from tex_layout import sanitize_tex_block, sanitize_validation_report  # noqa: E402
from wikipedia import phrase_pattern  # noqa: E402


def _extract_concepts_by_index(
    records: list[dict[str, Any]],
    wiki_graph: dict[str, Any] | None,
) -> list[list[str]]:
    """Assign evidenced concept keys (and optional wiki page IDs) to each record.

    Combines three deterministic, zero-LLM signals:
    1) ``wikipedia.phrase_pattern()`` word-boundary title matching.
    2) IDF-weighted LaTeX operator skeleton matching against cached formulas.
    3) 1-hop neighbor co-occurrence disambiguation for polysemous titles.
    """
    pages = (wiki_graph or {}).get("pages") or {}
    formula_idx = build_formula_index(wiki_graph)
    title_patterns: list[tuple[Any, str]] = []
    title_to_id: dict[str, str] = {}
    for pid, p in pages.items():
        title = str(p.get("title") or "").strip()
        if not title:
            continue
        title_to_id[title.casefold()] = pid
        if len(title) >= 4:
            pat = phrase_pattern(title)
            if pat is not None:
                title_patterns.append((pat, pid))

    out: list[list[str]] = []
    for rec in records:
        ir = lift({"problem": rec.get("problem", ""), "solution": rec.get("solution", "")})
        keys = set(strong(ir))
        # Programming prompts routinely say "function" or contain "def ", which
        # is not the mathematical concept Algebra > Functions.
        if (rec.get("code") or rec.get("tests")) and "functions" in keys:
            prob_low = str(rec.get("problem") or "").casefold()
            if "write a function" in prob_low or "write a python function" in prob_low or "def " in prob_low:
                keys.discard("functions")
        topic = str(rec.get("topic") or "").strip()
        if topic:
            wiki_id = title_to_id.get(topic.casefold())
            keys.add(wiki_id or topic)
        haystack = f"{rec.get('problem', '')}\n{rec.get('solution', '')}"
        for pat, pid in title_patterns:
            if pat.search(haystack):
                keys.add(pid)
        for hit in match_formulas(haystack, formula_idx):
            keys.add(hit["page_id"])
        keys, _ = disambiguate_by_cooccurrence(keys, wiki_graph)
        out.append(sorted(keys))
    return out


def _looks_like_code(text: str) -> bool:
    s = str(text or "")
    return ("\n" in s) and ("def " in s or "return " in s or "class " in s or "import " in s)


def _render_book_html(
    meta: dict[str, Any],
    records: list[dict[str, Any]],
    reading_order: list[int],
    curriculum: dict[str, Any],
    glossary: dict[str, Any],
    svg_map: str,
    concepts_by_index: list[list[str]] | None = None,
    complexity_scores: list[float] | None = None,
    audit_report: dict[str, Any] | None = None,
) -> str:
    """Render a quiet, printable static HTML edition with margin glossaries and concept index."""
    title = str(meta.get("title", "Specification Problem Book"))
    core_set = set(curriculum.get("selected_indices") or [])
    by_idx_gloss = glossary.get("by_problem_index") or {}
    inverted_index: dict[str, list[int]] = collections.defaultdict(list)

    articles = []
    answers = []
    for pos, idx in enumerate(reading_order, start=1):
        rec = records[idx]
        pid = str(rec.get("source_id", idx))
        badge = '<span class="core-badge">Spanning Core</span>' if idx in core_set else ""
        comp_val = complexity_scores[idx] if (complexity_scores and idx < len(complexity_scores)) else None
        comp_meta = f" · complexity {comp_val:.1f}" if comp_val is not None else ""
        notes = "".join(render_margin_callout_html(e) for e in by_idx_gloss.get(str(idx), []))
        topic_line = f" · {html.escape(rec['topic'])}" if rec.get("topic") else ""
        has_ans = bool(rec.get("solution") or rec.get("answer") or rec.get("code"))
        ans_link = f' · <a href="#a{pos}">Answer</a>' if has_ans else ""
        if concepts_by_index and idx < len(concepts_by_index):
            for c_key in concepts_by_index[idx]:
                inverted_index[c_key].append(pos)
        raw_prob = rec.get("problem", "")
        prob_html = (
            f'<pre class="code-block">{html.escape(raw_prob)}</pre>'
            if _looks_like_code(raw_prob)
            else f'<div class="body">{html.escape(raw_prob).replace(chr(10), "<br>")}</div>'
        )
        extra_prob_parts = []
        if rec.get("support"):
            extra_prob_parts.append(f'<div class="meta-block"><strong>Support:</strong> {html.escape(rec["support"]).replace(chr(10), "<br>")}</div>')
        if rec.get("choices"):
            import re as _re
            lines = [ln for c in rec["choices"] for ln in str(c).splitlines() if ln.strip()]
            labeled = "\n".join(
                ln if _re.match(r"^[A-Z0-9]+\.\s", ln) else (f"{chr(65 + i)}. {ln}" if i < 26 else f"{i + 1}. {ln}")
                for i, ln in enumerate(lines)
            )
            extra_prob_parts.append(f'<div class="block-label">Choices</div><pre class="code-block">{html.escape(labeled)}</pre>')
        if rec.get("assets"):
            imgs = []
            for asset in rec["assets"]:
                s = str(asset).strip()
                if s.startswith("https://"):
                    imgs.append(f'<img class="problem-asset" loading="lazy" referrerpolicy="no-referrer" src="{html.escape(s)}" alt="Problem diagram">')
            if imgs:
                extra_prob_parts.append(f'<div class="asset-wrap">{"".join(imgs)}</div>')
        if rec.get("tests"):
            tests_txt = "\n".join(str(t) for t in rec["tests"])
            extra_prob_parts.append(f'<div class="block-label">Tests</div><pre class="code-block">{html.escape(tests_txt)}</pre>')
        articles.append(
            f'<article id="q{pos}" class="problem-row">'
            f'<div class="problem-main">'
            f'<h3>Problem {pos} <span class="pid">({html.escape(pid)})</span> {badge}</h3>'
            f'<div class="meta">Source row {rec.get("provenance", {}).get("row", idx)}{topic_line}{comp_meta}{ans_link}</div>'
            f'{prob_html}'
            f'{"".join(extra_prob_parts)}'
            f'</div>'
            f'<div class="problem-margin">{notes}</div>'
            f'</article>'
        )
        if has_ans:
            raw_sol = rec.get("solution", "")
            sol_block = (
                f'<pre class="code-block">{html.escape(raw_sol)}</pre>'
                if raw_sol and _looks_like_code(raw_sol)
                else (f"<div class='body'>{html.escape(raw_sol).replace(chr(10), '<br>')}</div>" if raw_sol else "")
            )
            code_html = (
                f'<div class="block-label">Reference Code</div><pre class="code-block">{html.escape(rec["code"])}</pre>'
                if rec.get("code") else ""
            )
            fin_html = f'<div class="final-ans"><strong>Final answer:</strong> {html.escape(rec["answer"]).replace(chr(10), "<br>")}</div>' if rec.get("answer") else ""
            answers.append(
                f'<article id="a{pos}" class="answer-row">'
                f'<h3>Answer {pos} <span class="pid">({html.escape(pid)})</span></h3>'
                f'<div class="meta"><a href="#q{pos}">Return to problem</a></div>'
                f'{fin_html}{sol_block}{code_html}</article>'
            )

    index_items = []
    for c_key in sorted(inverted_index, key=str.casefold):
        links = ", ".join(f'<a href="#q{p}">{p}</a>' for p in inverted_index[c_key])
        index_items.append(f'<li><strong>{html.escape(c_key)}</strong> — {links}</li>')
    index_html = f'<ul class="concept-index">{"".join(index_items)}</ul>' if index_items else '<p class="meta">No concepts indexed.</p>'

    repaired_note = ""
    if audit_report and audit_report.get("repaired_count", 0) > 0:
        repaired_note = f" · {audit_report['repaired_count']} math expression(s) normalized (see F_Latex Audit)"

    return (
        f"<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        f"<style>"
        f"*{{box-sizing:border-box}}"
        f"body{{margin:0 auto;padding:32px 22px;max-width:1040px;color:#162d38;background:#fff;font:16px/1.55 Georgia,serif}}"
        f"a{{color:#216b75}}h1{{font-size:2.1em;margin:0 0 8px}}h2{{border-bottom:1px solid #b5c6cc;padding-bottom:6px;margin-top:42px}}"
        f"h3{{margin:0 0 4px;font:600 17px system-ui,sans-serif}}.pid{{color:#637781;font-weight:400;font-size:13px}}"
        f".meta{{font:12px/1.4 system-ui,sans-serif;color:#536b75;margin-bottom:8px}}"
        f".cover{{padding:24px 0 32px;border-bottom:1px solid #d5e0e4}}"
        f".core-badge{{display:inline-block;margin-left:6px;padding:1px 6px;border-radius:4px;background:#183d49;color:#fff;font:600 10px/1.6 system-ui,sans-serif;vertical-align:middle}}"
        f".map-wrap{{margin:24px 0;overflow-x:auto}}"
        f".problem-row{{display:grid;grid-template-columns:minmax(0,2.2fr) minmax(200px,1fr);gap:24px;padding:16px 0;border-bottom:1px solid #e1e7e9}}"
        f".problem-margin{{font:12px/1.45 system-ui,sans-serif;color:#4a6069}}"
        f".margin-note{{border-left:2px solid #9bb0b8;padding:4px 0 4px 10px;margin-bottom:10px}}"
        f".mg-sections{{color:#637781;font-size:11px;margin:2px 0}}.mg-formula code{{font:11px/1.3 ui-monospace,monospace;word-break:break-word}}"
        f".answer-row{{padding:14px 0;border-bottom:1px solid #e1e7e9}}.final-ans{{margin-bottom:6px}}"
        f".concept-index{{columns:2 260px;column-gap:28px;font:13px/1.7 system-ui,sans-serif;padding-left:18px}}"
        f".code-block{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f6f7;border:1px solid #dce5e7;border-radius:6px;padding:10px 12px;font:12.5px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;margin:6px 0 0}}"
        f".block-label{{font:600 11px/1.4 system-ui,sans-serif;text-transform:uppercase;letter-spacing:.05em;color:#536b75;margin-top:10px}}"
        f".meta-block{{margin-top:8px;font-size:14px;color:#2c4652}}"
        f".problem-asset{{max-width:100%;max-height:420px;display:block;margin-top:8px;border:1px solid #dce5e7;border-radius:6px}}"
        f"@media(max-width:780px){{.problem-row{{grid-template-columns:1fr}}}}"
        f"@media print{{body{{max-width:none;padding:0;font-size:10.5pt}}.cover{{break-after:page}}#answers{{break-before:page}}.problem-row,.answer-row{{break-inside:avoid}}a{{text-decoration:none}}}}"
        f"</style></head><body>"
        f"<header class='cover'><small class='meta'>SPECIFICATION PROBLEM BOOK · UNIFIED COMPILER</small>"
        f"<h1>{html.escape(title)}</h1>"
        f"<p>{len(records)} problems · {curriculum.get('selected_count', 0)} spanning-core problems "
        f"({curriculum.get('coverage_fraction', 0.0) * 100:.1f}% feature coverage){repaired_note}</p>"
        f"<p class='meta'>Dataset: {html.escape(str(meta.get('dataset', '')))} · "
        f"Source IDs and original claims preserved. Ordered by link DAG, easy → hard heuristic within each layer.</p>"
        f"<nav class='meta'><a href='#knowledge-map'>Knowledge Map</a> · <a href='#problems'>Problems</a> · "
        f"<a href='#answers'>Reference Answers</a> · <a href='#concept-index'>Concept Index</a> · <a href='f_latex_audit.html'>F_Latex Audit</a></nav></header>"
        f"<section id='knowledge-map'><h2>Knowledge Map</h2><div class='map-wrap'>{svg_map}</div></section>"
        f"<section id='problems'><h2>Problems (Bootstrapping Order)</h2>{''.join(articles)}</section>"
        f"<section id='answers'><h2>Reference Answers</h2>{''.join(answers) or '<p>No reference answers supplied.</p>'}</section>"
        f"<section id='concept-index'><h2>Concept Index</h2>{index_html}</section>"
        f"</body></html>"
    )


def _render_book_tex(
    meta: dict[str, Any],
    records: list[dict[str, Any]],
    reading_order: list[int],
    glossary: dict[str, Any],
) -> tuple[str, dict[str, int]]:
    """Render a LaTeX edition with overfull-box guards and margin glossaries."""
    def esc(s: str) -> str:
        import re as _re
        text = str(s).replace("？", "?").replace("Å", r"\text{\AA}")
        text = _re.sub(
            r"\[asy\][\s\S]*?\[/asy\]",
            lambda _m: r"\par{\small\color{gray}[Asymptote diagram omitted in TeX edition; see source dataset.]}\par",
            text,
            flags=_re.I,
        )
        # Escape lone currency '$' (odd count of unescaped '$') when immediately followed by a digit.
        unescaped_dollars = list(_re.finditer(r"(?<!\\)\$", text))
        if len(unescaped_dollars) % 2 == 1:
            text = _re.sub(r"(?<!\\)\$(?=\d[\d,]*(?:\.\d+)?\b)", r"\\$", text)
        text = _re.sub(r"(?<!\\)&", r"\\&", text)
        text = _re.sub(r"(?<!\\)#", r"\\#", text)
        text = _re.sub(r"(?<!\\)%", r"\\%", text)
        return text

    def esc_id(s: str) -> str:
        return esc(s).replace("_", r"\_\allowbreak{}")

    title = esc_id(str(meta.get("title", "Specification Problem Book")))
    by_idx_gloss = glossary.get("by_problem_index") or {}
    total_repairs = 0
    total_wrapped = 0
    total_breaks = 0

    parts = [
        r"\documentclass[10pt]{article}",
        r"\usepackage[margin=0.8in,marginparwidth=1.35in]{geometry}",
        r"\usepackage{amsmath,amssymb,amsfonts,mathrsfs,mathtools,hyperref,microtype,xcolor}",
        r"\setlength{\parindent}{0pt}",
        r"\emergencystretch=1.5em",
        rf"\title{{{title}}}",
        r"\date{}",
        r"\begin{document}\maketitle\tableofcontents\newpage",
    ]
    for pos, idx in enumerate(reading_order, start=1):
        rec = records[idx]
        sanitized = sanitize_tex_block(esc(rec.get("problem", "")))
        total_repairs += len(sanitized["repairs"])
        total_wrapped += sanitized["wrapped_display_count"]
        total_breaks += sanitized["soft_break_count"]
        margin_tex = " ".join(render_margin_callout_tex(e) for e in by_idx_gloss.get(str(idx), [])[:1])
        parts.append(
            f"\\subsection*{{Problem {pos} ({esc_id(str(rec.get('source_id', idx)))})}}\n"
            f"{margin_tex}{sanitized['text']}\n\\par\\medskip\n"
        )
    parts.append(r"\end{document}" + "\n")
    return "".join(parts), {
        "repairs": total_repairs,
        "wrapped_display_math": total_wrapped,
        "soft_breaks": total_breaks,
    }


def _try_compile_pdf(
    tex_path: pathlib.Path,
    out_dir: pathlib.Path,
    meta: dict[str, Any] | None = None,
    records: list[dict[str, Any]] | None = None,
    reading_order: list[int] | None = None,
    curriculum: dict[str, Any] | None = None,
    concepts_by_index: list[list[str]] | None = None,
    complexity_scores: list[float] | None = None,
    audit_report: dict[str, Any] | None = None,
) -> str:
    """Compile PDF via tectonic/pdflatex if available, else ReportLab raw-TeX fallback."""
    def _fallback(reason: str) -> str:
        if records is not None and reading_order is not None and curriculum is not None and meta is not None:
            from pdf_fallback import render_pdf
            status = render_pdf(
                out_dir / "book.pdf",
                meta=meta,
                records=records,
                reading_order=reading_order,
                curriculum=curriculum,
                concepts_by_index=concepts_by_index,
                complexity_scores=complexity_scores,
                audit_report=audit_report,
            )
            return f"{status} [{reason}]"
        return f"skipped: {reason}"

    if shutil.which("tectonic"):
        cmd = ["tectonic", "--outdir", str(out_dir), str(tex_path)]
    elif shutil.which("pdflatex"):
        cmd = ["pdflatex", "-interaction=nonstopmode", "-halt-on-error", "-output-directory", str(out_dir), str(tex_path)]
    else:
        return _fallback("no tectonic/pdflatex installed")
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
    if res.returncode == 0:
        return "compiled"
    (out_dir / "latex_error.log").write_bytes(res.stdout)
    return _fallback("tex failed; see latex_error.log")


def cmd_build(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle = load_bundle(args.input, args.recipe, args.title)
    records = bundle["records"]
    meta = bundle["meta"]
    wiki_graph = load_wiki_graph(args.wiki_graph)

    concepts_by_index = _extract_concepts_by_index(records, wiki_graph)
    complexity_scores = [
        estimate_complexity(rec, concepts_by_index[i])
        for i, rec in enumerate(records)
    ]
    concept_counts = collections.Counter(c for cs in concepts_by_index for c in cs)
    dag = build_concept_dag(wiki_graph, dict(concept_counts))
    reading_order = order_problems_by_dag(records, concepts_by_index, dag, complexity_scores=complexity_scores)
    clusters = cluster_drill_variants(records, threshold=args.cluster_threshold)
    curriculum = select_spanning_curriculum(
        records,
        budget=args.curriculum_budget,
        concepts_by_index=concepts_by_index,
        mode="facility_location",
    )
    glossary = build_margin_glossary(wiki_graph, concepts_by_index, reading_order)
    audit = audit_records(records)
    svg_map = render_knowledge_map_svg(dag, title=f"{meta.get('title', 'Problem Book')} · Concept Map")

    book_html = _render_book_html(
        meta, records, reading_order, curriculum, glossary, svg_map,
        concepts_by_index=concepts_by_index,
        complexity_scores=complexity_scores,
        audit_report=audit,
    )
    book_tex, tex_stats = _render_book_tex(meta, records, reading_order, glossary)

    (out_dir / "recipe.json").write_text(json.dumps(bundle["recipe"], indent=2), encoding="utf-8")
    (out_dir / "dag.json").write_text(json.dumps(dag, indent=2), encoding="utf-8")
    (out_dir / "knowledge_map.svg").write_text(svg_map, encoding="utf-8")
    (out_dir / "drill_clusters.json").write_text(json.dumps(clusters, indent=2), encoding="utf-8")
    (out_dir / "curriculum.json").write_text(json.dumps(curriculum, indent=2), encoding="utf-8")
    (out_dir / "glossary.json").write_text(json.dumps(glossary, indent=2), encoding="utf-8")
    (out_dir / "f_latex_audit.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")
    (out_dir / "f_latex_audit.html").write_text(render_audit_html(audit, f"F_Latex Audit · {meta.get('title', '')}"), encoding="utf-8")
    (out_dir / "book.html").write_text(book_html, encoding="utf-8")
    tex_path = out_dir / "book.tex"
    tex_path.write_text(book_tex, encoding="utf-8")

    pdf_status = "skipped: --no-pdf" if args.no_pdf else _try_compile_pdf(
        tex_path, out_dir,
        meta=meta,
        records=records,
        reading_order=reading_order,
        curriculum=curriculum,
        concepts_by_index=concepts_by_index,
        complexity_scores=complexity_scores,
        audit_report=audit,
    )
    validation = {
        "schema": 1,
        "dataset": meta.get("dataset"),
        "title": meta.get("title"),
        "record_count": len(records),
        "concept_count": dag["node_count"],
        "drill_cluster_count": len(clusters),
        "spanning_curriculum_size": curriculum["selected_count"],
        "spanning_coverage_fraction": curriculum["coverage_fraction"],
        "glossary_entries": glossary["entry_count"],
        "latex_audit_findings": audit["finding_count"],
        "latex_repairs": tex_stats,
        "pdf_status": pdf_status,
        "edition_output": "book.html",
    }
    (out_dir / "validation.json").write_text(json.dumps(validation, indent=2), encoding="utf-8")
    print(json.dumps(validation, indent=2))
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    bundle = load_bundle(args.input, args.recipe)
    report = audit_records(bundle["records"])
    (out_dir / "f_latex_audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "f_latex_audit.html").write_text(render_audit_html(report), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("record_count", "total_math_expressions", "repaired_count", "wrapped_display_count", "fragile_count", "finding_count")}, indent=2))
    return 0


def cmd_cross_link(args: argparse.Namespace) -> int:
    out_dir = pathlib.Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    editions = [load_edition_file(p) for p in args.inputs]
    report = link_editions(editions)
    (out_dir / "cross_links.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out_dir / "cross_links.html").write_text(render_cross_links_html(report), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("edition_count", "bridge_count")}, indent=2))
    return 0


def cmd_sanitize_validation(args: argparse.Namespace) -> int:
    target = pathlib.Path(args.dir)
    updated = []
    for p in sorted(target.glob("*.json")):
        before = p.read_text(encoding="utf-8-sig")
        sanitize_validation_report(p, write=True)
        after = p.read_text(encoding="utf-8-sig")
        if before != after:
            updated.append(p.name)
    print(json.dumps({"sanitized_files": updated}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pbg", description="Specification Problem Book unified compiler")
    sub = parser.add_subparsers(dest="command", required=True)

    p_build = sub.add_parser("build", help="Compile a dataset + recipe into HTML/TeX book + DAG + audit")
    p_build.add_argument("--input", required=True, help="Input dataset (Data JSON, JSON, JSONL, CSV/TSV)")
    p_build.add_argument("--recipe", help="Optional schema-1 recipe.json")
    p_build.add_argument("--wiki-graph", help="Optional wiki_graph.py graph.json cache")
    p_build.add_argument("--out", required=True, help="Output directory")
    p_build.add_argument("--title", help="Override book title")
    p_build.add_argument("--curriculum-budget", type=int, help="Max problems for minimum spanning curriculum")
    p_build.add_argument("--cluster-threshold", type=float, default=0.62, help="Drill-variant cosine threshold")
    p_build.add_argument("--no-pdf", action="store_true", help="Skip PDF compilation even if TeX engine exists")
    p_build.set_defaults(func=cmd_build)

    p_audit = sub.add_parser("audit", help="Run F_Latex audit contact sheet on a dataset")
    p_audit.add_argument("--input", required=True)
    p_audit.add_argument("--recipe")
    p_audit.add_argument("--out", required=True)
    p_audit.set_defaults(func=cmd_audit)

    p_xlink = sub.add_parser("cross-link", help="Link shared concepts across multiple book editions")
    p_xlink.add_argument("--inputs", nargs="+", required=True)
    p_xlink.add_argument("--out", required=True)
    p_xlink.set_defaults(func=cmd_cross_link)

    p_san = sub.add_parser("sanitize-validation", help="Strip local absolute paths from validation JSON files")
    p_san.add_argument("--dir", required=True)
    p_san.set_defaults(func=cmd_sanitize_validation)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
