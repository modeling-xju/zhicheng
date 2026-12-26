"""Mermaid 源码静态校验器。

口径来自本地 Mermaid v11（``web/vendor/mermaid.min.js``）的实渲染探测：
宽容地接受合法写法，但拦截明显会导致渲染失败的错误：

* 首行图表类型 / flowchart 方向；
* 双引号配对、括号配对、``subgraph`` / ``end`` 平衡；
* 悬空连线（``A -->`` / ``--> B``）；
* ``{{`` / ``}}`` 模板占位符（Mermaid 会误判为花括号节点；``%%{...}%%`` 指令自身的
  ``}}`` 不在此列，仅给出「不要使用 init 指令」的 warning）；
* ``erDiagram`` 的实体块 / 属性行 / 关系行基本语法；
* ``sequenceDiagram`` 的 participant / 箭头 / alt 块 / Note 基本语法；
* 长度、节点数、消息数等提示（放在 ``warnings``，不影响 ``ok``）。

返回 ``{"ok": bool, "issues": list[str], "warnings": list[str]}``；
``issues`` 为错误（``ok`` 为真当且仅当 ``issues`` 为空），``warnings`` 为提示。
本模块为纯函数，不读写外部状态，不依赖 Mermaid 运行时。
"""

from __future__ import annotations

import re

# 长度 / 规模阈值（与 SPEC「节点数量控制」「长度合理」一致，仅提示或兜底）
MAX_CODE_LEN = 30000
WARN_CODE_LEN = 12000
MAX_FLOWCHART_NODES = 45
MAX_ER_ENTITIES = 16
MAX_SEQ_MESSAGES = 60

ALLOWED_DIAGRAM_TYPES = {
    "flowchart",
    "graph",
    "sequenceDiagram",
    "erDiagram",
    "classDiagram",
    "stateDiagram",
    "stateDiagram-v2",
    "gantt",
    "pie",
    "journey",
    "mindmap",
    "timeline",
    "quadrantChart",
    "gitGraph",
    "requirementDiagram",
    "C4Context",
    "C4Container",
    "C4Component",
    "C4Dynamic",
    "C4Deployment",
    "sankey-beta",
    "xychart-beta",
    "block-beta",
    "packet-beta",
    "architecture-beta",
    "kanban",
    "radar-beta",
}

FLOW_DIRECTIONS = {"LR", "RL", "TB", "TD", "BT"}

# 双引号（不处理转义）与括号配对 -------------------------------------------------

_QUOTED_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
_BRACKET_PAIRS = {")": "(", "]": "[", "}": "{"}


def _strip_quoted(text: str) -> str:
    """把已闭合的双引号字符串替换成空串，避免标签内的符号干扰结构检查。"""
    return _QUOTED_RE.sub('""', text)


def _quotes_balanced(text: str) -> bool:
    return len(re.findall(r'(?<!\\)"', text)) % 2 == 0


def _bracket_problem(line: str) -> str | None:
    """检查一行（已剥离引号内容）的 ``[] () {}`` 栈配对。"""
    stripped = _strip_quoted(line)
    stack: list[str] = []
    for ch in stripped:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != _BRACKET_PAIRS[ch]:
                return f"括号未配对：出现多余的「{ch}」"
            stack.pop()
    if stack:
        return f"括号未闭合：缺少与「{''.join(stack)}」配对的右括号"
    return None


# ---------------------------------------------------------------------------
# flowchart / graph
# ---------------------------------------------------------------------------

_FLOW_SKIP_RE = re.compile(
    r"^(?:classDef|class|style|linkStyle|click|direction|accTitle|accDescr|title|%%)\b"
)
_ARROW_RE = re.compile(
    r"(?:<)?(?:-{2,}|={2,}|-\.+-?|~{3,})(?:>|x|o)?"
)
_EDGE_LABEL_RE = re.compile(r"\|[^|]*\|")
_NODE_DEF_RE = re.compile(r"(?<![\w-])([A-Za-z_][\w-]*)\s*(?=\[|\(|\{)")
_NODE_ID_RE = re.compile(r"(?<![\w-])([A-Za-z_][\w-]*)(?![\w-])")
_FLOW_KEYWORDS = {
    "end",
    "subgraph",
    "classDef",
    "class",
    "style",
    "linkStyle",
    "click",
    "direction",
    "and",
    "or",
    "flowchart",
    "graph",
}


def _split_statements(line: str) -> list[str]:
    """按引号外的 ``;`` 拆分语句（Mermaid 允许一行多语句）。"""
    parts: list[str] = []
    buf: list[str] = []
    in_quote = False
    escaped = False
    for ch in line:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch == '"':
            in_quote = not in_quote
            buf.append(ch)
            continue
        if ch == ";" and not in_quote:
            parts.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    parts.append("".join(buf))
    return [p.strip() for p in parts if p.strip()]


def _flow_node_refs(statement: str) -> list[str]:
    """提取一条 flowchart 语句引用的节点 id（用于节点计数与结构检查）。"""
    s = _strip_quoted(statement)
    s = _EDGE_LABEL_RE.sub("|L|", s)
    refs: list[str] = []
    for token in _NODE_DEF_RE.findall(s):
        if token not in _FLOW_KEYWORDS:
            refs.append(token)
    if not refs:
        # 无形状定义的裸节点：A --> B
        for seg in _ARROW_RE.split(s):
            seg = _EDGE_LABEL_RE.sub(" ", seg)
            seg = re.sub(r"[\[\](){}]", " ", seg)
            for token in _NODE_ID_RE.findall(seg):
                if token not in _FLOW_KEYWORDS:
                    refs.append(token)
    return refs


def _has_ref(segment: str) -> bool:
    """连线左/右段是否仍包含节点引用（排除仅剩边标签的情况）。"""
    s = _EDGE_LABEL_RE.sub(" ", _strip_quoted(segment)).strip()
    s = s.strip(";").strip()
    if not s:
        return False
    if _ARROW_RE.search(s):
        return True
    if re.search(r'[\]\)]|"', s):
        return True
    return bool(_NODE_ID_RE.search(s))


def _validate_flowchart(lines: list[str], warnings: list[str], issues: list[str]) -> None:
    first = lines[0].strip().rstrip(";").strip()
    parts = first.split()
    if len(parts) < 2 or parts[1] not in FLOW_DIRECTIONS:
        issues.append(
            f"flowchart 首行缺少合法方向（应为 LR/RL/TB/TD/BT 之一）：{first!r}"
        )

    subgraph_count = 0
    end_count = 0
    node_ids: set[str] = set()
    edge_count = 0

    for lineno, raw in enumerate(lines[1:], start=2):
        stripped = raw.strip()
        if not stripped or stripped.startswith("%%"):
            continue
        for stmt in _split_statements(stripped):
            if not stmt or stmt.startswith("%%"):
                continue
            if stmt == "end" or stmt == "end;":
                end_count += 1
                if end_count > subgraph_count:
                    issues.append(f"第 {lineno} 行多余的 end：没有与之配对的 subgraph")
                continue
            if stmt.startswith("subgraph"):
                subgraph_count += 1
                rest = stmt[len("subgraph"):].strip().rstrip(";").strip()
                if not rest:
                    issues.append(f"第 {lineno} 行 subgraph 缺少名称")
                bracket = _bracket_problem(stmt)
                if bracket:
                    issues.append(f"第 {lineno} 行 subgraph {bracket}：{stmt}")
                continue
            if _FLOW_SKIP_RE.match(stmt):
                continue
            bracket = _bracket_problem(stmt)
            if bracket:
                issues.append(f"flowchart 第 {lineno} 行{bracket}：{stmt}")
                continue

            node_ids.update(_flow_node_refs(stmt))

            # 去掉引号内容与边标签后检查箭头
            probe = _strip_quoted(stmt)
            probe = _EDGE_LABEL_RE.sub("|L|", probe)
            matches = list(_ARROW_RE.finditer(probe))
            if matches:
                edge_count += len(matches)
                for idx, m in enumerate(matches):
                    left = probe[: m.start()]
                    right = probe[m.end():]
                    # 链式连线 A --> B --> C：左段取上一箭头之后，右段取下一箭头之前
                    if idx > 0:
                        left = probe[matches[idx - 1].end(): m.start()]
                    if idx + 1 < len(matches):
                        right = probe[m.end(): matches[idx + 1].start()]
                    # 中间段允许是 `A -- 文本 --> B` 里的边文本（非 ASCII 文本）
                    left_is_edge_text = idx > 0 and bool(
                        re.search(r"[^\x00-\x7f]", _strip_quoted(left))
                    )
                    if not _has_ref(left) and not left_is_edge_text:
                        issues.append(
                            f"flowchart 第 {lineno} 行连线缺少源节点：{stmt}"
                        )
                        break
                    if not _has_ref(right):
                        issues.append(
                            f"flowchart 第 {lineno} 行连线缺少目标节点：{stmt}"
                        )
                        break
            elif re.search(r"(?:-->|---|-\.->|==>|--x|--o)\s*$", probe):
                issues.append(f"flowchart 第 {lineno} 行存在悬空连线：{stmt}")

    if subgraph_count > end_count:
        issues.append(f"subgraph 未闭合：{subgraph_count} 个 subgraph 只有 {end_count} 个 end")
    if not node_ids:
        issues.append("flowchart 未找到任何节点定义或连线")
    if edge_count == 0 and node_ids:
        warnings.append("flowchart 未检测到连线，仅包含孤立节点")
    if len(node_ids) > MAX_FLOWCHART_NODES:
        warnings.append(
            f"flowchart 节点数偏多（{len(node_ids)} 个，建议 ≤{MAX_FLOWCHART_NODES}），可考虑精简或分图"
        )


# ---------------------------------------------------------------------------
# sequenceDiagram
# ---------------------------------------------------------------------------

_SEQ_PARTICIPANT_RE = re.compile(r"^(participant|actor)\s+(\S+)(?:\s+as\s+(.+?))?\s*$")
_SEQ_ARROW_RE = re.compile(
    r"^(\S+?)\s*(-->>|->>|-->|->|--x|-x|--\)|-\))\s*(\S+?)\s*:\s*(.*)$"
)
_SEQ_NOTE_RE = re.compile(r"^Note\s+(over|left of|right of)\s+([^:]+?)\s*:\s*(.+?)\s*$")
_SEQ_BLOCK_OPEN = {"alt", "opt", "loop", "rect", "par", "critical", "break"}
_SEQ_BLOCK_MID = {"else", "and"}
_SEQ_SIMPLE_RE = re.compile(
    r"^(?:autonumber(?:\s+off)?|activate\s+\S+|deactivate\s+\S+|destroy\s+\S+|"
    r"title\s+.+|accTitle\s*:.*|accDescr\s*:.*|link\s+\S+.*|properties\s+.*|details\s+.*)$"
)


def _validate_sequence(lines: list[str], warnings: list[str], issues: list[str]) -> None:
    declared: set[str] = set()
    block_stack: list[str] = []
    message_count = 0
    has_autonumber = False

    for lineno, raw in enumerate(lines[1:], start=2):
        stmt = raw.strip()
        if not stmt or stmt.startswith("%%"):
            continue
        stmt = stmt.rstrip(";").strip()

        if stmt.startswith("autonumber"):
            has_autonumber = True
            continue
        if _SEQ_SIMPLE_RE.match(stmt):
            continue

        m = _SEQ_PARTICIPANT_RE.match(stmt)
        if m:
            declared.add(m.group(2))
            continue

        m = _SEQ_NOTE_RE.match(stmt)
        if m:
            names = [n.strip() for n in m.group(2).split(",") if n.strip()]
            if declared and any(n not in declared for n in names):
                unknown = [n for n in names if n not in declared]
                warnings.append(f"第 {lineno} 行 Note 引用了未声明的参与者：{'、'.join(unknown)}")
            continue

        m = _SEQ_ARROW_RE.match(stmt)
        if m:
            message_count += 1
            src, _arrow, dst, text = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            if not text:
                issues.append(f"第 {lineno} 行顺序图消息缺少文本：{stmt}")
            if declared:
                unknown = [n for n in (src, dst) if n not in declared]
                if unknown:
                    warnings.append(f"第 {lineno} 行箭头引用了未声明的参与者：{'、'.join(unknown)}")
            continue

        first_word = stmt.split()[0]
        if first_word in _SEQ_BLOCK_OPEN:
            block_stack.append(first_word)
            continue
        if first_word in _SEQ_BLOCK_MID:
            if not block_stack:
                issues.append(f"第 {lineno} 行 {first_word} 缺少对应的 alt/loop 块")
            continue
        if first_word == "end":
            if block_stack:
                block_stack.pop()
            else:
                issues.append(f"第 {lineno} 行存在多余的 end")
            continue
        if first_word in {"box", "end box"} or stmt.startswith("box "):
            continue
        if re.match(r"^(participant|actor)\b", stmt):
            issues.append(f"第 {lineno} 行参与者声明语法不合法：{stmt}")
            continue
        if re.match(r"^Note\b", stmt):
            issues.append(f"第 {lineno} 行 Note 语法不合法：{stmt}")
            continue

        issues.append(f"第 {lineno} 行无法识别的顺序图语句：{stmt}")

    if block_stack:
        issues.append(f"顺序图块未闭合：缺少 {len(block_stack)} 个 end（未闭合：{'、'.join(block_stack)}）")
    if message_count == 0:
        issues.append("sequenceDiagram 未找到任何消息箭头（如 A->>B: 文本）")
    if not has_autonumber:
        warnings.append("顺序图未启用 autonumber（建议开启自动编号）")
    if message_count > MAX_SEQ_MESSAGES:
        warnings.append(f"顺序图消息数偏多（{message_count} 条，建议 ≤{MAX_SEQ_MESSAGES}）")


# ---------------------------------------------------------------------------
# erDiagram
# ---------------------------------------------------------------------------

_ER_ENTITY_TOKEN = r'(?:"(?:[^"\\]|\\.)*"|[^\s{}]+)'
_ER_REL_RE = re.compile(
    r"^\s*(" + _ER_ENTITY_TOKEN + r")\s+([|}][o|](?:--|\.\.)[o|][|{])\s+("
    + _ER_ENTITY_TOKEN
    + r")\s*:\s*(.+?)\s*$"
)
_ER_BLOCK_RE = re.compile(r"^\s*(" + _ER_ENTITY_TOKEN + r")\s*\{\s*$")
_ER_ATTR_RE = re.compile(
    r'^([^\s"]+)\s+([^\s"]+)(?:\s+((?:PK|FK|UK)(?:\s*,\s*(?:PK|FK|UK))*))?(?:\s+"((?:[^"\\]|\\.)*)")?\s*$'
)
_ER_SIMPLE_RE = re.compile(
    r"^(?:title\s+.+|accTitle\s*:.*|accDescr\s*:.*|direction\s+\S+|"
    r"classDef\s+\S+.*|class\s+.+|style\s+.+|%%\s*.*)$"
)
_CJK_RE = re.compile(r"[\u3400-\u9fff]")


def _er_entity_issue(name: str) -> str | None:
    """裸实体名的基本合法性；带引号名字任意（由引号配对保证）。

    实测：裸斜杠（``设备/资产``）会渲染失败；中文、全角括号、英文、
    连字符等裸名可渲染。因此仅对斜杠 / 空白 / 花括号 / 冒号 / 引号报错。
    """
    if name.startswith('"'):
        return None
    if "/" in name:
        return f"实体名「{name}」含 /，裸名不合法，需用双引号包裹"
    if re.search(r'[\s{}:"]', name):
        return f"实体名「{name}」包含空白或特殊字符，需用双引号包裹"
    return None


def _validate_er(lines: list[str], warnings: list[str], issues: list[str]) -> None:
    in_block: str | None = None
    entities: list[str] = []
    relations: list[tuple[str, str, str, str]] = []

    def _add_entity(name: str) -> None:
        if name not in entities:
            entities.append(name)

    for lineno, raw in enumerate(lines[1:], start=2):
        stmt = raw.strip()
        if not stmt or stmt.startswith("%%"):
            continue
        if _ER_SIMPLE_RE.match(stmt):
            continue
        if stmt == "}":
            if in_block is None:
                issues.append(f"第 {lineno} 行存在多余的 }}（没有打开的实体块）")
            in_block = None
            continue
        if in_block is not None:
            if stmt.endswith("{"):
                issues.append(f"第 {lineno} 行实体块内不能嵌套 {{：{stmt}")
                continue
            m = _ER_ATTR_RE.match(stmt)
            if not m:
                issues.append(
                    f"第 {lineno} 行 ER 属性语法不合法（应为「类型 字段名 [PK|FK|UK] [\"注释\"]」）：{stmt}"
                )
            continue
        m = _ER_BLOCK_RE.match(stmt)
        if m:
            name = m.group(1)
            problem = _er_entity_issue(name)
            if problem:
                issues.append(f"第 {lineno} 行{problem}")
            in_block = name
            _add_entity(name)
            continue
        m = _ER_REL_RE.match(stmt)
        if m:
            left, card, right, label = m.group(1), m.group(2), m.group(3), m.group(4).strip()
            bad = False
            for name in (left, right):
                problem = _er_entity_issue(name)
                if problem:
                    issues.append(f"第 {lineno} 行{problem}")
                    bad = True
            if not label or not label.strip('"'):
                issues.append(f"第 {lineno} 行关系缺少标签（应为 `实体A ||--o{{ 实体B : \"关系\"`）：{stmt}")
                bad = True
            elif not label.startswith('"') and not _CJK_RE.search(label):
                warnings.append(f"第 {lineno} 行关系标签建议使用中文：{label}")
            if not bad:
                _add_entity(left)
                _add_entity(right)
                relations.append((left, card, right, label))
            continue
        # 允许独立实体声明（无属性块、无关系）
        if re.match(r"^" + _ER_ENTITY_TOKEN + r"$", stmt):
            name = stmt
            problem = _er_entity_issue(name)
            if problem:
                issues.append(f"第 {lineno} 行{problem}")
            else:
                _add_entity(name)
            continue
        issues.append(
            f"第 {lineno} 行无法识别的 erDiagram 语句（检查关系基数/冒号/引号）：{stmt}"
        )

    if in_block is not None:
        issues.append(f"实体块「{in_block}」未闭合：缺少 }}")
    if not entities and not relations:
        issues.append("erDiagram 未定义任何实体")
    elif not relations:
        warnings.append("erDiagram 未定义实体关系（建议补充 3–5 条关系）")
    if len(entities) > MAX_ER_ENTITIES:
        warnings.append(
            f"erDiagram 实体数偏多（{len(entities)} 个，建议 ≤{MAX_ER_ENTITIES}），可考虑拆分或归并"
        )


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def validate_mermaid(code: str) -> dict:
    """校验 Mermaid 源码。

    Args:
        code: Mermaid 源码字符串。

    Returns:
        ``{"ok": bool, "issues": list[str], "warnings": list[str]}``；
        ``issues`` 为空时 ``ok`` 为 True。
    """
    issues: list[str] = []
    warnings: list[str] = []

    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "issues": ["Mermaid 源码为空或不是字符串"], "warnings": []}

    text = code.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_CODE_LEN:
        issues.append(f"Mermaid 源码过长（{len(text)} 字符，上限约 {MAX_CODE_LEN}）")
    elif len(text) > WARN_CODE_LEN:
        warnings.append(f"Mermaid 源码偏长（{len(text)} 字符，建议 ≤{WARN_CODE_LEN}）")

    # 模板占位符检查：先剔除 %%{...}%% 指令本身（其结尾的 }} 属于语法而非占位符）
    placeholder_text = re.sub(r"%%\{.*?\}%%", "", text, flags=re.S)
    if "{{" in placeholder_text or "}}" in placeholder_text:
        issues.append("检测到模板占位符 {{ 或 }}，Mermaid 会误判为花括号节点，请移除")
    if re.search(r"%%\{", text):
        warnings.append("检测到 %%{...}%% 指令，SPEC 约定不使用 init 指令，建议移除")

    raw_lines = text.split("\n")
    lines = [ln for ln in raw_lines]
    # 首个有效行：跳过空行与 %% 注释（但保留 %%{ 指令行用于提示）
    first_idx = -1
    for i, ln in enumerate(lines):
        s = ln.strip()
        if not s or s.startswith("%%"):
            continue
        first_idx = i
        break
    if first_idx < 0:
        return {"ok": False, "issues": ["Mermaid 源码只有空行或注释"], "warnings": warnings}

    first_line = lines[first_idx].strip().rstrip(";").strip()
    type_token = first_line.split()[0] if first_line.split() else ""
    if type_token not in ALLOWED_DIAGRAM_TYPES:
        issues.append(
            f"首行图表类型不受支持：{type_token or '（空）'}；"
            "应以 flowchart / graph / sequenceDiagram / erDiagram 等开头"
        )
        return {"ok": False, "issues": issues, "warnings": warnings}

    if not _quotes_balanced(text):
        issues.append("双引号未配对：存在奇数个未转义的双引号")

    body = lines[first_idx:]
    if type_token in {"flowchart", "graph"}:
        _validate_flowchart(body, warnings, issues)
    elif type_token == "sequenceDiagram":
        _validate_sequence(body, warnings, issues)
    elif type_token == "erDiagram":
        _validate_er(body, warnings, issues)
    # 其它允许的图表类型：仅做全局检查（类型/引号/占位符/长度），保持宽容

    # 去重并保持顺序
    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in items:
            if item not in seen:
                seen.add(item)
                out.append(item)
        return out

    issues = _dedupe(issues)
    warnings = _dedupe(warnings)
    return {"ok": not issues, "issues": issues, "warnings": warnings}


__all__ = ["validate_mermaid", "ALLOWED_DIAGRAM_TYPES"]
