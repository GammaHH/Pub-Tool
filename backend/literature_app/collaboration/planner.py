from __future__ import annotations

from .protocol import NOTE_LIMIT, PatchError, parse_patch
from .records import current_state, decision_hash, load_record, notes_hash, package_key, patch_key

BLOCKED = ('REJECTED', 'STALE', 'CONFLICT')


def load_package(db, project_id, package_id):
    record = load_record(db, package_key(project_id, package_id))
    if record is None or record.get('project_id') != project_id:
        raise PatchError('UNKNOWN_PACKAGE', '找不到這份資料包；patch 必須對應本專案匯出的資料包')
    return record


def require_unused(db, project_id, patch_id):
    if load_record(db, patch_key(project_id, patch_id)) is not None:
        raise PatchError('PATCH_ALREADY_APPLIED', '這份 patch 已套用過，不能重複套用')


def apply_note(state, op):
    if op['mode'] == 'replace':
        return op['text']
    notes = state['notes']
    return notes + ('\n' if notes and not notes.endswith('\n') else '') + op['text']


def fold(state, op):
    if op['op'] == 'SCREEN':
        return {**state, 'status': op['status'], 'exclusion_reason': op['exclusion_reason']}
    return {**state, 'notes': apply_note(state, op)}


def _entry(op):
    base = {'op_id': op['op_id'], 'op': op.get('op'), 'pmid': op.get('pmid'), 'title': None, 'state': 'REJECTED',
            'code': None, 'message': '', 'flags': [], 'before': None, 'after': None, 'selected': False,
            'rationale': op.get('rationale', ''), 'confidence': op.get('confidence'), 'requires': list(op.get('requires', []))}
    if 'error' in op:
        base.update(code=op['error']['code'], message=op['error']['message'])
    return base


def _mark(entry, state, code, message):
    entry.update(state=state, code=code, message=message, selected=False)


def _articles(db, project_id, record):
    run = db.execute('SELECT 1 FROM search_runs WHERE id=? AND project_id=?', (record['run_id'], project_id)).fetchone()
    if run is None:
        raise PatchError('UNKNOWN_PACKAGE', '資料包對應的搜尋紀錄已不存在')
    result = {}
    for pmid in record['pmids']:
        row = db.execute('''SELECT a.id,a.doi,a.title,a.abstract FROM articles a JOIN search_run_pmids m ON m.pmid=a.pmid
            WHERE m.search_run_id=? AND a.pmid=?''', (record['run_id'], pmid)).fetchone()
        if row is not None:
            result[pmid] = row
    return result


def _evaluate(db, project_id, record, articles, op, entry):
    if 'error' in op:
        return
    if op['op'] not in record['allowed_ops']:
        return _mark(entry, 'REJECTED', 'OUT_OF_SCOPE_OP', '此操作不在資料包允許的範圍內')
    pmid = op['pmid']
    if pmid not in record['pmids']:
        return _mark(entry, 'REJECTED', 'OUT_OF_SCOPE_PMID', '這篇文章不在資料包範圍內')
    article = articles.get(pmid)
    if article is None:
        return _mark(entry, 'REJECTED', 'ARTICLE_MISSING', '找不到這篇文章')
    entry['title'] = article['title']
    if op['doi'] is not None and (article['doi'] or '').casefold() != op['doi'].casefold():
        return _mark(entry, 'REJECTED', 'DOI_MISMATCH', 'DOI 與資料庫中的文章不符')
    base = record['base'].get(pmid)
    state = current_state(db, project_id, article['id'])
    if base is None:
        return _mark(entry, 'REJECTED', 'ARTICLE_MISSING', '資料包沒有這篇文章的基準')
    if op['op'] == 'SCREEN':
        if decision_hash(state) != base['decision']:
            return _mark(entry, 'STALE', 'STALE_SCREENING', '匯出後這篇的篩選狀態已被修改，請重新匯出')
        target = fold(state, op)
        entry.update(before=state, after=target)
        if target == state:
            return _mark(entry, 'NO_CHANGE', 'NO_CHANGE', '目前狀態已與建議相同')
        if state['status'] != 'UNREVIEWED':
            entry['flags'].append('overrides_existing_decision')
    else:
        if notes_hash(state) != base['notes']:
            return _mark(entry, 'STALE', 'STALE_NOTES', '匯出後這篇的閱讀備註已被修改，請重新匯出')
        if op['mode'] == 'replace' and op['expect_notes_sha256'] != base['notes']:
            return _mark(entry, 'REJECTED', 'EXPECT_MISMATCH', 'expect_notes_sha256 與資料包中的筆記不符')
        target = fold(state, op)
        entry.update(before=state, after=target)
        if len(target['notes']) > NOTE_LIMIT:
            return _mark(entry, 'REJECTED', 'NOTE_TOO_LONG', f'套用後筆記會超過 {NOTE_LIMIT} 字')
        if target == state:
            return _mark(entry, 'NO_CHANGE', 'NO_CHANGE', '目前筆記已與建議相同')
        if op['mode'] == 'replace' and state['notes'].strip():
            entry['flags'].append('replaces_existing_notes')
    entry['state'] = 'OK'
    entry['selected'] = not entry['flags']


def _group_conflicts(ops, entries):
    by_pmid = {}
    for op, entry in zip(ops, entries):
        if entry['state'] == 'OK':
            by_pmid.setdefault(op['pmid'], []).append((op, entry))
    for items in by_pmid.values():
        screens = [(op, entry) for op, entry in items if op['op'] == 'SCREEN']
        targets = {(op['status'], op['exclusion_reason']) for op, _ in screens}
        if len(targets) > 1:
            for _, entry in screens:
                _mark(entry, 'CONFLICT', 'CONFLICTING_SCREEN', '同一篇文章有互相衝突的篩選建議')
        else:
            for _, entry in screens[1:]:
                _mark(entry, 'NO_CHANGE', 'DUPLICATE_OP', '與同一份 patch 中先前的操作重複')
        notes = [(op, entry) for op, entry in items if op['op'] == 'NOTE']
        if len(notes) > 1 and any(op['mode'] == 'replace' for op, _ in notes):
            for _, entry in notes:
                _mark(entry, 'CONFLICT', 'CONFLICTING_NOTE', '同一篇文章的取代筆記不能與其他筆記操作並用')
        else:
            seen = set()
            for op, entry in notes:
                if op['text'] in seen:
                    _mark(entry, 'NO_CHANGE', 'DUPLICATE_OP', '與同一份 patch 中先前的操作重複')
                seen.add(op['text'])


def _dependencies(entries):
    index = {entry['op_id']: entry for entry in entries}
    for entry in entries:
        if any(item not in index for item in entry['requires']):
            _mark(entry, 'REJECTED', 'BAD_DEPENDENCY', 'requires 指到不存在的操作')
    state_of = {}

    def cyclic(op_id, path):
        if op_id in path:
            return True
        if op_id in state_of:
            return state_of[op_id]
        found = any(cyclic(item, path | {op_id}) for item in index[op_id]['requires'] if item in index)
        state_of[op_id] = found
        return found

    for entry in entries:
        if cyclic(entry['op_id'], frozenset()):
            _mark(entry, 'REJECTED', 'DEPENDENCY_CYCLE', '操作之間的依賴形成循環')
    changed = True
    while changed:
        changed = False
        for entry in entries:
            if entry['state'] in BLOCKED:
                continue
            if any(index[item]['state'] in BLOCKED for item in entry['requires']):
                _mark(entry, 'REJECTED', 'DEPENDENCY_UNAVAILABLE', '所依賴的操作無法套用')
                changed = True
    changed = True
    while changed:
        changed = False
        for entry in entries:
            if entry['selected'] and any(not index[item]['selected'] and index[item]['state'] != 'NO_CHANGE' for item in entry['requires']):
                entry['selected'] = False
                changed = True


def plan_patch(db, project_id, parsed, record):
    ops = parsed['ops']
    if len(ops) > record['max_ops']:
        raise PatchError('TOO_MANY_OPS', f'操作數超過資料包上限 {record["max_ops"]}')
    articles = _articles(db, project_id, record)
    entries = [_entry(op) for op in ops]
    for op, entry in zip(ops, entries):
        _evaluate(db, project_id, record, articles, op, entry)
    _group_conflicts(ops, entries)
    _dependencies(entries)
    counts = {}
    for entry in entries:
        counts[entry['state']] = counts.get(entry['state'], 0) + 1
    return {'package_id': parsed['package_id'], 'patch_id': parsed['patch_id'], 'model': parsed['model'],
            'ops': entries, 'counts': counts}


def preview(db, project_id, text):
    parsed = parse_patch(text)
    record = load_package(db, project_id, parsed['package_id'])
    require_unused(db, project_id, parsed['patch_id'])
    return parsed, record, plan_patch(db, project_id, parsed, record)


def check_selection(plan, accepted):
    if not isinstance(accepted, list) or any(not isinstance(item, str) for item in accepted) or len(set(accepted)) != len(accepted):
        raise PatchError('INVALID_SELECTION', '選取的操作清單無效')
    index = {entry['op_id']: entry for entry in plan['ops']}
    chosen = set(accepted)
    for op_id in accepted:
        entry = index.get(op_id)
        if entry is None:
            raise PatchError('INVALID_SELECTION', f'選取了不存在的操作：{op_id[:40]}')
        if entry['state'] not in ('OK', 'NO_CHANGE'):
            raise PatchError('INVALID_SELECTION', f'操作 {op_id} 狀態為 {entry["state"]}，不可套用')
    for op_id in accepted:
        for needed in index[op_id]['requires']:
            if needed not in chosen and index[needed]['state'] != 'NO_CHANGE':
                raise PatchError('DEPENDENCY_UNMET', f'操作 {op_id} 需要先接受 {needed}')
    effective = [item for item in accepted if index[item]['state'] == 'OK']
    if not effective:
        raise PatchError('NOTHING_TO_APPLY', '沒有可套用的操作')
    return effective
