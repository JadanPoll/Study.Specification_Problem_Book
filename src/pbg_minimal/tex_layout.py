"""Overfull-box guard, fragile LaTeX repair, and validation path sanitizer.

Addresses long display equations, unbreakable tokens, source TeX typos, and
machine-specific absolute paths in committed validation JSON files.
"""
from __future__ import annotations

import pathlib
import re
from typing import Any

TYPO_FIXES: tuple[tuple[str, str], ...] = (
    (r"\infy", r"\infty"),
    (r"\tims", r"\times"),
    (r"\athrm", r"\mathrm"),
    (r"\leT", r"\le T"),
    (r"\tfrac", r"\frac"),
    (r"\dfrac", r"\frac"),
)

DISPLAY_MATH_RE = re.compile(r"(?<!\\)\$\$([\s\S]*?)(?<!\\)\$\$|\\\[([\s\S]*?)\\\]")
INLINE_MATH_RE = re.compile(r"(?<![\\$])\$(?!\$)([^$\n]+?)(?<![\\$])\$(?!\$)|\\\(([\s\S]*?)\\\)")
LONG_TOKEN_RE = re.compile(r"[A-Za-z0-9_./:-]{36,}")
ABS_WIN_PATH_RE = re.compile(r"^[A-Za-z]:\\.+?\\([^\\]+)$")


def repair_math_fragment(tex: str) -> tuple[str, list[dict[str, str]]]:
    """Repair common source TeX defects while recording every modification."""
    repairs: list[dict[str, str]] = []
    out = tex.replace("\r\n", "\n")

    for old, new in TYPO_FIXES:
        if old in out:
            out = out.replace(old, new)
            repairs.append({"kind": "command_typo", "from": old, "to": new})

    # Balance unescaped braces.
    balance = 0
    chars: list[str] = []
    for tok in re.findall(r"\\[{}]|.", out, re.S):
        if tok == "{":
            balance += 1
            chars.append(tok)
        elif tok == "}":
            if balance > 0:
                balance -= 1
                chars.append(tok)
            else:
                chars.append(r"\}")
                repairs.append({"kind": "escaped_extra_rbrace", "from": "}", "to": r"\}"})
        else:
            chars.append(tok)
    out = "".join(chars)
    if balance > 0:
        out += "}" * balance
        repairs.append({"kind": "closed_unbalanced_brace", "from": "{", "to": "}" * balance})

    return out, repairs


def _split_top_level(tex: str, sep: str) -> list[str]:
    """Split TeX string on ``sep`` only when brace depth is zero."""
    parts: list[str] = []
    depth = 0
    start = 0
    i = 0
    n = len(tex)
    m = len(sep)
    while i < n:
        ch = tex[i]
        if ch == "\\" and i + 1 < n:
            if depth == 0 and tex.startswith(sep, i):
                parts.append(tex[start:i])
                i += m
                start = i
                continue
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(0, depth - 1)
        elif depth == 0 and tex.startswith(sep, i):
            parts.append(tex[start:i])
            i += m
            start = i
            continue
        i += 1
    parts.append(tex[start:])
    return parts


def wrap_long_display_math(tex: str, max_line_chars: int = 72) -> tuple[str, bool]:
    """Convert overly wide single-line display equations to multi-line splits."""
    stripped = tex.strip()
    if (
        len(stripped) <= max_line_chars
        or "\n" in stripped
        or r"\begin{" in stripped
    ):
        return stripped, False

    # Prefer breaking around top-level relation operators (brace depth 0 only).
    for op in (" = ", " \\leq ", " \\geq ", " \\le ", " \\ge ", " \\approx ", " \\to ", " \\implies "):
        if op in stripped:
            parts = _split_top_level(stripped, op)
            if len(parts) >= 2:
                joined = f" \\\\\n  {op.strip()} ".join(p.strip() for p in parts)
                return f"\\begin{{multline*}}\n  {joined}\n\\end{{multline*}}", True

    # Fallback: break on top-level addition only (never inside \frac{...}{...}).
    if " + " in stripped and len(stripped) > max_line_chars + 16:
        parts = _split_top_level(stripped, " + ")
        if len(parts) >= 2:
            lines = []
            cur = parts[0]
            for p in parts[1:]:
                if len(cur) + len(p) + 3 > max_line_chars:
                    lines.append(cur.strip())
                    cur = "+ " + p
                else:
                    cur += " + " + p
            lines.append(cur.strip())
            if len(lines) > 1:
                return "\\begin{multline*}\n  " + " \\\\\n  ".join(lines) + "\n\\end{multline*}", True

    return stripped, False


def soft_break_prose(text: str) -> tuple[str, int]:
    """Insert TeX \\allowbreak{} hints inside long unbreakable tokens."""
    breaks = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal breaks
        tok = match.group(0)
        broken = tok.replace("_", r"_\allowbreak{}").replace("/", r"/\allowbreak{}")
        if broken != tok:
            breaks += 1
        return broken

    out = LONG_TOKEN_RE.sub(repl, text)
    return out, breaks


def sanitize_tex_block(text: str, max_display_chars: int = 72) -> dict[str, Any]:
    """Apply math repairs, display wrapping, and long-token breaks to a text."""
    repairs: list[dict[str, str]] = []
    wrapped_count = 0

    def fix_display(m: re.Match[str]) -> str:
        nonlocal wrapped_count
        body = m.group(1) if m.group(1) is not None else m.group(2)
        fixed, r = repair_math_fragment(body)
        repairs.extend(r)
        wrapped, did_wrap = wrap_long_display_math(fixed, max_line_chars=max_display_chars)
        if did_wrap:
            wrapped_count += 1
            repairs.append({"kind": "wrapped_display_math", "from": "single-line", "to": "multline*"})
            return f"\n{wrapped}\n"
        return f"\\[{wrapped}\\]"

    def fix_inline(m: re.Match[str]) -> str:
        body = m.group(1) if m.group(1) is not None else m.group(2)
        fixed, r = repair_math_fragment(body)
        repairs.extend(r)
        return f"${fixed}$"

    step1 = DISPLAY_MATH_RE.sub(fix_display, text)
    step2 = INLINE_MATH_RE.sub(fix_inline, step1)
    step3, break_count = soft_break_prose(step2)
    return {
        "text": step3,
        "repairs": repairs,
        "wrapped_display_count": wrapped_count,
        "soft_break_count": break_count,
    }


def sanitize_path_value(val: Any) -> Any:
    """Replace machine-specific absolute paths with portable basename/relative form."""
    if isinstance(val, str):
        win = ABS_WIN_PATH_RE.match(val)
        if win:
            return f"output/pdf/{win.group(1)}"
        if val.startswith(("/home/", "/Users/", "/tmp/")):
            p = pathlib.PurePosixPath(val)
            return f"output/{p.name}"
        return val
    if isinstance(val, list):
        return [sanitize_path_value(x) for x in val]
    if isinstance(val, dict):
        return {k: sanitize_path_value(v) for k, v in val.items()}
    return val


def sanitize_validation_report(path: str | pathlib.Path, write: bool = True) -> dict[str, Any]:
    """Sanitize absolute local paths inside a validation JSON file."""
    p = pathlib.Path(path)
    original = json_load(p)
    cleaned = sanitize_path_value(original)
    if write and cleaned != original:
        p.write_text(json_dumps(cleaned), encoding="utf-8")
    return cleaned


def json_load(path: pathlib.Path) -> Any:
    import json
    return json.loads(path.read_text(encoding="utf-8-sig"))


def json_dumps(obj: Any) -> str:
    import json
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
