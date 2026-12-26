"""Unit and end-to-end CLI tests for the unified compiler modules."""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import cli  # noqa: E402
from cross_link import link_editions, render_cross_links_html  # noqa: E402
from dag import build_concept_dag, order_problems_by_dag, render_knowledge_map_svg  # noqa: E402
from entropy import cluster_drill_variants, compute_entropy_weights, select_spanning_curriculum  # noqa: E402
from glossary import build_margin_glossary, render_margin_callout_html, render_margin_callout_tex  # noqa: E402
from latex_audit import audit_records, render_audit_html  # noqa: E402
from recipe import infer_recipe, load_bundle, validate_recipe  # noqa: E402
from tex_layout import repair_math_fragment, sanitize_path_value, sanitize_tex_block, wrap_long_display_math  # noqa: E402


class RecipeTests(unittest.TestCase):
    def test_validate_and_infer_recipe(self) -> None:
        rows = [
            {"id": "p1", "question": "Find x if $x^2=4$.", "answer": "2", "topic": "Algebra"},
            {"id": "p2", "question": "Compute $\\frac{1}{2}+\\frac{1}{3}$.", "answer": "5/6", "topic": "Arithmetic"},
        ]
        inferred = infer_recipe(rows, dataset="demo")
        self.assertEqual(inferred["schema"], 1)
        roles = {m["path"]: m["role"] for m in inferred["mapping"]}
        self.assertEqual(roles["question"], "Problem")
        self.assertEqual(roles["answer"], "Final answer")
        self.assertEqual(roles["topic"], "Topic")
        self.assertEqual(roles["id"], "Source ID")
        self.assertEqual(validate_recipe(inferred)["dataset"], "demo")

    def test_load_userscript_export_bundle(self) -> None:
        export = {
            "meta": {"schema": 1, "title": "Mini Book", "dataset": "org/mini"},
            "recipe": {
                "schema": 1,
                "platform": "huggingface",
                "dataset": "org/mini",
                "config": "default",
                "mapping": [
                    {"path": "q", "role": "Problem"},
                    {"path": "a", "role": "Final answer"},
                ],
            },
            "items": [
                {
                    "source": {"config": "default", "split": "train", "row": 0},
                    "truncated_cells": [],
                    "blocks": [
                        {"role": "Problem", "field": ["q"], "value": "What is 2+2?"},
                        {"role": "Final answer", "field": ["a"], "value": "4"},
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "export.json"
            p.write_text(json.dumps(export), encoding="utf-8")
            bundle = load_bundle(p)
            self.assertEqual(bundle["meta"]["title"], "Mini Book")
            self.assertEqual(len(bundle["records"]), 1)
            self.assertEqual(bundle["records"][0]["problem"], "What is 2+2?")
            self.assertEqual(bundle["records"][0]["answer"], "4")


class EntropyTests(unittest.TestCase):
    def test_entropy_weights_and_clustering(self) -> None:
        records = [
            {"source_id": "1", "problem": "Find the eigenvalues of the symmetric matrix $A$.", "solution": "Solve det(A - lambda I) = 0.", "topic": "Linear algebra"},
            {"source_id": "2", "problem": "Find the eigenvalues of the symmetric matrix $B$.", "solution": "Solve det(B - lambda I) = 0.", "topic": "Linear algebra"},
            {"source_id": "3", "problem": "Evaluate the probability of drawing two red marbles.", "solution": "Use conditional probability.", "topic": "Probability"},
        ]
        weights, _ = compute_entropy_weights([r["problem"] for r in records])
        self.assertIn("eigenvalues", weights)
        self.assertGreater(weights["probability"], weights["find"] if "find" in weights else 0.0)

        clusters = cluster_drill_variants(records, threshold=0.5)
        sizes = sorted(len(c["member_indices"]) for c in clusters)
        self.assertEqual(sizes, [1, 2])

        curr = select_spanning_curriculum(records, budget=2)
        self.assertEqual(curr["selected_count"], 2)
        # Should pick one linear algebra and one probability problem first.
        self.assertIn(2, curr["selected_indices"])
        self.assertTrue(0 in curr["selected_indices"] or 1 in curr["selected_indices"])


class DagAndGlossaryTests(unittest.TestCase):
    def test_dag_cycle_handling_svg_and_glossary(self) -> None:
        graph = {
            "pages": {
                "wiki:1": {"id": "wiki:1", "title": "Polynomial", "url": "https://en.wikipedia.org/wiki/Polynomial", "sections": [{"title": "Roots"}], "formulas": [{"tex": "p(x)=0"}]},
                "wiki:2": {"id": "wiki:2", "title": "Quadratic equation", "url": "https://en.wikipedia.org/wiki/Quadratic_equation", "sections": [{"title": "Formula"}], "formulas": [{"tex": "ax^2+bx+c=0"}]},
            },
            "edges": [
                {"source": "wiki:1", "target": "wiki:2"},
                {"source": "wiki:2", "target": "wiki:1"},
            ],
        }
        dag = build_concept_dag(graph, {"wiki:1": 3, "wiki:2": 1})
        self.assertEqual(dag["node_count"], 2)
        self.assertEqual(len(dag["cycle_breaks"]), 1)
        svg = render_knowledge_map_svg(dag, title="Test Map")
        self.assertIn("<svg", svg)
        self.assertIn("Polynomial", svg)

        records = [{"source_id": "a"}, {"source_id": "b"}]
        concepts = [["wiki:2"], ["wiki:1"]]
        order = order_problems_by_dag(records, concepts, dag)
        self.assertEqual(order[0], 1)

        gloss = build_margin_glossary(graph, concepts, order)
        self.assertEqual(gloss["entry_count"], 2)
        first_entry = gloss["entries"][0]
        self.assertIn("margin-note", render_margin_callout_html(first_entry))
        self.assertIn("\\marginpar", render_margin_callout_tex(first_entry))


class TexLayoutAndAuditTests(unittest.TestCase):
    def test_repair_wrap_and_path_sanitize(self) -> None:
        fixed, repairs = repair_math_fragment(r"\infy + \frac{1}{2")
        self.assertIn(r"\infty", fixed)
        self.assertTrue(fixed.endswith("}"))
        self.assertGreaterEqual(len(repairs), 2)

        long_eq = "a_1 + a_2 + a_3 + a_4 = b_1 + b_2 + b_3 + b_4 + c_1 + c_2 + c_3 + c_4 + d_1 + d_2"
        wrapped, did_wrap = wrap_long_display_math(long_eq, max_line_chars=50)
        self.assertTrue(did_wrap)
        self.assertIn("multline*", wrapped)

        san = sanitize_tex_block(r"Check $$\infy$$ and super_long_unbreakable_identifier_name_that_exceeds_limit.")
        self.assertGreaterEqual(len(san["repairs"]), 1)
        self.assertGreaterEqual(san["soft_break_count"], 1)

        self.assertEqual(
            sanitize_path_value(r"C:\Users\alice\Desktop\out\book.pdf"),
            "output/pdf/book.pdf",
        )

    def test_audit_report_and_html(self) -> None:
        records = [
            {
                "source_id": "Q7",
                "problem": r"Evaluate $\tims x$ and $$\begin{pmatrix}1&2\\3&4\end{pmatrix}$$.",
                "solution": "",
                "answer": "",
            }
        ]
        report = audit_records(records)
        self.assertEqual(report["total_math_expressions"], 2)
        self.assertEqual(report["repaired_count"], 1)
        self.assertEqual(report["fragile_count"], 1)
        html_out = render_audit_html(report)
        self.assertIn("Q7", html_out)
        self.assertIn(r"\times", html_out)


class CrossLinkAndCliTests(unittest.TestCase):
    def test_cross_link_editions(self) -> None:
        ed1 = {"name": "TheoremQA", "concepts": {"wiki:42": ["1", "5"], "wiki:99": ["2"]}}
        ed2 = {"name": "MBPP", "records": [{"source_id": "task_9", "concepts": ["wiki:42"]}]}
        report = link_editions([ed1, ed2])
        self.assertEqual(report["bridge_count"], 1)
        self.assertEqual(report["bridges"][0]["key"], "wiki:42")
        self.assertIn("TheoremQA", render_cross_links_html(report))

    def test_cli_build_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = pathlib.Path(td)
            data_path = td_path / "sample.json"
            graph_path = td_path / "graph.json"
            out_dir = td_path / "out"

            data_path.write_text(json.dumps([
                {
                    "id": "S1",
                    "question": r"Solve the polynomial equation $x^2 - 5x + 6 = 0$ with typo $\infy$.",
                    "solution": "Factor into (x-2)(x-3)=0.",
                    "answer": "2, 3",
                    "topic": "Polynomial",
                },
                {
                    "id": "S2",
                    "question": "Find the probability of rolling a prime number on a six-sided die.",
                    "solution": "Primes are 2, 3, 5 so probability is 3/6.",
                    "answer": "1/2",
                    "topic": "Probability",
                },
            ]), encoding="utf-8")

            graph_path.write_text(json.dumps({
                "pages": {
                    "wiki:10": {
                        "id": "wiki:10",
                        "title": "Polynomial",
                        "url": "https://en.wikipedia.org/wiki/Polynomial",
                        "sections": [{"title": "Degree"}],
                        "formulas": [{"tex": "p(x) = \\sum a_i x^i"}],
                    }
                },
                "edges": [],
            }), encoding="utf-8")

            rc = cli.main([
                "build",
                "--input", str(data_path),
                "--wiki-graph", str(graph_path),
                "--out", str(out_dir),
                "--curriculum-budget", "2",
                "--no-pdf",
            ])
            self.assertEqual(rc, 0)
            for name in (
                "recipe.json",
                "dag.json",
                "knowledge_map.svg",
                "drill_clusters.json",
                "curriculum.json",
                "glossary.json",
                "f_latex_audit.json",
                "f_latex_audit.html",
                "book.html",
                "book.tex",
                "validation.json",
            ):
                self.assertTrue((out_dir / name).is_file(), f"Missing {name}")

            val = json.loads((out_dir / "validation.json").read_text(encoding="utf-8"))
            self.assertEqual(val["record_count"], 2)
            self.assertEqual(val["glossary_entries"], 1)
            self.assertGreaterEqual(val["latex_audit_findings"], 1)
            self.assertIn("margin-note", (out_dir / "book.html").read_text(encoding="utf-8"))
            self.assertIn('id=\'concept-index\'', (out_dir / "book.html").read_text(encoding="utf-8"))


class AlgorithmUpgradeTests(unittest.TestCase):
    def test_skeleton_ast_complexity_and_facility_location(self) -> None:
        from entropy import ast_fingerprint, estimate_complexity, normalize_skeleton

        skel = normalize_skeleton(r"Alice has \left( 12 + 34 \right) apples.")
        self.assertNotIn("12", skel)
        self.assertNotIn(r"\left", skel)

        fp = ast_fingerprint("def foo(xs):\n    return [x * 2 for x in xs if x > 0]\n")
        self.assertIn("ast:functiondef", fp)
        self.assertIn("ast:listcomp", fp)

        easy = {"problem": "Compute 1+1.", "solution": "2"}
        hard = {
            "problem": r"Prove $\sum_{i=1}^{n} \frac{1}{i^2} \le \frac{\pi^2}{6}$ for all $n \ge 1$.",
            "solution": "Use telescoping bounds and induction. " * 20,
        }
        self.assertGreater(
            estimate_complexity(hard, ["inequalities", "sequences"]),
            estimate_complexity(easy, []),
        )

        curr = select_spanning_curriculum([easy, hard], budget=1, mode="facility_location")
        self.assertEqual(curr["mode"], "facility_location")
        self.assertIsNotNone(curr["mean_representativeness"])

    def test_self_play_suite_passes(self) -> None:
        import self_play

        report = self_play.run_self_play()
        self.assertTrue(report["all_passed"])
        self.assertEqual(report["suite_count"], 4)
        self.assertGreaterEqual(report["cross_edition_bridges"], 1)


class KnowledgeGraphHeuristicTests(unittest.TestCase):
    def test_lead_definition_asymmetry_and_ignored_sections(self) -> None:
        graph = {
            "pages": {
                "wiki:a": {"id": "wiki:a", "title": "Eigenvalue", "url": ""},
                "wiki:b": {"id": "wiki:b", "title": "Linear map", "url": ""},
                "wiki:c": {"id": "wiki:c", "title": "Quantum mechanics", "url": ""},
            },
            "edges": [
                # Eigenvalue's lead definition cites Linear map => Linear map precedes Eigenvalue.
                {"source": "wiki:a", "target": "wiki:b", "section_path": ["Introduction"]},
                # 'See also' link must be excluded from prerequisite ordering.
                {"source": "wiki:c", "target": "wiki:a", "section_path": ["See also"]},
            ],
        }
        dag = build_concept_dag(graph, {"wiki:a": 5, "wiki:b": 1, "wiki:c": 2})
        order = dag["bootstrapping_order"]
        self.assertLess(order.index("wiki:b"), order.index("wiki:a"))
        self.assertEqual(dag["edge_count"], 1)
        self.assertEqual(dag["edges"][0]["kind"], "lead_definition")

    def test_formula_skeleton_matching_idf(self) -> None:
        from dag import build_formula_index, match_formulas

        graph = {
            "pages": {
                "wiki:mod": {"id": "wiki:mod", "title": "Modular arithmetic", "formulas": [{"tex": r"a \equiv b \pmod{m}"}, {"tex": r"\frac{a}{b}"}]},
                "wiki:det": {"id": "wiki:det", "title": "Determinant", "formulas": [{"tex": r"\det(A) = \sum \frac{1}{n}"}]},
                "wiki:frac": {"id": "wiki:frac", "title": "Fraction", "formulas": [{"tex": r"\frac{p}{q}"}]},
            },
            "edges": [],
        }
        fidx = build_formula_index(graph)
        # Never mentions "Modular arithmetic" in English, only LaTeX operators.
        hits = match_formulas(r"Show that $7^4 \equiv 1 \pmod{5}$.", fidx)
        self.assertTrue(hits)
        self.assertEqual(hits[0]["page_id"], "wiki:mod")
        # Ubiquitous \frac alone should not emit a false positive.
        self.assertEqual(match_formulas(r"Simplify $\frac{1}{2}$.", fidx), [])

    def test_1hop_neighbor_cooccurrence_disambiguation(self) -> None:
        from dag import disambiguate_by_cooccurrence

        graph = {
            "pages": {
                "wiki:fm": {"id": "wiki:fm", "title": "Field (mathematics)"},
                "wiki:fp": {"id": "wiki:fp", "title": "Field (physics)"},
                "wiki:ring": {"id": "wiki:ring", "title": "Ring (mathematics)"},
            },
            "edges": [
                {"source": "wiki:fm", "target": "wiki:ring"},
            ],
        }
        kept, decisions = disambiguate_by_cooccurrence({"wiki:fm", "wiki:fp", "wiki:ring"}, graph)
        self.assertIn("wiki:fm", kept)
        self.assertNotIn("wiki:fp", kept)
        self.assertEqual(len(decisions), 1)
        self.assertEqual(decisions[0]["dropped"], ["wiki:fp"])


if __name__ == "__main__":
    unittest.main()


