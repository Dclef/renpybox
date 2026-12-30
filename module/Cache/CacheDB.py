import json
import hashlib
import dataclasses
import os
import sqlite3
import threading
import time
from collections.abc import Iterable, Iterator
from typing import Any

from base.Base import Base
from module.Cache.CacheItem import CacheItem
from module.Cache.CacheProject import CacheProject


class CacheDB(Base):
    """SQLite cache store (items/project only)"""

    ROW_YIELD_INTERVAL = 512

    # 与 CacheItem.asdict() 保持一致的序列化字段集合（含 init=False 的 lock
    # 被 asdict() 排除在外的同一批）。缓存字段列表，避免每条条目重建。
    ROW_FIELDS = tuple(
        field.name for field in dataclasses.fields(CacheItem) if field.init is not False
    )

    # 实时缓存默认 WAL；单文件容器（如 .rbox）需要 DELETE，避免留下 -wal/-shm。
    JOURNAL_MODES = frozenset({"WAL", "DELETE", "TRUNCATE", "PERSIST"})

    def __init__(self, db_path: str, journal_mode: str = "WAL") -> None:
        mode = journal_mode.upper() if isinstance(journal_mode, str) else ""
        if mode not in __class__.JOURNAL_MODES:
            raise ValueError(f"Unsupported SQLite journal mode: {journal_mode!r}")
        super().__init__()
        self.db_path = db_path
        self.journal_mode = mode
        self.lock = threading.Lock()

    def _open(self) -> sqlite3.Connection:
        parent = os.path.dirname(self.db_path)
        if parent:
            os.makedirs(parent, exist_ok = True)
        conn = sqlite3.connect(self.db_path, check_same_thread = False)
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA journal_mode={self.journal_mode}")
        conn.execute("PRAGMA synchronous=NORMAL")
        self._ensure_schema(conn)
        return conn

    def _ensure_schema(self, conn: sqlite3.Connection) -> None:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                data TEXT NOT NULL
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_meta_key ON meta(key)")
        conn.commit()

    @staticmethod
    def _digest_json(data: dict) -> str:
        return json.dumps(
            data,
            ensure_ascii = False,
            sort_keys = True,
            separators = (",", ":"),
        )

    @staticmethod
    def _row_json(data: dict) -> str:
        return json.dumps(data, ensure_ascii = False, separators = (",", ":"))

    @classmethod
    def _serialize_item(cls, item: CacheItem) -> tuple[str, bytes, int]:
        """在条目锁内一次性读取全部持久化字段与变更序号，返回 ``(row_json, digest_bytes, mutation_seq)``。"""
        with item.lock:
            data = {name: getattr(item, name) for name in cls.ROW_FIELDS}
            seq = int(getattr(item, "_mutation_seq", 0))
        return (
            cls._row_json(data),
            cls._digest_json(data).encode("utf-8"),
            seq,
        )

    @staticmethod
    def compute_digest_from_chunks(digest_chunks: list[bytes] | tuple[bytes, ...]) -> str:
        """基于单行规范化 JSON 字节块计算与 ``items_digest()`` 逐字节一致的 SHA-256。"""
        digest = hashlib.sha256()
        digest.update(b"[")
        if digest_chunks:
            step = 2048
            for start in range(0, len(digest_chunks), step):
                if start > 0:
                    digest.update(b",")
                digest.update(b",".join(digest_chunks[start : start + step]))
        digest.update(b"]")
        return digest.hexdigest()

    @classmethod
    def _iter_item_rows(
        cls,
        items: Iterable[CacheItem],
        digest: Any,
    ) -> Iterator[tuple[str]]:
        """边生成 SQLite 行边计算摘要，避免大项目保存时复制整批条目。

        这里刻意不用 ``CacheItem.asdict()``：它对每个字段做 ``copy.deepcopy``，
        而这个 dict 的唯一消费者就是紧随其后的两次 ``json.dumps``。60229 条
        实测 deep copy 占掉整个保存路径约一半的 CPU（大项目平均每条
        ``extra_field`` 有 507 个字符，是 dict 容器），而 deepcopy 出来的
        副本在序列化前不可能被任何人观察到。

        所以这里在条目自己的锁内直接取字段引用，并立刻序列化成字符串。锁在
        取完字段时就释放，与 ``asdict()`` 的语义对齐：序列化期间条目若被改
        写，快照和 ``asdict()`` 一样可能带有新旧混合的状态，这是既有行为，
        不是本次引入的。

        序列化结果与 ``asdict()`` 逐字节相同（实测 digest 一致），所以
        ``items_digest`` 的语义不变。
        """
        digest.update(b"[")
        first = True
        for index, item in enumerate(items, 1):
            if index % cls.ROW_YIELD_INTERVAL == 0:
                time.sleep(0)
            with item.lock:
                data = {name: getattr(item, name) for name in cls.ROW_FIELDS}
            if first:
                first = False
            else:
                digest.update(b",")
            digest.update(cls._digest_json(data).encode("utf-8"))
            yield (cls._row_json(data),)
        digest.update(b"]")

    @classmethod
    def items_digest(cls, items: Iterable[CacheItem]) -> str:
        """计算条目集合摘要，用于区分不同翻译代次。"""
        digest = hashlib.sha256()
        for _row in cls._iter_item_rows(items, digest):
            pass
        return digest.hexdigest()

    def get_items_digest(self) -> str | None:
        """读取 SQLite 最近一次条目事务摘要；旧库没有时返回 None。"""
        if not os.path.isfile(self.db_path):
            return None
        with self.lock:
            conn = self._open()
            try:
                row = conn.execute(
                    "SELECT value FROM meta WHERE key = ?",
                    ("items_digest",),
                ).fetchone()
                return str(row["value"]) if row is not None else None
            finally:
                conn.close()

    def get_project(self) -> CacheProject | None:
        if not os.path.isfile(self.db_path):
            return None

        with self.lock:
            conn = self._open()
            try:
                row = conn.execute(
                    "SELECT value FROM meta WHERE key = ?",
                    ("project",),
                ).fetchone()
                if row is None:
                    return None
                return CacheProject.from_dict(json.loads(row["value"]))
            finally:
                conn.close()

    def set_project(self, project: CacheProject) -> None:
        with self.lock:
            conn = self._open()
            try:
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("project", json.dumps(project.asdict(), ensure_ascii = False)),
                )
                conn.commit()
            finally:
                conn.close()

    def get_items(self) -> list[CacheItem]:
        if not os.path.isfile(self.db_path):
            return []

        with self.lock:
            conn = self._open()
            try:
                rows = conn.execute("SELECT data FROM items ORDER BY id").fetchall()
                return [CacheItem.from_dict(json.loads(row["data"])) for row in rows]
            finally:
                conn.close()

    def set_items(self, items: Iterable[CacheItem]) -> None:
        with self.lock:
            conn = self._open()
            try:
                digest = hashlib.sha256()
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM items")
                conn.executemany(
                    "INSERT INTO items (data) VALUES (?)",
                    self._iter_item_rows(items, digest),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("items_digest", digest.hexdigest()),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def set_translation_cache(
        self,
        project: CacheProject,
        items: Iterable[CacheItem],
    ) -> None:
        """在同一事务中保存项目记录和全部翻译条目。"""
        project_json = json.dumps(project.asdict(), ensure_ascii = False)

        with self.lock:
            conn = self._open()
            try:
                digest = hashlib.sha256()
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM items")
                conn.executemany(
                    "INSERT INTO items (data) VALUES (?)",
                    self._iter_item_rows(items, digest),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("project", project_json),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("items_digest", digest.hexdigest()),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def set_translation_cache_with_state(
        self,
        project: CacheProject,
        items: list[CacheItem],
    ) -> dict[str, Any]:
        """全量写入翻译缓存并返回后续行级增量 UPDATE 所需快照（确定性 id = 1..N）。"""
        project_json = json.dumps(project.asdict(), ensure_ascii = False)
        item_ids: list[int] = []
        seqs: list[int] = []
        digest_chunks: list[bytes] = []

        def _iter_indexed_rows() -> Iterator[tuple[int, str]]:
            for row_id, item in enumerate(items, 1):
                if row_id % self.ROW_YIELD_INTERVAL == 0:
                    time.sleep(0)
                row_json, digest_bytes, seq = self._serialize_item(item)
                item_ids.append(id(item))
                seqs.append(seq)
                digest_chunks.append(digest_bytes)
                yield (row_id, row_json)

        with self.lock:
            conn = self._open()
            try:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM items")
                conn.executemany(
                    "INSERT INTO items (id, data) VALUES (?, ?)",
                    _iter_indexed_rows(),
                )
                items_digest = self.compute_digest_from_chunks(digest_chunks)
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("project", project_json),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("items_digest", items_digest),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

        return {
            "item_ids": item_ids,
            "seqs": seqs,
            "digest_chunks": digest_chunks,
            "items_digest": items_digest,
        }

    def update_translation_cache_incremental(
        self,
        project: CacheProject,
        row_updates: list[tuple[int, str]],
        *,
        expected_digest: str,
        new_digest: str,
    ) -> bool:
        """在乐观摘要守卫下仅按行 UPDATE 发生变更的条目，避免全表删插。

        若数据库已被其它实例或外部进程改写导致 ``items_digest`` 不匹配，
        或待更新行不存在，则回滚并返回 ``False``，交由调用方自动退回全量写入。
        """
        if not os.path.isfile(self.db_path):
            return False
        project_json = json.dumps(project.asdict(), ensure_ascii = False)

        with self.lock:
            conn = self._open()
            try:
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    "SELECT value FROM meta WHERE key = ?",
                    ("items_digest",),
                ).fetchone()
                if row is None or str(row["value"]) != expected_digest:
                    conn.rollback()
                    return False

                if row_updates:
                    cursor = conn.executemany(
                        "UPDATE items SET data = ? WHERE id = ?",
                        [(row_json, row_id) for row_id, row_json in row_updates],
                    )
                    if cursor.rowcount != len(row_updates):
                        conn.rollback()
                        return False

                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("project", project_json),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("items_digest", new_digest),
                )
                conn.commit()
                return True
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def reset_translation_run(
        self,
        project: CacheProject,
        items: Iterable[CacheItem],
        snapshot: Any = None,
        progress: dict[str, Any] | None = None,
    ) -> CacheProject:
        """Atomically replace run data without deleting project-level extras."""
        reset_project = CacheProject.from_dict(project.asdict())
        reset_project.reset_translation_run(snapshot = snapshot, progress = progress)
        project_json = json.dumps(reset_project.asdict(), ensure_ascii = False)

        with self.lock:
            conn = self._open()
            try:
                digest = hashlib.sha256()
                conn.execute("BEGIN IMMEDIATE")
                conn.execute("DELETE FROM items")
                conn.executemany(
                    "INSERT INTO items (data) VALUES (?)",
                    self._iter_item_rows(items, digest),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("project", project_json),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                    ("items_digest", digest.hexdigest()),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

        return reset_project
