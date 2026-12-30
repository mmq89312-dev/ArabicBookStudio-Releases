# -*- coding: utf-8 -*-
from contextlib import closing
import hashlib, json, sqlite3
from datetime import date
from pathlib import Path

def compute_chunk_key(
    chunk_text: str,
    direction: str,
    primary_domain: str,
    secondary_domain: str,
    prompt_version: str,
    model_name: str,
    glossary_hash: str,
) -> str:
    raw = "|".join([
        chunk_text or "", direction, primary_domain, secondary_domain or "",
        prompt_version, model_name, glossary_hash,
    ])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

class TranslationCache:
    def __init__(self, work_dir: Path):
        self.work_dir = Path(work_dir)
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.work_dir / "cache.sqlite"
        self.progress_path = self.work_dir / "progress.json"
        self._init_db()

    def _init_db(self):
        with closing(sqlite3.connect(self.db_path)) as con:
            con.execute("""
                CREATE TABLE IF NOT EXISTS chunks (
                    cache_key TEXT PRIMARY KEY,
                    chunk_id TEXT,
                    kind TEXT,
                    level INTEGER DEFAULT 0,
                    src_text TEXT,
                    dst_text TEXT,
                    status TEXT,
                    flags TEXT DEFAULT '[]',
                    tokens_in INTEGER DEFAULT 0,
                    tokens_out INTEGER DEFAULT 0,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            con.execute("""
                CREATE TABLE IF NOT EXISTS daily_usage (
                    day TEXT PRIMARY KEY,
                    requests_count INTEGER DEFAULT 0,
                    tokens_total INTEGER DEFAULT 0
                )
            """)
            con.commit()

    def get_chunk(self, cache_key: str) -> dict | None:
        with closing(sqlite3.connect(self.db_path)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute("SELECT * FROM chunks WHERE cache_key = ?", (cache_key,)).fetchone()
            return dict(row) if row else None

    def delete_chunk(self, cache_key: str) -> bool:
        with closing(sqlite3.connect(self.db_path)) as con:
            cur = con.execute("DELETE FROM chunks WHERE cache_key = ?", (cache_key,))
            con.commit()
            return cur.rowcount > 0

    def save_chunk(self, cache_key: str, chunk_id: str, kind: str, level: int,
                   src_text: str, dst_text: str, status: str, flags: list,
                   tokens_in: int = 0, tokens_out: int = 0):
        with closing(sqlite3.connect(self.db_path)) as con:
            con.execute("""
                INSERT OR REPLACE INTO chunks
                (cache_key, chunk_id, kind, level, src_text, dst_text, status, flags, tokens_in, tokens_out)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                cache_key, chunk_id, kind, level, src_text, dst_text, status,
                json.dumps(flags or [], ensure_ascii=False), tokens_in, tokens_out,
            ))
            today = date.today().isoformat()
            con.execute("""
                INSERT INTO daily_usage (day, requests_count, tokens_total)
                VALUES (?, 1, ?)
                ON CONFLICT(day) DO UPDATE SET
                    requests_count = requests_count + 1,
                    tokens_total = tokens_total + excluded.tokens_total
            """, (today, tokens_in + tokens_out))
            con.commit()

    def get_today_usage(self) -> dict:
        today = date.today().isoformat()
        with closing(sqlite3.connect(self.db_path)) as con:
            row = con.execute(
                "SELECT requests_count, tokens_total FROM daily_usage WHERE day = ?",
                (today,),
            ).fetchone()
            return {"day": today, "requests": row[0] if row else 0, "tokens": row[1] if row else 0}

    def reset_today_usage(self):
        today = date.today().isoformat()
        with closing(sqlite3.connect(self.db_path)) as con:
            con.execute("DELETE FROM daily_usage WHERE day = ?", (today,))
            con.commit()

    def save_progress(self, state: dict):
        self.progress_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_progress(self) -> dict:
        if self.progress_path.is_file():
            try:
                return json.loads(self.progress_path.read_text(encoding="utf-8"))
            except Exception:
                return {}
        return {}
