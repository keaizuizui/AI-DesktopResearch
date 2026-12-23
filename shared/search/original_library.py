# -*- coding: utf-8 -*-
"""自建原文库：SQLite FTS5 本地检索 + 可选 Meilisearch 索引。

默认 3 天 TTL、按 task_id 隔离；仅 allow_cross_task=True（测试复测/用户选择原素材重写）
时才允许跨任务读取。Meilisearch 可用时写入 research_sources 索引，不可用时退化为 FTS5。
"""
import hashlib
import os
import re
import sqlite3
from datetime import datetime, timedelta
from typing import Dict, List, Optional


class OriginalLibrary:
    def __init__(
        self,
        db_path: str,
        task_id: str,
        ttl_days: int = 3,
        meili_endpoint: Optional[str] = None,
        meili_api_key: str = "",
        meili_index: str = "research_sources",
    ):
        self.db_path = str(db_path)
        self.task_id = str(task_id or "desktop_task")
        self.ttl_days = max(1, int(ttl_days or 3))
        self.meili_endpoint = (meili_endpoint or "").strip() or None
        self.meili_api_key = meili_api_key or ""
        self.meili_index = meili_index
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.execute("PRAGMA journal_mode=WAL")
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS documents(
                    task_id TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    content TEXT NOT NULL,
                    content_hash TEXT,
                    source_tier TEXT,
                    published_date TEXT,
                    UNIQUE(task_id, url)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS chunks(
                    chunk_id TEXT PRIMARY KEY,
                    doc_url TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    title TEXT,
                    chunk_index INTEGER,
                    content TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                )
            """)
            conn.execute("""
                CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
                    content, title, chunk_id UNINDEXED, doc_url UNINDEXED,
                    task_id UNINDEXED, expires_at UNINDEXED, tokenize='trigram'
                )
            """)
            conn.commit()

    def save_document(
        self,
        url: str,
        title: str,
        content: str,
        source_tier: str = "",
        published_date: str = "",
        fetched_at: Optional[datetime] = None,
    ) -> int:
        url = str(url or "").strip()
        content = str(content or "")
        if not url or not content.strip():
            return 0
        fetched = fetched_at or datetime.now()
        expires = fetched + timedelta(days=self.ttl_days)
        f_at = fetched.isoformat(timespec="seconds")
        e_at = expires.isoformat(timespec="seconds")
        content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
        chunks = [content[i:i + 1000] for i in range(0, len(content), 1000)]
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO documents(task_id,url,title,fetched_at,expires_at,content,"
                "content_hash,source_tier,published_date) VALUES (?,?,?,?,?,?,?,?,?)",
                (self.task_id, url, title or "", f_at, e_at, content, content_hash,
                 source_tier or "", published_date or ""),
            )
            conn.execute(
                "DELETE FROM chunks_fts WHERE task_id=? AND doc_url=?", (self.task_id, url))
            conn.execute(
                "DELETE FROM chunks WHERE task_id=? AND doc_url=?", (self.task_id, url))
            for idx, chunk in enumerate(chunks):
                chunk_id = f"{self.task_id}:{abs(hash(url))}:{idx}"
                conn.execute(
                    "INSERT OR REPLACE INTO chunks(chunk_id,doc_url,task_id,title,chunk_index,"
                    "content,fetched_at,expires_at) VALUES (?,?,?,?,?,?,?,?)",
                    (chunk_id, url, self.task_id, title or "", idx, chunk, f_at, e_at),
                )
                conn.execute(
                    "INSERT INTO chunks_fts(content,title,chunk_id,doc_url,task_id,expires_at) "
                    "VALUES (?,?,?,?,?,?)",
                    (chunk, title or "", chunk_id, url, self.task_id, e_at),
                )
            conn.commit()
        if self.meili_endpoint:
            self._index_meili(url, title or "", chunks, f_at, e_at)
        return len(chunks)

    def _index_meili(self, url, title, chunks, f_at, e_at):
        try:
            import meilisearch
            client = meilisearch.Client(self.meili_endpoint, self.meili_api_key or None)
            index = client.index(self.meili_index)
            docs = [{
                "id": f"{self.task_id}:{abs(hash(url))}:{idx}",
                "chunk_id": f"{self.task_id}:{abs(hash(url))}:{idx}",
                "title": title,
                "url": url,
                "content": chunk,
                "task_id": self.task_id,
                "fetched_at": f_at,
                "expires_at": e_at,
            } for idx, chunk in enumerate(chunks)]
            index.add_documents(docs)
        except Exception:
            pass

    def search(self, query: str, limit: int = 5, allow_cross_task: bool = False) -> List[Dict]:
        now = datetime.now().isoformat(timespec="seconds")
        terms = re.findall(r"[\u4e00-\u9fa5]{3,8}|[A-Za-z0-9]{3,}", str(query or ""))[:4]
        if not terms:
            terms = [str(query or "")[:3]]
        fts_query = " OR ".join(f'"{t}"' for t in terms)
        rows = []
        with self._connect() as conn:
            try:
                if allow_cross_task:
                    rows = conn.execute(
                        "SELECT chunk_id,doc_url,title,content,task_id,expires_at FROM chunks_fts "
                        "WHERE chunks_fts MATCH ? AND expires_at > ? LIMIT ?",
                        (fts_query, now, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT chunk_id,doc_url,title,content,task_id,expires_at FROM chunks_fts "
                        "WHERE chunks_fts MATCH ? AND task_id = ? AND expires_at > ? LIMIT ?",
                        (fts_query, self.task_id, now, limit),
                    ).fetchall()
            except Exception:
                rows = []
            if not rows:
                like = f"%{terms[0]}%"
                if allow_cross_task:
                    rows = conn.execute(
                        "SELECT chunk_id,doc_url,title,content,task_id,expires_at FROM chunks "
                        "WHERE content LIKE ? AND expires_at > ? LIMIT ?",
                        (like, now, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT chunk_id,doc_url,title,content,task_id,expires_at FROM chunks "
                        "WHERE content LIKE ? AND task_id = ? AND expires_at > ? LIMIT ?",
                        (like, self.task_id, now, limit),
                    ).fetchall()
        return [{
            "chunk_id": r[0],
            "url": r[1],
            "title": r[2],
            "content": r[3],
            "task_id": r[4],
            "expires_at": r[5],
        } for r in rows]
