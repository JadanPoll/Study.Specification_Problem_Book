"""Build a complete CUDA challenge book from canonical KernelBench levels 1-3."""
from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import re
from collections import Counter, defaultdict

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.colors import HexColor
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
SOURCE = ROOT / "data" / "kernelbench" / "source"
DATA = SOURCE / "KernelBench"
OUT = ROOT / "output" / "kernelbench"
PDF = ROOT / "output" / "pdf" / "kernelbench_cuda_challenge_book.pdf"
OUT.mkdir(parents=True, exist_ok=True)
PDF.parent.mkdir(parents=True, exist_ok=True)

NAVY = HexColor("#142D3A")
TEAL = HexColor("#216B75")
GOLD = HexColor("#D6B87A")
PALE = HexColor("#EEF4F5")
MID = HexColor("#647A84")
RED = HexColor("#A24D3C")


def fonts():
    root = pathlib.Path("C:/Windows/Fonts")
    for name, file in {"BookSerif": "georgia.ttf", "BookSerif-Bold": "georgiab.ttf",
                       "BookMono": "consola.ttf", "BookMono-Bold": "consolab.ttf"}.items():
        path = root / file
        if path.exists():
            pdfmetrics.registerFont(TTFont(name, str(path)))


def esc(value):
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def human_title(path):
    title = re.sub(r"^\d+_", "", path.stem).strip("_").replace("_", " ")
    return re.sub(r"\s+", " ", title)


CATEGORIES = [
    ("Convolution", "https://en.wikipedia.org/wiki/Convolution", ("conv", "convolution")),
    ("Matrix multiplication", "https://en.wikipedia.org/wiki/Matrix_multiplication", ("matmul", "mm(", "bmm", "linear")),
    ("Normalization", "https://en.wikipedia.org/wiki/Normalization_(machine_learning)", ("norm", "batchnorm", "groupnorm", "layernorm")),
    ("Activation and elementwise", "https://en.wikipedia.org/wiki/Activation_function", ("relu", "gelu", "sigmoid", "tanh", "softmax", "elementwise", "mish", "selu")),
    ("Reduction", "https://en.wikipedia.org/wiki/Reduction_operator", ("sum(", "mean(", "max(", "min(", "argmax", "cumsum")),
    ("Attention and transformers", "https://en.wikipedia.org/wiki/Attention_(machine_learning)", ("attention", "transformer", "gpt", "bert")),
    ("Recurrent and state-space models", "https://en.wikipedia.org/wiki/Recurrent_neural_network", ("lstm", "gru", "rnn", "mamba", "state space")),
    ("Vision architectures", "https://en.wikipedia.org/wiki/Convolutional_neural_network", ("resnet", "vgg", "mobilenet", "efficientnet", "densenet", "squeezenet", "shufflenet")),
]


def category(title, source):
    text = (title + " " + source).casefold()
    scores = [(sum(text.count(key) for key in keys), name, wiki) for name, wiki, keys in CATEGORIES]
    score, name, wiki = max(scores)
    return (name, wiki) if score else ("Tensor operations and architectures", "https://en.wikipedia.org/wiki/GPU_kernel")


def source_chunks(text, lines=46):
    raw = text.expandtabs(4).splitlines()
    chunks = []
    for start in range(0, len(raw), lines):
        chunk = raw[start:start + lines]
        chunks.append((start + 1, min(start + lines, len(raw)), "\n".join(chunk)))
    return chunks


def inspect_file(path, level, number):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    names = {node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    required = {"Model", "get_inputs", "get_init_inputs"}
    missing = sorted(required - names)
    model = next((node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Model"), None)
    doc = ast.get_docstring(model) if model else None
    title = human_title(path)
    group, wiki = category(title, source)
    return {
        "book_id": None, "level": level, "problem_id": number, "title": title,
        "category": group, "wikipedia": wiki, "source": source,
        "source_file": str(path.relative_to(SOURCE)).replace("\\", "/"),
        "lines": len(source.splitlines()), "sha256": hashlib.sha256(source.encode()).hexdigest(),
        "docstring": doc or "Optimize the supplied PyTorch workload as a correct and faster GPU implementation.",
        "ast_valid": True, "missing_contract_symbols": missing,
    }


rows = []
for level, expected in ((1, 100), (2, 100), (3, 50)):
    files = sorted((DATA / f"level{level}").glob("*.py"), key=lambda p: int(p.name.split("_", 1)[0]))
    if len(files) != expected:
        raise RuntimeError(f"level {level}: expected {expected}, found {len(files)}")
    for path in files:
        rows.append(inspect_file(path, level, int(path.name.split("_", 1)[0])))
for bid, row in enumerate(rows, 1):
    row["book_id"] = bid

if any(row["missing_contract_symbols"] for row in rows):
    raise RuntimeError("Dataset contract symbols missing")

fonts()
serif = "BookSerif" if "BookSerif" in pdfmetrics.getRegisteredFontNames() else "Times-Roman"
serif_bold = "BookSerif-Bold" if "BookSerif-Bold" in pdfmetrics.getRegisteredFontNames() else "Times-Bold"
mono = "BookMono" if "BookMono" in pdfmetrics.getRegisteredFontNames() else "Courier"
styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="CoverKicker", fontName="Helvetica", fontSize=11, textColor=GOLD, leading=14, spaceAfter=75))
styles.add(ParagraphStyle(name="CoverTitle", fontName=serif_bold, fontSize=40, leading=46, textColor=colors.white, spaceAfter=36))
styles.add(ParagraphStyle(name="CoverDeck", fontName="Helvetica", fontSize=14, leading=22, textColor=colors.white, spaceAfter=138))
styles.add(ParagraphStyle(name="CoverFoot", fontName="Helvetica", fontSize=10, leading=17, textColor=HexColor("#B7CAD1")))
styles.add(ParagraphStyle(name="Chapter", fontName=serif_bold, fontSize=25, leading=31, textColor=NAVY, spaceBefore=8, spaceAfter=14))
styles.add(ParagraphStyle(name="Section", fontName=serif_bold, fontSize=18, leading=23, textColor=NAVY, spaceBefore=9, spaceAfter=7, keepWithNext=True))
styles.add(ParagraphStyle(name="Problem", fontName="Helvetica-Bold", fontSize=14, leading=18, textColor=NAVY, spaceBefore=9, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name="Body", fontName=serif, fontSize=10, leading=14, spaceAfter=7))
styles.add(ParagraphStyle(name="Meta", fontName="Helvetica", fontSize=7.5, leading=10, textColor=MID, spaceAfter=6))
styles.add(ParagraphStyle(name="Prompt", fontName="Helvetica", fontSize=9, leading=13, textColor=NAVY, backColor=PALE, borderColor=HexColor("#C8D4D8"), borderWidth=.35, borderPadding=8, spaceAfter=8))
code_style = ParagraphStyle("Code", fontName=mono, fontSize=6.2, leading=7.8, textColor=NAVY, leftIndent=6, rightIndent=6)


class Book(BaseDocTemplate):
    def __init__(self, filename, **kwargs):
        super().__init__(filename, **kwargs)
        frame = Frame(self.leftMargin, self.bottomMargin, self.width, self.height, id="body")
        self.addPageTemplates([PageTemplate(id="cover", frames=frame, onPage=self.cover),
                               PageTemplate(id="body", frames=frame, onPage=self.body)])

    def cover(self, canvas, doc):
        canvas.saveState(); canvas.setFillColor(NAVY); canvas.rect(0, 0, letter[0], letter[1], fill=1, stroke=0); canvas.restoreState()

    def body(self, canvas, doc):
        canvas.saveState(); canvas.setStrokeColor(NAVY); canvas.setLineWidth(.35)
        canvas.line(doc.leftMargin, letter[1] - .54 * inch, letter[0] - doc.rightMargin, letter[1] - .54 * inch)
        canvas.setFont("Helvetica", 8); canvas.setFillColor(NAVY)
        canvas.drawString(doc.leftMargin, letter[1] - .43 * inch, "KernelBench / CUDA Challenge Book")
        canvas.drawCentredString(letter[0] / 2, .42 * inch, str(doc.page - 1)); canvas.restoreState()

    def afterFlowable(self, flowable):
        if isinstance(flowable, Paragraph) and getattr(flowable, "toc_level", None) is not None:
            level, key = flowable.toc_level, flowable.bookmark
            text = flowable.getPlainText(); self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(text, key, level=level, closed=level > 0)
            self.notify("TOCEntry", (level, text, self.page - 1, key))


def heading(text, level, key):
    p = Paragraph(esc(text), styles["Chapter"] if level == 0 else styles["Section"])
    p.toc_level, p.bookmark = level, key
    return p


story = [Spacer(1, .18 * inch), Paragraph("KERNELBENCH&nbsp; / &nbsp;CUDA CHALLENGES", styles["CoverKicker"]),
         Paragraph("GPU Kernel<br/>Challenge Book", styles["CoverTitle"]),
         Paragraph("250 PyTorch-to-CUDA optimization tasks<br/>from operators to complete model architectures", styles["CoverDeck"]),
         Paragraph("Canonical KernelBench levels 1–3<br/>Exact reference workloads and input generators<br/>Correctness and speed are both part of the task", styles["CoverFoot"]),
         NextPageTemplate("body"), PageBreak(), heading("Reader's guide", 0, "guide"),
         Paragraph("This book contains the canonical 250 workloads from KernelBench levels 1–3. Level 1 covers single operators, Level 2 covers fusion patterns, and Level 3 covers complete model architectures.", styles["Body"]),
         Paragraph("For every challenge, replace or augment the reference PyTorch Model with a GPU implementation while preserving get_init_inputs() and get_inputs(). A valid submission must agree with the reference on randomized inputs and should reduce runtime on a declared target GPU.", styles["Body"]),
         Paragraph("No NVIDIA GPU was visible on the build machine, so this edition reports source validation rather than fabricated runtime results. All 250 Python files parsed successfully and expose the required benchmark contract. Performance remains hardware-specific and must be measured on the eventual target GPU.", styles["Body"]),
         Paragraph("The editorial concept labels and Wikipedia links help navigation; the source program is the authoritative task specification. The complete original source tree and MIT license are retained alongside this edition.", styles["Body"]),
         heading("Contents", 0, "contents")]
toc = TableOfContents()
toc.levelStyles = [ParagraphStyle("TOC0", fontName=serif_bold, fontSize=11, leading=17, textColor=NAVY),
                   ParagraphStyle("TOC1", fontName=serif, fontSize=9, leading=13, leftIndent=18)]
story += [toc, PageBreak(), heading("Collection map", 0, "map")]
map_rows = [["Level", "Scope", "Tasks", "Source lines"]]
scope = {1: "Single operators", 2: "Fusion patterns", 3: "Model architectures"}
for level in (1, 2, 3):
    rr = [r for r in rows if r["level"] == level]
    map_rows.append([str(level), scope[level], str(len(rr)), f"{sum(r['lines'] for r in rr):,}"])
table = Table(map_rows, colWidths=[.55*inch, 3.9*inch, .75*inch, 1.15*inch], repeatRows=1)
table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), PALE), ("TEXTCOLOR", (0,0), (-1,0), NAVY),
                           ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"), ("FONTNAME", (0,1), (-1,-1), "Helvetica"),
                           ("FONTSIZE", (0,0), (-1,-1), 9), ("GRID", (0,0), (-1,-1), .3, HexColor("#C8D4D8")),
                           ("ALIGN", (0,1), (0,-1), "CENTER"), ("ALIGN", (2,1), (-1,-1), "RIGHT"),
                           ("TOPPADDING", (0,0), (-1,-1), 6), ("BOTTOMPADDING", (0,0), (-1,-1), 6)]))
story += [table, Spacer(1, 12), Paragraph("Evaluation contract", styles["Section"]),
          Paragraph("Correctness: compare generated outputs with the PyTorch reference across randomized inputs. Performance: measure both implementations repeatedly on the same GPU and report speedup = reference runtime ÷ generated runtime. KernelBench summarizes results with fastₚ, the fraction of tasks that are correct and exceed speedup threshold p.", styles["Body"])]

for level in (1, 2, 3):
    story += [PageBreak(), heading(f"Level {level}: {scope[level]}", 0, f"level-{level}")]
    level_rows = [r for r in rows if r["level"] == level]
    groups = defaultdict(list)
    for row in level_rows: groups[row["category"]].append(row)
    order = [name for name, _, _ in CATEGORIES] + ["Tensor operations and architectures"]
    for group_index, group in enumerate(name for name in order if name in groups):
        rr = groups[group]
        story += [heading(group, 1, f"level-{level}-topic-{group_index}"),
                  Paragraph(f'<a href="{rr[0]["wikipedia"]}" color="#216B75">Wikipedia reference</a> · {len(rr)} challenge(s)', styles["Meta"])]
        for row in rr:
            bid = row["book_id"]
            challenge = ("Create a CUDA-backed ModelNew that preserves this workload's interface and numerical behavior. "
                         "Validate it against randomized reference outputs, then benchmark it on a named GPU. Record correctness, runtime, and speedup.")
            story.append(KeepTogether([Paragraph(f'<a name="q{bid}"/><b>Challenge {bid}</b> &nbsp; <font size="8" color="#647A84">Level {level} · problem {row["problem_id"]}</font>', styles["Problem"]),
                                       Paragraph(esc(row["title"]), styles["Body"]), Paragraph(esc(row["docstring"]), styles["Meta"]),
                                       Paragraph(challenge, styles["Prompt"]),
                                       Paragraph(f'<font color="#216B75"><b>STATIC VALIDATION PASSED</b></font> · {row["lines"]} source lines · AST parsed · benchmark contract present', styles["Meta"]),
                                       Paragraph(f'<a href="#a{bid}" color="#216B75">Reference workload →</a>', styles["Meta"]), Spacer(1, 7)]))

story += [PageBreak(), heading("Reference workloads", 0, "references"),
          Paragraph("These are the exact PyTorch workload specifications. They are baselines and test oracles, not optimized CUDA answers.", styles["Body"])]
for row in rows:
    bid = row["book_id"]
    reference_header = [Paragraph(f'<a name="a{bid}"/><b>Challenge {bid}: {esc(row["title"])}</b>', styles["Problem"]),
                        Paragraph(f'<a href="#q{bid}" color="#216B75">← Return to challenge</a> &nbsp; · &nbsp; {esc(row["source_file"])} &nbsp; · &nbsp; SHA-256 {row["sha256"][:16]}…', styles["Meta"])]
    chunks = source_chunks(row["source"])
    for index, (start, end, text) in enumerate(chunks):
        label = "Reference PyTorch source" if index == 0 else "Reference source, continued"
        source_label = Paragraph(f"{label} · lines {start}–{end}", styles["Meta"])
        box = Table([[Preformatted(text, code_style)]], colWidths=[6.52 * inch])
        box.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,-1), HexColor("#F5F7F7")),
                                 ("BOX", (0,0), (-1,-1), .3, HexColor("#C8D4D8")),
                                 ("LEFTPADDING", (0,0), (-1,-1), 4), ("RIGHTPADDING", (0,0), (-1,-1), 4),
                                 ("TOPPADDING", (0,0), (-1,-1), 4), ("BOTTOMPADDING", (0,0), (-1,-1), 4)]))
        if index == 0:
            story.append(KeepTogether(reference_header + [source_label, box, Spacer(1, 5)]))
        else:
            story += [source_label, box, Spacer(1, 5)]
    story.append(Spacer(1, 8))

story += [PageBreak(), heading("Provenance and license", 0, "provenance"),
          Paragraph("KernelBench was created by the Scaling Intelligence Lab at Stanford University and introduced with “KernelBench: Can LLMs Write Efficient GPU Kernels?” The benchmark and toolkit are distributed under the MIT License.", styles["Body"]),
          Paragraph('Official source: <a href="https://github.com/ScalingIntelligence/KernelBench" color="#216B75">ScalingIntelligence/KernelBench</a>', styles["Body"]),
          Paragraph("This edition uses levels 1–3: 250 workloads matching the benchmark described in the paper. The newer Level 4 Hugging Face extension is outside this canonical collection and is preserved in the downloaded source tree.", styles["Body"])]

doc = Book(str(PDF), pagesize=letter, leftMargin=.72*inch, rightMargin=.72*inch,
           topMargin=.72*inch, bottomMargin=.65*inch,
           title="KernelBench CUDA Challenge Book", author="Scaling Intelligence Lab; compiled reader edition")
doc.multiBuild(story)

reader = PdfReader(PDF)
manifest = {
    "dataset": "Scaling Intelligence Lab KernelBench",
    "canonical_tasks": len(rows), "levels": dict(Counter(str(r["level"]) for r in rows)),
    "source_lines": sum(r["lines"] for r in rows), "ast_valid": sum(r["ast_valid"] for r in rows),
    "contract_complete": sum(not r["missing_contract_symbols"] for r in rows),
    "gpu_evaluation": "not run: no NVIDIA runtime visible on build machine",
    "pages": len(reader.pages), "pdf_bytes": PDF.stat().st_size,
    "pdf_sha256": hashlib.sha256(PDF.read_bytes()).hexdigest(),
}
(OUT / "normalized.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
(OUT / "build_validation.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
print(json.dumps({**manifest, "pdf": str(PDF)}, indent=2))
