"""Entropy-weighted term extraction, drill clustering, and spanning curriculum.

Pure Python standard library; zero LLM calls. Implements the Shannon entropy
and structural math fingerprinting ideas outlined in the project specification.
"""
from __future__ import annotations

import ast
import collections
import math
import re
from typing import Any

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_'-]{2,}")
MATH_CMD_RE = re.compile(r"\\[A-Za-z]+")
NUMBER_RE = re.compile(r"\b\d+(?:\.\d+)?\b")
PROPER_NOUN_NOISE = frozenset({
    "alice", "bob", "charlie", "david", "emma", "john", "mary", "michael",
    "anna", "sophie", "sam", "alex", "tom", "ben", "sarah", "lisa",
})

BASE_STOP = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "can", "will", "would", "could", "should",
    "what", "which", "when", "where", "who", "whom", "how", "why", "into", "onto",
    "than", "then", "there", "their", "they", "them", "these", "those", "such",
    "some", "any", "all", "both", "each", "more", "most", "other", "also", "only",
    "about", "after", "before", "between", "through", "during", "given", "find",
    "compute", "determine", "show", "prove", "value", "number", "using", "used",
    "let", "suppose", "consider", "assume", "following", "problem", "answer",
    "solution", "does", "did", "been", "being", "its", "our", "your", "you", "one",
    "two", "three", "four", "five",
})

STRUCTURAL_PATTERNS: dict[str, re.Pattern[str]] = {
    "math_blocks": re.compile(r"\$\$[\s\S]*?\$\$|\$[^$]+\$|\\\[[\s\S]*?\\\]|\\\([\s\S]*?\\\)"),
    "fractions": re.compile(r"\\[cdt]?frac\b"),
    "sums": re.compile(r"\\sum\b"),
    "integrals": re.compile(r"\\i*int\b|\\oint\b"),
    "limits": re.compile(r"\\lim\b"),
    "matrices": re.compile(r"\\begin\{[pbBvV]?matrix\}|\\begin\{array\}"),
    "inequalities": re.compile(r"\\(?:le|leq|ge|geq|ne|neq)\b|[<>]"),
    "modular": re.compile(r"\\pmod\b|\\bmod\b|\bmodulo\b|\bcongruent\b", re.I),
    "probability": re.compile(r"\bprobability\b|\bexpected value\b|\bvariance\b|\\mathbb\{E\}", re.I),
    "quantifiers": re.compile(r"\\forall\b|\\exists\b|\bfor all\b|\bthere exists\b", re.I),
    "code_blocks": re.compile(r"```|\bdef\s+\w+\s*\(|\bclass\s+\w+"),
    "cuda_ops": re.compile(r"\btorch\.|\bnn\.Module\b|\b__global__\b|\bcuda\b", re.I),
}


def normalize_skeleton(text: str) -> str:
    """Mask numeric literals, display sizing noise, and common character names."""
    out = re.sub(r"\\(?:left|right|displaystyle)\b", " ", str(text))
    out = NUMBER_RE.sub(" NUM ", out)
    return out


def ast_fingerprint(code_text: str) -> dict[str, int]:
    """Return a compact Python AST node histogram if text parses as Python."""
    src = str(code_text or "").strip()
    if not src or ("def " not in src and "class " not in src and "return " not in src):
        return {}
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    counts: collections.Counter[str] = collections.Counter()
    interesting = (
        ast.For, ast.While, ast.If, ast.ListComp, ast.DictComp, ast.SetComp,
        ast.FunctionDef, ast.ClassDef, ast.Lambda, ast.Try, ast.RecursionError if hasattr(ast, "RecursionError") else ast.Yield,
        ast.Call, ast.Subscript, ast.BinOp,
    )
    for node in ast.walk(tree):
        if isinstance(node, interesting):
            counts["ast:" + type(node).__name__.lower()] += 1
    return dict(counts)


def _max_brace_depth(text: str) -> int:
    depth = 0
    best = 0
    for ch in text:
        if ch in "{([":
            depth += 1
            best = max(best, depth)
        elif ch in "})]":
            depth = max(0, depth - 1)
    return best


def estimate_complexity(record: dict[str, Any], concepts: list[str] | None = None) -> float:
    """Transparent heuristic difficulty score (higher = likely harder).

    Combines expression nesting depth, evidenced concept count, structural
    math/code atom count, and log solution length. Not a ground-truth grade.
    """
    prob = str(record.get("problem") or "")
    sol = str(record.get("solution") or "")
    depth = min(_max_brace_depth(prob), 12)
    struct_count = len(structural_fingerprint(prob))
    ast_count = len(ast_fingerprint(record.get("code") or sol))
    concept_count = len(concepts or ())
    sol_len = math.log1p(len(sol))
    prob_len = math.log1p(len(prob))
    score = 0.45 * depth + 0.75 * struct_count + 0.4 * ast_count + 1.1 * concept_count + 0.25 * sol_len + 0.15 * prob_len
    return round(score, 3)


def structural_fingerprint(text: str) -> dict[str, int]:
    """Count domain-relevant structural math and code atoms in a text."""
    fp = {name: len(pat.findall(text)) for name, pat in STRUCTURAL_PATTERNS.items() if pat.search(text)}
    fp.update(ast_fingerprint(text))
    return fp


def tokenize_terms(text: str) -> list[str]:
    """Extract normalized prose terms and LaTeX commands (excluding glue words)."""
    skeleton = normalize_skeleton(text)
    terms: list[str] = []
    for cmd in MATH_CMD_RE.findall(skeleton):
        if cmd not in {r"\left", r"\right", r"\text", r"\mathrm", r"\mathbf", r"\displaystyle", r"\quad", r"\qquad"}:
            terms.append("tex:" + cmd[1:].lower())
    for word in WORD_RE.findall(skeleton):
        w = word.lower().strip("'-")
        if len(w) >= 3 and w not in BASE_STOP and w not in PROPER_NOUN_NOISE and w != "num" and not w.startswith("tex:"):
            terms.append(w)
    return terms


def compute_entropy_weights(docs: list[str]) -> tuple[dict[str, float], list[dict[str, float]]]:
    """Compute inverse-entropy / TF-IDF weights across a corpus of problems.

    High-entropy terms spread uniformly across almost every problem (glue words)
    receive lower weight; concentrated technical terms receive higher weight.
    """
    n = max(1, len(docs))
    doc_counts: list[collections.Counter[str]] = [collections.Counter(tokenize_terms(d)) for d in docs]
    total_counts: collections.Counter[str] = collections.Counter()
    df: collections.Counter[str] = collections.Counter()
    for c in doc_counts:
        total_counts.update(c)
        for term in c:
            df[term] += 1

    max_h = math.log(n) if n > 1 else 1.0
    weights: dict[str, float] = {}
    for term, total in total_counts.items():
        entropy = 0.0
        for c in doc_counts:
            cnt = c.get(term, 0)
            if cnt:
                p = cnt / total
                entropy -= p * math.log(p)
        norm_h = (entropy / max_h) if max_h > 0 else 0.0
        idf = math.log((n + 1) / (df[term] + 1)) + 1.0
        # Combine dispersion (1 - normalized Shannon entropy) with IDF.
        weights[term] = round((1.0 - 0.55 * norm_h) * idf, 4)

    vectors: list[dict[str, float]] = []
    for c in doc_counts:
        vec = {t: (1.0 + math.log(cnt)) * weights.get(t, 0.0) for t, cnt in c.items() if weights.get(t, 0.0) > 0}
        vectors.append(vec)
    return weights, vectors


def _cosine(a: dict[str, float], b: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(val * b.get(k, 0.0) for k, val in a.items())
    if dot == 0.0:
        return 0.0
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def _combined_vector(term_vec: dict[str, float], struct_fp: dict[str, int]) -> dict[str, float]:
    out = dict(term_vec)
    for k, v in struct_fp.items():
        out[f"struct:{k}"] = 0.65 * (1.0 + math.log(v))
    return out


def cluster_drill_variants(
    records: list[dict[str, Any]],
    threshold: float = 0.62,
) -> list[dict[str, Any]]:
    """Group near-duplicate / drill-variant problems using cosine similarity.

    Returns clusters sorted by size descending. Heuristic only; never claims
    mathematical equivalence.
    """
    docs = [f"{r.get('problem', '')}\n{r.get('solution', '')}" for r in records]
    _, term_vecs = compute_entropy_weights(docs)
    combined = [
        _combined_vector(tv, structural_fingerprint(doc))
        for tv, doc in zip(term_vecs, docs)
    ]

    clusters: list[dict[str, Any]] = []
    centroids: list[dict[str, float]] = []

    for idx, (rec, vec) in enumerate(zip(records, combined)):
        best_c = -1
        best_sim = 0.0
        for c_idx, cent in enumerate(centroids):
            sim = _cosine(vec, cent)
            if sim > best_sim:
                best_sim = sim
                best_c = c_idx
        if best_c >= 0 and best_sim >= threshold:
            clusters[best_c]["member_ids"].append(rec.get("source_id", str(idx)))
            clusters[best_c]["member_indices"].append(idx)
            clusters[best_c]["max_similarity"] = round(max(clusters[best_c]["max_similarity"], best_sim), 4)
        else:
            top_terms = sorted(
                ((k, v) for k, v in vec.items() if not k.startswith("struct:")),
                key=lambda kv: -kv[1],
            )[:5]
            clusters.append({
                "cluster_id": len(clusters) + 1,
                "representative_index": idx,
                "representative_id": rec.get("source_id", str(idx)),
                "member_indices": [idx],
                "member_ids": [rec.get("source_id", str(idx))],
                "signature_terms": [t for t, _ in top_terms],
                "max_similarity": 1.0,
                "heuristic": True,
            })
            centroids.append(vec)

    clusters.sort(key=lambda c: (-len(c["member_indices"]), c["representative_index"]))
    return clusters


def select_spanning_curriculum(
    records: list[dict[str, Any]],
    budget: int | None = None,
    concepts_by_index: list[list[str]] | None = None,
    top_terms_per_problem: int = 8,
    mode: str = "facility_location",
) -> dict[str, Any]:
    """Select a greedy submodular minimum spanning curriculum.

    Supports two modes:
    - ``facility_location`` (default): balances cosine representativeness across
      all problems with rare concept/topic/structural feature coverage.
    - ``coverage``: pure weighted set cover over features.
    """
    n = len(records)
    if n == 0:
        return {"budget": 0, "mode": mode, "selected_indices": [], "selected_ids": [], "coverage_fraction": 0.0, "steps": []}

    target = n if budget is None else max(1, min(budget, n))
    docs = [f"{r.get('problem', '')}\n{r.get('solution', '')}" for r in records]
    _, term_vecs = compute_entropy_weights(docs)
    combined_vecs = [
        _combined_vector(tv, structural_fingerprint(doc))
        for tv, doc in zip(term_vecs, docs)
    ]

    feature_sets: list[set[str]] = []
    universe: dict[str, float] = {}
    for idx, (rec, tv, doc) in enumerate(zip(records, term_vecs, docs)):
        feats: set[str] = set()
        if concepts_by_index and idx < len(concepts_by_index):
            for c in concepts_by_index[idx]:
                key = f"concept:{c}"
                feats.add(key)
                universe[key] = 4.0
        topic = str(rec.get("topic") or "").strip()
        if topic:
            key = f"topic:{topic}"
            feats.add(key)
            universe[key] = 3.0
        for sk in structural_fingerprint(doc):
            key = f"struct:{sk}"
            feats.add(key)
            universe[key] = 2.0
        for term, _ in sorted(tv.items(), key=lambda kv: -kv[1])[:top_terms_per_problem]:
            key = f"term:{term}"
            feats.add(key)
            universe[key] = 1.0
        feature_sets.append(feats)

    total_weight = sum(universe.values()) or 1.0
    covered: set[str] = set()
    remaining = set(range(n))
    selected: list[int] = []
    steps: list[dict[str, Any]] = []

    use_fl = mode == "facility_location" and n <= 1200
    best_sim_to_selected = [0.0] * n
    sim_cache: dict[tuple[int, int], float] = {}

    def sim(i: int, j: int) -> float:
        if i == j:
            return 1.0
        key = (i, j) if i < j else (j, i)
        if key not in sim_cache:
            sim_cache[key] = _cosine(combined_vecs[i], combined_vecs[j])
        return sim_cache[key]

    while remaining and len(selected) < target:
        def gain_fn(i: int) -> tuple[float, int]:
            cov_gain = sum(universe[f] for f in feature_sets[i] - covered)
            if not use_fl:
                return (cov_gain, -i)
            fl_gain = sum(max(0.0, sim(i, j) - best_sim_to_selected[j]) for j in range(n))
            return (cov_gain + 3.0 * fl_gain, -i)

        best_idx = max(remaining, key=gain_fn)
        new_feats = feature_sets[best_idx] - covered
        cov_gain = sum(universe[f] for f in new_feats)
        if cov_gain == 0.0 and not use_fl and selected:
            break
        remaining.remove(best_idx)
        selected.append(best_idx)
        covered |= new_feats
        if use_fl:
            for j in range(n):
                s = sim(best_idx, j)
                if s > best_sim_to_selected[j]:
                    best_sim_to_selected[j] = s
        cov_weight = sum(universe[f] for f in covered)
        steps.append({
            "step": len(selected),
            "index": best_idx,
            "source_id": records[best_idx].get("source_id", str(best_idx)),
            "marginal_gain": round(cov_gain, 3),
            "cumulative_coverage": round(cov_weight / total_weight, 4),
            "new_concepts": sorted(f[8:] for f in new_feats if f.startswith("concept:")),
            "new_topics": sorted(f[6:] for f in new_feats if f.startswith("topic:")),
        })

    final_cov = sum(universe[f] for f in covered) / total_weight
    mean_rep = (sum(best_sim_to_selected) / n) if use_fl else None
    return {
        "total_problems": n,
        "budget": target,
        "mode": "facility_location" if use_fl else "coverage",
        "selected_count": len(selected),
        "selected_indices": selected,
        "selected_ids": [records[i].get("source_id", str(i)) for i in selected],
        "coverage_fraction": round(final_cov, 4),
        "mean_representativeness": round(mean_rep, 4) if mean_rep is not None else None,
        "feature_universe_size": len(universe),
        "steps": steps,
    }
