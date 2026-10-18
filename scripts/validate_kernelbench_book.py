"""Lightweight structure and rendered-page validation for the CUDA challenge book."""
import json
import pathlib

import pypdfium2 as pdfium
from pypdf import PdfReader

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent if HERE.name == "scripts" else HERE
PDF = ROOT / "output" / "pdf" / "kernelbench_cuda_challenge_book.pdf"
OUT = ROOT / "tmp" / "pdfs" / "kernelbench" / "qa"
OUT.mkdir(parents=True, exist_ok=True)

reader = PdfReader(PDF)
internal = external = total = 0
for page in reader.pages:
    annotations = page.get("/Annots", [])
    if hasattr(annotations, "get_object"):
        annotations = annotations.get_object()
    for reference in annotations:
        annotation = reference.get_object()
        if annotation.get("/Subtype") != "/Link":
            continue
        total += 1
        action = annotation.get("/A")
        action = action.get_object() if hasattr(action, "get_object") else action
        if annotation.get("/Dest") is not None or (action and action.get("/S") == "/GoTo"):
            internal += 1
        elif action and action.get("/S") == "/URI":
            external += 1

if internal < 500:
    raise SystemExit(f"Expected at least 500 challenge/reference links; found {internal}")

doc = pdfium.PdfDocument(str(PDF))
indices = sorted(set([0, 1, 2, 7, len(doc)//6, len(doc)//3, len(doc)//2,
                      (2*len(doc))//3, (5*len(doc))//6, len(doc)-2, len(doc)-1]))
paths = []
for index in indices:
    target = OUT / f"page-{index+1:03d}.png"
    doc[index].render(scale=1.15).to_pil().convert("RGB").save(target)
    paths.append(str(target))

report = {"pages": len(reader.pages), "link_annotations": total, "internal_links": internal,
          "external_links": external, "rendered_pages": [i+1 for i in indices], "previews": paths}
(ROOT / "output" / "kernelbench" / "pdf_validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print(json.dumps(report, indent=2))
