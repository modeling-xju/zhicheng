"""SQLite 持久化层。

设计要点：
- 原始项目字段只保存在本机 SQLite（projects.data），所有对外输出由上层统一脱敏。
- 提示词版本采用追加式（prompt_versions），当前指针保存在 prompts。
- 变更事件记录字段 diff、受影响 Agent 与闭环进度。
- 全部写操作在进程内 RLock + SQLite 事务中完成，配合 ThreadingHTTPServer。
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "workshop.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    code TEXT UNIQUE NOT NULL,
    data TEXT NOT NULL,
    settings TEXT NOT NULL,
    metadata_version INTEGER NOT NULL DEFAULT 1,
    user_id TEXT NOT NULL DEFAULT 'u_demo',
    source_showcase_id TEXT NOT NULL DEFAULT '',
    source_showcase_title TEXT NOT NULL DEFAULT '',
    source_author_name TEXT NOT NULL DEFAULT '',
    source_doc TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prompt_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    text TEXT NOT NULL,
    detail TEXT NOT NULL,
    detail_label TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    budget INTEGER NOT NULL,
    context_hash TEXT NOT NULL,
    fingerprint TEXT NOT NULL DEFAULT '',
    metadata_version INTEGER NOT NULL,
    quality TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '{}',
    generation_meta TEXT NOT NULL DEFAULT '{}',
    change_id TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, agent_key, version)
);
CREATE INDEX IF NOT EXISTS idx_pv_project_agent ON prompt_versions(project_id, agent_key, version DESC);

CREATE TABLE IF NOT EXISTS prompts (
    project_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    version INTEGER NOT NULL,
    generation_meta TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, agent_key)
);

CREATE TABLE IF NOT EXISTS changes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL,
    from_version INTEGER NOT NULL,
    to_version INTEGER NOT NULL,
    summary TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    changes TEXT NOT NULL,
    changed_fields TEXT NOT NULL,
    impacted TEXT NOT NULL,
    resolved_agents TEXT NOT NULL DEFAULT '[]',
    resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_changes_project ON changes(project_id, seq DESC);

CREATE TABLE IF NOT EXISTS feedback (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    rating INTEGER NOT NULL,
    outcome TEXT NOT NULL,
    issue_tags TEXT NOT NULL DEFAULT '[]',
    comment TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_project ON feedback(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ---------------------------------------------------------------------------
-- v2：运行账本 / 工坊 Agent（旁路，不改变既有业务表语义）
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    trigger TEXT NOT NULL DEFAULT 'ui',
    status TEXT NOT NULL DEFAULT 'running',
    change_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL DEFAULT '',
    error TEXT,
    counts TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_runs_project ON ai_runs(project_id, started_at DESC);

CREATE TABLE IF NOT EXISTS ai_run_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    agent_key TEXT NOT NULL,
    agent_id TEXT NOT NULL DEFAULT '',
    agent_name TEXT NOT NULL DEFAULT '',
    agent_glyph TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    stage_label TEXT NOT NULL DEFAULT '',
    stage_verb TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'success',
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0,
    prompt_version INTEGER,
    tokens INTEGER,
    budget INTEGER,
    source TEXT,
    error TEXT,
    skip_reason TEXT,
    summary TEXT NOT NULL DEFAULT '',
    tool_calls TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX IF NOT EXISTS idx_run_steps_run ON ai_run_steps(run_id, seq);

CREATE TABLE IF NOT EXISTS assistant_sessions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS assistant_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    quick_replies TEXT NOT NULL DEFAULT '[]',
    meta TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assistant_messages_session ON assistant_messages(session_id);

CREATE TABLE IF NOT EXISTS assistant_actions (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    message_id TEXT NOT NULL DEFAULT '',
    tool TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    risk TEXT NOT NULL DEFAULT 'medium',
    state TEXT NOT NULL DEFAULT 'pending',
    decision TEXT,
    payload TEXT NOT NULL DEFAULT '{}',
    result TEXT,
    error TEXT,
    run_id TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_assistant_actions_session ON assistant_actions(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_assistant_actions_project ON assistant_actions(project_id, state);

-- ---------------------------------------------------------------------------
-- v3：账号 / 角色 / 社区 / 钱包与密钥 / AI 执行与 Bridge
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    phone TEXT UNIQUE,
    password_hash TEXT NOT NULL DEFAULT '',
    role TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'active',
    credits INTEGER NOT NULL DEFAULT 0,
    avatar_color TEXT NOT NULL DEFAULT '#1F5F55',
    bio TEXT NOT NULL DEFAULT '',
    settings TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS identities (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    openid TEXT NOT NULL,
    unionid TEXT NOT NULL DEFAULT '',
    nickname TEXT NOT NULL DEFAULT '',
    avatar TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(provider, openid),
    UNIQUE(user_id, provider)
);
CREATE INDEX IF NOT EXISTS idx_identities_user ON identities(user_id);

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    csrf_token TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'web',
    user_agent TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS verification_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel TEXT NOT NULL,
    target TEXT NOT NULL,
    purpose TEXT NOT NULL,
    code_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_codes_target ON verification_codes(channel, target, purpose, id DESC);

CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'qr',
    redirect TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    user_id TEXT,
    openid TEXT,
    nickname TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    confirmed_at TEXT
);

CREATE TABLE IF NOT EXISTS project_members (
    project_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'editor',
    invited_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_members_user ON project_members(user_id);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    package_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    amount_cents INTEGER NOT NULL,
    credits INTEGER NOT NULL,
    method TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    qr_payload TEXT NOT NULL DEFAULT '',
    provider_txn TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    paid_at TEXT,
    meta TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS credit_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    ref_type TEXT NOT NULL DEFAULT '',
    ref_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_credit_tx_user ON credit_transactions(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    prefix TEXT NOT NULL DEFAULT '',
    key_hint TEXT NOT NULL DEFAULT '',
    key_hash TEXT UNIQUE NOT NULL,
    scopes TEXT NOT NULL DEFAULT 'read,run',
    created_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_api_keys_user ON api_keys(user_id);

CREATE TABLE IF NOT EXISTS provider_keys (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    base_url TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    secret_enc TEXT NOT NULL,
    key_hint TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    last_used_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_provider_keys_user ON provider_keys(user_id);

CREATE TABLE IF NOT EXISTS ai_executions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    agent_name TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER,
    prompt_text TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'demo',
    status TEXT NOT NULL DEFAULT 'queued',
    output TEXT NOT NULL DEFAULT '',
    error TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    credits INTEGER NOT NULL DEFAULT 0,
    provider_key_id TEXT NOT NULL DEFAULT '',
    api_key_id TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_exec_project ON ai_executions(project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_exec_user ON ai_executions(user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS ai_tasks (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    agent_name TEXT NOT NULL DEFAULT '',
    prompt_version INTEGER,
    prompt_text TEXT NOT NULL DEFAULT '',
    instruction TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    api_key_id TEXT NOT NULL DEFAULT '',
    execution_id TEXT NOT NULL DEFAULT '',
    output TEXT NOT NULL DEFAULT '',
    error TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    claimed_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_user ON ai_tasks(user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON ai_tasks(project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS showcases (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL UNIQUE,
    owner_id TEXT NOT NULL,
    title TEXT NOT NULL,
    tagline TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    visibility TEXT NOT NULL DEFAULT 'private',
    status TEXT NOT NULL DEFAULT 'published',
    readme TEXT NOT NULL DEFAULT '',
    readme_auto INTEGER NOT NULL DEFAULT 1,
    cover_seed TEXT NOT NULL DEFAULT '',
    project_snapshot TEXT NOT NULL DEFAULT '{}',
    source_showcase_id TEXT NOT NULL DEFAULT '',
    source_showcase_title TEXT NOT NULL DEFAULT '',
    source_author_name TEXT NOT NULL DEFAULT '',
    prompt_count INTEGER NOT NULL DEFAULT 0,
    artifact_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_showcases_public ON showcases(status, visibility, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_showcases_owner ON showcases(owner_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS showcase_prompts (
    showcase_id TEXT NOT NULL,
    agent_key TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    agent_name TEXT NOT NULL DEFAULT '',
    glyph TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '',
    stage_label TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '{}',
    tokens INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    quality TEXT NOT NULL DEFAULT '{}',
    source TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    PRIMARY KEY (showcase_id, agent_key)
);
CREATE INDEX IF NOT EXISTS idx_showcase_prompts_pos ON showcase_prompts(showcase_id, position);

CREATE TABLE IF NOT EXISTS showcase_artifacts (
    id TEXT PRIMARY KEY,
    showcase_id TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'text',
    title TEXT NOT NULL DEFAULT '',
    agent_key TEXT NOT NULL DEFAULT '',
    provider TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    filename TEXT NOT NULL DEFAULT '',
    mime TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL DEFAULT 0,
    asset_id TEXT NOT NULL DEFAULT '',
    execution_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_artifacts_showcase ON showcase_artifacts(showcase_id, created_at);

CREATE TABLE IF NOT EXISTS showcase_assets (
    id TEXT PRIMARY KEY,
    showcase_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime TEXT NOT NULL DEFAULT 'application/octet-stream',
    size INTEGER NOT NULL DEFAULT 0,
    storage_path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assets_showcase ON showcase_assets(showcase_id);

CREATE TABLE IF NOT EXISTS showcase_stars (
    showcase_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (showcase_id, user_id)
);

CREATE TABLE IF NOT EXISTS showcase_forks (
    id TEXT PRIMARY KEY,
    showcase_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(showcase_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_forks_showcase ON showcase_forks(showcase_id);
"""


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def _loads(raw: Any, default: Any) -> Any:
    if raw is None or raw == "":
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


class Store:
    def __init__(self, db_path: str | Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._init_schema()

    # ------------------------------------------------------------------
    # 基础
    # ------------------------------------------------------------------
    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA)
            # V2 -> V3 迁移：旧库 projects 缺新列；补列并把历史项目归给演示用户
            cols = {row[1] for row in self._conn.execute("PRAGMA table_info(projects)").fetchall()}
            if "user_id" not in cols:
                self._conn.execute("ALTER TABLE projects ADD COLUMN user_id TEXT NOT NULL DEFAULT 'u_demo'")
            if "source_showcase_id" not in cols:
                self._conn.execute("ALTER TABLE projects ADD COLUMN source_showcase_id TEXT NOT NULL DEFAULT ''")
            if "source_showcase_title" not in cols:
                self._conn.execute("ALTER TABLE projects ADD COLUMN source_showcase_title TEXT NOT NULL DEFAULT ''")
            if "source_author_name" not in cols:
                self._conn.execute("ALTER TABLE projects ADD COLUMN source_author_name TEXT NOT NULL DEFAULT ''")
            if "source_doc" not in cols:
                self._conn.execute("ALTER TABLE projects ADD COLUMN source_doc TEXT NOT NULL DEFAULT '{}'")
            self._conn.execute("UPDATE projects SET user_id = 'u_demo' WHERE user_id IS NULL OR user_id = ''")
            # V3 缓存命中统计：旧库 ai_executions 缺 cached_tokens 列 → 原地补列（不重建表）
            exec_cols = {
                row[1]
                for row in self._conn.execute("PRAGMA table_info(ai_executions)").fetchall()
            }
            if exec_cols and "cached_tokens" not in exec_cols:
                self._conn.execute(
                    "ALTER TABLE ai_executions ADD COLUMN cached_tokens INTEGER NOT NULL DEFAULT 0"
                )
            self._conn.commit()

    def reset_schema(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                DROP TABLE IF EXISTS projects;
                DROP TABLE IF EXISTS prompt_versions;
                DROP TABLE IF EXISTS prompts;
                DROP TABLE IF EXISTS changes;
                DROP TABLE IF EXISTS feedback;
                DROP TABLE IF EXISTS meta;
                DROP TABLE IF EXISTS ai_runs;
                DROP TABLE IF EXISTS ai_run_steps;
                DROP TABLE IF EXISTS assistant_sessions;
                DROP TABLE IF EXISTS assistant_messages;
                DROP TABLE IF EXISTS assistant_actions;
                DROP TABLE IF EXISTS project_members;
                DROP TABLE IF EXISTS showcase_prompts;
                DROP TABLE IF EXISTS showcase_artifacts;
                DROP TABLE IF EXISTS showcase_assets;
                DROP TABLE IF EXISTS showcase_stars;
                DROP TABLE IF EXISTS showcase_forks;
                DROP TABLE IF EXISTS showcases;
                DROP TABLE IF EXISTS ai_tasks;
                DROP TABLE IF EXISTS ai_executions;
                DROP TABLE IF EXISTS provider_keys;
                DROP TABLE IF EXISTS api_keys;
                DROP TABLE IF EXISTS credit_transactions;
                DROP TABLE IF EXISTS orders;
                DROP TABLE IF EXISTS verification_codes;
                DROP TABLE IF EXISTS oauth_states;
                DROP TABLE IF EXISTS sessions;
                DROP TABLE IF EXISTS identities;
                DROP TABLE IF EXISTS users;
                """
            )
            self._conn.commit()
            self._init_schema()

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    def ping(self) -> bool:
        try:
            self._conn.execute("SELECT 1").fetchone()
            return True
        except Exception:
            return False

    def _get_meta(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # ------------------------------------------------------------------
    # 项目
    # ------------------------------------------------------------------
    def _project_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "code": row["code"],
            "data": _loads(row["data"], {}),
            "settings": _loads(row["settings"], {}),
            "metadata_version": row["metadata_version"],
            "user_id": row["user_id"] if "user_id" in row.keys() else "u_demo",
            "source_showcase_id": row["source_showcase_id"] if "source_showcase_id" in row.keys() else "",
            "source_showcase_title": row["source_showcase_title"] if "source_showcase_title" in row.keys() else "",
            "source_author_name": row["source_author_name"] if "source_author_name" in row.keys() else "",
            "source_doc": _loads(row["source_doc"], {}) if "source_doc" in row.keys() else {},
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_projects(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM projects ORDER BY updated_at DESC, created_at DESC, id ASC"
            ).fetchall()
            return [self._project_row(row) for row in rows]

    def list_accessible_projects(self, user_id: str, *, include_all: bool = False) -> list[dict]:
        """V3：owner / 成员 / 管理员可见的项目。"""
        with self._lock:
            if include_all:
                rows = self._conn.execute(
                    "SELECT * FROM projects ORDER BY updated_at DESC, created_at DESC, id ASC"
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM projects WHERE user_id = ? OR id IN "
                    "(SELECT project_id FROM project_members WHERE user_id = ?) "
                    "ORDER BY updated_at DESC, created_at DESC, id ASC",
                    (user_id, user_id),
                ).fetchall()
            return [self._project_row(row) for row in rows]

    def project_role(self, project_id: str, user_id: str) -> str | None:
        """返回 owner / editor / viewer / None（项目归属 + 成员表）。"""
        if not project_id or not user_id:
            return None
        with self._lock:
            row = self._conn.execute("SELECT user_id FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                return None
            if row["user_id"] == user_id:
                return "owner"
            member = self._conn.execute(
                "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
                (project_id, user_id),
            ).fetchone()
            return member["role"] if member else None

    def list_project_members(self, project_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT project_id, user_id, role, invited_by, created_at FROM project_members "
                "WHERE project_id = ? ORDER BY created_at ASC, user_id ASC",
                (project_id,),
            ).fetchall()
            return [dict(row) for row in rows]

    def add_project_member(self, project_id: str, user_id: str, role: str, invited_by: str = "") -> dict:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO project_members(project_id, user_id, role, invited_by, created_at) "
                    "VALUES(?, ?, ?, ?, ?)",
                    (project_id, user_id, role, invited_by, now_iso()),
                )
            row = self._conn.execute(
                "SELECT project_id, user_id, role, invited_by, created_at FROM project_members "
                "WHERE project_id = ? AND user_id = ?",
                (project_id, user_id),
            ).fetchone()
            return dict(row)

    def update_project_member_role(self, project_id: str, user_id: str, role: str) -> dict | None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE project_members SET role = ? WHERE project_id = ? AND user_id = ?",
                    (role, project_id, user_id),
                )
            row = self._conn.execute(
                "SELECT project_id, user_id, role, invited_by, created_at FROM project_members "
                "WHERE project_id = ? AND user_id = ?",
                (project_id, user_id),
            ).fetchone()
            return dict(row) if row else None

    def remove_project_member(self, project_id: str, user_id: str) -> bool:
        with self._lock:
            with self._conn:
                cur = self._conn.execute(
                    "DELETE FROM project_members WHERE project_id = ? AND user_id = ?",
                    (project_id, user_id),
                )
            return cur.rowcount > 0

    def get_project(self, project_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            return self._project_row(row) if row else None

    def next_project_code(self, when: str | None = None) -> str:
        """生成 ZC-YYNN 形式的项目编号（按年份递增）。"""
        stamp = when or now_iso()
        try:
            year = datetime.fromisoformat(stamp).year
        except ValueError:
            year = datetime.now().year
        yy = f"{year % 100:02d}"
        prefix = f"ZC-{yy}"
        with self._lock:
            rows = self._conn.execute(
                "SELECT code FROM projects WHERE code LIKE ?", (prefix + "%",)
            ).fetchall()
        max_seq = 0
        for row in rows:
            suffix = row["code"][len(prefix):]
            if suffix.isdigit():
                max_seq = max(max_seq, int(suffix))
        seq = max_seq + 1
        return f"{prefix}{seq:02d}" if seq < 100 else f"{prefix}{seq}"

    def create_project(
        self,
        project_id: str,
        code: str,
        data: dict,
        settings: dict,
        created_at: str,
        updated_at: str | None = None,
        *,
        user_id: str = "u_demo",
        source_showcase_id: str = "",
        source_showcase_title: str = "",
        source_author_name: str = "",
        source_doc: dict | None = None,
    ) -> dict:
        updated_at = updated_at or created_at
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO projects(id, code, data, settings, metadata_version, user_id, "
                    "source_showcase_id, source_showcase_title, source_author_name, source_doc, created_at, updated_at) "
                    "VALUES(?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        project_id,
                        code,
                        json.dumps(data, ensure_ascii=False),
                        json.dumps(settings, ensure_ascii=False),
                        user_id,
                        source_showcase_id,
                        source_showcase_title,
                        source_author_name,
                        json.dumps(source_doc or {}, ensure_ascii=False),
                        created_at,
                        updated_at,
                    ),
                )
            return self.get_project(project_id)  # type: ignore[return-value]

    def update_project(
        self,
        project_id: str,
        data: dict,
        settings: dict,
        metadata_version: int,
        updated_at: str,
    ) -> dict | None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE projects SET data = ?, settings = ?, metadata_version = ?, updated_at = ? WHERE id = ?",
                    (
                        json.dumps(data, ensure_ascii=False),
                        json.dumps(settings, ensure_ascii=False),
                        metadata_version,
                        updated_at,
                        project_id,
                    ),
                )
            return self.get_project(project_id)

    def touch_project(self, project_id: str, updated_at: str | None = None) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE projects SET updated_at = ? WHERE id = ?",
                    (updated_at or now_iso(), project_id),
                )

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            with self._conn:
                for table in ("prompt_versions", "prompts", "changes", "feedback"):
                    self._conn.execute(f"DELETE FROM {table} WHERE project_id = ?", (project_id,))
                self._conn.execute(
                    "DELETE FROM ai_run_steps WHERE run_id IN (SELECT id FROM ai_runs WHERE project_id = ?)",
                    (project_id,),
                )
                self._conn.execute("DELETE FROM ai_runs WHERE project_id = ?", (project_id,))
                self._conn.execute(
                    "DELETE FROM assistant_messages WHERE session_id IN "
                    "(SELECT id FROM assistant_sessions WHERE project_id = ?)",
                    (project_id,),
                )
                self._conn.execute("DELETE FROM assistant_actions WHERE project_id = ?", (project_id,))
                self._conn.execute("DELETE FROM assistant_sessions WHERE project_id = ?", (project_id,))
                # V3：项目删除时清理分享快照/附件记录、成员、执行与任务
                self._conn.execute("DELETE FROM project_members WHERE project_id = ?", (project_id,))
                self._conn.execute("DELETE FROM ai_tasks WHERE project_id = ?", (project_id,))
                self._conn.execute("DELETE FROM ai_executions WHERE project_id = ?", (project_id,))
                showcase = self._conn.execute(
                    "SELECT id FROM showcases WHERE project_id = ?", (project_id,)
                ).fetchone()
                if showcase:
                    sid = showcase["id"]
                    for table in ("showcase_prompts", "showcase_artifacts", "showcase_assets", "showcase_stars", "showcase_forks"):
                        self._conn.execute(f"DELETE FROM {table} WHERE showcase_id = ?", (sid,))
                    self._conn.execute("DELETE FROM showcases WHERE id = ?", (sid,))
                cur = self._conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # 提示词
    # ------------------------------------------------------------------
    def save_prompt(
        self,
        project_id: str,
        agent_key: str,
        *,
        text: str,
        detail: str,
        detail_label: str,
        tokens: int,
        budget: int,
        context_hash: str,
        fingerprint: str,
        metadata_version: int,
        quality: dict,
        source: dict,
        generation_meta: dict,
        created_at: str,
        change_id: str | None = None,
    ) -> int:
        """追加一个版本并切换当前指针，返回新版本号。"""
        meta_json = json.dumps(generation_meta, ensure_ascii=False)
        with self._lock:
            with self._conn:
                row = self._conn.execute(
                    "SELECT COALESCE(MAX(version), 0) AS v FROM prompt_versions WHERE project_id = ? AND agent_key = ?",
                    (project_id, agent_key),
                ).fetchone()
                version = int(row["v"]) + 1
                self._conn.execute(
                    "INSERT INTO prompt_versions(project_id, agent_key, version, text, detail, detail_label, tokens, budget, "
                    "context_hash, fingerprint, metadata_version, quality, source, generation_meta, change_id, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        project_id,
                        agent_key,
                        version,
                        text,
                        detail,
                        detail_label,
                        tokens,
                        budget,
                        context_hash,
                        fingerprint,
                        metadata_version,
                        json.dumps(quality, ensure_ascii=False),
                        json.dumps(source, ensure_ascii=False),
                        meta_json,
                        change_id,
                        created_at,
                    ),
                )
                self._conn.execute(
                    "INSERT INTO prompts(project_id, agent_key, version, generation_meta, updated_at) VALUES(?, ?, ?, ?, ?) "
                    "ON CONFLICT(project_id, agent_key) DO UPDATE SET version = excluded.version, "
                    "generation_meta = excluded.generation_meta, updated_at = excluded.updated_at",
                    (project_id, agent_key, version, meta_json, created_at),
                )
            return version

    def get_current_prompt(self, project_id: str, agent_key: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT p.version AS current_version, p.generation_meta AS current_meta, p.updated_at AS prompt_updated_at, "
                "v.* FROM prompts p JOIN prompt_versions v ON v.project_id = p.project_id "
                "AND v.agent_key = p.agent_key AND v.version = p.version "
                "WHERE p.project_id = ? AND p.agent_key = ?",
                (project_id, agent_key),
            ).fetchone()
        if not row:
            return None
        return self._prompt_row(row, current=True)

    def list_current_prompts(self, project_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT p.version AS current_version, p.generation_meta AS current_meta, p.updated_at AS prompt_updated_at, "
                "v.* FROM prompts p JOIN prompt_versions v ON v.project_id = p.project_id "
                "AND v.agent_key = p.agent_key AND v.version = p.version WHERE p.project_id = ?",
                (project_id,),
            ).fetchall()
        return [self._prompt_row(row, current=True) for row in rows]

    def _prompt_row(self, row: sqlite3.Row, current: bool = True) -> dict:
        keys = row.keys()
        generation_meta = _loads(row["generation_meta"], {})
        if "current_meta" in keys:
            generation_meta = _loads(row["current_meta"], {}) or generation_meta
        return {
            "project_id": row["project_id"],
            "agent_key": row["agent_key"],
            "version": row["version"],
            "text": row["text"],
            "detail": row["detail"],
            "detail_label": row["detail_label"],
            "tokens": row["tokens"],
            "budget": row["budget"],
            "context_hash": row["context_hash"],
            "fingerprint": row["fingerprint"],
            "metadata_version": row["metadata_version"],
            "quality": _loads(row["quality"], {}),
            "source": _loads(row["source"], {}),
            "generation_meta": generation_meta,
            "change_id": row["change_id"],
            "created_at": row["created_at"],
            "is_current": current,
        }

    def get_prompt_version(self, project_id: str, agent_key: str, version: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM prompt_versions WHERE project_id = ? AND agent_key = ? AND version = ?",
                (project_id, agent_key, version),
            ).fetchone()
        return self._prompt_row(row, current=False) if row else None

    def list_prompt_versions(self, project_id: str, agent_key: str) -> list[dict]:
        """版本历史（不含正文），按 version 倒序。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, project_id, agent_key, version, detail, detail_label, tokens, budget, context_hash, "
                "fingerprint, metadata_version, quality, source, change_id, created_at, generation_meta "
                "FROM prompt_versions WHERE project_id = ? AND agent_key = ? ORDER BY version DESC",
                (project_id, agent_key),
            ).fetchall()
            current = self._conn.execute(
                "SELECT version FROM prompts WHERE project_id = ? AND agent_key = ?",
                (project_id, agent_key),
            ).fetchone()
        current_version = current["version"] if current else None
        items = []
        for row in rows:
            items.append(
                {
                    "version": row["version"],
                    "detail": row["detail"],
                    "detail_label": row["detail_label"],
                    "tokens": row["tokens"],
                    "budget": row["budget"],
                    "created_at": row["created_at"],
                    "source": _loads(row["source"], {}),
                    "quality": self._quality_brief(_loads(row["quality"], {})),
                    "change_id": row["change_id"],
                    "context_hash": row["context_hash"],
                    "metadata_version": row["metadata_version"],
                    "is_current": row["version"] == current_version,
                    "generation_meta": _loads(row["generation_meta"], {}),
                }
            )
        return items

    @staticmethod
    def _quality_brief(quality: dict) -> dict:
        return {
            "status": quality.get("status", "unknown"),
            "score": quality.get("score", 0),
        }

    # ------------------------------------------------------------------
    # 变更
    # ------------------------------------------------------------------
    def _change_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "seq": row["seq"],
            "status": row["status"],
            "created_at": row["created_at"],
            "from_version": row["from_version"],
            "to_version": row["to_version"],
            "summary": row["summary"],
            "note": row["note"],
            "changes": _loads(row["changes"], []),
            "changed_fields": _loads(row["changed_fields"], []),
            "impacted": _loads(row["impacted"], []),
            "resolved_agents": _loads(row["resolved_agents"], []),
            "resolved_at": row["resolved_at"],
        }

    def _next_change_id(self) -> str:
        seq = int(self._get_meta("change_seq") or "0") + 1
        self._set_meta("change_seq", str(seq))
        return f"CHG-{seq:04d}"

    def create_change(
        self,
        project_id: str,
        *,
        from_version: int,
        to_version: int,
        summary: str,
        changes: list[dict],
        changed_fields: list[str],
        impacted: list[dict],
        note: str = "",
        created_at: str | None = None,
    ) -> dict:
        created_at = created_at or now_iso()
        with self._lock:
            with self._conn:
                row = self._conn.execute(
                    "SELECT COALESCE(MAX(seq), 0) AS s FROM changes WHERE project_id = ?", (project_id,)
                ).fetchone()
                seq = int(row["s"]) + 1
                change_id = self._next_change_id()
                self._conn.execute(
                    "INSERT INTO changes(id, project_id, seq, status, created_at, from_version, to_version, summary, note, "
                    "changes, changed_fields, impacted, resolved_agents, resolved_at) VALUES(?, ?, ?, 'open', ?, ?, ?, ?, ?, ?, ?, ?, '[]', NULL)",
                    (
                        change_id,
                        project_id,
                        seq,
                        created_at,
                        from_version,
                        to_version,
                        summary,
                        note,
                        json.dumps(changes, ensure_ascii=False),
                        json.dumps(changed_fields, ensure_ascii=False),
                        json.dumps(impacted, ensure_ascii=False),
                    ),
                )
            return self.get_change(change_id)  # type: ignore[return-value]

    def get_change(self, change_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM changes WHERE id = ?", (change_id,)).fetchone()
            return self._change_row(row) if row else None

    def list_changes(self, project_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM changes WHERE project_id = ? ORDER BY seq DESC", (project_id,)
            ).fetchall()
            return [self._change_row(row) for row in rows]

    def open_change(self, project_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM changes WHERE project_id = ? AND status = 'open' ORDER BY seq DESC LIMIT 1",
                (project_id,),
            ).fetchone()
            return self._change_row(row) if row else None

    def latest_change(self, project_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM changes WHERE project_id = ? ORDER BY seq DESC LIMIT 1", (project_id,)
            ).fetchone()
            return self._change_row(row) if row else None

    def supersede_open_changes(self, project_id: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE changes SET status = 'superseded' WHERE project_id = ? AND status = 'open'",
                    (project_id,),
                )

    def mark_change_resolved(self, change_id: str, when: str | None = None) -> dict | None:
        """把变更置为 resolved（可能在最后一个 Agent 生成前调用，用于闭环复核语境）。"""
        when = when or now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE changes SET status = 'resolved', resolved_at = COALESCE(resolved_at, ?) WHERE id = ?",
                    (when, change_id),
                )
            return self.get_change(change_id)

    def reopen_change(self, change_id: str) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE changes SET status = 'open', resolved_at = NULL WHERE id = ?", (change_id,)
                )

    def rollback_resolved_agents(self, change_id: str, agent_keys: list[str]) -> dict | None:
        """生成失败时撤销本批预登记的 resolved_agents，并把变更重新打开。"""
        drop = set(agent_keys or [])
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE changes SET status = 'open', resolved_at = NULL WHERE id = ?", (change_id,)
                )
                row = self._conn.execute("SELECT * FROM changes WHERE id = ?", (change_id,)).fetchone()
                if not row:
                    return None
                change = self._change_row(row)
                impacted_keys = [item["agent_key"] for item in change["impacted"]]
                resolved = [key for key in impacted_keys if key in set(change["resolved_agents"]) and key not in drop]
                self._conn.execute(
                    "UPDATE changes SET resolved_agents = ? WHERE id = ?",
                    (json.dumps(resolved, ensure_ascii=False), change_id),
                )
            return self.get_change(change_id)

    def add_resolved_agent(self, change_id: str, agent_key: str, when: str | None = None) -> dict | None:
        """把 Agent 加入已重生成集合；若全部 impacted 完成则闭环。"""
        when = when or now_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM changes WHERE id = ?", (change_id,)).fetchone()
            if not row:
                return None
            change = self._change_row(row)
            resolved = list(change["resolved_agents"])
            if agent_key not in resolved:
                resolved.append(agent_key)
            impacted_keys = [item["agent_key"] for item in change["impacted"]]
            resolved = [key for key in impacted_keys if key in resolved]
            all_done = all(key in resolved for key in impacted_keys)
            status = "resolved" if all_done else change["status"]
            resolved_at = (when if all_done else change["resolved_at"])
            if change["status"] == "superseded":
                status = "superseded"
            with self._conn:
                self._conn.execute(
                    "UPDATE changes SET resolved_agents = ?, status = ?, resolved_at = ? WHERE id = ?",
                    (json.dumps(resolved, ensure_ascii=False), status, resolved_at, change_id),
                )
            return self.get_change(change_id)

    # ------------------------------------------------------------------
    # 反馈
    # ------------------------------------------------------------------
    def _feedback_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "agent_key": row["agent_key"],
            "rating": row["rating"],
            "outcome": row["outcome"],
            "issue_tags": _loads(row["issue_tags"], []),
            "comment": row["comment"],
            "prompt_version": row["prompt_version"],
            "created_at": row["created_at"],
        }

    def add_feedback(
        self,
        project_id: str,
        agent_key: str,
        rating: int,
        outcome: str,
        issue_tags: list[str],
        comment: str,
        prompt_version: int | None,
        created_at: str | None = None,
    ) -> dict:
        feedback_id = new_id("fb")
        created_at = created_at or now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO feedback(id, project_id, agent_key, rating, outcome, issue_tags, comment, prompt_version, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        feedback_id,
                        project_id,
                        agent_key,
                        rating,
                        outcome,
                        json.dumps(issue_tags, ensure_ascii=False),
                        comment,
                        prompt_version,
                        created_at,
                    ),
                )
            return self.get_feedback(feedback_id)  # type: ignore[return-value]

    def get_feedback(self, feedback_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM feedback WHERE id = ?", (feedback_id,)).fetchone()
            return self._feedback_row(row) if row else None

    def list_feedback(self, project_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM feedback WHERE project_id = ? ORDER BY created_at DESC, rowid DESC",
                (project_id,),
            ).fetchall()
            return [self._feedback_row(row) for row in rows]

    # ------------------------------------------------------------------
    # v2：运行账本（runs / run_steps）
    # ------------------------------------------------------------------
    def _run_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "kind": row["kind"],
            "trigger": row["trigger"],
            "status": row["status"],
            "change_id": row["change_id"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_ms": row["duration_ms"],
            "summary": row["summary"],
            "error": row["error"],
            "counts": _loads(row["counts"], {}),
        }

    def create_run(
        self,
        run_id: str,
        project_id: str,
        kind: str,
        trigger: str,
        started_at: str,
        change_id: str | None = None,
    ) -> dict:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO ai_runs(id, project_id, kind, trigger, status, change_id, started_at, "
                    "finished_at, duration_ms, summary, error, counts) VALUES(?, ?, ?, ?, 'running', ?, ?, NULL, 0, '', NULL, '{}')",
                    (run_id, project_id, kind, trigger, change_id, started_at),
                )
        return self.get_run(run_id)  # type: ignore[return-value]

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        finished_at: str,
        duration_ms: int,
        summary: str = "",
        error: str | None = None,
        counts: dict | None = None,
    ) -> dict | None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE ai_runs SET status = ?, finished_at = ?, duration_ms = ?, summary = ?, error = ?, counts = ? WHERE id = ?",
                    (
                        status,
                        finished_at,
                        int(duration_ms),
                        summary,
                        error,
                        json.dumps(counts or {}, ensure_ascii=False),
                        run_id,
                    ),
                )
        return self.get_run(run_id)

    def set_run_change(self, run_id: str, change_id: str | None) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE ai_runs SET change_id = ? WHERE id = ?", (change_id, run_id))

    def add_run_step(
        self,
        run_id: str,
        *,
        seq: int,
        agent_key: str,
        agent_id: str = "",
        agent_name: str = "",
        agent_glyph: str = "",
        stage: str = "",
        stage_label: str = "",
        stage_verb: str = "",
        status: str = "success",
        started_at: str,
        finished_at: str,
        duration_ms: int = 0,
        prompt_version: int | None = None,
        tokens: int | None = None,
        budget: int | None = None,
        source: dict | None = None,
        error: str | None = None,
        skip_reason: str | None = None,
        summary: str = "",
        tool_calls: list[dict] | None = None,
    ) -> None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO ai_run_steps(run_id, seq, agent_key, agent_id, agent_name, agent_glyph, stage, stage_label, "
                    "stage_verb, status, started_at, finished_at, duration_ms, prompt_version, tokens, budget, source, error, "
                    "skip_reason, summary, tool_calls) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        run_id,
                        seq,
                        agent_key,
                        agent_id,
                        agent_name,
                        agent_glyph,
                        stage,
                        stage_label,
                        stage_verb,
                        status,
                        started_at,
                        finished_at,
                        int(duration_ms),
                        prompt_version,
                        tokens,
                        budget,
                        json.dumps(source, ensure_ascii=False) if source is not None else None,
                        error,
                        skip_reason,
                        summary,
                        json.dumps(tool_calls or [], ensure_ascii=False),
                    ),
                )

    def _run_step_row(self, row: sqlite3.Row) -> dict:
        return {
            "seq": row["seq"],
            "agent_key": row["agent_key"],
            "agent_id": row["agent_id"],
            "agent_name": row["agent_name"],
            "agent_glyph": row["agent_glyph"],
            "stage": row["stage"],
            "stage_label": row["stage_label"],
            "stage_verb": row["stage_verb"],
            "status": row["status"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "duration_ms": row["duration_ms"],
            "prompt_version": row["prompt_version"],
            "tokens": row["tokens"],
            "budget": row["budget"],
            "source": _loads(row["source"], None),
            "error": row["error"],
            "skip_reason": row["skip_reason"],
            "summary": row["summary"],
            "tool_calls": _loads(row["tool_calls"], []),
        }

    def get_run(self, run_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM ai_runs WHERE id = ?", (run_id,)).fetchone()
            if not row:
                return None
            run = self._run_row(row)
            steps = self._conn.execute(
                "SELECT * FROM ai_run_steps WHERE run_id = ? ORDER BY seq ASC, id ASC", (run_id,)
            ).fetchall()
            run["steps"] = [self._run_step_row(step) for step in steps]
            return run

    def list_runs(
        self,
        project_id: str,
        *,
        limit: int = 20,
        kind: str | None = None,
        trigger: str | None = None,
    ) -> tuple[int, list[dict]]:
        where = ["project_id = ?"]
        params: list = [project_id]
        if kind:
            where.append("kind = ?")
            params.append(kind)
        if trigger:
            where.append("trigger = ?")
            params.append(trigger)
        clause = " AND ".join(where)
        with self._lock:
            total = int(
                self._conn.execute(f"SELECT COUNT(*) AS c FROM ai_runs WHERE {clause}", params).fetchone()["c"]
            )
            rows = self._conn.execute(
                f"SELECT * FROM ai_runs WHERE {clause} ORDER BY started_at DESC, rowid DESC LIMIT ?",
                [*params, int(limit)],
            ).fetchall()
            return total, [self._run_row(row) for row in rows]

    # ------------------------------------------------------------------
    # v2：工坊 Agent（会话 / 消息 / 待确认动作）
    # ------------------------------------------------------------------
    def _assistant_session_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _assistant_message_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "role": row["role"],
            "content": row["content"],
            "quick_replies": _loads(row["quick_replies"], []),
            "meta": _loads(row["meta"], {}),
            "created_at": row["created_at"],
        }

    def _action_row(self, row: sqlite3.Row) -> dict:
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "project_id": row["project_id"],
            "message_id": row["message_id"],
            "tool": row["tool"],
            "title": row["title"],
            "summary": row["summary"],
            "risk": row["risk"],
            "state": row["state"],
            "decision": row["decision"],
            "payload": _loads(row["payload"], {}),
            "result": _loads(row["result"], None),
            "error": row["error"],
            "run_id": row["run_id"],
            "created_at": row["created_at"],
            "decided_at": row["decided_at"],
        }

    def get_assistant_session(self, project_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM assistant_sessions WHERE project_id = ?", (project_id,)
            ).fetchone()
            return self._assistant_session_row(row) if row else None

    def get_assistant_session_by_id(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM assistant_sessions WHERE id = ?", (session_id,)).fetchone()
            return self._assistant_session_row(row) if row else None

    def create_assistant_session(self, project_id: str, at: str | None = None) -> dict:
        at = at or now_iso()
        session_id = new_id("as")
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO assistant_sessions(id, project_id, created_at, updated_at) VALUES(?, ?, ?, ?)",
                    (session_id, project_id, at, at),
                )
            return self.get_assistant_session_by_id(session_id)  # type: ignore[return-value]

    def touch_assistant_session(self, session_id: str, at: str | None = None) -> None:
        at = at or now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute("UPDATE assistant_sessions SET updated_at = ? WHERE id = ?", (at, session_id))

    def delete_assistant_session(self, project_id: str) -> bool:
        with self._lock:
            with self._conn:
                session = self._conn.execute(
                    "SELECT id FROM assistant_sessions WHERE project_id = ?", (project_id,)
                ).fetchone()
                if not session:
                    return False
                session_id = session["id"]
                self._conn.execute("DELETE FROM assistant_messages WHERE session_id = ?", (session_id,))
                self._conn.execute("DELETE FROM assistant_actions WHERE session_id = ?", (session_id,))
                self._conn.execute("DELETE FROM assistant_sessions WHERE id = ?", (session_id,))
            return True

    def list_assistant_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM assistant_messages WHERE session_id = ? ORDER BY created_at ASC, rowid ASC",
                (session_id,),
            ).fetchall()
            return [self._assistant_message_row(row) for row in rows]

    def add_assistant_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        quick_replies: list[str] | None = None,
        meta: dict | None = None,
        message_id: str | None = None,
        created_at: str | None = None,
    ) -> dict:
        message_id = message_id or new_id("msg")
        created_at = created_at or now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO assistant_messages(id, session_id, role, content, quick_replies, meta, created_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?)",
                    (
                        message_id,
                        session_id,
                        role,
                        content,
                        json.dumps(quick_replies or [], ensure_ascii=False),
                        json.dumps(meta or {}, ensure_ascii=False),
                        created_at,
                    ),
                )
        return self.get_assistant_message(message_id)  # type: ignore[return-value]

    def get_assistant_message(self, message_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM assistant_messages WHERE id = ?", (message_id,)).fetchone()
            return self._assistant_message_row(row) if row else None

    def list_actions(self, project_id: str, *, session_id: str | None = None, state: str | None = None) -> list[dict]:
        where = ["project_id = ?"]
        params: list = [project_id]
        if session_id:
            where.append("session_id = ?")
            params.append(session_id)
        if state:
            where.append("state = ?")
            params.append(state)
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM assistant_actions WHERE {' AND '.join(where)} ORDER BY created_at ASC, rowid ASC",
                params,
            ).fetchall()
            return [self._action_row(row) for row in rows]

    def get_action(self, action_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM assistant_actions WHERE id = ?", (action_id,)).fetchone()
            return self._action_row(row) if row else None

    def create_action(
        self,
        *,
        session_id: str,
        project_id: str,
        tool: str,
        title: str,
        summary: str,
        payload: dict,
        risk: str = "medium",
        message_id: str = "",
        action_id: str | None = None,
        created_at: str | None = None,
    ) -> dict:
        action_id = action_id or new_id("act")
        created_at = created_at or now_iso()
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "INSERT INTO assistant_actions(id, session_id, project_id, message_id, tool, title, summary, risk, state, "
                    "decision, payload, result, error, run_id, created_at, decided_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, NULL, NULL, NULL, ?, NULL)",
                    (
                        action_id,
                        session_id,
                        project_id,
                        message_id,
                        tool,
                        title,
                        summary,
                        risk,
                        json.dumps(payload, ensure_ascii=False),
                        created_at,
                    ),
                )
        return self.get_action(action_id)  # type: ignore[return-value]

    def cancel_pending_actions(
        self,
        project_id: str,
        tool: str | None = None,
        *,
        when: str | None = None,
        except_id: str | None = None,
    ) -> int:
        """把旧的待确认动作置为已取消（同一工具的新草案会取代旧草案）。"""
        sql = "UPDATE assistant_actions SET state = 'cancelled', decided_at = ? WHERE project_id = ? AND state = 'pending'"
        params: list = [when or now_iso(), project_id]
        if tool:
            sql += " AND tool = ?"
            params.append(tool)
        if except_id:
            sql += " AND id <> ?"
            params.append(except_id)
        with self._lock:
            with self._conn:
                cur = self._conn.execute(sql, params)
                return int(cur.rowcount or 0)

    def attach_actions_to_message(self, message_id: str, action_ids: list[str]) -> None:
        """消息先写、动作后建时，把 action_ids 回填到消息 meta。"""
        if not action_ids:
            return
        with self._lock:
            with self._conn:
                row = self._conn.execute("SELECT meta FROM assistant_messages WHERE id = ?", (message_id,)).fetchone()
                if not row:
                    return
                meta = _loads(row["meta"], {})
                existing = list(meta.get("action_ids") or [])
                for aid in action_ids:
                    if aid not in existing:
                        existing.append(aid)
                meta["action_ids"] = existing
                self._conn.execute(
                    "UPDATE assistant_messages SET meta = ? WHERE id = ?",
                    (json.dumps(meta, ensure_ascii=False), message_id),
                )

    def claim_action(self, action_id: str, decision: str, at: str | None = None) -> tuple[dict | None, bool]:
        """原子认领 pending 动作。返回 (action, claimed)。

        - cancel：直接置 cancelled；apply：先置 applying 再执行。
        - 并发下仅一个请求能 claim 成功；其余得到 claimed=False 与当前动作。
        """
        at = at or now_iso()
        with self._lock:
            row = self._conn.execute("SELECT * FROM assistant_actions WHERE id = ?", (action_id,)).fetchone()
            if not row:
                return None, False
            if row["state"] != "pending":
                return self._action_row(row), False
            new_state = "cancelled" if decision == "cancel" else "applying"
            with self._conn:
                cur = self._conn.execute(
                    "UPDATE assistant_actions SET state = ?, decision = ?, decided_at = ? WHERE id = ? AND state = 'pending'",
                    (new_state, decision, at, action_id),
                )
            return self.get_action(action_id), cur.rowcount == 1

    def finish_action(
        self,
        action_id: str,
        *,
        state: str,
        result: dict | None = None,
        error: str | None = None,
        run_id: str | None = None,
        decided_at: str | None = None,
    ) -> dict | None:
        with self._lock:
            with self._conn:
                self._conn.execute(
                    "UPDATE assistant_actions SET state = ?, result = ?, error = ?, run_id = COALESCE(?, run_id), "
                    "decided_at = COALESCE(decided_at, ?) WHERE id = ?",
                    (
                        state,
                        json.dumps(result, ensure_ascii=False) if result is not None else None,
                        error,
                        run_id,
                        decided_at or now_iso(),
                        action_id,
                    ),
                )
        return self.get_action(action_id)

    def pending_action_count(self, project_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS c FROM assistant_actions WHERE project_id = ? AND state = 'pending'",
                (project_id,),
            ).fetchone()
            return int(row["c"])
