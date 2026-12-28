"""挣值管理（EVM）计算引擎。

输入项目元数据中的预算、计划周期、当前周、完成度与实际成本，输出 PV/EV/AC、
SV/CV/SPI/CPI、EAC/ETC/VAC/TCPI、健康状态、管理解读与纠偏动作。
所有计算保持确定性，A03 提示词与前端挣值页共用同一份结果，避免“两套数字”。
"""

from __future__ import annotations

from typing import Any

from .. import registry


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _round(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _fmt_money(value: float) -> str:
    return f"¥{value:,.2f}"


def compute_evm(project: dict) -> dict:
    """计算 EVM 全套指标。"""
    bac = max(0.0, _num(project.get("budget"), 0.0))
    ac = max(0.0, _num(project.get("actual_cost"), 0.0))
    planned_weeks = max(0.0, _num(project.get("planned_weeks"), 0.0))
    elapsed_weeks = max(0.0, _num(project.get("elapsed_weeks"), 0.0))
    percent = min(100.0, max(0.0, _num(project.get("percent_complete"), 0.0)))

    warnings: list[str] = []
    if planned_weeks <= 0:
        warnings.append("计划周数未设置或为 0，无法计算计划价值 PV，请先完善项目档案。")
    if bac <= 0:
        warnings.append("预算未设置或为 0，无法计算挣值相关比率，请先完善项目档案。")

    if planned_weeks > 0:
        plan_ratio = min(elapsed_weeks / planned_weeks, 1.0)
    else:
        plan_ratio = 0.0
    pct_planned = plan_ratio * 100.0

    pv = bac * plan_ratio
    ev = bac * (percent / 100.0)
    sv = ev - pv
    cv = ev - ac

    spi = (ev / pv) if pv > 0 else 0.0
    cpi = (ev / ac) if ac > 0 else 0.0
    eac = (bac / cpi) if cpi > 0 else 0.0
    etc = max(0.0, eac - ac) if eac > 0 else 0.0
    vac = (bac - eac) if eac > 0 else 0.0
    remaining_budget = bac - ac
    remaining_work = bac - ev
    # 剩余预算 ≤ 0 时 TCPI 分母为 0：无数学定义，返回 None（展示为 N/A），
    # 不能伪装成 0.000 —— 那会让读者误以为剩余工作零成本。
    tcpi: float | None = (remaining_work / remaining_budget) if remaining_budget > 0 else None

    if spi == 0 or cpi == 0:
        health = "unknown"
        health_label = "数据待完善"
        schedule_label = "待评估"
        cost_label = "待评估"
        status_label = "数据不足"
    else:
        if spi < 0.95:
            schedule_label = "滞后"
        elif spi > 1.05:
            schedule_label = "超前"
        else:
            schedule_label = "正常"
        if cpi < 0.95:
            cost_label = "超支"
        elif cpi > 1.05:
            cost_label = "节余"
        else:
            cost_label = "正常"
        if spi < 0.90 or cpi < 0.90:
            health = "risk"
            health_label = "风险"
        elif spi < 0.95 or cpi < 0.95 or spi > 1.10 or cpi > 1.10:
            health = "watch"
            health_label = "关注"
        else:
            health = "good"
            health_label = "健康"
        status_label = f"进度{schedule_label} · 成本{cost_label}"

    insights: list[str] = []
    actions: list[str] = []
    if health == "unknown":
        insights.append("当前预算或计划数据不完整，EVM 仅作占位；请先补全预算、计划周数、当前周与实际成本。")
        actions.append("回到项目档案，补全 EVM 输入字段后重新生成 A03 与 A11 提示词。")
    else:
        if spi < 0.95:
            gap_pct = pct_planned - percent
            insights.append(
                f"进度落后于计划：SPI = {spi:.3f}（< 0.95），当前应完成约 {pct_planned:.1f}%，实际完成 {percent:.1f}%，"
                f"缺口约 {max(gap_pct, 0.0):.1f} 个百分点；SV 为 {_fmt_money(sv)}。"
            )
        elif spi > 1.05:
            insights.append(
                f"进度超前于计划：SPI = {spi:.3f}（> 1.05），实际完成 {percent:.1f}% 高于计划口径 {pct_planned:.1f}%；"
                "需确认是否存在“提前报完成”或质量被牺牲的情况。"
            )
        else:
            insights.append(f"进度基本符合计划：SPI = {spi:.3f} 落在 0.95–1.05 区间，当前计划完成 {pct_planned:.1f}%，实际 {percent:.1f}%。")

        if cpi < 0.95:
            insights.append(
                f"成本超支：CPI = {cpi:.3f}（< 0.95），每投入 1 元仅挣得约 {cpi:.2f} 元价值；"
                f"AC 为 {_fmt_money(ac)}，EV 为 {_fmt_money(ev)}，CV 为 {_fmt_money(cv)}。"
            )
        elif cpi > 1.05:
            insights.append(
                f"成本节余：CPI = {cpi:.3f}（> 1.05），AC 为 {_fmt_money(ac)} 低于 EV {_fmt_money(ev)}；"
                "需核对是否漏记成本或存在未结算资源。"
            )
        else:
            insights.append(f"成本基本受控：CPI = {cpi:.3f} 落在 0.95–1.05 区间，CV 为 {_fmt_money(cv)}。")

        if eac > 0:
            if vac < 0:
                insights.append(
                    f"按当前成本效率外推，完工估算 EAC ≈ {_fmt_money(eac)}，比预算 BAC {_fmt_money(bac)} 超出 "
                    f"{_fmt_money(abs(vac))}（VAC）；剩余工作还需投入约 {_fmt_money(etc)}。"
                )
            else:
                insights.append(
                    f"按当前成本效率外推，完工估算 EAC ≈ {_fmt_money(eac)}，预计可控制在 BAC {_fmt_money(bac)} 内，"
                    f"VAC 为 {_fmt_money(vac)}。"
                )
        if tcpi is None:
            insights.append(
                f"实际成本 AC（{_fmt_money(ac)}）已达到或超过预算 BAC（{_fmt_money(bac)}），剩余预算 ≤ 0，"
                "TCPI 无定义（N/A）；按原预算完工已不可行，应提交追加预算或范围变更，再用新基线重算。"
            )
        elif tcpi > 1.0:
            insights.append(
                f"剩余工作要按原预算完工，需要达到 TCPI = {tcpi:.2f} 的成本效率（> 1.0 表示比已发生效率更苛刻），"
                "若不纠偏，超支大概率扩大。"
            )
        elif tcpi > 0:
            insights.append(f"剩余工作可按 TCPI = {tcpi:.2f} 的成本效率推进；当前预算尚有余量，但仍需按周复核。")

        # 纠偏动作：按状态组合给出可执行建议
        if spi < 0.95 and cpi < 0.95:
            actions.extend([
                "立即做范围止损：冻结非核心功能（如后台报表/个性化），把资源压回主流程与答辩必演路径。",
                "重排关键路径：把剩余工作拆成 1 周粒度，识别可并行项，必要时用“够用即可”的实现替代完美方案。",
                "建立每周 EVM 复核：以实际完成百分比而非工时投入计 EV，避免“忙但没交付”。",
                "把偏差写进变更单：若需要追加预算或延后里程碑，走 A12 变更流程并同步更新 A03/A11 提示词。",
            ])
        elif spi < 0.95:
            actions.extend([
                "重排剩余里程碑：按剩余周数倒排关键路径，砍掉或后移非关键功能。",
                "增加每周可交付增量：每周末必须有可演示、可验收的产物计入 EV。",
            ])
        elif cpi < 0.95:
            actions.extend([
                "核对成本台账：区分一次性投入与持续成本，优先削减持续成本项。",
                "对剩余工作做“做/买/复用”取舍，避免继续用高成本方式补齐低价值功能。",
                "若预算无法追加，提交范围变更并同步更新基线。",
            ])
        else:
            actions.extend([
                "保持当前节奏，每周复核 SPI/CPI，重点防止范围蔓延。",
                "把盈余预算留作风险缓冲，不提前消耗。",
            ])
        if eac > bac:
            actions.append("若 EAC 明显高于 BAC，优先提交变更单或申请追加预算，避免无授权超支。")

    alerts: list[dict] = []
    if health in ("risk", "watch", "unknown"):
        alerts.append({
            "level": "high" if health == "risk" else ("medium" if health == "watch" else "medium"),
            "title": "EVM 体检提示",
            "text": status_label,
        })
    if eac > bac and health != "unknown":
        alerts.append({
            "level": "high",
            "title": "完工估算超出预算",
            "text": f"EAC {_fmt_money(eac)} > BAC {_fmt_money(bac)}，VAC {_fmt_money(vac)}。",
        })
    if tcpi is not None and tcpi > 1.0:
        alerts.append({
            "level": "high" if tcpi > 1.1 else "medium",
            "title": "剩余效率要求偏高",
            "text": f"TCPI = {tcpi:.2f}，需要明显高于当前 CPI 的效率才能按原预算完工。",
        })
    if tcpi is None and health != "unknown":
        alerts.append({
            "level": "high",
            "title": "预算已用尽",
            "text": f"AC {_fmt_money(ac)} ≥ BAC {_fmt_money(bac)}，剩余预算 ≤ 0；TCPI 无定义（N/A），需追加预算或缩减范围。",
        })

    formulas = [
        {"name": "PV", "formula": "PV = BAC × min(当前周 / 计划周数, 1)", "value": _round(pv)},
        {"name": "EV", "formula": "EV = BAC × 完成度%", "value": _round(ev)},
        {"name": "AC", "formula": "AC = 实际成本", "value": _round(ac)},
        {"name": "SV", "formula": "SV = EV − PV", "value": _round(sv)},
        {"name": "CV", "formula": "CV = EV − AC", "value": _round(cv)},
        {"name": "SPI", "formula": "SPI = EV / PV", "value": _round(spi, 3)},
        {"name": "CPI", "formula": "CPI = EV / AC", "value": _round(cpi, 3)},
        {"name": "EAC", "formula": "EAC = BAC / CPI", "value": _round(eac)},
        {"name": "ETC", "formula": "ETC = EAC − AC", "value": _round(etc)},
        {"name": "VAC", "formula": "VAC = BAC − EAC", "value": _round(vac)},
        {"name": "TCPI", "formula": "TCPI = (BAC − EV) / (BAC − AC)", "value": _round(tcpi, 3)},
    ]

    return {
        "valid": health != "unknown",
        "inputs": {
            "bac": _round(bac),
            "planned_weeks": _round(planned_weeks),
            "elapsed_weeks": _round(elapsed_weeks),
            "percent_complete": _round(percent),
            "actual_cost": _round(ac),
        },
        "bac": _round(bac),
        "pv": _round(pv),
        "ev": _round(ev),
        "ac": _round(ac),
        "sv": _round(sv),
        "cv": _round(cv),
        "spi": _round(spi, 3),
        "cpi": _round(cpi, 3),
        "eac": _round(eac),
        "etc": _round(etc),
        "vac": _round(vac),
        "tcpi": _round(tcpi, 3),
        "tcpi_text": "N/A（剩余预算 ≤ 0，无定义）" if tcpi is None else f"{tcpi:.3f}",
        "tcpi_unavailable": tcpi is None,
        "percent_planned": _round(pct_planned),
        "percent_complete": _round(percent),
        "schedule_status": schedule_label,
        "cost_status": cost_label,
        "status_label": status_label,
        "health": health,
        "health_label": health_label,
        "insights": insights,
        "actions": actions,
        "alerts": alerts,
        "formulas": formulas,
        "warnings": warnings,
        "as_of": f"第 {elapsed_weeks:g} / {planned_weeks:g} 周",
    }


def evm_brief(evm: dict) -> dict:
    """给提示词与列表卡片用的精简 EVM 摘要。"""
    return {
        "bac": evm["bac"],
        "pv": evm["pv"],
        "ev": evm["ev"],
        "ac": evm["ac"],
        "sv": evm["sv"],
        "cv": evm["cv"],
        "spi": evm["spi"],
        "cpi": evm["cpi"],
        "eac": evm["eac"],
        "etc": evm["etc"],
        "vac": evm["vac"],
        "tcpi": evm["tcpi"],
        "tcpi_text": evm.get("tcpi_text", "N/A（剩余预算 ≤ 0，无定义）" if evm["tcpi"] is None else f"{evm['tcpi']:.3f}"),
        "percent_planned": evm["percent_planned"],
        "percent_complete": evm["percent_complete"],
        "status_label": evm["status_label"],
        "health": evm["health"],
        "health_label": evm["health_label"],
        "as_of": evm["as_of"],
    }


def evm_bullets(evm: dict) -> list[str]:
    """给 A03 / A11 等提示词嵌入的确定性数字要点（防止模型改数）。"""
    if not evm.get("valid"):
        return ["EVM 数据不完整：预算或计划周数缺失，以下数字不可用；请先补全档案。"]
    tcpi = evm.get("tcpi")
    tcpi_text = "N/A（剩余预算 ≤ 0，无定义）" if tcpi is None else f"{tcpi:.3f}"
    return [
        f"BAC（预算）= {_fmt_money(evm['bac'])}；计划周期 {evm['inputs']['planned_weeks']:g} 周，当前第 {evm['inputs']['elapsed_weeks']:g} 周；完成度 {evm['percent_complete']:g}%。",
        f"PV = {_fmt_money(evm['pv'])}；EV = {_fmt_money(evm['ev'])}；AC = {_fmt_money(evm['ac'])}。",
        f"SV = {_fmt_money(evm['sv'])}；CV = {_fmt_money(evm['cv'])}；SPI = {evm['spi']:.3f}；CPI = {evm['cpi']:.3f}。",
        f"EAC ≈ {_fmt_money(evm['eac'])}；ETC ≈ {_fmt_money(evm['etc'])}；VAC = {_fmt_money(evm['vac'])}；TCPI = {tcpi_text}。",
        f"健康状态：{evm['status_label']}（{evm['health_label']}）。",
    ]


def evm_text_block(evm: dict) -> str:
    return "\n".join(f"- {line}" for line in evm_bullets(evm))


def summary_for_prompt(project: dict) -> str:
    """项目上下文里的一行 EVM 摘要（仅当 Agent 读取预算字段时使用）。"""
    evm = compute_evm(project)
    if not evm["valid"]:
        return "EVM 数据待完善（预算/计划周数缺失）"
    return (
        f"BAC {_fmt_money(evm['bac'])}｜PV {_fmt_money(evm['pv'])}｜EV {_fmt_money(evm['ev'])}｜AC {_fmt_money(evm['ac'])}｜"
        f"SPI {evm['spi']:.3f}｜CPI {evm['cpi']:.3f}｜{evm['status_label']}"
    )


def ensure_defaults(project: dict) -> dict:
    """给缺失字段补默认值，供 EVM 计算兜底。"""
    data = dict(project)
    data.setdefault("budget", 0)
    data.setdefault("actual_cost", 0)
    data.setdefault("planned_weeks", 0)
    data.setdefault("elapsed_weeks", 0)
    data.setdefault("percent_complete", 0)
    return data
