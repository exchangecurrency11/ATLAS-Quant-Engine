"""Append-only SQLite event memory for Agent Team runs and messages."""
import json
import sqlite3
from pathlib import Path


class SharedMemoryStore:
    def __init__(self, path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, target_utc INTEGER NOT NULL,
                    source_revision TEXT NOT NULL, created_at_utc INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL, event_type TEXT NOT NULL,
                    agent TEXT NOT NULL, asset TEXT NOT NULL,
                    payload_json TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    created_at_utc INTEGER NOT NULL,
                    FOREIGN KEY(run_id) REFERENCES runs(run_id)
                );
                CREATE INDEX IF NOT EXISTS events_run_idx ON events(run_id, sequence);
                CREATE INDEX IF NOT EXISTS events_agent_asset_idx ON events(agent, asset, sequence);
            """)

    def _connect(self):
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA journal_mode=WAL")
        return db

    def begin_run(self, run_id, target_utc, source_revision, created_at_utc):
        with self._connect() as db:
            db.execute("INSERT OR IGNORE INTO runs VALUES(?,?,?,?)",
                       (run_id, target_utc, source_revision, created_at_utc))

    def append(self, run_id, event_type, agent, asset, payload, created_at_utc):
        canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False)
        import hashlib
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        with self._connect() as db:
            db.execute("""INSERT INTO events
                (run_id,event_type,agent,asset,payload_json,payload_sha256,created_at_utc)
                VALUES(?,?,?,?,?,?,?)""",
                (run_id,event_type,agent,asset,canonical,digest,created_at_utc))
        return digest

    def history(self, agent=None, asset=None, limit=100):
        clauses, values = [], []
        if agent:
            clauses.append("agent=?"); values.append(agent)
        if asset:
            clauses.append("asset=?"); values.append(asset)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with self._connect() as db:
            rows = db.execute(
                "SELECT run_id,event_type,agent,asset,payload_json,payload_sha256,created_at_utc "
                "FROM events" + where + " ORDER BY sequence DESC LIMIT ?",
                (*values, limit)).fetchall()
        return [{"runId":r[0],"eventType":r[1],"agent":r[2],"asset":r[3],
                 "payload":json.loads(r[4]),"payloadSha256":r[5],"createdAtUTC":r[6]}
                for r in rows]

    def export_json(self, path):
        with self._connect() as db:
            runs = db.execute("SELECT run_id,target_utc,source_revision,created_at_utc FROM runs ORDER BY created_at_utc").fetchall()
            events = db.execute("SELECT run_id,event_type,agent,asset,payload_json,payload_sha256,created_at_utc FROM events ORDER BY sequence").fetchall()
        doc = {
            "schemaVersion": 1,
            "runs": [{"runId":r[0],"targetUTC":r[1],"sourceRevision":r[2],"createdAtUTC":r[3]} for r in runs],
            "events": [{"runId":r[0],"eventType":r[1],"agent":r[2],"asset":r[3],
                        "payload":json.loads(r[4]),"payloadSha256":r[5],"createdAtUTC":r[6]} for r in events],
        }
        Path(path).write_text(json.dumps(doc,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
        return doc
