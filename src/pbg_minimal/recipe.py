"""Unified schema-1 recipe loader and dataset normalizer.

Compatible with recipes and Data JSON exports produced by
userscripts/Problem-Book.user.js as well as plain JSON/JSONL/CSV datasets.
"""
from __future__ import annotations

import csv
import json
import pathlib
from typing import Any

SCHEMA_VERSION = 1

ROLES: tuple[str, ...] = (
    "Ignore",
    "Problem",
    "Solution",
    "Final answer",
    "Tests",
    "Topic",
    "Difficulty",
    "Supporting material",
    "Source ID",
    "Choices",
    "Code",
    "Asset",
)

ROLE_ALIASES: dict[str, str] = {r.casefold(): r for r in ROLES}
ROLE_ALIASES.update({
    "question": "Problem",
    "prompt": "Problem",
    "answer": "Final answer",
    "explanation": "Solution",
    "worked_explanation": "Solution",
    "support": "Supporting material",
    "id": "Source ID",
    "source_id": "Source ID",
    "task_id": "Source ID",
    "theorem": "Topic",
    "field": "Topic",
    "subfield": "Topic",
})

HEURISTIC_FIELDS: dict[str, tuple[str, ...]] = {
    "Problem": (
        "question", "problem", "prompt", "instruction", "query",
        "problem_statement", "question_text", "problem_text", "task", "input", "text",
    ),
    "Solution": (
        "solution", "reference_solution", "reference_implementation",
        "canonical_solution", "explanation", "rationale", "worked_solution",
        "completion", "response", "output", "cot_content",
    ),
    "Final answer": (
        "answer", "answers", "final_answer", "target", "correct_answer",
        "answer_key", "answer_latex", "answer_number", "label", "answer_idx",
    ),
    "Tests": ("tests", "test", "test_list", "assertions", "unit_tests"),
    "Topic": (
        "topic", "theorem", "field", "subfield", "subject", "category",
        "domain", "tags", "concept", "concepts",
    ),
    "Difficulty": ("difficulty", "level", "grade", "tier"),
    "Supporting material": ("support", "context", "passage", "hints", "hint", "lecture"),
    "Source ID": ("id", "task_id", "problem_id", "problemid", "question_id", "uid", "unique_id", "source_id", "index"),
    "Choices": ("choices", "options", "answer_choices", "candidates"),
    "Code": ("code", "starter_code", "reference_code"),
    "Asset": ("picture", "image", "diagram", "asset", "assets"),
}


def canonical_role(role: str) -> str:
    """Normalize a role name to the canonical userscript schema-1 role."""
    cleaned = str(role or "Ignore").strip()
    if cleaned in ROLES:
        return cleaned
    return ROLE_ALIASES.get(cleaned.casefold(), "Ignore")


def validate_recipe(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a schema-1 mapping recipe."""
    if not isinstance(spec, dict):
        raise ValueError("Recipe must be a JSON object")
    schema = spec.get("schema", SCHEMA_VERSION)
    if schema != SCHEMA_VERSION:
        raise ValueError(f"Unsupported recipe schema {schema!r}; expected {SCHEMA_VERSION}")
    mapping = spec.get("mapping")
    if not isinstance(mapping, list):
        raise ValueError("Recipe 'mapping' must be a list of {path, role} objects")

    normalized_mapping: list[dict[str, str]] = []
    for entry in mapping:
        if not isinstance(entry, dict) or "path" not in entry:
            raise ValueError(f"Invalid mapping entry: {entry!r}")
        path = str(entry["path"]).strip()
        if not path:
            raise ValueError("Mapping entry 'path' cannot be empty")
        role = canonical_role(str(entry.get("role", "Ignore")))
        normalized_mapping.append({"path": path, "role": role})

    out: dict[str, Any] = {
        "schema": SCHEMA_VERSION,
        "platform": str(spec.get("platform", "local")),
        "dataset": str(spec.get("dataset", "local-dataset")),
        "config": str(spec.get("config", "default")),
        "mapping": normalized_mapping,
    }
    if spec.get("file"):
        out["file"] = str(spec["file"])
    return out


def _norm_key(key: str) -> str:
    import re
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(key))
    return s.casefold().replace("-", "_").replace(" ", "_")


def infer_recipe(rows: list[dict[str, Any]], dataset: str = "local-dataset") -> dict[str, Any]:
    """Infer a best-effort schema-1 mapping recipe from sample records."""
    import re
    keys: list[str] = []
    seen: set[str] = set()
    for row in rows[:25]:
        if isinstance(row, dict):
            for k in row:
                if k not in seen:
                    seen.add(k)
                    keys.append(str(k))

    norm_keys = {_norm_key(k) for k in keys}
    has_primary_problem = bool(norm_keys & {"question", "problem", "prompt", "instruction", "problem_statement", "question_text"})

    mapping: list[dict[str, str]] = []
    for k in keys:
        norm = _norm_key(k)
        role = "Ignore"
        if re.fullmatch(r"(?:image|picture|diagram|figure)_?\d+", norm):
            role = "Asset"
        elif norm == "task" and has_primary_problem:
            role = "Ignore"
        else:
            for candidate_role, names in HEURISTIC_FIELDS.items():
                if norm in names:
                    role = candidate_role
                    break
        mapping.append({"path": k, "role": role})

    return validate_recipe({
        "schema": SCHEMA_VERSION,
        "platform": "local",
        "dataset": dataset,
        "config": "default",
        "mapping": mapping,
    })


def _get_path(obj: Any, path: str) -> Any:
    """Resolve a dotted path inside a nested dict/list record."""
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
    return cur


def _stringify(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, str):
        return val
    if isinstance(val, (int, float, bool)):
        return str(val)
    if isinstance(val, dict) and isinstance(val.get("text"), list) and isinstance(val.get("label"), list):
        return "\n".join(f"{lbl}. {txt}" for lbl, txt in zip(val["label"], val["text"]))
    if isinstance(val, dict) and isinstance(val.get("src"), str) and val["src"].startswith("https://"):
        return val["src"]
    if isinstance(val, list) and all(isinstance(x, (str, int, float, bool)) for x in val):
        return "\n".join(str(x) for x in val)
    return json.dumps(val, ensure_ascii=False)


def _normalize_userscript_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert userscript Data JSON `items` into canonical problem records."""
    records: list[dict[str, Any]] = []
    for idx, item in enumerate(items):
        blocks = item.get("blocks") or []
        by_role: dict[str, list[str]] = {}
        for block in blocks:
            role = canonical_role(block.get("role", "Ignore"))
            val = _stringify(block.get("value"))
            if val.strip():
                by_role.setdefault(role, []).append(val)

        source = item.get("source") or {}
        source_id = (by_role.get("Source ID") or [None])[0]
        if source_id is None:
            row_idx = source.get("row", idx)
            source_id = str(row_idx)

        records.append({
            "id": idx,
            "source_id": str(source_id),
            "problem": "\n\n".join(by_role.get("Problem", [])),
            "solution": "\n\n".join(by_role.get("Solution", [])),
            "answer": "\n".join(by_role.get("Final answer", [])),
            "support": "\n\n".join(by_role.get("Supporting material", [])),
            "topic": " / ".join(by_role.get("Topic", [])),
            "difficulty": (by_role.get("Difficulty") or [""])[0],
            "tests": by_role.get("Tests", []),
            "code": "\n\n".join(by_role.get("Code", [])),
            "choices": by_role.get("Choices", []),
            "assets": by_role.get("Asset", []),
            "provenance": {
                "config": source.get("config", ""),
                "split": source.get("split", ""),
                "row": source.get("row", idx),
                "truncated_cells": list(item.get("truncated_cells") or []),
            },
        })
    return records


def _apply_recipe_to_rows(
    rows: list[dict[str, Any]],
    recipe: dict[str, Any],
) -> list[dict[str, Any]]:
    """Map raw dict rows into canonical problem records using a validated recipe."""
    records: list[dict[str, Any]] = []
    for idx, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        by_role: dict[str, list[str]] = {}
        for entry in recipe["mapping"]:
            role = entry["role"]
            if role == "Ignore":
                continue
            raw_val = _get_path(row, entry["path"])
            text = _stringify(raw_val)
            if text.strip():
                by_role.setdefault(role, []).append(text)

        source_id = (by_role.get("Source ID") or [str(idx)])[0]
        records.append({
            "id": idx,
            "source_id": str(source_id),
            "problem": "\n\n".join(by_role.get("Problem", [])),
            "solution": "\n\n".join(by_role.get("Solution", [])),
            "answer": "\n".join(by_role.get("Final answer", [])),
            "support": "\n\n".join(by_role.get("Supporting material", [])),
            "topic": " / ".join(by_role.get("Topic", [])),
            "difficulty": (by_role.get("Difficulty") or [""])[0],
            "tests": by_role.get("Tests", []),
            "code": "\n\n".join(by_role.get("Code", [])),
            "choices": by_role.get("Choices", []),
            "assets": by_role.get("Asset", []),
            "provenance": {
                "config": recipe.get("config", "default"),
                "split": "input",
                "row": idx,
                "truncated_cells": [],
            },
        })
    return records


def load_raw_records(path: str | pathlib.Path) -> tuple[Any, str]:
    """Load JSON, JSONL, or CSV/TSV dataset file."""
    p = pathlib.Path(path)
    suffix = p.suffix.casefold()
    text = p.read_text(encoding="utf-8-sig")

    if suffix == ".jsonl":
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        return rows, "jsonl"
    if suffix in {".csv", ".tsv"}:
        delim = "\t" if suffix == ".tsv" else ","
        reader = csv.DictReader(text.splitlines(), delimiter=delim)
        return list(reader), "csv"
    data = json.loads(text)
    if isinstance(data, dict) and isinstance(data.get("items"), list) and "recipe" in data:
        return data, "userscript_export"
    if isinstance(data, dict):
        for key in ("records", "data", "rows"):
            if isinstance(data.get(key), list):
                return data[key], "json_wrapped"
    if isinstance(data, list):
        return data, "json_list"
    raise ValueError(f"Unsupported dataset shape in {p.name}")


def load_bundle(
    input_path: str | pathlib.Path,
    recipe_path: str | pathlib.Path | None = None,
    title: str | None = None,
) -> dict[str, Any]:
    """Load any supported dataset + optional recipe into a canonical bundle.

    Returns dict with keys: `meta`, `recipe`, `records`.
    """
    p = pathlib.Path(input_path)
    payload, kind = load_raw_records(p)

    explicit_recipe = None
    if recipe_path is not None:
        explicit_recipe = validate_recipe(
            json.loads(pathlib.Path(recipe_path).read_text(encoding="utf-8-sig"))
        )

    if kind == "userscript_export":
        recipe = explicit_recipe or validate_recipe(payload["recipe"])
        meta = dict(payload.get("meta") or {})
        meta.setdefault("schema", SCHEMA_VERSION)
        meta.setdefault("title", title or f"{recipe['dataset']} Problem Book")
        meta.setdefault("dataset", recipe["dataset"])
        meta.setdefault("platform", recipe["platform"])
        records = _normalize_userscript_items(payload["items"])
        return {"meta": meta, "recipe": recipe, "records": records}

    rows = payload
    recipe = explicit_recipe or infer_recipe(rows, dataset=p.stem)
    records = _apply_recipe_to_rows(rows, recipe)
    meta = {
        "schema": SCHEMA_VERSION,
        "title": title or f"{p.stem.replace('_', ' ').title()} Problem Book",
        "dataset": recipe["dataset"],
        "platform": recipe["platform"],
        "config": recipe["config"],
        "input_kind": kind,
        "record_count": len(records),
    }
    return {"meta": meta, "recipe": recipe, "records": records}
