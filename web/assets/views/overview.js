/**
 * views/overview.js — 项目工作台：hero、下一步、五阶段刻度、指标、Agent 总览、EVM/变更/反馈摘要。
 */
import { api } from '../api.js';
import { store } from '../store.js';
import { icon, glyphSeal, stageStamp } from '../icons.js';
import { esc, fmtDateTime, fmtRelative, fmtNumber, stars } from '../ui.js';
import {
  splitTitle, resolveNextAction, nextActionIcon, stageStats, agentStatusMeta,
  qualitySummary, healthMeta, currentStage, stageEnglish, fmtMoney, fmtRatio,
  fmtSignedMoney, fmtTokens, noProjectState,
} from '../view-utils.js';

export async function load(ctx) {
  const id = store.currentId;
  if (!id) return { diagrams: null };
  const diagrams = await api.getDiagrams(id).catch(() => null);
  return { diagrams };
}

function renderHero(ctx, detail) {
  const { project } = detail;
  const data = project.data || {};
  const { main, sub } = splitTitle(data.name);
  const stage = currentStage(detail);
  const meta = store.meta;
  const opt = (key, value) => meta?.options?.[key]?.find((o) => o.value === value)?.label || value || '';
  const stack = [opt('frontend_stacks', data.frontend_stack), opt('backend_stacks', data.backend_stack)]
    .filter(Boolean).join(' + ');
  const subtitleBits = [
    project.code,
    opt('project_types', data.project_type),
    opt('course_profiles', data.course_profile),
    stack,
  ].filter(Boolean);
  const prog = detail.progress || {};
  return `<section class="hero reveal">
    <div class="hero__main">
      <div class="hero__eyebrow">
        <span class="kicker">PROJECT WORKBENCH</span>
        <span class="rule rule--short"></span>
        <span class="kicker kicker--muted">项目工作台</span>
      </div>
      <h1 class="hero__title">
        <span class="hero__title-main">${esc(main)}</span>
        ${sub ? `<span class="hero__title-sub">${esc(sub)}</span>` : ''}
      </h1>
      <p class="hero__sub">${subtitleBits.map((b) => `<span>${esc(b)}</span>`).join('<span class="dot">·</span>')}</p>
      <p class="hero__lede">${esc(data.description || '')}</p>
      <div class="hero__meta">
        <span class="meta-line">${icon('clock', 13)} 最近更新 ${esc(fmtRelative(project.updated_at))}</span>
        <span class="meta-line">${icon('shield', 13)} 脱敏记录 ${fmtNumber(project.masking?.count ?? 0)} 条</span>
        <span class="meta-line">${icon('archive', 13)} 档案版本 v${project.metadata_version ?? 1}</span>
        ${detail.from_doc?.filename ? `<span class="meta-line meta-line--doc">${icon('file', 13)} 来源：《${esc(detail.from_doc.filename)}》</span>` : ''}
      </div>
      <div class="hero__actions">
        <button type="button" class="btn btn--primary" data-action="hero-continue">${icon('spark', 16)}<span>${prog.generated === 0 ? '去流水线开始生成' : '继续推进流水线'}</span></button>
        <button type="button" class="btn btn--ghost" data-action="export-zip">${icon('download', 16)}<span>导出项目包</span></button>
        <button type="button" class="btn btn--quiet" data-action="new-project">${icon('plus', 16)}<span>新建项目</span></button>
      </div>
    </div>
    <div class="hero__stamp" aria-hidden="true">
      <div class="hero__stamp-ring">
        ${stage ? stageStamp({ verb: stage.verb, no: stage.no, english: stageEnglish(stage), size: 190, id: 'hero-stamp-arc' }) : ''}
      </div>
      <div class="hero__stamp-caption">
        <span class="kicker kicker--muted">CURRENT STAGE</span>
        <span class="hero__stamp-stage">0${stage?.no ?? 1} · ${esc(stage?.label || '立项与规划')}</span>
      </div>
    </div>
  </section>`;
}

function renderNextAction(ctx, detail) {
  const na = resolveNextAction(detail);
  const prog = detail.progress || {};
  const actions = [];
  if (na.type === 'change') {
    actions.push(`<button type="button" class="btn btn--primary" data-action="go-change" data-change-id="${esc(na.changeId || '')}">${icon('branch', 16)}<span>进入变更单</span></button>`);
    actions.push(`<button type="button" class="btn btn--ghost" data-action="go" data-view="changes">${icon('list', 15)}<span>查看全部变更</span></button>`);
  } else if (na.type === 'generate') {
    const key = na.agentKey || '';
    actions.push(`<button type="button" class="btn btn--primary" data-action="go-agent" data-agent-key="${esc(key)}">${icon('spark', 16)}<span>${prog.generated === 0 ? '打开流水线并开始' : '去生成这一条'}</span></button>`);
    actions.push(`<button type="button" class="btn btn--ghost" data-action="go" data-view="pipeline">${icon('layers', 15)}<span>查看全部流水线</span></button>`);
  } else {
    actions.push(`<button type="button" class="btn btn--primary" data-action="export-zip">${icon('download', 16)}<span>导出项目包</span></button>`);
    actions.push(`<button type="button" class="btn btn--ghost" data-action="go" data-view="feedback">${icon('bubble', 15)}<span>查看反馈与建议</span></button>`);
  }
  const label = na.label || (na.type === 'done' ? '导出项目包' : na.type === 'change' ? '有变更待处理' : '下一步');
  const kicker = na.type === 'done' ? 'ALL SET · 全部就绪' : na.type === 'change' ? 'CHANGE PENDING · 变更待闭环' : 'NEXT MOVE · 下一步';
  return `<section class="next-card next-card--${na.type} reveal reveal--d1">
    <div class="next-card__seal">${icon(nextActionIcon(na.type), 26)}</div>
    <div class="next-card__body">
      <span class="kicker kicker--cinnabar">${kicker}</span>
      <h2 class="next-card__title">${esc(label)}</h2>
      <p class="next-card__msg">${esc(na.message || '')}</p>
    </div>
    <div class="next-card__actions">${actions.join('')}</div>
  </section>`;
}

function renderStageBand(ctx, detail) {
  const stages = detail.stages || [];
  return `<section class="stage-band reveal reveal--d1" aria-label="五阶段进度">
    <div class="section-head section-head--tight">
      <div>
        <span class="kicker">FIVE STAGES</span>
        <h2 class="section-head__title">立 · 绘 · 造 · 守 · 炼</h2>
      </div>
      <p class="section-head__note">五个阶段、十三道工序，按依赖顺序串行推进；点击任一阶段进入对应流水线。</p>
    </div>
    <ol class="stage-band__track">
      ${stages.map((st, i) => {
        const s = stageStats(st);
        const state = s.generated >= s.total ? 'done' : s.generated > 0 || s.stale > 0 ? 'active' : 'idle';
        return `<li class="stage-step stage-step--${state}">
          <button type="button" class="stage-step__btn" data-action="go-stage" data-stage-key="${esc(st.key)}" aria-label="进入阶段 ${st.no} ${esc(st.label)}">
            <span class="stage-step__top">
              <span class="stage-step__no">0${st.no}</span>
              <span class="stage-step__en">${esc(stageEnglish(st))}</span>
            </span>
            <span class="stage-step__verb">${esc(st.verb)}</span>
            <span class="stage-step__label">${esc(st.label)}</span>
            <span class="stage-step__count">${s.generated}<span> / ${s.total}</span></span>
            <span class="stage-step__bar"><span class="stage-step__fill" style="width:${Math.max(4, s.percent)}%"></span></span>
            <span class="stage-step__status">${state === 'done' ? '已全部生成' : state === 'active' ? (s.stale ? `${s.stale} 条待重算` : `${s.ready} 条可生成`) : '尚未开始'}</span>
          </button>
        </li>`;
      }).join('')}
    </ol>
  </section>`;
}

function renderMetrics(ctx, detail, data) {
  const prog = detail.progress || {};
  const q = qualitySummary(detail);
  const evm = detail.evm || {};
  const hm = healthMeta(evm.health);
  const changes = detail.changes || {};
  const fb = detail.feedback?.summary || detail.feedback || {};
  const diagrams = data.diagrams?.diagrams || [];
  const dgOk = diagrams.filter((d) => d.validation?.ok).length;
  const items = [
    {
      label: '提示词进度', en: 'PROMPTS', icon: 'layers', tone: 'ink',
      value: `${prog.generated ?? 0}<span class="metric__of"> / ${prog.total ?? 13}</span>`,
      note: prog.stale ? `${prog.stale} 条待重算` : prog.generated === prog.total ? '全部为最新版本' : `${prog.ready ?? 0} 条可生成`,
    },
    {
      label: '平均质检分', en: 'QUALITY', icon: 'shield', tone: q.fail ? 'cinnabar' : q.warn ? 'gold' : 'dai',
      value: q.avgScore == null ? '—' : `${q.avgScore}<span class="metric__of"> / 100</span>`,
      note: q.count ? `通过 ${q.pass} · 提醒 ${q.warn} · 未通过 ${q.fail}` : '尚未生成提示词',
    },
    {
      label: '图纸工坊', en: 'DIAGRAMS', icon: 'blueprint', tone: diagrams.length && dgOk < diagrams.length ? 'gold' : 'dai',
      value: `${diagrams.length || 5}<span class="metric__of"> 张</span>`,
      note: diagrams.length ? `Mermaid 校验 ${dgOk}/${diagrams.length} 通过` : '用例 · 模块 · 架构 · 顺序 · ER',
    },
    {
      label: '待处理变更', en: 'CHANGES', icon: 'branch', tone: changes.open ? 'cinnabar' : 'dai',
      value: changes.open ? '1<span class="metric__of"> 张</span>' : '0<span class="metric__of"> 张</span>',
      note: changes.open ? `${changes.open.remaining?.length ?? 0} 条提示词待重生成` : changes.count ? `历史 ${changes.count} 张，均已闭环` : '暂无变更记录',
    },
    {
      label: '反馈与建议', en: 'FEEDBACK', icon: 'bubble', tone: 'ink',
      value: `${fb.count ?? 0}<span class="metric__of"> 条</span>`,
      note: fb.count ? `均分 ${Number(fb.avg_rating ?? 0).toFixed(1)} · 待应用建议 ${fb.suggestions?.length ?? 0}` : '还没有使用反馈',
    },
    {
      label: '挣值健康', en: 'EARNED VALUE', icon: 'chart', tone: hm.tone,
      value: `${esc(evm.status_label || '待评估')}`,
      note: evm.valid === false ? '档案数据不足，无法评估' : `SPI ${fmtRatio(evm.spi)} · CPI ${fmtRatio(evm.cpi)} · ${hm.label}`,
    },
  ];
  return `<section class="metrics reveal reveal--d2" aria-label="关键指标">
    ${items.map((m) => `<div class="metric metric--${m.tone}">
      <div class="metric__top"><span class="metric__icon">${icon(m.icon, 16)}</span><span class="kicker kicker--muted">${m.en}</span></div>
      <div class="metric__label">${m.label}</div>
      <div class="metric__value">${m.value}</div>
      <div class="metric__note">${esc(m.note)}</div>
    </div>`).join('')}
  </section>`;
}

function renderRoster(ctx, detail) {
  const stages = detail.stages || [];
  const q = qualitySummary(detail);
  return `<section class="panel roster reveal reveal--d2">
    <div class="section-head section-head--tight">
      <div>
        <span class="kicker">THE THIRTEEN</span>
        <h2 class="section-head__title">十三道工序</h2>
      </div>
      <div class="roster__legend">
        <span class="legend-item"><i class="dot-status dot-status--fresh"></i>最新 ${countByStatus(detail, 'fresh')}</span>
        <span class="legend-item"><i class="dot-status dot-status--stale"></i>待重算 ${countByStatus(detail, 'stale')}</span>
        <span class="legend-item"><i class="dot-status dot-status--ready"></i>可生成 ${countByStatus(detail, 'ready')}</span>
        <span class="legend-item"><i class="dot-status dot-status--locked"></i>待上游 ${countByStatus(detail, 'locked')}</span>
      </div>
    </div>
    <div class="roster__grid">
      ${stages.map((st) => `<div class="roster__stage">
        <div class="roster__stage-head">
          <span class="roster__stage-verb">${esc(st.verb)}</span>
          <span class="roster__stage-name">0${st.no} · ${esc(st.label)}</span>
          <span class="roster__stage-en">${esc(stageEnglish(st))}</span>
        </div>
        <div class="roster__agents">
          ${(st.agents || []).map((a) => {
            const sm = agentStatusMeta(a.status);
            return `<button type="button" class="agent-chip agent-chip--${a.status}" data-action="open-agent" data-agent-key="${esc(a.key)}" title="${esc(a.id)} ${esc(a.name)} · ${sm.label}">
              ${glyphSeal(a.glyph, { tone: a.status === 'stale' ? 'cinnabar' : a.status === 'locked' ? 'muted' : a.status === 'ready' ? 'outline' : 'ink', size: 'sm', className: 'agent-chip__seal' })}
              <span class="agent-chip__meta">
                <span class="agent-chip__id">${esc(a.id)}</span>
                <span class="agent-chip__name">${esc(a.name.replace(/\s*Agent$/, ''))}</span>
              </span>
              <span class="agent-chip__status agent-chip__status--${a.status}" aria-label="${sm.label}">${icon(sm.icon, 12)}</span>
            </button>`;
          }).join('')}
        </div>
      </div>`).join('')}
    </div>
  </section>`;
}

function countByStatus(detail, status) {
  return (detail.stages || []).flatMap((s) => s.agents || []).filter((a) => a.status === status).length;
}

function renderEvmMini(ctx, detail) {
  const evm = detail.evm || {};
  const hm = healthMeta(evm.health);
  if (evm.valid === false) {
    return `<section class="panel evm-mini reveal reveal--d3">
      <div class="panel__head"><span class="kicker">EARNED VALUE</span><h3 class="panel__title">挣值体检</h3></div>
      <div class="mini-empty">${icon('info', 20)}<p>档案里的预算或周期还不完整，暂时无法计算挣值。</p><button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="profile">${icon('edit', 14)}<span>去补全档案</span></button></div>
    </section>`;
  }
  const cap = Math.max(Number(evm.bac) || 0, Number(evm.pv) || 0, Number(evm.ev) || 0, Number(evm.ac) || 0, 1);
  const rows = [
    { key: 'pv', label: 'PV 计划价值', value: evm.pv, cls: 'pv' },
    { key: 'ev', label: 'EV 挣值', value: evm.ev, cls: 'ev' },
    { key: 'ac', label: 'AC 实际成本', value: evm.ac, cls: 'ac' },
  ];
  return `<section class="panel evm-mini reveal reveal--d3">
    <div class="panel__head">
      <div><span class="kicker">EARNED VALUE</span><h3 class="panel__title">挣值体检</h3></div>
      <span class="pill pill--${hm.tone}">${icon(hm.icon, 12)} ${esc(evm.health_label || hm.label)}</span>
    </div>
    <div class="evm-mini__ratios">
      <div class="ratio ratio--${Number(evm.spi) < 0.95 ? 'bad' : Number(evm.spi) > 1.05 ? 'over' : 'ok'}">
        <span class="ratio__name">SPI</span>
        <span class="ratio__value">${fmtRatio(evm.spi)}</span>
        <span class="ratio__note">${esc(evm.schedule_status || (Number(evm.spi) < 1 ? '进度滞后' : '进度正常'))}</span>
      </div>
      <div class="ratio ratio--${Number(evm.cpi) < 0.95 ? 'bad' : Number(evm.cpi) > 1.05 ? 'over' : 'ok'}">
        <span class="ratio__name">CPI</span>
        <span class="ratio__value">${fmtRatio(evm.cpi)}</span>
        <span class="ratio__note">${esc(evm.cost_status || (Number(evm.cpi) < 1 ? '成本超支' : '成本正常'))}</span>
      </div>
    </div>
    <div class="bar-chart bar-chart--mini">
      ${rows.map((r) => `<div class="bar-row">
        <span class="bar-row__label">${r.label}</span>
        <span class="bar-row__track"><span class="bar-row__fill bar-row__fill--${r.cls}" style="width:${Math.max(2, (Number(r.value) / cap) * 100).toFixed(1)}%"></span></span>
        <span class="bar-row__value">${fmtMoney(r.value)}</span>
      </div>`).join('')}
    </div>
    <p class="evm-mini__insight">${icon('quote', 14)} ${esc(evm.insights?.[0] || evm.status_label || '')}</p>
    <div class="evm-mini__foot">
      <span class="evm-mini__eac">EAC ${fmtMoney(evm.eac)} <span class="muted">vs BAC ${fmtMoney(evm.bac)}</span></span>
      <button type="button" class="text-link" data-action="go" data-view="evm">查看挣值体检 ${icon('arrow-right', 14)}</button>
    </div>
  </section>`;
}

function renderChangeCard(ctx, detail) {
  const changes = detail.changes || {};
  const open = changes.open;
  const latest = changes.latest;
  if (open) {
    const impacted = open.impacted?.length || open.total || 0;
    return `<section class="panel side-card side-card--alert reveal reveal--d3">
      <div class="panel__head">
        <div><span class="kicker kicker--cinnabar">OPEN CHANGE</span><h3 class="panel__title">待处理变更</h3></div>
        <span class="pill pill--cinnabar">${icon('alert', 12)} 待闭环</span>
      </div>
      <div class="change-brief">
        <div class="change-brief__id">${esc(open.id)} <span class="muted">· ${esc(fmtDateTime(open.created_at))}</span></div>
        <p class="change-brief__summary">${esc(open.summary || '')}</p>
        <div class="change-brief__stats"><span>影响 <b>${impacted}</b> 条</span><span>已闭环 <b>${open.resolved_count ?? 0}</b> / ${impacted}</span></div>
      </div>
      <div class="side-card__actions">
        <button type="button" class="btn btn--primary btn--sm" data-action="go-change" data-change-id="${esc(open.id)}">${icon('branch', 14)}<span>处理变更单</span></button>
      </div>
    </section>`;
  }
  if (!latest) {
    return `<section class="panel side-card reveal reveal--d3">
      <div class="panel__head"><div><span class="kicker">CHANGE LOG</span><h3 class="panel__title">最近变更</h3></div></div>
      <div class="mini-empty">${icon('branch', 20)}<p>还没有变更记录。修改项目档案并保存，系统会自动生成变更单并计算影响面。</p><button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="profile">${icon('edit', 14)}<span>去修改档案</span></button></div>
    </section>`;
  }
  const res = latest.status === 'resolved';
  return `<section class="panel side-card reveal reveal--d3">
    <div class="panel__head">
      <div><span class="kicker">CHANGE LOG</span><h3 class="panel__title">最近变更</h3></div>
      <span class="pill pill--${res ? 'dai' : latest.status === 'open' ? 'cinnabar' : 'muted'}">${res ? '已闭环' : latest.status === 'superseded' ? '已取代' : '待处理'}</span>
    </div>
    <div class="change-brief">
      <div class="change-brief__id">${esc(latest.id)} <span class="muted">· ${esc(fmtDateTime(latest.created_at))}</span></div>
      <p class="change-brief__summary">${esc(latest.summary || '')}</p>
      <div class="change-brief__stats"><span>影响 <b>${latest.total ?? latest.impacted?.length ?? 0}</b> 条</span>${res ? `<span>${esc(fmtDateTime(latest.resolved_at))} 闭环</span>` : ''}</div>
    </div>
    <div class="side-card__actions">
      <button type="button" class="text-link" data-action="go-change" data-change-id="${esc(latest.id)}">查看影响矩阵 ${icon('arrow-right', 14)}</button>
      <button type="button" class="text-link" data-action="go" data-view="changes">全部变更 ${icon('arrow-right', 14)}</button>
    </div>
  </section>`;
}

function renderFeedbackCard(ctx, detail) {
  const fb = detail.feedback?.summary || detail.feedback || {};
  const agents = detail.stages?.flatMap((s) => s.agents || []) || [];
  const a13 = agents.find((a) => a.key === 'feedback');
  const tagMap = store.meta?.feedback?.tagMap || store.meta?.raw?.feedback_tag_map || {};
  const topTags = Object.entries(fb.tags || {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).slice(0, 3);
  return `<section class="panel side-card reveal reveal--d4">
    <div class="panel__head">
      <div><span class="kicker">USER VOICE</span><h3 class="panel__title">反馈与建议</h3></div>
      ${fb.count ? `<span class="fb-score">${stars(fb.avg_rating || 0, { size: 13 })}</span>` : ''}
    </div>
    ${fb.count ? `
      <div class="fb-brief">
        <div class="fb-brief__row">
          <span>反馈 <b>${fb.count}</b> 条</span>
          <span>待应用建议 <b>${fb.suggestions?.length ?? 0}</b> 条</span>
        </div>
        ${topTags.length ? `<div class="tag-row">${topTags.map(([k, n]) => `<span class="tag tag--soft">${esc(tagMap[k] || k)} <b>×${n}</b></span>`).join('')}</div>` : ''}
        ${fb.suggestions?.length ? `<p class="fb-brief__hint">${icon('spark', 13)} 有 ${fb.suggestions.length} 条建议可一键应用：${esc(fb.suggestions.map((s) => s.title).slice(0, 2).join('、'))}${fb.suggestions.length > 2 ? ' 等' : ''}。</p>` : ''}
      </div>` : `<div class="mini-empty">${icon('bubble', 20)}<p>还没有使用反馈。把提示词投入实战后，回来打分、贴标签，系统会把共性问题沉淀成模板建议。</p></div>`}
    ${a13 ? `<div class="a13-line">
      <span class="a13-line__label">${glyphSeal(a13.glyph, { tone: a13.status === 'stale' ? 'cinnabar' : 'ink', size: 'sm' })} A13 沉淀</span>
      <span class="pill pill--${agentStatusMeta(a13.status).tone}">${agentStatusMeta(a13.status).label}</span>
    </div>` : ''}
    <div class="side-card__actions">
      <button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="feedback">${icon('bubble', 14)}<span>进入反馈迭代</span></button>
      <button type="button" class="text-link" data-action="open-agent" data-agent-key="feedback">查看 A13 ${icon('arrow-right', 14)}</button>
    </div>
  </section>`;
}

function renderGuide(ctx, detail) {
  const steps = [
    { n: '01', title: '核对项目档案', desc: '确认范围、技术栈与预算周期，保存后自动脱敏。', view: 'profile' },
    { n: '02', title: '一键生成全链路', desc: '按 立 · 绘 · 造 · 守 · 炼 五阶段串行落笔，生成 13 条提示词。', view: 'pipeline' },
    { n: '03', title: '铺开五张图纸', desc: '用例、模块、架构、顺序、ER，Mermaid 可预览、DrawIO 可继续编辑。', view: 'diagrams' },
    { n: '04', title: '导出交付包', desc: '提示词、历史版本、图纸、质检报告与项目报告一次打包。', action: 'export-zip' },
  ];
  return `<section class="guide panel reveal reveal--d2">
    <div class="section-head section-head--tight">
      <div><span class="kicker">GET STARTED</span><h2 class="section-head__title">从一份档案，到一套可交付的提示词</h2></div>
      <p class="section-head__note">这个项目还没有生成任何提示词。按下面四步走，十分钟内拿到完整交付物。</p>
    </div>
    <ol class="guide__steps">
      ${steps.map((s) => `<li class="guide-step">
        <span class="guide-step__no">${s.n}</span>
        <div class="guide-step__body"><h3>${esc(s.title)}</h3><p>${esc(s.desc)}</p></div>
        <button type="button" class="btn btn--ghost btn--sm" ${s.action ? `data-action="${s.action}"` : `data-action="go" data-view="${s.view}"`}>${s.action ? '导出' : '前往'} ${icon('arrow-right', 13)}</button>
      </li>`).join('')}
    </ol>
  </section>`;
}

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  const prog = detail.progress || {};
  return `<div class="view-overview">
    ${renderHero(ctx, detail)}
    ${renderNextAction(ctx, detail)}
    ${prog.generated === 0 ? renderGuide(ctx, detail) : renderStageBand(ctx, detail)}
    ${renderMetrics(ctx, detail, data)}
    ${prog.generated === 0 ? '' : `<div class="overview-grid">
      ${renderRoster(ctx, detail)}
      <div class="overview-side">
        ${renderEvmMini(ctx, detail)}
        ${renderChangeCard(ctx, detail)}
        ${renderFeedbackCard(ctx, detail)}
      </div>
    </div>`}
  </div>`;
}

export function mount(ctx, root, data) {
  root.querySelectorAll('[data-action="hero-continue"]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const na = resolveNextAction(store.detail);
      if (na.type === 'change') ctx.go('changes', na.changeId || '');
      else if (na.type === 'generate' && na.agentKey) ctx.goAgent(na.agentKey);
      else if (na.type === 'done') ctx.go('feedback');
      else ctx.go('pipeline');
    });
  });
}
