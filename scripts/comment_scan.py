#!/usr/bin/env python3
import ast
import io
import json
import pathlib
import re
import sys
import tokenize

ROOT = pathlib.Path(__file__).resolve().parent.parent
MARK = "AI-CONTEXT:"
PY_ALLOWED = ("#!", "# type:", "# noqa", "# pragma", "# fmt:", "# ruff:", "# pyright:", "# mypy:", "# nosec")
JS_ALLOWED = ("// eslint-", "/* eslint-", "// @ts-expect-error", "// @ts-check", "/// <reference", "// @vitest-environment", "/* v8 ignore", "/* c8 ignore", "// prettier-ignore", "/* global ")
JS_EXTS = {".ts", ".js", ".mjs", ".cjs", ".vue"}


def allowed(text, prefixes):
    t = text.strip()
    return MARK in t.split("\n", 1)[0] or t.startswith(prefixes)


def scan_python_full(text):
    found = []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return scan_python_lines(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = getattr(node, "body", [])
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
                found.append((body[0].lineno, "docstring"))
    for tok in tokenize.generate_tokens(io.StringIO(text).readline):
        if tok.type == tokenize.COMMENT and not allowed(tok.string, PY_ALLOWED):
            found.append((tok.start[0], tok.string.strip()))
    return sorted(found)


def scan_python_lines(text):
    found = []
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if s.startswith("#") and not allowed(s, PY_ALLOWED):
            found.append((i, s))
        elif s.startswith(('"""', "'''")):
            found.append((i, "docstring"))
    return found


def strip_strings(line):
    out = []
    quote = None
    i = 0
    while i < len(line):
        c = line[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "\"'`":
            quote = c
        else:
            out.append(c)
        i += 1
    return "".join(out)


def scan_js(text, ext):
    found = []
    in_block = False
    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if in_block:
            if "*/" in s or "-->" in s:
                in_block = False
            continue
        if s.startswith(("/*", "<!--")):
            if not allowed(s, JS_ALLOWED):
                found.append((i, s[:80]))
            if "*/" not in s and "-->" not in s:
                in_block = True
            continue
        if s.startswith("//"):
            if not allowed(s, JS_ALLOWED):
                found.append((i, s[:80]))
            continue
        bare = strip_strings(line)
        m = re.search(r"(?<![:/])//(?!/)", bare)
        if m and re.search(r"\S", bare[: m.start()]):
            tail = bare[m.start():]
            if not allowed(tail, JS_ALLOWED):
                found.append((i, tail.strip()[:80]))
    return found


def find_comments(text, ext, fragment=False):
    if ext == ".py":
        return scan_python_lines(text) if fragment else scan_python_full(text)
    if ext in JS_EXTS:
        return scan_js(text, ext)
    return []


def main():
    cfg = json.loads((ROOT / ".claude" / "kit-config.json").read_text())
    exts = set(cfg["comment_guard_exts"])
    skip = cfg["comment_guard_skip_dirs"]
    bad = 0
    for base in cfg["comment_guard_roots"]:
        root = ROOT / base
        if not root.exists():
            continue
        for p in root.rglob("*"):
            rel = p.relative_to(ROOT).as_posix()
            if not p.is_file() or p.suffix not in exts:
                continue
            if any(rel.startswith(s.rstrip("/") + "/") or f"/{s.strip('/')}/" in f"/{rel}" for s in skip):
                continue
            try:
                text = p.read_text()
            except UnicodeDecodeError:
                continue
            for line, what in find_comments(text, p.suffix):
                print(f"{rel}:{line}: {what}")
                bad += 1
    if bad:
        print(f"comment scan: {bad} comment(s) or docstring(s). Delete them, or keep one line starting with {MARK}", file=sys.stderr)
        sys.exit(1)
    print("comment scan ok")


if __name__ == "__main__":
    main()
