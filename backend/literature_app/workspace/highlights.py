"""Project-specific manual highlights on shared article text.

Offsets are Unicode code points (Python string indexes). The browser converts
its UTF-16 selection offsets to code points before calling, and every request
also sends the selected text, which must equal the stored field slice exactly,
so an offset disagreement is rejected instead of saved.

Article text is shared by all projects and can be replaced by a later PubMed
fetch. A highlight therefore keeps its quote, a little surrounding context and
a hash of the whole field. It is shown where it was made if that text is still
there, otherwise at a new location only when its stored context (or a long,
unique quote) supports it; otherwise it is reported as orphaned and kept, never deleted or merged automatically.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from functools import lru_cache

FIELDS = ('abstract',)  # the schema also allows 'title' for later use
CONTEXT = 32


def now():
    return datetime.now(timezone.utc).isoformat()


@lru_cache(maxsize=256)
def field_hash(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8', 'surrogatepass')).hexdigest()


def _occurrences(text: str, needle: str) -> list[int]:
    found, index = [], text.find(needle)
    while index != -1:
        found.append(index)
        index = text.find(needle, index + 1)
    return found


def resolve(text: str | None, row) -> dict:
    """Where a stored highlight belongs in the current field text."""
    text = text or ''
    start, end, quote = row['start_offset'], row['end_offset'], row['quote']
    base = {'id': row['id'], 'field': row['field'], 'quote': quote, 'created_at': row['created_at'],
            'stored_start': start, 'stored_end': end}
    prefix, suffix = row['prefix'], row['suffix']

    def in_context(index):
        return (text[max(0, index - len(prefix)):index] == prefix
                and text[index + len(quote):index + len(quote) + len(suffix)] == suffix)

    if text[start:end] == quote and (field_hash(text) == row['field_sha256'] or in_context(start)):
        return {**base, 'state': 'anchored', 'start': start, 'end': end}
    orphan = lambda reason: {**base, 'state': 'orphaned', 'reason': reason, 'start': None, 'end': None}
    candidates = _occurrences(text, quote) if quote else []
    if not candidates:
        return orphan('missing')
    scored = sorted(((evidence(text, index, quote, prefix, suffix), index) for index in candidates), reverse=True)
    best, index = scored[0]
    if len(scored) > 1:
        # Several occurrences: only stored context can tell them apart.
        if best < MIN_EVIDENCE or best == scored[1][0]:
            return orphan('ambiguous')
    elif best < MIN_EVIDENCE and len(quote) < CONTEXT:
        # The only occurrence of a short quote, but its neighbourhood does not
        # match: likely the same words in another sentence. A wrong silent
        # placement is worse than asking the reader to re-mark it.
        return orphan('uncertain')
    return {**base, 'state': 'relocated', 'start': index, 'end': index + len(quote)}


# Characters of stored context that must agree before a highlight is moved to
# a new position (half of the 2 x CONTEXT stored). A quote of CONTEXT or more
# characters that occurs exactly once is accepted on its own.
MIN_EVIDENCE = CONTEXT // 2


def evidence(text: str, index: int, quote: str, prefix: str, suffix: str) -> int:
    """How many stored context characters agree around text[index:].

    Counted outward from the quote on each side. A side whose stored context
    was cut short by the start or end of the field earns full credit when the
    candidate sits at that same field boundary with the same characters.
    """
    before, after = text[:index], text[index + len(quote):]
    left = 0
    while left < min(len(before), len(prefix)) and before[-1 - left] == prefix[-1 - left]:
        left += 1
    right = 0
    while right < min(len(after), len(suffix)) and after[right] == suffix[right]:
        right += 1
    if len(prefix) < CONTEXT and before == prefix:
        left = CONTEXT
    if len(suffix) < CONTEXT and after == suffix:
        right = CONTEXT
    return left + right


def merged_ranges(resolved: list[dict]) -> list[tuple[int, int]]:
    """Union of the located highlights; overlaps and touching ranges merge."""
    spans = sorted((item['start'], item['end']) for item in resolved if item['start'] is not None)
    merged: list[list[int]] = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [(start, end) for start, end in merged]


def project_highlights(db, project_id: int, articles: dict[int, str | None]) -> dict[int, list[dict]]:
    """Resolved highlights of one project, keyed by article id. `articles` maps
    article id to its current abstract text."""
    result: dict[int, list[dict]] = {}
    if not articles:
        return result
    rows = db.execute('''SELECT * FROM highlights WHERE project_id=? AND field='abstract'
        ORDER BY article_id, start_offset, end_offset, id''', (project_id,)).fetchall()
    for row in rows:
        if row['article_id'] in articles:
            result.setdefault(row['article_id'], []).append(resolve(articles[row['article_id']], row))
    return result


def _article(db, store, project_id: int, run_id: int, pmid):
    store.require_active_project(project_id, db)
    if not db.execute('SELECT 1 FROM search_runs WHERE id=? AND project_id=?', (run_id, project_id)).fetchone():
        raise ValueError('搜尋紀錄不屬於此專案')
    if not isinstance(pmid, str):
        raise ValueError('PMID 無效')
    row = db.execute('''SELECT a.id,a.abstract FROM articles a JOIN search_run_pmids m ON m.pmid=a.pmid
        WHERE m.search_run_id=? AND a.pmid=?''', (run_id, pmid)).fetchone()
    if row is None:
        raise ValueError('文章尚未抓取或不在此搜尋紀錄')
    return row


def _listing(db, project_id: int, article) -> list[dict]:
    return project_highlights(db, project_id, {article['id']: article['abstract']}).get(article['id'], [])


def add_highlight(store, project_id: int, run_id: int, pmid, field, start, end, quote) -> list[dict]:
    if field not in FIELDS:
        raise ValueError('只能在摘要畫重點')
    if type(start) is not int or type(end) is not int or not isinstance(quote, str):
        raise ValueError('重點位置無效')
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE')
        article = _article(db, store, project_id, run_id, pmid)
        text = article['abstract'] or ''
        if not 0 <= start < end <= len(text):
            raise ValueError('重點位置超出摘要範圍')
        if text[start:end] != quote:
            # The page showed different text or counted offsets differently.
            raise ValueError('選取的文字與目前摘要不一致，請重新整理後再畫重點')
        if not quote.strip():
            raise ValueError('不能只標記空白')
        db.execute('''INSERT OR IGNORE INTO highlights(project_id,article_id,field,start_offset,end_offset,quote,
            prefix,suffix,field_sha256,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)''',
            (project_id, article['id'], field, start, end, quote, text[max(0, start - CONTEXT):start],
             text[end:end + CONTEXT], field_hash(text), now()))
        return _listing(db, project_id, article)


def remove_highlight(store, project_id: int, run_id: int, pmid, highlight_id) -> list[dict]:
    if type(highlight_id) is not int:
        raise ValueError('重點 ID 無效')
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE')
        article = _article(db, store, project_id, run_id, pmid)
        deleted = db.execute('DELETE FROM highlights WHERE id=? AND project_id=? AND article_id=?',
                             (highlight_id, project_id, article['id'])).rowcount
        if not deleted:
            raise ValueError('找不到此專案的這個重點，可能已被移除')
        return _listing(db, project_id, article)
