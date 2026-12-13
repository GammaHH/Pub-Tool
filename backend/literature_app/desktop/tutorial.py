"""First-run tutorial source and per-installation "seen" state.

The tutorial ships as tutorial.html beside this module: one <section> per step,
with data-title and an optional data-target naming a data-tour element to
spotlight. Only developer mode may rewrite it; the "seen" flag lives in
app_settings. The frontend sanitises again before rendering.
"""
from __future__ import annotations

import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path

CONTENT_PATH = Path(__file__).with_name("tutorial.html")
MAX_SOURCE, MAX_STEPS = 64_000, 30
BLOCKED_TAGS = {"script", "iframe", "object", "embed", "style", "link", "meta", "form", "base", "frame", "frameset"}


class _Checker(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections, self.errors = 0, []

    def handle_starttag(self, tag, attrs):
        if tag in BLOCKED_TAGS:
            self.errors.append(f"不允許 <{tag}>")
        for name, value in attrs:
            if name.startswith("on"):
                self.errors.append(f"不允許事件屬性 {name}")
            if value and re.match(r"\s*(javascript|vbscript|data):", value, re.I):
                self.errors.append(f"{name} 不允許腳本網址")
        if tag == "section":
            self.sections += 1
            values = dict(attrs)
            if not (values.get("data-title") or "").strip():
                self.errors.append(f"第 {self.sections} 個 <section> 缺少 data-title")
            target = values.get("data-target") or ""
            if target and not re.fullmatch(r"[a-z0-9-]{1,40}", target):
                self.errors.append(f"第 {self.sections} 個 data-target 只能用小寫英數與 -")


def validate_source(value: object) -> str:
    if not isinstance(value, str) or len(value) > MAX_SOURCE:
        raise ValueError(f"教學原始碼需為文字，最多 {MAX_SOURCE} 字")
    checker = _Checker()
    checker.feed(value)
    checker.close()
    if checker.errors:
        raise ValueError("教學原始碼無效：" + "；".join(dict.fromkeys(checker.errors)))
    if not 1 <= checker.sections <= MAX_STEPS:
        raise ValueError(f"教學需有 1–{MAX_STEPS} 個 <section> 步驟")
    return value.replace("\r\n", "\n")


def tutorial_source(path: Path = CONTENT_PATH) -> str:
    return validate_source(path.read_text("utf-8"))


def tutorial_state(store, path: Path = CONTENT_PATH) -> dict:
    with store._connect() as connection:
        row = connection.execute("SELECT value_json FROM app_settings WHERE key='tutorial'").fetchone()
    seen = bool(json.loads(row["value_json"]).get("seen")) if row else False
    return {"source": tutorial_source(path), "seen": seen}


def set_tutorial_seen(store, seen: object, path: Path = CONTENT_PATH) -> dict:
    if type(seen) is not bool:
        raise ValueError("seen 需為布林值")
    with store._connect() as connection:
        connection.execute("""INSERT INTO app_settings(key,value_json) VALUES('tutorial',?)
            ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json""", (json.dumps({"seen": seen}),))
    return tutorial_state(store, path)


def save_tutorial_source(store, source: object, path: Path = CONTENT_PATH) -> dict:
    text = validate_source(source)
    temporary = path.with_suffix(".html.tmp")
    temporary.write_text(text, encoding="utf-8", newline="\n")
    os.replace(temporary, path)
    return tutorial_state(store, path)
