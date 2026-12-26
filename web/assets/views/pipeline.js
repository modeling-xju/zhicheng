/**
 * views/pipeline.js — 提示词流水线 + 阅读器（产品核心）。
 * 左：五阶段刻度；中：Agent 列表（按阶段分组）；右：阅读器（Markdown / 原文 / 质检 / 依赖 / 快速反馈）。
 */
import { api, ApiError } from '../api.js';
import { store } from '../store.js';
import { icon, glyphSeal } from '../icons.js';
import {
  esc, toast, errorToast, confirmDialog, openModal, openDrawer, copyWithButton,
  downloadBlob, runBusy, fmtDateTime, fmtRelative, fmtNumber, spinner,
} from '../ui.js';
import { renderMarkdown } from '../markdown.js';
import {
  resolveNextAction, agentStatusMeta, qualityMeta, stageStats, stageEnglish,
  fmtTokens, fmtDuration, noProjectState,
} from '../view-utils.js';
import { cacheBandHtml, agentCacheChip, promptCacheChip } from '../cacheui.js';
import { emitProjectChanged, emitRunsChanged } from '../events.js';
import { showRunResult, runResultNote } from '../runflow.js';

const uiState = {
  mode: 'read', // read | raw
  lastKey: null,
  feedbackDraft: { rating: 0, outcome: '', tags: new Set(), comment: '', error: '' },
};

function allAgents(detail) {
  return detail?.stages?.flatMap((s) => s.agents || []) || [];
}

function findAgent(detail, key) {
  return allAgents(detail).find((a) => a.key === key) || null;
}

function stageOfAgent(detail, key) {
  return (detail?.stages || []).find((s) => (s.agents || []).some((a) => a.key === key)) || null;
}

function defaultAgentKey(detail) {
  const agents = allAgents(detail);
  if (!agents.length) return '';
  const na = resolveNextAction(detail);
  if (na.agentKey && agents.some((a) => a.key === na.agentKey)) return na.agentKey;
  const pick = agents.find((a) => a.is_next) || agents.find((a) => a.status === 'stale') || agents.find((a) => a.status === 'ready');
  if (pick) return pick.key;
  return agents[0].key;
}

function resolveKey(ctx, detail) {
  // 兼容 #/pipeline/<key> 与 #/pipeline?agent=<key>（画布 / 助手跳转使用）
  const sub = store.route.sub || store.route.query?.agent || '';
  if (sub) {
    const a = findAgent(detail, sub);
    if (a) return a.key;
  }
  return defaultAgentKey(detail);
}

/** 工具链 / 知识输入：优先项目详情里的 agent，再回退 /api/meta 的 agents。 */
function agentMetaInfo(key) {
  const m = store.meta || {};
  const list = m.agents;
  let def = null;
  if (Array.isArray(list)) def = list.find((a) => a && a.key === key) || null;
  else if (list && typeof list === 'object') def = list[key] || null;
  return def || {};
}

function agentTooling(agent) {
  const def = agentMetaInfo(agent.key);
  const tools = Array.isArray(agent.tools) && agent.tools.length ? agent.tools : (def.tools || []);
  const knowledge = Array.isArray(agent.knowledge) && agent.knowledge.length ? agent.knowledge : (def.knowledge || []);
  return { tools, knowledge };
}

/** 旧接口可能只回 run_id；统一成 runflow 可渲染的轻量 run 对象。 */
function runInfoOf(res, { kind, trigger, generated = [], skipped = [], failed = [] } = {}) {
  if (res?.run && typeof res.run === 'object') return res.run;
  if (!res?.run_id) return null;
  return {
    id: res.run_id,
    kind: res.kind || kind || 'generate_all',
    trigger: res.trigger || trigger || 'pipeline',
    counts: res.run?.counts || { generated: generated.length, skipped: skipped.length, failed: failed.length, total: generated.length + skipped.length + failed.length },
  };
}

export async function load(ctx) {
  const detail = store.detail;
  const id = store.currentId;
  if (!detail?.project || !id) return { key: '', prompt: null, promptErr: null };
  const key = resolveKey(ctx, detail);
  let prompt = null;
  let promptErr = null;
  const agent = key ? findAgent(detail, key) : null;
  if (key) {
    // 未生成的工序在 detail 里没有 prompt 摘要：直接按“未生成”处理，避免一次必然 404 的请求
    if (!agent?.prompt) {
      promptErr = 'not_generated';
    } else {
      try {
        prompt = await api.getPrompt(id, key);
      } catch (e) {
        if (e instanceof ApiError && e.code === 'PROMPT_NOT_GENERATED') promptErr = 'not_generated';
        else promptErr = e.message || '提示词读取失败';
      }
    }
  }
  return { key, prompt, promptErr };
}

/* ------------------------------- 批量生成遮罩 ------------------------------ */

const BATCH_LINES = [
  '正在铺纸，请稍候……',
  '研读项目档案与脱敏上下文……',
  '按 立 · 绘 · 造 · 守 · 炼 顺序落笔……',
  '做结构、追溯与预算自检……',
  '收笔归档，刷新版本……',
];

function showBatchOverlay({ title = '正在落笔', subtitle = '按执行顺序生成提示词，过程中请勿关闭页面。', count = 13 } = {}) {
  const host = document.getElementById('overlay-root') || document.body;
  const el = document.createElement('div');
  el.className = 'batch-overlay';
  el.setAttribute('role', 'status');
  el.setAttribute('aria-live', 'polite');
  el.innerHTML = `<div class="batch-overlay__sheet">
    <div class="batch-overlay__seal">${icon('spark', 26)}</div>
    <span class="kicker kicker--cinnabar">WRITING IN PROGRESS</span>
    <h2 class="batch-overlay__title">${esc(title)}</h2>
    <p class="batch-overlay__sub" data-batch-sub>${esc(subtitle)}</p>
    <div class="batch-overlay__bar"><span data-batch-bar></span></div>
    <p class="batch-overlay__step"><span data-batch-step>${esc(BATCH_LINES[0])}</span><span class="batch-overlay__count">0 / ${count}</span></p>
    <p class="batch-overlay__hint">${icon('info', 13)} 生成完成后会自动刷新提示词、版本与质检结果。</p>
  </div>`;
  host.appendChild(el);
  let i = 0;
  const tick = setInterval(() => {
    i = Math.min(i + 1, count - 1);
    const bar = el.querySelector('[data-batch-bar]');
    const step = el.querySelector('[data-batch-step]');
    const cnt = el.querySelector('.batch-overlay__count');
    if (bar) bar.style.width = `${Math.max(6, Math.round(((i + 0.5) / count) * 92))}%`;
    if (step) step.textContent = BATCH_LINES[Math.min(i, BATCH_LINES.length - 1)];
    if (cnt) cnt.textContent = `${i} / ${count}`;
  }, 520);
  const bar = el.querySelector('[data-batch-bar]');
  if (bar) bar.style.width = '6%';
  return {
    update({ title: t, subtitle: s } = {}) {
      if (t) el.querySelector('.batch-overlay__title').textContent = t;
      if (s) el.querySelector('[data-batch-sub]').textContent = s;
    },
    close() {
      clearInterval(tick);
      el.classList.add('is-leaving');
      setTimeout(() => el.remove(), 180);
    },
  };
}

function showBatchResult({ title = '生成完成', generated = [], skipped = [], failed = [], change = null, note = '' }) {
  const rows = [];
  for (const g of generated) {
    rows.push(`<li class="result-row result-row--ok">
      <span class="result-row__icon">${icon('check-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(g.id || '')} ${esc(g.name || '')}</b><span>v${g.version ?? '—'} · ${fmtTokens(g.tokens)} tokens${g.quality?.status ? ` · 质检 ${g.quality.status === 'pass' ? '通过' : g.quality.status === 'warn' ? '有提醒' : '未通过'}` : ''}</span></span>
    </li>`);
  }
  for (const s of skipped) {
    rows.push(`<li class="result-row result-row--skip">
      <span class="result-row__icon">${icon('alert-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(s.id || '')} ${esc(s.name || '')}</b><span>已跳过：${esc(s.reason || '上游未就绪')}</span></span>
    </li>`);
  }
  for (const f of failed) {
    rows.push(`<li class="result-row result-row--fail">
      <span class="result-row__icon">${icon('x-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(f.id || f.agent_key || '')} ${esc(f.name || '')}</b><span>${esc(f.error || f.message || '生成失败')}</span></span>
    </li>`);
  }
  const body = `<div class="batch-result">
    <div class="batch-result__summary">
      <span class="pill pill--dai">${icon('check-circle', 12)} 生成 ${generated.length} 条</span>
      ${skipped.length ? `<span class="pill pill--gold">${icon('alert-circle', 12)} 跳过 ${skipped.length} 条</span>` : ''}
      ${failed.length ? `<span class="pill pill--cinnabar">${icon('x-circle', 12)} 失败 ${failed.length} 条</span>` : ''}
      ${change ? `<span class="pill pill--${change.status === 'resolved' ? 'dai' : 'cinnabar'}">${icon('branch', 12)} ${esc(change.id)} ${change.status === 'resolved' ? '已闭环' : '仍待处理'}</span>` : ''}
    </div>
    ${note ? `<p class="batch-result__note">${icon('info', 13)} ${esc(note)}</p>` : ''}
    ${rows.length ? `<ul class="result-list">${rows.join('')}</ul>` : '<p class="muted">本次没有生成任何条目。</p>'}
  </div>`;
  return openModal({
    title,
    kicker: 'GENERATION REPORT',
    subtitle: '版本已归档；如需回看旧版，可在阅读器的「版本历史」中查看。',
    body,
    size: 'md',
    actions: [{ label: '知道了', variant: 'primary', value: true }],
  });
}

/* --------------------------------- 渲染 ---------------------------------- */

function renderHeader(ctx, detail) {
  const prog = detail.progress || {};
  const gen = prog.generated ?? 0;
  const total = prog.total ?? 13;
  const open = detail.changes?.open;
  return `<header class="view-head">
    <div>
      <div class="view-head__kicker"><span class="kicker">PROMPT PIPELINE</span><span class="rule rule--short"></span><span class="kicker kicker--muted">提示词流水线</span></div>
      <h1 class="view-head__title">提示词流水线</h1>
      <p class="view-head__desc">十三道工序按 立 · 绘 · 造 · 守 · 炼 串行落笔：每一条都绑定当前档案、上游版本与质检规则；档案一变，受影响的下游会自动标记为待重算。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('layers', 13)} 已生成 <b>${gen}</b> / ${total}</span>
        <span class="meta-line">${icon('shield', 13)} 质检通过 <b>${allAgents(detail).filter((a) => a.prompt?.quality?.status === 'pass').length}</b></span>
        <span class="meta-line">${icon('history', 13)} 共 ${allAgents(detail).reduce((n, a) => n + (a.prompt?.version || 0), 0)} 个历史版本</span>
        ${open ? `<span class="meta-line meta-line--alert">${icon('alert', 13)} 变更 ${esc(open.id)} 待闭环</span>` : ''}
      </div>
    </div>
    <div class="view-head__actions">
      ${open ? `<button type="button" class="btn btn--ghost" data-action="regen-change" data-change-id="${esc(open.id)}">${icon('branch', 15)}<span>按影响顺序重生成（${open.remaining?.length ?? 0}）</span></button>` : ''}
      <button type="button" class="btn btn--ghost" data-action="recalc-todo" title="按待办与过期状态重算，并登记一次运行">${icon('refresh', 15)}<span>重算待办</span></button>
      <button type="button" class="btn btn--primary" data-action="generate-all" ${gen === total && !open ? 'data-confirm="1"' : ''}>
        ${icon(gen === 0 ? 'spark' : 'refresh', 16)}<span>${gen === 0 ? '一键生成全流程' : gen === total ? '全部重生成' : '继续生成全部'}</span>
      </button>
    </div>
  </header>`;
}

function renderChangeBanner(ctx, detail) {
  const open = detail.changes?.open;
  if (!open) return '';
  const total = open.impacted?.length || open.total || 0;
  const done = open.resolved_count ?? 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  return `<div class="change-banner reveal">
    <div class="change-banner__icon">${icon('branch', 20)}</div>
    <div class="change-banner__body">
      <span class="kicker kicker--cinnabar">OPEN CHANGE · 待闭环变更</span>
      <p class="change-banner__text"><b>${esc(open.id)}</b> ${esc(open.summary || '')} — 影响 <b>${total}</b> 条提示词，已闭环 <b>${done}</b> 条。重生成受影响条目后会自动标记闭环。</p>
      <div class="change-banner__bar"><span style="width:${Math.max(2, pct)}%"></span></div>
    </div>
    <div class="change-banner__actions">
      <button type="button" class="btn btn--primary btn--sm" data-action="regen-change" data-change-id="${esc(open.id)}">${icon('refresh', 14)}<span>按影响顺序重生成</span></button>
      <button type="button" class="btn btn--quiet btn--sm" data-action="go-change" data-change-id="${esc(open.id)}">查看影响矩阵 ${icon('arrow-right', 13)}</button>
    </div>
  </div>`;
}

function renderStageRail(ctx, detail, activeKey, stageFilter) {
  const stages = detail.stages || [];
  const activeStage = stageOfAgent(detail, activeKey);
  return `<aside class="stage-rail" aria-label="阶段刻度">
    <div class="stage-rail__head">
      <span class="kicker">STAGES</span>
      <button type="button" class="stage-rail__all ${stageFilter ? '' : 'is-active'}" data-action="stage-filter" data-stage-key="">全部 05</button>
    </div>
    <ol class="stage-rail__list">
      ${stages.map((st) => {
        const s = stageStats(st);
        const isCurrent = activeStage && activeStage.key === st.key && !stageFilter;
        const isFilter = stageFilter === st.key;
        return `<li>
          <button type="button" class="stage-rail__item ${isFilter ? 'is-active' : ''} ${isCurrent ? 'is-current' : ''}" data-action="stage-filter" data-stage-key="${esc(st.key)}" aria-pressed="${isFilter}">
            <span class="stage-rail__no">0${st.no}</span>
            <span class="stage-rail__body">
              <span class="stage-rail__verb">${esc(st.verb)}</span>
              <span class="stage-rail__label">${esc(st.label)}</span>
              <span class="stage-rail__en">${esc(stageEnglish(st))}</span>
              <span class="stage-rail__bar"><span style="width:${Math.max(4, s.percent)}%"></span></span>
            </span>
            <span class="stage-rail__count">${s.generated}/${s.total}</span>
          </button>
        </li>`;
      }).join('')}
    </ol>
    <div class="stage-rail__foot">
      <span class="kicker kicker--muted">LEGEND</span>
      <span class="legend-item"><i class="dot-status dot-status--fresh"></i>最新</span>
      <span class="legend-item"><i class="dot-status dot-status--stale"></i>待重算</span>
      <span class="legend-item"><i class="dot-status dot-status--ready"></i>可生成</span>
      <span class="legend-item"><i class="dot-status dot-status--locked"></i>待上游</span>
    </div>
  </aside>`;
}

function renderAgentList(ctx, detail, activeKey, stageFilter) {
  const stages = (detail.stages || []).filter((st) => !stageFilter || st.key === stageFilter);
  if (!stages.length) {
    return `<section class="agent-list"><div class="mini-empty">${icon('filter', 18)}<p>这个阶段下没有工序。</p></div></section>`;
  }
  return `<section class="agent-list" aria-label="工序列表">
    ${stages.map((st) => {
      const s = stageStats(st);
      const generatedHere = (st.agents || []).some((a) => a.prompt);
      return `<div class="agent-group">
        <div class="agent-group__head">
          <div class="agent-group__title">
            <span class="agent-group__verb">${esc(st.verb)}</span>
            <span class="agent-group__name">0${st.no} · ${esc(st.label)}</span>
            <span class="agent-group__count">${s.generated}/${s.total}</span>
          </div>
          <button type="button" class="agent-group__gen" data-action="generate-stage" data-stage-key="${esc(st.key)}" ${generatedHere ? 'data-confirm="1"' : ''} title="生成本阶段全部可生成工序">
            ${icon('spark', 13)}<span>${generatedHere ? '重生成阶段' : '生成本阶段'}</span>
          </button>
        </div>
        <div class="agent-group__rows">
          ${(st.agents || []).map((a) => renderAgentRow(a, activeKey, detail.cache || null)).join('')}
        </div>
      </div>`;
    }).join('')}
  </section>`;
}

function renderAgentRow(a, activeKey, cache = null) {
  const sm = agentStatusMeta(a.status);
  const active = a.key === activeKey;
  const q = a.prompt?.quality;
  const qm = q ? qualityMeta(q.status) : null;
  let note = '';
  if (a.status === 'stale') {
    const reasons = a.stale_reasons || [];
    note = reasons.length ? reasons.slice(0, 2).join('；') : '上游或档案已更新，需重新生成';
  } else if (a.status === 'locked') {
    const miss = (a.missing_deps || []).map((k) => {
      const dep = allAgents(store.detail).find((x) => x.key === k);
      return dep ? dep.id : k;
    });
    note = miss.length ? `等待上游 ${miss.join('、')} 就绪` : '等待上游工序';
  } else if (a.prompt) {
    note = `v${a.prompt.version} · ${fmtTokens(a.prompt.tokens)} tokens${q ? ` · 质检 ${q.score}` : ''}`;
  } else {
    note = '上游已就绪，等待落笔';
  }
  return `<button type="button" class="agent-row ${active ? 'is-active' : ''} agent-row--${a.status}" data-action="open-agent" data-agent-key="${esc(a.key)}" aria-current="${active ? 'true' : 'false'}">
    <span class="agent-row__seal">${glyphSeal(a.glyph, { tone: a.status === 'stale' ? 'cinnabar' : a.status === 'locked' ? 'muted' : a.status === 'ready' ? 'outline' : 'ink', size: 'md' })}</span>
    <span class="agent-row__body">
      <span class="agent-row__top">
        <span class="agent-row__id">${esc(a.id)}</span>
        <span class="agent-row__name">${esc(a.name)}</span>
        ${a.is_next ? '<span class="agent-row__next">推荐下一步</span>' : ''}
      </span>
      <span class="agent-row__note agent-row__note--${a.status}">${a.status === 'fresh' && qm ? `<i class="note-dot note-dot--${qm.tone}"></i>` : ''}${esc(note)}</span>
      ${agentCacheChip(cache, a.key)}
    </span>
    <span class="agent-row__side">
      <span class="pill pill--${sm.tone} pill--xs">${icon(sm.icon, 11)} ${sm.label}</span>
      <span class="agent-row__chev">${icon('chevron-right', 14)}</span>
    </span>
  </button>`;
}

function renderPromptMeta(prompt, agent, detail = null) {
  const q = prompt.quality || {};
  const qm = qualityMeta(q.status || 'pass');
  const src = prompt.source || {};
  const isAi = src.ai && src.provider !== 'deterministic';
  let srcLabel = isAi ? 'DeepSeek 增强' : '本地规则引擎';
  if (src.requested_ai && src.fallback_reason) srcLabel = '本地规则引擎 · 已回退';
  return `<div class="reader-meta">
    <span class="pill pill--${agentStatusMeta(prompt.stale ? 'stale' : 'fresh').tone}">${icon(prompt.stale ? 'alert-circle' : 'check-circle', 12)} ${prompt.stale ? '需重生成' : '当前最新'}</span>
    <span class="pill pill--ink">v${prompt.version ?? '—'}</span>
    <span class="pill pill--muted">${esc(prompt.detail_label || prompt.detail || '标准')}档</span>
    <span class="pill pill--muted">${fmtNumber(prompt.tokens ?? 0)} / ${fmtNumber(prompt.budget ?? 0)} tokens</span>
    <span class="pill pill--${qm.tone}">${icon(qm.icon, 12)} 质检 ${q.score ?? '—'} · ${qm.label}</span>
    <span class="pill pill--${isAi ? 'cinnabar' : 'muted'}" title="${esc(src.fallback_reason || '')}">${icon(isAi ? 'spark' : 'lock', 11)} ${esc(srcLabel)}</span>
    ${promptCacheChip(prompt.cache, detail?.cache, !!prompt.stale)}
    <span class="pill pill--muted">${icon('clock', 11)} ${esc(fmtDateTime(prompt.generated_at))}</span>
  </div>`;
}

function renderReaderEmpty(ctx, detail, agent, data) {
  const sm = agentStatusMeta(agent.status);
  const missing = agent.missing_deps || [];
  const missingAgents = missing.map((k) => findAgent(detail, k)).filter(Boolean);
  const locked = agent.status === 'locked';
  const isNext = agent.is_next;
  const inputs = agent.inputs || [];
  return `<div class="reader reader--empty">
    <div class="reader__empty">
      <div class="reader__empty-seal">${glyphSeal(agent.glyph, { tone: 'outline', size: 'xl' })}</div>
      <span class="kicker kicker--cinnabar">${esc(agent.id)} · ${esc(agent.en || '')} · NOT WRITTEN YET</span>
      <h2 class="reader__empty-title">${esc(agent.name)}</h2>
      <p class="reader__empty-tagline">${esc(agent.tagline || '')}</p>
      <p class="reader__empty-mission">${esc(agent.mission || '')}</p>
      ${agent.produces?.length ? `<div class="reader__empty-produces">${agent.produces.map((p) => `<span class="tag tag--soft"><b>${esc(p.id)}</b> ${esc(p.label)}</span>`).join('')}</div>` : ''}
      ${locked ? `<div class="reader__empty-note reader__empty-note--locked">
        ${icon('lock', 15)}
        <div><b>上游还没就绪。</b> 请先生成：${missingAgents.map((m) => `<button type="button" class="text-link" data-action="open-agent" data-agent-key="${esc(m.key)}">${esc(m.id)} ${esc(m.name)}</button>`).join('、') || '上游工序'}。上游就绪后，这里会解锁生成按钮。</div>
      </div>` : `<div class="reader__empty-note">
        ${icon('spark', 15)}
        <div><b>${isNext ? '这是推荐下一步。' : '上游已就绪。'}</b> 点击下方按钮，按当前档案与上游版本落笔生成。${agent.prompt ? '' : '生成后可阅读、复制、下载与版本追溯。'}</div>
      </div>`}
      <div class="reader__empty-actions">
        <button type="button" class="btn btn--primary btn--lg" data-action="generate-one" data-agent-key="${esc(agent.key)}" ${locked ? 'disabled' : ''}>
          ${icon('spark', 17)}<span>${locked ? '等待上游就绪' : '生成本条提示词'}</span>
        </button>
        ${locked && missingAgents.length ? `<button type="button" class="btn btn--ghost" data-action="open-agent" data-agent-key="${esc(missingAgents[0].key)}">${icon('arrow-right', 15)}<span>去生成 ${esc(missingAgents[0].id)}</span></button>` : ''}
      </div>
      ${inputs.length ? `<div class="reader__empty-inputs">
        <span class="kicker kicker--muted">READS FROM · 读取的上游</span>
        <div class="dep-chips">${inputs.map((i) => `<button type="button" class="dep-chip" data-action="open-agent" data-agent-key="${esc(i.from)}">${esc(i.agent_id || '')} ${esc(i.agent_name || i.from)} <span>${esc(i.what || '')}</span></button>`).join('')}</div>
      </div>` : ''}
      <div class="reader__empty-feedback">
        <div class="reader__empty-fb-head"><span class="kicker kicker--muted">QUICK FEEDBACK</span><span>对 ${esc(agent.id)} 的使用体验打分</span></div>
        <div id="quick-feedback-slot" data-feedback-agent="${esc(agent.key)}">${renderQuickFeedback(agent, 'empty')}</div>
      </div>
    </div>
  </div>`;
}

function renderQuickFeedback(agent, variant = 'reader') {
  const draft = uiState.feedbackDraft;
  const meta = store.meta;
  const outcomes = meta?.options?.outcomes?.length ? meta.options.outcomes : [
    { value: 'success', label: '有效，可直接使用' },
    { value: 'partial', label: '部分有效，需要微调' },
    { value: 'failed', label: '效果不佳，需要重做' },
  ];
  const tagMap = meta?.feedback?.tagMap || meta?.raw?.feedback_tag_map || {};
  const tags = Object.entries(tagMap);
  return `<details class="quick-feedback" ${variant === 'empty' ? '' : ''} data-quick-feedback>
    <summary class="quick-feedback__summary">
      <span class="quick-feedback__sum-main">${icon('bubble', 15)}<span>快速反馈 · 让 A13 把经验沉淀进模板</span></span>
      <span class="quick-feedback__sum-hint">打分 / 结果 / 问题标签 / 评论</span>
      ${icon('chevron-down', 15)}
    </summary>
    <form class="quick-feedback__form" data-quick-feedback-form novalidate>
      <div class="qf-row">
        <div class="qf-field">
          <span class="qf-label">评分 <em>*</em></span>
          <div class="rating-input" role="radiogroup" aria-label="评分 1 到 5 星" data-rating-group>
            ${[1, 2, 3, 4, 5].map((n) => `<button type="button" class="rating-star ${draft.rating >= n ? 'is-on' : ''}" data-rating="${n}" role="radio" aria-checked="${draft.rating === n}" aria-label="${n} 星"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.6l2.9 5.9 6.5.95-4.7 4.6 1.1 6.5L12 17.5l-5.8 3.05 1.1-6.5-4.7-4.6 6.5-.95L12 2.6z" fill="currentColor"/></svg></button>`).join('')}
            <span class="rating-input__text" data-rating-text>${draft.rating ? `${draft.rating} 星` : '未评分'}</span>
          </div>
        </div>
        <div class="qf-field qf-field--grow">
          <span class="qf-label">结果 <em>*</em></span>
          <div class="outcome-pills" role="radiogroup" aria-label="使用结果">
            ${outcomes.map((o) => `<button type="button" class="outcome-pill ${draft.outcome === o.value ? 'is-on' : ''}" data-outcome="${esc(o.value)}" role="radio" aria-checked="${draft.outcome === o.value}">${esc(o.label)}</button>`).join('')}
          </div>
        </div>
      </div>
      <div class="qf-field">
        <span class="qf-label">问题标签 <span class="qf-optional">可多选</span></span>
        <div class="tag-select" data-tag-select>
          ${tags.map(([k, label]) => `<button type="button" class="tag-select__item ${draft.tags.has(k) ? 'is-on' : ''}" data-feedback-tag="${esc(k)}" aria-pressed="${draft.tags.has(k)}">${esc(label)}</button>`).join('')}
        </div>
      </div>
      <div class="qf-field">
        <label class="qf-label" for="qf-comment">评论 <span class="qf-optional">≤ 1000 字，敏感信息会自动脱敏</span></label>
        <textarea id="qf-comment" class="textarea" data-qf-comment rows="3" maxlength="1000" placeholder="哪里好用、哪里卡壳、希望下一版怎么改……" >${esc(draft.comment || '')}</textarea>
        <div class="qf-counter"><span data-qf-count>${(draft.comment || '').length}</span> / 1000</div>
      </div>
      <div class="qf-error" data-qf-error hidden></div>
      <div class="qf-actions">
        <button type="submit" class="btn btn--primary btn--sm">${icon('send', 14)}<span>提交反馈</span></button>
        <button type="button" class="btn btn--quiet btn--sm" data-action="go" data-view="feedback">去反馈迭代页 ${icon('arrow-right', 13)}</button>
        <span class="qf-note">${icon('info', 12)} 提交后 A13 反馈迭代 Agent 将标记为需重生成</span>
      </div>
    </form>
  </details>`;
}

function renderQualityPanel(prompt, agent) {
  const q = prompt.quality || {};
  const qm = qualityMeta(q.status || 'pass');
  const checks = q.checks || [];
  const fails = checks.filter((c) => c.status === 'fail');
  const warns = checks.filter((c) => c.status === 'warn');
  return `<section class="panel reader-panel quality-panel" id="quality-panel">
    <div class="panel__head">
      <div><span class="kicker">QUALITY GATE</span><h3 class="panel__title">质检结果</h3></div>
      <div class="quality-head">
        <span class="quality-score quality-score--${qm.tone}">${q.score ?? '—'}<small>/100</small></span>
        <span class="pill pill--${qm.tone}">${icon(qm.icon, 12)} ${qm.label}</span>
      </div>
    </div>
    <p class="quality-note">${fails.length ? `有 ${fails.length} 项未通过，建议按提示重生成。` : warns.length ? `有 ${warns.length} 项提醒，建议阅读后决定是否重生成。` : '全部检查通过：结构、角色、上下文绑定、无敏感信息、评分点覆盖与预算均达标。'}</p>
    <ul class="check-list">
      ${checks.map((c) => {
        const tone = c.status === 'fail' ? 'fail' : c.status === 'warn' ? 'warn' : 'pass';
        const ic = c.status === 'fail' ? 'x-circle' : c.status === 'warn' ? 'alert-circle' : 'check-circle';
        return `<li class="check-item check-item--${tone}">
          <span class="check-item__icon">${icon(ic, 15)}</span>
          <span class="check-item__body"><b>${esc(c.label || c.code)}</b><span>${esc(c.message || '')}</span></span>
          <span class="check-item__code">${esc(c.code || '')}</span>
        </li>`;
      }).join('')}
    </ul>
    ${fails.length || warns.length ? `<div class="quality-cta"><span>${icon('refresh', 13)} 修正后重生成会留下新版本，旧版仍可在「版本历史」回看。</span><button type="button" class="btn btn--ghost btn--xs" data-action="generate-one" data-agent-key="${esc(agent.key)}">${icon('refresh', 13)}<span>修正并重生成</span></button></div>` : ''}
  </section>`;
}

function renderContextPanel(prompt, agent, detail) {
  const upstream = prompt.upstream || {};
  const inputs = agent.inputs || [];
  const feeds = agent.feeds || [];
  const open = detail.changes?.open;
  const affectedByChange = open?.impacted?.some((i) => i.agent_key === agent.key);
  const fbCount = detail.feedback?.summary?.count ?? detail.feedback?.count ?? 0;
  const { tools, knowledge } = agentTooling(agent);
  return `<section class="panel reader-panel context-panel">
    <div class="panel__head"><div><span class="kicker">TRACE &amp; HANDOFF</span><h3 class="panel__title">上下文与交接</h3></div></div>
    ${tools.length ? `<div class="context-block">
      <span class="context-label">工具链</span>
      <div class="tool-chips">${tools.map((t) => `<span class="tool-chip" title="${esc(t.key || '')}">${icon('wrench', 12)}<b>${esc(t.label || t.key || '')}</b></span>`).join('')}</div>
    </div>` : ''}
    ${knowledge.length ? `<div class="context-block">
      <span class="context-label">知识输入</span>
      <div class="tool-chips">${knowledge.map((k) => `<span class="tool-chip tool-chip--knowledge" title="${esc(k.key || '')}">${icon('book', 12)}<b>${esc(k.label || k.key || '')}</b></span>`).join('')}</div>
    </div>` : ''}
    <div class="context-block">
      <span class="context-label">读取的上游版本</span>
      ${inputs.length ? `<div class="dep-chips">${inputs.map((i) => {
        const up = upstream[i.from];
        return `<button type="button" class="dep-chip" data-action="open-agent" data-agent-key="${esc(i.from)}">
          ${esc(i.agent_id || '')} ${esc(i.agent_name || i.from)}
          ${up ? `<span class="dep-chip__ver">v${up.version}</span>` : ''}
          <span>${esc(i.what || '')}</span>
        </button>`;
      }).join('')}</div>` : '<p class="muted">根工序，不读取上游提示词；直接读取脱敏后的项目档案。</p>'}
    </div>
    <div class="context-block">
      <span class="context-label">下游消费方</span>
      ${feeds.length ? `<div class="dep-chips">${feeds.map((k) => {
        const dep = findAgent(detail, k);
        return dep ? `<button type="button" class="dep-chip dep-chip--light" data-action="open-agent" data-agent-key="${esc(dep.key)}">${esc(dep.id)} ${esc(dep.name)}</button>` : '';
      }).join('')}</div>` : '<p class="muted">终端工序：其产出直接进入交付包与复盘。</p>'}
    </div>
    <div class="context-block">
      <span class="context-label">指纹与追溯</span>
      <div class="fingerprint-row">
        <code class="fingerprint">${esc(prompt.fingerprint || '—')}</code>
        <button type="button" class="icon-btn icon-btn--sm" data-action="copy-fingerprint" title="复制指纹" aria-label="复制指纹">${icon('copy', 13)}</button>
      </div>
      <div class="context-facts">
        <span>${icon('archive', 12)} 档案 v${prompt.metadata_version ?? '—'}</span>
        <span>${icon('clock', 12)} 生成于 ${esc(fmtDateTime(prompt.generated_at))}</span>
        ${prompt.change_id ? `<span>${icon('branch', 12)} 变更 ${esc(prompt.change_id)}</span>` : ''}
        <span>${icon('bubble', 12)} 当前反馈 ${fbCount} 条${agent.key === 'feedback' ? '（已纳入上下文）' : ''}</span>
      </div>
      ${affectedByChange ? `<div class="inline-note inline-note--alert">${icon('branch', 13)} 当前项目有待处理变更 <b>${esc(open.id)}</b>；重新生成此提示词后会自动标记闭环。</div>` : ''}
      ${agent.key === 'feedback' && fbCount ? `<div class="inline-note">${icon('info', 13)} A13 的上下文包含全部反馈摘要与待应用建议；建议应用后会自动重生成。</div>` : ''}
    </div>
    ${agent.handoff ? `<div class="context-block"><span class="context-label">交接说明</span><p class="context-handoff">${esc(typeof agent.handoff === 'string' ? agent.handoff : agent.handoff?.what || '')}</p></div>` : ''}
  </section>`;
}

function renderReader(ctx, detail, data, key) {
  const agent = findAgent(detail, key);
  if (!agent) return `<div class="reader">${icon('info', 20)} 请选择一道工序。</div>`;
  const prompt = data.prompt;
  if (!prompt) {
    if (data.promptErr && data.promptErr !== 'not_generated') {
      return `<div class="reader"><div class="reader__error">${icon('alert', 20)}<div><b>提示词读取失败</b><p>${esc(data.promptErr)}</p><button type="button" class="btn btn--ghost btn--sm" data-action="retry-view">${icon('refresh', 14)}<span>重试</span></button></div></div></div>`;
    }
    return renderReaderEmpty(ctx, detail, agent, data);
  }
  const st = stageOfAgent(detail, key);
  const q = prompt.quality || {};
  const open = detail.changes?.open;
  const affected = open?.impacted?.some((i) => i.agent_key === agent.key);
  const staleReasons = prompt.stale_reasons || [];
  const mode = uiState.mode === 'raw' ? 'raw' : 'read';
  const bodyHtml = mode === 'raw'
    ? `<div class="raw-wrap"><div class="raw-note">${icon('info', 13)} 原文包含隐藏绑定注释（<code>&lt;!-- ZC-BIND ... --&gt;</code>），用于提示词绑定与追溯；「复制提示词」复制的就是这份全文。</div><pre class="raw-view" tabindex="0"><code>${esc(prompt.text || '')}</code></pre></div>`
    : `<div class="prose-wrap"><article class="prose" data-prose>${renderMarkdown(prompt.text || '')}</article></div>`;
  return `<div class="reader" data-reader-key="${esc(agent.key)}">
    <div class="reader__paper">
      <div class="reader__topline">
        <div class="reader__crumbs">
          <span class="kicker">PROMPT READER</span>
          <span class="rule rule--short"></span>
          <button type="button" class="text-link text-link--muted" data-action="go" data-view="pipeline">流水线</button>
          <span class="crumb-sep">/</span>
          <span class="crumb-cur">${esc(st ? `0${st.no} · ${st.label}` : agent.stage_label || '')}</span>
        </div>
        <div class="reader__mode" role="tablist" aria-label="阅读模式">
          <button type="button" class="mode-btn ${mode === 'read' ? 'is-active' : ''}" data-action="set-mode" data-mode="read" role="tab" aria-selected="${mode === 'read'}">${icon('book', 14)}<span>阅读</span></button>
          <button type="button" class="mode-btn ${mode === 'raw' ? 'is-active' : ''}" data-action="set-mode" data-mode="raw" role="tab" aria-selected="${mode === 'raw'}">${icon('code', 14)}<span>原文</span></button>
        </div>
      </div>
      <div class="reader__title-row">
        <div class="reader__seal">${glyphSeal(agent.glyph, { tone: 'cinnabar', size: 'lg' })}</div>
        <div class="reader__heading">
          <div class="reader__ids"><span class="reader__id">${esc(agent.id)}</span><span class="kicker kicker--muted">${esc(agent.en || '')}</span>${st ? `<span class="pill pill--outline pill--xs">阶段 0${st.no} · ${esc(st.verb)}</span>` : ''}</div>
          <h1 class="reader__title">${esc(agent.name)}</h1>
          <p class="reader__tagline">${esc(agent.tagline || '')}</p>
        </div>
      </div>
      ${renderPromptMeta(prompt, agent, detail)}
      ${prompt.stale ? `<div class="stale-alert">
        <div class="stale-alert__icon">${icon('alert', 18)}</div>
        <div class="stale-alert__body"><b>这条提示词已过期</b><span>${esc(staleReasons.length ? staleReasons.join('；') : '上游、档案或偏好已变化。')} 当前版本仍可阅读与复制，但建议重生成以对齐最新上下文。</span></div>
        <button type="button" class="btn btn--primary btn--sm" data-action="generate-one" data-agent-key="${esc(agent.key)}">${icon('refresh', 14)}<span>重新生成</span></button>
      </div>` : ''}
      ${affected ? `<div class="inline-note inline-note--alert reader-change-note">${icon('branch', 14)} 当前项目有待处理变更 <b>${esc(open.id)}</b>：此提示词在影响范围内，重新生成后将自动标记闭环。<button type="button" class="text-link" data-action="go-change" data-change-id="${esc(open.id)}">查看影响矩阵 ${icon('arrow-right', 12)}</button></div>` : ''}
      <div class="reader__toolbar">
        <button type="button" class="btn btn--primary" data-action="copy-prompt" data-agent-key="${esc(agent.key)}">${icon('copy', 16)}<span>复制提示词</span></button>
        <button type="button" class="btn btn--ghost" data-action="download-md" data-agent-key="${esc(agent.key)}">${icon('download', 15)}<span>下载 .md</span></button>
        <button type="button" class="btn btn--ghost reader__ai-btn" data-action="execute-agent" data-agent-key="${esc(agent.key)}" data-agent-name="${esc(agent.name)}" data-agent-glyph="${esc(agent.glyph || '')}">${icon('spark', 15)}<span>用 AI 执行</span></button>
        <button type="button" class="btn btn--ghost" data-action="generate-one" data-agent-key="${esc(agent.key)}">${icon('refresh', 15)}<span>${prompt.stale ? '重新生成' : '重新生成'}</span></button>
        <button type="button" class="btn btn--quiet" data-action="open-history" data-agent-key="${esc(agent.key)}">${icon('history', 15)}<span>版本历史${prompt.history_count ? ` · ${prompt.history_count}` : ''}</span></button>
        <span class="reader__toolbar-note">${icon('lock', 12)} 复制与下载均使用含绑定注释的原始全文</span>
      </div>
      ${bodyHtml}
      <div class="reader__footnote">
        <span>${icon('quote', 13)} 质检分 ${q.score ?? '—'} · 指纹 <code>${esc(prompt.fingerprint || '—')}</code></span>
        <button type="button" class="text-link" data-action="scroll-quality">查看质检明细 ${icon('arrow-down', 13)}</button>
      </div>
    </div>
    <div class="reader__below">
      <div class="reader__below-grid">
        ${renderQualityPanel(prompt, agent)}
        ${renderContextPanel(prompt, agent, detail)}
      </div>
      <section class="panel reader-panel feedback-panel">
        <div class="panel__head">
          <div><span class="kicker">QUICK FEEDBACK</span><h3 class="panel__title">用后反馈</h3></div>
          <button type="button" class="text-link" data-action="go" data-view="feedback">全部反馈与建议 ${icon('arrow-right', 13)}</button>
        </div>
        <div id="quick-feedback-slot" data-feedback-agent="${esc(agent.key)}">${renderQuickFeedback(agent, 'reader')}</div>
      </section>
    </div>
  </div>`;
}

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  const key = data.key || '';
  const stageFilter = store.route.query?.stage || '';
  return `<div class="view-pipeline">
    ${renderHeader(ctx, detail)}
    ${cacheBandHtml(detail.cache, ctx?.meta?.cache || store.meta?.cache)}
    ${renderChangeBanner(ctx, detail)}
    <div class="pipeline-shell">
      ${renderStageRail(ctx, detail, key, stageFilter)}
      <div class="pipeline-mid">
        ${renderAgentList(ctx, detail, key, stageFilter)}
      </div>
      <div class="pipeline-reader" id="pipeline-reader">
        ${renderReader(ctx, detail, data, key)}
      </div>
    </div>
  </div>`;
}

/* --------------------------------- 交互 ---------------------------------- */

async function doGenerateOne(ctx, key, button, { trigger = 'pipeline' } = {}) {
  const id = store.currentId;
  if (!id || !key) return;
  const agent = findAgent(store.detail, key);
  try {
    await runBusy(button, async () => {
      try {
        const res = await api.generateAgent(id, key, { use_ai: null, trigger });
        await ctx.refresh({ rerender: false });
        emitProjectChanged({ source: 'pipeline' });
        emitRunsChanged({ source: 'pipeline' });
        const g = res.generation || {};
        const runId = res.run_id || res.run?.id || '';
        toast(`${agent?.id || ''} ${agent?.name || '提示词'} 已生成 v${g.version ?? res.prompt?.version ?? ''}${runId ? ` · 运行 ${runId}` : ''}`, {
          type: 'success', title: '落笔完成', duration: 3200,
        });
        if (res.change) {
          toast(res.change.status === 'resolved' ? `变更 ${res.change.id} 已闭环 ✓` : `变更 ${res.change.id} 仍待处理（剩余 ${res.change.remaining?.length ?? 0} 条）`, {
            type: res.change.status === 'resolved' ? 'success' : 'info',
          });
        }
        await ctx.rerender();
      } catch (e) {
        if (e instanceof ApiError && e.code === 'DEPS_MISSING') {
          const miss = e.details?.missing_deps || [];
          const names = miss.map((k) => {
            const a = findAgent(store.detail, k);
            return a ? `${a.id} ${a.name}` : k;
          });
          openModal({
            title: '上游还没就绪',
            kicker: 'DEPS MISSING',
            subtitle: '这道工序需要先读取上游提示词，请按顺序补齐。',
            body: `<div class="deps-missing"><p>${icon('lock', 15)} 缺少上游：<b>${esc(names.join('、'))}</b></p><div class="deps-missing__actions">${miss.map((k) => {
              const a = findAgent(store.detail, k);
              return a ? `<button type="button" class="btn btn--ghost btn--sm" data-action="open-agent" data-agent-key="${esc(a.key)}">${icon('arrow-right', 13)}<span>去生成 ${esc(a.id)} ${esc(a.name)}</span></button>` : '';
            }).join('')}</div></div>`,
            actions: [{ label: '知道了', variant: 'primary', value: true }],
            onMount: ({ body, close }) => {
              body.querySelectorAll('[data-action="open-agent"]').forEach((b) => b.addEventListener('click', () => {
                const k = b.dataset.agentKey;
                close(true);
                ctx.goAgent(k);
              }));
            },
          });
        } else {
          errorToast(e, '生成失败，请稍后重试');
        }
      }
    }, { busyText: '正在落笔…' });
  } finally {
    /* runBusy restored */
  }
}

async function doGenerateAll(ctx, button, { agentKeys = null, stageKey = null, trigger = 'pipeline' } = {}) {
  const id = store.currentId;
  const detail = store.detail;
  if (!id) return;
  const agents = allAgents(detail);
  const gen = detail.progress?.generated ?? 0;
  const targetAgents = agentKeys ? agents.filter((a) => agentKeys.includes(a.key)) : agents;
  const willOverwrite = targetAgents.some((a) => a.prompt);
  if (willOverwrite) {
    const ok = await confirmDialog({
      title: agentKeys ? '重生成这一阶段？' : '重生成全部工序？',
      kicker: 'NEW VERSIONS',
      message: `<p>${agentKeys ? `本阶段 ${targetAgents.length} 道工序` : `全部 ${targetAgents.length} 道工序`}中已有 ${targetAgents.filter((a) => a.prompt).length} 条提示词。</p><p>重新生成会<b>升级版本号</b>（旧版保留在版本历史中），并刷新质检结果${detail.changes?.open ? '；当前待处理变更中受影响的条目会随之闭环' : ''}。</p><p>本次会登记一条<b>运行记录</b>，完成后可在「运行记录」查看每一步与工具调用。过程中请勿关闭页面。</p>`,
      confirmLabel: '开始重新生成',
      cancelLabel: '再想想',
    });
    if (!ok) return;
  }
  const overlay = showBatchOverlay({
    title: agentKeys ? '正在重写本阶段' : gen === 0 ? '正在落笔全链路' : '正在重写全链路',
    subtitle: agentKeys ? '按阶段内顺序生成，缺上游的条目会被跳过。' : '按 立 · 绘 · 造 · 守 · 炼 执行顺序串行生成，缺上游的条目会被跳过。',
    count: targetAgents.length || 13,
  });
  try {
    const res = await api.generateAll(id, { agent_keys: agentKeys, use_ai: null, trigger });
    await ctx.refresh({ rerender: false });
    overlay.close();
    emitProjectChanged({ source: 'pipeline' });
    emitRunsChanged({ source: 'pipeline' });
    const count = res.generated?.length || 0;
    const skipped = res.skipped || [];
    const failed = res.failed || [];
    const run = runInfoOf(res, { kind: 'generate_all', trigger, generated: res.generated || [], skipped, failed });
    let note = runResultNote({ res, remaining: res.remaining || [] });
    if (skipped.length && !/跳过/.test(note)) {
      note = `${note ? note + ' ' : ''}有 ${skipped.length} 条因上游未就绪被跳过：${skipped.map((s) => `${s.id || s.agent_key} ${s.name || ''}`).join('、')}。可先生成它们依赖的上游后再继续。`;
    }
    await ctx.rerender();
    if (count === 0 && skipped.length) {
      errorToast(new Error(note || '没有可生成的条目'), '本次没有生成任何提示词');
    } else {
      toast(`已生成 ${count} 条提示词${skipped.length ? `，跳过 ${skipped.length} 条` : ''}${failed.length ? `，失败 ${failed.length} 条` : ''}${run?.id ? ` · 运行 ${run.id}` : ''}`, { type: failed.length ? 'error' : 'success', title: '生成完成', duration: 3600 });
      const goRun = await showRunResult({
        title: agentKeys ? '本阶段生成完成' : '全链路生成完成',
        kicker: 'GENERATION REPORT',
        subtitle: '版本已归档；本次运行已写入「运行记录」，可回看每一步与工具调用。',
        generated: res.generated || [],
        skipped,
        failed,
        change: res.change || null,
        run,
        note,
        actions: [
          { label: '知道了', variant: 'ghost', value: false },
          { label: '查看运行记录', variant: 'primary', icon: 'history', value: true, autofocus: true },
        ],
      });
      if (goRun && run?.id) ctx.go('runs', run.id);
    }
  } catch (e) {
    overlay.close();
    errorToast(e, '批量生成失败，请稍后重试');
  }
}

async function doRegenerateChange(ctx, changeId, button, { trigger = 'pipeline' } = {}) {
  const id = store.currentId;
  if (!id || !changeId) return;
  const overlay = showBatchOverlay({ title: `正在按影响顺序重生成 ${changeId}`, subtitle: '按执行顺序重算受影响工序，全部完成后自动闭环，并登记运行记录。', count: 13 });
  try {
    const res = await api.regenerateChange(id, changeId, { use_ai: null, trigger });
    await ctx.refresh({ rerender: false });
    overlay.close();
    emitProjectChanged({ source: 'pipeline' });
    emitRunsChanged({ source: 'pipeline' });
    const remaining = res.remaining || [];
    const gen = res.generated || [];
    const skipped = res.skipped || [];
    const failed = res.failed || [];
    const run = runInfoOf(res, { kind: 'regenerate', trigger, generated: gen, skipped, failed });
    await ctx.rerender();
    if (remaining.length) {
      toast(`已重生成 ${gen.length} 条，仍有 ${remaining.length} 条因上游未就绪未重生成`, { type: 'warning', title: '变更尚未闭环', duration: 4200 });
    } else {
      toast(`变更 ${changeId} 已闭环：重生成 ${gen.length} 条提示词${run?.id ? ` · 运行 ${run.id}` : ''}`, { type: 'success', title: '闭环完成', duration: 3600 });
    }
    const goRun = await showRunResult({
      title: remaining.length ? '变更部分闭环' : '变更已闭环',
      kicker: 'CHANGE REGENERATE',
      subtitle: '本次重算已写入「运行记录」；旧版本仍保留在各自「版本历史」中。',
      generated: gen,
      skipped,
      failed,
      change: res.change || null,
      run,
      note: remaining.length
        ? `仍有 ${remaining.length} 条待重生成（多为上游尚未完成的前置阶段）。完成前置阶段后回到变更页再次点击「按影响顺序重生成」即可继续。`
        : '影响范围内的提示词已按执行顺序重生成；旧版本仍保留在各自「版本历史」中，A12 变更清单同步更新。',
      actions: [
        { label: '知道了', variant: 'ghost', value: false },
        { label: '查看运行记录', variant: 'primary', icon: 'history', value: true, autofocus: true },
      ],
    });
    if (goRun && run?.id) ctx.go('runs', run.id);
  } catch (e) {
    overlay.close();
    errorToast(e, '重生成变更失败');
  }
}

/** 重算待办：未闭环变更 → 重算受影响工序；无变更 → 只重算 stale 工序；没有待办时不产生步骤。 */
async function doRecalcTodo(ctx, button, { trigger = 'pipeline' } = {}) {
  const id = store.currentId;
  const detail = store.detail;
  if (!id) return;
  const agents = allAgents(detail);
  const staleCount = agents.filter((a) => a.status === 'stale' || a.prompt?.stale).length;
  const open = detail?.changes?.open;
  const hasOpen = !!open;
  // 重算只处理「过期/待办」工序：没有未闭环变更、也没有过期工序时不发请求，
  // 避免后端按契约登记一条 counts 全 0 的「无事可做」空运行记录。
  if (!hasOpen && !staleCount) {
    toast('当前没有待办或过期提示词，无需重算。', { type: 'info', title: '没有待办', duration: 3200 });
    return;
  }
  if (staleCount) {
    const ok = await confirmDialog({
      title: '重算待办？',
      kicker: 'RECALCULATE',
      message: `<p>将按执行顺序重算 <b>${staleCount}</b> 道待办/过期工序${hasOpen ? `，并尝试闭环变更 <b>${esc(open.id)}</b>` : ''}。</p><p>已是最新的提示词不会被改动；本次会登记一条运行记录。旧版会归档到版本历史。</p>`,
      confirmLabel: '开始重算',
      cancelLabel: '再想想',
    });
    if (!ok) return;
  }
  const overlay = showBatchOverlay({ title: '正在重算待办', subtitle: '按执行顺序重算待办与过期工序，并登记运行记录。', count: 13 });
  try {
    const res = await api.recalculate(id, { trigger, use_ai: null });
    await ctx.refresh({ rerender: false });
    overlay.close();
    emitProjectChanged({ source: 'pipeline' });
    emitRunsChanged({ source: 'pipeline' });
    const gen = res.generated || [];
    const skipped = res.skipped || [];
    const failed = res.failed || [];
    const run = runInfoOf(res, { kind: 'recalculate', trigger, generated: gen, skipped, failed });
    await ctx.rerender();
    if (res.nothing_to_do || (!gen.length && !skipped.length && !failed.length)) {
      toast(res.summary || '当前没有待办或过期提示词，没有产生新的步骤。', { type: 'info', title: '没有待办', duration: 3600 });
      return;
    }
    toast(`已重算 ${gen.length} 条提示词${skipped.length ? `，跳过 ${skipped.length} 条` : ''}${run?.id ? ` · 运行 ${run.id}` : ''}`, { type: failed.length ? 'warning' : 'success', title: '重算完成', duration: 3600 });
    const goRun = await showRunResult({
      title: '待办重算完成',
      kicker: 'RECALCULATE REPORT',
      subtitle: '本次重算已写入「运行记录」；旧版本仍保留在各自「版本历史」中。',
      generated: gen,
      skipped,
      failed,
      change: res.change || null,
      run,
      note: runResultNote({ res, remaining: res.remaining || [] }),
      actions: [
        { label: '知道了', variant: 'ghost', value: false },
        { label: '查看运行记录', variant: 'primary', icon: 'history', value: true, autofocus: true },
      ],
    });
    if (goRun && run?.id) ctx.go('runs', run.id);
  } catch (e) {
    overlay.close();
    errorToast(e, '重算待办失败');
  }
}

async function openHistory(ctx, agent, button) {
  const id = store.currentId;
  if (!id || !agent) return;
  const project = store.detail?.project;
  let drawer = null;
  const renderList = (items) => {
    const rows = items.map((it) => `<button type="button" class="history-item ${it.is_current ? 'is-current' : ''}" data-history-version="${it.version}">
      <span class="history-item__ver">v${it.version}</span>
      <span class="history-item__body">
        <span class="history-item__top"><b>${esc(it.detail_label || it.detail || '标准')}档</b> · ${fmtNumber(it.tokens || 0)} tokens · 质检 ${it.quality?.score ?? '—'}${it.is_current ? ' <span class="pill pill--dai pill--xs">当前</span>' : ''}${it.change_id ? ` <span class="pill pill--outline pill--xs">${esc(it.change_id)}</span>` : ''}</span>
        <span class="history-item__sub">${esc(fmtDateTime(it.created_at))} · ${esc(it.source?.ai ? 'DeepSeek 增强' : '本地规则引擎')}${it.source?.fallback_reason ? '（已回退）' : ''}</span>
      </span>
      <span class="history-item__chev">${icon('chevron-right', 15)}</span>
    </button>`).join('');
    return `<div class="history-panel">
      <p class="history-panel__hint">${icon('info', 13)} 共 ${items.length} 个版本；点击任一版本可只读查看全文，并复制或下载该版本。当前版本为 <b>v${items.find((x) => x.is_current)?.version ?? '—'}</b>。</p>
      <div class="history-list">${rows || '<p class="muted">还没有历史版本。</p>'}</div>
    </div>`;
  };
  const renderVersion = (item, data) => `<div class="history-version">
    <button type="button" class="text-link history-version__back" data-history-back>${icon('arrow-left', 13)} 返回版本列表</button>
    <div class="history-version__banner">
      <span class="pill pill--ink">v${item.version}</span>
      ${item.is_current ? '<span class="pill pill--dai">当前版本</span>' : '<span class="pill pill--gold">历史版本 · 只读</span>'}
      <span class="pill pill--muted">${esc(item.detail_label || item.detail || '标准')}档</span>
      <span class="pill pill--muted">${fmtNumber(item.tokens || 0)} tokens</span>
      <span class="pill pill--muted">${esc(fmtDateTime(item.created_at))}</span>
      ${item.change_id ? `<span class="pill pill--outline">${esc(item.change_id)}</span>` : ''}
    </div>
    <div class="history-version__actions">
      <button type="button" class="btn btn--ghost btn--sm" data-history-copy>${icon('copy', 14)}<span>复制此版本全文</span></button>
      <button type="button" class="btn btn--ghost btn--sm" data-history-download>${icon('download', 14)}<span>下载此版本 .md</span></button>
      ${item.is_current ? '' : `<button type="button" class="btn btn--quiet btn--sm" data-history-current>${icon('arrow-right', 13)}<span>回到当前版本</span></button>`}
    </div>
    <div class="history-version__body prose">${renderMarkdown(data.text || '')}</div>
  </div>`;

  const open = async () => {
    let history;
    try {
      history = await api.promptHistory(id, agent.key);
    } catch (e) {
      errorToast(e, '版本历史读取失败');
      return;
    }
    const items = history.items || [];
    drawer = openDrawer({
      title: `${agent.id} ${agent.name} · 版本历史`,
      kicker: 'VERSION ARCHIVE',
      subtitle: '每次重生成都会留下一个可追溯的版本；历史版本只读，可复制或下载。',
      body: renderList(items),
      width: 'wide',
      onClose: () => {
        setTimeout(() => {
          const btn = document.querySelector(`[data-action="open-history"][data-agent-key="${agent.key}"]`);
          if (btn && btn.isConnected) btn.focus();
        }, 60);
      },
    });
    const body = drawer.body;
    let currentItem = null;
    let currentData = null;
    const bindList = () => {
      body.querySelectorAll('[data-history-version]').forEach((b) => {
        b.addEventListener('click', async () => {
          const version = Number(b.dataset.historyVersion);
          const item = items.find((x) => x.version === version);
          if (!item) return;
          b.classList.add('is-loading');
          try {
            const data = await api.promptHistoryVersion(id, agent.key, version);
            currentItem = item;
            currentData = data;
            body.innerHTML = renderVersion(item, data);
            bindVersion();
          } catch (e) {
            b.classList.remove('is-loading');
            errorToast(e, '该版本读取失败');
          }
        });
      });
    };
    const bindVersion = () => {
      body.querySelector('[data-history-back]')?.addEventListener('click', () => {
        body.innerHTML = renderList(items);
        bindList();
      });
      body.querySelector('[data-history-copy]')?.addEventListener('click', async (ev) => {
        if (!currentData) return;
        const ok = await copyWithButton(ev.currentTarget, currentData.text || '', `v${currentItem.version} 全文已复制（含绑定注释）`);
        if (!ok) return;
      });
      body.querySelector('[data-history-download]')?.addEventListener('click', () => {
        if (!currentData) return;
        const name = `${project?.code || 'ZC'}-${agent.id}-${agent.key}-v${currentItem.version}.md`;
        downloadBlob(name, new Blob([currentData.text || ''], { type: 'text/markdown;charset=utf-8' }));
        toast(`已下载 ${name}`, { type: 'success', title: '下载完成', duration: 2600 });
      });
      body.querySelector('[data-history-current]')?.addEventListener('click', () => {
        body.innerHTML = renderList(items);
        bindList();
      });
      body.scrollTop = 0;
    };
    bindList();
  };
  await open();
}

function bindQuickFeedback(root, ctx, agentKey) {
  const slot = root.querySelector('#quick-feedback-slot');
  if (!slot) return;
  const form = slot.querySelector('[data-quick-feedback-form]');
  if (!form) return;
  const draft = uiState.feedbackDraft;
  const ratingText = form.querySelector('[data-rating-text]');
  form.querySelectorAll('[data-rating]').forEach((b) => {
    b.addEventListener('click', () => {
      draft.rating = Number(b.dataset.rating);
      form.querySelectorAll('[data-rating]').forEach((x) => {
        const on = Number(x.dataset.rating) <= draft.rating;
        x.classList.toggle('is-on', on);
        x.setAttribute('aria-checked', Number(x.dataset.rating) === draft.rating ? 'true' : 'false');
      });
      if (ratingText) ratingText.textContent = `${draft.rating} 星`;
      form.querySelector('[data-qf-error]').hidden = true;
    });
  });
  form.querySelectorAll('[data-outcome]').forEach((b) => {
    b.addEventListener('click', () => {
      draft.outcome = b.dataset.outcome;
      form.querySelectorAll('[data-outcome]').forEach((x) => {
        const on = x.dataset.outcome === draft.outcome;
        x.classList.toggle('is-on', on);
        x.setAttribute('aria-checked', on ? 'true' : 'false');
      });
      form.querySelector('[data-qf-error]').hidden = true;
    });
  });
  form.querySelectorAll('[data-feedback-tag]').forEach((b) => {
    b.addEventListener('click', () => {
      const tag = b.dataset.feedbackTag;
      if (draft.tags.has(tag)) draft.tags.delete(tag); else draft.tags.add(tag);
      b.classList.toggle('is-on', draft.tags.has(tag));
      b.setAttribute('aria-pressed', draft.tags.has(tag) ? 'true' : 'false');
    });
  });
  const comment = form.querySelector('[data-qf-comment]');
  const count = form.querySelector('[data-qf-count]');
  comment?.addEventListener('input', () => {
    draft.comment = comment.value;
    if (count) count.textContent = String(comment.value.length);
  });
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const errEl = form.querySelector('[data-qf-error]');
    const showErr = (msg) => { if (errEl) { errEl.hidden = false; errEl.textContent = msg; } };
    draft.comment = comment?.value || '';
    if (!draft.rating || draft.rating < 1 || draft.rating > 5) { showErr('请先选择 1–5 星评分。'); return; }
    if (!draft.outcome) { showErr('请选择使用结果（有效 / 部分有效 / 效果不佳）。'); return; }
    if (draft.comment.length > 1000) { showErr('评论不能超过 1000 字。'); return; }
    const submitBtn = form.querySelector('button[type="submit"]');
    const payload = {
      agent_key: agentKey,
      rating: draft.rating,
      outcome: draft.outcome,
      issue_tags: Array.from(draft.tags),
      comment: draft.comment.trim(),
    };
    try {
      await runBusy(submitBtn, async () => {
        const res = await api.postFeedback(store.currentId, payload);
        uiState.feedbackDraft = { rating: 0, outcome: '', tags: new Set(), comment: '', error: '' };
        await ctx.refresh({ rerender: false });
        emitProjectChanged({ source: 'feedback' });
        emitRunsChanged({ source: 'feedback' });
        toast('反馈已记录，A13 反馈迭代 Agent 已标记需重生成', { type: 'success', title: '谢谢你的反馈', duration: 3600 });
        if (res.a13_stale) {
          const a13 = findAgent(store.detail, 'feedback');
          if (a13) toast('A13 已过期：去反馈迭代页查看建议，或重新生成 A13。', { type: 'info', duration: 3600 });
        }
        await ctx.rerender();
      }, { busyText: '正在提交…' });
    } catch (e) {
      showErr(e.message || '提交失败，请稍后重试');
      errorToast(e, '反馈提交失败');
    }
  });
}

export function mount(ctx, root, data) {
  const detail = store.detail;
  if (!detail?.project) return;

  // 移动端：从列表点进阅读器时滚动到阅读器
  const key = data.key;
  const deepKey = store.route.sub || store.route.query?.agent || '';
  if (key && uiState.lastKey !== key && deepKey && window.innerWidth <= 1080) {
    const reader = root.querySelector('#pipeline-reader');
    if (reader) setTimeout(() => reader.scrollIntoView({ behavior: 'smooth', block: 'start' }), 40);
  }
  uiState.lastKey = key;

  const viewEl = root.querySelector('.view-pipeline') || root;
  viewEl.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-action]');
    if (!btn || !viewEl.contains(btn)) return;
    const action = btn.dataset.action;
    if (['go', 'open-agent', 'go-change', 'go-stage', 'export-zip', 'new-project', 'reset-demo'].includes(action)) return; // 由 app.js 全局处理
    if (action === 'generate-one') {
      ev.preventDefault();
      await doGenerateOne(ctx, btn.dataset.agentKey || key, btn, { trigger: 'pipeline' });
    } else if (action === 'generate-all') {
      ev.preventDefault();
      await doGenerateAll(ctx, btn, { trigger: 'pipeline' });
    } else if (action === 'recalc-todo') {
      ev.preventDefault();
      await doRecalcTodo(ctx, btn, { trigger: 'pipeline' });
    } else if (action === 'generate-stage') {
      ev.preventDefault();
      const stageKey = btn.dataset.stageKey;
      const stage = (store.detail.stages || []).find((s) => s.key === stageKey);
      const keys = (stage?.agents || []).map((a) => a.key);
      if (keys.length) await doGenerateAll(ctx, btn, { agentKeys: keys, stageKey, trigger: 'pipeline' });
    } else if (action === 'regen-change') {
      ev.preventDefault();
      await doRegenerateChange(ctx, btn.dataset.changeId, btn, { trigger: 'pipeline' });
    } else if (action === 'copy-prompt') {
      ev.preventDefault();
      if (!data.prompt?.text) return;
      await copyWithButton(btn, data.prompt.text, '提示词全文已复制（含隐藏绑定注释）');
    } else if (action === 'download-md') {
      ev.preventDefault();
      const agent = findAgent(store.detail, key);
      if (!data.prompt?.text || !agent) return;
      const name = `${store.detail.project.code || 'ZC'}-${agent.id}-${agent.key}-v${data.prompt.version ?? 1}.md`;
      downloadBlob(name, new Blob([data.prompt.text], { type: 'text/markdown;charset=utf-8' }));
      toast(`已下载 ${name}`, { type: 'success', title: '下载完成', duration: 2600 });
    } else if (action === 'open-history') {
      ev.preventDefault();
      const agent = findAgent(store.detail, btn.dataset.agentKey || key);
      await openHistory(ctx, agent, btn);
    } else if (action === 'set-mode') {
      ev.preventDefault();
      uiState.mode = btn.dataset.mode === 'raw' ? 'raw' : 'read';
      await ctx.rerender();
    } else if (action === 'scroll-quality') {
      ev.preventDefault();
      root.querySelector('#quality-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } else if (action === 'copy-fingerprint') {
      ev.preventDefault();
      const fp = data.prompt?.fingerprint || '';
      if (fp) await copyWithButton(btn, fp, '指纹已复制');
    } else if (action === 'retry-view') {
      ev.preventDefault();
      await ctx.rerender();
    }
  });

  bindQuickFeedback(root, ctx, key);
}
