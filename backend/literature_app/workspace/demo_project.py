from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .project_transfer import import_project, read_project_file

DEMO_PATH = Path(__file__).with_name("demo_project.json")
SETTING_KEY = "demo_project"


def _state(db) -> dict:
    row = db.execute("SELECT value_json FROM app_settings WHERE key=?", (SETTING_KEY,)).fetchone()
    return json.loads(row["value_json"]) if row else {}


def _record(db, key, project_id, name):
    db.execute("""INSERT INTO app_settings(key,value_json) VALUES(?,?)
        ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json""",
               (SETTING_KEY, json.dumps({"key": key, "project_id": project_id, "name": name}, ensure_ascii=False)))


def _trash(db, project_id):
    db.execute("INSERT INTO app_settings(key,value_json) VALUES(?,?) ON CONFLICT(key) DO NOTHING",
               (f"project_trash:{project_id}", json.dumps({"trashed_at": datetime.now(timezone.utc).isoformat()})))


def seed_demo_project(store, version: str, path: Path = DEMO_PATH) -> bool:
    try:
        key = f"{version}:{hashlib.sha256(path.read_bytes()).hexdigest()}"
        with store._connect() as db:
            state = _state(db)
        if state.get("key") == key:
            return False
        bundle = read_project_file(path)
        name = bundle["project"]["name"]
        with store._connect() as db:
            old = db.execute("SELECT id,updated_at FROM projects WHERE id=? AND name=?",
                             (state.get("project_id"), name)).fetchone()
            if not old and db.execute("SELECT 1 FROM projects WHERE name=?", (name,)).fetchone():
                _record(db, key, None, name)
                return False
            others = db.execute("SELECT 1 FROM projects").fetchone()
        created = import_project(store, bundle, f"{name} {uuid.uuid4().hex[:8]}")["workspace"]["project"]["id"]
        with store._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if _state(db).get("key") == key:
                _trash(db, created)
                return False
            if old:
                stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H%M%S")
                db.execute("UPDATE projects SET name=? WHERE id=?", (f"{name}（舊版 {stamp} #{old['id']}）", old["id"]))
                _trash(db, old["id"])
            db.execute("UPDATE projects SET name=? WHERE id=?", (name, created))
            if old or others:
                db.execute("UPDATE projects SET updated_at=? WHERE id=?",
                           (old["updated_at"] if old else "1970-01-01T00:00:00+00:00", created))
            _record(db, key, created, name)
        return True
    except Exception:
        logging.getLogger(__name__).warning("DEMO project was not loaded", exc_info=True)
        return False
