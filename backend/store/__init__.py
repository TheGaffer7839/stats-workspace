import json
import sqlite3
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from contract import Result
from contract.experiments import SweepHistory
from integrity import record, snapshot

DDL = """
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS datasets(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions,
 hash TEXT NOT NULL, file BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
 id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets,
 parent_id TEXT REFERENCES runs, result TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS immutable_update BEFORE UPDATE ON runs
 BEGIN SELECT RAISE(ABORT,'immutable run'); END;
CREATE TRIGGER IF NOT EXISTS immutable_delete BEFORE DELETE ON runs
 BEGIN SELECT RAISE(ABORT,'immutable run'); END;
CREATE TABLE IF NOT EXISTS sweeps(
 id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions,
 parent_id TEXT NOT NULL REFERENCES runs, after_run INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS sweeps_session ON sweeps(session_id);
CREATE TABLE IF NOT EXISTS plans(
 id TEXT PRIMARY KEY, dataset_id TEXT NOT NULL REFERENCES datasets, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS interpretations(
 run_id TEXT PRIMARY KEY REFERENCES runs, revision INTEGER NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hypotheses(
 session_id TEXT REFERENCES sessions, hypothesis_id TEXT, run_id TEXT REFERENCES runs,
 p REAL NOT NULL, PRIMARY KEY(session_id,hypothesis_id));
CREATE TABLE IF NOT EXISTS text_previews(
 id TEXT PRIMARY KEY, payload TEXT NOT NULL, dataset_id TEXT REFERENCES datasets);
CREATE TABLE IF NOT EXISTS dataset_units(
 dataset_id TEXT PRIMARY KEY REFERENCES datasets, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS snapshots(
 session_id TEXT REFERENCES sessions, revision INTEGER, payload TEXT NOT NULL,
 PRIMARY KEY(session_id,revision));
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript(DDL)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def one(self, sql, key):
        with self.connect() as db:
            row = db.execute(sql, (key,)).fetchone()
            if row is None:
                raise LookupError("Resource not found")
            return row

    def upload(self, raw, sid):
        with self.connect() as db:
            return self.insert_dataset(db, raw, sid)

    def insert_dataset(self, db, raw, sid):
        key = uuid4().hex
        digest = sha256(raw).hexdigest()
        if sid is None:
            sid = uuid4().hex
            db.execute("INSERT INTO sessions VALUES(?)", (sid,))
        elif not db.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone():
            raise LookupError("Unknown session")
        db.execute("INSERT INTO datasets VALUES(?,?,?,?)", (key, sid, digest, raw))
        return {"dataset_id": key, "session_id": sid, "dataset_hash": digest}

    def session_exists(self, sid):
        self.one("SELECT id FROM sessions WHERE id=?", sid)

    def save_preview(self, preview):
        with self.connect() as db:
            db.execute(
                "INSERT INTO text_previews VALUES(?,?,NULL)",
                (preview["preview_id"], json.dumps(preview)),
            )

    def preview(self, key):
        row = self.one("SELECT payload,dataset_id FROM text_previews WHERE id=?", key)
        return json.loads(row["payload"]), row["dataset_id"]

    def confirm_preview(self, key, raw, sid, units):
        """Create the dataset once; a repeated confirm returns the same one."""
        with self.connect() as db:
            row = db.execute(
                "SELECT dataset_id FROM text_previews WHERE id=?", (key,)
            ).fetchone()
            if row is None:
                raise LookupError("Resource not found")
            if row["dataset_id"]:
                ds = db.execute(
                    "SELECT id,session_id,hash FROM datasets WHERE id=?",
                    (row["dataset_id"],),
                ).fetchone()
                return {"dataset_id": ds["id"], "session_id": ds["session_id"],
                        "dataset_hash": ds["hash"]}, False
            info = self.insert_dataset(db, raw, sid)
            db.execute(
                "INSERT INTO dataset_units VALUES(?,?)",
                (info["dataset_id"], json.dumps(units)),
            )
            db.execute(
                "UPDATE text_previews SET dataset_id=? WHERE id=?",
                (info["dataset_id"], key),
            )
            return info, True

    def set_units(self, dataset_id, units):
        with self.connect() as db:
            db.execute(
                "INSERT INTO dataset_units VALUES(?,?)",
                (dataset_id, json.dumps(units)),
            )

    def units(self, key):
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM dataset_units WHERE dataset_id=?", (key,)
            ).fetchone()
            return json.loads(row[0]) if row else {}

    def dataset(self, key):
        row = self.one("SELECT * FROM datasets WHERE id=?", key)
        if sha256(row["file"]).hexdigest() != row["hash"]:
            raise ValueError("Dataset hash mismatch")
        return row

    def save(self, key, result):
        with self.connect() as db:
            db.execute(
                "INSERT INTO runs VALUES(?,?,?,?)",
                (result.id, key, result.parent_id, result.model_dump_json()),
            )
            record(db, result)
        return result

    def run(self, key):
        row = self.one("SELECT * FROM runs WHERE id=?", key)
        return row["dataset_id"], Result.model_validate_json(row["result"])

    def save_sweep(self, item):
        # Runs are append-only. Capture their high-water mark atomically to
        # interleave analyses with runs without changing old database schemas.
        with self.connect() as db:
            db.execute(
                """INSERT INTO sweeps VALUES(?,?,?,(SELECT MAX(rowid) FROM runs),?)""",
                (
                    item.sweep_id,
                    item.session_id,
                    item.parent_id,
                    item.model_dump_json(),
                ),
            )

    def history(self, sid):
        self.one("SELECT id FROM sessions WHERE id=?", sid)
        with self.connect() as db:
            rows = db.execute(
                """
                SELECT r.rowid AS position, 0 AS sequence, result AS payload
                FROM runs r JOIN datasets d ON d.id=r.dataset_id WHERE d.session_id=?
                UNION ALL
                SELECT after_run,rowid,payload FROM sweeps WHERE session_id=?
                ORDER BY position,sequence""",
                (sid, sid),
            )
            return [
                (SweepHistory if row["sequence"] else Result).model_validate_json(
                    row["payload"]
                )
                for row in rows
            ]

    def integrity(self, sid):
        self.one("SELECT id FROM sessions WHERE id=?", sid)
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM snapshots WHERE session_id=? ORDER BY revision DESC LIMIT 1",
                (sid,),
            ).fetchone()
            count = db.execute(
                "SELECT COUNT(*) FROM sweeps WHERE session_id=?", (sid,)
            ).fetchone()[0]
            return dict(
                family_id=sid,
                exploratory_count=count,
                **(json.loads(row[0]) if row else snapshot([])),
            )

    def save_plan(self, dataset_id, plan):
        with self.connect() as db:
            db.execute(
                "INSERT INTO plans VALUES(?,?,?)",
                (plan.plan_id, dataset_id, plan.model_dump_json()),
            )

    def plan(self, key):
        return self.one("SELECT dataset_id,payload FROM plans WHERE id=?", key)

    def interpretation(self, key, revision):
        with self.connect() as db:
            row = db.execute(
                "SELECT payload FROM interpretations WHERE run_id=? AND revision=?",
                (key, revision),
            ).fetchone()
            return row[0] if row else None

    def cache_interpretation(self, key, revision, item):
        with self.connect() as db:
            db.execute(
                """INSERT INTO interpretations VALUES(?,?,?)
                ON CONFLICT(run_id) DO UPDATE SET revision=excluded.revision,payload=excluded.payload
                WHERE excluded.revision>interpretations.revision""",
                (key, revision, item.model_dump_json()),
            )
