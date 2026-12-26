"""Autonomous self-play quality harness for Specification Problem Book.

Generates realistic multi-domain benchmark suites (math with fragile TeX and
drill variants, Python programming with AST/tests, CUDA kernel workloads, and
unlabelled datasets), runs the full compiler pipeline end-to-end, verifies
structural and quality invariants, and produces a machine-readable scoreboard.

Usage:
  PYTHONPATH=src python3 -m pbg_minimal.self_play --out out/self_play
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import tempfile
from typing import Any

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cli  # noqa: E402
from cross_link import link_editions  # noqa: E402

LINK_HREF_RE = re.compile(r'href=["\']#([^"\']+)["\']')
ID_ATTR_RE = re.compile(r'id=["\']([^"\']+)["\']')
LOCAL_PATH_RE = re.compile(r"([A-Za-z]:\\Users\\|/home/[^/]+/|/Users/[^/]+/)")


def _sample_suites() -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Return representative offline benchmark corpora across 4 domains."""
    wiki_graph = {
        "schema": 1,
        "pages": {
            "wiki:1": {
                "id": "wiki:1",
                "title": "Polynomial",
                "url": "https://en.wikipedia.org/wiki/Polynomial",
                "sections": [{"title": "Roots"}],
                "formulas": [{"tex": "p(x) = \\sum_{i=0}^{n} a_i x^i"}],
            },
            "wiki:2": {
                "id": "wiki:2",
                "title": "Modular arithmetic",
                "url": "https://en.wikipedia.org/wiki/Modular_arithmetic",
                "sections": [{"title": "Congruence"}],
                "formulas": [{"tex": "a \\equiv b \\pmod{m}"}],
            },
            "wiki:3": {
                "id": "wiki:3",
                "title": "Probability",
                "url": "https://en.wikipedia.org/wiki/Probability",
                "sections": [{"title": "Expectation"}],
                "formulas": [{"tex": "E[X] = \\sum x P(X=x)"}],
            },
            "wiki:4": {
                "id": "wiki:4",
                "title": "Sorting algorithm",
                "url": "https://en.wikipedia.org/wiki/Sorting_algorithm",
                "sections": [{"title": "Complexity"}],
                "formulas": [{"tex": "O(n \\log n)"}],
            },
        },
        "edges": [
            {"source": "wiki:1", "target": "wiki:2"},
            {"source": "wiki:2", "target": "wiki:1"},
            {"source": "wiki:2", "target": "wiki:3"},
        ],
    }

    math_rows = [
        {
            "id": "M1",
            "question": r"Alice computes the remainder when $7^{12} + 3$ is divided by $5$. Use modular arithmetic.",
            "solution": r"Since $7 \equiv 2 \pmod{5}$, $7^4 \equiv 1 \pmod{5}$, so $7^{12}+3 \equiv 4 \pmod{5}$.",
            "answer": "4",
            "topic": "Modular arithmetic",
        },
        {
            "id": "M2",
            "question": r"Bob computes the remainder when $9^{16} + 2$ is divided by $5$. Use modular arithmetic.",
            "solution": r"Since $9 \equiv -1 \pmod{5}$, $9^{16}+2 \equiv 3 \pmod{5}$.",
            "answer": "3",
            "topic": "Modular arithmetic",
        },
        {
            "id": "M3",
            "question": r"Solve the polynomial equation $x^2 - 5x + 6 = 0$ and note typo $\infy$ plus wide eq $$a_1 + a_2 + a_3 + a_4 + a_5 = b_1 + b_2 + b_3 + b_4 + b_5 + c_1 + c_2 + c_3 + c_4$$.",
            "solution": r"Factor $(x-2)(x-3)=0$ to get roots $\tims$ check: $2, 3$.",
            "answer": "2, 3",
            "topic": "Polynomial",
        },
        {
            "id": "M4",
            "question": r"Find the probability of rolling an even prime on a fair die with unclosed brace $\frac{1}{2$.",
            "solution": r"Only $2$ is even and prime, so probability is $1/6$.",
            "answer": "1/6",
            "topic": "Probability",
        },
        {
            "id": "M5",
            "question": r"Compute $\begin{pmatrix}1 & 2 \\ 3 & 4\end{pmatrix}$ determinant.",
            "solution": r"$1\cdot 4 - 2\cdot 3 = -2$.",
            "answer": "-2",
            "topic": "Linear algebra",
        },
    ]

    python_rows = [
        {
            "task_id": "py_1",
            "prompt": "Write a function to check if a list of integers is sorted using a sorting algorithm comparison.",
            "code": "def is_sorted(xs):\n    return all(xs[i] <= xs[i+1] for i in range(len(xs)-1))\n",
            "test_list": ["assert is_sorted([1, 2, 3]) == True", "assert is_sorted([3, 1]) == False"],
            "topic": "Sorting algorithm",
        },
        {
            "task_id": "py_2",
            "prompt": "Write a Python function returning prime factors under modular arithmetic constraints.",
            "code": "def mod_pow(a, b, m):\n    r = 1\n    for _ in range(b):\n        r = (r * a) % m\n    return r\n",
            "test_list": ["assert mod_pow(2, 5, 13) == 6"],
            "topic": "Modular arithmetic",
        },
        {
            "task_id": "py_3",
            "prompt": "Write a function that evaluates a polynomial given coefficient list and x.",
            "code": "def eval_poly(coeffs, x):\n    total = 0\n    for c in coeffs:\n        total = total * x + c\n    return total\n",
            "test_list": ["assert eval_poly([1, -5, 6], 2) == 0"],
            "topic": "Polynomial",
        },
    ]

    cuda_rows = [
        {
            "id": "kb_1",
            "problem": "Optimize a PyTorch nn.Module performing fused_matmul_relu_gelu_custom_kernel_workload_with_long_name on CUDA.",
            "solution": "class Model(nn.Module):\n    def forward(self, x, w):\n        return torch.relu(torch.matmul(x, w))\n",
            "topic": "CUDA kernels",
        },
        {
            "id": "kb_2",
            "problem": "Optimize a PyTorch nn.Module computing softmax probability normalization over the last dimension.",
            "solution": "class SoftmaxModel(nn.Module):\n    def forward(self, x):\n        return torch.softmax(x, dim=-1)\n",
            "topic": "Probability",
        },
    ]

    unlabelled_rows = [
        {"problem": "Evaluate expected value of a fair coin toss repeated 10 times.", "answer": "5"},
        {"problem": "Find the expected value of a fair coin toss repeated 20 times.", "answer": "10"},
        {"problem": "Factor the cubic polynomial $x^3 - 1$ over the integers.", "answer": "(x-1)(x^2+x+1)"},
    ]

    return {
        "theoremqa_sim": math_rows,
        "mbpp_sim": python_rows,
        "kernelbench_sim": cuda_rows,
        "unlabelled_sim": unlabelled_rows,
    }, wiki_graph


def _check_book_invariants(name: str, out_dir: pathlib.Path, expected_rows: int) -> dict[str, Any]:
    required = (
        "recipe.json", "dag.json", "knowledge_map.svg", "drill_clusters.json",
        "curriculum.json", "glossary.json", "f_latex_audit.json",
        "f_latex_audit.html", "book.html", "book.tex", "validation.json",
    )
    missing = [f for f in required if not (out_dir / f).is_file()]
    val = json.loads((out_dir / "validation.json").read_text(encoding="utf-8"))
    curr = json.loads((out_dir / "curriculum.json").read_text(encoding="utf-8"))
    html_text = (out_dir / "book.html").read_text(encoding="utf-8")
    svg_text = (out_dir / "knowledge_map.svg").read_text(encoding="utf-8")
    val_raw = (out_dir / "validation.json").read_text(encoding="utf-8")

    ids = set(ID_ATTR_RE.findall(html_text))
    hrefs = set(LINK_HREF_RE.findall(html_text))
    broken_links = sorted(h for h in hrefs if h not in ids)

    checks = {
        "no_missing_files": not missing,
        "row_count_matches": val["record_count"] == expected_rows,
        "no_broken_internal_links": not broken_links,
        "svg_valid_tag": "<svg" in svg_text and "</svg>" in svg_text,
        "has_concept_index": "concept-index" in ids,
        "has_knowledge_map": "knowledge-map" in ids,
        "no_local_paths": not bool(LOCAL_PATH_RE.search(val_raw)),
        "curriculum_nonempty": curr["selected_count"] >= 1,
    }
    return {
        "suite": name,
        "passed": all(checks.values()),
        "checks": checks,
        "broken_links": broken_links,
        "missing_files": missing,
        "metrics": {
            "records": val["record_count"],
            "concepts": val["concept_count"],
            "clusters": val["drill_cluster_count"],
            "core_size": curr["selected_count"],
            "coverage": curr["coverage_fraction"],
            "representativeness": curr.get("mean_representativeness"),
            "glossary_entries": val["glossary_entries"],
            "latex_findings": val["latex_audit_findings"],
            "tex_repairs": val["latex_repairs"]["repairs"],
            "wrapped_display_math": val["latex_repairs"]["wrapped_display_math"],
        },
    }


def _fetch_hf_sample(dataset: str, config: str, split: str, length: int = 12) -> list[dict[str, Any]]:
    """Fetch a bounded public sample from Hugging Face datasets-server."""
    import urllib.parse
    import urllib.request

    params = urllib.parse.urlencode({
        "dataset": dataset,
        "config": config,
        "split": split,
        "offset": 0,
        "length": length,
    })
    url = f"https://datasets-server.huggingface.co/rows?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "SpecificationProblemBook-SelfPlay/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return [r["row"] for r in (data.get("rows") or []) if isinstance(r, dict) and isinstance(r.get("row"), dict)]


def run_self_play(out_root: str | pathlib.Path | None = None, online: bool = False) -> dict[str, Any]:
    suites, wiki_graph = _sample_suites()
    results: list[dict[str, Any]] = []
    cross_editions: list[dict[str, Any]] = []
    online_skipped: list[dict[str, str]] = []

    if online:
        for ds_name, ds_id, cfg, sp in (
            ("hf_mbpp", "google-research-datasets/mbpp", "sanitized", "train"),
            ("hf_gsm8k", "openai/gsm8k", "main", "test"),
        ):
            try:
                rows = _fetch_hf_sample(ds_id, cfg, sp, length=12)
                if rows:
                    suites[ds_name] = rows
            except Exception as exc:  # pragma: no cover - network dependent
                online_skipped.append({"dataset": ds_id, "reason": str(exc)})

    ctx = tempfile.TemporaryDirectory() if out_root is None else None
    root = pathlib.Path(ctx.name if ctx else out_root)
    root.mkdir(parents=True, exist_ok=True)
    try:
        graph_path = root / "wiki_graph.json"
        graph_path.write_text(json.dumps(wiki_graph, indent=2), encoding="utf-8")

        for name, rows in suites.items():
            suite_dir = root / name
            suite_dir.mkdir(parents=True, exist_ok=True)
            data_path = suite_dir / "input.json"
            data_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
            budget = max(1, min(3, len(rows)))
            cli.main([
                "build",
                "--input", str(data_path),
                "--wiki-graph", str(graph_path),
                "--out", str(suite_dir / "book"),
                "--title", f"{name} Problem Book",
                "--curriculum-budget", str(budget),
                "--no-pdf",
            ])
            res = _check_book_invariants(name, suite_dir / "book", len(rows))
            results.append(res)

            dag = json.loads((suite_dir / "book" / "dag.json").read_text(encoding="utf-8"))
            cross_editions.append({
                "name": name,
                "concepts": {n["id"]: [name] for n in dag["nodes"] if n["problem_count"] > 0},
            })

        xlink = link_editions(cross_editions)
        report = {
            "schema": 1,
            "suite_count": len(results),
            "all_passed": all(r["passed"] for r in results),
            "cross_edition_bridges": xlink["bridge_count"],
            "online_skipped": online_skipped,
            "suites": results,
        }
        (root / "self_play_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        if ctx is not None:
            ctx.cleanup()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run autonomous self-play quality suite")
    parser.add_argument("--out", help="Directory to retain generated books and report JSON")
    parser.add_argument("--online", action="store_true", help="Also fetch public HF samples when network is available")
    args = parser.parse_args(argv)
    report = run_self_play(args.out, online=args.online)
    print(json.dumps(report, indent=2))
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
