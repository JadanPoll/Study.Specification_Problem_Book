"""Build and validate a complete reader edition of Google's sanitized MBPP."""
from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict

from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate, Frame, KeepTogether, NextPageTemplate, PageBreak,
    PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle,
)
from reportlab.platypus.tableofcontents import TableOfContents

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "scripts" else HERE
DATA = ROOT / "data" / "mbpp"
OUT = ROOT / "output" / "mbpp"
PDF = ROOT / "output" / "pdf" / "mbpp_python_problem_book.pdf"
OUT.mkdir(parents=True, exist_ok=True)
PDF.parent.mkdir(parents=True, exist_ok=True)

NAVY = HexColor("#142D3A")
TEAL = HexColor("#216B75")
GOLD = HexColor("#D6B87A")
PALE = HexColor("#EEF4F5")
MID = HexColor("#647A84")


def register_fonts():
    fonts = pathlib.Path("C:/Windows/Fonts")
    choices = {
        "BookSerif": "georgia.ttf",
        "BookSerif-Bold": "georgiab.ttf",
        "BookMono": "consola.ttf",
        "BookMono-Bold": "consolab.ttf",
    }
    for name, filename in choices.items():
        path = fonts / filename
        if path.exists():
            pdfmetrics.registerFont(TTFont(name, str(path)))


def esc(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


TOPICS = [
    ("Strings and text", "https://en.wikipedia.org/wiki/String_(computer_science)",
     ("string", "substring", "word", "character", "palindrome", "anagram", "vowel")),
    ("Lists, tuples, and sequences", "https://en.wikipedia.org/wiki/List_(abstract_data_type)",
     ("list", "tuple", "sequence", "array", "element", "sublist")),
    ("Sets and mappings", "https://en.wikipedia.org/wiki/Associative_array",
     ("dictionary", "mapping", "frequency", "count occurrences", "set ", "unique")),
    ("Sorting and searching", "https://en.wikipedia.org/wiki/Sorting_algorithm",
     ("sort", "search", "largest", "smallest", "maximum", "minimum", "kth")),
    ("Number theory", "https://en.wikipedia.org/wiki/Elementary_number_theory",
     ("prime", "divisor", "factor", "gcd", "lcm", "perfect number", "digit")),
    ("Combinatorics", "https://en.wikipedia.org/wiki/Combinatorics",
     ("permutation", "combination", "binomial", "ways", "subsets", "catalan")),
    ("Geometry", "https://en.wikipedia.org/wiki/Computational_geometry",
     ("triangle", "circle", "rectangle", "area", "perimeter", "volume", "angle")),
    ("Regular expressions", "https://en.wikipedia.org/wiki/Regular_expression",
     ("regex", "regular expression", "pattern", "match")),
    ("Dynamic programming and recursion", "https://en.wikipedia.org/wiki/Dynamic_programming",
     ("recursive", "recursion", "dynamic programming", "fibonacci")),
    ("Graphs and trees", "https://en.wikipedia.org/wiki/Graph_(abstract_data_type)",
     ("graph", "tree", "node", "edge", "binary tree")),
    ("Arithmetic and formulas", "https://en.wikipedia.org/wiki/Arithmetic",
     ("calculate", "compute", "sum", "product", "average", "mean", "power")),
]


def classify(prompt):
    text = " " + prompt.casefold() + " "
    scored = [(sum(text.count(k) for k in keys), name, url) for name, url, keys in TOPICS]
    score, name, url = max(scored)
    return (name, url) if score else ("General Python", "https://en.wikipedia.org/wiki/Python_(programming_language)")


def check_task(task):
    source = "\n".join(task.get("test_imports", [])) + "\n" + task["code"] + "\n" + "\n".join(task["test_list"])
    try:
        ast.parse(source)
    except SyntaxError as exc:
        return {"status": "syntax_error", "detail": f"{exc.msg} at line {exc.lineno}"}
    with tempfile.TemporaryDirectory() as td:
        script = pathlib.Path(td) / "check.py"
        script.write_text(source, encoding="utf-8")
        try:
            run = subprocess.run([sys.executable, "-I", str(script)], cwd=td,
                                 capture_output=True, text=True, timeout=4)
        except subprocess.TimeoutExpired:
            return {"status": "timeout", "detail": "exceeded 4 seconds"}
    if run.returncode == 0:
        return {"status": "passed", "detail": f"{len(task['test_list'])} supplied tests"}
    detail = (run.stderr or run.stdout).strip().splitlines()
    return {"status": "failed", "detail": detail[-1][:240] if detail else f"exit {run.returncode}"}


class BookDoc(BaseDocTemplate):
    def __init__(self, filename, **kwargs):
        super().__init__(filename, **kwargs)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body")
        self.addPageTemplates([
            PageTemplate(id="cover", frames=frame, onPage=self.cover_page),
            PageTemplate(id="body", frames=frame, onPage=self.body_page),
        ])

    def cover_page(self, canvas, doc):
        canvas.saveState()
        canvas.setFillColor(NAVY)
        canvas.rect(0, 0, letter[0], letter[1], fill=1, stroke=0)
        canvas.restoreState()

    def body_page(self, canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(NAVY)
        canvas.setLineWidth(.35)
        canvas.line(doc.leftMargin, letter[1] - .54 * inch, letter[0] - doc.rightMargin, letter[1] - .54 * inch)
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(NAVY)
        canvas.drawString(doc.leftMargin, letter[1] - .43 * inch, "MBPP / Python Problem Book")
        canvas.drawCentredString(letter[0] / 2, .42 * inch, str(doc.page - 1))
        canvas.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph):
            level = getattr(flowable, "toc_level", None)
            if level is not None:
                text = flowable.getPlainText()
                key = getattr(flowable, "bookmark", None)
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
                self.notify("TOCEntry", (level, text, self.page - 1, key))


register_fonts()
serif = "BookSerif" if "BookSerif" in pdfmetrics.getRegisteredFontNames() else "Times-Roman"
serif_bold = "BookSerif-Bold" if "BookSerif-Bold" in pdfmetrics.getRegisteredFontNames() else "Times-Bold"
mono = "BookMono" if "BookMono" in pdfmetrics.getRegisteredFontNames() else "Courier"

styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="CoverKicker", fontName="Helvetica", fontSize=11, textColor=GOLD, leading=14, spaceAfter=78))
styles.add(ParagraphStyle(name="CoverTitle", fontName=serif_bold, fontSize=42, leading=48, textColor=colors.white, spaceAfter=42))
styles.add(ParagraphStyle(name="CoverDeck", fontName="Helvetica", fontSize=15, leading=23, textColor=colors.white, spaceAfter=140))
styles.add(ParagraphStyle(name="CoverFoot", fontName="Helvetica", fontSize=10, leading=17, textColor=HexColor("#B7CAD1")))
styles.add(ParagraphStyle(name="ChapterX", fontName=serif_bold, fontSize=25, leading=31, textColor=NAVY, spaceBefore=8, spaceAfter=15))
styles.add(ParagraphStyle(name="TopicX", fontName=serif_bold, fontSize=18, leading=23, textColor=NAVY, spaceBefore=9, spaceAfter=6, keepWithNext=True))
styles.add(ParagraphStyle(name="ProblemX", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=NAVY, spaceBefore=8, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name="BodyX", fontName=serif, fontSize=10.2, leading=14.2, textColor=colors.black, spaceAfter=7))
styles.add(ParagraphStyle(name="MetaX", fontName="Helvetica", fontSize=7.6, leading=10, textColor=MID, spaceAfter=6))
styles.add(ParagraphStyle(name="NavX", fontName="Helvetica", fontSize=8, leading=10, textColor=TEAL, alignment=2))
styles.add(ParagraphStyle(name="CodeLabel", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=NAVY, spaceBefore=6, spaceAfter=3))
code_style = ParagraphStyle("CodeX", fontName=mono, fontSize=7.2, leading=9.1, textColor=NAVY, leftIndent=7, rightIndent=7)

raw = json.loads((DATA / "sanitized-mbpp.json").read_text(encoding="utf-8"))
rows = []
for sequence, task in enumerate(raw, 1):
    topic, wiki = classify(task["prompt"])
    result = check_task(task)
    rows.append({**task, "book_id": sequence, "topic": topic, "wikipedia": wiki, "validation": result})

groups = defaultdict(list)
for row in rows:
    groups[row["topic"]].append(row)
topic_order = [x[0] for x in TOPICS] + ["General Python"]
topic_order = [name for name in topic_order if name in groups]

story = []
story += [Spacer(1, .18 * inch), Paragraph("MBPP&nbsp; / &nbsp;EXECUTABLE COLLECTION", styles["CoverKicker"]),
          Paragraph("Python<br/>Problem Book", styles["CoverTitle"]),
          Paragraph("427 hand-verified programming exercises<br/>with reference implementations and executable tests", styles["CoverDeck"]),
          Paragraph("Problems organized by programming concept<br/>Reference solutions and assertions preserved<br/>Every supplied implementation checked in isolation", styles["CoverFoot"]),
          NextPageTemplate("body"), PageBreak()]

def heading(text, level, bookmark):
    p = Paragraph(esc(text), styles["ChapterX"] if level == 0 else styles["TopicX"])
    p.toc_level = level
    p.bookmark = bookmark
    return p

story += [heading("Reader's guide", 0, "guide"),
          Paragraph("This edition contains all 427 tasks in Google's sanitized Mostly Basic Python Problems dataset. Each problem retains its original task ID, prompt, reference implementation, imports, and supplied assertions.", styles["BodyX"]),
          Paragraph("Problems are grouped using transparent keyword-based editorial categories. The category links provide a broad Wikipedia reference; they do not replace the precise prompt. Each problem links to its reference solution, and each solution links back.", styles["BodyX"]),
          Paragraph("Reference implementations were executed in isolated Python processes against the supplied assertions. A passing result confirms only those tests; it is not a proof of correctness for every possible input. Do not execute untrusted generated code without stronger operating-system isolation.", styles["BodyX"]),
          heading("Contents", 0, "contents")]
toc = TableOfContents()
toc.levelStyles = [ParagraphStyle(name="TOC0", fontName=serif_bold, fontSize=11, leading=17, leftIndent=0, textColor=NAVY),
                   ParagraphStyle(name="TOC1", fontName=serif, fontSize=9, leading=13, leftIndent=18, textColor=colors.black)]
story += [toc, PageBreak(), heading("Collection map", 0, "map")]
map_data = [[Paragraph("Concept", styles["CodeLabel"]), Paragraph("Problems", styles["CodeLabel"])]]
for topic in topic_order:
    map_data.append([Paragraph(esc(topic), styles["BodyX"]), str(len(groups[topic]))])
table = Table(map_data, colWidths=[5.7 * inch, .65 * inch], repeatRows=1)
table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), PALE), ("TEXTCOLOR", (0, 0), (-1, 0), NAVY),
                           ("GRID", (0, 0), (-1, -1), .25, HexColor("#C8D4D8")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("FONTNAME", (1, 1), (1, -1), "Helvetica"), ("FONTSIZE", (1, 1), (1, -1), 9),
                           ("ALIGN", (1, 1), (1, -1), "RIGHT"), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 6)]))
story += [table, PageBreak(), heading("Problems", 0, "problems")]

for topic_index, topic in enumerate(topic_order):
    wiki = groups[topic][0]["wikipedia"]
    story += [heading(topic, 1, "topic-" + str(topic_index)),
              Paragraph(f'<a href="{wiki}" color="#216B75">Wikipedia reference</a> · {len(groups[topic])} exercises', styles["MetaX"])]
    for row in groups[topic]:
        bid = row["book_id"]
        title = Paragraph(f'<a name="q{bid}"/><b>Problem {bid}</b> &nbsp; <font size="8" color="#647A84">MBPP task {row["task_id"]}</font>', styles["ProblemX"])
        nav = Paragraph(f'<a href="#a{bid}" color="#216B75">Reference solution →</a>', styles["NavX"])
        tests = "\n".join(row["test_list"])
        box = Table([[Preformatted(tests, code_style)]], colWidths=[6.5 * inch])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PALE), ("BOX", (0, 0), (-1, -1), .35, HexColor("#C8D4D8")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        story.append(KeepTogether([title, nav, Paragraph(esc(row["prompt"]), styles["BodyX"]),
                                   Paragraph("Supplied assertions", styles["CodeLabel"]), box, Spacer(1, 8)]))

story += [PageBreak(), heading("Reference solutions", 0, "solutions")]
for row in rows:
    bid = row["book_id"]
    status = row["validation"]["status"]
    color = "#216B75" if status == "passed" else "#A24D3C"
    solution_block = [Paragraph(f'<a name="a{bid}"/><b>Problem {bid}</b> &nbsp; <font size="8" color="#647A84">MBPP task {row["task_id"]}</font>', styles["ProblemX"]),
                      Paragraph(f'<a href="#q{bid}" color="#216B75">← Return to problem</a>', styles["NavX"]),
                      Paragraph(f'<font color="{color}"><b>{esc(status.upper())}</b></font> · {esc(row["validation"]["detail"])}', styles["MetaX"])]
    if row.get("test_imports"):
        solution_block += [Paragraph("Required imports", styles["CodeLabel"]), Preformatted("\n".join(row["test_imports"]), code_style)]
    box = Table([[Preformatted(row["code"], code_style)]], colWidths=[6.5 * inch])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), HexColor("#F5F7F7")), ("BOX", (0, 0), (-1, -1), .35, HexColor("#C8D4D8")),
                           ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    solution_block += [Paragraph("Reference implementation", styles["CodeLabel"]), box, Spacer(1, 9)]
    story.append(KeepTogether(solution_block))

story += [PageBreak(), heading("Provenance and license", 0, "provenance"),
          Paragraph("Mostly Basic Python Problems was released by Google Research with Program Synthesis with Large Language Models (Austin et al., 2021). This reader uses the hand-verified sanitized dataset from the official Google Research repository.", styles["BodyX"]),
          Paragraph('Source: <a href="https://github.com/google-research/google-research/tree/master/mbpp" color="#216B75">google-research/google-research/mbpp</a>', styles["BodyX"]),
          Paragraph("The repository is distributed under the Apache License 2.0. The complete license is retained beside the downloaded dataset.", styles["BodyX"])]

doc = BookDoc(str(PDF), pagesize=letter, leftMargin=.72 * inch, rightMargin=.72 * inch,
              topMargin=.72 * inch, bottomMargin=.65 * inch,
              title="MBPP Python Problem Book", author="Google Research MBPP contributors; compiled reader edition")
doc.multiBuild(story)

validation = Counter(row["validation"]["status"] for row in rows)
manifest = {
    "dataset": "Google Research sanitized MBPP",
    "tasks": len(rows),
    "tests": sum(len(r["test_list"]) for r in rows),
    "validation": dict(validation),
    "topics": {name: len(groups[name]) for name in topic_order},
    "source_sha256": hashlib.sha256((DATA / "sanitized-mbpp.json").read_bytes()).hexdigest(),
    "pdf_sha256": hashlib.sha256(PDF.read_bytes()).hexdigest(),
    "pdf_bytes": PDF.stat().st_size,
}
(OUT / "normalized.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
(OUT / "build_validation.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(json.dumps({**manifest, "pdf": str(PDF)}, indent=2))
