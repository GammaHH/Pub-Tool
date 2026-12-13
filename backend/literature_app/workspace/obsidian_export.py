"""Obsidian Markdown export of the KEEP and MAYBE articles of one search run.

Output goes into a new folder (never overwriting): one index note plus notes
grouped by screening status, split so that no file exceeds MAX_LINES lines.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from .literature import LiteratureStore
from .highlights import merged_ranges, project_highlights

MAX_LINES = 1000
ORPHAN_NOTES = {"missing": "（找不到原文位置）", "ambiguous": "（原文出現多處，無法確定位置）",
                "uncertain": "（原文已變動，前後文不符，未自動移位）"}
STATUSES = (("KEEP", "保留"), ("MAYBE", "待定"))
_UNSAFE_NAME = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+')
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Block-level syntax at the start of a line of *external* text (titles and
# abstracts from PubMed). Each match is neutralised with a CommonMark backslash
# escape placed before an ASCII punctuation character, which renders as that
# character alone. Inline syntax is left untouched so the text is preserved.
_LEADING_PUNCT = re.compile(r"^([#>|=]|`(?=``)|~(?=~~)|\$(?=\$)|[-*+_](?=\s|[-*+_]{2,}\s*$|$))")
_ORDERED = re.compile(r"^(\d{1,9})([.)])(?=\s|$)")


def safe_name(value: str, limit: int = 60) -> str:
    name = _UNSAFE_NAME.sub(" ", value or "").strip(" .")
    return re.sub(r"\s+", " ", name)[:limit].strip(" .") or "PUB-TOOL"


def plain(value) -> str:
    """Normalise newlines and drop control characters; nothing else changes."""
    return _CONTROL.sub("", str(value or "")).replace("\r\n", "\n").replace("\r", "\n")


def inline(value) -> str:
    return " ".join(plain(value).split())


def escape_line(line: str) -> str:
    # Leading whitespace is not rendered in a paragraph line, but four or more
    # spaces would start an indented code block, so it is dropped.
    line = line.lstrip(" \t")
    line = _ORDERED.sub(r"\1\\\2", line)
    return _LEADING_PUNCT.sub(lambda match: "\\" + match.group(0), line, count=1)


def external_lines(value) -> list[str]:
    """External article text, made safe to embed as ordinary paragraph text."""
    return [escape_line(line) for line in plain(value).split("\n")]


def _runs(cells: list[list]) -> list[list]:
    """Consecutive characters with the same highlight flag: [[text, flag], ...]."""
    runs: list[list] = []
    for char, flag in cells:
        if runs and runs[-1][1] == flag:
            runs[-1][0] += char
        else:
            runs.append([char, flag])
    return runs


def highlighted_lines(value, ranges: list[tuple[int, int]]) -> list[str]:
    """External text with manual highlights as Obsidian ==marks==.

    Works per character of the original string, so offsets never drift: the
    same newline and control-character normalisation as external_lines is
    applied, then each line is escaped as in escape_line. Marks never span a
    line (Obsidian highlights do not), whitespace at a mark's edge stays
    outside it, and '=' or '\\' that could merge with a marker is escaped.
    """
    raw = str(value or "")
    flags = [False] * len(raw)
    for start, end in ranges:
        flags[start:end] = [True] * (end - start)
    cells: list[list] = []
    for index, char in enumerate(raw):
        if char == "\r":
            if raw[index + 1:index + 2] == "\n":
                continue
            char = "\n"
        if _CONTROL.match(char):
            continue
        cells.append([char, flags[index]])
    lines, line = [], []
    for cell in cells + [["\n", False]]:
        if cell[0] == "\n":
            lines.append(line)
            line = []
        else:
            line.append(cell)
    result = []
    for line in lines:
        while line and line[0][0] in " \t":
            line.pop(0)
        # Whitespace at the edges of a mark is moved outside it.
        runs = _runs(line)
        position = 0
        for text, flag in runs:
            if flag:
                inner = text.strip()
                lead = len(text) - len(text.lstrip())
                for offset in range(len(text)):
                    if offset < lead or offset >= lead + len(inner):
                        line[position + offset][1] = False
            position += len(text)
        runs = _runs(line)
        parts = []
        for index, (text, flag) in enumerate(runs):
            if flag:
                text = text.replace("\\", "\\\\").replace("=", "\\=")
                parts.append("==" + text + "==")
                continue
            if index + 1 < len(runs):  # a mark follows
                if text.endswith("\\"):
                    text = text[:-1] + "\\\\"
                elif text.endswith("="):
                    text = text[:-1] + "\\="
            if index > 0 and text.startswith("="):  # a mark precedes
                text = "\\" + text
            parts.append(escape_line(text) if index == 0 else text)
        result.append("".join(parts))
    return result


def authored_lines(value) -> list[str]:
    """The user's own notes: their Markdown is kept exactly as written."""
    return plain(value).split("\n")


def fence_for(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    return "`" * max(3, longest + 1)


def article_block(article: dict) -> list[str]:
    pmid = article["member_pmid"]
    authors = json.loads(article["authors_json"] or "[]")
    keywords = list(dict.fromkeys(json.loads(article["mesh_terms_json"] or "[]") + json.loads(article["keywords_json"] or "[]")))
    title = inline(article["title"]) or f"PMID {pmid}（尚未抓取標題）"
    lines = [f"## {title}", "",
             f"- PMID：[{pmid}](https://pubmed.ncbi.nlm.nih.gov/{pmid}/)"]
    source = " · ".join(str(part) for part in (inline(article["journal"]), article["publication_year"]) if part)
    if source:
        lines.append(f"- 期刊：{source}")
    if authors:
        lines.append("- 作者：" + inline(", ".join(authors[:12]) + (f" 等 {len(authors)} 人" if len(authors) > 12 else "")))
    if article["doi"]:
        lines.append(f"- DOI：[{inline(article['doi'])}](https://doi.org/{inline(article['doi'])})")
    if article["pmcid"]:
        lines.append(f"- PMCID：{inline(article['pmcid'])}")
    if keywords:
        lines.append("- 關鍵詞：" + inline("、".join(keywords[:20])))
    if article["notes"].strip():
        lines += ["", "> [!note] 閱讀筆記", *(("> " + line).rstrip() for line in authored_lines(article["notes"]))]
    lines += ["", "### 摘要", ""]
    marks = article.get("highlights", [])
    if article["abstract"]:
        lines += highlighted_lines(article["abstract"], merged_ranges(marks))
    else:
        lines.append("（PubMed 未提供摘要或尚未抓取）")
    if marks:
        lines += ["", "### 重點", ""]
        for mark in marks:
            note = "" if mark["start"] is not None else (
                ORPHAN_NOTES.get(mark.get("reason"), "（找不到原文位置）"))
            lines.append("- " + escape_line(inline(mark["quote"])) + note)
    return lines + ["", "---", ""]


def paginate(blocks: list[list[str]], budget: int) -> list[list[str]]:
    """Pack whole article blocks into pages of at most budget lines; only a
    block larger than a whole page is itself split across pages."""
    pages: list[list[str]] = [[]]
    for block in blocks:
        if len(pages[-1]) + len(block) > budget and pages[-1]:
            pages.append([])
        while len(block) > budget:
            room = budget - len(pages[-1])
            pages[-1].extend(block[:room])
            block = ["（續上頁）", *block[room:]]
            pages.append([])
        pages[-1].extend(block)
    return [page for page in pages if page]


def frontmatter(fields: dict) -> list[str]:
    # JSON strings and lists are valid YAML flow scalars, so values cannot break out.
    return ["---", *(f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in fields.items()), "---"]


def export_obsidian(store, project_id: int, run_id: int, target_dir: Path, now: datetime | None = None) -> dict:
    target_dir = Path(target_dir)
    if not target_dir.is_dir():
        raise ValueError("請選擇已存在的資料夾")
    with store._connect() as db:
        db.execute("BEGIN")
        run = LiteratureStore(store).require_run(db, project_id, run_id)
        project = db.execute("SELECT name FROM projects WHERE id=?", (project_id,)).fetchone()["name"]
        rows = [dict(r) for r in db.execute('''SELECT m.pmid AS member_pmid,a.*,s.status AS screening_status,
            COALESCE(s.notes,'') AS notes
            FROM search_run_pmids m JOIN articles a ON a.pmid=m.pmid
            JOIN screenings s ON s.article_id=a.id AND s.project_id=?
            WHERE m.search_run_id=? AND s.status IN ('KEEP','MAYBE') ORDER BY m.ordinal''', (project_id, run_id))]
        marks = project_highlights(db, project_id, {row["id"]: row["abstract"] for row in rows})
    for row in rows:
        row["highlights"] = marks.get(row["id"], [])
    if not rows:
        raise ValueError("這次搜尋沒有標記為保留或待定的文獻")

    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    base = f"{safe_name(project, 40)} run{run_id} {stamp}"
    folder = target_dir / base
    try:
        folder.mkdir()
    except FileExistsError as exc:
        raise ValueError("匯出資料夾已存在，請稍後再試") from exc

    exported = (now or datetime.now()).isoformat(timespec="seconds")
    files: list[tuple[str, list[str]]] = []
    summary = []
    for status, label in STATUSES:
        articles = [row for row in rows if row["screening_status"] == status]
        if not articles:
            continue
        header_fields = lambda part, total: {"title": f"{project} · {label}", "pubtool_project": project, "pubtool_run": run_id,
                                             "status": status, "part": f"{part}/{total}", "articles": None,
                                             "exported": exported, "tags": ["pubtool", f"pubtool/{status.lower()}"]}
        # Header: frontmatter (10 lines) + heading, nav line and blank lines.
        header_size = len(frontmatter(header_fields(1, 1))) + 4
        pages = paginate([article_block(a) for a in articles], MAX_LINES - header_size)
        names = [f"{base} {label} {index:02d}" for index in range(1, len(pages) + 1)]
        for index, page in enumerate(pages):
            fields = header_fields(index + 1, len(pages))
            fields["articles"] = sum(1 for line in page if line.startswith("## "))
            nav = " · ".join(part for part in (
                f"[[{names[index - 1]}|← 上一頁]]" if index else "", f"[[{base} 索引|索引]]",
                f"[[{names[index + 1]}|下一頁 →]]" if index + 1 < len(pages) else "") if part)
            body = [*frontmatter(fields), f"# {inline(project)} · {label}（{index + 1}/{len(pages)}）", nav, "", *page]
            files.append((names[index], body))
        summary.append((label, len(articles), names))

    links = [line for label, count, names in summary for line in (f"## {label}（{count} 篇）", "", *(f"- [[{name}]]" for name in names), "")]
    head = [*frontmatter({"title": f"{project} · PUB-TOOL 匯出", "pubtool_project": project, "pubtool_run": run_id,
                          "exported": exported, "tags": ["pubtool"]}),
            f"# {inline(project)} · 文獻匯出", "", f"- 搜尋時間：{run['searched_at']}", f"- 匯出時間：{exported}", ""]
    query_text = plain(run["query"])
    fence = fence_for(query_text)
    query = query_text.split("\n")
    room = MAX_LINES - len(head) - len(links) - 5
    if len(query) > room:
        query = [*query[:max(room - 1, 0)], "…（搜尋式過長，其餘請見 PUB-TOOL）"]
    files.insert(0, (f"{base} 索引", [*head, *links, "## 搜尋式", "", fence + "text", *query, fence]))

    written = []
    try:
        for name, lines in files:
            if len(lines) > MAX_LINES:
                raise ValueError("內部錯誤：筆記超過行數上限")
            path = folder / f"{name}.md"
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                written.append(path)
                stream.write("\n".join(lines).rstrip("\n") + "\n")
    except BaseException:
        # Leave no half-written export behind; only files created here are removed.
        for path in written:
            path.unlink(missing_ok=True)
        folder.rmdir()
        raise
    return {"path": str(folder), "files": len(files),
            "keep": sum(1 for r in rows if r["screening_status"] == "KEEP"),
            "maybe": sum(1 for r in rows if r["screening_status"] == "MAYBE")}
