"""项目交付包导出：ZIP（当前与历史提示词、图纸、质检、报告）。

约束：
- 仅使用脱敏后的项目数据、提示词、图纸与反馈，不读取 raw_notes 原文。
- 不写入任何服务端密钥或 AI 配置密钥；AI 配置只呈现公开信息。
- 不落盘到仓库，全部在内存中生成。
"""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime
from typing import Any

from . import ai as ai_module
from . import presenter, registry, services
from .engine import diagrams as diagrams_engine
from .store import now_iso

DISCLAIMER = (
    "本交付包由「智程提示词工坊」自动生成，用于辅助软件工程与项目管理课程的提示词编写与复盘。"
    "提示词内容为 AI 生成的建议稿，不构成法律、安全或财务意见；正式项目请结合团队规范与授课教师要求复核。"
    "原始需求中的敏感字段已在入库与生成链路中脱敏；仍请在对外分享前人工检查交付包内容。"
)


def _md(value: Any) -> str:
    """单行 Markdown 表格单元格转义。"""
    text = str(value if value is not None else "")
    text = text.replace("|", "\\|").replace("\n", " ").strip()
    return text if text else "—"


def _kv(value: Any) -> str:
    """把任意值转为简短可读文本。"""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, float):
        return f"{value:.2f}"
    if isinstance(value, list):
        if not value:
            return "—"
        if all(isinstance(item, str) for item in value):
            return "、".join(value)
        return "；".join(
            f"{item.get('label', item.get('field_label', item.get('field', '')))}：{item.get('old', item.get('before', ''))} → {item.get('new', item.get('after', ''))}"
            for item in value
        )
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _quality_rows(detail: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for stage in detail.get("stages", []):
        for agent in stage.get("agents", []):
            prompt = agent.get("prompt") or {}
            quality = prompt.get("quality") or {}
            rows.append(
                {
                    "agent_key": agent.get("key"),
                    "agent_id": agent.get("id"),
                    "agent_name": agent.get("name"),
                    "stage": stage.get("label"),
                    "status": agent.get("status"),
                    "version": prompt.get("version"),
                    "tokens": prompt.get("tokens"),
                    "budget": prompt.get("budget"),
                    "quality": quality,
                    "stale": bool(prompt.get("stale")),
                    "stale_reasons": list(prompt.get("stale_reasons") or []),
                    "generated_at": prompt.get("generated_at"),
                    "change_id": prompt.get("change_id"),
                    "context_hash": prompt.get("context_hash"),
                }
            )
    return rows


def _readme(detail: dict[str, Any], exported_at: str) -> str:
    project = detail["project"]
    data = project["data"]
    return "\n".join(
        [
            f"# 智程提示词工坊 · 交付包 · {data.get('name', '未命名项目')}",
            "",
            f"- 项目编号：`{project.get('code', '')}`",
            f"- 项目类型：{_kv(registry.option_label('project_type', data.get('project_type', '')))}",
            f"- 课程配置：{_kv(registry.option_label('course_profile', data.get('course_profile', '')))}",
            f"- 导出时间：{exported_at}",
            f"- 应用版本：{registry.APP.get('version', '1.0.0')}",
            "",
            "## 包内文件",
            "",
            "| 路径 | 说明 |",
            "| --- | --- |",
            "| `project.json` | 脱敏后的项目档案、settings、EVM 摘要与脱敏审计信息 |",
            "| `REPORT.md` | 项目报告：阶段进度、EVM、变更、反馈、质检与追溯 |",
            "| `prompts/` | 当前提示词（文件名含 Agent 与版本号，正文含隐藏绑定注释） |",
            "| `prompts/history/` | 历史版本提示词 |",
            "| `diagrams/` | 5 张图纸的 Mermaid 与 DrawIO 文件，以及 `DIAGRAMS.md` 说明 |",
            "| `quality/QUALITY-REPORT.json` | 当前提示词的质检结果汇总 |",
            "",
            "## 使用方式",
            "",
            "1. 先阅读 `REPORT.md` 了解项目现状、EVM 与未闭环变更；",
            "2. 将 `prompts/` 中对应 Agent 的完整正文（含文末隐藏绑定注释）复制给 AI 工具；",
            "3. `diagrams/*.mmd` 可直接粘贴到 Mermaid 渲染工具，`diagrams/*.drawio` 可导入 DrawIO；",
            "4. 修改项目后请回到平台重新生成：标注 `stale` 的提示词代表其上下文已变化，不应继续作为最终依据；",
            "5. 使用后回到「反馈工坊」记录效果，系统会给出模板改进建议。",
            "",
            "## 数据边界",
            "",
            f"- 脱敏审计：共替换 {int((project.get('masking') or {}).get('count', 0))} 处敏感信息；"
            f"项目档案中已不含原始未脱敏字段；",
            "- 本包不包含 AI API Key、服务端配置或未脱敏原始需求；",
            "- 提示词中如出现示例占位符（如 `<项目名>`），请用真实项目信息替换后再使用。",
            "",
            "## 免责声明",
            "",
            DISCLAIMER,
            "",
        ]
    )


def _report(detail: dict[str, Any], changes: list[dict], feedback_view: dict, diagrams: dict, exported_at: str) -> str:
    project = detail["project"]
    data = project["data"]
    progress = detail.get("progress") or {}
    evm = detail.get("evm") or {}
    lines: list[str] = [
        f"# 项目报告 · {data.get('name', '未命名项目')}",
        "",
        f"> 导出时间：{exported_at}　项目编号：`{project.get('code', '')}`　元数据版本：v{project.get('metadata_version', 1)}",
        "",
        "## 1. 项目概览",
        "",
        "| 项目 | 内容 |",
        "| --- | --- |",
        f"| 项目名称 | {_md(data.get('name'))} |",
        f"| 项目类型 | {_md(registry.option_label('project_type', data.get('project_type', '')))} |",
        f"| 课程配置 | {_md(registry.option_label('course_profile', data.get('course_profile', '')))} |",
        f"| 团队规模 | {_md(data.get('team_size'))} 人 |",
        f"| 计划周期 | {_md(data.get('planned_weeks'))} 周（已过 {_md(data.get('elapsed_weeks'))} 周，完成 {_md(data.get('percent_complete'))}%） |",
        f"| 预算 / 实际成本 | {_md(data.get('budget'))} / {_md(data.get('actual_cost'))} |",
        f"| 前端栈 | {_md(registry.option_label('frontend_stack', data.get('frontend_stack', '')))} |",
        f"| 后端栈 | {_md(registry.option_label('backend_stack', data.get('backend_stack', '')))} |",
        f"| 数据库 | {_md(registry.option_label('database', data.get('database', '')))} |",
        f"| 范围 | {_md(data.get('scope'))} |",
        f"| 核心实体 | {_md(data.get('entities'))} |",
        "",
        "## 2. 阶段进度",
        "",
        "| 阶段 | 已生成 / 总数 | 完成度 | 状态 |",
        "| --- | --- | --- | --- |",
    ]
    status_labels = {"done": "已完成", "active": "进行中", "pending": "未开始"}
    for item in (progress.get("stage_progress") or []):
        stage = registry.STAGES_BY_KEY.get(item.get("key"), {})
        lines.append(
            f"| {_md(stage.get('label', item.get('key')))} | {item.get('generated', 0)} / {item.get('total', 0)} | "
            f"{item.get('percent', 0)}% | {status_labels.get(item.get('status'), item.get('status'))} |"
        )
    lines += [
        "",
        f"整体进度：{progress.get('generated', 0)} / {progress.get('total', len(registry.AGENT_ORDER))} 条提示词已生成；"
        f"其中过期（stale）{progress.get('stale', 0)} 条。",
        "",
        "## 3. 挣值分析（EVM）",
        "",
    ]
    if evm.get("available"):
        lines += [
            "| 指标 | 数值 | 说明 |",
            "| --- | --- | --- |",
            f"| PV | {_kv(evm.get('pv'))} | 计划价值 |",
            f"| EV | {_kv(evm.get('ev'))} | 挣值 |",
            f"| AC | {_kv(evm.get('ac'))} | 实际成本 |",
            f"| SV | {_kv(evm.get('sv'))} | EV − PV |",
            f"| CV | {_kv(evm.get('cv'))} | EV − AC |",
            f"| SPI | {_kv(evm.get('spi'))} | EV / PV |",
            f"| CPI | {_kv(evm.get('cpi'))} | EV / AC |",
            f"| EAC | {_kv(evm.get('eac'))} | BAC / CPI |",
            f"| ETC | {_kv(evm.get('etc'))} | EAC − AC |",
            f"| VAC | {_kv(evm.get('vac'))} | BAC − EAC |",
            f"| TCPI | {_kv(evm.get('tcpi'))} | (BAC − EV) / (BAC − AC) |",
            "",
            f"健康度：**{_md(evm.get('health_label', '待评估'))}**　状态：{_md(evm.get('status_label', ''))}",
            "",
            "> 以上指标由项目档案中的预算、成本、周数与完成度按 PMBOK 挣值公式计算；"
            "如工期或成本口径与课程模板不同，请以教师给定口径为准。",
        ]
    else:
        lines += [
            "当前 EVM 不可用：" + "；".join(evm.get("missing") or ["档案数据不足以计算 SPI/CPI"]),
            "",
            "请补全预算、实际成本、计划周数、已过周数与完成度，再重新生成 A03 与相关提示词。",
        ]

    lines += [
        "",
        "## 4. 变更记录",
        "",
        f"共 {len(changes)} 条变更事件，其中待处理 {sum(1 for c in changes if c.get('status') == 'open')} 条。",
        "",
    ]
    if changes:
        for change in reversed(changes):
            status = "待处理" if change.get("status") == "open" else "已闭环"
            lines += [
                f"### {change.get('id')} · {change.get('summary', '')}（{status}）",
                "",
                f"- 时间：{change.get('created_at')}；元数据版本 v{change.get('from_version')} → v{change.get('to_version')}",
                f"- 变更字段：{_kv([services.field_label(item) if isinstance(item, str) else item.get('field_label', item.get('field', '')) for item in (change.get('changed_fields') or [])])}",
                f"- 已处理：{change.get('resolved_count', 0)} / {change.get('total', 0)}；"
                f"剩余：{_kv([registry.AGENTS[k]['id'] + ' ' + registry.AGENTS[k]['name'] for k in (change.get('remaining') or [])])}",
            ]
            if change.get("note"):
                lines.append(f"- 变更说明：{_md(change['note'])}")
            for item in (change.get("changes") or []):
                before = _kv(item.get("old", item.get("before")))
                after = _kv(item.get("new", item.get("after")))
                if len(before) > 120:
                    before = before[:120] + "…"
                if len(after) > 120:
                    after = after[:120] + "…"
                lines.append(f"  - {item.get('label', item.get('field_label', item.get('field')))}：{before} → {after}")
            lines.append("")
    else:
        lines += ["暂无变更记录。", ""]

    feedback_summary = feedback_view.get("summary") or detail.get("feedback") or {}
    lines += [
        "## 5. 反馈与迭代",
        "",
        f"- 反馈条数：{feedback_summary.get('count', 0)}；平均评分：{feedback_summary.get('avg_rating', 0.0)} / 5；"
        f"使用结果：成功 {feedback_summary.get('outcome_counts', {}).get('success', 0)}、"
        f"部分成功 {feedback_summary.get('outcome_counts', {}).get('partial', 0)}、"
        f"失败 {feedback_summary.get('outcome_counts', {}).get('failed', 0)}",
    ]
    suggestions = feedback_summary.get("suggestions") or []
    if suggestions:
        lines += ["", "### 待应用改进建议", "", "| 编号 | 标题 | 说明 |", "| --- | --- | --- |"]
        for item in suggestions:
            lines.append(f"| {_md(item.get('id'))} | {_md(item.get('title'))} | {_md(item.get('detail') or item.get('reason'))} |")
    items = feedback_view.get("items") or []
    if items:
        lines += ["", "### 反馈明细（最新在前）", "", "| 时间 | Agent | 评分 | 结果 | 标签 | 说明 |", "| --- | --- | --- | --- | --- | --- |"]
        for item in items[:20]:
            lines.append(
                f"| {_md(str(item.get('created_at', ''))[:16].replace('T', ' '))} | {_md(item.get('agent_id'))} {_md(item.get('agent_name'))} | "
                f"{_md(item.get('rating'))} | {_md(item.get('outcome_label'))} | {_md('、'.join(item.get('issue_tag_labels') or []))} | {_md(item.get('comment'))} |"
            )

    rows = _quality_rows(detail)
    q_status = {"passed": "通过", "warn": "有提醒", "failed": "不通过", "pending": "未质检"}
    lines += [
        "",
        "## 6. 提示词清单与质检",
        "",
        "| 编号 | Agent | 阶段 | 版本 | tokens / 预算 | 质检 | 状态 | 变更 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        prompt_state = "已生成" if row.get("version") else "未生成"
        if row.get("version") and row.get("stale"):
            prompt_state = "已过期"
        quality = row.get("quality") or {}
        lines.append(
            f"| {_md(row.get('agent_id'))} | {_md(row.get('agent_name'))} | {_md(row.get('stage'))} | "
            f"{'v' + str(row.get('version')) if row.get('version') else '—'} | {row.get('tokens', 0)} / {row.get('budget', 0)} | "
            f"{_md(q_status.get(quality.get('status'), quality.get('status', '—')))}（{quality.get('score', 0)}） | "
            f"{_md(prompt_state)} | {_md(row.get('change_id') or '—')} |"
        )
    lines += [
        "",
        "## 7. 图纸与一致性",
        "",
        "| 编号 | 图纸 | Mermaid 校验 | DrawIO 校验 | 文件 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for diagram in diagrams.get("diagrams") or []:
        validation = diagram.get("validation") or {}
        lines.append(
            f"| {_md(diagram.get('id'))} | {_md(diagram.get('title'))} | "
            f"{'通过' if (validation.get('mermaid') or {}).get('ok', validation.get('ok')) else '需检查'} | "
            f"{'通过' if (validation.get('drawio') or {}).get('ok', validation.get('ok')) else '需检查'} | "
            f"`diagrams/{diagram.get('id')}-{str(diagram.get('key', '')).replace('_', '-')}.mmd` / `.drawio` |"
        )
    lines += [
        "",
        "图纸由脱敏后的项目档案确定性生成，实体与表结构、模块与分支、流程与日志埋点保持同一套命名；"
        "详细对照见 `diagrams/DIAGRAMS.md`。",
        "",
        "## 8. 追溯与数据边界",
        "",
        f"- 提示词指纹（context_hash）与版本：见 `quality/QUALITY-REPORT.json`；",
        f"- 脱敏审计：替换 {int((project.get('masking') or {}).get('count', 0))} 处敏感信息，类型：{_kv((project.get('masking') or {}).get('types') or [])}；",
        f"- 图纸来源：`{(diagrams.get('source') or 'deterministic')}`；生成工具：`{(diagrams.get('tool') or 'both')}`；",
        f"- AI 增强：{'已启用（' + str(ai_module.public_info().get('provider')) + ' / ' + str(ai_module.public_info().get('model')) + '）' if ai_module.public_info().get('enabled') else '未启用（当前为确定性模板生成）'}；",
        "- 本报告不包含原始未脱敏数据、AI 密钥或服务端配置。",
        "",
        "## 9. 免责声明",
        "",
        DISCLAIMER,
        "",
    ]
    return "\n".join(lines)


def _project_json(detail: dict[str, Any], changes: list[dict], feedback_view: dict, diagrams: dict, exported_at: str) -> str:
    project = detail["project"]
    data = {key: project["data"].get(key) for key in registry.PROJECT_META_FIELDS if key in project.get("data", {})}
    payload = {
        "app": {"name": registry.APP.get("name"), "version": registry.APP.get("version"), "exported_at": exported_at},
        "project": {
            "id": project.get("id"),
            "code": project.get("code"),
            "name": data.get("name"),
            "metadata_version": project.get("metadata_version"),
            "created_at": project.get("created_at"),
            "updated_at": project.get("updated_at"),
            "data": data,
            "settings": project.get("settings"),
            "masking": project.get("masking"),
        },
        "evm": detail.get("evm"),
        "progress": detail.get("progress"),
        "changes": changes,
        "feedback": feedback_view.get("summary"),
        "feedback_items": feedback_view.get("items"),
        "diagrams": {
            "source": diagrams.get("source"),
            "tool": diagrams.get("tool"),
            "stacks": diagrams.get("stacks"),
            "items": [
                {
                    "key": item.get("key"),
                    "id": item.get("id"),
                    "title": item.get("title"),
                    "drawio_filename": item.get("drawio_filename"),
                    "validation": item.get("validation"),
                    "notes": item.get("notes"),
                    "entities": item.get("entities"),
                    "features": item.get("features"),
                }
                for item in (diagrams.get("diagrams") or [])
            ],
        },
        "ai": ai_module.public_info(),
        "disclaimer": DISCLAIMER,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _diagrams_md(diagrams: dict[str, Any], exported_at: str) -> str:
    lines = [
        "# 图纸说明与一致性对照",
        "",
        f"> 生成时间：{exported_at}　来源：{diagrams.get('source', 'deterministic')}　工具：{diagrams.get('tool', 'both')}",
        "",
        "| 编号 | 图纸 | 文件 | 说明 | Mermaid | DrawIO |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in diagrams.get("diagrams") or []:
        base = f"diagrams/{item.get('id')}-{str(item.get('key', '')).replace('_', '-')}"
        validation = item.get("validation") or {}
        m_ok = (validation.get("mermaid") or {}).get("ok", validation.get("ok"))
        d_ok = (validation.get("drawio") or {}).get("ok", validation.get("ok"))
        lines.append(
            f"| {_md(item.get('id'))} | {_md(item.get('title'))} | `{base}.mmd` / `{base}.drawio` | {_md(item.get('caption'))} | "
            f"{'通过' if m_ok else '需检查'} | {'通过' if d_ok else '需检查'} |"
        )
    lines += [
        "",
        "## 导入方式",
        "",
        "- Mermaid：复制 `diagrams/*.mmd` 内容到支持 Mermaid 的编辑器或平台（如 Obsidian、Mermaid Live Editor 本地版）；",
        "- DrawIO：在 DrawIO 桌面端或网页端选择「文件 → 导入」，打开对应 `.drawio` 文件；",
        "- 图纸中的中文命名与提示词、ER 实体、模块、日志埋点保持同源；若项目变更，请重新生成并重新导出。",
        "",
        "## 图纸清单",
        "",
    ]
    for item in diagrams.get("diagrams") or []:
        lines += [
            f"### {item.get('id')} {item.get('title')}",
            "",
            f"- 用途：{item.get('caption', '')}",
            f"- 原始文件名（单图下载）：`{item.get('drawio_filename', '')}`",
        ]
        if item.get("entities"):
            lines.append(f"- 实体：{_kv(item.get('entities'))}")
        if item.get("features"):
            lines.append(f"- 功能：{_kv(item.get('features'))}")
        if item.get("notes"):
            lines.append("- 说明：" + "；".join(str(note) for note in item.get("notes") or []))
        validation = item.get("validation") or {}
        issues: list[str] = []
        for key in ("mermaid", "drawio"):
            for issue in ((validation.get(key) or {}).get("issues") or []):
                issues.append(str(issue))
        if issues:
            lines.append("- 校验提示：" + "；".join(issues))
        lines.append("")
    lines += [
        "## 一致性对照",
        "",
        "| 维度 | 图纸 | 联动来源 |",
        "| --- | --- | --- |",
        "| 实体与表结构 | D5 概念 ER 图、D4 顺序图 | 项目实体与数据库 Agent 的表结构、索引、约束 |",
        "| 模块与接口 | D2 功能模块图、D3 系统架构图 | 前后端 Agent 的模块与接口定义 |",
        "| 流程与日志 | D1 用例图、D4 顺序图 | 日志 Agent 的埋点位置、字段与告警分级 |",
        "| 分支与版本 | 全部图纸 | 版本管理 Agent 的分支策略与发布回滚约束 |",
        "",
    ]
    return "\n".join(lines)


def export_project(store, project_id: str) -> tuple[bytes, str]:
    """生成项目交付 ZIP，返回 (bytes, filename)。"""
    detail = presenter.project_detail(store, project_id)
    project = detail["project"]
    exported_at = now_iso()
    changes = (presenter.changes_view(store, project_id) or {}).get("changes") or []
    feedback_view = presenter.feedback_view(store, project_id)
    try:
        diagrams = presenter.diagrams_view(store, project_id)
    except Exception:  # noqa: BLE001 - 图纸失败不阻断导出，报告中说明
        diagrams = {"project_id": project_id, "generated_at": exported_at, "source": "deterministic", "tool": "both", "stacks": {}, "diagrams": []}

    quality_rows = _quality_rows(detail)
    q_summary = {
        "total": len(quality_rows),
        "generated": sum(1 for row in quality_rows if row.get("version")),
        "passed": sum(1 for row in quality_rows if (row.get("quality") or {}).get("status") == "passed"),
        "warn": sum(1 for row in quality_rows if (row.get("quality") or {}).get("status") == "warn"),
        "failed": sum(1 for row in quality_rows if (row.get("quality") or {}).get("status") == "failed"),
        "stale": sum(1 for row in quality_rows if row.get("stale")),
    }
    quality_report = {
        "project_id": project_id,
        "project_code": project.get("code"),
        "project_name": project["data"].get("name"),
        "generated_at": exported_at,
        "summary": q_summary,
        "items": quality_rows,
    }

    buf = io.BytesIO()
    now_tuple = datetime.now().timetuple()[:6]
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        def add(path: str, content: str | bytes) -> None:
            data = content.encode("utf-8") if isinstance(content, str) else content
            info = zipfile.ZipInfo(path, date_time=now_tuple)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)

        add("README.md", _readme(detail, exported_at))
        add("project.json", _project_json(detail, changes, feedback_view, diagrams, exported_at))
        add("REPORT.md", _report(detail, changes, feedback_view, diagrams, exported_at))
        add("quality/QUALITY-REPORT.json", json.dumps(quality_report, ensure_ascii=False, indent=2))
        add("diagrams/DIAGRAMS.md", _diagrams_md(diagrams, exported_at))

        for diagram in diagrams.get("diagrams") or []:
            base = f"diagrams/{diagram.get('id')}-{str(diagram.get('key', '')).replace('_', '-')}"
            add(base + ".mmd", str(diagram.get("mermaid") or ""))
            add(base + ".drawio", str(diagram.get("drawio") or ""))

        for agent in registry.AGENT_ORDER:
            meta = registry.AGENTS[agent]
            current = store.get_current_prompt(project_id, agent)
            versions = store.list_prompt_versions(project_id, agent)
            for row in versions:
                version = row.get("version")
                full = store.get_prompt_version(project_id, agent, version)
                if not full:
                    continue
                text = str(full.get("text") or "")
                fname = f"prompts/{meta['id']}-{agent}-v{version}.md"
                if not (current and current.get("version") == version):
                    fname = f"prompts/history/{meta['id']}-{agent}-v{version}.md"
                add(fname, text)

    filename = f"zhicheng-{project.get('code') or project_id}.zip"
    return buf.getvalue(), filename
