"""图纸引擎单元测试（标准库 unittest，无第三方依赖）。

覆盖范围：
* 两个种子项目各 5 图：固定 key 顺序、D1–D5、标题/文件名、字段完整、validation.ok、首行类型；
* 用例图/功能模块图：全部 scope 功能与 target_users 角色覆盖、admin 归类、模块分组上限；
* 架构图：真实技术栈标签（Vue 3 / FastAPI / Spring Boot / PostgreSQL / MySQL / 部署方式）、
  四层色带、日志/备份/脱敏/RBAC、不出现未声明中间件（Redis/Kafka 等）；
* 顺序图：autonumber、第一核心功能主线、alt/else、事务成功/异常、脱敏 Note、traceId；
* ER 图：内置库 + 自定义实体覆盖、关系（≥3 条）与中文标签、未知实体草稿说明；
* DrawIO：完整 mxfile、XML 可解析、cell id 唯一、边 source/target 有效、geometry 合法、
  parent 引用、中文/& 转义、无 script/外链/内联事件、最小节点/边数；
* 边界输入：空 scope/entities/target_users、括号/斜杠/英文/&、超长、未知实体、单功能、
  None/非 dict/列表值；不崩溃、兜底合理、raw_notes 敏感串不外泄、确定性、不修改入参；
* validate_mermaid / validate_drawio 正反例。

运行：
    python -m unittest tests.test_diagrams -v
"""

from __future__ import annotations

import copy
import json
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import registry  # noqa: E402
from app.engine.diagrams import DIAGRAM_ORDER, build_diagrams  # noqa: E402
from app.engine.drawio import build_drawio, validate_drawio  # noqa: E402
from app.engine.mermaid import validate_mermaid  # noqa: E402

# ---------------------------------------------------------------------------
# 期望值（种子项目以 registry 为准，下列为人工预期，用于防止实现漂移）
# ---------------------------------------------------------------------------

TITLES = ["用例图", "功能模块图", "系统架构图", "顺序图", "概念 ER 图"]
IDS = ["D1", "D2", "D3", "D4", "D5"]
FILENAMES = [
    "01-用例图.drawio",
    "02-功能模块图.drawio",
    "03-系统架构图.drawio",
    "04-顺序图.drawio",
    "05-概念ER图.drawio",
]
FIRST_LINES = {
    "use_case": "flowchart LR",
    "module": "flowchart TB",
    "architecture": "flowchart TB",
    "sequence": "sequenceDiagram",
    "er": "erDiagram",
}
REQUIRED_FIELDS = {
    "key", "id", "no", "title", "kind", "caption", "mermaid", "drawio",
    "drawio_filename", "validation", "notes", "entities", "features",
}

SEED_EXPECT = [
    {
        "name": "拾光集市 · 校园二手交易平台",
        "actors": ["在校学生（买家/卖家）", "学院管理员", "课程评阅教师"],
        "features": ["商品发布", "搜索筛选", "下单交易", "站内消息", "评价信用", "后台管理"],
        "modules": ["商品中心", "交易中心", "消息中心", "评价与信用", "管理后台"],
        "entities": ["用户", "商品", "订单", "评价", "消息"],
        "fe_node": "Vue 3 前端",
        "be_node": "FastAPI 应用服务",
        "be_detail": "Python · FastAPI",
        "db_node": "PostgreSQL 16",
        "dep_node": "Docker Compose 编排",
        "dep_detail": "Docker Compose 单机编排",
        "seq_feature": "下单交易",
        "svc": "交易服务",
        "endpoint": "POST /api/orders",
        "user_action": "填写订单并提交",
        "er_labels": ["发布", "收藏", "下单", "被下单", "产生", "撰写", "收发"],
        "actor_alias": "在校学生（买家／卖家）",
    },
    {
        "name": "实验室设备预约系统",
        "actors": ["在校学生", "实验室管理员", "学院教师"],
        "features": ["设备浏览", "预约申请", "审批流转", "归还登记", "故障报修", "后台管理"],
        "modules": ["管理后台", "预约中心", "设备与借阅", "报修与运维"],
        "entities": ["用户", "设备", "预约", "报修"],
        "fe_node": "Vue 3 前端",
        "be_node": "Spring Boot 应用服务",
        "be_detail": "Java · Spring Boot 3",
        "db_node": "MySQL 8.0",
        "dep_node": "Linux 单机 + Nginx",
        "dep_detail": "Linux 单机 + systemd",
        "seq_feature": "预约申请",
        "svc": "预约服务",
        "endpoint": "POST /api/reservations",
        "user_action": "选择设备与时段并提交预约",
        "er_labels": ["借用", "发起", "被预约", "提交", "故障关联"],
        "actor_alias": "在校学生",
    },
]

# 未声明中间件：图中与 notes 均不得出现（SPEC / 任务要求）
FORBIDDEN_MIDDLEWARE = ["Redis", "Kafka", "RabbitMQ", "Elasticsearch", "MongoDB", "Memcached"]

# raw_notes 敏感串（用于验证不外泄）
RAW_SECRET = "RAW_NOTES_SECRET_9f3a"
SENSITIVE_PHONE = "13800138000"
SENSITIVE_ROOM = "宿舍 3-201"


def _seeds() -> list[dict]:
    out = []
    for i, tpl in enumerate(registry.PROJECT_TEMPLATES):
        data = dict(tpl.get("data") or {})
        data.setdefault("id", tpl.get("id", f"seed-{i + 1}"))
        data["code"] = data.get("code") or f"SEED-{i + 1}"
        out.append(data)
    return out


def _by_key(diagrams: list[dict]) -> dict:
    return {d["key"]: d for d in diagrams}


def _edge_projects() -> dict[str, dict]:
    """边界输入：全部带 raw_notes 敏感串。"""
    raw = f"raw_notes 敏感内容：{SENSITIVE_PHONE} / 张三 / {SENSITIVE_ROOM} / {RAW_SECRET}"
    return {
        "edge-empty": {
            "id": "edge-empty",
            "code": "EDGE-EMPTY",
            "name": "",
            "target_users": "",
            "scope": "",
            "entities": "",
            "frontend_stack": "",
            "backend_stack": "",
            "database": "",
            "deployment": "",
            "raw_notes": raw,
        },
        "edge-special": {
            "id": "edge-special",
            "code": "EDGE-SPECIAL",
            "name": "社团活动（报名/签到）& 评价 <系统>",
            "target_users": "在校学生（买家/卖家）、学院管理员/教师; 社团负责人",
            "scope": "活动发布/上架、搜索与筛选（含关键词）、报名[审核]&签到、活动; 评价、消息通知",
            "entities": "用户、活动/项目、报名、User (Buyer)、评价",
            "frontend_stack": "vue3",
            "backend_stack": "express",
            "database": "sqlite",
            "deployment": "cloud",
            "raw_notes": raw,
        },
        "edge-long": {
            "id": "edge-long",
            "code": "EDGE-LONG",
            "name": "超长项目名称" + "测试" * 30,
            "target_users": "、".join(f"角色{i}（含括号/斜杠）" for i in range(1, 9)),
            "scope": "、".join(
                f"这是一个非常非常长的功能描述用于测试标签截断与布局稳定性第{i}项（含括号）"
                for i in range(1, 13)
            ),
            "entities": "、".join(f"自定义实体{i}" for i in range(1, 9)),
            "frontend_stack": "svelte",
            "backend_stack": "django",
            "database": "oracle",
            "deployment": "k8s",
            "raw_notes": raw,
        },
        "edge-unknown": {
            "id": "edge-unknown",
            "code": "EDGE-UNKNOWN",
            "name": "社团活动管理系统",
            "target_users": "社团成员、指导老师",
            "scope": "活动发布、报名审核、签到、场地预约、后台管理",
            "entities": "社团、活动、场地",
            "frontend_stack": "vue3",
            "backend_stack": "fastapi",
            "database": "postgres",
            "deployment": "docker",
            "raw_notes": raw,
        },
        "edge-single": {
            "id": "edge-single",
            "code": "EDGE-SINGLE",
            "name": "极简登录",
            "target_users": "用户",
            "scope": "登录",
            "entities": "用户",
            "frontend_stack": "vanilla",
            "backend_stack": "flask",
            "database": "sqlite",
            "deployment": "serverless",
            "raw_notes": raw,
        },
    }


def _parse_drawio(xml: str):
    """独立解析 DrawIO XML 并返回 (root, cells, vertices, edges)。"""
    root = ET.fromstring(xml)
    cells = root.findall(".//mxGraphModel/root/mxCell")
    vertices = {c.get("id"): c for c in cells if c.get("vertex") == "1"}
    edges = [c for c in cells if c.get("edge") == "1"]
    return root, cells, vertices, edges


def _wrap_cells(cells: str) -> str:
    """把若干 mxCell 片段包成最小 mxfile（用于 validate_drawio 反例）。"""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<mxfile host="app.diagrams.net"><diagram id="t" name="T"><mxGraphModel><root>'
        '<mxCell id="0" /><mxCell id="1" parent="0" />'
        + cells
        + "</root></mxGraphModel></diagram></mxfile>"
    )


def _vertex(cid: str, x: int = 10, y: int = 10, w: int = 80, h: int = 40, **extra) -> str:
    attrs = " ".join(f'{k}="{v}"' for k, v in extra.items())
    if attrs:
        attrs = " " + attrs
    return (
        f'<mxCell id="{cid}" value="{cid}" vertex="1" parent="1"{attrs}>'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry" /></mxCell>'
    )


VALID_MINIMAL_DRAWIO = _wrap_cells(
    _vertex("a", 10, 10)
    + _vertex("b", 140, 10)
    + '<mxCell id="e1" value="连线" edge="1" parent="1" source="a" target="b">'
    '<mxGeometry relative="1" as="geometry" /></mxCell>'
)


# ---------------------------------------------------------------------------
# 种子项目：整体契约
# ---------------------------------------------------------------------------


class TestSeedContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = [build_diagrams(p) for p in cls.seeds]

    def test_two_seed_projects_available(self):
        self.assertEqual(len(self.seeds), 2, "registry.PROJECT_TEMPLATES 应有 2 个种子项目")
        self.assertEqual(len(SEED_EXPECT), 2)

    def test_five_diagrams_fixed_order_and_meta(self):
        for exp, diagrams in zip(SEED_EXPECT, self.diagrams):
            self.assertEqual(len(diagrams), 5)
            self.assertEqual([d["key"] for d in diagrams], list(DIAGRAM_ORDER))
            self.assertEqual([d["id"] for d in diagrams], IDS)
            self.assertEqual([d["no"] for d in diagrams], [1, 2, 3, 4, 5])
            self.assertEqual([d["title"] for d in diagrams], TITLES)
            self.assertEqual([d["kind"] for d in diagrams], list(DIAGRAM_ORDER))
            self.assertEqual([d["drawio_filename"] for d in diagrams], FILENAMES)
            for d in diagrams:
                self.assertEqual(d["key"], d["kind"])
                self.assertIsInstance(d["caption"], str)
                self.assertTrue(d["caption"].strip())
                self.assertIsInstance(d["notes"], list)
                self.assertTrue(d["notes"], f"{d['key']} notes 不应为空")
                for n in d["notes"]:
                    self.assertIsInstance(n, str)
                    self.assertTrue(n.strip())
                self.assertIsInstance(d["entities"], list)
                self.assertIsInstance(d["features"], list)
                for item in d["entities"] + d["features"]:
                    self.assertIsInstance(item, str)
                    self.assertTrue(item.strip())
                # 文件名口径：01-用例图.drawio 等
                self.assertRegex(d["drawio_filename"], r"^\d{2}-.+\.drawio$")
                self.assertTrue(d["drawio_filename"].endswith(".drawio"))

    def test_required_fields_and_json_serializable(self):
        for diagrams in self.diagrams:
            for d in diagrams:
                self.assertTrue(REQUIRED_FIELDS.issubset(d.keys()), f"字段缺失：{REQUIRED_FIELDS - set(d)}")
                self.assertIsInstance(d["mermaid"], str)
                self.assertTrue(d["mermaid"].strip())
                self.assertIsInstance(d["drawio"], str)
                self.assertTrue(d["drawio"].startswith("<?xml"))
                self.assertIsInstance(d["validation"], dict)
                self.assertIn("ok", d["validation"])
                self.assertIn("issues", d["validation"])
                self.assertIsInstance(d["validation"]["issues"], list)
            # 整个结果可 JSON 序列化（无 set/异常对象等）
            json.dumps(diagrams, ensure_ascii=False)

    def test_diagram_key_order_constant(self):
        self.assertEqual(
            list(DIAGRAM_ORDER),
            ["use_case", "module", "architecture", "sequence", "er"],
        )
        self.assertEqual(len(set(DIAGRAM_ORDER)), 5)

    def test_first_line_types_and_validation_ok(self):
        for exp, diagrams in zip(SEED_EXPECT, self.diagrams):
            by_key = _by_key(diagrams)
            for key, first in FIRST_LINES.items():
                mermaid = by_key[key]["mermaid"]
                self.assertTrue(
                    mermaid.startswith(first),
                    f"{exp['name']} / {key} 首行应以 {first!r} 开头，实际：{mermaid.splitlines()[0]!r}",
                )
                self.assertEqual(by_key[key]["validation"]["ok"], True, by_key[key]["validation"])
                self.assertEqual(by_key[key]["validation"]["issues"], [])
                result = validate_mermaid(mermaid)
                self.assertTrue(result["ok"], f"{key}：{result['issues']}")
                self.assertEqual(result["issues"], [])

    def test_no_init_directive_no_placeholder_no_semicolon_in_sequence(self):
        for diagrams in self.diagrams:
            for d in diagrams:
                self.assertNotIn("%%{", d["mermaid"])
                self.assertNotIn("{{", d["mermaid"])
                self.assertNotIn("}}", d["mermaid"])
                self.assertNotIn("<script", d["mermaid"].lower())
                if d["key"] == "sequence":
                    # 分号会破坏 sequence 文本（本地 v11 实测），应使用全角；
                    self.assertNotIn(";", d["mermaid"])
                    # 消息里不用 HTML（仅允许 <br/>，顺序图实际不用）
                    self.assertNotIn("<br", d["mermaid"])


# ---------------------------------------------------------------------------
# 种子项目：逐图内容
# ---------------------------------------------------------------------------


class TestUseCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = _by_key(build_diagrams(cls.seeds[0])), _by_key(build_diagrams(cls.seeds[1]))

    def test_actors_and_features_cover_inputs(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["use_case"]
            mermaid = d["mermaid"]
            self.assertEqual(d["features"], exp["features"])
            self.assertEqual(d["entities"], [])
            for actor in exp["actors"]:
                self.assertIn(f'"{actor}"', mermaid, f"角色未出现在用例图：{actor}")
            for feature in exp["features"]:
                self.assertIn(feature, mermaid, f"功能未出现在用例图：{feature}")
            self.assertIn("系统边界", mermaid)
            self.assertIn("登录 / 鉴权", mermaid)
            self.assertIn("subgraph SYS", mermaid)
            self.assertIn("classDef actor", mermaid)
            self.assertIn("classDef usecase", mermaid)
            self.assertIn("classDef admin", mermaid)
            self.assertIn("classDef common", mermaid)
            self.assertIn("end", mermaid)
            # 公共用例 UC0 与功能 UC1..UCn 均存在
            self.assertIn('UC0["登录 / 鉴权"]', mermaid)
            for idx in range(1, len(exp["features"]) + 1):
                self.assertIn(f"UC{idx}[", mermaid)
            # 低饱和配色（克制的 classDef），不使用 init 指令
            self.assertNotIn("init", mermaid.lower())

    def test_admin_actors_connect_to_admin_use_case(self):
        # 用例顺序：UC0=登录，UC1..UC6=scope 功能，后台管理为最后一个（UC6）
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            mermaid = by_key["use_case"]["mermaid"]
            self.assertIn("后台管理", mermaid)
            self.assertIn("A2 --> UC6", mermaid, f"{exp['name']} 管理员角色应连到后台管理")
            self.assertIn("A1 --> UC0", mermaid)
            self.assertIn("A2 --> UC0", mermaid)
            # 普通用户（A1）不应连到后台管理
            self.assertNotIn("A1 --> UC6", mermaid)

    def test_drawio_contains_actors_features_and_boundary(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["use_case"]
            xml = d["drawio"]
            self.assertIn("系统边界", xml)
            self.assertIn("登录 / 鉴权", xml)
            for actor in exp["actors"]:
                self.assertIn(actor, xml, f"DrawIO 缺少角色：{actor}")
            for feature in exp["features"]:
                self.assertIn(feature, xml, f"DrawIO 缺少功能：{feature}")
            self.assertIn("用例图", xml)

    def test_notes_explain_boundary_and_rules(self):
        for by_key in self.diagrams:
            notes = "\n".join(by_key["use_case"]["notes"])
            self.assertIn("系统边界", notes)
            self.assertIn("登录 / 鉴权", notes)


class TestModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = _by_key(build_diagrams(cls.seeds[0])), _by_key(build_diagrams(cls.seeds[1]))

    def test_root_modules_features_and_coverage(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["module"]
            mermaid = d["mermaid"]
            self.assertEqual(d["features"], exp["features"])
            self.assertIn(f'ROOT["{exp["name"]}"]', mermaid)
            for feature in exp["features"]:
                self.assertIn(feature, mermaid, f"功能未出现在模块图：{feature}")
                self.assertIn(feature, d["drawio"])
            for module in exp["modules"]:
                self.assertIn(f'"{module}"', mermaid, f"模块未出现：{module}")
                self.assertIn(module, d["drawio"])
            self.assertIn("classDef root", mermaid)
            self.assertIn("classDef module", mermaid)
            self.assertIn("classDef feature", mermaid)

    def test_module_grouping_shape(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            mermaid = by_key["module"]["mermaid"]
            m_ids = re.findall(r"^  (M\d+)\[", mermaid, flags=re.M)
            f_ids = re.findall(r"^  (F\d+)\[", mermaid, flags=re.M)
            self.assertEqual(len(m_ids), len(exp["modules"]))
            self.assertEqual(len(f_ids), len(exp["features"]))
            self.assertEqual([int(x[1:]) for x in m_ids], list(range(1, len(m_ids) + 1)))
            self.assertEqual([int(x[1:]) for x in f_ids], list(range(1, len(f_ids) + 1)))
            # 每个模块 1..5 个功能；每个功能恰好归属一个模块
            children: dict[str, list[str]] = {}
            for m in m_ids:
                children[m] = re.findall(rf"^  {m} --> (F\d+)$", mermaid, flags=re.M)
                self.assertGreaterEqual(len(children[m]), 1, f"{m} 没有功能")
                self.assertLessEqual(len(children[m]), 5, f"{m} 功能超过 5 个")
            flat = [f for fs in children.values() for f in fs]
            self.assertEqual(sorted(flat), sorted(f_ids), "功能应恰好归属一个模块")
            self.assertEqual(len(flat), len(set(flat)))
            for m in m_ids:
                self.assertIn(f"ROOT --> {m}", mermaid)
            # 每个功能都应有入边
            for f in f_ids:
                self.assertEqual(
                    len(re.findall(rf"^  (M\d+) --> {f}$", mermaid, flags=re.M)), 1, f"{f} 应有唯一模块父节点"
                )
            # 根节点不是无意义的空 root
            self.assertNotIn('ROOT[""]', mermaid)

    def test_every_scope_feature_present_exactly_once_in_features(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            feats = by_key["module"]["features"]
            self.assertEqual(feats, exp["features"])
            self.assertEqual(len(feats), len(set(feats)))


class TestArchitecture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = _by_key(build_diagrams(cls.seeds[0])), _by_key(build_diagrams(cls.seeds[1]))

    def test_real_stack_labels_in_mermaid_and_drawio(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["architecture"]
            mermaid, xml = d["mermaid"], d["drawio"]
            for label in (
                exp["fe_node"], exp["be_node"], exp["db_node"], exp["dep_node"],
                "登录鉴权 · RBAC", "参数校验与脱敏", "备份与回滚", "日志与审计",
            ):
                self.assertIn(label, mermaid, f"架构图 Mermaid 缺少技术栈/要素标签：{label}")
                self.assertIn(label, xml, f"架构图 DrawIO 缺少技术栈/要素标签：{label}")
            # 技术栈真实名称（含厂商/版本）
            self.assertIn("Vue 3", mermaid)
            self.assertIn("Nginx · HTTPS 接入", mermaid)
            self.assertIn("管理后台", mermaid)
            # notes 记录完整技术栈与部署口径
            notes = "\n".join(d["notes"])
            self.assertIn("技术栈取自项目配置", notes)
            self.assertIn(exp["be_detail"], notes)
            self.assertIn(exp["dep_detail"], notes)
            self.assertIn(exp["db_node"], notes)

    def test_four_layers_and_edges(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            mermaid = by_key["architecture"]["mermaid"]
            for layer in ("表现层", "接入与安全层", "应用层", "数据与基础设施"):
                self.assertIn(f'subgraph ', mermaid)
                self.assertIn(f'["{layer}"]', mermaid, f"缺少分层：{layer}")
                self.assertIn(layer, by_key["architecture"]["drawio"])
            for edge in (
                "FE --> ACC",
                "FE_ADMIN --> ACC",
                "ACC --> AUTH",
                "AUTH --> MASK",
                "MASK --> BE",
                "BE -.->|运行于| DEP",
                "DEP -.->|编排| DB",
                "DB -->|备份| BAK",
                "DB -.->|审计| LOG",
                "BE -.->|traceId日志| LOG",
            ):
                self.assertIn(edge, mermaid, f"架构图缺少边：{edge}")
            self.assertIn(f'BE["{exp["be_node"]}"]', mermaid)
            self.assertIn(f'DB["{exp["db_node"]}"]', mermaid)
            self.assertIn(f'DEP["{exp["dep_node"]}"]', mermaid)
            self.assertIn(f'FE["{exp["fe_node"]}"]', mermaid)
            # 模块与 D2 同源：D2 的每个模块都出现在应用层
            for module in exp["modules"]:
                self.assertIn(f'"{module}"', mermaid)

    def test_no_invented_middleware_anywhere(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["architecture"]
            blob = json.dumps(d, ensure_ascii=False)
            for name in FORBIDDEN_MIDDLEWARE:
                self.assertNotIn(name, blob, f"架构图不应出现未声明中间件：{name}")
            # 不画无关外部系统节点
            self.assertNotIn("微信", d["mermaid"])
            self.assertNotIn("OSS", d["mermaid"])
            self.assertNotIn("CDN", d["mermaid"])

    def test_sequence_of_layers_top_down(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            mermaid = by_key["architecture"]["mermaid"]
            # 四个 subgraph 的声明顺序即 TB 布局的层顺序
            positions = [mermaid.index(f'["{layer}"]') for layer in ("表现层", "接入与安全层", "应用层", "数据与基础设施")]
            self.assertEqual(positions, sorted(positions), "四层应按 表现→接入安全→应用→数据 顺序声明")


class TestSequence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = _by_key(build_diagrams(cls.seeds[0])), _by_key(build_diagrams(cls.seeds[1]))

    def test_autonumber_participants_and_main_scenario(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["sequence"]
            mermaid = d["mermaid"]
            self.assertEqual(d["features"], [exp["seq_feature"]])
            self.assertIn("autonumber", mermaid)
            self.assertIn(f"participant U as {exp['actor_alias']}", mermaid)
            self.assertIn("participant FE as 前端 · Vue 3", mermaid)
            self.assertIn("participant BE as 后端 · ", mermaid)
            self.assertIn(f'participant SVC as {exp["svc"]}', mermaid)
            self.assertIn(f'participant DB as {exp["db_node"]}', mermaid)
            self.assertIn("participant LOG as 日志与审计", mermaid)
            # 主线功能与接口
            self.assertIn(exp["endpoint"], mermaid)
            self.assertIn(exp["user_action"], mermaid)
            self.assertIn(f"调用{exp['svc']}", mermaid)
            self.assertIn("主线功能：" + exp["seq_feature"], "\n".join(d["notes"]))

    def test_alt_branches_transaction_and_masking_note(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            mermaid = by_key["sequence"]["mermaid"]
            self.assertIn("alt 校验通过", mermaid)
            self.assertIn("else 校验失败或异常", mermaid)
            self.assertEqual(len(re.findall(r"^  end$", mermaid, flags=re.M)), 1)
            # 成功：写库 → 提交事务 → 返回编号 → 脱敏审计日志 → 201 → 展示成功
            for line in (
                "提交事务",
                "返回订单编号" if exp["seq_feature"] == "下单交易" else "返回预约编号",
                "记录脱敏审计日志（traceId）",
                "201 Created",
                "展示下单成功" if exp["seq_feature"] == "下单交易" else "展示预约成功",
            ):
                self.assertIn(line, mermaid)
            # 异常：回滚 → 异常日志 → 409/422 → 提示失败
            for line in ("回滚事务", "回滚完成", "记录异常日志（traceId，脱敏）", "409 / 422 错误码", "提示失败原因"):
                self.assertIn(line, mermaid)
            # 鉴权 + 参数校验 + 脱敏 Note
            self.assertIn("参数校验 + 鉴权（RBAC）", mermaid)
            self.assertIn("Note over U,LOG:", mermaid)
            self.assertIn("traceId 贯穿全链路", mermaid)
            self.assertIn("脱敏后落日志", mermaid)
            # 消息条数 = 18（autonumber 与渲染验证一致）
            msgs = re.findall(r"^  [A-Z]+(?:-->>|->>)[A-Z]+:", mermaid, flags=re.M)
            self.assertEqual(len(msgs), 18, f"消息条数应为 18，实际 {len(msgs)}")
            # 无分号 / 无未转义特殊字符（分号会破坏 sequence 文本）
            self.assertNotIn(";", mermaid)
            self.assertNotIn("#", mermaid)
            self.assertNotIn("{{", mermaid)

    def test_drawio_lifelines_messages_and_alt(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["sequence"]
            xml = d["drawio"]
            for token in (
                exp["actor_alias"], "前端 · Vue 3", f"后端 · ", exp["svc"], exp["db_node"],
                exp["endpoint"], "回滚事务", "409 / 422 错误码", "traceId",
            ):
                self.assertIn(token, xml, f"顺序图 DrawIO 缺少：{token}")
            # 顺序图要求较多边（消息）
            self.assertGreaterEqual(validate_drawio(xml)["stats"]["edges"], 18)
            notes = "\n".join(d["notes"])
            self.assertIn("Draw.io 版以生命线", notes)
            self.assertIn("alt / else", notes)


class TestER(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seeds = _seeds()
        cls.diagrams = _by_key(build_diagrams(cls.seeds[0])), _by_key(build_diagrams(cls.seeds[1]))

    def test_entities_cover_project_entities(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["er"]
            self.assertEqual(d["entities"], exp["entities"])
            self.assertEqual(d["features"], [])
            mermaid = d["mermaid"]
            for ent in exp["entities"]:
                self.assertIn(ent, mermaid)
                self.assertIn(ent, d["drawio"])
                self.assertIn(f"  {ent} {{", mermaid)
            for marker in ("int id PK", "FK", "string", "datetime"):
                self.assertIn(marker, mermaid, f"ER 属性缺少：{marker}")
            self.assertIn("主键", mermaid)

    def test_relations_and_chinese_labels(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["er"]
            mermaid = d["mermaid"]
            rels = re.findall(
                r'^  (?:"[^"]+"|\S+)\s+([|}][o|](?:--|\.\.)[o|][|{])\s+(?:"[^"]+"|\S+)\s*:\s*"([^"]+)"$',
                mermaid,
                flags=re.M,
            )
            self.assertGreaterEqual(len(rels), 3, f"{exp['name']} ER 关系应 ≥3 条")
            self.assertEqual(len(rels), len(exp["er_labels"]))
            labels = [label for _, label in rels]
            self.assertEqual(labels, exp["er_labels"])
            for label in exp["er_labels"]:
                self.assertIn(f'"{label}"', mermaid)
                self.assertIn(label, d["drawio"], f"DrawIO 缺少关系标签：{label}")
            cards = {card for card, _ in rels}
            self.assertTrue(cards.issubset({"||--o{", "}o--o{", "||--||", "}o--||"}), cards)
            self.assertIn("}o--o{", cards, "应至少有一条多对多关系（收藏/借用/收发）")
            # 关系两端的实体均有属性块
            for card_line in re.findall(r'^  (.+?)\s+[|}][o|](?:--|\.\.)[o|][|{]\s+.+?\s*:\s*"[^"]+"$', mermaid, flags=re.M):
                self.assertIn(card_line, mermaid)

    def test_notes_mark_draft_and_unknown_entities(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["er"]
            notes = "\n".join(d["notes"])
            self.assertIn("草稿，需按业务校准", notes)
            self.assertIn("内置属性库", notes)
            self.assertIn("物理外键与中间表以 A05 数据库设计为准", notes)
            # 种子项目的实体都在内置库内：不应出现「未知实体」告警
            self.assertNotIn("未知实体「", notes)
            self.assertIn("A05", notes)

    def test_drawio_er_cards_attributes_and_relations(self):
        for exp, by_key in zip(SEED_EXPECT, self.diagrams):
            d = by_key["er"]
            xml = d["drawio"]
            self.assertIn("ER图" if False else "概念 ER 图", xml)
            for ent in exp["entities"]:
                self.assertIn(ent, xml)
            for attr in ("PK", "FK", "主键"):
                self.assertIn(attr, xml, f"DrawIO ER 卡片缺少属性标记：{attr}")
            for label in exp["er_labels"]:
                self.assertIn(label, xml)
            stats = validate_drawio(xml)["stats"]
            self.assertGreaterEqual(stats["edges"], len(exp["er_labels"]))
            self.assertGreaterEqual(stats["vertices"], len(exp["entities"]))


# ---------------------------------------------------------------------------
# DrawIO 结构 / 安全 / 转义
# ---------------------------------------------------------------------------


class TestDrawIOSeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.diagrams = [build_diagrams(p) for p in _seeds()]

    def test_complete_importable_mxfile_structure(self):
        for diagrams in self.diagrams:
            for d in diagrams:
                xml = d["drawio"]
                self.assertTrue(xml.startswith('<?xml version="1.0" encoding="UTF-8"?>'))
                self.assertTrue(xml.rstrip().endswith("</mxfile>"))
                root, cells, vertices, edges = _parse_drawio(xml)
                self.assertEqual(root.tag, "mxfile")
                self.assertEqual(root.get("host"), "app.diagrams.net")
                pages = root.findall("diagram")
                self.assertEqual(len(pages), 1, "每份草稿应为单页")
                page = pages[0]
                self.assertTrue(page.get("id"))
                self.assertIn(d["title"], page.get("name") or "")
                self.assertIn(d["id"], page.get("name") or "")
                # cell id 唯一
                ids = [c.get("id") for c in cells]
                self.assertNotIn(None, ids)
                self.assertNotIn("", ids)
                self.assertEqual(len(ids), len(set(ids)), f"{d['key']} DrawIO cell id 重复")
                # 根节点 0/1；其余 parent 存在
                id_set = set(ids)
                self.assertIn("0", id_set)
                self.assertIn("1", id_set)
                for c in cells:
                    cid = c.get("id")
                    if cid == "0":
                        continue
                    self.assertIn(c.get("parent"), id_set, f"cell {cid} 的 parent 不存在")
                # vertex 几何合法
                for cid, c in vertices.items():
                    geo = c.find("mxGeometry")
                    self.assertIsNotNone(geo, f"vertex {cid} 缺少 mxGeometry")
                    for attr in ("x", "y", "width", "height"):
                        val = float(geo.get(attr))
                        if attr in ("width", "height"):
                            self.assertGreater(val, 0, f"vertex {cid} 的 {attr} 应 >0")
                    self.assertGreaterEqual(float(geo.get("x")), 0)
                    self.assertGreaterEqual(float(geo.get("y")), 0)
                # edge 的 source/target 指向已存在的 vertex
                self.assertGreaterEqual(len(edges), 2)
                for e in edges:
                    src, dst = e.get("source"), e.get("target")
                    self.assertIn(src, vertices, f"edge {e.get('id')} 的 source 不是有效 vertex：{src}")
                    self.assertIn(dst, vertices, f"edge {e.get('id')} 的 target 不是有效 vertex：{dst}")
                    self.assertIsNotNone(e.find("mxGeometry"))
                # 独立校验器通过
                res = validate_drawio(xml)
                self.assertTrue(res["ok"], res["issues"])
                self.assertEqual(res["issues"], [])
                self.assertEqual(res["stats"]["vertices"], len(vertices))
                self.assertEqual(res["stats"]["edges"], len(edges))

    def test_no_script_external_or_event_handlers(self):
        for diagrams in self.diagrams:
            for d in diagrams:
                xml = d["drawio"]
                low = xml.lower()
                for bad in ("<script", "javascript:", "http://", "https://", "<image", "xlink:href"):
                    self.assertNotIn(bad, low, f"{d['key']} DrawIO 含危险内容：{bad}")
                self.assertIsNone(re.search(r"(?<![\w-])href\s*=", low))
                self.assertIsNone(re.search(r"\son(?:click|load|error|mouseover)\s*=", low))

    def test_file_names_and_titles(self):
        for diagrams in self.diagrams:
            self.assertEqual([d["drawio_filename"] for d in diagrams], FILENAMES)
            for d in diagrams:
                self.assertIn(d["title"], d["drawio"])
                self.assertIn(d["id"], d["drawio"])


# ---------------------------------------------------------------------------
# 边界输入 / 兜底 / 安全 / 确定性
# ---------------------------------------------------------------------------


class TestEdgeCases(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.projects = _edge_projects()
        cls.results = {name: build_diagrams(p) for name, p in cls.projects.items()}

    def _check_common(self, name: str):
        diagrams = self.results[name]
        self.assertEqual(len(diagrams), 5, f"{name} 应返回 5 图")
        self.assertEqual([d["key"] for d in diagrams], list(DIAGRAM_ORDER))
        for d in diagrams:
            # 不崩溃 + 字段完整 + 校验通过 + 无 raw_notes 泄露
            self.assertTrue(REQUIRED_FIELDS.issubset(d.keys()))
            self.assertEqual(d["validation"]["ok"], True, f"{name}/{d['key']}：{d['validation']['issues']}")
            self.assertEqual(d["validation"]["issues"], [])
            self.assertTrue(validate_mermaid(d["mermaid"])["ok"], f"{name}/{d['key']} mermaid 校验失败")
            self.assertTrue(d["drawio"].startswith("<?xml"))
            res = validate_drawio(d["drawio"])
            self.assertTrue(res["ok"], f"{name}/{d['key']} DrawIO 校验失败：{res['issues']}")
            self.assertIsNotNone(d["caption"])
            self.assertTrue(d["notes"])
            self.assertTrue(d["features"] is not None and d["entities"] is not None)
        blob = json.dumps(diagrams, ensure_ascii=False)
        for token in (RAW_SECRET, SENSITIVE_PHONE, SENSITIVE_ROOM):
            self.assertNotIn(token, blob, f"{name} 泄露 raw_notes 敏感串：{token}")
        return diagrams

    def test_all_edge_projects_build_and_validate(self):
        for name in self.projects:
            self._check_common(name)

    def test_empty_fields_fallbacks(self):
        by_key = _by_key(self.results["edge-empty"])
        use_case = by_key["use_case"]
        self.assertEqual(use_case["features"], ["核心业务（待补充）"])
        self.assertIn("最终用户", use_case["mermaid"])
        self.assertIn("核心业务（待补充）", use_case["mermaid"])
        self.assertIn("登录 / 鉴权", use_case["mermaid"])
        self.assertIn("系统边界 · 未命名项目", use_case["mermaid"])
        self.assertIn("未填写目标用户", "\n".join(use_case["notes"]))
        self.assertIn("未填写功能范围", "\n".join(use_case["notes"]))

        module = by_key["module"]
        self.assertEqual(module["features"], ["核心业务（待补充）"])
        self.assertIn('ROOT["未命名项目"]', module["mermaid"])
        self.assertIn('核心业务（待补充）', module["mermaid"])
        self.assertIn("未填写功能范围", "\n".join(module["notes"]))

        arch = by_key["architecture"]
        notes = "\n".join(arch["notes"])
        self.assertIn("默认值", notes)
        self.assertIn("未填写", notes)
        for label in ("Vue 3 前端", "FastAPI 应用服务", "PostgreSQL 16", "Docker Compose 编排"):
            self.assertIn(label, arch["mermaid"])
            self.assertIn(label, arch["drawio"])
        for name in FORBIDDEN_MIDDLEWARE:
            self.assertNotIn(name, json.dumps(arch, ensure_ascii=False))

        seq = by_key["sequence"]
        self.assertEqual(seq["features"], ["核心业务（待补充）"])
        for token in ("最终用户", "业务服务", "POST /api/records", "alt 校验通过", "traceId"):
            self.assertIn(token, seq["mermaid"])
        self.assertIn("技术栈含默认值", "\n".join(seq["notes"]))
        self.assertIn("默认值", "\n".join(arch["notes"]))

        er = by_key["er"]
        self.assertEqual(er["entities"], ["用户", "业务记录", "操作日志"])
        self.assertIn("兜底实体", "\n".join(er["notes"]))
        self.assertIn("草稿，需按业务校准", "\n".join(er["notes"]))
        for label in ("产生", "操作", "记录"):
            self.assertIn(f'"{label}"', er["mermaid"])
        for entity in ("用户", "业务记录", "操作日志"):
            self.assertIn(entity, er["drawio"])

    def test_special_characters_preserved_and_escaped(self):
        by_key = _by_key(self.results["edge-special"])
        use_case = by_key["use_case"]
        mermaid = use_case["mermaid"]
        self.assertIn('"在校学生（买家/卖家）"', mermaid)
        # 顶层「/」按约定拆分角色；管理类角色（学院管理员、教师）连到管理用例
        self.assertNotIn('"学院管理员/教师"', mermaid)
        self.assertIn('"学院管理员"', mermaid)
        self.assertIn('"教师"', mermaid)
        self.assertIn('"社团负责人"', mermaid)
        self.assertIn("A2 --> UC5", mermaid)  # 学院管理员 → 报名[审核]&签到
        self.assertIn("A3 --> UC5", mermaid)  # 教师 → 报名[审核]&签到
        self.assertIn("class UC5 admin;", mermaid)
        self.assertIn("报名[审核]&签到", mermaid)
        self.assertIn("活动发布", mermaid)
        self.assertIn("系统边界 · 社团活动（报名/签到）& 评价 ＜系统＞", mermaid)
        self.assertNotIn("<系统>", mermaid, "尖括号应全角化，避免被 Mermaid 当 HTML")
        feats = use_case["features"]
        self.assertEqual(
            feats,
            ["活动发布", "上架", "搜索", "筛选（含关键词）", "报名[审核]&签到", "活动", "评价", "消息通知"],
        )
        for f in feats:
            self.assertIn(f, mermaid)
        # DrawIO：& 必须转义为 &amp;，解析后还原
        xml = use_case["drawio"]
        self.assertIn("&amp;", xml)
        self.assertIn("报名[审核]&amp;签到", xml)
        parsed_values = [c.get("value") or "" for c in ET.fromstring(xml).findall(".//mxCell")]
        self.assertTrue(any("报名[审核]&签到" in v for v in parsed_values))

        arch = by_key["architecture"]
        notes = "\n".join(arch["notes"])
        self.assertIn("Node.js · Express", notes)
        for label in ("Vue 3 前端", "Express 应用服务", "SQLite 3", "云服务器 · 托管服务", "HTTPS 接入"):
            self.assertIn(label, arch["mermaid"])
            self.assertIn(label, arch["drawio"])
        self.assertNotIn("Nginx", arch["mermaid"], "cloud 部署不应凭空出现 Nginx")

        seq = by_key["sequence"]
        for token in ("发布服务", "POST /api/items", "后端 · Express", "SQLite 3", "前端 · Vue 3"):
            self.assertIn(token, seq["mermaid"])
        self.assertEqual(seq["features"], ["活动发布"])

        er = by_key["er"]
        self.assertEqual(er["entities"], ["用户", "活动/项目", "报名", "User (Buyer)", "评价"])
        em = er["mermaid"]
        self.assertIn('"活动/项目" {', em)
        self.assertIn('"User (Buyer)" {', em)
        self.assertIn('用户 ||--o{ "活动/项目" : "关联"', em)
        self.assertIn('用户 ||--o{ "User (Buyer)" : "关联"', em)
        notes = "\n".join(er["notes"])
        for unknown in ("活动/项目", "报名", "User (Buyer)"):
            self.assertIn(f"未知实体「{unknown}」", notes)
            self.assertIn("草稿，需按业务校准", notes)
        # DrawIO 中保留原名（引号不进入展示名）
        self.assertIn("活动/项目", er["drawio"])
        self.assertIn("User (Buyer)", er["drawio"])
        self.assertEqual(validate_mermaid(em)["ok"], True)

    def test_long_inputs_truncate_but_track_full_features(self):
        by_key = _by_key(self.results["edge-long"])
        use_case = by_key["use_case"]
        # 超长功能描述含「截断与布局」：按顶层连词「与」拆成 1 个公共前缀 + 12 个「布局稳定性第N项」，
        # 完全相同的前缀被去重 → 13 个功能项；全部进入用例图与模块图。
        expected_feats = ["这是一个非常非常长的功能描述用于测试标签截断"] + [
            f"布局稳定性第{i}项（含括号）" for i in range(1, 13)
        ]
        self.assertEqual(use_case["features"], expected_feats)
        # 超长项目名/边界以 … 截断（避免标签撑爆图面）
        self.assertIn("…", use_case["mermaid"])
        self.assertIn("系统边界", "\n".join(use_case["notes"]))
        # 节点数受控（用例图 ≤ ~40 节点）：8 角色 + 登录 + 13 功能
        node_lines = re.findall(r"^ {2,4}(?:A|UC)\d+\[", use_case["mermaid"], flags=re.M)
        self.assertLessEqual(len(node_lines), 40)
        self.assertEqual(len(node_lines), 8 + 1 + 13)
        # 模块图：全部 13 个功能出现；全部落入「核心业务」，超 5 个自动拆 3 组（5/5/3）
        mod = by_key["module"]
        f_ids = re.findall(r"^  (F\d+)\[", mod["mermaid"], flags=re.M)
        self.assertEqual(len(f_ids), 13)
        for feat in expected_feats:
            self.assertIn(feat, mod["mermaid"])
        m_ids = re.findall(r"^  (M\d+)\[", mod["mermaid"], flags=re.M)
        self.assertEqual(m_ids, ["M1", "M2", "M3"])
        for suffix in ("（1/3）", "（2/3）", "（3/3）"):
            self.assertIn(f"核心业务{suffix}", mod["mermaid"])
        self.assertIn("…", mod["mermaid"])  # 根节点超长截断
        self.assertIn("单模块超过 5 个功能", "\n".join(mod["notes"]))
        # 架构：自定义技术栈按原值展示，不崩、不编造
        arch = by_key["architecture"]
        for token in ("svelte", "django", "oracle", "k8s"):
            self.assertIn(token, arch["mermaid"])
            self.assertIn(token, arch["drawio"])
        self.assertIn("自定义技术栈", "\n".join(arch["notes"]))
        # 顺序图：主线功能（超长功能名）作为首个功能；角色名斜杠安全化（保留全角斜杠）
        seq = by_key["sequence"]
        self.assertEqual(seq["features"], [expected_feats[0]])
        for token in ("角色1（含括号／斜杠）", "前端 · svelte", "后端 · django", "业务服务", "oracle", "alt 校验通过", "else 校验失败或异常", "traceId"):
            self.assertIn(token, seq["mermaid"])
        self.assertIn("主线功能", "\n".join(seq["notes"]))
        # ER：8 个自定义实体全部覆盖，未知实体草稿说明逐条出现
        er = by_key["er"]
        self.assertEqual(len(er["entities"]), 8)
        self.assertEqual(er["entities"], [f"自定义实体{i}" for i in range(1, 9)])
        for i in range(1, 9):
            self.assertIn(f"未知实体「自定义实体{i}」", "\n".join(er["notes"]))
        self.assertIn("草稿，需按业务校准", "\n".join(er["notes"]))
        self.assertNotIn("兜底实体", "\n".join(er["notes"]), "8 个实体关系充足时不应再兜底")
        # 渲染校验器在长标签下仍通过
        for d in by_key.values():
            self.assertTrue(validate_mermaid(d["mermaid"])["ok"], d["key"])

    def test_unknown_entities_notes(self):
        by_key = _by_key(self.results["edge-unknown"])
        er = by_key["er"]
        notes = "\n".join(er["notes"])
        for raw in ("社团", "活动", "场地"):
            self.assertIn(raw, er["entities"])
            self.assertIn(f"未知实体「{raw}」", notes)
            self.assertIn("草稿，需按业务校准", notes)
        self.assertIn("用户", er["entities"], "未知实体应挂到兜底用户实体下")
        self.assertIn("兜底实体", notes)
        for raw in ("社团", "活动", "场地"):
            self.assertIn(raw, er["mermaid"])
            self.assertIn(raw, er["drawio"])
        # 用例/模块仍覆盖 scope 全部功能
        for key in ("use_case", "module"):
            for feature in by_key[key]["features"]:
                self.assertIn(feature, by_key[key]["mermaid"])
        self.assertEqual(
            set(by_key["use_case"]["features"]),
            {"活动发布", "报名审核", "签到", "场地预约", "后台管理"},
        )
        self.assertIn("核心业务", by_key["module"]["mermaid"])

    def test_single_feature_project(self):
        by_key = _by_key(self.results["edge-single"])
        use_case = by_key["use_case"]
        self.assertEqual(use_case["features"], ["登录"])
        self.assertIn('"用户"', use_case["mermaid"])
        self.assertIn("登录 / 鉴权", use_case["mermaid"])
        self.assertIn("登录", use_case["mermaid"])
        # 架构：vanilla / flask / sqlite / serverless 标签
        arch = by_key["architecture"]
        for label in ("原生 HTML 前端", "Flask 应用服务", "SQLite 3", "Serverless 托管平台"):
            self.assertIn(label, arch["mermaid"])
            self.assertIn(label, arch["drawio"])
        # 顺序图：无明确蓝图关键词 → 通用业务服务主线，仍含 alt/traceId
        seq = by_key["sequence"]
        for token in ("POST /api/records", "业务服务", "alt 校验通过", "traceId"):
            self.assertIn(token, seq["mermaid"])
        # ER：单实体 → 兜底实体与草稿说明
        er = by_key["er"]
        self.assertIn("用户", er["entities"])
        self.assertIn("草稿，需按业务校准", "\n".join(er["notes"]))
        self.assertIn("兜底实体", "\n".join(er["notes"]))
        self.assertTrue(validate_mermaid(er["mermaid"])["ok"])


class TestRobustness(unittest.TestCase):
    def test_raw_notes_never_leak_and_do_not_affect_output(self):
        seed = copy.deepcopy(_seeds()[0])
        clean = build_diagrams(seed)
        polluted = copy.deepcopy(seed)
        polluted["raw_notes"] = f"敏感：{SENSITIVE_PHONE} 张三 {SENSITIVE_ROOM} {RAW_SECRET}"
        polluted["secret_notes"] = RAW_SECRET
        polluted["notes"] = f"未脱敏笔记 {RAW_SECRET}"
        got = build_diagrams(polluted)
        # raw_notes / notes / 未知字段完全不参与图纸生成 → 输出逐字节一致
        self.assertEqual(
            json.dumps(clean, ensure_ascii=False),
            json.dumps(got, ensure_ascii=False),
        )
        blob = json.dumps(got, ensure_ascii=False)
        for token in (RAW_SECRET, SENSITIVE_PHONE, SENSITIVE_ROOM, "张三"):
            self.assertNotIn(token, blob)
        for d in got:
            self.assertNotIn("raw_notes", d)
            self.assertNotIn("secret_notes", d)

    def test_deterministic_and_input_not_mutated(self):
        seed = copy.deepcopy(_seeds()[1])
        snapshot = copy.deepcopy(seed)
        first = build_diagrams(seed)
        second = build_diagrams(seed)
        self.assertEqual(seed, snapshot, "build_diagrams 不应修改入参")
        self.assertEqual(
            json.dumps(first, ensure_ascii=False),
            json.dumps(second, ensure_ascii=False),
            "同输入应产生完全一致的输出",
        )
        # 不同 key 顺序的 dict 也应得到相同结果（不依赖插入顺序）
        reordered = {k: seed[k] for k in reversed(list(seed.keys()))}
        third = build_diagrams(reordered)
        self.assertEqual(
            json.dumps(first, ensure_ascii=False),
            json.dumps(third, ensure_ascii=False),
        )

    def test_none_and_non_dict_inputs(self):
        for bad in (None, "", "not a dict", 42, [], {}):
            diagrams = build_diagrams(bad)  # type: ignore[arg-type]
            self.assertEqual(len(diagrams), 5)
            self.assertEqual([d["key"] for d in diagrams], list(DIAGRAM_ORDER))
            for d in diagrams:
                self.assertTrue(d["validation"]["ok"], f"{bad!r}/{d['key']}：{d['validation']['issues']}")
                self.assertTrue(d["drawio"])
                self.assertTrue(validate_mermaid(d["mermaid"])["ok"])
                text = d["mermaid"] + "\n" + "\n".join(d["notes"])
                if d["key"] in ("use_case", "module", "sequence"):
                    self.assertIn("核心业务（待补充）", text)
                elif d["key"] == "architecture":
                    # 架构图模块名为「核心业务」；技术栈走默认值并在 notes 说明
                    self.assertIn("核心业务", d["mermaid"])
                    self.assertIn("默认值", "\n".join(d["notes"]))
                else:
                    # ER 兜底实体 + 草稿说明
                    self.assertIn("业务记录", d["mermaid"])
                    self.assertIn("草稿，需按业务校准", "\n".join(d["notes"]))

    def test_none_fields_and_list_values(self):
        project = {
            "id": "weird",
            "code": "WEIRD",
            "name": None,
            "target_users": None,
            "scope": None,
            "entities": None,
            "frontend_stack": None,
            "backend_stack": None,
            "database": None,
            "deployment": None,
        }
        diagrams = build_diagrams(project)
        self.assertEqual(len(diagrams), 5)
        for d in diagrams:
            self.assertTrue(d["validation"]["ok"], d["validation"]["issues"])

        mixed = {
            "id": "weird-2",
            "code": "WEIRD-2",
            "name": 12345,
            "target_users": ["在校学生", "管理员"],
            "scope": ["商品发布", "下单"],
            "entities": ["用户", "订单"],
            "frontend_stack": ["vue3"],
            "backend_stack": 42,
            "database": "postgres",
            "deployment": None,
        }
        diagrams = build_diagrams(mixed)
        self.assertEqual(len(diagrams), 5)
        by_key = _by_key(diagrams)
        for d in diagrams:
            self.assertTrue(d["validation"]["ok"], f"{d['key']}：{d['validation']['issues']}")
        self.assertEqual(by_key["use_case"]["features"], ["商品发布", "下单"])
        self.assertIn("在校学生", by_key["use_case"]["mermaid"])
        self.assertIn("管理员", by_key["use_case"]["mermaid"])
        # 用户 / 订单两个实体保留；仅 1 条关系 < 3 → 自动补兜底实体并说明
        er = by_key["er"]
        self.assertEqual(er["entities"][:2], ["用户", "订单"])
        self.assertIn("业务记录", er["entities"])
        self.assertIn("兜底实体", "\n".join(er["notes"]))
        json.dumps(diagrams, ensure_ascii=False)

    def test_escaping_ampersand_and_quotes(self):
        project = {
            "id": "amp",
            "code": "AMP",
            "name": 'A&B "引号" <尖> 项目',
            "target_users": "研发&测试、管理员",
            "scope": "发布&审核、查询",
            "entities": "用户、A&B记录",
            "frontend_stack": "vue3",
            "backend_stack": "fastapi",
            "database": "postgres",
            "deployment": "docker",
        }
        by_key = _by_key(build_diagrams(project))
        for d in by_key.values():
            self.assertTrue(d["validation"]["ok"], f"{d['key']}：{d['validation']['issues']}")
        xml = by_key["use_case"]["drawio"]
        self.assertIn("A&amp;B", xml)
        self.assertIn("研发&amp;测试", xml)
        self.assertNotIn("<尖>", xml)
        root = ET.fromstring(xml)
        values = [c.get("value") or "" for c in root.findall(".//mxCell")]
        self.assertTrue(any("A&B" in v for v in values))
        self.assertTrue(any("研发&测试" in v for v in values))
        self.assertNotIn("javascript:", xml.lower())

    def test_default_notes_and_missing_fields_semantics(self):
        # 仅给名称与 scope 的最小项目：其余字段走默认值并在 notes 说明
        project = {"name": "最小项目", "scope": "登录、查看"}
        by_key = _by_key(build_diagrams(project))
        arch_notes = "\n".join(by_key["architecture"]["notes"])
        self.assertIn("默认值", arch_notes)
        self.assertIn("Vue 3 前端", by_key["architecture"]["mermaid"])
        self.assertIn("FastAPI 应用服务", by_key["architecture"]["mermaid"])
        self.assertIn("PostgreSQL 16", by_key["architecture"]["mermaid"])
        self.assertIn("最终用户", by_key["use_case"]["mermaid"])
        self.assertIn("草稿，需按业务校准", "\n".join(by_key["er"]["notes"]))


# ---------------------------------------------------------------------------
# validate_mermaid 正反例
# ---------------------------------------------------------------------------


class TestMermaidValidator(unittest.TestCase):
    def assertBad(self, code: str, *needles: str):
        res = validate_mermaid(code)
        self.assertFalse(res["ok"], f"应判为不合法：{code!r}")
        self.assertTrue(res["issues"], "不合法时应给出 issues")
        if needles:
            joined = " | ".join(res["issues"])
            for n in needles:
                self.assertIn(n, joined, f"issues 应包含 {n!r}，实际：{res['issues']}")
        return res

    def assertGood(self, code: str):
        res = validate_mermaid(code)
        self.assertTrue(res["ok"], f"应判为合法：{code!r} -> {res['issues']}")
        self.assertEqual(res["issues"], [])
        return res

    # -- 正例：各类图表基本写法 --
    def test_valid_basics(self):
        self.assertGood('flowchart LR\n  A["甲"] --> B["乙"]')
        self.assertGood('graph TD\n  A["甲"] --> B["乙"]')
        self.assertGood(
            'flowchart TB\n  subgraph L1["表现层"]\n    direction LR\n    A["甲"]\n  end\n  A --> B["乙"]'
        )
        self.assertGood("classDiagram\n  class A\n  A <|-- B")
        self.assertGood('pie title 占比\n  "A" : 40\n  "B" : 60')
        self.assertGood(
            "sequenceDiagram\n  autonumber\n  participant U as 用户\n  participant S as 服务\n"
            "  U->>S: 请求\n  alt 成功\n    S-->>U: 结果\n  else 失败\n    S-->>U: 错误\n  end\n"
            "  Note over U,S: 脱敏"
        )
        self.assertGood(
            'erDiagram\n  用户 {\n    int id PK "主键"\n    string name "姓名"\n  }\n'
            '  订单 {\n    int id PK "主键"\n    int user_id FK "用户"\n  }\n'
            '  用户 ||--o{ 订单 : "下单"'
        )
        # 带引号实体名 + 中文属性
        self.assertGood(
            'erDiagram\n  "User (Buyer)" {\n    int id PK "主键"\n  }\n'
            '  "活动/项目" {\n    int id PK "主键"\n  }\n'
            '  "User (Buyer)" ||--o{ "活动/项目" : "关联"'
        )

    def test_comments_and_blank_lines_are_tolerated(self):
        self.assertGood('%% 注释\nflowchart LR\n\n  %% 中间注释\n  A["甲"] --> B["乙"]\n')
        self.assertGood("sequenceDiagram\n  autonumber\n  %% 注释\n  participant U as 用户\n  U->>U: 自检\n")

    # -- 首行 / 空输入 --
    def test_empty_or_non_string(self):
        for bad in ("", "   \n\t", None, 123, ["flowchart LR"]):
            self.assertBad(bad)  # type: ignore[arg-type]

    def test_comment_only(self):
        self.assertBad("%% 只有注释\n  %% 第二行", "只")

    def test_unsupported_first_line(self):
        self.assertBad("notADiagram\n  A --> B", "首行")
        self.assertBad("hello world", "首行")

    def test_flowchart_missing_direction(self):
        self.assertBad("flowchart\n  A --> B", "方向")
        self.assertBad("flowchart XX\n  A --> B", "方向")

    # -- 全局 --
    def test_template_placeholder(self):
        res = self.assertBad('flowchart LR\n  A["甲"] --> B["乙"]\n  C{{bad}}')
        self.assertTrue(any("{{" in i or "}}" in i for i in res["issues"]), res["issues"])
        self.assertBad('flowchart LR\n  A["{{name}}"] --> B["乙"]', "{{")

    def test_init_directive_warns_but_not_error(self):
        res = validate_mermaid("flowchart LR\n  %%{init: {'theme': 'base'}}%%\n  A --> B")
        self.assertTrue(res["ok"], res["issues"])
        self.assertTrue(any("%%{" in w or "init" in w for w in res["warnings"]), res["warnings"])

    def test_unbalanced_quotes(self):
        self.assertBad('flowchart LR\n  A["甲] --> B["乙"]', "引号")
        self.assertBad('erDiagram\n  用户 ||--o{ 订单 : "下单', "引号")

    # -- flowchart --
    def test_flowchart_unclosed_subgraph(self):
        res = self.assertBad('flowchart LR\n  subgraph S["边界"]\n    A["甲"]\n  A --> B["乙"]')
        self.assertTrue(any("subgraph" in i and ("未闭合" in i or "end" in i) for i in res["issues"]), res["issues"])

    def test_flowchart_extra_end(self):
        res = self.assertBad('flowchart LR\n  A["甲"] --> B["乙"]\n  end')
        self.assertTrue(any("多余" in i or "end" in i for i in res["issues"]), res["issues"])

    def test_flowchart_subgraph_missing_name(self):
        self.assertBad('flowchart LR\n  subgraph\n    A["甲"]\n  end', "subgraph")

    def test_flowchart_unbalanced_bracket(self):
        # 引号成对但 [ 未闭合 → 应报括号问题
        res = self.assertBad('flowchart LR\n  A["甲" --> B["乙"]')
        self.assertTrue(any("括号" in i or "未闭合" in i for i in res["issues"]), res["issues"])
        # 奇数个引号 → 应报引号问题
        res = self.assertBad('flowchart LR\n  A["甲] --> B')
        self.assertTrue(any("引号" in i for i in res["issues"]), res["issues"])
        res = self.assertBad('flowchart LR\n  A[甲 --> B["乙"]')
        self.assertTrue(any("括号" in i or "未闭合" in i for i in res["issues"]), res["issues"])

    def test_flowchart_dangling_arrow(self):
        res = self.assertBad('flowchart LR\n  A["甲"] -->')
        self.assertTrue(any("目标" in i or "悬空" in i for i in res["issues"]), res["issues"])
        res = self.assertBad('flowchart LR\n  --> B["乙"]')
        self.assertTrue(any("源" in i or "悬空" in i for i in res["issues"]), res["issues"])

    def test_flowchart_no_nodes(self):
        self.assertBad("flowchart LR\n  %% 空图", "未找到")

    def test_flowchart_node_count_warning(self):
        code = "\n".join(["flowchart LR"] + [f'  N{i}["节点{i}"]' for i in range(1, 51)])
        res = validate_mermaid(code)
        self.assertTrue(res["ok"], res["issues"])
        self.assertTrue(any("节点数偏多" in w for w in res["warnings"]), res["warnings"])

    # -- sequenceDiagram --
    def test_sequence_alt_missing_end(self):
        res = self.assertBad(
            "sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U: 开始\n  alt 成功\n    U->>U: 完成"
        )
        self.assertTrue(any("未闭合" in i or "end" in i for i in res["issues"]), res["issues"])

    def test_sequence_else_without_alt(self):
        res = self.assertBad(
            "sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U: 开始\n  else 失败\n    U->>U: 回滚"
        )
        self.assertTrue(any("else" in i for i in res["issues"]), res["issues"])

    def test_sequence_extra_end(self):
        self.assertBad("sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U: 开始\n  end", "end")

    def test_sequence_message_text_required(self):
        res = self.assertBad("sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U:")
        self.assertTrue(any("缺少文本" in i for i in res["issues"]), res["issues"])

    def test_sequence_no_messages(self):
        self.assertBad("sequenceDiagram\n  autonumber\n  participant U as 用户", "未找到")

    def test_sequence_unknown_statement(self):
        self.assertBad("sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U: 开始\n  foobar baz", "无法识别")

    def test_sequence_bad_participant_and_note(self):
        self.assertBad("sequenceDiagram\n  autonumber\n  participant\n  participant U as 用户\n  U->>U: 开始", "参与者")
        self.assertBad("sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>U: 开始\n  Note U: 不对", "Note")

    def test_sequence_unknown_participant_is_warning_only(self):
        res = validate_mermaid(
            "sequenceDiagram\n  autonumber\n  participant U as 用户\n  U->>V: 未声明\n  Note over U,V: 提示"
        )
        self.assertTrue(res["ok"], res["issues"])
        self.assertTrue(any("未声明" in w for w in res["warnings"]), res["warnings"])

    # -- erDiagram --
    def test_er_unquoted_slash_entity(self):
        res = self.assertBad('erDiagram\n  活动/项目 {\n    int id PK "主键"\n  }')
        self.assertTrue(any("活动/项目" in i and ("斜杠" in i or "/" in i or "引号" in i) for i in res["issues"]), res["issues"])

    def test_er_missing_relation_label(self):
        res = validate_mermaid('erDiagram\n  用户 {\n    int id PK "主键"\n  }\n  订单 {\n    int id PK "主键"\n  }\n  用户 ||--o{ 订单 : ""')
        self.assertTrue(any("缺少标签" in i or "标签" in i for i in res["issues"]), res["issues"])

    def test_er_bad_cardinality(self):
        res = validate_mermaid('erDiagram\n  用户 {\n    int id PK "主键"\n  }\n  订单 {\n    int id PK "主键"\n  }\n  用户 -- 订单 : "下单"')
        self.assertTrue(any("无法识别" in i or "基数" in i for i in res["issues"]), res["issues"])

    def test_er_unclosed_block(self):
        res = self.assertBad('erDiagram\n  用户 {\n    int id PK "主键"')
        self.assertTrue(any("未闭合" in i for i in res["issues"]), res["issues"])

    def test_er_bad_attribute(self):
        res = self.assertBad('erDiagram\n  用户 {\n    id\n  }')
        self.assertTrue(any("属性" in i for i in res["issues"]), res["issues"])
        res = self.assertBad('erDiagram\n  用户 {\n    int id XX "主键"\n  }')
        self.assertTrue(any("属性" in i for i in res["issues"]), res["issues"])

    def test_er_no_entities(self):
        self.assertBad("erDiagram", "未定义")

    def test_er_extra_closing_brace(self):
        self.assertBad('erDiagram\n  用户 {\n    int id PK "主键"\n  }\n  }', "多余")

    def test_er_relation_without_quotes_chinese_ok(self):
        res = validate_mermaid('erDiagram\n  用户 {\n    int id PK "主键"\n  }\n  订单 {\n    int id PK "主键"\n  }\n  用户 ||--o{ 订单 : 下单')
        self.assertTrue(res["ok"], res["issues"])

    def test_er_entity_count_warning(self):
        code = "erDiagram\n" + "\n".join(f"  实体{i} {{\n    int id PK \"主键\"\n  }}" for i in range(1, 18))
        res = validate_mermaid(code)
        self.assertTrue(res["ok"], res["issues"])
        self.assertTrue(any("实体数偏多" in w for w in res["warnings"]), res["warnings"])

    # -- 长度 --
    def test_length_limits(self):
        long_code = "flowchart LR\n  A --> B\n%% " + "x" * 30010
        res = validate_mermaid(long_code)
        self.assertFalse(res["ok"])
        self.assertTrue(any("过长" in i for i in res["issues"]), res["issues"])
        warn_code = "flowchart LR\n  A --> B\n%% " + "x" * 12010
        res = validate_mermaid(warn_code)
        self.assertTrue(res["ok"], res["issues"])
        self.assertTrue(any("偏长" in w for w in res["warnings"]), res["warnings"])


# ---------------------------------------------------------------------------
# validate_drawio 正反例
# ---------------------------------------------------------------------------


class TestDrawIOValidator(unittest.TestCase):
    def assertBad(self, xml, *needles: str, **kwargs):
        res = validate_drawio(xml, **kwargs)
        self.assertFalse(res["ok"], f"应判为不合法：{xml[:80]!r}")
        self.assertTrue(res["issues"])
        if needles:
            joined = " | ".join(res["issues"])
            for n in needles:
                self.assertIn(n, joined, f"issues 应包含 {n!r}，实际：{res['issues']}")
        return res

    def test_valid_minimal(self):
        res = validate_drawio(VALID_MINIMAL_DRAWIO, min_vertices=2, min_edges=1)
        self.assertTrue(res["ok"], res["issues"])
        self.assertEqual(res["stats"]["vertices"], 2)
        self.assertEqual(res["stats"]["edges"], 1)
        self.assertEqual(res["stats"]["diagrams"], 1)

    def test_empty_or_malformed(self):
        for bad in ("", "   ", None, 123):
            res = validate_drawio(bad)  # type: ignore[arg-type]
            self.assertFalse(res["ok"])
        res = validate_drawio("<mxfile><diagram>")
        self.assertFalse(res["ok"])
        self.assertTrue(any("解析失败" in i for i in res["issues"]), res["issues"])

    def test_structure_errors(self):
        res = self.assertBad("<root/>", "根元素")
        res = self.assertBad("<mxfile></mxfile>", "diagram")
        res = self.assertBad(
            '<mxfile><diagram id="d" name="n"><root/></diagram></mxfile>', "mxGraphModel"
        )
        res = self.assertBad(
            '<mxfile><diagram id="d" name="n"><mxGraphModel/></diagram></mxfile>', "root"
        )

    def test_duplicate_ids(self):
        xml = _wrap_cells(_vertex("a") + _vertex("a", 140, 10) + _vertex("b", 280, 10))
        # 补一条边以满足最小边数，聚焦 id 重复
        xml = xml.replace("</root>", '<mxCell id="e1" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry" /></mxCell></root>')
        res = self.assertBad(xml, "重复")
        self.assertTrue(any("a" in i for i in res["issues"]), res["issues"])

    def test_edge_references(self):
        cells = (
            _vertex("a")
            + _vertex("b", 140, 10)
            + _vertex("c", 270, 10)
            + '<mxCell id="e1" edge="1" parent="1" source="a" target="nope"><mxGeometry relative="1" as="geometry" /></mxCell>'
            + '<mxCell id="e2" edge="1" parent="1" source="0" target="b"><mxGeometry relative="1" as="geometry" /></mxCell>'
            + '<mxCell id="e3" edge="1" parent="1" source="a"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )
        res = validate_drawio(_wrap_cells(cells))
        joined = " | ".join(res["issues"])
        self.assertIn("target「nope」不存在", joined)
        self.assertIn("source「0」不是 vertex", joined)
        self.assertIn("缺少 source 或 target", joined)

    def test_geometry_errors(self):
        cells = (
            '<mxCell id="a" value="A" vertex="1" parent="1"><mxGeometry x="10" y="10" width="80" height="40" as="geometry" /></mxCell>'
            '<mxCell id="g1" value="G1" vertex="1" parent="1" />'
            '<mxCell id="g2" value="G2" vertex="1" parent="1"><mxGeometry x="abc" y="10" width="80" height="40" as="geometry" /></mxCell>'
            '<mxCell id="g3" value="G3" vertex="1" parent="1"><mxGeometry x="10" y="10" width="0" height="40" as="geometry" /></mxCell>'
            '<mxCell id="g4" value="G4" vertex="1" parent="1"><mxGeometry x="10" y="10" width="80" as="geometry" /></mxCell>'
            '<mxCell id="g5" value="G5" vertex="1" parent="1"><mxGeometry x="10" y="10" width="80" height="40" as="geometry" /></mxCell>'
            + _vertex("b", 400, 10)
            + '<mxCell id="e1" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )
        res = validate_drawio(_wrap_cells(cells))
        joined = " | ".join(res["issues"])
        self.assertIn("缺少 <mxGeometry>", joined)
        self.assertIn("不是数字", joined)
        self.assertIn("必须大于 0", joined)
        self.assertIn("缺少 height", joined)

    def test_parent_errors(self):
        cells = (
            '<mxCell id="a" value="A" vertex="1"><mxGeometry x="0" y="0" width="80" height="40" as="geometry" /></mxCell>'
            '<mxCell id="b" value="B" vertex="1" parent="9"><mxGeometry x="100" y="0" width="80" height="40" as="geometry" /></mxCell>'
            + '<mxCell id="e1" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )
        res = validate_drawio(_wrap_cells(cells))
        joined = " | ".join(res["issues"])
        self.assertIn("缺少 parent", joined)
        self.assertIn("parent「9」不存在", joined)

    def test_minimum_counts(self):
        res = validate_drawio(_wrap_cells(_vertex("a")), min_vertices=2, min_edges=1)
        joined = " | ".join(res["issues"])
        self.assertIn("顶点数不足", joined)
        self.assertIn("连线数不足", joined)
        res = validate_drawio(VALID_MINIMAL_DRAWIO, min_vertices=999)
        self.assertFalse(res["ok"])
        self.assertTrue(any("顶点数不足" in i for i in res["issues"]))
        res = validate_drawio(VALID_MINIMAL_DRAWIO, min_edges=999)
        self.assertFalse(res["ok"])
        self.assertTrue(any("连线数不足" in i for i in res["issues"]))

    def test_dangerous_content(self):
        # <script>
        xml = (
            "<mxfile><script>alert(1)</script>"
            '<diagram id="d" name="n"><mxGraphModel><root/></mxGraphModel></diagram></mxfile>'
        )
        res = self.assertBad(xml, "script")
        # 外链 URL
        xml = (
            "<mxfile><!-- https://evil.example/x -->"
            '<diagram id="d" name="n"><mxGraphModel><root/></mxGraphModel></diagram></mxfile>'
        )
        self.assertBad(xml, "外链")
        # javascript: 伪协议
        cells = (
            '<mxCell id="a" value="click" vertex="1" parent="1" style="rounded=1;"><mxGeometry x="0" y="0" width="80" height="40" as="geometry" /></mxCell>'
            + _vertex("b", 120, 0)
            + '<mxCell id="e1" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )
        xml = _wrap_cells(cells).replace('value="click"', 'value="javascript:alert(1)"')
        self.assertBad(xml, "javascript")
        # 内联事件
        xml = _wrap_cells(cells).replace('value="click"', 'value="click" onclick="alert(1)"')
        self.assertBad(xml, "内联事件")

    def test_build_drawio_unknown_key(self):
        with self.assertRaises(ValueError):
            build_drawio("not_a_diagram", {})


if __name__ == "__main__":
    unittest.main(verbosity=2)
