/**
 * canvas.js — 项目画布（v2）：五阶段 × 十三工序的节点画布 + 依赖连线 + 检查器。
 * 连线完全由后端 canvas.edges 驱动（不硬编码）；SVG 路径按 DOM 节点实时几何绘制。
 * 选中 / 悬停节点时，高亮其上下游与相关连线；点击节点只更新检查器（不重新请求）。
 */
import { api } from '../api.js';
import { store, readCanvasCache, writeCanvasCache } from '../store.js';
import {
  icon, esc, toast, errorToast, confirmDialog, runBusy, fmtNumber, fmtDateTime,
} from '../ui.js';
import { splitTitle, noProjectState, fmtTokens } from '../view-utils.js';
import { emitProjectAndRuns } from '../events.js';
import { showBatchOverlay, showRunResult, runResultNote } from '../runflow.js';
import { fmtInt } from '../cacheui.js';

const STAGE_VERBS = ['立', '绘', '造', '守', '炼'];

const STATUS = {
  fresh: { key: 'fresh', label: '最新', icon: 'check-circle', tone: 'dai', help: '已按当前档案与上游版本生成' },
  stale: { key: 'stale', label: '待重算', icon: 'refresh', tone: 'gold', help: '档案、上游或偏好已变化，需要重算' },
  ready: { key: 'ready', label: '可生成', icon: 'spark', tone: 'green', help: '上游已就绪，等待落笔' },
  locked: { key: 'locked', label: '待上游', icon: 'lock', tone: 'muted', help: '上游尚未生成' },
};

const state = {
  projectId: null,
  selectedKey: null,
  hoverKey: null,
  showExtra: true,
  edgesDrawn: false,
  ro: null,
  raf: 0,
  resizeBound: false,
  focusInspector: false,
};

function statusMeta(s) {
  return STATUS[s] || STATUS.ready;
}

function stageOf(canvas, key) {
  for (const st of canvas.stages || []) {
    const a = (st.agents || []).find((x) => x.key === key);
    if (a) return { stage: st, agent: a };
  }
  return { stage: null, agent: null };
}

function allAgents(canvas) {
  return (canvas.stages || []).flatMap((s) => s.agents || []);
}

function agentByKey(canvas, key) {
  return allAgents(canvas).find((a) => a.key === key) || null;
}

function nextActionOf(canvas) {
  const na = canvas.next_action || canvas.meta?.next_action || null;
  if (na && (na.label || na.type)) return na;
  const prog = canvas.progress || {};
  const open = canvas.changes?.open;
  if (open) {
    return {
      type: 'regenerate',
      label: `处理待闭环变更 ${open.id}`,
      reason: `有 ${open.remaining?.length ?? 0} 条受影响提示词待重算，全部完成后自动闭环。`,
      agent_key: open.remaining?.[0]?.agent_key || null,
    };
  }
  if ((prog.stale || 0) > 0) {
    return {
      type: 'recalculate',
      label: `重算 ${prog.stale} 条过期待办`,
      reason: '档案、上游或生成偏好已变化；重算后提示词会重新对齐最新上下文。',
      agent_key: allAgents(canvas).find((a) => a.status === 'stale')?.key || null,
    };
  }
  if (prog.ready > 0) {
    return {
      type: 'generate_agent',
      label: '继续落笔下一道工序',
      reason: '上游已经就绪，按 立 → 绘 → 造 → 守 → 炼 顺序继续生成即可。',
      agent_key: allAgents(canvas).find((a) => a.status === 'ready')?.key || null,
    };
  }
  if (prog.generated >= prog.total && prog.total) {
    return {
      type: 'export',
      label: '提示词已全部就绪，可以导出交付包',
      reason: '13 条提示词均为最新；可体检、收集反馈，或直接导出项目包。',
      agent_key: null,
    };
  }
  return { type: 'generate_all', label: '开始生成全链路', reason: '先立档案，再沿五阶段逐条落笔。', agent_key: null };
}

function defaultKey(canvas) {
  const na = nextActionOf(canvas);
  if (na?.agent_key && agentByKey(canvas, na.agent_key)) return na.agent_key;
  const list = allAgents(canvas);
  return (list.find((a) => a.status === 'stale') || list.find((a) => a.status === 'ready') || list[0])?.key || null;
}

function hasTodo(canvas) {
  return !!canvas?.changes?.open || (canvas?.progress?.stale || 0) > 0;
}

function ensureSelection(canvas) {
  const list = allAgents(canvas);
  if (!state.selectedKey || !list.some((a) => a.key === state.selectedKey)) {
    state.selectedKey = defaultKey(canvas);
  }
  return state.selectedKey;
}

/* --------------------------------- 加载 ---------------------------------- */

export async function load(ctx) {
  const id = store.currentId;
  if (!store.detail?.project || !id) return { canvas: null };
  const canvas = await api.getCanvas(id);
  if (state.projectId !== id) {
    state.projectId = id;
    state.selectedKey = null;
    state.showExtra = true;
    state.focusInspector = false;
  }
  ensureSelection(canvas);
  writeCanvasCache(id, canvas);
  return { canvas };
}

/* --------------------------------- 渲染 ---------------------------------- */

function renderHead(ctx, canvas) {
  const prog = canvas.progress || {};
  const open = canvas.changes?.open;
  const stats = canvas.stats || {};
  return `<header class="view-head">
    <div>
      <div class="view-head__kicker"><span class="kicker">PROJECT CANVAS</span><span class="rule rule--short"></span><span class="kicker kicker--muted">项目画布</span></div>
      <h1 class="view-head__title">项目画布</h1>
      <p class="view-head__desc">把十三道工序铺成一张可巡览的图纸：节点是提示词，连线是依赖与交接。点任一节点查看版本、工具、知识与上下游；档案一变，过期的节点会亮起待重算。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('layers', 13)} 已生成 <b>${prog.generated ?? 0}</b> / ${prog.total ?? 13}</span>
        <span class="meta-line">${icon('check-circle', 13)} 最新 <b>${prog.fresh ?? 0}</b></span>
        <span class="meta-line">${icon('refresh', 13)} 待重算 <b>${prog.stale ?? 0}</b></span>
        <span class="meta-line">${icon('branch', 13)} 开放变更 <b>${open ? 1 : 0}</b></span>
        ${stats.versions != null ? `<span class="meta-line">${icon('history', 13)} 版本总数 <b>${esc(stats.versions)}</b></span>` : ''}
        ${open ? `<span class="meta-line meta-line--alert">${icon('alert', 13)} ${esc(open.id)} 待闭环</span>` : ''}
      </div>
    </div>
    <div class="view-head__actions">
      <button type="button" class="btn btn--ghost" data-action="open-assistant">${icon('spark', 15)}<span>工坊 Agent</span></button>
      <button type="button" class="btn btn--ghost cv-btn-recalc" data-action="recalc-todo" title="只重算过期的提示词，不补生成空节点">
        ${icon('refresh', 15)}<span>重算待办${(prog.stale || 0) > 0 || open ? ` · ${open ? (open.remaining?.length ?? open.impacted?.length ?? 0) : prog.stale}` : ''}</span>
      </button>
      <button type="button" class="btn btn--primary" data-action="generate-all">${icon(prog.generated === 0 ? 'spark' : 'rotate', 16)}<span>${prog.generated === 0 ? '一键生成全流程' : '全部重算'}</span></button>
    </div>
  </header>`;
}

function nextActionCta(na) {
  if (!na) return '';
  const type = String(na.type || '');
  if (na.agent_key) {
    return `<button type="button" class="btn btn--primary btn--sm" data-action="go-agent" data-agent-key="${esc(na.agent_key)}">${icon('spine', 14)}<span>去提示词流水线</span>${icon('arrow-right', 13)}</button>`;
  }
  if (/regenerate|recalculate|stale/.test(type)) {
    return `<button type="button" class="btn btn--primary btn--sm" data-action="recalc-todo">${icon('refresh', 14)}<span>重算待办</span>${icon('arrow-right', 13)}</button>`;
  }
  if (/feedback/.test(type)) {
    return `<button type="button" class="btn btn--primary btn--sm" data-action="go" data-view="feedback">${icon('bubble', 14)}<span>查看反馈与建议</span>${icon('arrow-right', 13)}</button>`;
  }
  if (/export|done/.test(type)) {
    return `<button type="button" class="btn btn--primary btn--sm" data-action="export-zip">${icon('download', 14)}<span>导出项目包</span>${icon('arrow-right', 13)}</button>`;
  }
  return `<button type="button" class="btn btn--primary btn--sm" data-action="go" data-view="pipeline">${icon('spine', 14)}<span>打开提示词流水线</span>${icon('arrow-right', 13)}</button>`;
}

function renderNext(ctx, canvas) {
  const na = nextActionOf(canvas);
  if (!na) return '';
  const open = canvas.changes?.open;
  const tone = open || (canvas.progress?.stale || 0) > 0 ? 'is-attention' : (canvas.progress?.generated >= canvas.progress?.total && canvas.progress?.total ? 'is-done' : 'is-next');
  return `<section class="cv-next ${tone} reveal" aria-label="下一步">
    <div class="cv-next__seal">${icon(open ? 'branch' : (canvas.progress?.stale > 0 ? 'refresh' : (na.agent_key ? 'spine' : 'spark')), 20)}</div>
    <div class="cv-next__body">
      <span class="kicker kicker--cinnabar">NEXT ACTION · 下一步</span>
      <h2 class="cv-next__title">${esc(na.label || '继续推进')}</h2>
      ${na.reason ? `<p class="cv-next__reason">${esc(na.reason)}</p>` : ''}
    </div>
    <div class="cv-next__actions">
      ${nextActionCta(na)}
      <button type="button" class="btn btn--quiet btn--sm" data-action="open-assistant">${icon('spark', 14)}<span>问小工</span></button>
    </div>
  </section>`;
}

function renderStats(canvas) {
  const prog = canvas.progress || {};
  const total = prog.total || 13;
  const generated = prog.generated ?? 0;
  const pct = total ? Math.round((generated / total) * 100) : 0;
  const open = canvas.changes?.open;
  const stats = canvas.stats || {};
  const items = [
    { key: 'generated', label: '已生成', value: `${generated}<small>/${total}</small>`, icon: 'layers', note: `完成度 ${pct}%`, bar: pct, tone: 'green' },
    { key: 'fresh', label: '最新', value: `${prog.fresh ?? 0}`, icon: 'check-circle', note: '与当前档案一致', tone: 'dai', bar: total ? Math.round(((prog.fresh || 0) / total) * 100) : 0 },
    { key: 'stale', label: '待重算', value: `${prog.stale ?? 0}`, icon: 'refresh', note: (prog.stale || 0) > 0 ? '点击「重算待办」补齐' : '没有过期条目', tone: (prog.stale || 0) > 0 ? 'gold' : 'muted', bar: total ? Math.round(((prog.stale || 0) / total) * 100) : 0 },
    { key: 'changes', label: '开放变更', value: `${open ? 1 : 0}`, icon: 'branch', note: open ? `${esc(open.id)} 待闭环` : '变更均已闭环', tone: open ? 'cinnabar' : 'muted' },
  ];
  return `<section class="cv-stats reveal" aria-label="画布统计">
    ${items.map((it) => `<div class="cv-stat cv-stat--${it.tone}">
      <div class="cv-stat__top"><span class="cv-stat__label">${icon(it.icon, 13)} ${it.label}</span><span class="cv-stat__value">${it.value}</span></div>
      ${it.bar != null ? `<div class="cv-stat__bar"><i style="width:${Math.max(0, Math.min(100, it.bar))}%"></i></div>` : ''}
      <p class="cv-stat__note">${it.note}</p>
    </div>`).join('')}
    ${stats.versions != null || stats.spine != null ? `<div class="cv-stat cv-stat--meta">
      <div class="cv-stat__top"><span class="cv-stat__label">${icon('archive', 13)} 档案账本</span></div>
      <div class="cv-stat__facts">
        ${stats.versions != null ? `<span><b>${esc(stats.versions)}</b> 个版本</span>` : ''}
        ${stats.spine != null ? `<span><b>${esc(stats.spine)}</b> 条主链</span>` : ''}
        ${stats.extra != null ? `<span><b>${esc(stats.extra)}</b> 条引用</span>` : ''}
        ${canvas.settings?.detail_label ? `<span>${esc(canvas.settings.detail_label)}档</span>` : ''}
        ${canvas.settings?.token_budget != null ? `<span>预算 ${fmtTokens(canvas.settings.token_budget)}</span>` : ''}
      </div>
      <p class="cv-stat__note">${icon('shield', 12)} 仅使用脱敏后的档案数据</p>
    </div>` : ''}
  </section>`;
}

function renderLegend(canvas) {
  const edges = canvas.edges || [];
  const stats = canvas.stats || {};
  const spineN = stats.spine != null ? stats.spine : edges.filter((e) => e.kind !== 'extra').length;
  const extraN = stats.extra != null ? stats.extra : edges.filter((e) => e.kind === 'extra').length;
  return `<div class="cv-bar reveal">
    <div class="cv-legend" aria-label="图例">
      <span class="cv-legend__item"><i class="cv-dot cv-dot--fresh"></i>最新</span>
      <span class="cv-legend__item"><i class="cv-dot cv-dot--stale"></i>待重算</span>
      <span class="cv-legend__item"><i class="cv-dot cv-dot--ready"></i>可生成</span>
      <span class="cv-legend__item"><i class="cv-dot cv-dot--locked"></i>待上游</span>
      <span class="cv-legend__sep" aria-hidden="true"></span>
      <span class="cv-legend__edge"><svg width="26" height="8" viewBox="0 0 26 8" aria-hidden="true"><path d="M1 4h20" stroke="currentColor" stroke-width="1.4"/><path d="M18 1l5 3-5 3" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>主链依赖 <b>${spineN}</b></span>
      <span class="cv-legend__edge cv-legend__edge--extra"><svg width="26" height="8" viewBox="0 0 26 8" aria-hidden="true"><path d="M1 4h20" stroke="currentColor" stroke-width="1.4" stroke-dasharray="3 3"/><path d="M18 1l5 3-5 3" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>跨阶段引用 <b>${extraN}</b></span>
    </div>
    <div class="cv-bar__right">
      <label class="cv-toggle" title="显示或隐藏跨阶段引用连线">
        <input type="checkbox" data-cv-toggle-extra ${state.showExtra ? 'checked' : ''}>
        <span class="cv-toggle__track" aria-hidden="true"><span></span></span>
        <span class="cv-toggle__label">显示跨阶段引用</span>
      </label>
      <span class="cv-bar__hint">${icon('info', 12)} 悬停节点高亮上下游；点击节点查看档案</span>
    </div>
  </div>`;
}

function renderNode(agent, selectedKey, nextKey) {
  const st = statusMeta(agent.status);
  const selected = selectedKey === agent.key;
  const isNext = nextKey && nextKey === agent.key && !selected;
  const prompt = agent.prompt || null;
  const staleReasons = agent.stale_reasons || [];
  const cache = store.detail?.cache || null;
  const cacheEntry = (cache?.prompts || []).find((p) => p.agent_key === agent.key) || null;
  const cacheOk = !!(cacheEntry && cacheEntry.generated && cacheEntry.matches && !cacheEntry.stale);
  const cacheWarn = !!(cacheEntry && (cacheEntry.stale || (cacheEntry.generated && cacheEntry.matches === false)));
  const tip = [
    `${agent.id} ${agent.name}`,
    `状态：${st.label}${prompt ? ` · v${prompt.version}` : ''}`,
    cacheEntry ? `共享缓存前缀：${fmtInt(cacheEntry.prefix_tokens || cache?.prefix_tokens || 0)} tok · ${cacheOk ? '已对齐' : '待对齐'}` : '',
    staleReasons.length ? `待重算：${staleReasons.join('；')}` : '',
    (agent.deps || []).length ? `上游：${(agent.deps || []).map((d) => agentByKey({ stages: [] }, d)?.id || d).join('、')}` : '',
  ].filter(Boolean).join('\n');
  return `<button type="button" class="cv-node cv-node--${st.key} ${selected ? 'is-selected' : ''} ${isNext ? 'is-next' : ''}" data-action="select-node" data-agent-key="${esc(agent.key)}" data-cv-node data-status="${esc(st.key)}" aria-pressed="${selected}" title="${esc(tip)}">
    <span class="cv-node__rail" aria-hidden="true"></span>
    <span class="cv-node__glyph" aria-hidden="true">${esc(agent.glyph || '·')}</span>
    <span class="cv-node__main">
      <span class="cv-node__top"><span class="cv-node__id">${esc(agent.id || '')}</span><span class="cv-node__name">${esc(agent.name || '')}</span></span>
      <span class="cv-node__meta">
        ${prompt ? `<span class="cv-node__ver">v${esc(prompt.version ?? '—')}</span><span class="cv-node__tok">${fmtTokens(prompt.tokens || 0)}</span>` : `<span class="cv-node__ver cv-node__ver--none">${st.key === 'locked' ? '等待上游' : '尚未生成'}</span>`}
        <span class="cv-node__status">${icon(st.icon, 11)}<span>${st.label}</span></span>
        ${cacheEntry ? `<span class="cv-node__cache cv-node__cache--${cacheOk ? 'ok' : cacheWarn ? 'warn' : 'muted'}" data-node-cache="${esc(agent.key)}" title="共享缓存前缀 ${fmtInt(cacheEntry.prefix_tokens || cache?.prefix_tokens || 0)} tok · ${cacheOk ? '已对齐' : '待对齐'}">${icon('link', 9)}</span>` : ''}
      </span>
    </span>
    ${isNext ? `<span class="cv-node__next" aria-label="下一步">${icon('arrow-right', 12)}</span>` : ''}
  </button>`;
}

function renderMobileStages(canvas, selectedKey) {
  const na = nextActionOf(canvas);
  const nextKey = na?.agent_key || null;
  const stages = canvas.stages || [];
  // 默认展开：下一步所在阶段 → 有待重算/可生成的阶段 → 最后一个阶段
  const openKey = (() => {
    if (nextKey) {
      const hit = stages.find((st) => (st.agents || []).some((a) => a.key === nextKey));
      if (hit) return hit.key;
    }
    const busy = stages.find((st) => (st.agents || []).some((a) => a.status === 'stale' || a.status === 'ready'));
    if (busy) return busy.key;
    return stages.length ? stages[stages.length - 1].key : null;
  })();
  return `<div class="cv-mobile" aria-label="按阶段浏览画布">
    ${stages.map((st, i) => {
      const agents = st.agents || [];
      const fresh = agents.filter((a) => a.status === 'fresh').length;
      const stale = agents.filter((a) => a.status === 'stale').length;
      const verb = st.verb || STAGE_VERBS[i] || '·';
      const opened = (st.key || '') === openKey || agents.some((a) => a.key === selectedKey);
      return `<details class="cv-mstage" ${opened ? 'open' : ''} data-stage="${esc(st.key || '')}">
        <summary class="cv-mstage__head">
          <span class="cv-mstage__no">${esc(String(st.no ?? i + 1).padStart(2, '0'))}</span>
          <span class="cv-mstage__verb" aria-hidden="true">${esc(verb)}</span>
          <span class="cv-mstage__names"><span class="cv-mstage__label">${esc(st.label || '')}</span><span class="cv-mstage__en">${esc(st.english || '')}</span></span>
          <span class="cv-mstage__meta"><span class="cv-mstage__count">${fresh}<small>/${agents.length}</small></span>${stale ? `<span class="cv-mstage__stale">${icon('refresh', 10)} 待重算 ${stale}</span>` : ''}</span>
          <span class="cv-mstage__chev">${icon('chevron-down', 16)}</span>
        </summary>
        <div class="cv-mstage__body">
          ${st.subtitle ? `<p class="cv-mstage__sub">${esc(st.subtitle)}</p>` : ''}
          <div class="cv-mstage__nodes">${agents.map((a) => renderNode(a, selectedKey, nextKey)).join('')}</div>
        </div>
      </details>`;
    }).join('')}
  </div>`;
}

function renderBoard(canvas, selectedKey) {
  const na = nextActionOf(canvas);
  const nextKey = na?.agent_key || null;
  const stages = canvas.stages || [];
  return `<div class="cv-board-wrap" id="cv-board-wrap">
    <div class="cv-board" id="cv-board">
      <svg class="cv-edges" id="cv-edges" aria-hidden="true" focusable="false"></svg>
      <div class="cv-stages">
        ${stages.map((st, i) => {
          const agents = st.agents || [];
          const fresh = agents.filter((a) => a.status === 'fresh').length;
          const stale = agents.filter((a) => a.status === 'stale').length;
          const verb = st.verb || STAGE_VERBS[i] || '·';
          return `<section class="cv-stage cv-stage--${esc(st.key || i)}" data-stage="${esc(st.key || '')}" aria-label="阶段 ${esc(verb)} ${esc(st.label || '')}">
            <header class="cv-stage__head">
              <span class="cv-stage__no">${esc(String(st.no ?? i + 1).padStart(2, '0'))}</span>
              <span class="cv-stage__verb" aria-hidden="true">${esc(verb)}</span>
              <span class="cv-stage__names">
                <span class="cv-stage__label">${esc(st.label || '')}</span>
                <span class="cv-stage__en">${esc(st.english || '')}</span>
              </span>
              <span class="cv-stage__count" title="最新 / 共 ${agents.length} 条">${fresh}<small>/${agents.length}</small>${stale ? `<i class="cv-stage__stale" title="待重算 ${stale} 条"></i>` : ''}</span>
            </header>
            ${st.subtitle ? `<p class="cv-stage__sub">${esc(st.subtitle)}</p>` : ''}
            <div class="cv-stage__nodes">
              ${agents.map((a) => renderNode(a, selectedKey, nextKey)).join('')}
            </div>
          </section>`;
        }).join('')}
      </div>
    </div>
  </div>
  ${renderMobileStages(canvas, selectedKey)}`;
}

function renderPulse(canvas) {
  const p = store.meta?.projectTemplates?.find?.((t) => t.id === canvas.project_type) || null;
  const title = splitTitle(canvas.name || '未命名项目');
  const prog = canvas.progress || {};
  const total = prog.total || 13;
  const pct = total ? Math.round(((prog.generated || 0) / total) * 100) : 0;
  const open = canvas.changes?.open;
  const stats = canvas.stats || {};
  return `<div class="cv-insp__empty" data-cv-inspector-empty>
    <div class="cv-insp__kicker"><span class="kicker">PROJECT PULSE</span><span class="kicker kicker--muted">项目脉搏</span></div>
    <div class="cv-pulse__head">
      <span class="cv-pulse__seal" aria-hidden="true">脉</span>
      <div>
        <h2 class="cv-insp__title">${esc(title.main)}</h2>
        ${title.sub ? `<p class="cv-insp__sub">${esc(title.sub)}</p>` : ''}
        <div class="cv-pulse__chips">
          <span class="pill pill--outline pill--xs">${esc(canvas.code || 'ZC')}</span>
          ${canvas.project_type_label ? `<span class="pill pill--muted pill--xs">${esc(canvas.project_type_label)}</span>` : ''}
          ${canvas.course_profile_label ? `<span class="pill pill--muted pill--xs">${esc(canvas.course_profile_label)}</span>` : ''}
        </div>
      </div>
    </div>
    <div class="cv-pulse__meter">
      <div class="cv-pulse__meter-head"><span>五阶段落笔进度</span><b>${prog.generated ?? 0} / ${total}</b></div>
      <div class="cv-pulse__bar"><span style="width:${pct}%"></span></div>
      <div class="cv-pulse__legend"><span><i class="cv-dot cv-dot--fresh"></i>最新 ${prog.fresh ?? 0}</span><span><i class="cv-dot cv-dot--stale"></i>待重算 ${prog.stale ?? 0}</span><span><i class="cv-dot cv-dot--ready"></i>可生成 ${prog.ready ?? 0}</span><span><i class="cv-dot cv-dot--locked"></i>待上游 ${prog.locked ?? 0}</span></div>
    </div>
    ${(canvas.stacks && (canvas.stacks.frontend || canvas.stacks.backend || canvas.stacks.database)) ? `<div class="cv-pulse__stacks"><span class="context-label">技术栈</span><div class="cv-pulse__tags">${canvas.stacks.frontend ? `<span class="tag tag--soft">${esc(canvas.stacks.frontend)}</span>` : ''}${canvas.stacks.backend ? `<span class="tag tag--soft">${esc(canvas.stacks.backend)}</span>` : ''}${canvas.stacks.database ? `<span class="tag tag--soft">${esc(canvas.stacks.database)}</span>` : ''}</div></div>` : ''}
    <div class="cv-pulse__facts">
      <div><span>开放变更</span><b>${open ? esc(open.id) : '无'}</b></div>
      <div><span>档案账本</span><b>${stats.versions != null ? `${esc(stats.versions)} 个版本` : '—'}</b></div>
      <div><span>生成偏好</span><b>${esc(canvas.settings?.detail_label || '标准')}档${canvas.settings?.token_budget != null ? ` · ${fmtTokens(canvas.settings.token_budget)}` : ''}</b></div>
    </div>
    <div class="cv-insp__hint">${icon('eye', 14)}<span>点击画布上的任一节点，查看它的版本、工具、知识、上下游与待重算原因。</span></div>
    <div class="cv-pulse__actions">
      <button type="button" class="btn btn--ghost btn--sm" data-action="open-assistant">${icon('spark', 14)}<span>向小工提问</span></button>
      <button type="button" class="btn btn--quiet btn--sm" data-action="go" data-view="pipeline">${icon('spine', 14)}<span>打开流水线</span></button>
    </div>
  </div>`;
}

function renderInspector(ctx, canvas, key) {
  const agent = agentByKey(canvas, key);
  if (!agent) return renderPulse(canvas);
  const { stage } = stageOf(canvas, key);
  const st = statusMeta(agent.status);
  const prompt = agent.prompt || null;
  const source = prompt?.source || {};
  const quality = prompt?.quality || null;
  const staleReasons = agent.stale_reasons || [];
  const canvasCache = store.detail?.cache || null;
  const cacheEntry = (canvasCache?.prompts || []).find((p) => p.agent_key === agent.key) || null;
  const promptCache = prompt?.cache || null;
  const hasCache = !!(canvasCache || promptCache);
  const cacheKey = promptCache?.key || cacheEntry?.key || canvasCache?.key || '';
  const cachePrefix = Number(promptCache?.prefix_tokens ?? cacheEntry?.prefix_tokens ?? canvasCache?.prefix_tokens ?? 0);
  const cacheChars = Number(promptCache?.prefix_chars ?? cacheEntry?.prefix_chars ?? 0);
  const cacheAlignedCount = Number(canvasCache?.aligned ?? 0);
  const cacheAgentsCount = Number(canvasCache?.agents ?? 13);
  const cacheKeyMismatch = !!((canvasCache?.key && cacheKey && cacheKey !== canvasCache.key) || (canvasCache?.expected?.key && canvasCache?.key && canvasCache.expected.key !== canvasCache.key));
  const cacheStaleUpgrade = staleReasons.some((r) => /缓存|版式/.test(String(r)));
  const cacheOk = !!(cacheEntry ? (cacheEntry.generated && cacheEntry.matches && !cacheEntry.stale) : (hasCache && prompt && !prompt.stale && !cacheKeyMismatch && !cacheStaleUpgrade));
  const cachePending = !!(cacheEntry && !cacheEntry.generated);
  const deps = (agent.deps || []).map((k) => agentByKey(canvas, k)).filter(Boolean);
  const dependents = (agent.dependents || []).map((k) => agentByKey(canvas, k)).filter(Boolean);
  const missing = (agent.missing_deps || []).map((k) => agentByKey(canvas, k) || { key: k, id: k.toUpperCase(), name: k });
  const tools = agent.tools || [];
  const knowledge = agent.knowledge || [];
  const canGenerate = agent.status !== 'locked';
  const actionLabel = agent.status === 'ready' ? '生成本节点' : '重新生成';
  const hasPrompt = !!(prompt && (prompt.version || prompt.generated || prompt.generated_at));
  const open = canvas.changes?.open;
  const affected = open?.impacted?.some((i) => i.agent_key === agent.key);
  const qualityTone = quality?.status === 'pass' ? 'dai' : quality?.status === 'warn' ? 'gold' : quality?.status === 'fail' ? 'cinnabar' : 'muted';
  const qualityLabel = quality?.status === 'pass' ? '质检通过' : quality?.status === 'warn' ? '质检有提醒' : quality?.status === 'fail' ? '质检未通过' : '尚未质检';
  const generatedAt = prompt?.generated_at || prompt?.created_at || null;
  return `<div class="cv-insp__node" data-cv-inspector-node data-inspector-key="${esc(agent.key)}">
    <div class="cv-insp__top">
      <div class="cv-insp__kicker"><span class="kicker">INSPECTOR</span><span class="kicker kicker--muted">节点档案</span></div>
      <button type="button" class="icon-btn icon-btn--sm cv-insp__close" data-action="select-none" title="收起节点，回到项目脉搏" aria-label="收起节点">${icon('close', 15)}</button>
    </div>
    <div class="cv-insp__identity">
      <span class="cv-insp__glyph cv-insp__glyph--${st.key}" aria-hidden="true">${esc(agent.glyph || '·')}</span>
      <div class="cv-insp__idbox">
        <div class="cv-insp__ids"><span class="cv-insp__id">${esc(agent.id || '')}</span><span class="kicker kicker--muted">${esc(agent.en || '')}</span></div>
        <h2 class="cv-insp__title">${esc(agent.name || '')}</h2>
        <p class="cv-insp__role">${esc(agent.role || agent.tagline || '')}</p>
        ${stage ? `<div class="cv-insp__stage"><span class="pill pill--outline pill--xs">阶段 0${esc(stage.no)} · ${esc(stage.verb)} ${esc(stage.label)}</span></div>` : ''}
      </div>
    </div>
    <div class="cv-insp__statusline">
      <span class="pill pill--${st.tone}">${icon(st.icon, 12)} ${st.label}</span>
      ${prompt ? `<span class="pill pill--muted">v${esc(prompt.version ?? '—')}</span>` : ''}
      ${quality ? `<span class="pill pill--${qualityTone}">${icon('shield', 12)} ${qualityLabel}${quality.score != null ? ` · ${esc(quality.score)}` : ''}</span>` : ''}
      ${agent.is_next ? `<span class="pill pill--cinnabar">${icon('target', 12)} 下一步</span>` : ''}
    </div>
    ${staleReasons.length ? `<div class="cv-insp__alert cv-insp__alert--stale">${icon('alert', 14)}<div><b>为什么待重算</b><ul>${staleReasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul></div></div>` : ''}
    ${affected ? `<div class="cv-insp__alert cv-insp__alert--change">${icon('branch', 14)}<div><b>${esc(open.id)} 影响范围内</b><span>重算此节点后，变更进度会自动更新。</span></div></div>` : ''}
    ${st.key === 'locked' && missing.length ? `<div class="cv-insp__alert cv-insp__alert--locked">${icon('lock', 14)}<div><b>还缺上游</b><span>${missing.map((m) => `${esc(m.id)} ${esc(m.name)}`).join('、')} 尚未生成；按 立 → 绘 → 造 → 守 → 炼 顺序先补齐上游，再回来生成。</span></div></div>` : ''}
    <dl class="cv-insp__meta">
      <div><dt>当前版本</dt><dd>${prompt ? `v${esc(prompt.version ?? '—')}${agent.status === 'fresh' ? ' · 最新' : ''}` : '尚未生成'}</dd></div>
      <div><dt>Token 预算</dt><dd>${prompt ? `${fmtNumber(prompt.tokens || 0)} / ${fmtNumber(prompt.budget || 0)}` : '—'}</dd></div>
      <div><dt>生成来源</dt><dd>${prompt ? esc(source.label || (source.ai ? 'DeepSeek 增强' : '本地规则引擎')) : '—'}</dd></div>
      ${generatedAt ? `<div><dt>生成时间</dt><dd>${esc(fmtDateTime(generatedAt))}</dd></div>` : ''}
      <div><dt>详细档位</dt><dd>${prompt ? esc(prompt.detail_label || prompt.detail || '标准') : '—'}</dd></div>
      <div><dt>质检得分</dt><dd>${quality?.score != null ? `${esc(quality.score)} / 100` : '—'}</dd></div>
    </dl>
    ${hasCache ? `<div class="cv-insp__section cv-insp__cache" data-insp-cache data-cache-aligned="${cacheOk ? '1' : '0'}" data-cache-key="${esc(cacheKey)}" data-cache-chars="${esc(String(cacheChars))}">
      <span class="context-label">${icon('link', 12)} 共享缓存前缀</span>
      <div class="cv-insp__cache-card${cacheOk ? '' : ' is-warn'}">
        <div class="cv-insp__cache-top">
          <span class="cache-chip cache-chip--${cacheOk ? 'ok' : cachePending ? 'muted' : 'warn'}" data-insp-cache-chip>${icon(cacheOk ? 'check' : cacheStaleUpgrade || cacheKeyMismatch ? 'alert' : 'link', 11)} 前缀 ${esc(fmtInt(cachePrefix))} tok · ${cacheOk ? '已对齐' : cachePending ? '待生成' : '待对齐'}</span>
          ${canvasCache ? `<span class="cv-insp__cache-state">对齐 ${esc(String(cacheAlignedCount))}/${esc(String(cacheAgentsCount))}${cacheOk ? '' : ' · 待重算'}</span>` : ''}
        </div>
        <code class="cv-insp__cache-key" title="共享缓存键：${esc(cacheKey || '—')}">${esc(cacheKey || '—')}</code>
        <dl class="cv-insp__cache-meta">
          <div><dt>前缀 token</dt><dd>${esc(fmtInt(cachePrefix))}</dd></div>
          <div><dt>前缀字符</dt><dd>${cacheChars ? esc(fmtInt(cacheChars)) : '—'}</dd></div>
          <div><dt>版本匹配</dt><dd>${cacheEntry ? (cacheEntry.matches ? '已匹配' : '未匹配') : (promptCache ? 'cacheable' : '—')}</dd></div>
          <div><dt>档位 / 布局</dt><dd>${esc(canvasCache?.detail || promptCache?.detail || 'standard')} · ${esc(promptCache?.layout || canvasCache?.layout || 'zc-cache-v1')}</dd></div>
        </dl>
        ${cacheStaleUpgrade
    ? `<p class="cv-insp__cache-warn" data-cache-upgrade>${icon('alert', 12)} 提示词版式已升级（新增共享缓存前缀），建议重新生成本节点。</p>`
    : cacheKeyMismatch
      ? `<p class="cv-insp__cache-warn" data-cache-mismatch>${icon('alert', 12)} 当前前缀键与最新缓存键不一致，建议重新生成本节点。</p>`
      : `<p class="cv-insp__cache-note">${icon('info', 12)} 本节点提示词以共享前缀开头；AI 执行时命中前缀的输入 token 可按缓存折扣计费。</p>`}
      </div>
    </div>` : ''}
    ${tools.length || knowledge.length ? `<div class="cv-insp__section">
      <span class="context-label">能力与知识</span>
      <div class="cv-insp__caps">
        ${tools.length ? `<div class="cv-cap-row"><span class="cv-cap-row__label">${icon('wrench', 12)} 可调用工具</span><div class="cv-cap-row__tags">${tools.map((t) => `<span class="tag tag--soft" title="${esc(t.key || '')}">${esc(t.label || t.key || '')}</span>`).join('')}</div></div>` : ''}
        ${knowledge.length ? `<div class="cv-cap-row"><span class="cv-cap-row__label">${icon('book', 12)} 知识范围</span><div class="cv-cap-row__tags">${knowledge.map((t) => `<span class="tag tag--outline" title="${esc(t.key || '')}">${esc(t.label || t.key || '')}</span>`).join('')}</div></div>` : ''}
      </div>
    </div>` : ''}
    <div class="cv-insp__section">
      <span class="context-label">上下游依赖</span>
      <div class="cv-insp__deps">
        <div class="cv-dep-row"><span class="cv-dep-row__label">${icon('arrow-right', 12)} 读取上游</span>${deps.length ? `<div class="dep-chips">${deps.map((d) => `<button type="button" class="dep-chip" data-action="select-node" data-agent-key="${esc(d.key)}"><span class="dep-chip__id">${esc(d.id)}</span>${esc(d.name)}<span class="cv-dep-state cv-dep-state--${esc(d.status)}">${statusMeta(d.status).label}</span></button>`).join('')}</div>` : '<p class="muted cv-insp__none">根工序：不读取上游提示词，直接读取脱敏后的项目档案。</p>'}</div>
        <div class="cv-dep-row"><span class="cv-dep-row__label">${icon('arrow-left', 12)} 被下游读取</span>${dependents.length ? `<div class="dep-chips">${dependents.map((d) => `<button type="button" class="dep-chip dep-chip--light" data-action="select-node" data-agent-key="${esc(d.key)}"><span class="dep-chip__id">${esc(d.id)}</span>${esc(d.name)}<span class="cv-dep-state cv-dep-state--${esc(d.status)}">${statusMeta(d.status).label}</span></button>`).join('')}</div>` : '<p class="muted cv-insp__none">终端工序：产出直接进入交付包与复盘。</p>'}</div>
      </div>
    </div>
    ${agent.tagline ? `<blockquote class="cv-insp__quote">${icon('quote', 13)}<span>${esc(agent.tagline)}</span></blockquote>` : ''}
    <div class="cv-insp__actions">
      <button type="button" class="btn btn--primary btn--sm" data-action="go-agent" data-agent-key="${esc(agent.key)}">${icon('book', 14)}<span>查看提示词</span></button>
      ${hasPrompt
        ? `<button type="button" class="btn btn--ghost btn--sm" data-action="execute-agent" data-agent-key="${esc(agent.key)}" data-agent-name="${esc(agent.name)}" data-agent-glyph="${esc(agent.glyph || '')}">${icon('spark', 14)}<span>用 AI 执行</span></button>`
        : ''}
      ${canGenerate
        ? `<button type="button" class="btn btn--ghost btn--sm" data-action="generate-one" data-agent-key="${esc(agent.key)}">${icon(agent.status === 'ready' ? 'spark' : 'refresh', 14)}<span>${actionLabel}</span></button>`
        : `<button type="button" class="btn btn--ghost btn--sm" disabled title="上游尚未就绪，补齐后再生成">${icon('lock', 14)}<span>等待上游</span></button>`}
    </div>
    <p class="cv-insp__foot">${icon('info', 12)} 生成会新建版本并写入运行记录；旧版本仍可在流水线的「版本历史」中回看。</p>
  </div>`;
}

export function render(ctx, data) {
  const canvas = data?.canvas;
  if (!store.detail?.project || !canvas) return noProjectState({ meta: store.meta });
  const selectedKey = ensureSelection(canvas);
  const selected = agentByKey(canvas, selectedKey);
  return `<div class="view-canvas" data-canvas-view>
    ${renderHead(ctx, canvas)}
    ${renderNext(ctx, canvas)}
    ${renderStats(canvas)}
    ${renderLegend(canvas)}
    <div class="cv-layout">
      ${renderBoard(canvas, selected ? selectedKey : null)}
      <aside class="cv-inspector" id="cv-inspector" aria-label="节点检查器" aria-live="polite">
        ${renderInspector(ctx, canvas, selected ? selectedKey : null)}
      </aside>
    </div>
  </div>`;
}

/* --------------------------------- 连线绘制 -------------------------------- */

function edgePath(x1, y1, x2, y2) {
  const dx = Math.max(32, Math.abs(x2 - x1) * 0.42);
  const dy = Math.abs(y2 - y1);
  const lift = Math.min(64, 12 + dy * 0.16);
  if (x2 >= x1) {
    return `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${y1.toFixed(1)}, ${(x2 - dx).toFixed(1)} ${y2.toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
  }
  // 回指（跨阶段引用里少见）：从上方绕行，避免穿过节点
  return `M ${x1.toFixed(1)} ${y1.toFixed(1)} C ${(x1 + dx).toFixed(1)} ${(y1 - lift).toFixed(1)}, ${(x2 - dx).toFixed(1)} ${(y2 - lift).toFixed(1)}, ${x2.toFixed(1)} ${y2.toFixed(1)}`;
}

export function drawEdges(root = document) {
  const view = root.querySelector?.('[data-canvas-view]') || root;
  const board = view?.querySelector?.('#cv-board');
  const svg = view?.querySelector?.('#cv-edges');
  if (!board || !svg) return;
  const canvas = readCanvasCache(state.projectId) || null;
  if (!canvas) return;
  const edges = (canvas.edges || []).filter((e) => state.showExtra || e.kind !== 'extra');
  const rect = board.getBoundingClientRect();
  const W = Math.max(1, Math.ceil(board.scrollWidth));
  const H = Math.max(1, Math.ceil(board.scrollHeight));
  svg.setAttribute('width', String(W));
  svg.setAttribute('height', String(H));
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  // 只量画布内的节点：移动端折叠列表里的同 key 节点是 display:none，几何为 0
  const nodeEls = new Map();
  board.querySelectorAll('[data-cv-node]').forEach((el) => {
    nodeEls.set(el.dataset.agentKey, el);
  });
  let html = `<defs>
    <marker id="cv-arrow-spine" viewBox="0 0 10 10" refX="8.4" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0.8L9 5L0 9.2z" fill="#2f6b5a"/></marker>
    <marker id="cv-arrow-extra" viewBox="0 0 10 10" refX="8.4" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0.8L9 5L0 9.2z" fill="#b78a3c"/></marker>
  </defs>`;
  let count = 0;
  for (const e of edges) {
    const a = nodeEls.get(e.from);
    const b = nodeEls.get(e.to);
    if (!a || !b) continue;
    const ra = a.getBoundingClientRect();
    const rb = b.getBoundingClientRect();
    if (!ra.width || !rb.width) continue;
    const x1 = ra.right - rect.left;
    const y1 = ra.top + ra.height / 2 - rect.top;
    const x2 = rb.left - rect.left - 2;
    const y2 = rb.top + rb.height / 2 - rect.top;
    const kind = e.kind === 'extra' ? 'extra' : 'spine';
    const d = edgePath(x1, y1, x2, y2);
    const midX = (x1 + x2) / 2;
    const midY = (y1 + y2) / 2;
    html += `<path class="cv-edge cv-edge--${kind}" data-edge-from="${esc(e.from)}" data-edge-to="${esc(e.to)}" data-edge-kind="${kind}" d="${d}" fill="none" marker-end="url(#cv-arrow-${kind})"><title>${esc(`${e.from_id || e.from} → ${e.to_id || e.to}${e.label ? ` · ${e.label}` : ''}`)}</title></path>`;
    count += 1;
  }
  svg.innerHTML = html;
  svg.dataset.edgeCount = String(count);
  state.edgesDrawn = true;
  applyHighlight(view, state.hoverKey || state.selectedKey);
}

function applyHighlight(root, key) {
  const view = root.querySelector?.('[data-canvas-view]') || root;
  if (!view) return;
  const canvas = readCanvasCache(state.projectId) || null;
  if (!canvas) return;
  const agent = key ? agentByKey(canvas, key) : null;
  const related = new Set();
  if (agent) {
    related.add(agent.key);
    (agent.deps || []).forEach((k) => related.add(k));
    (agent.dependents || []).forEach((k) => related.add(k));
  } else if (key) {
    related.add(key);
  }
  view.querySelectorAll('[data-cv-node]').forEach((el) => {
    const k = el.dataset.agentKey;
    const isSel = k === state.selectedKey;
    el.classList.toggle('is-selected', isSel);
    el.setAttribute('aria-pressed', isSel ? 'true' : 'false');
    el.classList.toggle('is-related', !!key && related.has(k) && !isSel);
    el.classList.toggle('is-dim', !!key && !related.has(k));
  });
  view.querySelectorAll('.cv-edge').forEach((p) => {
    const from = p.dataset.edgeFrom;
    const to = p.dataset.edgeTo;
    if (!key) {
      p.classList.remove('is-hot', 'is-in', 'is-dim');
      return;
    }
    const hot = from === key || to === key;
    p.classList.toggle('is-hot', hot);
    p.classList.toggle('is-in', hot && to === key);
    p.classList.toggle('is-dim', !hot);
  });
}

function scheduleEdges(root) {
  cancelAnimationFrame(state.raf);
  state.raf = requestAnimationFrame(() => {
    try { drawEdges(root); } catch { /* 几何失败不阻塞交互 */ }
  });
}

/* --------------------------------- 局部更新 -------------------------------- */

function paintInspector(root, canvas, key) {
  const insp = root.querySelector('#cv-inspector');
  if (!insp) return;
  // 保持滚动位置：只替换内容
  const scrollTop = insp.scrollTop;
  insp.innerHTML = renderInspector(null, canvas, key || null);
  insp.scrollTop = scrollTop;
}

function selectNode(ctx, root, key, { scroll = true } = {}) {
  const canvas = readCanvasCache(state.projectId) || null;
  if (!canvas) return;
  const list = allAgents(canvas);
  if (key && !list.some((a) => a.key === key)) return;
  state.selectedKey = key || null;
  state.focusInspector = !!key;
  paintInspector(root, canvas, key);
  applyHighlight(root, key || state.hoverKey || null);
  if (window.innerWidth <= 767 && key && scroll) {
    const insp = root.querySelector('#cv-inspector');
    if (insp) setTimeout(() => { try { insp.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch { /* ignore */ } }, 40);
  }
  // 同步地址，便于刷新后回到同一节点（不触发重渲染）
  try {
    const base = routeHashForCanvas();
    if (base && window.location.hash.startsWith('#/canvas')) {
      history.replaceState(null, '', base);
    }
  } catch { /* ignore */ }
}

function routeHashForCanvas() {
  return null;
}

function setHover(root, key) {
  if (state.hoverKey === key) return;
  state.hoverKey = key;
  applyHighlight(root, key || state.selectedKey || null);
}

/* --------------------------------- 动作 ---------------------------------- */

function currentCanvas() {
  return readCanvasCache(state.projectId) || null;
}

async function refreshCanvas(ctx) {
  await ctx.refresh({ rerender: false });
  emitProjectAndRuns('canvas');
  await ctx.rerender();
}

async function doGenerateOne(ctx, root, key, button) {
  const id = store.currentId;
  const canvas = currentCanvas();
  const agent = canvas ? agentByKey(canvas, key) : null;
  if (!id || !key) return;
  try {
    await runBusy(button, async () => {
      try {
        const res = await api.generateAgent(id, key, { use_ai: null, trigger: 'canvas' });
        await refreshCanvas(ctx);
        const g = res.generation || {};
        toast(`${agent?.id || ''} ${agent?.name || '提示词'} 已生成 v${g.version ?? res.prompt?.version ?? ''}`, { type: 'success', title: '落笔完成', duration: 3200 });
        if (res.change) {
          toast(res.change.status === 'resolved' ? `变更 ${res.change.id} 已闭环 ✓` : `变更 ${res.change.id} 仍待处理（剩余 ${res.change.remaining?.length ?? 0} 条）`, { type: res.change.status === 'resolved' ? 'success' : 'info' });
        }
      } catch (e) {
        if (e?.code === 'DEPS_MISSING') {
          const miss = e.details?.missing_deps || [];
          toast(`上游尚未就绪：${miss.join('、') || '请先补齐上游'}`, { type: 'warning', title: '还不能生成', duration: 4200 });
        } else {
          errorToast(e, '生成失败，请稍后重试');
        }
      }
    }, { busyText: '正在落笔…' });
  } finally {
    /* runBusy 自行恢复按钮 */
  }
}

async function doGenerateAll(ctx, root, button) {
  const id = store.currentId;
  const canvas = currentCanvas();
  if (!id || !canvas) return;
  const prog = canvas.progress || {};
  const total = prog.total || 13;
  const generated = prog.generated ?? 0;
  if (generated > 0) {
    const ok = await confirmDialog({
      title: '全部重算？',
      kicker: 'RECALCULATE ALL',
      message: `<p>将按 立 → 绘 → 造 → 守 → 炼 顺序重算全部 <b>${total}</b> 道工序（已有 ${generated} 条提示词，空节点会沿上游补齐）。</p><p>每条提示词都会<b>升级版本号</b>，旧版归档；过程会写入运行记录${canvas.changes?.open ? `，并继续推进待闭环变更 ${esc(canvas.changes.open.id)}` : ''}。</p><p>过程中请勿关闭页面。</p>`,
      confirmLabel: '开始全部重算',
      cancelLabel: '再想想',
    });
    if (!ok) return;
  }
  const overlay = showBatchOverlay({
    title: generated === 0 ? '正在落笔全链路' : '正在重算全链路',
    subtitle: '按 立 · 绘 · 造 · 守 · 炼 执行顺序串行生成；完成后自动刷新画布与运行记录。',
    count: total,
  });
  try {
    const res = await api.generateAll(id, { use_ai: null, trigger: 'canvas' });
    await ctx.refresh({ rerender: false });
    overlay.close();
    emitProjectAndRuns('canvas');
    await ctx.rerender();
    const count = res.generated?.length || 0;
    const skipped = res.skipped || [];
    const failed = res.failed || [];
    if (count === 0 && skipped.length) {
      errorToast(new Error('没有可生成的条目'), '本次没有生成任何提示词');
    } else {
      toast(`已生成 ${count} 条提示词${skipped.length ? `，跳过 ${skipped.length} 条` : ''}${failed.length ? `，失败 ${failed.length} 条` : ''}`, { type: failed.length ? 'error' : 'success', title: '生成完成', duration: 3600 });
      await showRunResult({
        title: '全链路生成完成',
        generated: res.generated || [],
        skipped,
        failed,
        change: res.change || null,
        run: res.run || null,
        note: runResultNote({ res, remaining: skipped }),
      });
      await ctx.rerender();
    }
  } catch (e) {
    overlay.close();
    errorToast(e, '全部重算失败，请稍后重试');
  }
}

async function doRecalcTodo(ctx, root, button) {
  const id = store.currentId;
  const canvas = currentCanvas();
  if (!id) return;
  if (!hasTodo(canvas)) {
    toast('没有待办需要重算：当前提示词均为最新，也没有待处理变更。', { type: 'info', title: '暂无待办', duration: 3200 });
    return;
  }
  const open = canvas.changes?.open;
  const stale = canvas.progress?.stale || 0;
  const overlay = showBatchOverlay({
    title: open ? `正在推进变更 ${open.id}` : '正在重算过期待办',
    subtitle: `只重算 ${stale + (open?.remaining?.length || 0)} 条受影响的提示词，不补生成空节点；完成后自动刷新。`,
    count: Math.max(1, stale || open?.remaining?.length || 1),
  });
  try {
    const res = await api.recalculate(id, { use_ai: null, trigger: 'canvas' });
    await ctx.refresh({ rerender: false });
    overlay.close();
    if (res?.nothing_to_do) {
      await ctx.rerender();
      toast('没有待办需要重算：当前提示词均为最新。', { type: 'info', title: '暂无待办' });
      return;
    }
    emitProjectAndRuns('canvas');
    await ctx.rerender();
    const gen = res.generated || [];
    const skipped = res.skipped || [];
    const failed = res.failed || [];
    const remaining = res.remaining || [];
    toast(`重算完成：生成 ${gen.length} 条${skipped.length ? `，跳过 ${skipped.length} 条` : ''}${failed.length ? `，失败 ${failed.length} 条` : ''}`, { type: failed.length ? 'error' : 'success', title: '待办已重算', duration: 3600 });
    await showRunResult({
      title: open ? (res.change?.status === 'resolved' || (!res.change && !remaining.length) ? '变更已闭环' : '变更部分闭环') : '待办已重算',
      kicker: 'RECALCULATION REPORT',
      generated: gen,
      skipped,
      failed,
      change: res.change || null,
      run: res.run || null,
      note: runResultNote({ res, remaining }),
    });
    await ctx.rerender();
  } catch (e) {
    overlay.close();
    errorToast(e, '重算待办失败，请稍后重试');
  }
}

/* --------------------------------- 挂载 ---------------------------------- */

function bindRuntime(root) {
  if (state.resizeBound) return;
  state.resizeBound = true;
  const onResize = () => {
    if (store.route?.view !== 'canvas') return;
    const r = document.querySelector('[data-canvas-view]');
    if (r) scheduleEdges(r);
  };
  window.addEventListener('resize', onResize);
  if (typeof ResizeObserver !== 'undefined') {
    state.ro = new ResizeObserver(() => {
      if (store.route?.view !== 'canvas') return;
      const r = document.querySelector('[data-canvas-view]');
      if (r) scheduleEdges(r);
    });
  }
}

export function mount(ctx, root, data) {
  const canvas = data?.canvas;
  if (!canvas) return;
  const viewEl = root.querySelector('[data-canvas-view]') || root;
  bindRuntime();
  if (state.ro) {
    state.ro.disconnect();
    const board = viewEl.querySelector('#cv-board');
    if (board) state.ro.observe(board);
  }
  scheduleEdges(viewEl);
  if (document.fonts?.ready) {
    document.fonts.ready.then(() => { if (store.route?.view === 'canvas') scheduleEdges(viewEl); }).catch(() => {});
  }

  // 节点选择：局部更新检查器，不重新拉取画布
  viewEl.addEventListener('click', async (ev) => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const btn = target.closest('[data-action]');
    const action = btn?.dataset.action || '';
    if (action === 'select-node') {
      ev.preventDefault();
      selectNode(ctx, viewEl, btn.dataset.agentKey || null);
      return;
    }
    if (action === 'select-none') {
      ev.preventDefault();
      state.selectedKey = null;
      state.focusInspector = false;
      paintInspector(viewEl, currentCanvas(), null);
      applyHighlight(viewEl, state.hoverKey || null);
      return;
    }
    if (action === 'toggle-extra') {
      ev.preventDefault();
      return;
    }
    if (action === 'generate-one') {
      ev.preventDefault();
      await doGenerateOne(ctx, viewEl, btn.dataset.agentKey || state.selectedKey, btn);
      return;
    }
    if (action === 'generate-all') {
      ev.preventDefault();
      await doGenerateAll(ctx, viewEl, btn);
      return;
    }
    if (action === 'recalc-todo') {
      ev.preventDefault();
      await doRecalcTodo(ctx, viewEl, btn);
      return;
    }
  });

  // 显示跨阶段引用开关
  viewEl.querySelector('[data-cv-toggle-extra]')?.addEventListener('change', (ev) => {
    state.showExtra = !!ev.target.checked;
    scheduleEdges(viewEl);
    applyHighlight(viewEl, state.hoverKey || state.selectedKey || null);
  });

  // 悬停 / 聚焦高亮
  const hoverIn = (ev) => {
    const node = ev.target instanceof Element ? ev.target.closest('[data-cv-node]') : null;
    setHover(viewEl, node ? node.dataset.agentKey : null);
  };
  const hoverOut = () => setHover(viewEl, null);
  viewEl.addEventListener('mouseover', hoverIn);
  viewEl.addEventListener('mouseout', (ev) => {
    const from = ev.target instanceof Element ? ev.target.closest('[data-cv-node]') : null;
    const to = ev.relatedTarget instanceof Element ? ev.relatedTarget.closest('[data-cv-node]') : null;
    if (!to) hoverOut();
    else if (from !== to) setHover(viewEl, to.dataset.agentKey || null);
  });
  viewEl.addEventListener('focusin', (ev) => {
    const node = ev.target instanceof Element ? ev.target.closest('[data-cv-node]') : null;
    if (node) setHover(viewEl, node.dataset.agentKey || null);
  });
  viewEl.addEventListener('focusout', (ev) => {
    const node = ev.target instanceof Element ? ev.target.closest('[data-cv-node]') : null;
    if (node && !viewEl.contains(ev.relatedTarget)) setHover(viewEl, null);
  });

  // 从流水线/助手回来时：若 URL 带 agent 参数，保持选中；否则沿用上次选中
  const wanted = store.route?.query?.agent;
  if (wanted && allAgents(canvas).some((a) => a.key === wanted) && state.selectedKey !== wanted) {
    state.selectedKey = wanted;
    paintInspector(viewEl, canvas, wanted);
    applyHighlight(viewEl, wanted);
  }
}

export { state as canvasState };
