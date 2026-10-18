"""Fast structural and visual sampling check for the MBPP reader edition."""
import json
import pathlib

import pypdfium2 as pdfium
from pypdf import PdfReader

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "scripts" else HERE
PDF = ROOT / "output" / "pdf" / "mbpp_python_problem_book.pdf"
OUT = ROOT / "tmp" / "pdfs" / "mbpp" / "qa"
OUT.mkdir(parents=True, exist_ok=True)

reader = PdfReader(PDF)
destinations = reader.named_destinations
link_count = 0
internal_links = 0
external_links = 0
for page in reader.pages:
    annotations = page.get("/Annots", [])
    if hasattr(annotations, "get_object"):
        annotations = annotations.get_object()
    for reference in annotations:
        annotation = reference.get_object()
        if annotation.get("/Subtype") != "/Link":
            continue
        link_count += 1
        action = annotation.get("/A")
        action = action.get_object() if hasattr(action, "get_object") else action
        if annotation.get("/Dest") is not None or (action and action.get("/S") == "/GoTo"):
            internal_links += 1
        elif action and action.get("/S") == "/URI":
            external_links += 1

document = pdfium.PdfDocument(str(PDF))
indices = sorted(set([0, 1, 2, 8, len(document) // 3, len(document) // 2,
                      (2 * len(document)) // 3, len(document) - 2, len(document) - 1]))
previews = []
for index in indices:
    target = OUT / f"page-{index + 1:03d}.png"
    document[index].render(scale=1.15).to_pil().convert("RGB").save(target)
    previews.append(str(target))

report = {
    "pages": len(reader.pages),
    "named_destinations": len(destinations),
    "link_annotations": link_count,
    "internal_links": internal_links,
    "external_links": external_links,
    "rendered_pages": [i + 1 for i in indices],
    "previews": previews,
}
(ROOT / "output" / "mbpp" / "pdf_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
