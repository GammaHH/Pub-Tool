from __future__ import annotations

from datetime import datetime, timezone

from ..workspace.screening_history import event, prefix, save_entry, snapshot, write_snapshot
from .planner import BLOCKED, check_selection, fold, load_package, plan_patch, preview, require_unused
from .protocol import PatchError, parse_patch
from .records import current_state, load_patches, load_record, patch_key, save_record


def now():
    return datetime.now(timezone.utc).isoformat()


def preview_patch(store, project_id, text):
    with store._connect() as db:
        db.execute('BEGIN')
        store.require_active_project(project_id, db)
        return preview(db, project_id, text)[2]


def apply_patch(store, literature, project_id, text, accepted):
    parsed = parse_patch(text)
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store.require_active_project(project_id, db)
        record = load_package(db, project_id, parsed['package_id'])
        require_unused(db, project_id, parsed['patch_id'])
        plan = plan_patch(db, project_id, parsed, record)
        effective = check_selection(plan, accepted)
        by_id = {op['op_id']: op for op in parsed['ops']}
        grouped = {}
        for op_id in effective:
            grouped.setdefault(by_id[op_id]['pmid'], []).append(by_id[op_id])
        changes = []
        for pmid, ops in grouped.items():
            row = db.execute('''SELECT a.id FROM articles a JOIN search_run_pmids m ON m.pmid=a.pmid
                WHERE m.search_run_id=? AND a.pmid=?''', (record['run_id'], pmid)).fetchone()
            before = current_state(db, project_id, row['id'])
            final = before
            for op in ops:
                final = fold(final, op)
            entry = literature.write_screening(db, project_id, row['id'], pmid, final['status'], final['notes'], final['exclusion_reason'])
            after = snapshot(db, project_id, row['id'])
            changes.append({'pmid': pmid, 'before': entry['before'] if entry else None, 'after': after,
                            'event_id': entry['id'] if entry else None})
        accepted_set = set(effective)
        journal = {
            'patch_id': parsed['patch_id'], 'package_id': parsed['package_id'], 'project_id': project_id,
            'applied_at': now(), 'model': parsed['model'], 'undone_at': None,
            'ops': [{'op_id': item['op_id'], 'op': item['op'], 'pmid': item['pmid'], 'rationale': item['rationale'],
                     'confidence': item['confidence'], 'requires': item['requires'], 'state': item['state'],
                     'result': ('applied' if item['op_id'] in accepted_set else 'no_change' if item['state'] == 'NO_CHANGE'
                                else 'blocked' if item['state'] in BLOCKED else 'declined')}
                    for item in plan['ops']],
            'articles': [change for change in changes if change['event_id']]}
        save_record(db, patch_key(project_id, parsed['patch_id']), journal)
    return {'patch_id': parsed['patch_id'], 'applied': len(effective), 'articles': len(journal['articles'])}


def patch_history(store, project_id):
    with store._connect() as db:
        db.execute('BEGIN')
        store.require_active_project(project_id, db)
        records = sorted(load_patches(db, project_id), key=lambda item: (item['applied_at'], item['patch_id']), reverse=True)
        result = []
        for item in records:
            ready = item['undone_at'] is None and all(
                snapshot(db, project_id, _article_id(db, change['pmid'])) == change['after'] for change in item['articles'])
            result.append({'patch_id': item['patch_id'], 'package_id': item['package_id'], 'applied_at': item['applied_at'],
                           'model': item['model'], 'undone_at': item['undone_at'], 'can_undo': ready,
                           'applied': sum(1 for op in item['ops'] if op['result'] == 'applied'),
                           'declined': sum(1 for op in item['ops'] if op['result'] == 'declined'),
                           'articles': [change['pmid'] for change in item['articles']], 'ops': item['ops']})
        return result


def _article_id(db, pmid):
    row = db.execute('SELECT id FROM articles WHERE pmid=?', (pmid,)).fetchone()
    return -1 if row is None else row['id']


def undo_patch(store, project_id, patch_id):
    if not isinstance(patch_id, str) or len(patch_id) != 32 or any(char not in '0123456789abcdef' for char in patch_id):
        raise PatchError('BAD_PATCH_ID', 'patch ID 無效')
    with store._connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store.require_active_project(project_id, db)
        journal = load_record(db, patch_key(project_id, patch_id))
        if journal is None:
            raise PatchError('UNKNOWN_PATCH', '找不到這個專案的 patch 紀錄')
        if journal['undone_at'] is not None:
            raise PatchError('ALREADY_UNDONE', '這份 patch 已撤銷')
        blocked = [change['pmid'] for change in journal['articles']
                   if snapshot(db, project_id, _article_id(db, change['pmid'])) != change['after']]
        if blocked:
            raise PatchError('UNDO_STALE', '這些文章在套用後又被修改，無法安全撤銷：' + '、'.join(blocked[:10]))
        start = prefix(project_id)
        inverse_ids = []
        for change in reversed(journal['articles']):
            article_id = _article_id(db, change['pmid'])
            original = load_record(db, start + change['event_id'])
            if original is None or original.get('undone_by'):
                raise PatchError('UNDO_STALE', '篩選歷史紀錄遺失或已撤銷，無法安全撤銷')
            inverse = event(db, project_id, change['pmid'], change['after'], change['before'], 'undo', original['id'])
            write_snapshot(db, project_id, article_id, change['before'])
            original['undone_by'] = inverse['id']
            save_entry(db, project_id, original)
            save_entry(db, project_id, inverse)
            inverse_ids.append(inverse['id'])
        journal['undone_at'] = now()
        journal['undone_events'] = inverse_ids
        save_record(db, patch_key(project_id, patch_id), journal)
    return {'undone': True, 'patch_id': patch_id, 'articles': len(inverse_ids)}
