"""비교시험 저장소 (<데이터 폴더>/xtrial.db) — 시험 설계·결과, smaXtec 일평균 저장본(같은 날은 다시 안 받음)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS xtrials (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner       TEXT NOT NULL,          -- 만든 팀원 uid (그 계정의 smaXtec 연결로 조회)
    data        TEXT NOT NULL,          -- 시험 설계(JSON)
    result      TEXT,                   -- 마지막 계산 결과(JSON)
    computed_at TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
-- smaXtec 일평균(우군·개체). value NULL = 받았지만 자료 없음
CREATE TABLE IF NOT EXISTS xseries (
    kind TEXT NOT NULL, ref TEXT NOT NULL, metric TEXT NOT NULL, date TEXT NOT NULL,
    value REAL, fetched_at TEXT NOT NULL,
    PRIMARY KEY (kind, ref, metric, date)
);
CREATE TABLE IF NOT EXISTS xmeta (key TEXT PRIMARY KEY, value TEXT, at REAL NOT NULL);
"""


class XStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        return c

    # ───── 시험 ─────
    def list(self, owner: str | None = None) -> list[dict[str, Any]]:
        q = "SELECT id, owner, data, computed_at, updated_at FROM xtrials" + (" WHERE owner=?" if owner else "") + " ORDER BY id DESC"
        with self._conn() as c:
            rows = c.execute(q, (owner,) if owner else ()).fetchall()
        return [{"id": r["id"], "owner": r["owner"], **json.loads(r["data"]), "computed_at": r["computed_at"],
                 "updated_at": r["updated_at"]} for r in rows]

    def get(self, tid: int) -> dict[str, Any] | None:
        with self._conn() as c:
            r = c.execute("SELECT * FROM xtrials WHERE id=?", (tid,)).fetchone()
        if not r:
            return None
        return {"id": r["id"], "owner": r["owner"], **json.loads(r["data"]), "computed_at": r["computed_at"],
                "result": json.loads(r["result"]) if r["result"] else None}

    def save(self, owner: str, data: dict[str, Any], tid: int | None = None) -> int:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        js = json.dumps(data, ensure_ascii=False)
        with self._lock, self._conn() as c:
            if tid:
                c.execute("UPDATE xtrials SET data=?, result=NULL, computed_at=NULL, updated_at=? WHERE id=?", (js, now, tid))
                return tid
            return c.execute("INSERT INTO xtrials(owner, data, created_at, updated_at) VALUES (?,?,?,?)",
                             (owner, js, now, now)).lastrowid

    def set_result(self, tid: int, result: dict[str, Any]) -> None:
        with self._lock, self._conn() as c:
            c.execute("UPDATE xtrials SET result=?, computed_at=? WHERE id=?",
                      (json.dumps(result, ensure_ascii=False), datetime.now().strftime("%Y-%m-%d %H:%M"), tid))

    def delete(self, tid: int) -> None:
        with self._lock, self._conn() as c:
            c.execute("DELETE FROM xtrials WHERE id=?", (tid,))

    # ───── smaXtec 일평균 저장본 ─────
    def series(self, kind: str, ref: str, d0: date, d1: date) -> dict[str, dict[str, float | None]]:
        """{metric: {날짜: 값}} — 저장된 것만(값 None = 받았지만 없음)."""
        with self._conn() as c:
            rows = c.execute("SELECT metric, date, value FROM xseries WHERE kind=? AND ref=? AND date BETWEEN ? AND ?",
                             (kind, ref, str(d0), str(d1))).fetchall()
        out: dict[str, dict[str, float | None]] = {}
        for r in rows:
            out.setdefault(r["metric"], {})[r["date"]] = r["value"]
        return out

    def put_series(self, kind: str, ref: str, values: dict[str, dict[str, float | None]]) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self._lock, self._conn() as c:
            c.executemany("INSERT INTO xseries VALUES (?,?,?,?,?,?) ON CONFLICT(kind, ref, metric, date) DO UPDATE SET "
                          "value=excluded.value, fetched_at=excluded.fetched_at",
                          [(kind, ref, m, d, v, now) for m, dv in values.items() for d, v in dv.items()])

    def meta_get(self, key: str, max_age: float = float("inf")) -> Any:
        with self._conn() as c:
            r = c.execute("SELECT value, at FROM xmeta WHERE key=?", (key,)).fetchone()
        if not r or time.time() - r["at"] > max_age:
            return None
        return json.loads(r["value"])

    def meta_put(self, key: str, value: Any) -> None:
        with self._lock, self._conn() as c:
            c.execute("INSERT INTO xmeta VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, at=excluded.at",
                      (key, json.dumps(value, ensure_ascii=False), time.time()))


def days(d0: date, d1: date) -> list[date]:
    return [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)] if d1 >= d0 else []
