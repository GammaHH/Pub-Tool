from __future__ import annotations

import json

from ..workspace.highlights import field_hash
from ..workspace.screening_history import snapshot
from .protocol import canonical, sha256_text

DEFAULT_STATE = {'status': 'UNREVIEWED', 'notes': '', 'exclusion_reason': ''}


def package_key(project_id, package_id):
    return f'ai_package:{int(project_id)}:{package_id}'


def patch_key(project_id, patch_id):
    return f'ai_patch:{int(project_id)}:{patch_id}'


def patch_prefix(project_id):
    return f'ai_patch:{int(project_id)}:'


def save_record(db, key, value):
    db.execute('INSERT INTO app_settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json',
               (key, json.dumps(value, ensure_ascii=False, allow_nan=False)))


def load_record(db, key):
    row = db.execute('SELECT value_json FROM app_settings WHERE key=?', (key,)).fetchone()
    return None if row is None else json.loads(row[0])


def load_patches(db, project_id):
    start = patch_prefix(project_id)
    return [json.loads(row[0]) for row in db.execute(
        'SELECT value_json FROM app_settings WHERE substr(key,1,?)=?', (len(start), start))]


def current_state(db, project_id, article_id):
    snap = snapshot(db, project_id, article_id)
    if snap is None:
        return dict(DEFAULT_STATE)
    return {'status': snap['status'], 'notes': snap['notes'], 'exclusion_reason': snap['exclusion_reason']}


def decision_hash(state):
    return sha256_text(canonical([state['status'], state['exclusion_reason']]))


def notes_hash(state):
    return sha256_text(state['notes'])


def abstract_hash(abstract):
    return field_hash(abstract or '')
