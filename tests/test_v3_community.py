"""V3 社区模块测试：``app/community.py``。

覆盖：发布/upsert、自动 README、可见性、列表搜索/标签/排序/分页/mine、
详情权限、Star 幂等与计数、Fork 完整复制、成果增删、附件上传/读取/路径穿越/
大小与 MIME、作者删除与管理员下架、README 纯函数。

运行：``python -m unittest tests.test_v3_community -v``
"""

from __future__ import annotations

import base64
import copy
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import community, registry, secure, services
from app.errors import ApiError
from app.store import Store, new_id, now_iso


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _ids(payload: dict) -> list[str]:
    return [item["id"] for item in payload["items"]]


class CommunityTestBase(unittest.TestCase):
    """临时 Store + 临时 DATA_DIR；用户直接 SQL 写入，不依赖其他 V3 模块。"""

    USERS = [
        ("u_owner", "林晓雨", "lin.xiaoyu@example.edu.cn", "user", "#C4472D", "课程项目作者"),
        ("u_other", "陈同学", "chen@example.edu.cn", "user", "#2F6BFF", "前端爱好者"),
        ("u_admin", "管理员", "admin@example.com", "admin", "#7A5AF8", "社区管理员"),
        ("u_editor", "苏编辑", "su@example.com", "user", "#2E7D5B", "课程助教"),
        ("u_third", "周同学", "zhou@example.edu.cn", "user", "#E08A1E", "设计同学"),
        ("u_f1", "用户F1", "f1@example.com", "user", "#101010", ""),
        ("u_f2", "用户F2", "f2@example.com", "user", "#202020", ""),
        ("u_f3", "用户F3", "f3@example.com", "user", "#303030", ""),
        ("u_f4", "用户F4", "f4@example.com", "user", "#404040", ""),
        ("u_f5", "用户F5", "f5@example.com", "user", "#505050", ""),
        ("u_f6", "用户F6", "f6@example.com", "user", "#606060", ""),
    ]

    def setUp(self) -> None:
        self._tmp = tempfile.mkdtemp(prefix="zc-community-")
        self.root = Path(self._tmp)
        self._old_data_dir = secure.DATA_DIR
        self.data_dir = self.root / "data"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        secure.DATA_DIR = self.data_dir
        self.store = Store(self.root / "community.db")
        self._seed_users()

    def tearDown(self) -> None:
        try:
            self.store.close()
        except Exception:  # noqa: BLE001
            pass
        secure.DATA_DIR = self._old_data_dir
        shutil.rmtree(self._tmp, ignore_errors=True)

    # ------------------------------------------------------------------ 用户 / 项目 helper

    def _seed_users(self) -> None:
        for uid, name, email, role, color, bio in self.USERS:
            self.store._conn.execute(
                "INSERT INTO users(id, name, email, password_hash, role, status, credits, "
                "avatar_color, bio, settings, created_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    uid,
                    name,
                    email,
                    "x",
                    role,
                    "active",
                    100,
                    color,
                    bio,
                    "{}",
                    "2026-01-01T00:00:00+00:00",
                ),
            )
        self.store._conn.commit()

    def _u(self, uid: str) -> dict:
        row = self.store._conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(row) if row else None

    def _add_member(self, pid: str, uid: str, role: str) -> None:
        existing = self.store._conn.execute(
            "SELECT 1 FROM project_members WHERE project_id = ? AND user_id = ?", (pid, uid)
        ).fetchone()
        if existing:
            return
        self.store.add_project_member(pid, uid, role, invited_by="u_owner")

    def _project_data(self, name: str, description: str | None = None) -> dict:
        return {
            "name": name,
            "project_type": "course",
            "course_profile": "software_engineering",
            "description": description
            or "校园二手书交易平台：让闲置课本在同学之间流动起来，联系 lin.xiaoyu@example.edu.cn。",
            "target_users": "在校本科生与研究生",
            "scope": "发布、检索、下单、评价",
            "entities": "用户、教材、订单、评价",
            "frontend_stack": "vue",
            "backend_stack": "fastapi",
            "database": "sqlite",
            "team_size": 4,
            "planned_weeks": 12,
            "elapsed_weeks": 3,
            "percent_complete": 40,
            "compliance": "course",
            "sensitivity_level": "internal",
            "raw_notes": "宿舍 3-201，手机 13800138000，身份证 110101199001011234",
            "extra_requirements": "优先保证数据安全，联系 13900139000",
        }

    def _make_project(
        self,
        owner: str = "u_owner",
        name: str = "校园二手书交易平台",
        *,
        prompts: int = 13,
        description: str | None = None,
        **overrides,
    ) -> dict:
        pid = new_id("p")
        code = self.store.next_project_code()
        data = self._project_data(name, description)
        data.update(overrides)
        settings = services.normalize_settings(None, {"detail_level": "standard", "token_budget": 4000})
        self.store.create_project(pid, code, data, settings, "2026-01-01T00:00:00+00:00", user_id=owner)
        if prompts:
            self._add_prompts(pid, prompts)
        return self.store.get_project(pid)

    def _update_project_data(self, pid: str, **fields) -> None:
        project = self.store.get_project(pid)
        data = dict(project["data"])
        data.update(fields)
        self.store.update_project(pid, data, project["settings"], project["metadata_version"], now_iso())

    def _save_prompt(
        self,
        pid: str,
        key: str,
        text: str,
        *,
        tokens: int = 200,
        quality: dict | None = None,
        source: dict | None = None,
        generation_meta: dict | None = None,
    ) -> None:
        self.store.save_prompt(
            pid,
            key,
            text=text,
            detail="standard",
            detail_label="标准",
            tokens=tokens,
            budget=4000,
            context_hash="hash-" + key,
            fingerprint="fp-" + key,
            metadata_version=1,
            quality=quality or {"status": "pass", "score": 80, "issues": []},
            source=source or {"provider": "sandbox", "model": "demo-model", "mode": "demo"},
            generation_meta=generation_meta or {"source": "generator", "version": 1},
            created_at=now_iso(),
        )

    def _add_prompts(self, pid: str, count: int = 13) -> None:
        for i, key in enumerate(registry.AGENT_ORDER[:count]):
            agent = registry.AGENTS[key]
            self._save_prompt(
                pid,
                key,
                f"# {agent['name']} 提示词\n\n这是第 {i + 1} 条提示词，用于{agent['name']}。",
                tokens=120 + i,
                quality={"status": "pass", "score": 80 + i, "issues": []},
            )

    def _add_execution(
        self,
        pid: str,
        agent_key: str = "diagrams",
        *,
        status: str = "done",
        output: str = "执行输出",
        uid: str = "u_owner",
    ) -> str:
        eid = new_id("ex")
        now = now_iso()
        agent = registry.AGENTS.get(agent_key) or {}
        self.store._conn.execute(
            "INSERT INTO ai_executions(id, project_id, user_id, agent_key, agent_name, prompt_version, "
            "prompt_text, instruction, provider, model, source, status, output, created_at, started_at, "
            "finished_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                eid,
                pid,
                uid,
                agent_key,
                agent.get("name", agent_key),
                1,
                "提示词",
                "指令",
                "sandbox",
                "demo-model",
                "demo",
                status,
                output,
                now,
                now,
                now,
            ),
        )
        self.store._conn.commit()
        return eid

    # ------------------------------------------------------------------ 社区 helper

    def _publish(self, pid: str, uid: str = "u_owner", **overrides) -> dict:
        body = {
            "title": "校园二手书交易平台",
            "tagline": "让闲置课本流动起来",
            "tags": ["课程项目", "Vue 3"],
            "visibility": "public",
            "license": "MIT",
        }
        body.update(overrides)
        return community.publish(self.store, uid, pid, body)

    def _add_artifact(self, uid: str, sid: str, **body) -> dict:
        return community.add_artifact(self.store, uid, sid, body)["artifact"]

    def _upload(
        self,
        uid: str,
        sid: str,
        filename: str = "说明.txt",
        data: bytes = b"hello community",
        mime: str | None = "text/plain",
    ) -> dict:
        body = {"filename": filename, "data_b64": _b64(data)}
        if mime is not None:
            body["mime"] = mime
        return community.upload_asset(self.store, uid, sid, body)["asset"]

    def _add_stars(self, sid: str, uids: list[str]) -> None:
        now = now_iso()
        for uid in uids:
            self.store._conn.execute(
                "INSERT OR IGNORE INTO showcase_stars(showcase_id, user_id, created_at) VALUES(?, ?, ?)",
                (sid, uid, now),
            )
        self.store._conn.commit()

    def _add_forks(self, sid: str, uids: list[str]) -> None:
        now = now_iso()
        for uid in uids:
            pid = f"p_fake_{uid}"
            self.store._conn.execute(
                "INSERT OR IGNORE INTO projects(id, code, data, settings, user_id, created_at, updated_at) "
                "VALUES(?, ?, ?, ?, ?, ?, ?)",
                (pid, f"ZC-FK{uid[-3:].upper()}", '{"name": "Fake Fork 项目"}', "{}", uid, now, now),
            )
            self.store._conn.execute(
                "INSERT OR IGNORE INTO showcase_forks(id, showcase_id, user_id, project_id, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (new_id("fk"), sid, uid, pid, now),
            )
        self.store._conn.commit()

    def _set_times(
        self,
        sid: str,
        *,
        created: str | None = None,
        updated: str | None = None,
        published: str | None = None,
    ) -> None:
        sets: list[str] = []
        params: list = []
        for col, val in (("created_at", created), ("updated_at", updated), ("published_at", published)):
            if val is not None:
                sets.append(f"{col} = ?")
                params.append(val)
        if sets:
            self.store._conn.execute(f"UPDATE showcases SET {', '.join(sets)} WHERE id = ?", (*params, sid))
            self.store._conn.commit()

    def _count(self, table: str, where: str = "", params: tuple = ()) -> int:
        sql = f"SELECT COUNT(*) AS c FROM {table}"
        if where:
            sql += " WHERE " + where
        row = self.store._conn.execute(sql, params).fetchone()
        return int(row["c"]) if row else 0

    # ------------------------------------------------------------------ 断言 helper

    def _api_error(self, fn, *args, **kwargs) -> ApiError:
        with self.assertRaises(ApiError) as ctx:
            fn(*args, **kwargs)
        return ctx.exception

    def _assert_error(self, err: ApiError, code: str, status: int, field: str | None = None) -> None:
        self.assertEqual(err.code, code, msg=f"unexpected error code: {err.code} / {err.message}")
        self.assertEqual(err.status, status, msg=f"unexpected status for {err.code}: {err.status}")
        if field is not None:
            fields = [d.get("field") for d in (err.details or []) if isinstance(d, dict)]
            self.assertIn(field, fields, msg=f"expected field {field!r} in {fields!r}")

    # ------------------------------------------------------------------ 目录数据

    def _seed_catalog(self) -> dict[str, dict]:
        """A/B/C/D 四件公开作品 + star/fork 关系（用于列表搜索/排序/分页测试）。"""
        specs = [
            ("A", "u_owner", "校园二手书交易平台", "让闲置课本流动起来", ["课程项目", "Vue 3"], "循环经济与教材复用", "2026-01-10T08:00:00+00:00"),
            ("B", "u_other", "智能课表助手", "课表自动同步与提醒", ["课程项目", "AI"], "支持声纹识别的课表助手", "2026-03-10T08:00:00+00:00"),
            ("C", "u_editor", "实验室设备预约", "设备借用不再排队", ["效率工具"], "实验室设备在线预约与归还提醒", "2026-02-10T08:00:00+00:00"),
            ("D", "u_third", "100% 社团报名", "社团招新报名与面试安排", ["效率工具"], "社团招新系统", "2026-04-10T08:00:00+00:00"),
        ]
        shows: dict[str, dict] = {}
        for label, owner, title, tagline, tags, readme_hint, created in specs:
            p = self._make_project(owner=owner, name=title)
            s = self._publish(
                p["id"],
                uid=owner,
                title=title,
                tagline=tagline,
                tags=tags,
                readme=f"# {title}\n\n{readme_hint}。",
            )["showcase"]
            self._set_times(s["id"], created=created, updated=created, published=created)
            shows[label] = s
        self._add_stars(shows["B"]["id"], ["u_f1", "u_f2", "u_f3", "u_f4", "u_f5"])
        self._add_stars(shows["A"]["id"], ["u_f1", "u_f2"])
        self._add_stars(shows["C"]["id"], ["u_f1", "u_f2"])
        self._add_forks(shows["C"]["id"], ["u_f1", "u_f2", "u_f3"])
        self._add_forks(shows["A"]["id"], ["u_f4"])
        return shows


# ===========================================================================
# 发布 / 更新 / 刷新
# ===========================================================================


class PublishTests(CommunityTestBase):
    def test_publish_creates_snapshot_and_auto_readme(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]

        # 基本字段
        self.assertEqual(s["project_id"], p["id"])
        self.assertEqual(s["title"], "校园二手书交易平台")
        self.assertEqual(s["tagline"], "让闲置课本流动起来")
        self.assertEqual(s["summary"], "让闲置课本流动起来")
        self.assertEqual(s["tags"], ["课程项目", "Vue 3"])
        self.assertEqual(s["visibility"], "public")
        self.assertEqual(s["status"], "published")
        self.assertIsNotNone(s["published_at"])
        self.assertEqual(s["license"], "MIT")
        self.assertEqual(s["author"], {"id": "u_owner", "name": "林晓雨", "avatar_color": "#C4472D", "bio": "课程项目作者"})
        self.assertNotIn("email", s["author"])
        self.assertEqual(s["stars"], 0)
        self.assertEqual(s["forks"], 0)
        self.assertEqual(s["prompt_count"], 13)
        self.assertEqual(s["artifact_count"], 0)
        self.assertEqual(s["artifacts"], [])
        self.assertEqual(s["assets"], [])

        # 权限标记（作者本人）
        self.assertTrue(s["is_author"])
        self.assertTrue(s["is_mine"])
        self.assertTrue(s["mine"])
        self.assertTrue(s["can_edit"])
        self.assertTrue(s["can_delete"])
        self.assertTrue(s["can_star"])
        self.assertFalse(s["can_fork"])
        self.assertFalse(s["starred"])
        self.assertFalse(s["forked"])
        self.assertEqual(s["forked_from_project_id"], "")
        self.assertIsNone(s["forked_from"])
        self.assertIsNone(s["source_showcase"])

        # 自动 README：纯中文 Markdown、含完整 13 条提示词清单、脱敏
        self.assertTrue(s["readme_auto"])
        self.assertEqual(s["readme"], s["readme_md"])
        self.assertEqual(s["readme"], s["readme"])
        self.assertIn("# 校园二手书交易平台", s["readme"])
        self.assertIn("## 提示词清单", s["readme"])
        self.assertIn("共 13/13 条提示词已生成", s["readme"])
        self.assertIn("## 五阶段", s["readme"])
        self.assertIn("## 使用与致谢", s["readme"])
        self.assertIn("l***@example.edu.cn", s["readme"])
        self.assertNotIn("lin.xiaoyu@example.edu.cn", s["readme"])
        self.assertLessEqual(len(s["readme"]), 6000)

        # 提示词快照：13 条完整字段、按顺序、version=1
        prompts = s["prompts"]
        self.assertEqual(len(prompts), 13)
        self.assertEqual([x["position"] for x in prompts], list(range(13)))
        for i, item in enumerate(prompts):
            key = registry.AGENT_ORDER[i]
            agent = registry.AGENTS[key]
            self.assertEqual(item["agent_key"], key)
            self.assertEqual(item["agent_name"], agent["name"])
            self.assertEqual(item["glyph"], agent["glyph"])
            self.assertEqual(item["stage"], agent["stage"])
            self.assertEqual(item["stage_label"], registry.STAGES_BY_KEY[agent["stage"]]["label"])
            self.assertEqual(item["version"], 1)
            self.assertEqual(item["tokens"], 120 + i)
            self.assertEqual(item["detail_key"], "standard")
            self.assertTrue(item["detail_label"])
            self.assertIn("通过", item["quality"])
            self.assertIn(str(80 + i), item["quality"])
            self.assertIn("sandbox", item["source"])
            self.assertIn("demo-model", item["source"])
            self.assertIn(agent["name"], item["text"])
            self.assertTrue(item["title"])

        # project_snapshot：公开白名单，不含 data/settings 原文
        snap = s["project_snapshot"]
        self.assertEqual(snap["code"], p["code"])
        self.assertEqual(snap["name"], "校园二手书交易平台")
        self.assertEqual(snap["stage"]["key"], "retro")
        self.assertEqual(snap["stage"]["label"], registry.STAGES_BY_KEY["retro"]["label"])
        self.assertEqual(snap["progress"]["generated"], 13)
        self.assertEqual(snap["progress"]["total"], 13)
        self.assertEqual(snap["progress"]["percent"], 40)
        self.assertEqual(snap["prompt_count"], 13)
        self.assertIsInstance(snap["tech_stack"], list)
        self.assertNotIn("data", snap)
        self.assertNotIn("settings", snap)

        # 任何位置都不得出现敏感原文 / 排除字段
        blob = json.dumps(s, ensure_ascii=False)
        for leak in (
            "lin.xiaoyu@example.edu.cn",
            "13800138000",
            "110101199001011234",
            "13900139000",
            "3-201",
            "raw_notes",
            "extra_requirements",
        ):
            self.assertNotIn(leak, blob)

        # DB 计数与快照一致
        self.assertEqual(self._count("showcase_prompts", "showcase_id = ?", (s["id"],)), 13)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (s["id"],)), 0)
        row = self.store._conn.execute("SELECT * FROM showcases WHERE id = ?", (s["id"],)).fetchone()
        self.assertEqual(row["owner_id"], "u_owner")
        self.assertEqual(row["artifact_count"], 0)
        self.assertEqual(row["prompt_count"], 13)
        self.assertEqual(row["readme_auto"], 1)

    def test_publish_aliases_and_trim(self) -> None:
        p = self._make_project()
        s = community.publish(
            self.store,
            "u_owner",
            p["id"],
            {
                "title": "  带空格标题  ",
                "summary": "  用 summary 作为摘要  ",
                "tags": [" #校园 ", "校园", "Vue 3", "vue 3", "", "AI"],
                "readme_md": "# 手写 README\n\n这是作者手写的内容。",
                "license": "Apache-2.0",
            },
        )["showcase"]
        self.assertEqual(s["title"], "带空格标题")
        self.assertEqual(s["tagline"], "用 summary 作为摘要")
        self.assertEqual(s["summary"], "用 summary 作为摘要")
        self.assertEqual(s["tags"], ["校园", "Vue 3", "vue 3", "AI"])
        self.assertEqual(s["readme"], "# 手写 README\n\n这是作者手写的内容。")
        self.assertEqual(s["readme"], s["readme_md"])
        self.assertFalse(s["readme_auto"])
        self.assertEqual(s["license"], "Apache-2.0")
        self.assertEqual(s["visibility"], "public")
        self.assertIsNotNone(s["published_at"])

    def test_publish_defaults(self) -> None:
        p = self._make_project(owner="u_other", name="一个只有默认值的项目")
        s = community.publish(self.store, "u_other", p["id"], {})["showcase"]
        self.assertEqual(s["title"], "一个只有默认值的项目")
        self.assertEqual(s["tags"], [])
        self.assertEqual(s["visibility"], "public")
        self.assertEqual(s["status"], "published")
        self.assertEqual(s["license"], community.DEFAULT_LICENSE)
        self.assertTrue(s["readme_auto"])
        self.assertIn("# 一个只有默认值的项目", s["readme"])
        self.assertIn("共 13/13 条提示词已生成", s["readme"])
        # tagline 默认从脱敏 description 派生
        self.assertIn("校园二手书交易平台", s["tagline"])
        self.assertNotIn("lin.xiaoyu@example.edu.cn", s["tagline"])

    def test_publish_validation(self) -> None:
        p = self._make_project()
        cases = [
            ({"title": "x"}, "title"),
            ({"title": "x" * 61}, "title"),
            ({"title": 123}, "title"),
            ({"tagline": "x" * 201}, "tagline"),
            ({"tags": ["标签"] * 6}, "tags"),
            ({"tags": ["x" * 13]}, "tags"),
            ({"tags": "标签"}, "tags"),
            ({"tags": [123]}, "tags"),
            ({"readme": "x" * 20001}, "readme"),
            ({"license": "x" * 61}, "license"),
            ({"visibility": "secret"}, "visibility"),
            ({"title": "好标题", "tags": ["a"] * 6}, "tags"),
        ]
        for body, field in cases:
            err = self._api_error(community.publish, self.store, "u_owner", p["id"], body)
            self._assert_error(err, "VALIDATION_FAILED", 422, field=field)
            # 校验失败不得落库
            self.assertEqual(self._count("showcases"), 0, msg=f"case {body!r} should not create showcase")
        # 空 body 是合法的（全部走默认）；显式空标题 / 空 tagline 长度校验
        err = self._api_error(community.publish, self.store, "u_owner", p["id"], {"title": ""})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="title")
        # 不存在的项目
        err = self._api_error(community.publish, self.store, "u_owner", "p_missing", {"title": "合法标题"})
        self._assert_error(err, "NOT_FOUND", 404)
        # 未登录
        err = self._api_error(community.publish, self.store, "", p["id"], {"title": "合法标题"})
        self._assert_error(err, "UNAUTHENTICATED", 401)

    def test_publish_permissions_owner_member_admin(self) -> None:
        # 所有带写权限的角色发布后，author/owner 归项目 owner
        p = self._make_project(owner="u_owner", name="跨用户协作项目")
        self._add_member(p["id"], "u_editor", "editor")
        self._add_member(p["id"], "u_third", "viewer")

        s1 = self._publish(p["id"])["showcase"]
        self.assertEqual(s1["author"]["id"], "u_owner")
        self.assertEqual(s1["author"]["name"], "林晓雨")
        sid = s1["id"]
        t0 = s1["published_at"]

        # 无权限：陌生人、viewer
        err = self._api_error(community.publish, self.store, "u_other", p["id"], {"title": "越权发布"})
        self._assert_error(err, "FORBIDDEN", 403)
        err = self._api_error(community.publish, self.store, "u_third", p["id"], {"title": "越权发布"})
        self._assert_error(err, "FORBIDDEN", 403)

        # editor 可代发布；upsert 保持 owner=项目 owner
        s2 = self._publish(
            p["id"], uid="u_editor", title="编辑代发布标题", readme="编辑手写说明", tags=["课程项目"]
        )["showcase"]
        self.assertEqual(s2["id"], sid)
        row = self.store._conn.execute("SELECT owner_id FROM showcases WHERE id = ?", (sid,)).fetchone()
        self.assertEqual(row["owner_id"], "u_owner")
        self.assertEqual(s2["author"]["id"], "u_owner")
        self.assertEqual(s2["author"]["name"], "林晓雨")
        self.assertNotIn("project_id", s2)  # project_id 仅 owner/admin 可见
        self.assertEqual(s2["title"], "编辑代发布标题")
        self.assertFalse(s2["readme_auto"])
        self.assertEqual(s2["readme"], "编辑手写说明")
        self.assertEqual(s2["published_at"], t0)
        self._assert_error(
            self._api_error(community.publish, self.store, "u_editor", p["id"], {"title": "x"}),
            "VALIDATION_FAILED",
            422,
            field="title",
        )

        # 管理员可代发布（归项目 owner）
        s3 = self._publish(p["id"], uid="u_admin", title="管理员代发布")["showcase"]
        self.assertEqual(s3["id"], sid)
        self.assertEqual(s3["author"]["id"], "u_owner")
        row = self.store._conn.execute("SELECT owner_id FROM showcases WHERE id = ?", (sid,)).fetchone()
        self.assertEqual(row["owner_id"], "u_owner")
        self.assertEqual(s3["title"], "管理员代发布")
        self.assertEqual(s3["published_at"], t0)

        # 管理员发布他人项目：owner 是该项目的 owner
        p3 = self._make_project(owner="u_third", name="第三人的项目")
        s4 = self._publish(p3["id"], uid="u_admin", title="超管发布标题")["showcase"]
        self.assertEqual(s4["project_id"], p3["id"])
        self.assertEqual(s4["author"]["id"], "u_third")
        self.assertEqual(s4["author"]["name"], "周同学")
        row = self.store._conn.execute("SELECT * FROM showcases WHERE id = ?", (s4["id"],)).fetchone()
        self.assertEqual(row["owner_id"], "u_third")

    def test_publish_upsert_preserves_and_refreshes(self) -> None:
        p = self._make_project()
        s0 = self._publish(
            p["id"],
            title="首次发布标题",
            readme="手工首版说明",
            tags=["课程项目"],
            license="Apache-2.0",
        )["showcase"]
        sid = s0["id"]
        t0 = s0["published_at"]
        c0 = s0["created_at"]
        self.assertFalse(s0["readme_auto"])

        # 发布后项目继续演进 + 社区互动 + 手工成果
        self._update_project_data(p["id"], name="项目改名了", scope="新的范围")
        self._save_prompt(p["id"], registry.AGENT_ORDER[0], "v2 提示词内容", tokens=321)
        self._add_artifact("u_owner", sid, kind="text", title="手工成果", content="成果正文")
        self._add_stars(sid, ["u_f1", "u_f2"])
        self._add_forks(sid, ["u_other"])

        # 二次发布：显式 title/readme；未传字段保留
        s1 = community.publish(
            self.store, "u_owner", p["id"], {"title": "二次发布标题", "readme": "手工二版说明"}
        )["showcase"]
        self.assertEqual(s1["id"], sid)
        self.assertEqual(s1["project_id"], p["id"])
        self.assertEqual(s1["title"], "二次发布标题")
        self.assertEqual(s1["readme"], "手工二版说明")
        self.assertFalse(s1["readme_auto"])
        self.assertEqual(s1["created_at"], c0)
        self.assertEqual(s1["published_at"], t0)
        self.assertEqual(s1["tags"], ["课程项目"])
        self.assertEqual(s1["license"], "Apache-2.0")
        self.assertEqual(s1["stars"], 2)
        self.assertEqual(s1["forks"], 1)
        self.assertEqual(s1["prompt_count"], 13)
        self.assertEqual(s1["artifact_count"], 1)
        self.assertEqual(len(s1["artifacts"]), 1)
        self.assertEqual(s1["artifacts"][0]["title"], "手工成果")
        # 快照已刷新：项目名、范围、v2 提示词
        self.assertEqual(s1["project_snapshot"]["name"], "项目改名了")
        self.assertEqual(s1["project_snapshot"]["progress"]["percent"], 40)
        self.assertEqual(s1["prompts"][0]["version"], 2)
        self.assertEqual(s1["prompts"][0]["text"], "v2 提示词内容")
        self.assertEqual(s1["prompts"][0]["tokens"], 321)
        # 数据库仍只有 1 条 showcase
        self.assertEqual(self._count("showcases"), 1)

        # 三次发布：仅 title；手工 README/tags/license/成果/互动/时间全部保留
        s2 = community.publish(self.store, "u_owner", p["id"], {"title": "三次发布标题"})["showcase"]
        self.assertEqual(s2["id"], sid)
        self.assertEqual(s2["title"], "三次发布标题")
        self.assertEqual(s2["readme"], "手工二版说明")
        self.assertFalse(s2["readme_auto"])
        self.assertEqual(s2["tags"], ["课程项目"])
        self.assertEqual(s2["license"], "Apache-2.0")
        self.assertEqual(s2["artifact_count"], 1)
        self.assertEqual(s2["stars"], 2)
        self.assertEqual(s2["forks"], 1)
        self.assertEqual(s2["published_at"], t0)
        self.assertEqual(s2["created_at"], c0)

    def test_publish_auto_readme_refreshes_on_republish(self) -> None:
        p = self._make_project()
        s0 = self._publish(p["id"], title="自动 README 首版")["showcase"]
        self.assertTrue(s0["readme_auto"])
        self.assertIn("发布、检索、下单、评价", s0["readme"])
        self.assertNotIn("更新范围", s0["readme"])
        self.assertNotIn("| v2 |", s0["readme"])

        self._update_project_data(p["id"], scope="更新范围")
        self._save_prompt(p["id"], registry.AGENT_ORDER[0], "v2 提示词内容", tokens=321)
        s1 = community.publish(self.store, "u_owner", p["id"], {"title": "自动 README 重发"})["showcase"]

        self.assertEqual(s1["id"], s0["id"])
        self.assertTrue(s1["readme_auto"])
        self.assertIn("更新范围", s1["readme"])
        self.assertNotIn("发布、检索、下单、评价", s1["readme"])
        self.assertIn("| v2 |", s1["readme"])
        self.assertIn("共 13/13 条提示词已生成", s1["readme"])
        self.assertIn("321", s1["readme"])
        self.assertEqual(self._count("showcase_prompts", "showcase_id = ?", (s1["id"],)), 13)
        self.assertEqual(self._count("showcase_prompts", "showcase_id = ? AND agent_key = ?", (s1["id"], registry.AGENT_ORDER[0])), 1)

    def test_publish_artifacts_and_execution_ids(self) -> None:
        p = self._make_project()
        other = self._make_project(owner="u_other", name="另一个项目")
        exec1 = self._add_execution(p["id"], "diagrams", output="Mermaid 架构图内容")
        exec2 = self._add_execution(p["id"], "docs", output="接口文档正文")
        pending = self._add_execution(p["id"], "frontend", status="running", output="未完成输出")
        foreign = self._add_execution(other["id"], "diagrams", output="别的项目输出")

        # 发布时固化一条 execution 成果
        s = community.publish(
            self.store,
            "u_owner",
            p["id"],
            {"title": "带执行成果的分享", "artifact_execution_ids": [exec1]},
        )["showcase"]
        sid = s["id"]
        self.assertEqual(s["artifact_count"], 1)
        self.assertEqual(len(s["artifacts"]), 1)
        art = s["artifacts"][0]
        self.assertEqual(art["kind"], "execution")
        self.assertEqual(art["execution_id"], exec1)
        self.assertEqual(art["content"], "Mermaid 架构图内容")
        self.assertEqual(art["agent_key"], "diagrams")
        self.assertEqual(art["provider"], "sandbox")
        self.assertEqual(art["model"], "demo-model")
        self.assertEqual(art["agent_name"], registry.AGENTS["diagrams"]["name"])
        self.assertTrue(art["can_delete"])
        self.assertEqual(art["title"], f"{registry.AGENTS['diagrams']['name']} 执行成果")

        # 追加 text / link / asset 成果
        self._add_artifact("u_owner", sid, kind="text", title="手工说明", content="文字成果正文")
        self._add_artifact("u_owner", sid, kind="link", title="演示视频", url="https://example.com/demo")
        asset = self._upload("u_owner", sid, "原型图.png", b"\x89PNG\r\n\x1a\n-fake-png", "image/png")
        self._add_artifact("u_owner", sid, kind="asset", asset_id=asset["id"], title="原型图")
        s = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual([a["kind"] for a in s["artifacts"]], ["execution", "text", "link", "asset"])
        self.assertEqual(s["artifact_count"], 4)

        # 重复发布（upsert）传入 artifact_execution_ids：仅替换 execution 产物，text/link/asset 保留
        ret = community.publish(
            self.store,
            "u_owner",
            p["id"],
            {"title": "替换执行成果", "artifact_execution_ids": [exec2]},
        )
        self.assertIn("showcase", ret)
        s = ret["showcase"]
        kinds = [a["kind"] for a in s["artifacts"]]
        self.assertEqual(kinds.count("execution"), 1)
        self.assertEqual(kinds.count("text"), 1)
        self.assertEqual(kinds.count("link"), 1)
        self.assertEqual(kinds.count("asset"), 1)
        ex_art = next(a for a in s["artifacts"] if a["kind"] == "execution")
        self.assertEqual(ex_art["execution_id"], exec2)
        self.assertEqual(ex_art["content"], "接口文档正文")
        self.assertEqual(ex_art["agent_key"], "docs")
        self.assertEqual(s["artifact_count"], 4)

        # 空数组：清空 execution 产物，其余保留
        s = community.publish(self.store, "u_owner", p["id"], {"artifact_execution_ids": []})["showcase"]
        self.assertEqual([a["kind"] for a in s["artifacts"]], ["text", "link", "asset"])
        self.assertEqual(s["artifact_count"], 3)

        # 不传 artifact_execution_ids：成果原样保留（PATCH 契约不含该字段，publish 才替换）
        s = community.publish(self.store, "u_owner", p["id"], {"title": "不传执行清单"})["showcase"]
        self.assertEqual([a["kind"] for a in s["artifacts"]], ["text", "link", "asset"])
        self.assertEqual(s["title"], "不传执行清单")

        # 非法 execution ids：整体 422 且不落库（标题/成果都不变）
        bad_cases = [
            ("ex_missing", "artifact_execution_ids"),
            ([pending], "artifact_execution_ids"),
            ([foreign], "artifact_execution_ids"),
            ([exec1, foreign], "artifact_execution_ids"),
            ("not-a-list", "artifact_execution_ids"),
            ([123], "artifact_execution_ids"),
        ]
        before = community.get_showcase(self.store, sid, self._u("u_owner"))
        for bad, field in bad_cases:
            err = self._api_error(
                community.publish,
                self.store,
                "u_owner",
                p["id"],
                {"title": "不应生效的标题", "artifact_execution_ids": bad},
            )
            self._assert_error(err, "VALIDATION_FAILED", 422, field=field)
            after = community.get_showcase(self.store, sid, self._u("u_owner"))
            self.assertEqual(after["title"], before["title"])
            self.assertEqual([a["id"] for a in after["artifacts"]], [a["id"] for a in before["artifacts"]])
        # 重新发布时带上合法 execution 清单可恢复
        s = community.publish(
            self.store, "u_owner", p["id"], {"title": "恢复执行成果", "artifact_execution_ids": [exec1]}
        )["showcase"]
        self.assertEqual([a["kind"] for a in s["artifacts"]], ["text", "link", "asset", "execution"])
        self.assertEqual(s["artifact_count"], 4)
        # 重复 id 去重后只生成一条 execution 产物
        s_dup = community.publish(
            self.store, "u_owner", p["id"], {"title": "去重执行成果", "artifact_execution_ids": [exec1, exec1]}
        )["showcase"]
        self.assertEqual([a["kind"] for a in s_dup["artifacts"]].count("execution"), 1)
        self.assertEqual(s_dup["artifact_count"], 4)


class UpdateRefreshTests(CommunityTestBase):
    def test_update_fields_and_refresh(self) -> None:
        p = self._make_project()
        s0 = self._publish(p["id"])["showcase"]
        sid = s0["id"]
        t0 = s0["published_at"]
        c0 = s0["created_at"]

        ret = community.update_showcase(
            self.store,
            "u_owner",
            sid,
            {
                "title": "  新标题  ",
                "summary": "新的摘要",
                "tags": ["#新标签", " 新标签 ", "另一个"],
                "readme_md": "# 手工说明\n\n这是作者手写的 README。",
                "license": "Apache-2.0",
            },
        )
        self.assertIn("showcase", ret)
        s1 = ret["showcase"]
        self.assertEqual(s1["id"], sid)
        self.assertEqual(s1["title"], "新标题")
        self.assertEqual(s1["tagline"], "新的摘要")
        self.assertEqual(s1["summary"], "新的摘要")
        self.assertEqual(s1["tags"], ["新标签", "另一个"])
        self.assertEqual(s1["readme"], "# 手工说明\n\n这是作者手写的 README。")
        self.assertEqual(s1["readme"], s1["readme_md"])
        self.assertFalse(s1["readme_auto"])
        self.assertEqual(s1["license"], "Apache-2.0")
        self.assertEqual(s1["visibility"], "public")
        self.assertEqual(s1["status"], "published")
        self.assertEqual(s1["published_at"], t0)
        self.assertEqual(s1["created_at"], c0)
        self.assertEqual(s1["project_id"], p["id"])
        self.assertEqual(len(s1["prompts"]), 13)

        # 手工 README + 刷新：保留手工 README/标题/标签，仅重打快照
        self._update_project_data(p["id"], scope="更新后的范围")
        s2 = community.refresh_showcase(self.store, "u_owner", sid)["showcase"]
        self.assertEqual(s2["title"], "新标题")
        self.assertEqual(s2["tags"], ["新标签", "另一个"])
        self.assertEqual(s2["readme"], "# 手工说明\n\n这是作者手写的 README。")
        self.assertFalse(s2["readme_auto"])
        self.assertEqual(s2["project_snapshot"]["data"]["scope"] if "data" in s2["project_snapshot"] else None, None)
        # 公开 snapshot 不含 data；脱敏后的数据应在 fork 时体现（见 ForkTests），这里以 README 自动重建验证
        self.assertEqual(s2["license"], "Apache-2.0")
        self.assertEqual(s2["published_at"], t0)

        # 自动 README + 刷新：读取最新项目字段
        p2 = self._make_project(owner="u_other", name="自动刷新项目")
        s3 = self._publish(p2["id"], uid="u_other", title="自动刷新项目", visibility="private")["showcase"]
        self.assertTrue(s3["readme_auto"])
        self.assertNotIn("刷新后的项目范围", s3["readme"])
        self._update_project_data(p2["id"], scope="刷新后的项目范围", name="刷新后项目名")
        self._save_prompt(p2["id"], registry.AGENT_ORDER[0], "刷新后的提示词标题", tokens=222)
        s4 = community.refresh_showcase(self.store, "u_other", s3["id"])["showcase"]
        self.assertTrue(s4["readme_auto"])
        self.assertIn("# 刷新后项目名", s4["readme"])
        self.assertIn("刷新后的项目范围", s4["readme"])
        self.assertIn("| v2 |", s4["readme"])
        self.assertEqual(s4["title"], "自动刷新项目")
        self.assertEqual(s4["prompt_count"], 13)
        self.assertEqual(s4["prompts"][0]["version"], 2)
        self.assertEqual(s4["prompts"][0]["text"], "刷新后的提示词标题")

        # 手工 README → 传空字符串切回自动；update 基于既有快照重建（不读 live 项目），标题/标签保留
        self._update_project_data(p["id"], scope="切回自动范围")
        s5 = community.update_showcase(self.store, "u_owner", sid, {"readme": ""})["showcase"]
        self.assertTrue(s5["readme_auto"])
        self.assertNotEqual(s5["readme"], "# 手工说明\n\n这是作者手写的 README。")
        self.assertIn("更新后的范围", s5["readme"])
        self.assertNotIn("切回自动范围", s5["readme"])
        self.assertIn("# 校园二手书交易平台", s5["readme"])
        self.assertEqual(s5["title"], "新标题")
        self.assertEqual(s5["tags"], ["新标签", "另一个"])
        self.assertEqual(s5["license"], "Apache-2.0")
        # refresh 才基于 live 项目数据重建自动 README
        s5b = community.refresh_showcase(self.store, "u_owner", sid)["showcase"]
        self.assertTrue(s5b["readme_auto"])
        self.assertIn("切回自动范围", s5b["readme"])

        # 仅传 tags + 试图改 status：status 被忽略；tagline/readme 保留
        s6 = community.update_showcase(
            self.store, "u_owner", sid, {"tags": ["仅标签"], "status": "hidden"}
        )["showcase"]
        self.assertEqual(s6["tags"], ["仅标签"])
        self.assertEqual(s6["status"], "published")
        self.assertEqual(s6["title"], "新标题")
        self.assertEqual(s6["tagline"], "新的摘要")
        self.assertTrue(s6["readme_auto"])

        # 仅改标题：不清空其它字段
        s7 = community.update_showcase(self.store, "u_owner", sid, {"title": "仅改标题"})["showcase"]
        self.assertEqual(s7["title"], "仅改标题")
        self.assertEqual(s7["tagline"], "新的摘要")
        self.assertEqual(s7["tags"], ["仅标签"])
        self.assertTrue(s7["readme_auto"])

        # 标题/标签更新：自动 README 仍基于快照；refresh 后才用最新项目数据
        self._update_project_data(p["id"], scope="仅改标签范围")
        s8 = community.update_showcase(self.store, "u_owner", sid, {"tags": ["新标签二"]})["showcase"]
        self.assertTrue(s8["readme_auto"])
        self.assertIn("切回自动范围", s8["readme"])
        self.assertNotIn("仅改标签范围", s8["readme"])
        self.assertEqual(s8["tags"], ["新标签二"])
        s8b = community.refresh_showcase(self.store, "u_owner", sid)["showcase"]
        self.assertTrue(s8b["readme_auto"])
        self.assertIn("仅改标签范围", s8b["readme"])

        # 可见性切换：public ↔ private（发布时间保留）
        s9 = community.update_showcase(self.store, "u_owner", sid, {"visibility": "private"})["showcase"]
        self.assertEqual(s9["visibility"], "private")
        self.assertEqual(s9["published_at"], t0)
        err = self._api_error(community.get_showcase, self.store, sid, None)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.list_showcases(self.store, None)["total"], 0)
        s10 = community.update_showcase(self.store, "u_owner", sid, {"visibility": "public"})["showcase"]
        self.assertEqual(s10["visibility"], "public")
        self.assertEqual(s10["published_at"], t0)
        self.assertEqual(community.list_showcases(self.store, None)["total"], 1)

    def test_update_validation(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        cases = [
            ({"title": "x"}, "title"),
            ({"title": "x" * 61}, "title"),
            ({"title": None}, "title"),
            ({"title": 123}, "title"),
            ({"tagline": "x" * 201}, "tagline"),
            ({"summary": "x" * 201}, "tagline"),
            ({"tags": ["t"] * 6}, "tags"),
            ({"tags": ["x" * 13]}, "tags"),
            ({"tags": "abc"}, "tags"),
            ({"tags": [123]}, "tags"),
            ({"readme": "x" * 20001}, "readme"),
            ({"license": "x" * 61}, "license"),
            ({"visibility": "secret"}, "visibility"),
            ({"title": "好标题", "tags": ["t"] * 6}, "tags"),
        ]
        for body, field in cases:
            err = self._api_error(community.update_showcase, self.store, "u_owner", sid, body)
            self._assert_error(err, "VALIDATION_FAILED", 422, field=field)
            current = community.get_showcase(self.store, sid, self._u("u_owner"))
            self.assertEqual(current["title"], s["title"], msg=f"case {body!r} should not mutate")
            self.assertEqual(current["tags"], s["tags"])

    def test_update_refresh_permissions(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]

        for fn in (community.update_showcase, community.refresh_showcase):
            # 未登录
            err = self._api_error(fn, self.store, "", sid, {"title": "x"}) if fn is community.update_showcase else self._api_error(fn, self.store, "", sid)
            self._assert_error(err, "UNAUTHENTICATED", 401)
            # 陌生人 / 非成员
            err = self._api_error(fn, self.store, "u_other", sid, {"title": "越权"}) if fn is community.update_showcase else self._api_error(fn, self.store, "u_other", sid)
            self._assert_error(err, "FORBIDDEN", 403)
            # 编辑成员也不能改分享元信息（owner/admin only）
            self._add_member(p["id"], "u_editor", "editor")
            err = self._api_error(fn, self.store, "u_editor", sid, {"title": "越权"}) if fn is community.update_showcase else self._api_error(fn, self.store, "u_editor", sid)
            self._assert_error(err, "FORBIDDEN", 403)
            # 管理员可管理
            if fn is community.update_showcase:
                out = fn(self.store, "u_admin", sid, {"title": "管理员改标题"})
            else:
                out = fn(self.store, "u_admin", sid)
            self.assertEqual(out["showcase"]["id"], sid)
            self.assertEqual(out["showcase"]["title"], "管理员改标题")
            # 不存在的分享
            err = self._api_error(fn, self.store, "u_owner", "sc_missing", {"title": "x"}) if fn is community.update_showcase else self._api_error(fn, self.store, "u_owner", "sc_missing")
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 私有/下架：陌生人 404（不泄露），管理员可改
        p2 = self._make_project(owner="u_owner", name="私有项目")
        s2 = self._publish(p2["id"], visibility="private", readme="私有说明")["showcase"]
        err = self._api_error(community.update_showcase, self.store, "u_other", s2["id"], {"title": "越权"})
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.refresh_showcase, self.store, "u_other", s2["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.refresh_showcase(self.store, "u_admin", s2["id"])["showcase"]["id"], s2["id"])
        self.assertEqual(community.update_showcase(self.store, "u_admin", s2["id"], {"title": "管理员改私有"})["showcase"]["title"], "管理员改私有")
        # 隐藏后：陌生人 404，owner/admin 仍可 refresh
        community.admin_set_status(self.store, s2["id"], "hidden")
        err = self._api_error(community.refresh_showcase, self.store, "u_other", s2["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.refresh_showcase(self.store, "u_owner", s2["id"])["showcase"]["status"], "hidden")
        self.assertEqual(community.refresh_showcase(self.store, "u_admin", s2["id"])["showcase"]["status"], "hidden")


# ===========================================================================
# 可见性：私有分享
# ===========================================================================


class VisibilityTests(CommunityTestBase):
    def test_private_publish_is_hidden_from_public(self) -> None:
        p = self._make_project()
        s = self._publish(
            p["id"],
            visibility="private",
            title="私有草稿",
            tags=["课程项目"],
            readme="私有草稿说明",
        )["showcase"]
        sid = s["id"]
        self.assertEqual(s["visibility"], "private")
        self.assertEqual(s["status"], "published")
        self.assertIsNone(s["published_at"])
        self.assertFalse(s["can_star"])
        self.assertFalse(s["can_fork"])
        self.assertTrue(s["can_edit"])
        self.assertTrue(s["is_author"])
        self._add_artifact("u_owner", sid, kind="text", title="私有成果", content="私有正文")
        asset = self._upload("u_owner", sid, "私有说明.txt", b"private file", "text/plain")

        # 公开列表不可见
        anon_list = community.list_showcases(self.store, None)
        self.assertEqual(anon_list["total"], 0)
        self.assertEqual(anon_list["items"], [])
        self.assertEqual(anon_list["pages"], 0)
        self.assertEqual(anon_list["tags"], [])
        # 作者自己的 mine 列表可见（含 private，未发布过）
        mine = community.list_showcases(self.store, self._u("u_owner"), mine=True)
        self.assertEqual(mine["total"], 1)
        self.assertEqual([x["id"] for x in mine["items"]], [sid])
        self.assertEqual(mine["items"][0]["visibility"], "private")
        self.assertEqual(mine["items"][0]["status"], "published")
        self.assertEqual(mine["items"][0]["project_id"], p["id"])
        self.assertEqual(mine["items"][0]["author"]["name"], "林晓雨")
        self.assertNotIn("email", mine["items"][0]["author"])
        # 管理员后台可见
        admin = community.admin_list_showcases(self.store)
        self.assertEqual(admin["total"], 1)
        self.assertEqual(admin["items"][0]["id"], sid)
        self.assertEqual(admin["items"][0]["owner"]["email"], "lin.xiaoyu@example.edu.cn")

    def test_private_detail_permissions_and_ctas(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"], visibility="private", title="私有草稿", readme="私有说明")["showcase"]
        sid = s["id"]
        asset = self._upload("u_owner", sid, "私有说明.txt", b"private file", "text/plain")

        # 作者本人
        owner_view = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual(owner_view["project_id"], p["id"])
        self.assertTrue(owner_view["is_author"])
        self.assertTrue(owner_view["can_edit"])
        self.assertTrue(owner_view["can_delete"])
        self.assertFalse(owner_view["can_star"])
        self.assertFalse(owner_view["can_fork"])
        self.assertEqual(len(owner_view["assets"]), 1)

        # 管理员
        admin_view = community.get_showcase(self.store, sid, self._u("u_admin"))
        self.assertEqual(admin_view["project_id"], p["id"])
        self.assertFalse(admin_view["is_author"])
        self.assertTrue(admin_view["can_edit"])
        self.assertTrue(admin_view["can_delete"])
        self.assertFalse(admin_view["can_star"])
        self.assertFalse(admin_view["can_fork"])

        # 匿名 / 其他普通用户：404 不泄露存在性
        for viewer in (None, self._u("u_other"), self._u("u_editor"), self._u("u_f1")):
            err = self._api_error(community.get_showcase, self.store, sid, viewer)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.star, self.store, "u_other", sid)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.unstar, self.store, "u_other", sid)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.fork, self.store, "u_other", sid)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.update_showcase, self.store, "u_other", sid, {"title": "越权"})
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.refresh_showcase, self.store, "u_other", sid)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.delete_showcase, self.store, "u_other", sid)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.add_artifact, self.store, "u_other", sid, {"kind": "text", "content": "x"})
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.upload_asset, self.store, "u_other", sid, {"filename": "a.txt", "data_b64": _b64(b"x")})
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
            err = self._api_error(community.get_asset, self.store, asset["id"], viewer)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        # 匿名 star 先触发 401（不泄露存在性）
        err = self._api_error(community.star, self.store, "", sid)
        self._assert_error(err, "UNAUTHENTICATED", 401)
        # 作者/管理员可以读私有附件
        got = community.get_asset(self.store, asset["id"], self._u("u_owner"))
        self.assertEqual(got["asset"]["id"], asset["id"])
        self.assertTrue(Path(got["path"]).is_file())
        got_admin = community.get_asset(self.store, asset["id"], self._u("u_admin"))
        self.assertEqual(got_admin["asset"]["id"], asset["id"])

        # 作者删除私有分享：硬删；管理员也能删私有分享
        self.assertEqual(community.delete_showcase(self.store, "u_owner", sid), {"ok": True})
        self.assertEqual(self._count("showcases"), 0)
        self.assertEqual(self._count("showcase_assets"), 0)
        self.assertFalse(Path(got["path"]).exists())

    def test_private_to_public_then_star_and_fork(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"], visibility="private", title="转公开作品", readme="说明")["showcase"]
        sid = s["id"]
        err = self._api_error(community.star, self.store, "u_other", sid)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.fork, self.store, "u_other", sid)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        s2 = community.update_showcase(self.store, "u_owner", sid, {"visibility": "public"})["showcase"]
        self.assertEqual(s2["visibility"], "public")
        self.assertIsNotNone(s2["published_at"])

        res = community.star(self.store, "u_other", sid)
        self.assertEqual(res, {"starred": True, "stars": 1})
        fk = community.fork(self.store, "u_other", sid)
        self.assertFalse(fk.get("already"))
        self.assertEqual(fk["project"]["data"]["name"], "校园二手书交易平台")
        self.assertEqual(fk["project"]["source_showcase"]["showcase_id"], sid)
        anon = community.get_showcase(self.store, sid, None)
        self.assertEqual(anon["stars"], 1)
        self.assertEqual(anon["forks"], 1)
        self.assertEqual(anon["status"], "published")
        self.assertEqual(community.list_showcases(self.store, None)["total"], 1)


# ===========================================================================
# 列表：搜索 / 标签 / 排序 / 分页 / mine / admin
# ===========================================================================


class ListTests(CommunityTestBase):
    def test_public_list_cards_and_search(self) -> None:
        shows = self._seed_catalog()
        I = {k: v["id"] for k, v in shows.items()}
        res = community.list_showcases(self.store, None)
        self.assertEqual(res["total"], 4)
        self.assertEqual(res["page"], 1)
        self.assertEqual(res["limit"], 12)
        self.assertEqual(res["pages"], 1)
        self.assertFalse(res["mine"])
        self.assertEqual(_ids(res), [I["B"], I["C"], I["A"], I["D"]])
        self.assertEqual(
            res["tags"],
            [
                {"tag": "效率工具", "count": 2},
                {"tag": "课程项目", "count": 2},
                {"tag": "AI", "count": 1},
                {"tag": "Vue 3", "count": 1},
            ],
        )

        # 卡片字段（匿名）
        card = res["items"][0]
        expected_keys = {
            "id",
            "title",
            "tagline",
            "summary",
            "tags",
            "cover_seed",
            "author",
            "visibility",
            "status",
            "stars",
            "forks",
            "prompt_count",
            "artifact_count",
            "readme_excerpt",
            "project_code",
            "source_showcase",
            "forked_from",
            "starred",
            "is_mine",
            "mine",
            "forked",
            "forked_from_project_id",
            "license",
            "created_at",
            "updated_at",
            "published_at",
        }
        self.assertTrue(expected_keys.issubset(set(card.keys())))
        self.assertNotIn("project_id", card)
        self.assertNotIn("can_edit", card)
        self.assertNotIn("prompts", card)
        self.assertNotIn("readme", card)
        self.assertFalse(card["starred"])
        self.assertFalse(card["is_mine"])
        self.assertFalse(card["mine"])
        self.assertFalse(card["forked"])
        self.assertEqual(card["forked_from_project_id"], "")
        self.assertIsNone(card["forked_from"])
        self.assertIsNone(card["source_showcase"])
        self.assertEqual(card["author"]["name"], "陈同学")
        self.assertNotIn("email", card["author"])
        self.assertNotIn("phone", card["author"])
        by_id = {x["id"]: x for x in res["items"]}
        self.assertEqual(by_id[shows["A"]["id"]]["author"]["name"], "林晓雨")
        self.assertEqual(by_id[shows["B"]["id"]]["author"]["name"], "陈同学")
        self.assertEqual(by_id[shows["C"]["id"]]["author"]["name"], "苏编辑")
        self.assertEqual(by_id[shows["D"]["id"]]["author"]["name"], "周同学")
        self.assertEqual(by_id[shows["B"]["id"]]["stars"], 5)
        self.assertEqual(by_id[shows["A"]["id"]]["stars"], 2)
        self.assertEqual(by_id[shows["A"]["id"]]["forks"], 1)
        self.assertEqual(by_id[shows["C"]["id"]]["forks"], 3)
        self.assertEqual(by_id[shows["D"]["id"]]["stars"], 0)
        self.assertEqual(by_id[shows["D"]["id"]]["forks"], 0)
        self.assertEqual(by_id[shows["A"]["id"]]["prompt_count"], 13)
        self.assertEqual(by_id[shows["A"]["id"]]["artifact_count"], 0)
        self.assertEqual(by_id[shows["A"]["id"]]["project_code"], shows["A"]["project_code"])
        self.assertEqual(by_id[shows["A"]["id"]]["tags"], ["课程项目", "Vue 3"])
        self.assertEqual(by_id[shows["A"]["id"]]["visibility"], "public")
        self.assertEqual(by_id[shows["A"]["id"]]["status"], "published")

        # 登录用户：starred / forked 标记
        r_f1 = community.list_showcases(self.store, self._u("u_f1"))
        f1 = {x["id"]: x for x in r_f1["items"]}
        self.assertTrue(f1[shows["A"]["id"]]["starred"])
        self.assertTrue(f1[shows["B"]["id"]]["starred"])
        self.assertTrue(f1[shows["C"]["id"]]["starred"])
        self.assertFalse(f1[shows["D"]["id"]]["starred"])
        self.assertTrue(f1[shows["C"]["id"]]["forked"])
        self.assertEqual(f1[shows["C"]["id"]]["forked_from_project_id"], "p_fake_u_f1")
        self.assertFalse(f1[shows["A"]["id"]]["forked"])
        self.assertEqual(f1[shows["A"]["id"]]["forked_from_project_id"], "")
        self.assertFalse(f1[shows["A"]["id"]]["is_mine"])

        r_f4 = community.list_showcases(self.store, self._u("u_f4"))
        f4 = {x["id"]: x for x in r_f4["items"]}
        self.assertTrue(f4[shows["A"]["id"]]["forked"])
        self.assertEqual(f4[shows["A"]["id"]]["forked_from_project_id"], "p_fake_u_f4")
        self.assertFalse(f4[shows["C"]["id"]]["forked"])
        self.assertFalse(f4[shows["C"]["id"]]["starred"])

        # 作者查看自己的卡片：is_mine/can_edit/project_id
        r_owner = community.list_showcases(self.store, self._u("u_owner"))
        own = {x["id"]: x for x in r_owner["items"]}
        self.assertTrue(own[shows["A"]["id"]]["is_mine"])
        self.assertTrue(own[shows["A"]["id"]]["can_edit"])
        self.assertTrue(own[shows["A"]["id"]]["is_author"])
        self.assertEqual(own[shows["A"]["id"]]["project_id"], shows["A"]["project_id"])
        self.assertFalse(own[shows["B"]["id"]]["is_mine"])
        self.assertNotIn("project_id", own[shows["B"]["id"]])

        # 搜索：标题 / tagline / tags / README / 作者名
        def search(q: str, **kwargs) -> list[str]:
            return _ids(community.list_showcases(self.store, None, q=q, **kwargs))

        self.assertEqual(search("二手书"), [shows["A"]["id"]])
        self.assertEqual(search("循环经济"), [shows["A"]["id"]])  # README
        self.assertEqual(search("声纹识别"), [shows["B"]["id"]])  # README
        self.assertEqual(search("VUE 3"), [shows["A"]["id"]])  # 大小写不敏感
        self.assertEqual(search("ai"), [shows["B"]["id"]])  # tags
        self.assertEqual(search("课表"), [shows["B"]["id"]])  # title
        self.assertEqual(search("社团"), [shows["D"]["id"]])  # tagline
        self.assertEqual(search("陈同学"), [shows["B"]["id"]])  # 作者名
        self.assertEqual(search("苏编辑"), [shows["C"]["id"]])
        self.assertEqual(search("周同学"), [shows["D"]["id"]])
        self.assertEqual(search("林晓雨"), [shows["A"]["id"]])
        self.assertEqual(search("效率工具"), [shows["B"]["id"]] if False else [shows["C"]["id"], shows["D"]["id"]])
        self.assertEqual(search("100%"), [shows["D"]["id"]])  # 字面 % 不应通配
        self.assertEqual(search("%"), [shows["D"]["id"]])
        self.assertEqual(search("_"), [])
        self.assertEqual(search("不存在的关键词"), [])
        self.assertEqual(search("  二手书  "), [shows["A"]["id"]])
        # 组合：q + tag
        self.assertEqual(search("课表", tag="课程项目"), [shows["B"]["id"]])
        self.assertEqual(search("课表", tag="效率工具"), [])

        # 空结果结构
        empty = community.list_showcases(self.store, None, q="不存在的关键词")
        self.assertEqual(empty["items"], [])
        self.assertEqual(empty["total"], 0)
        self.assertEqual(empty["pages"], 0)
        self.assertEqual(empty["tags"], [])
        self.assertEqual(empty["page"], 1)
        self.assertEqual(empty["limit"], 12)

    def test_list_tag_facet_and_pagination(self) -> None:
        shows = self._seed_catalog()
        I = {k: v["id"] for k, v in shows.items()}
        full_facet = [
            {"tag": "效率工具", "count": 2},
            {"tag": "课程项目", "count": 2},
            {"tag": "AI", "count": 1},
            {"tag": "Vue 3", "count": 1},
        ]

        # 标签筛选：facet 仍基于全部公开作品（不受 tag 过滤影响）
        res = community.list_showcases(self.store, None, tag="课程项目")
        self.assertEqual(_ids(res), [I["B"], I["A"]])
        self.assertEqual(res["total"], 2)
        self.assertEqual(res["tags"], full_facet)
        res = community.list_showcases(self.store, None, tag="#课程项目")
        self.assertEqual(_ids(res), [I["B"], I["A"]])
        res = community.list_showcases(self.store, None, tag="效率工具")
        self.assertEqual(_ids(res), [I["C"], I["D"]])
        self.assertEqual(res["tags"], full_facet)
        # 不存在的标签：空结果，但 facet 仍反映范围
        res = community.list_showcases(self.store, None, tag="课")
        self.assertEqual(res["total"], 0)
        self.assertEqual(res["items"], [])
        self.assertEqual(res["pages"], 0)
        self.assertEqual(res["tags"], full_facet)
        # tag + sort
        self.assertEqual(_ids(community.list_showcases(self.store, None, tag="课程项目", sort="latest")), [I["B"], I["A"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, tag="课程项目", sort="forks")), [I["A"], I["B"]])
        # q 范围内的 facet：只有 B 命中
        res = community.list_showcases(self.store, None, q="课表", tag="课程项目")
        self.assertEqual(_ids(res), [I["B"]])
        self.assertEqual(res["tags"], [{"tag": "AI", "count": 1}, {"tag": "课程项目", "count": 1}])

        # 分页（sort=latest：D, B, C, A）
        p1 = community.list_showcases(self.store, None, sort="latest", limit=2, page=1)
        self.assertEqual(_ids(p1), [shows["D"]["id"], shows["B"]["id"]])
        self.assertEqual((p1["page"], p1["limit"], p1["pages"], p1["total"]), (1, 2, 2, 4))
        p2 = community.list_showcases(self.store, None, sort="latest", limit=2, page=2)
        self.assertEqual(_ids(p2), [shows["C"]["id"], shows["A"]["id"]])
        self.assertEqual((p2["page"], p2["limit"], p2["pages"], p2["total"]), (2, 2, 2, 4))
        # 越界页：空 items，但 total/pages 保留
        p9 = community.list_showcases(self.store, None, sort="latest", limit=2, page=9)
        self.assertEqual(p9["items"], [])
        self.assertEqual((p9["page"], p9["pages"], p9["total"]), (9, 2, 4))
        # page < 1 归一到 1；支持字符串数字
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="latest", limit=2, page=0)), [shows["D"]["id"], shows["B"]["id"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="latest", limit=2, page=-5)), [shows["D"]["id"], shows["B"]["id"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="latest", limit="2", page="2")), [shows["C"]["id"], shows["A"]["id"]])
        # limit 越界 clamp 到 1..24
        big = community.list_showcases(self.store, None, limit=100)
        self.assertEqual((big["limit"], big["page"], big["pages"], big["total"]), (24, 1, 1, 4))
        self.assertEqual(len(big["items"]), 4)
        small = community.list_showcases(self.store, None, limit=0, sort="latest")
        self.assertEqual((small["limit"], small["pages"], small["total"]), (1, 4, 4))
        self.assertEqual(_ids(small), [shows["D"]["id"]])
        neg = community.list_showcases(self.store, None, limit=-5, sort="latest")
        self.assertEqual((neg["limit"], len(neg["items"])), (1, 1))

    def test_list_sort_aliases_and_validation(self) -> None:
        shows = self._seed_catalog()
        ids = {k: v["id"] for k, v in shows.items()}

        self.assertEqual(_ids(community.list_showcases(self.store, None)), [ids["B"], ids["C"], ids["A"], ids["D"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="stars")), [ids["B"], ids["C"], ids["A"], ids["D"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="hot")), [ids["B"], ids["C"], ids["A"], ids["D"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="STARS")), [ids["B"], ids["C"], ids["A"], ids["D"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="forks")), [ids["C"], ids["A"], ids["D"], ids["B"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="latest")), [ids["D"], ids["B"], ids["C"], ids["A"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="recent")), [ids["D"], ids["B"], ids["C"], ids["A"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="new")), [ids["D"], ids["B"], ids["C"], ids["A"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort=None)), [ids["B"], ids["C"], ids["A"], ids["D"]])
        self.assertEqual(_ids(community.list_showcases(self.store, None, sort="")), [ids["B"], ids["C"], ids["A"], ids["D"]])

        # 非法参数 → 422 VALIDATION_FAILED
        for kwargs, field in (
            ({"sort": "bogus"}, "sort"),
            ({"page": "abc"}, "page"),
            ({"limit": "abc"}, "limit"),
            ({"page": True}, "page"),
            ({"limit": False}, "limit"),
            ({"visibility": "secret"}, "visibility"),
            ({"visibility": 123}, "visibility"),
        ):
            err = self._api_error(community.list_showcases, self.store, None, **kwargs)
            self._assert_error(err, "VALIDATION_FAILED", 422, field=field)

        # mine 未登录 → 401
        err = self._api_error(community.list_showcases, self.store, None, mine=True)
        self._assert_error(err, "UNAUTHENTICATED", 401)

    def test_mine_list_and_admin_list(self) -> None:
        # A 公开（u_owner）；B 私有（u_owner）；C 公开（u_other）；D 公开（u_other）后下架
        p_a = self._make_project(owner="u_owner", name="公开作品甲")
        s_a = self._publish(p_a["id"], title="公开作品甲", tags=["校园", "二手"], readme="公开说明")["showcase"]
        p_b = self._make_project(owner="u_owner", name="私有草稿乙")
        s_b = self._publish(
            p_b["id"], visibility="private", title="私有草稿乙", tags=["校园"], readme="私有说明"
        )["showcase"]
        p_c = self._make_project(owner="u_other", name="公开作品丙")
        s_c = self._publish(p_c["id"], uid="u_other", title="公开作品丙", tags=["课程项目"], readme="丙说明")["showcase"]
        p_d = self._make_project(owner="u_other", name="公开作品丁")
        s_d = self._publish(p_d["id"], uid="u_other", title="公开作品丁", tags=["效率工具"], readme="丁说明")["showcase"]
        community.admin_set_status(self.store, s_d["id"], "hidden")
        self._set_times(s_a["id"], created="2026-01-01T08:00:00+00:00", updated="2026-01-01T08:00:00+00:00", published="2026-01-01T08:00:00+00:00")
        self._set_times(s_b["id"], created="2026-02-01T08:00:00+00:00", updated="2026-02-01T08:00:00+00:00")
        self._set_times(s_c["id"], created="2026-03-01T08:00:00+00:00", updated="2026-03-01T08:00:00+00:00", published="2026-03-01T08:00:00+00:00")
        self._set_times(s_d["id"], created="2026-04-01T08:00:00+00:00", updated="2026-04-01T08:00:00+00:00", published="2026-04-01T08:00:00+00:00")

        # mine：自己的 public + private + 被下架的，含 draft 状态；按 created_at 倒序
        owner_mine = community.list_showcases(self.store, self._u("u_owner"), mine=True, sort="latest")
        self.assertEqual(_ids(owner_mine), [s_b["id"], s_a["id"]])
        self.assertTrue(owner_mine["mine"])
        self.assertEqual(owner_mine["total"], 2)
        self.assertEqual(owner_mine["tags"], [{"tag": "校园", "count": 2}, {"tag": "二手", "count": 1}])
        cards = {x["id"]: x for x in owner_mine["items"]}
        self.assertEqual(cards[s_a["id"]]["status"], "published")
        self.assertTrue(cards[s_a["id"]]["can_edit"])
        self.assertTrue(cards[s_a["id"]]["is_author"])
        self.assertTrue(cards[s_a["id"]]["is_mine"])
        self.assertEqual(cards[s_a["id"]]["project_id"], p_a["id"])
        self.assertEqual(cards[s_b["id"]]["visibility"], "private")
        self.assertEqual(cards[s_b["id"]]["status"], "published")
        self.assertTrue(cards[s_b["id"]]["can_edit"])
        self.assertEqual(cards[s_b["id"]]["project_id"], p_b["id"])

        # mine + visibility 过滤
        self.assertEqual(
            _ids(community.list_showcases(self.store, self._u("u_owner"), mine=True, sort="latest", visibility="public")),
            [s_a["id"]],
        )
        self.assertEqual(
            _ids(community.list_showcases(self.store, self._u("u_owner"), mine=True, sort="latest", visibility="private")),
            [s_b["id"]],
        )
        # mine + tag
        self.assertEqual(
            _ids(community.list_showcases(self.store, self._u("u_owner"), mine=True, sort="latest", tag="二手")),
            [s_a["id"]],
        )

        # 公开列表：A、C（B 私有、D 下架均不可见）
        anon = community.list_showcases(self.store, None, sort="latest")
        self.assertEqual(_ids(anon), [s_c["id"], s_a["id"]])
        self.assertEqual(anon["total"], 2)
        self.assertEqual(anon["tags"], [{"tag": "二手", "count": 1}, {"tag": "校园", "count": 1}, {"tag": "课程项目", "count": 1}])
        # 匿名按 tag 也不能看到私有/下架
        self.assertEqual(community.list_showcases(self.store, None, tag="校园")["total"], 1)

        # u_other mine：C + D（D 为 hidden，但自己的作品仍可见并标 hidden）
        other_mine = community.list_showcases(self.store, self._u("u_other"), mine=True, sort="latest")
        self.assertEqual(_ids(other_mine), [s_d["id"], s_c["id"]])
        ocards = {x["id"]: x for x in other_mine["items"]}
        self.assertEqual(ocards[s_d["id"]]["status"], "hidden")
        self.assertEqual(ocards[s_d["id"]]["visibility"], "public")
        self.assertEqual(ocards[s_d["id"]]["project_id"], p_d["id"])
        self.assertTrue(ocards[s_d["id"]]["can_edit"])
        self.assertEqual(ocards[s_c["id"]]["status"], "published")
        # visibility=public 时 hidden 但 visibility public 的也包含
        self.assertEqual(
            _ids(community.list_showcases(self.store, self._u("u_other"), mine=True, sort="latest", visibility="public")),
            [s_d["id"], s_c["id"]],
        )
        self.assertEqual(
            community.list_showcases(self.store, self._u("u_other"), mine=True, visibility="private")["total"], 0
        )

        # 管理员 mine=False：看全部（含 private 与 hidden）
        admin_all = community.list_showcases(self.store, self._u("u_admin"), sort="latest")
        self.assertEqual(_ids(admin_all), [s_d["id"], s_c["id"], s_b["id"], s_a["id"]])
        self.assertEqual(admin_all["total"], 4)
        self.assertFalse(admin_all["mine"])
        self.assertEqual(admin_all["tags"], [{"tag": "校园", "count": 2}, {"tag": "二手", "count": 1}, {"tag": "效率工具", "count": 1}, {"tag": "课程项目", "count": 1}])
        acards = {x["id"]: x for x in admin_all["items"]}
        a = acards[s_a["id"]]
        self.assertEqual(a["author"]["name"], "林晓雨")
        self.assertNotIn("email", a["author"])
        self.assertNotIn("owner", a)  # owner（含 email）仅 admin_list_showcases 暴露
        self.assertTrue(a["can_edit"])
        self.assertFalse(a["is_author"])
        self.assertFalse(a["is_mine"])
        self.assertFalse(a["mine"])
        self.assertEqual(a["project_id"], p_a["id"])
        self.assertEqual(acards[s_b["id"]]["visibility"], "private")
        self.assertEqual(acards[s_d["id"]]["status"], "hidden")
        self.assertEqual(acards[s_d["id"]]["author"]["name"], "陈同学")
        self.assertEqual(acards[s_d["id"]]["author"]["id"], "u_other")

        # 管理员按 visibility 过滤
        self.assertEqual(_ids(community.list_showcases(self.store, self._u("u_admin"), sort="latest", visibility="private")), [s_b["id"]])
        self.assertEqual(
            _ids(community.list_showcases(self.store, self._u("u_admin"), sort="latest", visibility="public")),
            [s_d["id"], s_c["id"], s_a["id"]],
        )
        # 管理员搜索：标题/README/作者名（不暴露也不匹配邮箱）
        self.assertEqual(
            sorted(_ids(community.list_showcases(self.store, self._u("u_admin"), q="公开作品"))),
            sorted([s_d["id"], s_c["id"], s_a["id"]]),
        )
        self.assertEqual(_ids(community.list_showcases(self.store, self._u("u_admin"), q="私有")), [s_b["id"]])
        self.assertEqual(
            sorted(_ids(community.list_showcases(self.store, self._u("u_admin"), q="陈同学"))),
            sorted([s_d["id"], s_c["id"]]),
        )
        self.assertEqual(
            sorted(_ids(community.list_showcases(self.store, self._u("u_admin"), q="林晓雨"))),
            sorted([s_b["id"], s_a["id"]]),
        )

        # 管理员 mine=True 只看自己的（当前没有）→ 空且 pages=0
        admin_mine = community.list_showcases(self.store, self._u("u_admin"), mine=True)
        self.assertEqual(admin_mine["total"], 0)
        self.assertEqual(admin_mine["items"], [])
        self.assertEqual(admin_mine["pages"], 0)
        self.assertTrue(admin_mine["mine"])

        # 普通用户没有作品 → 空
        none_mine = community.list_showcases(self.store, self._u("u_f1"), mine=True)
        self.assertEqual(none_mine["total"], 0)
        self.assertEqual(none_mine["pages"], 0)

        # mine + 非法 visibility → 422
        err = self._api_error(community.list_showcases, self.store, self._u("u_owner"), mine=True, visibility="secret")
        self._assert_error(err, "VALIDATION_FAILED", 422, field="visibility")

        # 后台列表
        admin_list = community.admin_list_showcases(self.store)
        self.assertEqual(admin_list["total"], 4)
        self.assertEqual([x["id"] for x in admin_list["items"]], [s_d["id"], s_c["id"], s_b["id"], s_a["id"]])
        item_a = next(x for x in admin_list["items"] if x["id"] == s_a["id"])
        self.assertEqual(
            {k: item_a["owner"][k] for k in ("id", "name", "email", "role")},
            {"id": "u_owner", "name": "林晓雨", "email": "lin.xiaoyu@example.edu.cn", "role": "user"},
        )
        self.assertIn("avatar_color", item_a["owner"])  # 管理员 owner 视图可带公开展示字段
        self.assertEqual(item_a["author"]["name"], "林晓雨")
        self.assertNotIn("email", item_a["author"])
        self.assertEqual(item_a["project_id"], p_a["id"])
        self.assertTrue(item_a["can_edit"])
        self.assertFalse(item_a["is_author"])
        item_d = next(x for x in admin_list["items"] if x["id"] == s_d["id"])
        self.assertEqual(item_d["status"], "hidden")
        self.assertEqual(item_d["project_id"], p_d["id"])

        self.assertEqual([x["id"] for x in community.admin_list_showcases(self.store, status="hidden")["items"]], [s_d["id"]])
        self.assertEqual(
            sorted(x["id"] for x in community.admin_list_showcases(self.store, status="published")["items"]),
            sorted([s_a["id"], s_b["id"], s_c["id"]]),
        )
        self.assertEqual(community.admin_list_showcases(self.store, status="published")["total"], 3)
        self.assertEqual(
            sorted(x["id"] for x in community.admin_list_showcases(self.store, q="chen@example.edu.cn")["items"]),
            sorted([s_c["id"], s_d["id"]]),
        )
        self.assertEqual(
            sorted(x["id"] for x in community.admin_list_showcases(self.store, q="私有")["items"]),
            [s_b["id"]],
        )
        self.assertEqual(
            sorted(x["id"] for x in community.admin_list_showcases(self.store, q="丁")["items"]),
            [s_d["id"]],
        )
        # LIKE 通配符按字面量匹配：当前数据无 % / _ 字样 → 不命中
        self.assertEqual(community.admin_list_showcases(self.store, q="%")["total"], 0)
        self.assertEqual(community.admin_list_showcases(self.store, q="_")["total"], 0)
        self.assertEqual(community.admin_list_showcases(self.store, status="hidden", q="公开作品丁")["total"], 1)

    def test_admin_list_validation(self) -> None:
        for status in ("deleted", "draft", "published2"):
            err = self._api_error(community.admin_list_showcases, self.store, status=status)
            self._assert_error(err, "VALIDATION_FAILED", 422, field="status")
        self.assertEqual(community.admin_list_showcases(self.store), {"items": [], "total": 0})
        self.assertEqual(community.admin_list_showcases(self.store, status="hidden"), {"items": [], "total": 0})


# ===========================================================================
# 详情
# ===========================================================================


class DetailTests(CommunityTestBase):
    def test_detail_fields_and_permissions(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"], title="校园二手书交易平台", readme="手工 README")["showcase"]
        sid = s["id"]
        art_text = self._add_artifact("u_owner", sid, kind="text", title="设计说明", content="正文内容")
        art_link = self._add_artifact("u_owner", sid, kind="link", title="演示视频", url="https://example.com/demo")
        asset = self._upload("u_owner", sid, "原型图.png", b"\x89PNG\r\n\x1a\n-fake-png", "image/png")
        art_asset = self._add_artifact("u_owner", sid, kind="asset", asset_id=asset["id"], title="原型图")
        self._add_stars(sid, ["u_other", "u_f1"])
        fk = community.fork(self.store, "u_other", sid)
        fk_pid = fk["project"]["id"]

        detail_keys = {
            "id",
            "title",
            "tagline",
            "summary",
            "tags",
            "cover_seed",
            "author",
            "visibility",
            "status",
            "stars",
            "forks",
            "prompt_count",
            "artifact_count",
            "readme_excerpt",
            "project_code",
            "source_showcase",
            "forked_from",
            "starred",
            "is_mine",
            "mine",
            "forked",
            "forked_from_project_id",
            "license",
            "created_at",
            "updated_at",
            "published_at",
            "readme",
            "readme_md",
            "readme_auto",
            "prompts",
            "artifacts",
            "assets",
            "project_snapshot",
            "is_author",
            "can_edit",
            "can_delete",
            "can_star",
            "can_fork",
            "stats",
        }

        # 匿名
        anon = community.get_showcase(self.store, sid, None)
        self.assertTrue(detail_keys.issubset(set(anon.keys())))
        self.assertNotIn("project_id", anon)
        self.assertEqual(anon["title"], "校园二手书交易平台")
        self.assertEqual(anon["readme"], "手工 README")
        self.assertEqual(anon["readme"], anon["readme_md"])
        self.assertFalse(anon["readme_auto"])
        self.assertEqual(anon["license"], "MIT")
        self.assertEqual(anon["author"], {"id": "u_owner", "name": "林晓雨", "avatar_color": "#C4472D", "bio": "课程项目作者"})
        self.assertNotIn("email", anon["author"])
        self.assertFalse(anon["is_author"])
        self.assertFalse(anon["is_mine"])
        self.assertFalse(anon["mine"])
        self.assertFalse(anon["can_edit"])
        self.assertFalse(anon["can_delete"])
        self.assertTrue(anon["can_star"])
        self.assertFalse(anon["can_fork"])
        self.assertFalse(anon["starred"])
        self.assertFalse(anon["forked"])
        self.assertEqual(anon["forked_from_project_id"], "")
        self.assertIsNone(anon["forked_from"])
        self.assertIsNone(anon["source_showcase"])

        # 统计与计数
        self.assertEqual(anon["stars"], 2)
        self.assertEqual(anon["forks"], 1)
        self.assertEqual(anon["prompt_count"], 13)
        self.assertEqual(anon["artifact_count"], 3)
        self.assertEqual(
            anon["stats"],
            {"stars": 2, "forks": 1, "prompts": 13, "artifacts": 3, "assets": 1, "tokens": 1638},
        )
        self.assertEqual(anon["project_code"], p["code"])

        # prompts：完整快照，字段齐全
        self.assertEqual(len(anon["prompts"]), 13)
        prompt = anon["prompts"][0]
        for key in (
            "agent_key",
            "agent_id",
            "agent_name",
            "glyph",
            "stage",
            "stage_label",
            "title",
            "text",
            "detail",
            "detail_label",
            "detail_key",
            "tokens",
            "version",
            "quality",
            "quality_brief",
            "source",
            "source_detail",
            "created_at",
            "position",
        ):
            self.assertIn(key, prompt)
        self.assertEqual(prompt["agent_key"], registry.AGENT_ORDER[0])
        self.assertEqual(prompt["agent_name"], registry.AGENTS[registry.AGENT_ORDER[0]]["name"])
        self.assertIn("这是第 1 条提示词", prompt["text"])
        self.assertEqual(prompt["version"], 1)
        self.assertEqual(prompt["tokens"], 120)
        self.assertIsInstance(prompt["quality"], str)
        self.assertIn("通过", prompt["quality"])
        self.assertIsInstance(prompt["source"], str)
        self.assertIn("sandbox", prompt["source"])

        # artifacts：顺序 + can_delete=False（非作者不可删）
        self.assertEqual([a["kind"] for a in anon["artifacts"]], ["text", "link", "asset"])
        a_text, a_link, a_asset = anon["artifacts"]
        self.assertEqual(a_text["title"], "设计说明")
        self.assertEqual(a_text["content"], "正文内容")
        self.assertFalse(a_text["can_delete"])
        self.assertEqual(a_link["url"], "https://example.com/demo")
        self.assertFalse(a_link["can_delete"])
        self.assertEqual(a_asset["asset_id"], asset["id"])
        self.assertEqual(a_asset["url"], f"/api/community/assets/{asset['id']}")
        self.assertEqual(a_asset["filename"], "原型图.png")
        self.assertEqual(a_asset["mime"], "image/png")
        self.assertFalse(a_asset["can_delete"])

        # assets：元数据，不含路径 / storage_path
        self.assertEqual(len(anon["assets"]), 1)
        a_pub = anon["assets"][0]
        self.assertEqual(
            set(a_pub.keys()),
            {"id", "filename", "mime", "size", "url", "inline", "created_at"},
        )
        self.assertEqual(a_pub["id"], asset["id"])
        self.assertEqual(a_pub["url"], f"/api/community/assets/{asset['id']}")
        self.assertTrue(a_pub["inline"])
        self.assertEqual(a_pub["filename"], "原型图.png")
        self.assertEqual(a_pub["mime"], "image/png")
        self.assertEqual(a_pub["size"], len(b"\x89PNG\r\n\x1a\n-fake-png"))
        self.assertNotIn("storage_path", json.dumps(anon, ensure_ascii=False))
        self.assertNotIn("community_assets", json.dumps(anon, ensure_ascii=False))

        # project_snapshot 公开版
        snap = anon["project_snapshot"]
        self.assertEqual(snap["name"], "校园二手书交易平台")
        self.assertEqual(snap["code"], p["code"])
        self.assertEqual(snap["stage"]["key"], "retro")
        self.assertNotIn("data", snap)
        self.assertNotIn("settings", snap)
        for leak in ("lin.xiaoyu@example.edu.cn", "13800138000", "110101199001011234", "13900139000", "3-201", "raw_notes", "extra_requirements"):
            self.assertNotIn(leak, json.dumps(anon, ensure_ascii=False))

        # 其他登录用户（已 star + fork）
        other = community.get_showcase(self.store, sid, self._u("u_other"))
        self.assertTrue(other["starred"])
        self.assertTrue(other["forked"])
        self.assertEqual(other["forked_from_project_id"], fk_pid)
        self.assertTrue(other["can_fork"])
        self.assertTrue(other["can_star"])
        self.assertFalse(other["is_author"])
        self.assertFalse(other["can_edit"])
        self.assertFalse(other["can_delete"])
        self.assertNotIn("project_id", other)
        self.assertIsNone(other["forked_from"])
        self.assertIsNone(other["source_showcase"])
        self.assertTrue(all(a["can_delete"] is False for a in other["artifacts"]))

        # 未互动用户
        third = community.get_showcase(self.store, sid, self._u("u_third"))
        self.assertFalse(third["starred"])
        self.assertFalse(third["forked"])
        self.assertEqual(third["forked_from_project_id"], "")
        self.assertTrue(third["can_fork"])

        # 作者本人
        owner = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertTrue(owner["is_author"])
        self.assertTrue(owner["is_mine"])
        self.assertTrue(owner["mine"])
        self.assertTrue(owner["can_edit"])
        self.assertTrue(owner["can_delete"])
        self.assertEqual(owner["project_id"], p["id"])
        self.assertFalse(owner["can_fork"])
        self.assertTrue(owner["can_star"])
        self.assertFalse(owner["starred"])
        self.assertFalse(owner["forked"])
        self.assertTrue(all(a["can_delete"] is True for a in owner["artifacts"]))

        # 管理员
        admin = community.get_showcase(self.store, sid, self._u("u_admin"))
        self.assertEqual(admin["project_id"], p["id"])
        self.assertFalse(admin["is_author"])
        self.assertTrue(admin["can_edit"])
        self.assertTrue(admin["can_delete"])
        self.assertTrue(admin["can_fork"])
        self.assertTrue(all(a["can_delete"] is True for a in admin["artifacts"]))
        self.assertNotIn("email", admin["author"])

        # 不存在的分享
        err = self._api_error(community.get_showcase, self.store, "sc_missing", None)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.get_showcase, self.store, "sc_missing", self._u("u_owner"))
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)


# ===========================================================================
# Star / Unstar
# ===========================================================================


class StarTests(CommunityTestBase):
    def _three(self) -> tuple[dict, dict, dict]:
        p_pub = self._make_project(name="公开作品")
        pub = self._publish(p_pub["id"], title="公开作品", readme="公开说明")["showcase"]
        p_priv = self._make_project(name="私有作品")
        priv = self._publish(p_priv["id"], visibility="private", title="私有作品", readme="私有说明")["showcase"]
        p_hid = self._make_project(name="下架作品")
        hid = self._publish(p_hid["id"], title="下架作品", readme="下架说明")["showcase"]
        community.admin_set_status(self.store, hid["id"], "hidden")
        return pub, priv, hid

    def test_star_idempotent_and_counts(self) -> None:
        pub, _priv, _hid = self._three()
        sid = pub["id"]

        r1 = community.star(self.store, "u_other", sid)
        self.assertEqual(r1, {"starred": True, "stars": 1})
        r2 = community.star(self.store, "u_other", sid)
        self.assertEqual(r2, {"starred": True, "stars": 1})
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (sid,)), 1)
        self.assertEqual(self._count("showcase_stars", "showcase_id = ? AND user_id = ?", (sid, "u_other")), 1)

        r3 = community.star(self.store, "u_f1", sid)
        self.assertEqual(r3, {"starred": True, "stars": 2})
        # 详情 / 列表一致
        self.assertEqual(community.get_showcase(self.store, sid, None)["stars"], 2)
        self.assertEqual(community.get_showcase(self.store, sid, None)["stats"]["stars"], 2)
        card = community.list_showcases(self.store, self._u("u_f1"), q="公开作品")["items"][0]
        self.assertEqual(card["stars"], 2)
        self.assertTrue(card["starred"])
        self.assertEqual(community.get_showcase(self.store, sid, self._u("u_other"))["starred"], True)

        # unstar 幂等
        u1 = community.unstar(self.store, "u_other", sid)
        self.assertEqual(u1, {"starred": False, "stars": 1})
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (sid,)), 1)
        u2 = community.unstar(self.store, "u_other", sid)
        self.assertEqual(u2, {"starred": False, "stars": 1})
        self.assertFalse(community.get_showcase(self.store, sid, self._u("u_other"))["starred"])
        u3 = community.unstar(self.store, "u_f1", sid)
        self.assertEqual(u3, {"starred": False, "stars": 0})
        u4 = community.unstar(self.store, "u_f1", sid)
        self.assertEqual(u4, {"starred": False, "stars": 0})
        self.assertEqual(community.get_showcase(self.store, sid, None)["stars"], 0)
        self.assertEqual(community.get_showcase(self.store, sid, None)["stats"]["stars"], 0)

        # 再次 star 恢复
        self.assertEqual(community.star(self.store, "u_other", sid), {"starred": True, "stars": 1})

    def test_star_permissions_and_non_public(self) -> None:
        pub, priv, hid = self._three()
        # 未登录
        err = self._api_error(community.star, self.store, "", pub["id"])
        self._assert_error(err, "UNAUTHENTICATED", 401)
        err = self._api_error(community.unstar, self.store, "", pub["id"])
        self._assert_error(err, "UNAUTHENTICATED", 401)
        # 不存在的分享
        err = self._api_error(community.star, self.store, "u_other", "sc_missing")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.unstar, self.store, "u_other", "sc_missing")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 私有：陌生人 404；作者/管理员 409（可见但不可 Star）
        err = self._api_error(community.star, self.store, "u_other", priv["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.unstar, self.store, "u_other", priv["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        for uid in ("u_owner", "u_admin"):
            err = self._api_error(community.star, self.store, uid, priv["id"])
            self._assert_error(err, "SHOWCASE_NOT_STARABLE", 409)
            err = self._api_error(community.unstar, self.store, uid, priv["id"])
            self._assert_error(err, "SHOWCASE_NOT_STARABLE", 409)
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (priv["id"],)), 0)

        # 下架：陌生人 404；作者/管理员 409
        err = self._api_error(community.star, self.store, "u_other", hid["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.unstar, self.store, "u_other", hid["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        for uid in ("u_owner", "u_admin"):
            err = self._api_error(community.star, self.store, uid, hid["id"])
            self._assert_error(err, "SHOWCASE_NOT_STARABLE", 409)
            err = self._api_error(community.unstar, self.store, uid, hid["id"])
            self._assert_error(err, "SHOWCASE_NOT_STARABLE", 409)
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (hid["id"],)), 0)

        # 作者给自己的公开作品 Star 允许
        self.assertEqual(community.star(self.store, "u_owner", pub["id"]), {"starred": True, "stars": 1})
        self.assertEqual(community.unstar(self.store, "u_owner", pub["id"]), {"starred": False, "stars": 0})

        # 私有 → 公开后，之前 404 的用户可以 star
        community.update_showcase(self.store, "u_owner", priv["id"], {"visibility": "public"})
        self.assertEqual(community.star(self.store, "u_other", priv["id"]), {"starred": True, "stars": 1})
        # 公开 → 私有后，已存在的 star 计数保留；新用户 star 被 404/409 阻止
        community.update_showcase(self.store, "u_owner", priv["id"], {"visibility": "private"})
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (priv["id"],)), 1)
        err = self._api_error(community.star, self.store, "u_f1", priv["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)


# ===========================================================================
# Fork
# ===========================================================================


class ForkTests(CommunityTestBase):
    def _fork(self, uid: str, sid: str) -> dict:
        return community.fork(self.store, uid, sid)

    def test_fork_copies_project_prompts_and_versions(self) -> None:
        p = self._make_project(owner="u_owner", name="校园二手书交易平台")
        self._publish(p["id"], title="校园二手书交易平台", readme="手工 README")["showcase"]
        s = community.get_showcase(self.store, self._publish(p["id"])["showcase"]["id"], self._u("u_owner"))
        sid = s["id"]
        # 发布后：原作者继续改项目 / 更新提示词 / 加成果 / 执行记录；快照停留在发布时刻
        self._update_project_data(p["id"], name="发布后改名", scope="发布后改范围")
        old_text = f"# {registry.AGENTS[registry.AGENT_ORDER[0]]['name']} 提示词\n\n这是第 1 条提示词，用于{registry.AGENTS[registry.AGENT_ORDER[0]]['name']}。"
        self._save_prompt(p["id"], registry.AGENT_ORDER[0], "v2-更新后的提示词文本", tokens=999)
        self._add_artifact("u_owner", sid, kind="text", title="原作成果", content="原作成果正文")
        self._add_execution(p["id"], "diagrams", output="原作执行输出")
        self._add_artifact("u_owner", sid, kind="text", title="第二个成果", content="第二段")

        fk = self._fork("u_other", sid)
        self.assertFalse(fk["already"])
        self.assertEqual(fk["showcase_id"], sid)
        self.assertEqual(fk["prompt_count"], 13)
        self.assertEqual(
            fk["fork_of"],
            {"showcase_id": sid, "title": "校园二手书交易平台", "author_name": "林晓雨"},
        )
        fk_pid = fk["project"]["id"]
        self.assertTrue(fk_pid.startswith("p_"))
        self.assertNotEqual(fk_pid, p["id"])
        proj = fk["project"]
        self.assertEqual(
            proj["id"],
            fk_pid,
        )
        self.assertRegex(proj["code"], r"^ZC-\d{4}$")
        self.assertNotEqual(proj["code"], p["code"])
        self.assertEqual(proj["name"], "校园二手书交易平台")
        self.assertEqual(proj["role"], "owner")
        self.assertEqual(proj["metadata_version"], 1)
        self.assertEqual(proj["prompt_count"], 13)
        self.assertEqual(proj["source_showcase_id"], sid)
        self.assertEqual(proj["source_showcase_title"], "校园二手书交易平台")
        self.assertEqual(proj["source_author_name"], "林晓雨")
        self.assertEqual(
            proj["forked_from"],
            {"showcase_id": sid, "title": "校园二手书交易平台", "author_name": "林晓雨"},
        )
        self.assertEqual(proj["source_showcase"], proj["forked_from"])
        self.assertEqual(proj["created_at"], fk["project"]["created_at"])
        self.assertTrue(proj["created_at"])

        # 数据来自发布时刻的脱敏快照，不含 PII / raw_notes / extra_requirements
        data = proj["data"]
        self.assertEqual(data["name"], "校园二手书交易平台")  # 不是发布后的“发布后改名”
        self.assertEqual(data["scope"], "发布、检索、下单、评价")  # 不是“发布后改范围”
        self.assertIn("l***@example.edu.cn", data["description"])
        self.assertNotIn("raw_notes", data)
        self.assertNotIn("extra_requirements", data)
        blob = json.dumps(proj, ensure_ascii=False)
        for leak in ("lin.xiaoyu@example.edu.cn", "13800138000", "110101199001011234", "13900139000", "3-201"):
            self.assertNotIn(leak, blob)
        # settings 复制
        self.assertEqual(proj["settings"]["detail_level"], "standard")
        self.assertEqual(proj["settings"]["token_budget"], 4000)

        # DB 项目行
        row = self.store._conn.execute("SELECT * FROM projects WHERE id = ?", (fk_pid,)).fetchone()
        self.assertEqual(row["user_id"], "u_other")
        self.assertEqual(row["metadata_version"], 1)
        self.assertEqual(row["source_showcase_id"], sid)
        self.assertEqual(row["source_showcase_title"], "校园二手书交易平台")
        self.assertEqual(row["source_author_name"], "林晓雨")
        row_data = json.loads(row["data"])
        self.assertNotIn("raw_notes", row_data)
        self.assertNotIn("extra_requirements", row_data)
        self.assertEqual(json.loads(row["settings"])["detail_level"], "standard")

        # 13 条提示词：version=1、current、旧快照正文、保留 quality/meta
        prompts = self.store.list_current_prompts(fk_pid)
        self.assertEqual(len(prompts), 13)
        amap = {x["agent_key"]: x for x in prompts}
        first = amap[registry.AGENT_ORDER[0]]
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["text"], old_text)  # 不是发布后的 v2 文本
        self.assertEqual(first["tokens"], 120)
        self.assertEqual(first["quality"]["score"], 80)
        self.assertEqual(first["detail"], "standard")
        self.assertEqual(first["metadata_version"], 1)
        src = first["source"]
        self.assertEqual(src["source"], "fork")
        self.assertEqual(src["forked_from"], sid)
        self.assertEqual(src["forked_from_title"], "校园二手书交易平台")
        self.assertEqual(src["forked_from_author"], "林晓雨")
        self.assertEqual(src["original"]["provider"], "sandbox")
        self.assertEqual(src["original"]["model"], "demo-model")
        self.assertEqual(src["snapshot_version"], 1)
        meta = first["generation_meta"]
        self.assertEqual(meta["source"], "fork")
        self.assertEqual(meta["forked_from"], sid)
        self.assertEqual(meta["forked_from_title"], "校园二手书交易平台")
        self.assertIn("forked_at", meta)
        self.assertEqual(meta["settings"]["detail_level"], "standard")
        self.assertEqual(meta["stage"], registry.AGENTS[registry.AGENT_ORDER[0]]["stage"])
        # 每个 agent_key 仅 1 行 prompt_version，version=1
        for key in registry.AGENT_ORDER:
            self.assertEqual(self._count("prompts", "project_id = ? AND agent_key = ?", (fk_pid, key)), 1)
            self.assertEqual(self._count("prompt_versions", "project_id = ? AND agent_key = ?", (fk_pid, key)), 1)
            self.assertEqual(amap[key]["version"], 1)
            # upstream_versions 只含依赖 prompt 的版本（fork 后均为 1）
            self.assertEqual(
                amap[key]["generation_meta"]["upstream_versions"],
                {dep: 1 for dep in registry.AGENTS[key]["deps"]},
            )
            self.assertEqual(amap[key]["text"], f"# {registry.AGENTS[key]['name']} 提示词\n\n这是第 {registry.AGENT_ORDER.index(key) + 1} 条提示词，用于{registry.AGENTS[key]['name']}。")
        self.assertEqual(self._count("prompt_versions", "project_id = ?", (fk_pid,)), 13)
        self.assertEqual(self._count("changes", "project_id = ?", (fk_pid,)), 0)
        self.assertEqual(self._count("feedback", "project_id = ?", (fk_pid,)), 0)
        self.assertEqual(self._count("ai_executions", "project_id = ?", (fk_pid,)), 0)
        # 成果不复制（原分享仍只有原作者的 2 条 text 成果）
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 2)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id IN (SELECT id FROM showcases WHERE project_id = ?)", (fk_pid,)), 0)

        # 记录 + 计数 + 标记
        self.assertEqual(self._count("showcase_forks", "showcase_id = ? AND user_id = ?", (sid, "u_other")), 1)
        fork_row = self.store._conn.execute("SELECT * FROM showcase_forks WHERE showcase_id = ? AND user_id = ?", (sid, "u_other")).fetchone()
        self.assertEqual(fork_row["project_id"], fk_pid)
        src_view = community.get_showcase(self.store, sid, self._u("u_other"))
        self.assertEqual(src_view["forks"], 1)
        self.assertEqual(src_view["stats"]["forks"], 1)
        self.assertTrue(src_view["forked"])
        self.assertEqual(src_view["forked_from_project_id"], fk_pid)
        anon_view = community.get_showcase(self.store, sid, None)
        self.assertEqual(anon_view["forks"], 1)
        self.assertFalse(anon_view["forked"])
        self.assertEqual(anon_view["forked_from_project_id"], "")
        card = community.list_showcases(self.store, self._u("u_other"), q="校园二手书交易平台")["items"][0]
        self.assertEqual(card["forks"], 1)
        self.assertTrue(card["forked"])
        self.assertEqual(card["forked_from_project_id"], fk_pid)
        owner_view = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertFalse(owner_view["forked"])
        self.assertEqual(owner_view["forks"], 1)

    def test_fork_repeat_returns_existing(self) -> None:
        p = self._make_project(owner="u_owner", name="可重复 Fork 项目")
        s = self._publish(p["id"], title="可重复 Fork 项目")["showcase"]
        sid = s["id"]

        fk1 = self._fork("u_other", sid)
        self.assertFalse(fk1["already"])
        fk_pid = fk1["project"]["id"]
        self.assertEqual(self._count("projects"), 2)

        # 同一用户再次 fork：不创建新项目，返回现有项目
        fk2 = self._fork("u_other", sid)
        self.assertTrue(fk2["already"])
        self.assertEqual(fk2["project"]["id"], fk_pid)
        self.assertEqual(fk2["project"]["code"], fk1["project"]["code"])
        self.assertEqual(fk2["project"]["name"], "可重复 Fork 项目")
        self.assertEqual(fk2["showcase_id"], sid)
        self.assertEqual(fk2["prompt_count"], 13)
        self.assertEqual(fk2["fork_of"]["showcase_id"], sid)
        self.assertEqual(self._count("projects"), 2)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid,)), 1)
        self.assertEqual(self._count("prompt_versions", "project_id = ?", (fk_pid,)), 13)
        src = community.get_showcase(self.store, sid, self._u("u_other"))
        self.assertEqual(src["forks"], 1)
        self.assertEqual(src["forked_from_project_id"], fk_pid)

        # 其他用户 fork：新建项目；再次 fork 也返回自己的项目
        fk3 = self._fork("u_third", sid)
        self.assertFalse(fk3["already"])
        fk2_pid = fk3["project"]["id"]
        self.assertNotEqual(fk2_pid, fk_pid)
        self.assertNotEqual(fk3["project"]["code"], fk1["project"]["code"])
        self.assertEqual(self._count("projects"), 3)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid,)), 2)
        fk4 = self._fork("u_third", sid)
        self.assertTrue(fk4["already"])
        self.assertEqual(fk4["project"]["id"], fk2_pid)
        self.assertEqual(self._count("projects"), 3)

        # 第一个用户再次 fork 仍返回最早那个项目
        fk5 = self._fork("u_other", sid)
        self.assertTrue(fk5["already"])
        self.assertEqual(fk5["project"]["id"], fk_pid)
        self.assertEqual(self._count("projects"), 3)

        src = community.get_showcase(self.store, sid, None)
        self.assertEqual(src["forks"], 2)
        self.assertEqual(src["stats"]["forks"], 2)
        third_view = community.get_showcase(self.store, sid, self._u("u_third"))
        self.assertTrue(third_view["forked"])
        self.assertEqual(third_view["forked_from_project_id"], fk2_pid)
        fk2_pid_view = community.fork(self.store, "u_other", sid)["project"]["id"]
        self.assertEqual(fk2_pid_view, fk_pid)
        other_view = community.get_showcase(self.store, sid, self._u("u_other"))
        self.assertEqual(other_view["forked_from_project_id"], fk_pid)

    def test_fork_permissions_and_rules(self) -> None:
        p = self._make_project(owner="u_owner", name="公开可 Fork")
        s = self._publish(p["id"], title="公开可 Fork")["showcase"]
        sid = s["id"]

        # 未登录
        err = self._api_error(community.fork, self.store, "", sid)
        self._assert_error(err, "UNAUTHENTICATED", 401)
        # 不存在的分享
        err = self._api_error(community.fork, self.store, "u_other", "sc_missing")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        # 不能 fork 自己
        err = self._api_error(community.fork, self.store, "u_owner", sid)
        self._assert_error(err, "CANNOT_FORK", 422)
        self.assertEqual(self._count("showcase_forks"), 0)
        self.assertEqual(self._count("projects"), 1)

        # 普通用户、编辑成员、管理员都可以 fork（不是自己的公开分享）
        self._add_member(p["id"], "u_editor", "editor")
        fk_editor = self._fork("u_editor", sid)
        self.assertFalse(fk_editor["already"])
        self.assertEqual(fk_editor["project"]["data"]["name"], "公开可 Fork")
        fk_admin = self._fork("u_admin", sid)
        self.assertFalse(fk_admin["already"])
        self.assertEqual(self._count("projects"), 3)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid,)), 2)
        # 作者本人仍然不能 fork
        err = self._api_error(community.fork, self.store, "u_owner", sid)
        self._assert_error(err, "CANNOT_FORK", 422)

        # 私有分享：陌生人 404、管理员/作者 422 CANNOT_FORK
        p_priv = self._make_project(owner="u_owner", name="私有不可 Fork")
        priv = self._publish(p_priv["id"], visibility="private", title="私有不可 Fork", readme="私有说明")["showcase"]
        err = self._api_error(community.fork, self.store, "u_other", priv["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.fork, self.store, "", priv["id"])
        self._assert_error(err, "UNAUTHENTICATED", 401)
        for uid in ("u_admin", "u_owner"):
            err = self._api_error(community.fork, self.store, uid, priv["id"])
            self._assert_error(err, "CANNOT_FORK", 422)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (priv["id"],)), 0)

        # 下架分享：陌生人 404；作者/管理员 422
        p_hid = self._make_project(owner="u_owner", name="下架不可 Fork")
        hid = self._publish(p_hid["id"], title="下架不可 Fork", readme="下架说明")["showcase"]
        community.admin_set_status(self.store, hid["id"], "hidden")
        err = self._api_error(community.fork, self.store, "u_other", hid["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        for uid in ("u_admin", "u_owner"):
            err = self._api_error(community.fork, self.store, uid, hid["id"])
            self._assert_error(err, "CANNOT_FORK", 422)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (hid["id"],)), 0)

        # 非法/缺失分享 id 的 fork 不产生副作用
        self.assertEqual(self._count("projects"), 5)

    def test_fork_then_publish_and_delete_source(self) -> None:
        p = self._make_project(owner="u_owner", name="校园二手书交易平台")
        s1 = self._publish(p["id"], title="校园二手书交易平台", readme="手工 README：原作说明")["showcase"]
        sid1 = s1["id"]

        # u_other fork 后直接发布自己的分享：source_showcase / forked_from 指向原作
        fk = self._fork("u_other", sid1)
        fk_pid = fk["project"]["id"]
        s2 = community.publish(
            self.store,
            "u_other",
            fk_pid,
            {
                "title": "我的 Fork 版本",
                "tagline": "基于原作改写",
                "tags": ["课程项目"],
                "readme": "Fork 版说明",
                "visibility": "public",
            },
        )["showcase"]
        sid2 = s2["id"]
        self.assertNotEqual(sid2, sid1)
        self.assertEqual(s2["project_id"], fk_pid)
        self.assertEqual(s2["author"]["name"], "陈同学")
        self.assertEqual(s2["author"]["id"], "u_other")
        expected_source = {"id": sid1, "title": "校园二手书交易平台", "author_name": "林晓雨"}
        self.assertEqual(s2["source_showcase"], expected_source)
        self.assertEqual(s2["forked_from"], expected_source)
        self.assertFalse(s2["forked"])
        self.assertEqual(s2["forked_from_project_id"], "")
        self.assertEqual(s2["readme"], "Fork 版说明")
        self.assertFalse(s2["readme_auto"])
        self.assertTrue(s2["is_author"])
        self.assertEqual(s2["prompt_count"], 13)
        self.assertEqual(len(s2["prompts"]), 13)
        # 快照来自 fork 项目的脱敏数据
        self.assertEqual(s2["project_snapshot"]["name"], "校园二手书交易平台")
        row = self.store._conn.execute("SELECT * FROM showcases WHERE id = ?", (sid2,)).fetchone()
        self.assertEqual(row["source_showcase_id"], sid1)
        self.assertEqual(row["source_showcase_title"], "校园二手书交易平台")
        self.assertEqual(row["source_author_name"], "林晓雨")

        # 公开列表里带 source_showcase / forked_from
        anon = community.list_showcases(self.store, None, sort="latest")
        cards = {x["id"]: x for x in anon["items"]}
        self.assertEqual(cards[sid2]["source_showcase"], expected_source)
        self.assertEqual(cards[sid2]["forked_from"], expected_source)
        self.assertFalse(cards[sid2]["forked"])
        self.assertEqual(cards[sid2]["forked_from_project_id"], "")

        # 第三方 fork 这个 fork 版：source 指向 s2（链式）
        fk2 = self._fork("u_third", sid2)
        fk2_pid = fk2["project"]["id"]
        self.assertEqual(fk2["project"]["data"]["name"], "校园二手书交易平台")
        self.assertEqual(
            fk2["project"]["source_showcase"],
            {"showcase_id": sid2, "title": "我的 Fork 版本", "author_name": "陈同学"},
        )
        self.assertEqual(fk2["project"]["source_showcase_id"], sid2)
        row2 = self.store._conn.execute("SELECT * FROM projects WHERE id = ?", (fk2_pid,)).fetchone()
        self.assertEqual(row2["source_showcase_id"], sid2)
        self.assertEqual(row2["source_showcase_title"], "我的 Fork 版本")
        self.assertEqual(row2["source_author_name"], "陈同学")

        # 原作者删除源分享：fork 项目保留，s2 的来源信息保留
        self.assertEqual(community.delete_showcase(self.store, "u_owner", sid1), {"ok": True})
        err = self._api_error(community.get_showcase, self.store, sid1, None)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid1,)), 0)
        # fork 项目仍在，且 source 字段保留
        keep = self.store._conn.execute("SELECT * FROM projects WHERE id = ?", (fk_pid,)).fetchone()
        self.assertIsNotNone(keep)
        self.assertEqual(keep["source_showcase_id"], sid1)
        self.assertEqual(keep["source_showcase_title"], "校园二手书交易平台")
        self.assertEqual(keep["source_author_name"], "林晓雨")
        self.assertEqual(self._count("prompt_versions", "project_id = ?", (fk_pid,)), 13)
        keep2 = self.store._conn.execute("SELECT * FROM projects WHERE id = ?", (fk2_pid,)).fetchone()
        self.assertIsNotNone(keep2)
        self.assertEqual(keep2["source_showcase_id"], sid2)

        # s2 详情：来源信息仍完整；列表公开只剩 s2
        s2_view = community.get_showcase(self.store, sid2, None)
        self.assertEqual(s2_view["source_showcase"], expected_source)
        self.assertEqual(s2_view["forked_from"], expected_source)
        self.assertEqual(s2_view["forks"], 1)
        self.assertEqual([x["id"] for x in community.list_showcases(self.store, None)["items"]], [sid2])
        # u_third 的 forked 标记指向 fk2_pid
        third = community.get_showcase(self.store, sid2, self._u("u_third"))
        self.assertTrue(third["forked"])
        self.assertEqual(third["forked_from_project_id"], fk2_pid)
        self.assertEqual(third["source_showcase"], expected_source)
        # 原作者（u_owner）看 s2：非作者，可 fork，来源仍展示
        owner_view = community.get_showcase(self.store, sid2, self._u("u_owner"))
        self.assertFalse(owner_view["is_author"])
        self.assertTrue(owner_view["can_fork"])
        self.assertEqual(owner_view["source_showcase"], expected_source)
        self.assertEqual(owner_view["forked_from_project_id"], "")
        # 源项目仍在，可重新发布（新 showcase id，新时间线）
        s1_again = self._publish(p["id"], title="原作重新发布")["showcase"]
        self.assertNotEqual(s1_again["id"], sid1)
        self.assertEqual(s1_again["project_id"], p["id"])
        self.assertIsNone(s1_again["source_showcase"])
        self.assertEqual(s1_again["forks"], 0)
        self.assertEqual(self._count("showcases"), 2)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (s1_again["id"],)), 0)


# ===========================================================================
# 成果（artifacts）
# ===========================================================================


class ArtifactTests(CommunityTestBase):
    def test_add_all_artifact_kinds(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        ex = self._add_execution(p["id"], "diagrams", output="执行结果正文")
        ex_name = registry.AGENTS["diagrams"]["name"]

        # execution：默认标题 + 固化执行输出
        a_exec = self._add_artifact("u_owner", sid, kind="execution", execution_id=ex)
        self.assertEqual(a_exec["kind"], "execution")
        self.assertEqual(a_exec["title"], f"{ex_name} 执行成果")
        self.assertEqual(a_exec["execution_id"], ex)
        self.assertEqual(a_exec["agent_key"], "diagrams")
        self.assertEqual(a_exec["agent_name"], ex_name)
        self.assertEqual(a_exec["provider"], "sandbox")
        self.assertEqual(a_exec["model"], "demo-model")
        self.assertEqual(a_exec["content"], "执行结果正文")
        self.assertEqual(a_exec["url"], "")
        self.assertEqual(a_exec["asset_id"], "")
        self.assertTrue(a_exec["can_delete"])
        self.assertRegex(a_exec["id"], r"^art_")

        # text：默认标题
        a_text = self._add_artifact("u_owner", sid, kind="text", content="文字成果正文")
        self.assertEqual(a_text["kind"], "text")
        self.assertEqual(a_text["title"], "文字成果")
        self.assertEqual(a_text["content"], "文字成果正文")
        self.assertEqual(a_text["url"], "")
        # text：自定义标题与 agent_key
        a_text2 = self._add_artifact(
            "u_owner", sid, kind="text", title="  自定义标题  ", content="正文 2", agent_key="docs"
        )
        self.assertEqual(a_text2["title"], "自定义标题")
        self.assertEqual(a_text2["agent_key"], "docs")

        # link：默认标题为 host + 链接
        a_link = self._add_artifact("u_owner", sid, kind="link", url="https://example.com/demo")
        self.assertEqual(a_link["kind"], "link")
        self.assertEqual(a_link["url"], "https://example.com/demo")
        self.assertEqual(a_link["title"], "example.com 链接")
        a_link2 = self._add_artifact("u_owner", sid, kind="link", title="演示视频", url="https://example.com/video")
        self.assertEqual(a_link2["title"], "演示视频")

        # asset：先用 upload 上传，再添加为成果
        asset = self._upload("u_owner", sid, "原型图.png", b"\x89PNG\r\n\x1a\n-fake-png", "image/png")
        a_asset = self._add_artifact("u_owner", sid, kind="asset", asset_id=asset["id"])
        self.assertEqual(a_asset["kind"], "asset")
        self.assertEqual(a_asset["asset_id"], asset["id"])
        self.assertEqual(a_asset["title"], "原型图.png")
        self.assertEqual(a_asset["url"], f"/api/community/assets/{asset['id']}")
        self.assertEqual(a_asset["filename"], "原型图.png")
        self.assertEqual(a_asset["mime"], "image/png")
        self.assertEqual(a_asset["size"], asset["size"])

        # 详情里顺序与 artifact_count 一致
        detail = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual(detail["artifact_count"], 6)
        self.assertEqual(
            [a["kind"] for a in detail["artifacts"]],
            ["execution", "text", "text", "link", "link", "asset"],
        )
        self.assertTrue(all(a["can_delete"] for a in detail["artifacts"]))
        prompt_count_before = self._count("prompt_versions", "project_id = ?", (p["id"],))
        self.assertEqual(prompt_count_before, 13)

    def test_add_artifact_validation_and_permissions(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        other = self._make_project(owner="u_other", name="其他项目")
        other_show = self._publish(other["id"], uid="u_other", title="其他作品")["showcase"]
        other_asset = self._upload("u_other", other_show["id"], "别的.txt", b"other", "text/plain")
        ex_done = self._add_execution(p["id"], "diagrams", output="done 输出")
        ex_running = self._add_execution(p["id"], "frontend", status="running", output="未完成")
        ex_foreign = self._add_execution(other["id"], "diagrams", output="别的项目")

        # 未登录
        err = self._api_error(community.add_artifact, self.store, "", sid, {"kind": "text", "content": "x"})
        self._assert_error(err, "UNAUTHENTICATED", 401)
        # 陌生人 / 编辑成员：公开分享 403
        for uid in ("u_other", "u_editor"):
            err = self._api_error(community.add_artifact, self.store, uid, sid, {"kind": "text", "content": "x"})
            self._assert_error(err, "FORBIDDEN", 403)
        self._add_member(p["id"], "u_editor", "editor")
        err = self._api_error(community.add_artifact, self.store, "u_editor", sid, {"kind": "text", "content": "x"})
        self._assert_error(err, "FORBIDDEN", 403)
        # 不存在 / 私有他人：404
        err = self._api_error(community.add_artifact, self.store, "u_owner", "sc_missing", {"kind": "text", "content": "x"})
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        p_priv = self._make_project(owner="u_owner", name="私有项目")
        priv = self._publish(p_priv["id"], visibility="private", title="私有作品")["showcase"]
        err = self._api_error(community.add_artifact, self.store, "u_other", priv["id"], {"kind": "text", "content": "x"})
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # kind 校验
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "diagram", "content": "x"})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="kind")
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"content": "x"})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="kind")
        # title 校验
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "text", "content": "x", "title": 123})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="title")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "text", "content": "x", "title": "x" * 201}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="title")

        # execution 校验
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "execution"})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="execution_id")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "execution", "execution_id": "ex_missing"}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="execution_id")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "execution", "execution_id": ex_running}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="execution_id")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "execution", "execution_id": ex_foreign}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="execution_id")
        ex_art = self._add_artifact("u_owner", sid, kind="execution", execution_id=ex_done)
        self.assertEqual(ex_art["execution_id"], ex_done)
        # 同一执行记录重复固化 → 409
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "execution", "execution_id": ex_done}
        )
        self._assert_error(err, "ARTIFACT_DUPLICATE", 409)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 1)

        # text 校验
        for bad in ({}, {"content": ""}, {"content": "   "}, {"content": 123}, {"content": "x" * 20001}):
            err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "text", **bad})
            self._assert_error(err, "VALIDATION_FAILED", 422, field="content")
        ok_text = self._add_artifact("u_owner", sid, kind="text", content="x" * 20000)
        self.assertEqual(len(ok_text["content"]), 20000)

        # link 校验
        for bad in ({}, {"url": ""}, {"url": "ftp://example.com/x"}, {"url": "javascript:alert(1)"}, {"url": "https://" + "a" * 2000}):
            err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "link", **bad})
            self._assert_error(err, "VALIDATION_FAILED", 422, field="url")
        ok_link = self._add_artifact("u_owner", sid, kind="link", url="http://example.com/ok")
        self.assertEqual(ok_link["url"], "http://example.com/ok")

        # asset 校验
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "asset"})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="asset_id")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "asset", "asset_id": "as_missing"}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="asset_id")
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "asset", "asset_id": other_asset["id"]}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="asset_id")
        asset = self._upload("u_owner", sid, "说明.txt", b"asset body", "text/plain")
        ok_asset = self._add_artifact("u_owner", sid, kind="asset", asset_id=asset["id"])
        self.assertEqual(ok_asset["asset_id"], asset["id"])
        err = self._api_error(
            community.add_artifact, self.store, "u_owner", sid, {"kind": "asset", "asset_id": asset["id"]}
        )
        self._assert_error(err, "ARTIFACT_DUPLICATE", 409)

        # 管理员可添加（可管理所有）
        admin_art = self._add_artifact("u_admin", sid, kind="text", title="管理员加的", content="管理正文")
        self.assertEqual(admin_art["title"], "管理员加的")
        detail = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual(detail["artifact_count"], len(detail["artifacts"]))
        self.assertEqual(detail["artifact_count"], 5)

    def test_artifact_limit_and_delete(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        arts = [self._add_artifact("u_owner", sid, kind="text", title=f"成果{i}", content=f"正文{i}") for i in range(12)]
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 12)
        # 第 13 个：422
        err = self._api_error(community.add_artifact, self.store, "u_owner", sid, {"kind": "text", "content": "多一个"})
        self._assert_error(err, "VALIDATION_FAILED", 422, field="kind")
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 12)
        # 发布/更新（不带 execution ids）不会丢成果
        s2 = community.update_showcase(self.store, "u_owner", sid, {"title": "满成果分享"})["showcase"]
        self.assertEqual(s2["artifact_count"], 12)

        # 删除他人成果：公开 → 403；私有 → 404
        target = arts[0]["id"]
        err = self._api_error(community.delete_artifact, self.store, "u_other", target)
        self._assert_error(err, "FORBIDDEN", 403)
        err = self._api_error(community.delete_artifact, self.store, "u_editor", target)
        self._assert_error(err, "FORBIDDEN", 403)
        err = self._api_error(community.delete_artifact, self.store, "", target)
        self._assert_error(err, "UNAUTHENTICATED", 401)
        err = self._api_error(community.delete_artifact, self.store, "u_owner", "art_missing")
        self._assert_error(err, "ARTIFACT_NOT_FOUND", 404)

        # 作者删除：只删成果记录，不删执行/附件文件
        ex = self._add_execution(p["id"], "docs", output="执行输出去固化")
        # 已满 12，先删一个再加 execution
        self.assertEqual(community.delete_artifact(self.store, "u_owner", arts[0]["id"]), {"ok": True})
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 11)
        self.assertEqual(self._count("showcase_artifacts", "id = ?", (arts[0]["id"],)), 0)
        self.assertEqual(self._count("ai_executions", "id = ?", (ex,)), 1)
        ex_art = self._add_artifact("u_owner", sid, kind="execution", execution_id=ex)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 12)

        # 删除 execution 成果：执行记录仍在
        self.assertEqual(community.delete_artifact(self.store, "u_owner", ex_art["id"]), {"ok": True})
        self.assertEqual(self._count("ai_executions", "id = ?", (ex,)), 1)
        # 管理员可删
        self.assertEqual(community.delete_artifact(self.store, "u_admin", arts[1]["id"]), {"ok": True})
        detail = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual(detail["artifact_count"], 10)
        self.assertEqual(detail["artifact_count"], len(detail["artifacts"]))

        # 私有分享的成果：陌生人 404；作者可删
        p2 = self._make_project(owner="u_owner", name="私有成果项目")
        s_priv = self._publish(p2["id"], visibility="private", title="私有成果分享")["showcase"]
        a_priv = self._add_artifact("u_owner", s_priv["id"], kind="text", content="私有成果")
        err = self._api_error(community.delete_artifact, self.store, "u_other", a_priv["id"])
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.delete_artifact(self.store, "u_owner", a_priv["id"]), {"ok": True})
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (s_priv["id"],)), 0)
        self.assertEqual(community.get_showcase(self.store, s_priv["id"], self._u("u_owner"))["artifact_count"], 0)

        # 删除分享后，其成果也一并清理
        p3 = self._make_project(owner="u_owner", name="待删成果项目")
        s3 = self._publish(p3["id"], title="待删成果分享")["showcase"]
        self._add_artifact("u_owner", s3["id"], kind="text", content="待删成果")
        self.assertEqual(community.delete_showcase(self.store, "u_owner", s3["id"]), {"ok": True})
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (s3["id"],)), 0)


# ===========================================================================
# 附件（assets）
# ===========================================================================


class AssetTests(CommunityTestBase):
    def test_upload_and_get_asset(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]

        # PNG（inline）
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"fake-png-payload" * 10
        asset = self._upload("u_owner", sid, "原型图.png", png_bytes, "image/png")
        self.assertRegex(asset["id"], r"^as_")
        self.assertEqual(asset["filename"], "原型图.png")
        self.assertEqual(asset["mime"], "image/png")
        self.assertEqual(asset["size"], len(png_bytes))
        self.assertEqual(asset["url"], f"/api/community/assets/{asset['id']}")
        self.assertTrue(asset["inline"])
        self.assertTrue(asset["created_at"])
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 1)

        # 磁盘落盘：<DATA_DIR>/community_assets/<uuid>.<ext>
        root = self.data_dir / "community_assets"
        self.assertTrue(root.is_dir())
        files = [x for x in root.iterdir() if x.is_file()]
        self.assertEqual(len(files), 1)
        self.assertRegex(files[0].name, r"^[0-9a-f]{32}\.png$")
        self.assertEqual(files[0].read_bytes(), png_bytes)
        row = self.store._conn.execute("SELECT * FROM showcase_assets WHERE id = ?", (asset["id"],)).fetchone()
        self.assertEqual(row["storage_path"], f"community_assets/{files[0].name}")
        self.assertEqual(row["owner_id"], "u_owner")

        # get_asset：匿名可读公开分享附件
        got = community.get_asset(self.store, asset["id"], None)
        self.assertEqual(got["asset"], asset)
        self.assertNotIn("storage_path", got["asset"])
        self.assertNotIn("path", got["asset"])
        self.assertEqual(Path(got["path"]), files[0].resolve())
        self.assertTrue(Path(got["path"]).is_absolute())
        self.assertEqual(Path(got["path"]).read_bytes(), png_bytes)

        # 文本附件 / PDF / 其它白名单类型
        txt = self._upload("u_owner", sid, "说明.txt", b"plain text", "text/plain")
        self.assertFalse(txt["inline"])
        self.assertEqual(txt["mime"], "text/plain")
        md = self._upload("u_owner", sid, "README.md", b"# md", None)
        self.assertEqual(md["mime"], "text/markdown")
        pdf = self._upload("u_owner", sid, "方案.pdf", b"%PDF-1.4 fake", "application/pdf")
        self.assertTrue(pdf["inline"])
        self.assertEqual(pdf["mime"], "application/pdf")
        mmd = self._upload("u_owner", sid, "架构图.mmd", b"graph TD;", None)
        self.assertEqual(mmd["mime"], "text/plain")
        # 未声明 mime 时按扩展名 canonical
        png2 = self._upload("u_owner", sid, "无声明.png", b"\x89PNG\r\n\x1a\n2", None)
        self.assertEqual(png2["mime"], "image/png")
        self.assertTrue(png2["inline"])
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 6)

        # content_base64 兼容字段
        body = {"filename": "兼容.txt", "content_base64": _b64(b"compat"), "mime": "text/plain"}
        compat = community.upload_asset(self.store, "u_owner", sid, body)["asset"]
        self.assertEqual(compat["size"], 6)
        got_compat = community.get_asset(self.store, compat["id"], None)
        self.assertEqual(Path(got_compat["path"]).read_bytes(), b"compat")

        # 管理员也可上传/读取
        admin_asset = self._upload("u_admin", sid, "管理附件.txt", b"admin", "text/plain")
        self.assertEqual(Path(community.get_asset(self.store, admin_asset["id"], None)["path"]).read_bytes(), b"admin")

        # 不存在的附件
        err = self._api_error(community.get_asset, self.store, "as_missing", None)
        self._assert_error(err, "ASSET_NOT_FOUND", 404)
        err = self._api_error(community.get_asset, self.store, "as_missing", self._u("u_admin"))
        self._assert_error(err, "ASSET_NOT_FOUND", 404)

    def test_asset_validation(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]

        # 未登录
        err = self._api_error(community.upload_asset, self.store, "", sid, {"filename": "a.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "UNAUTHENTICATED", 401)
        # 陌生人 / 编辑成员：公开 403
        err = self._api_error(community.upload_asset, self.store, "u_other", sid, {"filename": "a.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "FORBIDDEN", 403)
        self._add_member(p["id"], "u_editor", "editor")
        err = self._api_error(community.upload_asset, self.store, "u_editor", sid, {"filename": "a.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "FORBIDDEN", 403)
        err = self._api_error(community.upload_asset, self.store, "u_owner", "sc_missing", {"filename": "a.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 文件名 / 扩展名
        cases = [
            ({}, "filename"),
            ({"filename": 123, "data_b64": _b64(b"x")}, "filename"),
            ({"filename": "a.exe", "data_b64": _b64(b"x")}, "filename"),
            ({"filename": "a.svg", "data_b64": _b64(b"<svg/>")}, "filename"),
            ({"filename": "a.html", "data_b64": _b64(b"<h1>x</h1>")}, "filename"),
            ({"filename": "a", "data_b64": _b64(b"x")}, "filename"),
            ({"filename": "a.txt", "mime": "text/plain", "data_b64": ""}, "data_b64"),
            ({"filename": "a.txt", "mime": "text/plain"}, "data_b64"),
            ({"filename": "a.txt", "mime": "text/plain", "data_b64": "!!!not-base64!!!"}, "data_b64"),
            ({"filename": "a.txt", "mime": "text/plain", "data_b64": _b64(b"")}, "data_b64"),
            # 声明 mime 与扩展名不匹配
            ({"filename": "a.png", "mime": "text/plain", "data_b64": _b64(b"data")}, "mime"),
            ({"filename": "a.txt", "mime": "image/png", "data_b64": _b64(b"data")}, "mime"),
            ({"filename": "a.pdf", "mime": "application/zip", "data_b64": _b64(b"data")}, "mime"),
        ]
        for body, field in cases:
            err = self._api_error(community.upload_asset, self.store, "u_owner", sid, body)
            self._assert_error(err, "VALIDATION_FAILED", 422, field=field)
        self.assertEqual(self._count("showcase_assets"), 0)

        # 允许 octet-stream / 缺失 mime（按扩展名 canonical）
        body = {"filename": "a.txt", "mime": "application/octet-stream", "data_b64": _b64(b"x")}
        ok = community.upload_asset(self.store, "u_owner", sid, body)["asset"]
        self.assertEqual(ok["mime"], "text/plain")

        # 6MB 上限：恰好 6MB 允许，多 1 字节拒绝
        limit = community.ASSET_MAX_BYTES
        self.assertEqual(limit, 6 * 1024 * 1024)
        big = b"a" * limit
        ok_big = community.upload_asset(
            self.store, "u_owner", sid, {"filename": "big.txt", "mime": "text/plain", "data_b64": _b64(big)}
        )["asset"]
        self.assertEqual(ok_big["size"], limit)
        over = b"a" * (limit + 1)
        err = self._api_error(
            community.upload_asset,
            self.store,
            "u_owner",
            sid,
            {"filename": "over.txt", "mime": "text/plain", "data_b64": _b64(over)},
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="data_b64")
        # 未产生超限文件/记录
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 2)
        root = self.data_dir / "community_assets"
        files = [x for x in root.iterdir() if x.is_file()]
        self.assertEqual(len(files), 2)
        self.assertTrue(all(x.stat().st_size <= limit for x in files))

        # 文件名清洗：路径只保留 basename，危险字符被替换
        weird = self._upload("u_owner", sid, "../../evil/..\\ 报告（终版）.txt", b"weird", "text/plain")
        self.assertNotIn("/", weird["filename"])
        self.assertNotIn("\\", weird["filename"])
        self.assertNotIn("..", weird["filename"])
        self.assertIn("报告", weird["filename"])
        got = community.get_asset(self.store, weird["id"], None)
        self.assertEqual(Path(got["path"]).parent, root.resolve())
        self.assertTrue(Path(got["path"]).is_file())

    def test_asset_limit_and_visibility(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        assets = [self._upload("u_owner", sid, f"a{i}.txt", f"body{i}".encode(), "text/plain") for i in range(8)]
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 8)
        # 第 9 个：422
        err = self._api_error(
            community.upload_asset, self.store, "u_owner", sid, {"filename": "a9.txt", "mime": "text/plain", "data_b64": _b64(b"x")}
        )
        self._assert_error(err, "VALIDATION_FAILED", 422, field="filename")
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 8)

        # 私有分享附件：公开读者 404；作者/管理员可读；匿名上传私有 → 401，他人 → 404
        p2 = self._make_project(owner="u_owner", name="私有附件项目")
        s_priv = self._publish(p2["id"], visibility="private", title="私有附件分享")["showcase"]
        priv_asset = self._upload("u_owner", s_priv["id"], "私密.txt", b"secret", "text/plain")
        err = self._api_error(community.get_asset, self.store, priv_asset["id"], None)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.get_asset, self.store, priv_asset["id"], self._u("u_other"))
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(Path(community.get_asset(self.store, priv_asset["id"], self._u("u_owner"))["path"]).read_bytes(), b"secret")
        self.assertEqual(Path(community.get_asset(self.store, priv_asset["id"], self._u("u_admin"))["path"]).read_bytes(), b"secret")
        err = self._api_error(community.upload_asset, self.store, "", s_priv["id"], {"filename": "x.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "UNAUTHENTICATED", 401)
        err = self._api_error(community.upload_asset, self.store, "u_other", s_priv["id"], {"filename": "x.txt", "data_b64": _b64(b"x")})
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 下架后：公开附件也不可匿名读
        hid = self._publish(self._make_project(owner="u_owner", name="下架附件项目")["id"], title="下架附件分享")["showcase"]
        hid_asset = self._upload("u_owner", hid["id"], "下架.txt", b"hidden", "text/plain")
        self.assertTrue(Path(community.get_asset(self.store, hid_asset["id"], None)["path"]).is_file())
        community.admin_set_status(self.store, hid["id"], "hidden")
        err = self._api_error(community.get_asset, self.store, hid_asset["id"], None)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.get_asset, self.store, hid_asset["id"], self._u("u_other"))
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertTrue(Path(community.get_asset(self.store, hid_asset["id"], self._u("u_owner"))["path"]).is_file())
        self.assertTrue(Path(community.get_asset(self.store, hid_asset["id"], self._u("u_admin"))["path"]).is_file())

    def test_asset_traversal_and_delete_cleanup(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        root = (self.data_dir / "community_assets").resolve()
        # 目录外的“机密”文件：任何路径穿越读取/删除都不得触及它
        outside = self.data_dir / "keep_outside.txt"
        outside.write_bytes(b"top-secret-outside")
        sibling = root.parent / "keep_outside.txt"
        self.assertEqual(outside.resolve(), sibling.resolve())

        asset1 = self._upload("u_owner", sid, "正常一.txt", b"normal-1", "text/plain")
        real1 = community.get_asset(self.store, asset1["id"], None)["path"]
        asset2 = self._upload("u_owner", sid, "正常二.txt", b"normal-2", "text/plain")
        real2 = community.get_asset(self.store, asset2["id"], None)["path"]
        asset3 = self._upload("u_owner", sid, "正常三.txt", b"normal-3", "text/plain")
        real3 = community.get_asset(self.store, asset3["id"], None)["path"]
        for path in (real1, real2, real3):
            self.assertEqual(Path(path).parent, root)
            self.assertTrue(Path(path).is_file())

        def tamper(aid: str, storage: str) -> None:
            self.store._conn.execute("UPDATE showcase_assets SET storage_path = ? WHERE id = ?", (storage, aid))
            self.store._conn.commit()

        bad_paths = [
            "../keep_outside.txt",
            "..\\keep_outside.txt",
            "sub/../../keep_outside.txt",
            str(outside),
            "C:\\Windows\\win.ini",
            "..",
            ".",
            "",
        ]
        for bad in bad_paths:
            tamper(asset2["id"], bad)
            err = self._api_error(community.get_asset, self.store, asset2["id"], None)
            self._assert_error(err, "ASSET_NOT_FOUND", 404)
            if "不存在" not in err.message and "不合法" not in err.message:
                self.fail(f"unexpected message for {bad!r}: {err.message}")
            self.assertEqual(outside.read_bytes(), b"top-secret-outside")
        # 只有 basename 的缺失文件：404（不泄露也不越界）
        tamper(asset2["id"], "missing_file.txt")
        err = self._api_error(community.get_asset, self.store, asset2["id"], None)
        self._assert_error(err, "ASSET_NOT_FOUND", 404)
        # 恢复正常存储路径，后续删除应清理磁盘文件
        tamper(asset2["id"], f"community_assets/{Path(real2).name}")

        # 第三个附件被篡改为越界路径：删除分享时不得删除目录外文件；无法定位的孤儿文件保留
        tamper(asset3["id"], "../keep_outside.txt")
        self.assertEqual(community.delete_showcase(self.store, "u_owner", sid), {"ok": True})
        self.assertEqual(self._count("showcase_assets"), 0)
        self.assertEqual(self._count("showcase_artifacts"), 0)
        self.assertFalse(Path(real1).exists())
        self.assertFalse(Path(real2).exists())
        self.assertTrue(Path(real3).exists())
        self.assertTrue(outside.exists())
        self.assertEqual(outside.read_bytes(), b"top-secret-outside")

        # 正常清理：另一个分享的附件在其删除时被删除，目录外文件不受影响
        p2 = self._make_project(owner="u_owner", name="清理项目")
        s2 = self._publish(p2["id"], title="清理分享")["showcase"]
        a2 = self._upload("u_owner", s2["id"], "清理.txt", b"cleanup", "text/plain")
        path2 = community.get_asset(self.store, a2["id"], None)["path"]
        self.assertTrue(Path(path2).is_file())
        self.assertEqual(community.delete_showcase(self.store, "u_owner", s2["id"]), {"ok": True})
        self.assertFalse(Path(path2).exists())
        remaining = {x.name for x in root.iterdir() if x.is_file()}
        self.assertEqual(remaining, {Path(real3).name})
        self.assertTrue(outside.exists())


# ===========================================================================
# 管理后台：下架 / 恢复
# ===========================================================================


class AdminTests(CommunityTestBase):
    def test_admin_hide_and_restore(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"], title="公开作品")["showcase"]
        sid = s["id"]
        art = self._add_artifact("u_owner", sid, kind="text", title="隐藏前成果", content="成果正文")
        community.star(self.store, "u_other", sid)
        fk = community.fork(self.store, "u_other", sid)
        fk_pid = fk["project"]["id"]
        t_pub = s["published_at"]

        ret = community.admin_set_status(self.store, sid, "hidden")
        # 返回裸 Detail（admin viewer）
        self.assertEqual(ret["id"], sid)
        self.assertEqual(ret["status"], "hidden")
        self.assertEqual(ret["title"], "公开作品")
        self.assertEqual(ret["project_id"], p["id"])
        self.assertTrue(ret["can_edit"])
        self.assertTrue(ret["can_delete"])
        self.assertFalse(ret["is_author"])
        self.assertEqual(ret["author"]["name"], "林晓雨")
        self.assertNotIn("email", ret["author"])
        self.assertEqual(len(ret["prompts"]), 13)
        self.assertEqual([a["title"] for a in ret["artifacts"]], ["隐藏前成果"])
        self.assertTrue(all(a["can_delete"] for a in ret["artifacts"]))
        self.assertTrue(ret["readme_auto"])
        self.assertIn("# 校园二手书交易平台", ret["readme"])
        self.assertEqual(ret["stars"], 1)
        self.assertEqual(ret["forks"], 1)
        self.assertEqual(ret["forked_from_project_id"], "")

        # 软下架：关联数据全部保留，published_at 不变
        row = self.store._conn.execute("SELECT * FROM showcases WHERE id = ?", (sid,)).fetchone()
        self.assertEqual(row["status"], "hidden")
        self.assertEqual(row["published_at"], t_pub)
        self.assertEqual(self._count("showcase_prompts", "showcase_id = ?", (sid,)), 13)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 1)
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (sid,)), 1)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid,)), 1)

        # 公开列表/详情不可见
        self.assertEqual(community.list_showcases(self.store, None)["total"], 0)
        self.assertEqual(community.list_showcases(self.store, self._u("u_other"))["total"], 0)
        for viewer in (None, self._u("u_other"), self._u("u_f1"), self._u("u_editor")):
            err = self._api_error(community.get_showcase, self.store, sid, viewer)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 陌生人：star/fork/update/refresh/delete/add_artifact/upload 均 404
        for fn, args in (
            (community.star, ("u_other", sid)),
            (community.unstar, ("u_other", sid)),
            (community.fork, ("u_other", sid)),
            (community.update_showcase, ("u_other", sid, {"title": "越权"})),
            (community.refresh_showcase, ("u_other", sid)),
            (community.delete_showcase, ("u_other", sid)),
            (community.add_artifact, ("u_other", sid, {"kind": "text", "content": "x"})),
            (community.upload_asset, ("u_other", sid, {"filename": "a.txt", "data_b64": _b64(b"x")})),
            (community.delete_artifact, ("u_other", art["id"])),
        ):
            err = self._api_error(fn, self.store, *args)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 作者可见状态；mine 列表包含且标 hidden；不可 Star/Fork
        owner_view = community.get_showcase(self.store, sid, self._u("u_owner"))
        self.assertEqual(owner_view["status"], "hidden")
        self.assertTrue(owner_view["is_author"])
        self.assertTrue(owner_view["can_edit"])
        self.assertTrue(owner_view["can_delete"])
        self.assertFalse(owner_view["can_star"])
        self.assertFalse(owner_view["can_fork"])
        self.assertEqual(owner_view["stars"], 1)
        self.assertEqual(owner_view["forks"], 1)
        self.assertEqual(owner_view["stats"]["artifacts"], 1)
        mine = community.list_showcases(self.store, self._u("u_owner"), mine=True)
        self.assertEqual([x["id"] for x in mine["items"]], [sid])
        self.assertEqual(mine["items"][0]["status"], "hidden")
        self.assertFalse(mine["items"][0]["can_star"])
        self.assertFalse(mine["items"][0]["can_fork"])

        # 管理员后台：全部/按状态均可查
        admin_all = community.admin_list_showcases(self.store)
        self.assertEqual(admin_all["total"], 1)
        self.assertEqual(admin_all["items"][0]["status"], "hidden")
        self.assertEqual(admin_all["items"][0]["owner"]["email"], "lin.xiaoyu@example.edu.cn")
        self.assertEqual([x["id"] for x in community.admin_list_showcases(self.store, status="hidden")["items"]], [sid])
        self.assertEqual(community.admin_list_showcases(self.store, status="published")["total"], 0)

        # 作者在隐藏期间可改元信息/刷新，状态保持 hidden
        updated = community.update_showcase(self.store, "u_owner", sid, {"title": "隐藏期间的改名"})["showcase"]
        self.assertEqual(updated["title"], "隐藏期间的改名")
        self.assertEqual(updated["status"], "hidden")
        refreshed = community.refresh_showcase(self.store, "u_owner", sid)["showcase"]
        self.assertEqual(refreshed["status"], "hidden")
        self.assertEqual(refreshed["title"], "隐藏期间的改名")
        self.assertEqual(len(refreshed["prompts"]), 13)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 1)

        # 恢复发布：返回裸 Detail；重新可见；互动数据保留
        restored = community.admin_set_status(self.store, sid, "published")
        self.assertEqual(restored["id"], sid)
        self.assertEqual(restored["status"], "published")
        self.assertEqual(restored["title"], "隐藏期间的改名")
        self.assertEqual(restored["project_id"], p["id"])
        self.assertTrue(restored["can_edit"])
        self.assertFalse(restored["is_author"])
        self.assertEqual(restored["published_at"], t_pub)
        anon = community.get_showcase(self.store, sid, None)
        self.assertEqual(anon["status"], "published")
        self.assertEqual(anon["stars"], 1)
        self.assertEqual(anon["forks"], 1)
        self.assertEqual(community.list_showcases(self.store, None)["total"], 1)
        self.assertEqual([x["id"] for x in community.admin_list_showcases(self.store, status="published")["items"]], [sid])
        self.assertEqual(community.admin_list_showcases(self.store, status="hidden")["total"], 0)
        # 恢复后可继续 Star / Fork（已有 fork 返回 already=true）
        self.assertEqual(community.star(self.store, "u_other", sid), {"starred": True, "stars": 1})
        self.assertEqual(community.star(self.store, "u_f1", sid), {"starred": True, "stars": 2})
        again = community.fork(self.store, "u_other", sid)
        self.assertTrue(again["already"])
        self.assertEqual(again["project"]["id"], fk_pid)
        fk2 = community.fork(self.store, "u_third", sid)
        self.assertFalse(fk2["already"])
        self.assertEqual(community.get_showcase(self.store, sid, None)["forks"], 2)

        # 重复设为 published 幂等
        again_pub = community.admin_set_status(self.store, sid, "published")
        self.assertEqual(again_pub["status"], "published")
        self.assertEqual(again_pub["published_at"], t_pub)

        # 再下架也可行
        self.assertEqual(community.admin_set_status(self.store, sid, "hidden")["status"], "hidden")
        self.assertEqual(community.list_showcases(self.store, None)["total"], 0)

    def test_admin_set_status_validation(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"])["showcase"]
        sid = s["id"]
        for bad in ("deleted", "draft", "published2", 123):
            err = self._api_error(community.admin_set_status, self.store, sid, bad)
            self._assert_error(err, "VALIDATION_FAILED", 422, field="status")
        self.assertEqual(community.get_showcase(self.store, sid, None)["status"], "published")
        err = self._api_error(community.admin_set_status, self.store, "sc_missing", "hidden")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 私有分享也能被管理员下架/恢复
        p2 = self._make_project(owner="u_owner", name="私有下架项目")
        s2 = self._publish(p2["id"], visibility="private", title="私有下架分享", readme="私有说明")["showcase"]
        self.assertIsNone(s2["published_at"])
        hidden = community.admin_set_status(self.store, s2["id"], "hidden")
        self.assertEqual(hidden["status"], "hidden")
        self.assertEqual(hidden["visibility"], "private")
        self.assertFalse(hidden["can_star"])
        self.assertFalse(hidden["can_fork"])
        self.assertIsNone(hidden["published_at"])
        restored = community.admin_set_status(self.store, s2["id"], "published")
        self.assertEqual(restored["status"], "published")
        self.assertIsNone(restored["published_at"])  # 私有仍未发布过
        self.assertEqual(community.list_showcases(self.store, None)["total"], 1)  # 仅 s 公开
        self.assertEqual(community.get_showcase(self.store, s2["id"], self._u("u_owner"))["status"], "published")


# ===========================================================================
# 删除（作者硬删 / 管理员软下架）
# ===========================================================================


class DeleteTests(CommunityTestBase):
    def test_delete_hard_and_republish(self) -> None:
        p = self._make_project()
        s = self._publish(p["id"], title="可删除作品", readme="说明")["showcase"]
        sid = s["id"]
        self._add_artifact("u_owner", sid, kind="text", title="成果 A", content="正文 A")
        asset = self._upload("u_owner", sid, "附件.txt", b"attachment-body", "text/plain")
        asset_path = Path(community.get_asset(self.store, asset["id"], None)["path"])
        self.assertTrue(asset_path.is_file())
        community.star(self.store, "u_other", sid)
        community.star(self.store, "u_f1", sid)
        fk = community.fork(self.store, "u_other", sid)
        fk_pid = fk["project"]["id"]

        result = community.delete_showcase(self.store, "u_owner", sid)
        self.assertEqual(result, {"ok": True})

        # 分享与 5 张关联表全部清空
        self.assertEqual(self._count("showcases", "id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_prompts", "showcase_id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_assets", "showcase_id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_stars", "showcase_id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_forks", "showcase_id = ?", (sid,)), 0)
        self.assertFalse(asset_path.exists())

        # 详情/附件/列表：不可见
        for viewer in (None, self._u("u_owner"), self._u("u_admin")):
            err = self._api_error(community.get_showcase, self.store, sid, viewer)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.get_asset, self.store, asset["id"], None)
        self._assert_error(err, "ASSET_NOT_FOUND", 404)
        self.assertEqual(community.list_showcases(self.store, None)["total"], 0)
        self.assertEqual(community.admin_list_showcases(self.store)["total"], 0)

        # 项目本身与提示词保留；fork 项目保留（来源字段仍指向已删除的 sid）
        project = self.store.get_project(p["id"])
        self.assertIsNotNone(project)
        self.assertEqual(self._count("prompts", "project_id = ?", (p["id"],)), 13)
        self.assertEqual(self._count("prompt_versions", "project_id = ?", (p["id"],)), 13)
        fork_project = self.store.get_project(fk_pid)
        self.assertIsNotNone(fork_project)
        self.assertEqual(fork_project["user_id"], "u_other")
        self.assertEqual(fork_project["source_showcase_id"], sid)
        self.assertEqual(fork_project["source_showcase_title"], "可删除作品")
        self.assertEqual(fork_project["source_author_name"], "林晓雨")
        self.assertEqual(self._count("prompt_versions", "project_id = ?", (fk_pid,)), 13)
        self.assertEqual(self._count("showcase_forks"), 0)

        # 已删除分享的 id：delete/update/refresh/star/fork/admin 均为 404
        err = self._api_error(community.delete_showcase, self.store, "u_owner", sid)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.star, self.store, "u_other", sid)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.fork, self.store, "u_other", sid)
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        err = self._api_error(community.admin_set_status, self.store, sid, "published")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 同一项目可重新发布：新 showcase id、释放 project_id 唯一约束
        s2 = community.publish(
            self.store,
            "u_owner",
            p["id"],
            {"title": "重新发布的作品", "tagline": "第二版", "tags": ["课程项目"], "readme": "第二版说明"},
        )["showcase"]
        self.assertNotEqual(s2["id"], sid)
        self.assertEqual(s2["project_id"], p["id"])
        self.assertEqual(s2["title"], "重新发布的作品")
        self.assertEqual(s2["status"], "published")
        self.assertEqual(s2["visibility"], "public")
        self.assertEqual(s2["stars"], 0)
        self.assertEqual(s2["forks"], 0)
        self.assertEqual(s2["artifact_count"], 0)
        self.assertIsNone(s2["source_showcase"])
        self.assertEqual(self._count("showcases"), 1)
        self.assertEqual(community.list_showcases(self.store, None)["total"], 1)
        self.assertEqual(community.admin_list_showcases(self.store)["total"], 1)
        self.assertEqual(community.star(self.store, "u_other", s2["id"]), {"starred": True, "stars": 1})
        fk2 = community.fork(self.store, "u_other", s2["id"])
        self.assertFalse(fk2["already"])
        self.assertNotEqual(fk2["project"]["id"], fk_pid)

    def test_delete_permissions(self) -> None:
        # 公开分享：匿名 401；陌生人/编辑成员 403；管理员可删
        p = self._make_project()
        s = self._publish(p["id"], title="公开待删")["showcase"]
        sid = s["id"]
        self._add_artifact("u_owner", sid, kind="text", content="成果正文")
        self._add_member(p["id"], "u_editor", "editor")

        err = self._api_error(community.delete_showcase, self.store, "", sid)
        self._assert_error(err, "UNAUTHENTICATED", 401)
        err = self._api_error(community.delete_showcase, self.store, "u_other", sid)
        self._assert_error(err, "FORBIDDEN", 403)
        err = self._api_error(community.delete_showcase, self.store, "u_editor", sid)
        self._assert_error(err, "FORBIDDEN", 403)
        self.assertEqual(self._count("showcases", "id = ?", (sid,)), 1)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 1)

        self.assertEqual(community.delete_showcase(self.store, "u_admin", sid), {"ok": True})
        self.assertEqual(self._count("showcases", "id = ?", (sid,)), 0)
        self.assertEqual(self._count("showcase_artifacts", "showcase_id = ?", (sid,)), 0)
        self.assertIsNotNone(self.store.get_project(p["id"]))

        # 私有分享：匿名 401；陌生人/编辑成员 404；管理员可删
        p2 = self._make_project(owner="u_owner", name="私有待删")
        s2 = self._publish(p2["id"], visibility="private", title="私有待删", readme="私有说明")["showcase"]
        sid2 = s2["id"]
        self._add_member(p2["id"], "u_editor", "editor")
        err = self._api_error(community.delete_showcase, self.store, "", sid2)
        self._assert_error(err, "UNAUTHENTICATED", 401)
        for uid in ("u_other", "u_editor"):
            err = self._api_error(community.delete_showcase, self.store, uid, sid2)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.delete_showcase(self.store, "u_admin", sid2), {"ok": True})
        self.assertEqual(self._count("showcases", "id = ?", (sid2,)), 0)
        self.assertIsNotNone(self.store.get_project(p2["id"]))

        # 被下架的分享：陌生人/编辑成员 404；作者本人可删；管理员可删
        p3 = self._make_project(owner="u_owner", name="下架待删")
        s3 = self._publish(p3["id"], title="下架待删")["showcase"]
        sid3 = s3["id"]
        community.admin_set_status(self.store, sid3, "hidden")
        self._add_member(p3["id"], "u_editor", "editor")
        for uid in ("u_other", "u_editor"):
            err = self._api_error(community.delete_showcase, self.store, uid, sid3)
            self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)
        self.assertEqual(community.delete_showcase(self.store, "u_owner", sid3), {"ok": True})
        self.assertEqual(self._count("showcases", "id = ?", (sid3,)), 0)
        self.assertIsNotNone(self.store.get_project(p3["id"]))

        # 不存在的分享：匿名 401；登录用户 404
        err = self._api_error(community.delete_showcase, self.store, "", "sc_missing")
        self._assert_error(err, "UNAUTHENTICATED", 401)
        err = self._api_error(community.delete_showcase, self.store, "u_owner", "sc_missing")
        self._assert_error(err, "SHOWCASE_NOT_FOUND", 404)

        # 编辑成员对公开分享的其他管理操作仍 403（不因成员身份获得社区管理权）
        p4 = self._make_project(owner="u_owner", name="编辑权限边界")
        s4 = self._publish(p4["id"], title="编辑权限边界")["showcase"]
        self._add_member(p4["id"], "u_editor", "editor")
        art4 = self._add_artifact("u_owner", s4["id"], kind="text", content="x")
        for fn, args in (
            (community.delete_artifact, ("u_editor", art4["id"])),
            (community.add_artifact, ("u_editor", s4["id"], {"kind": "text", "content": "x"})),
            (community.upload_asset, ("u_editor", s4["id"], {"filename": "a.txt", "data_b64": _b64(b"x")})),
            (community.update_showcase, ("u_editor", s4["id"], {"title": "越权"})),
            (community.refresh_showcase, ("u_editor", s4["id"])),
            (community.delete_showcase, ("u_editor", s4["id"])),
        ):
            err = self._api_error(fn, self.store, *args)
            self._assert_error(err, "FORBIDDEN", 403)


# ===========================================================================
# generate_readme 纯函数
# ===========================================================================


class ReadmeTests(CommunityTestBase):
    def test_generate_readme_structure_and_masking(self) -> None:
        p = self._make_project(
            name="校园二手书交易平台",
            description="校园二手书交易平台：让闲置课本在同学之间流动起来，联系 lin.xiaoyu@example.edu.cn，手机 13800138000。",
        )
        prompts = self.store.list_current_prompts(p["id"])
        project = {**self.store.get_project(p["id"]), "prompts": prompts}
        snapshot = copy.deepcopy(project)

        readme = community.generate_readme(project)

        # 纯函数：不修改入参
        self.assertEqual(project, snapshot)
        # 结构
        self.assertTrue(readme.startswith("# 校园二手书交易平台\n"))
        self.assertIn("## 项目定位", readme)
        self.assertIn("## 项目范围与对象", readme)
        self.assertIn("## 五阶段路线", readme)
        self.assertIn("## 提示词清单", readme)
        self.assertIn("## 成果与附件", readme)
        self.assertIn("## 使用与致谢", readme)
        self.assertIn("共 13/13 条提示词已生成", readme)
        self.assertIn(f"`{p['code']}`", readme)
        self.assertIn("发布、检索、下单、评价", readme)
        self.assertIn("在校本科生与研究生", readme)
        self.assertIn("CC BY-NC-SA 4.0", readme)  # 未传 license 时默认
        # 每个阶段与每条提示词都出现
        for agent_key in registry.AGENT_ORDER:
            self.assertIn(registry.AGENTS[agent_key]["name"], readme)
        for stage in registry.STAGES:
            self.assertIn(stage["label"], readme)
        # 提示词表：v1 + token + 质检
        self.assertIn("| v1 |", readme)
        self.assertIn("| 1 |", readme)
        self.assertIn("通过 · 80 分", readme)
        self.assertIn("321", readme) if any(x["tokens"] == 321 for x in prompts) else None

        # 脱敏：邮箱/手机不出现原文；raw_notes/extra_requirements 不进入输出
        self.assertNotIn("lin.xiaoyu@example.edu.cn", readme)
        self.assertNotIn("13800138000", readme)
        self.assertIn("l***@example.edu.cn", readme)
        self.assertNotIn("13800138000", readme)
        self.assertIn("138****8000", readme)
        self.assertNotIn("13900139000", readme)
        self.assertNotIn("110101199001011234", readme)
        self.assertNotIn("3-201", readme)
        self.assertNotIn("raw_notes", readme)
        self.assertNotIn("extra_requirements", readme)
        # 自定义 license 写入
        custom = community.generate_readme({**project, "code": p["code"]})
        self.assertIn("CC BY-NC-SA 4.0", custom)
        self.assertLessEqual(len(readme), 6000)

    def test_generate_readme_partial_empty_and_flat(self) -> None:
        # 3 条提示词：提示剩余数量
        p3 = self._make_project(owner="u_other", name="三条提示词项目", prompts=3)
        prompts3 = self.store.list_current_prompts(p3["id"])
        readme3 = community.generate_readme({**self.store.get_project(p3["id"]), "prompts": prompts3})
        self.assertIn("共 3/13 条提示词已生成", readme3)
        self.assertIn("另有 10 条提示词尚未生成", readme3)
        for key in registry.AGENT_ORDER[:3]:
            self.assertIn(registry.AGENTS[key]["name"], readme3)
        # 提示词一览表只列已生成的 3 条；五阶段总览表仍会列出全部 Agent 名
        self.assertIn("| 3 |", readme3)
        self.assertNotIn("| 4 |", readme3)

        # 0 条提示词
        p0 = self._make_project(owner="u_other", name="零提示词项目", prompts=0)
        readme0 = community.generate_readme({**self.store.get_project(p0["id"]), "prompts": []})
        self.assertIn("本分享尚未包含提示词快照", readme0)
        self.assertNotIn("## 提示词清单\n\n|", readme0)

        # 扁平 data dict（无 prompts）也可生成
        flat = community.generate_readme(
            {
                "name": "扁平项目",
                "description": "这是一个扁平 dict 项目，联系 a@b.com。",
                "scope": "范围X",
                "raw_notes": "手机 13800138000",
                "extra_requirements": "联系 13900139000",
            }
        )
        self.assertIn("# 扁平项目", flat)
        self.assertIn("范围X", flat)
        self.assertIn("本分享尚未包含提示词快照", flat)
        self.assertNotIn("13800138000", flat)
        self.assertNotIn("13900139000", flat)
        self.assertNotIn("raw_notes", flat)
        self.assertNotIn("extra_requirements", flat)
        self.assertNotIn("a@b.com", flat)
        self.assertIn("*", flat)

        # 空输入 / 非 dict：不崩溃
        empty = community.generate_readme({})
        self.assertIn("# 未命名项目", empty)
        self.assertIn("本分享尚未包含提示词快照", empty)
        self.assertIsInstance(community.generate_readme(None), str)
        self.assertIsInstance(community.generate_readme("not-a-dict"), str)

        # 自动生成结果 ≤6000 字符（即使描述/范围等字段很长）
        long_project = {
            "code": "ZC-2699",
            "data": {
                "name": "超长项目",
                "description": "描述" * 4000,
                "target_users": "用户" * 2000,
                "scope": "范围" * 3000,
                "entities": "实体" * 3000,
                "raw_notes": "手机 13800138000",
            },
            "prompts": prompts3,
        }
        long_readme = community.generate_readme(long_project)
        self.assertLessEqual(len(long_readme), 6000)
        self.assertTrue(long_readme.startswith("# 超长项目"))
        self.assertNotIn("13800138000", long_readme)

    def test_generate_readme_is_pure(self) -> None:
        """generate_readme 不应触碰数据库等副作用：无 Store 时也能工作，且脱敏走纯函数。"""
        calls: list[dict] = []

        def fake_mask(flat: dict) -> tuple[dict, dict]:
            calls.append(dict(flat))
            return dict(flat), {"count": 0, "types": {}}

        with mock.patch.object(community, "mask_project", side_effect=fake_mask):
            text = community.generate_readme({"name": "纯函数项目", "description": "正常描述", "scope": "正常运行"})
        self.assertTrue(calls)
        self.assertIn("# 纯函数项目", text)
        self.assertIn("正常运行", text)


if __name__ == "__main__":
    unittest.main()
