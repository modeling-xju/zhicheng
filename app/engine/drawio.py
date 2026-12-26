"""DrawIO（mxfile / mxGraphModel）生成与校验。

职责：
* ``build_drawio(diagram_key, model) -> str``：把 ``diagrams.py`` 产出的语义模型
  （角色/用例、模块/功能、分层节点、顺序图消息行、ER 实体/关系）排成可导入
  Draw.io 的完整 ``.drawio`` XML（单页 mxfile）。
* ``validate_drawio(xml, min_vertices=3, min_edges=2) -> {"ok", "issues", "warnings", "stats"}`：
  结构/引用/安全/规模校验。

布局口径（简洁、可编辑，不追求像素级精美）：
* 用例图：左侧角色，右侧「系统边界」虚线容器 + 用例列；角色→用例直连。
* 功能模块图：根节点 → 模块行（每行最多 5 个）→ 功能竖排。
* 架构图：四条横向分层色带；应用层内「运行时」在上、「模块」一排在下；
  跨层边正交路由，审计边从右侧通道绕行，备份/审计边在数据层下方绕行。
* 顺序图：参与者表头 + 生命线；消息按时间 y 递增，用相对锚点（exitX/exitY）
  连成水平线；自调用画成生命线旁的小处理框；Note 画成整行浅黄注释框。
* ER 图：实体卡片（标题 + 属性行，html=1 多行），网格排布；关系边使用
  Crow's Foot 箭头（ERmandOne / ERzeroToMany 等）；同排非相邻实体关系从
  上方通道绕行；多对多/一对多均带中文关系标签。

所有标签经 XML 属性转义并禁止未转义 ``<``/``&``；不生成 ``<script>``、外链、
``<image>`` 或事件处理器，保证导入安全。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

# ---------------------------------------------------------------------------
# 文本 / 样式工具
# ---------------------------------------------------------------------------


def _xml_attr(value) -> str:
    """XML 属性值转义：& < > \" 以及控制字符；换行折成空格（标签保持单行）。"""
    s = "" if value is None else str(value)
    s = s.replace("\r\n", " ").replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = "".join(ch for ch in s if ord(ch) >= 0x20)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _html_text(value) -> str:
    """ER 卡片 html=1 文本的额外转义（防止用户文本被当成 HTML 标签）。"""
    s = "" if value is None else str(value)
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _num(value) -> str:
    v = round(float(value), 2)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").rstrip(".")


# 低饱和配色（与前端主题解耦，保证导出/离线查看时依旧克制）
_PALETTE = {
    "actor": ("#e8effa", "#7b93b8"),
    "usecase": ("#ffffff", "#9aa7b8"),
    "admin": ("#f6efe2", "#c2a878"),
    "common": ("#eef3ee", "#9bb09b"),
    "root": ("#dbe6f4", "#7b93b8"),
    "module": ("#e8effa", "#7b93b8"),
    "feature": ("#ffffff", "#9aa7b8"),
    "fe": ("#e6f0e8", "#7fa38a"),
    "sec": ("#eef1f7", "#8b9ab5"),
    "app": ("#f3ecdf", "#c2a878"),
    "data": ("#eceff3", "#8b98a8"),
    "ops": ("#f7f2e6", "#c9b27a"),
    "note": ("#fff8e1", "#e6c97a"),
}

_BAND_FILLS = ["#f8fafc", "#f7f9fb", "#fbfaf7", "#f8f9fb"]


def _box_style(fill: str, stroke: str, *, font: int = 12, bold: bool = False,
               extra: str = "", align: str = "center", valign: str = "middle") -> str:
    parts = [
        "rounded=1",
        "arcSize=14",
        "whiteSpace=wrap",
        "html=1",
        f"fillColor={fill}",
        f"strokeColor={stroke}",
        "fontColor=#1f2a3a",
        f"fontSize={font}",
        f"align={align}",
        f"verticalAlign={valign}",
        "spacingLeft=8",
        "spacingRight=8",
    ]
    if bold:
        parts.append("fontStyle=1")
    if extra:
        parts.append(extra)
    return ";".join(parts) + ";"


def _title_style() -> str:
    return (
        "text;html=1;align=left;verticalAlign=middle;fontSize=15;fontStyle=1;"
        "fontColor=#1f2a3a;strokeColor=none;fillColor=none;spacingLeft=0;"
    )


def _band_style(fill: str, stroke: str, label: str = "") -> str:
    parts = [
        "rounded=1",
        "arcSize=6",
        "whiteSpace=wrap",
        "html=1",
        f"fillColor={fill}",
        f"strokeColor={stroke}",
        "dashed=1",
        "fontColor=#334155",
        "fontSize=12",
        "fontStyle=1",
        "align=left",
        "verticalAlign=top",
        "spacingLeft=12",
        "spacingTop=8",
        "container=0",
    ]
    if label:
        parts.append(f"label={label}")
    return ";".join(parts) + ";"


def _edge_style(*, orth: bool = True, dashed: bool = False, color: str = "#64748b",
                end_arrow: str = "block", start_arrow: str = "none",
                width: float = 1.3, font: int = 10) -> str:
    parts = [
        f"edgeStyle={'orthogonalEdgeStyle' if orth else 'none'}",
        "rounded=0",
        "html=1",
        f"endArrow={end_arrow}",
        "endFill=1" if end_arrow == "block" else "endFill=0",
        f"startArrow={start_arrow}",
        "startFill=1" if start_arrow != "none" else "startFill=0",
        f"strokeColor={color}",
        f"strokeWidth={width}",
        f"fontSize={font}",
        "fontColor=#475569",
        "labelBackgroundColor=#ffffff",
    ]
    if dashed:
        parts.append("dashed=1")
    return ";".join(parts) + ";"


def _anchor_style(style: str, *, exit_x=None, exit_y=None, entry_x=None, entry_y=None,
                  exit_d: int = 0, entry_d: int = 0) -> str:
    parts = [style.rstrip(";")]
    if exit_x is not None:
        parts.append(f"exitX={_num(exit_x)};exitY={_num(exit_y)};exitDx={exit_d};exitDy={exit_d}")
    if entry_x is not None:
        parts.append(f"entryX={_num(entry_x)};entryY={_num(entry_y)};entryDx={entry_d};entryDy={entry_d}")
    return ";".join(parts) + ";"


# ---------------------------------------------------------------------------
# Canvas：负责 cell 组装、id 唯一与页面尺寸
# ---------------------------------------------------------------------------


class _Canvas:
    def __init__(self, diagram_key: str, title: str, prefix: str):
        self.diagram_key = diagram_key
        self.title = title
        self.prefix = prefix
        self._cells: list[str] = []
        self._vertex_ids: set[str] = set()
        self._all_ids: set[str] = set()
        self._edge_n = 0
        self.max_x = 0.0
        self.max_y = 0.0

    # -- id --
    def _vid(self, name: str) -> str:
        return f"{self.prefix}-{name}"

    def _register(self, full_id: str) -> None:
        if full_id in self._all_ids:
            raise ValueError(f"DrawIO cell id 重复：{full_id}")
        self._all_ids.add(full_id)

    # -- geometry --
    def _grow(self, x: float, y: float) -> None:
        self.max_x = max(self.max_x, x)
        self.max_y = max(self.max_y, y)

    # -- cells --
    def vertex(self, name: str, label: str, x: float, y: float, w: float, h: float,
               style: str) -> str:
        full_id = self._vid(name)
        self._register(full_id)
        self._vertex_ids.add(full_id)
        x, y, w, h = round(x), round(y), round(w), round(h)
        self._grow(x + w, y + h)
        self._cells.append(
            f'        <mxCell id="{_xml_attr(full_id)}" value="{_xml_attr(label)}" '
            f'style="{_xml_attr(style)}" vertex="1" parent="1">\n'
            f'          <mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry" />\n'
            f"        </mxCell>"
        )
        return full_id

    def edge(self, source: str, target: str, *, label: str = "", style: str = "",
             points: list[tuple[float, float]] | None = None) -> str:
        self._edge_n += 1
        full_id = self._vid(f"_e{self._edge_n}")
        self._register(full_id)
        src = self._vid(source) if not source.startswith(f"{self.prefix}-") else source
        dst = self._vid(target) if not target.startswith(f"{self.prefix}-") else target
        if src not in self._vertex_ids:
            raise ValueError(f"DrawIO 边 {full_id} 的 source 不存在：{source}")
        if dst not in self._vertex_ids:
            raise ValueError(f"DrawIO 边 {full_id} 的 target 不存在：{target}")
        pts = [(round(px), round(py)) for px, py in (points or []) if px is not None and py is not None]
        for px, py in pts:
            self._grow(px + 8, py + 8)
        if pts:
            pts_xml = "".join(f'<mxPoint x="{px}" y="{py}" />' for px, py in pts)
            geo = (
                '          <mxGeometry relative="1" as="geometry">\n'
                f'            <Array as="points">{pts_xml}</Array>\n'
                "          </mxGeometry>\n"
            )
        else:
            geo = '          <mxGeometry relative="1" as="geometry" />\n'
        self._cells.append(
            f'        <mxCell id="{_xml_attr(full_id)}" value="{_xml_attr(label)}" '
            f'style="{_xml_attr(style)}" edge="1" parent="1" source="{_xml_attr(src)}" '
            f'target="{_xml_attr(dst)}">\n{geo}        </mxCell>'
        )
        return full_id

    # -- render --
    def render(self) -> str:
        page_w = max(900, int((self.max_x + 40 + 19) // 20 * 20))
        page_h = max(560, int((self.max_y + 40 + 19) // 20 * 20))
        cells = "\n".join(self._cells)
        return (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<mxfile host="app.diagrams.net" modified="2026-01-01T00:00:00.000Z" '
            'agent="zhicheng-diagram-engine" version="24.0.0" type="device" pages="1">\n'
            f'  <diagram id="{_xml_attr(self.diagram_key)}" name="{_xml_attr(self.title)}">\n'
            f'    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" '
            f'connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{page_w}" '
            f'pageHeight="{page_h}" math="0" shadow="0">\n'
            "      <root>\n"
            '        <mxCell id="0" />\n'
            '        <mxCell id="1" parent="0" />\n'
            f"{cells}\n"
            "      </root>\n"
            "    </mxGraphModel>\n"
            "  </diagram>\n"
            "</mxfile>\n"
        )


def _add_title(c: _Canvas, title: str, width: int = 900) -> None:
    c.vertex("_title", title, 40, 14, width, 26, _title_style())


# ---------------------------------------------------------------------------
# 1) 用例图
# ---------------------------------------------------------------------------


def _layout_use_case(model: dict) -> _Canvas:
    title = model.get("title") or "D1 用例图"
    actors = model.get("actors") or []
    use_cases = model.get("use_cases") or []
    edges = model.get("edges") or []
    boundary_label = model.get("boundary") or "系统边界"

    c = _Canvas("use_case", title, "uc")
    _add_title(c, title)

    actor_w, actor_h = 210, 46
    uc_w, uc_h = 236, 40
    left = 40
    boundary_x = 310
    boundary_w = uc_w + 64
    uc_x = boundary_x + 32
    band_y = 66
    uc_y0 = 114
    uc_step = 52
    n_uc = max(len(use_cases), 1)
    band_h = 54 + n_uc * uc_step
    c.vertex("_boundary", boundary_label, boundary_x, band_y, boundary_w, band_h,
             _band_style("#f7f9fc", "#b9c4d2"))

    n_actor = max(len(actors), 1)
    if n_actor == 1:
        actor_ys = [band_y + (band_h - actor_h) // 2]
    else:
        y0 = band_y + 32
        span = band_h - 32 - actor_h - 16
        actor_ys = [y0 + round(i * span / (n_actor - 1)) for i in range(n_actor)]

    actor_cell: dict[str, str] = {}
    for i, actor in enumerate(actors):
        fill, stroke = _PALETTE["actor"]
        actor_cell[actor["id"]] = c.vertex(
            actor["id"], actor["label"], left, actor_ys[i], actor_w, actor_h,
            _box_style(fill, stroke, font=12, bold=True),
        )

    for i, uc in enumerate(use_cases):
        kind = uc.get("kind", "usecase")
        if kind == "admin":
            fill, stroke = _PALETTE["admin"]
            style = _box_style(fill, stroke, font=12, bold=True)
        elif kind == "common":
            fill, stroke = _PALETTE["common"]
            style = _box_style(fill, stroke, font=12, bold=True)
        else:
            fill, stroke = _PALETTE["usecase"]
            style = _box_style(fill, stroke, font=12)
        c.vertex(uc["id"], uc["label"], uc_x, uc_y0 + i * uc_step, uc_w, uc_h, style)

    edge_style = _edge_style(orth=False, width=1.2)
    edge_style = _anchor_style(
        edge_style, exit_x=1, exit_y=0.5, entry_x=0, entry_y=0.5, exit_d=4, entry_d=4
    )
    for e in edges:
        src, dst = e.get("source"), e.get("target")
        if src in actor_cell and dst:
            c.edge(src, dst, style=edge_style)
    return c


# ---------------------------------------------------------------------------
# 2) 功能模块图
# ---------------------------------------------------------------------------


def _layout_module(model: dict) -> _Canvas:
    title = model.get("title") or "D2 功能模块图"
    root = model.get("root") or {"id": "ROOT", "label": "系统"}
    groups = model.get("groups") or []

    c = _Canvas("module", title, "mod")
    _add_title(c, title)

    cols = min(max(len(groups), 1), 5)
    col_w = 182
    node_w = 158
    left = 40
    root_w, root_h = 260, 44
    content_w = (cols - 1) * col_w + node_w
    root_x = left + (content_w - root_w) // 2
    root_y = 58
    root_id = root.get("id") or "ROOT"
    fill, stroke = _PALETTE["root"]
    c.vertex(root_id, root["label"], root_x, root_y, root_w, root_h,
             _box_style(fill, stroke, font=13, bold=True))
    c._grow(left + content_w, root_y + root_h)

    root_edge = _edge_style(orth=True)
    root_edge = _anchor_style(root_edge, exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0, exit_d=4, entry_d=6)
    group_edge = _edge_style(orth=True, color="#7b8ea6")
    group_edge = _anchor_style(group_edge, exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=0, exit_d=4, entry_d=6)

    rows = [groups[i: i + cols] for i in range(0, len(groups), cols)]
    y_cursor = 138
    for row_groups in rows:
        max_f = max((len(g.get("features") or []) for g in row_groups), default=1)
        row_h = 56 + max_f * 44 + 22
        for i, group in enumerate(row_groups):
            gx = left + i * col_w
            gy = y_cursor
            fill, stroke = _PALETTE["module"]
            c.vertex(group["id"], group["label"], gx, gy, node_w, 36,
                     _box_style(fill, stroke, font=12, bold=True))
            c.edge(root_id, group["id"], style=root_edge)
            fy = gy + 58
            for feat in group.get("features") or []:
                fill, stroke = _PALETTE["feature"]
                c.vertex(feat["id"], feat["label"], gx, fy, node_w, 36,
                         _box_style(fill, stroke, font=11))
                c.edge(group["id"], feat["id"], style=group_edge)
                fy += 44
        y_cursor += row_h
    c._grow(left + content_w, y_cursor - 22)
    return c


# ---------------------------------------------------------------------------
# 3) 系统架构图
# ---------------------------------------------------------------------------


def _layout_architecture(model: dict) -> _Canvas:
    title = model.get("title") or "D3 系统架构图"
    layers = model.get("layers") or []
    edges = model.get("edges") or []

    c = _Canvas("architecture", title, "arc")
    _add_title(c, title)

    node_w, node_h = 150, 44
    gap_x = 24
    inner = 28
    left = 40
    band_w = 0
    max_nodes = 1
    for layer in layers:
        max_nodes = max(max_nodes, len(layer.get("nodes") or []), 1)
        if layer.get("row2"):
            max_nodes = max(max_nodes, len(layer.get("row2") or []), 1)
    content_w = max_nodes * node_w + (max_nodes - 1) * gap_x
    band_w = content_w + 2 * inner
    band_right = left + band_w

    # 位置：先排 band，再排节点
    pos: dict[str, dict] = {}
    layer_of: dict[str, int] = {}
    band_geo: list[dict] = []
    y_cursor = 62
    band_gap = 44
    for li, layer in enumerate(layers):
        nodes = layer.get("nodes") or []
        row2 = layer.get("row2") or []
        if row2:
            band_h = 40 + node_h + 28 + node_h + 18
        else:
            band_h = 40 + node_h + 18
        band_top = y_cursor
        band_bottom = y_cursor + band_h
        band_geo.append({"x": left, "y": band_top, "w": band_w, "h": band_h, "bottom": band_bottom})
        fill = _BAND_FILLS[li % len(_BAND_FILLS)]
        c.vertex(f"_band{li}", layer.get("label", ""), left, band_top, band_w, band_h,
                 _band_style(fill, "#c2ccd8"))
        ny = band_top + 40
        row_content = len(nodes) * node_w + max(len(nodes) - 1, 0) * gap_x
        start = left + inner + (content_w - row_content) // 2
        for i, node in enumerate(nodes):
            nx = start + i * (node_w + gap_x)
            pos[node["id"]] = {"x": nx, "y": ny, "w": node_w, "h": node_h, "cx": nx + node_w / 2,
                               "cy": ny + node_h / 2, "layer": li}
            layer_of[node["id"]] = li
            fill_n, stroke_n = _PALETTE.get(node.get("kind", "app"), _PALETTE["app"])
            c.vertex(node["id"], node["label"], nx, ny, node_w, node_h,
                     _box_style(fill_n, stroke_n, font=11, bold=node.get("kind") in {"app", "data"}))
        if row2:
            ny2 = ny + node_h + 28
            r2_content = len(row2) * node_w + max(len(row2) - 1, 0) * gap_x
            start2 = left + inner + (content_w - r2_content) // 2
            for i, node in enumerate(row2):
                nx = start2 + i * (node_w + gap_x)
                pos[node["id"]] = {"x": nx, "y": ny2, "w": node_w, "h": node_h,
                                   "cx": nx + node_w / 2, "cy": ny2 + node_h / 2, "layer": li}
                layer_of[node["id"]] = li
                fill_n, stroke_n = _PALETTE.get(node.get("kind", "app"), _PALETTE["app"])
                c.vertex(node["id"], node["label"], nx, ny2, node_w, node_h,
                         _box_style(fill_n, stroke_n, font=11, bold=False))
        y_cursor = band_bottom + band_gap
    c._grow(band_right, y_cursor - band_gap)

    # 边的几何分类
    max_band_bottom = max((b["bottom"] for b in band_geo), default=y_cursor)
    channel_x = band_right - 16
    below_y = max_band_bottom + 20

    down_edges: list[dict] = []
    horiz_edges: list[dict] = []
    channel_edges: list[dict] = []
    below_edges: list[dict] = []
    for e in edges:
        src, dst = e.get("source"), e.get("target")
        if src not in pos or dst not in pos:
            continue
        s, t = pos[src], pos[dst]
        route = e.get("route")
        if route == "below":
            below_edges.append(e)
        elif route == "channel":
            channel_edges.append(e)
        elif t["cy"] > s["cy"] + 10:
            down_edges.append(e)
        elif t["cy"] < s["cy"] - 10:
            down_edges.append(e)
        else:
            horiz_edges.append(e)

    # 下行边：按 source / target 分组分配锚点（避免所有线汇聚一点）
    by_src: dict[str, list[dict]] = {}
    by_dst: dict[str, list[dict]] = {}
    for e in down_edges:
        by_src.setdefault(e["source"], []).append(e)
        by_dst.setdefault(e["target"], []).append(e)
    for group in by_src.values():
        group.sort(key=lambda e: pos[e["target"]]["cx"])
    for group in by_dst.values():
        group.sort(key=lambda e: pos[e["source"]]["cx"])

    for e in down_edges:
        s, t = pos[e["source"]], pos[e["target"]]
        sg = by_src[e["source"]]
        dg = by_dst[e["target"]]
        exit_x = 0.5 if len(sg) == 1 else 0.15 + 0.7 * sg.index(e) / (len(sg) - 1)
        entry_x = 0.5 if len(dg) == 1 else 0.18 + 0.64 * dg.index(e) / (len(dg) - 1)
        downward = t["cy"] > s["cy"]
        style = _edge_style(orth=True, dashed=bool(e.get("dashed")))
        style = _anchor_style(
            style,
            exit_x=exit_x, exit_y=1 if downward else 0,
            entry_x=entry_x, entry_y=0 if downward else 1,
            exit_d=4, entry_d=6,
        )
        c.edge(e["source"], e["target"], style=style)

    for e in horiz_edges:
        s, t = pos[e["source"]], pos[e["target"]]
        rightwards = t["cx"] >= s["cx"]
        style = _edge_style(orth=True, dashed=bool(e.get("dashed")))
        style = _anchor_style(
            style,
            exit_x=1 if rightwards else 0, exit_y=0.5,
            entry_x=0 if rightwards else 1, entry_y=0.5,
            exit_d=4, entry_d=4,
        )
        c.edge(e["source"], e["target"], style=style)

    for e in channel_edges:
        s, t = pos[e["source"]], pos[e["target"]]
        pts = [(channel_x, s["cy"]), (channel_x, t["cy"])]
        style = _edge_style(orth=True, dashed=bool(e.get("dashed")))
        style = _anchor_style(style, exit_x=1, exit_y=0.5, entry_x=1, entry_y=0.5, exit_d=4, entry_d=4)
        c.edge(e["source"], e["target"], style=style, points=pts)

    for e in below_edges:
        s, t = pos[e["source"]], pos[e["target"]]
        pts = [(s["cx"], below_y), (t["cx"], below_y)]
        style = _edge_style(orth=True, dashed=bool(e.get("dashed")))
        style = _anchor_style(style, exit_x=0.5, exit_y=1, entry_x=0.5, entry_y=1, exit_d=6, entry_d=6)
        c.edge(e["source"], e["target"], style=style, points=pts)
    return c


# ---------------------------------------------------------------------------
# 4) 顺序图（生命线 + 按时间 y 排列的消息连线）
# ---------------------------------------------------------------------------


def _est_cn_width(text: str, font: int = 12) -> int:
    """粗略估算文本像素宽（中文按 1 字宽，ASCII 按 0.6 字宽）。"""
    total = 0.0
    for ch in text:
        total += font * (0.58 if ord(ch) < 128 else 1.02)
    return int(total)


def _layout_sequence(model: dict) -> _Canvas:
    title = model.get("title") or "D4 顺序图"
    participants = model.get("participants") or []
    rows = model.get("rows") or []

    c = _Canvas("sequence", title, "seq")
    _add_title(c, title)

    n = len(participants)
    if n == 0:
        return c
    max_label_px = max(_est_cn_width(p["label"], 12) for p in participants)
    hw = max(116, min(196, max_label_px + 34))
    col_w = max(hw + 40, 214)
    x0 = 50
    header_y, header_h = 46, 44
    row_y0, row_step = 146, 54
    lifeline_top = 92
    n_rows = max(len(rows), 1)
    last_y = row_y0 + (n_rows - 1) * row_step
    lifeline_bottom = last_y + 44
    lifeline_h = lifeline_bottom - lifeline_top
    total_w = x0 + (n - 1) * col_w + hw

    # 表头 + 生命线
    for i, p in enumerate(participants):
        px = x0 + i * col_w
        fill, stroke = _PALETTE.get(p.get("kind", "fe"), _PALETTE["fe"])
        c.vertex(f"h-{p['id']}", p["label"], px, header_y, hw, header_h,
                 _box_style(fill, stroke, font=12, bold=True))
        lx = px + hw / 2 - 1
        c.vertex(
            f"l-{p['id']}", "", lx, lifeline_top, 2, lifeline_h,
            "rounded=0;html=1;fillColor=none;strokeColor=#94a3b8;dashed=1;dashPattern=4 4;"
            "strokeWidth=1.2;opacity=90;",
        )
    c._grow(total_w, lifeline_bottom + 24)

    def ratio(y: float) -> float:
        return (y - lifeline_top) / lifeline_h

    msg_no = 0
    for j, row in enumerate(rows):
        y = row_y0 + j * row_step
        kind = row.get("type")
        if kind == "note":
            text = row.get("text", "")
            c.vertex(
                f"note-{j}", f"注：{text}", x0, y - 18, total_w - x0, 36,
                _box_style(*_PALETTE["note"], font=10, align="left",
                           extra="arcSize=10;spacingLeft=10;spacingRight=10"),
            )
            continue
        if kind not in ("msg", "self"):
            continue
        msg_no += 1
        if kind == "self":
            actor = row.get("actor", "")
            if actor not in {p["id"] for p in participants}:
                continue
            idx = [p["id"] for p in participants].index(actor)
            lx = x0 + idx * col_w + hw / 2
            pw = 184
            px = lx + 16
            c.vertex(
                f"self-{j}", f"{msg_no}. {row.get('text', '')}", px, y - 15, pw, 30,
                _box_style(*_PALETTE["app"], font=10, extra="arcSize=18;"),
            )
            st = _edge_style(orth=False, width=1.2)
            c.edge(
                f"l-{actor}", f"self-{j}",
                style=_anchor_style(
                    st, exit_x=1, exit_y=ratio(y), entry_x=0, entry_y=0.5, exit_d=2, entry_d=2
                ),
            )
            c.edge(
                f"self-{j}", f"l-{actor}",
                style=_anchor_style(
                    st, exit_x=0, exit_y=0.5, entry_x=1, entry_y=ratio(y), exit_d=2, entry_d=2
                ),
            )
            c._grow(px + pw, y + 20)
            continue

        src, dst = row.get("from"), row.get("to")
        ids = [p["id"] for p in participants]
        if src not in ids or dst not in ids:
            continue
        si, ti = ids.index(src), ids.index(dst)
        text = row.get("text", "")
        label = f"{msg_no}. {text}"
        text_px = _est_cn_width(label, 10)
        # 自调用已在上面处理；普通消息
        s_cx = x0 + si * col_w + hw / 2
        t_cx = x0 + ti * col_w + hw / 2
        rightwards = t_cx >= s_cx
        dashed = bool(row.get("dashed"))
        style = _edge_style(orth=False, dashed=dashed, width=1.25)
        style = _anchor_style(
            style,
            exit_x=1 if rightwards else 0, exit_y=ratio(y),
            entry_x=0 if rightwards else 1, entry_y=ratio(y),
            exit_d=2, entry_d=2,
        )
        c.edge(f"l-{src}", f"l-{dst}", label=label, style=style)
        # 标签可能超出两生命线间距：按标签宽度适当扩展画布
        mid_x = (s_cx + t_cx) / 2
        c._grow(mid_x + text_px / 2 + 16, y + 10)
    return c


# ---------------------------------------------------------------------------
# 5) 概念 ER 图
# ---------------------------------------------------------------------------

_ER_CARD_W = 240
_ER_ATTR_H = 19
_ER_COL_W = 300

_ER_START_ARROW = {
    "||": "ERmandOne",
    "|o": "ERzeroToOne",
    "}o": "ERzeroToMany",
    "}|": "ERoneToMany",
}
_ER_END_ARROW = {
    "||": "ERmandOne",
    "o|": "ERzeroToOne",
    "o{": "ERzeroToMany",
    "|{": "ERoneToMany",
}


def _er_card_label(entity: dict) -> str:
    lines = [f"<b>{_html_text(entity.get('name', ''))}</b>"]
    for attr in entity.get("attrs") or []:
        parts = [str(attr.get("type", "")), str(attr.get("name", ""))]
        if attr.get("key"):
            parts.append(str(attr["key"]))
        line = " ".join(p for p in parts if p)
        if attr.get("comment"):
            line += f" · {_html_text(attr['comment'])}"
        lines.append(_html_text(line) if not attr.get("comment") else line)
    return "<br/>".join(lines)


def _layout_er(model: dict) -> _Canvas:
    title = model.get("title") or "D5 概念 ER 图"
    entities = model.get("entities") or []
    relations = model.get("relations") or []

    c = _Canvas("er", title, "er")
    _add_title(c, title)

    n = max(len(entities), 1)
    if n >= 5:
        cols = 3
    elif n >= 3:
        cols = 2
    else:
        cols = 1
    x0 = 50
    y0 = 96
    gap_y = 46

    # 先算卡片高度（标题过长时预留换行），按行排布
    card_h = []
    for ent in entities:
        name = str(ent.get("name") or "")
        title_lines = max(1, (len(name) + 18) // 19)
        h = 36 + (title_lines - 1) * _ER_ATTR_H + len(ent.get("attrs") or []) * _ER_ATTR_H + 12
        card_h.append(h)
    pos: dict[str, dict] = {}
    row_idx = 0
    cursor_y = y0
    for r_start in range(0, len(entities), cols):
        row_ents = entities[r_start: r_start + cols]
        row_h = max((card_h[r_start + k] for k in range(len(row_ents))), default=60)
        for k, ent in enumerate(row_ents):
            idx = r_start + k
            ex = x0 + k * _ER_COL_W
            ey = cursor_y
            fill = "#fbf8ef" if ent.get("generic") else ("#f8fafc" if row_idx % 2 == 0 else "#ffffff")
            fill = "#ffffff" if not ent.get("generic") else fill
            style = (
                "rounded=1;arcSize=6;whiteSpace=wrap;html=1;"
                f"fillColor={fill};strokeColor=#94a3b8;fontColor=#1f2a3a;fontSize=11;"
                "align=left;verticalAlign=top;spacingLeft=10;spacingTop=6;spacingRight=8;"
            )
            cell_id = c.vertex(ent["id"], _er_card_label(ent), ex, ey, _ER_CARD_W, card_h[idx], style)
            pos[ent["name"]] = {"x": ex, "y": ey, "w": _ER_CARD_W, "h": card_h[idx],
                                "cx": ex + _ER_CARD_W / 2, "cy": ey + card_h[idx] / 2,
                                "row": row_idx, "col": k, "cell": cell_id}
        cursor_y += row_h + gap_y
        row_idx += 1
    c._grow(x0 + (cols - 1) * _ER_COL_W + _ER_CARD_W, cursor_y - gap_y)

    # 关系边
    pair_groups: dict[tuple[str, str], list[dict]] = {}
    down_groups: dict[str, list[dict]] = {}
    edge_plans: list[dict] = []
    for rel in relations:
        left, right = rel.get("left"), rel.get("right")
        if left not in pos or right not in pos or left == right:
            continue
        pl, pr = pos[left], pos[right]
        plan = {"rel": rel, "left": left, "right": right}
        if pl["row"] == pr["row"]:
            if abs(pl["col"] - pr["col"]) == 1:
                key = tuple(sorted([left, right]))
                pair_groups.setdefault(key, []).append(plan)
                plan["kind"] = "adjacent"
            else:
                plan["kind"] = "row_channel"
        elif pl["col"] == pr["col"]:
            plan["kind"] = "vertical"
        else:
            plan["kind"] = "cross_row"
            down_groups.setdefault(right, []).append(plan)
        edge_plans.append(plan)

    def _er_style(card: str) -> str:
        left_card = card[:2]
        right_card = card[-2:]
        start = _ER_START_ARROW.get(left_card, "ERmandOne")
        end = _ER_END_ARROW.get(right_card, "ERzeroToMany")
        return (
            "edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;"
            f"startArrow={start};startFill=1;endArrow={end};endFill=1;"
            "strokeColor=#64748b;strokeWidth=1.2;fontSize=10;fontColor=#475569;"
            "labelBackgroundColor=#ffffff;"
        )

    # 相邻同排：同一对实体的多条关系上下错开
    for key, plans in pair_groups.items():
        m = len(plans)
        for k, plan in enumerate(plans):
            rel = plan["rel"]
            pl, pr = pos[plan["left"]], pos[plan["right"]]
            rightwards = pr["cx"] >= pl["cx"]
            off = 0.5 + (k - (m - 1) / 2) * 0.24
            style = _edge_style(orth=True, color="#64748b", width=1.2, end_arrow="none")
            style = _er_style(rel.get("card", "||--o{"))
            style = _anchor_style(
                style,
                exit_x=1 if rightwards else 0, exit_y=off,
                entry_x=0 if rightwards else 1, entry_y=off,
                exit_d=4, entry_d=4,
            )
            c.edge(pl["cell"], pr["cell"], label=rel.get("label", ""), style=style)

    for plan in edge_plans:
        if plan.get("kind") == "adjacent":
            continue
        rel = plan["rel"]
        pl, pr = pos[plan["left"]], pos[plan["right"]]
        style = _er_style(rel.get("card", "||--o{"))
        if plan["kind"] == "row_channel":
            channel_y = min(pl["y"], pr["y"]) - 18
            pts = [(pl["cx"], channel_y), (pr["cx"], channel_y)]
            style = _anchor_style(style, exit_x=0.5, exit_y=0, entry_x=0.5, entry_y=0,
                                  exit_d=6, entry_d=6)
            c.edge(pl["cell"], pr["cell"], label=rel.get("label", ""), style=style, points=pts)
        elif plan["kind"] == "vertical":
            downward = pr["cy"] > pl["cy"]
            style = _anchor_style(
                style,
                exit_x=0.5, exit_y=1 if downward else 0,
                entry_x=0.5, entry_y=0 if downward else 1,
                exit_d=6, entry_d=6,
            )
            c.edge(pl["cell"], pr["cell"], label=rel.get("label", ""), style=style)
        else:  # cross_row
            grp = down_groups.get(plan["right"], [])
            downward = pr["cy"] > pl["cy"]
            entry_x = 0.5 if len(grp) == 1 else 0.3 + 0.4 * grp.index(plan) / (len(grp) - 1)
            style = _anchor_style(
                style,
                exit_x=0.5, exit_y=1 if downward else 0,
                entry_x=entry_x, entry_y=0 if downward else 1,
                exit_d=6, entry_d=6,
            )
            c.edge(pl["cell"], pr["cell"], label=rel.get("label", ""), style=style)

    footer_y = cursor_y - gap_y + 14
    c.vertex(
        "_footer",
        "注：概念 ER 草稿，物理表结构与约束以 A05 数据库设计为准；多对多关系由中间表落地。",
        50, footer_y, 900, 22,
        "text;html=1;align=left;verticalAlign=middle;fontSize=9;fontColor=#64748b;"
        "strokeColor=none;fillColor=none;spacingLeft=0;",
    )
    return c


# ---------------------------------------------------------------------------
# build_drawio
# ---------------------------------------------------------------------------

_LAYOUTS = {
    "use_case": _layout_use_case,
    "module": _layout_module,
    "architecture": _layout_architecture,
    "sequence": _layout_sequence,
    "er": _layout_er,
}


def build_drawio(diagram_key: str, model: dict) -> str:
    """按图纸 key 生成完整、可导入 Draw.io 的 mxfile XML。

    Args:
        diagram_key: ``use_case`` / ``module`` / ``architecture`` / ``sequence`` / ``er``。
        model: 语义模型（由 ``diagrams.py`` 构造；含 title 与各图节点/边/行数据）。

    Returns:
        以 ``<?xml version="1.0" encoding="UTF-8"?>`` 开头的 mxfile 字符串。

    Raises:
        ValueError: key 未知或模型引用了不存在的节点。
    """
    layout = _LAYOUTS.get(diagram_key)
    if layout is None:
        raise ValueError(f"未知图纸 key：{diagram_key!r}")
    return layout(model or {}).render()


# ---------------------------------------------------------------------------
# validate_drawio
# ---------------------------------------------------------------------------

_DANGEROUS_RE = [
    (re.compile(r"<script\b", re.IGNORECASE), "包含 <script> 标签"),
    (re.compile(r"javascript\s*:", re.IGNORECASE), "包含 javascript: 伪协议"),
    (re.compile(r"https?://", re.IGNORECASE), "包含外链 URL（http/https）"),
    (re.compile(r"<image\b", re.IGNORECASE), "包含 <image> 外链图片"),
    (re.compile(r"xlink:href\s*=", re.IGNORECASE), "包含 xlink:href 外部引用"),
    (re.compile(r"(?<![\w-])href\s*=", re.IGNORECASE), "包含 href 外部引用"),
    (
        re.compile(
            r"\son(?:click|load|error|mouseover|mouseout|focus|blur|change|submit|"
            r"dblclick|keydown|keyup|keypress|input|toggle|unload)\s*=",
            re.IGNORECASE,
        ),
        "包含内联事件处理器属性",
    ),
]


def _cell_id(cell: ET.Element) -> str:
    return cell.get("id") or ""


def validate_drawio(xml: str, min_vertices: int = 3, min_edges: int = 2) -> dict:
    """校验 DrawIO mxfile XML。

    检查项：XML 可解析；``mxfile`` → ``diagram`` → ``mxGraphModel`` → ``root`` 结构；
    cell id 存在且唯一；``parent`` 引用存在；edge 的 source/target 存在且为顶点；
    vertex 具备数值 geometry（x/y 数值、width/height > 0）；无 script / 外链 /
    内联事件；最小顶点数与边数。

    Args:
        xml: mxfile XML 字符串。
        min_vertices: 最少顶点数（含标题/容器文本节点）。
        min_edges: 最少连线数。

    Returns:
        ``{"ok": bool, "issues": list[str], "warnings": list[str], "stats": dict}``；
        ``stats`` 为 ``{"diagrams", "cells", "vertices", "edges"}``。
    """
    issues: list[str] = []
    warnings: list[str] = []
    stats = {"diagrams": 0, "cells": 0, "vertices": 0, "edges": 0}

    if not isinstance(xml, str) or not xml.strip():
        return {"ok": False, "issues": ["DrawIO XML 为空或不是字符串"], "warnings": [],
                "stats": stats}

    text = xml.lstrip("\ufeff \t\r\n")
    for pattern, message in _DANGEROUS_RE:
        if pattern.search(text):
            issues.append(f"DrawIO 安全校验失败：{message}")

    try:
        tree = ET.fromstring(text)
    except ET.ParseError as exc:
        issues.append(f"DrawIO XML 解析失败：{exc}")
        return {"ok": False, "issues": issues, "warnings": warnings, "stats": stats}

    if tree.tag != "mxfile":
        issues.append(f"根元素应为 <mxfile>，实际为 <{tree.tag}>")
        return {"ok": False, "issues": issues, "warnings": warnings, "stats": stats}

    diagrams = tree.findall("diagram")
    stats["diagrams"] = len(diagrams)
    if not diagrams:
        issues.append("mxfile 下缺少 <diagram> 页面")
        return {"ok": False, "issues": issues, "warnings": warnings, "stats": stats}

    all_cells: list[tuple[ET.Element, str]] = []
    for di in diagrams:
        page_name = di.get("name") or di.get("id") or f"#{diagrams.index(di) + 1}"
        model = di.find("mxGraphModel")
        if model is None:
            issues.append(f"diagram「{page_name}」缺少 <mxGraphModel>")
            continue
        root = model.find("root")
        if root is None:
            issues.append(f"diagram「{page_name}」的 mxGraphModel 缺少 <root>")
            continue
        cells = root.findall("mxCell")
        if not cells:
            warnings.append(f"diagram「{page_name}」的 root 中没有任何 mxCell")
        for cell in cells:
            all_cells.append((cell, page_name))

    ids: list[str] = []
    for cell, page_name in all_cells:
        cid = _cell_id(cell)
        if not cid:
            issues.append(f"diagram「{page_name}」存在缺少 id 的 mxCell")
            continue
        ids.append(cid)
    seen: set[str] = set()
    dup: list[str] = []
    for cid in ids:
        if cid in seen and cid not in dup:
            dup.append(cid)
        seen.add(cid)
    for cid in dup:
        issues.append(f"cell id 重复：{cid}")
    id_set = set(ids)

    vertices: set[str] = set()
    edge_count = 0
    for cell, page_name in all_cells:
        cid = _cell_id(cell)
        if not cid:
            continue
        is_vertex = cell.get("vertex") == "1"
        is_edge = cell.get("edge") == "1"
        parent = cell.get("parent")
        if cid != "0":
            if parent is None:
                issues.append(f"cell「{cid}」缺少 parent 属性")
            elif parent not in id_set:
                issues.append(f"cell「{cid}」的 parent「{parent}」不存在")
        if is_vertex:
            vertices.add(cid)
            geo = cell.find("mxGeometry")
            if geo is None:
                issues.append(f"vertex「{cid}」缺少 <mxGeometry>")
                continue
            bad = False
            for attr in ("x", "y", "width", "height"):
                raw = geo.get(attr)
                if raw is None:
                    issues.append(f"vertex「{cid}」的 geometry 缺少 {attr}")
                    bad = True
                    continue
                try:
                    val = float(raw)
                except (TypeError, ValueError):
                    issues.append(f"vertex「{cid}」的 geometry.{attr} 不是数字：{raw!r}")
                    bad = True
                    continue
                if attr in ("width", "height") and val <= 0:
                    issues.append(f"vertex「{cid}」的 geometry.{attr} 必须大于 0（当前 {raw}）")
                    bad = True
            if not bad:
                stats["vertices"] += 1
            continue
        if is_edge:
            edge_count += 1
            src, dst = cell.get("source"), cell.get("target")
            if not src or not dst:
                issues.append(f"edge「{cid}」缺少 source 或 target")
                continue
            if src not in id_set:
                issues.append(f"edge「{cid}」的 source「{src}」不存在")
            elif src not in vertices:
                issues.append(f"edge「{cid}」的 source「{src}」不是 vertex")
            if dst not in id_set:
                issues.append(f"edge「{cid}」的 target「{dst}」不存在")
            elif dst not in vertices:
                issues.append(f"edge「{cid}」的 target「{dst}」不是 vertex")

    stats["cells"] = len(all_cells)
    stats["edges"] = edge_count
    # 有 geometry 问题的 vertex 不计入 stats["vertices"]，但数量阈值按实际顶点节点算
    vertex_total = sum(1 for cell, _ in all_cells if cell.get("vertex") == "1")
    if vertex_total < min_vertices:
        issues.append(f"DrawIO 顶点数不足：{vertex_total} 个（至少需要 {min_vertices} 个）")
    if edge_count < min_edges:
        issues.append(f"DrawIO 连线数不足：{edge_count} 条（至少需要 {min_edges} 条）")

    if not dup and not any("缺少 id" in i for i in issues) and len(id_set) == len(ids) + 2:
        # 正常情况：0/1 根节点也在 ids 里；此处仅作占位，不产生输出
        pass

    def _dedupe(items: list[str]) -> list[str]:
        out: list[str] = []
        seen_items: set[str] = set()
        for item in items:
            if item not in seen_items:
                seen_items.add(item)
                out.append(item)
        return out

    issues = _dedupe(issues)
    warnings = _dedupe(warnings)
    return {"ok": not issues, "issues": issues, "warnings": warnings, "stats": stats}


__all__ = ["build_drawio", "validate_drawio"]
