/**
 * runs.js — 运行记录（v2）：自动生成 / 重算 / 建议应用等 run 的账本。
 * 支持 kind 筛选（请求带 ?kind=）、卡片展开按需读取 GET /api/runs/{id}、重算待办（trigger:"ui"）。
 */
import { api } from '../api.js';
import { store, runKindLabel, runTriggerLabel, runStatusLabel } from '../store.js';
import {
  icon, esc, toast, errorToast, confirmDialog, runBusy, emptyState, fmtDateTime, fmtNumber,
} from '../ui.js';
import { noProjectState, fmtTokens, fmtDuration as fmtMs } from '../view-utils.js';
import { emitProjectAndRuns } from '../events.js';
import { showBatchOverlay, showRunResult, runResultNote } from '../runflow.js';

const KIND_ICON = {
  generate_all: 'spark',
  generate_agent: 'spine',
  regenerate: 'branch',
  recalculate: 'refresh',
  feedback_apply: 'bubble',
};

const STATUS_TONE = { success: 'dai', partial: 'gold', failed: 'cinnabar' };

const state = {
  projectId: null,
  data: null,
  expanded: new Set(),
  details: new Map(),
  pending: new Set(),
  lastKind: '',
};

function resetForProject(id) {
  if (state.projectId === id) return;
  state.projectId = id;
  state.expanded.clear();
  state.details.clear();
  state.pending.clear();
  state.data = null;
  state.lastKind = '';
}

function kindIcon(kind) {
  return KIND_ICON[kind] || 'history';
}

function runCounts(run) {
  const c = run?.counts || {};
  return {
    generated: c.generated ?? 0,
    skipped: c.skipped ?? 0,
    failed: c.failed ?? 0,
    total: c.total ?? 0,
  };
}

function statCounts(all) {
  const out = { total: all.length, success: 0, partial: 0, failed: 0, generated: 0 };
  for (const r of all) {
    if (r.status === 'success') out.success += 1;
    else if (r.status === 'partial') out.partial += 1;
    else if (r.status === 'failed') out.failed += 1;
    out.generated += runCounts(r).generated;
  }
  return out;
}

/* --------------------------------- 加载 ---------------------------------- */

export async function load(ctx) {
  const id = store.currentId;
  if (!store.detail?.project || !id) return { items: [], all: [], total: 0, allTotal: 0, kind: '', kinds: [] };
  resetForProject(id);
  const kinds = Object.keys(store.meta?.runKinds || {});
  let kind = store.route.query?.kind || '';
  if (kind && kinds.length && !kinds.includes(kind)) kind = '';
  state.lastKind = kind;
  const [listRes, allRes] = await Promise.all([
    api.listRuns(id, { limit: 50, kind }),
    kind ? api.listRuns(id, { limit: 50 }) : Promise.resolve(null),
  ]);
  const items = Array.isArray(listRes?.items) ? listRes.items : [];
  const all = allRes ? (Array.isArray(allRes.items) ? allRes.items : []) : items;
  const data = {
    items,
    all,
    total: listRes?.total ?? items.length,
    allTotal: allRes ? (allRes.total ?? all.length) : (listRes?.total ?? items.length),
    kind,
    kinds,
  };
  state.data = data;
  return data;
}

/* --------------------------------- 渲染 ---------------------------------- */

function renderHead(ctx, data) {
  const all = data?.all || [];
  const latest = all[0]?.started_at || null;
  return `<header class="view-head">
    <div>
      <div class="view-head__kicker"><span class="kicker">RUN LEDGER</span><span class="rule rule--short"></span><span class="kicker kicker--muted">运行记录</span></div>
      <h1 class="view-head__title">运行记录</h1>
      <p class="view-head__desc">每次落笔、重算与建议应用都会留下一条可追溯的运行账本：谁触发、生成几条、哪些被跳过、每一步调用了什么工具。点开任一记录即可查看逐工序步骤与工具痕迹。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('history', 13)} 共 <b>${esc(data.allTotal ?? all.length)}</b> 条运行</span>
        <span class="meta-line">${icon('clock', 13)} ${latest ? `最近运行 ${esc(fmtDateTime(latest))}` : '尚无运行'}</span>
        <span class="meta-line">${icon('layers', 13)} 最近生成 <b>${statCounts(all).generated}</b> 条</span>
      </div>
    </div>
    <div class="view-head__actions">
      <button type="button" class="btn btn--ghost" data-action="runs-refresh">${icon('refresh', 15)}<span>刷新</span></button>
      <button type="button" class="btn btn--primary" data-action="recalc-todo">${icon('rotate', 16)}<span>重算待办</span></button>
    </div>
  </header>`;
}

function renderStats(data) {
  const all = data?.all || [];
  const s = statCounts(all);
  const total = data.allTotal ?? all.length;
  const items = [
    { label: '运行总数', value: total, icon: 'history', tone: 'ink', note: all.length < total ? `统计基于最近 ${all.length} 条` : '全部运行账本' },
    { label: '成功', value: s.success, icon: 'check-circle', tone: 'dai', note: '全部步骤完成' },
    { label: '部分成功', value: s.partial, icon: 'alert-circle', tone: 'gold', note: '有跳过或部分失败' },
    { label: '失败', value: s.failed, icon: 'x-circle', tone: 'cinnabar', note: '未完成任何生成' },
  ];
  return `<section class="runs-stats reveal" aria-label="运行统计">
    ${items.map((it) => `<div class="runs-stat runs-stat--${it.tone}">
      <div class="runs-stat__top"><span class="runs-stat__label">${icon(it.icon, 13)} ${it.label}</span><span class="runs-stat__value">${esc(it.value)}</span></div>
      <p class="runs-stat__note">${it.note}</p>
    </div>`).join('')}
  </section>`;
}

function renderKindChips(data) {
  // meta.run_kinds 为 [{key,label}]；兼容纯字符串数组
  const rawKinds = data.kinds?.length ? data.kinds : ['generate_all', 'generate_agent', 'regenerate', 'recalculate', 'feedback_apply'];
  const kinds = rawKinds.map((k) => (typeof k === 'string' ? k : k?.key || k?.value || '')).filter(Boolean);
  const all = data.all || [];
  const counts = {};
  for (const r of all) counts[r.kind] = (counts[r.kind] || 0) + 1;
  return `<div class="runs-filter reveal" role="group" aria-label="按类型筛选运行记录">
    <span class="runs-filter__label">${icon('filter', 13)} 类型</span>
    <div class="runs-filter__chips">
      <button type="button" class="run-chip ${!data.kind ? 'is-active' : ''}" data-action="runs-kind" data-kind="" aria-pressed="${!data.kind}">全部 <small>${data.allTotal ?? all.length}</small></button>
      ${kinds.map((k) => `<button type="button" class="run-chip ${data.kind === k ? 'is-active' : ''}" data-action="runs-kind" data-kind="${esc(k)}" aria-pressed="${data.kind === k}">${icon(kindIcon(k), 12)} ${esc(runKindLabel(k))}${counts[k] != null ? ` <small>${counts[k]}</small>` : ''}</button>`).join('')}
    </div>
    ${data.kind ? `<span class="runs-filter__note">${icon('info', 12)} 已按「${esc(runKindLabel(data.kind))}」筛选；清除筛选可查看全部</span>` : ''}
  </div>`;
}

function renderSteps(detail) {
  const steps = detail?.steps || [];
  if (!steps.length) return `<div class="run-steps run-steps--empty">${icon('info', 14)} 这条运行没有记录到逐工序步骤（可能没有条目被执行）。</div>`;
  return `<ol class="run-steps">
    ${steps.map((s) => {
      const tone = s.status === 'success' ? 'dai' : s.status === 'skipped' ? 'gold' : 'cinnabar';
      const stIcon = s.status === 'success' ? 'check-circle' : s.status === 'skipped' ? 'alert-circle' : 'x-circle';
      const tools = s.tool_calls || [];
      return `<li class="run-step run-step--${esc(s.status || 'success')}">
        <div class="run-step__seq" aria-hidden="true">${esc(String(s.seq ?? '').padStart(2, '0'))}</div>
        <div class="run-step__glyph" aria-hidden="true">${esc(s.agent_glyph || '·')}</div>
        <div class="run-step__body">
          <div class="run-step__top">
            <span class="run-step__name"><b>${esc(s.agent_id || '')}</b> ${esc(s.agent_name || s.agent_key || '')}</span>
            <span class="pill pill--${tone} pill--xs">${icon(stIcon, 11)} ${esc(s.status_label || runStatusLabel(s.status))}</span>
            ${s.prompt_version != null ? `<span class="pill pill--muted pill--xs">v${esc(s.prompt_version)}</span>` : ''}
            ${s.tokens != null ? `<span class="run-step__tok">${fmtTokens(s.tokens)} tokens</span>` : ''}
            ${s.duration_ms != null ? `<span class="run-step__dur">${fmtMs(s.duration_ms)}</span>` : ''}
          </div>
          ${s.stage_label ? `<div class="run-step__stage">${esc(s.stage_verb ? `${s.stage_verb} · ` : '')}${esc(s.stage_label)}${s.source?.ai ? ' · DeepSeek 增强' : s.source?.label ? ` · ${esc(s.source.label)}` : ''}</div>` : ''}
          ${s.summary ? `<p class="run-step__summary">${esc(s.summary)}</p>` : ''}
          ${s.error ? `<p class="run-step__error">${icon('alert-circle', 13)} ${esc(s.error)}</p>` : ''}
          ${s.skip_reason ? `<p class="run-step__skip">${icon('info', 13)} 跳过原因：${esc(s.skip_reason)}</p>` : ''}
          ${tools.length ? `<div class="run-step__tools">${tools.map((t) => `<span class="run-tool" title="${esc(t.summary || '')}">${icon('wrench', 11)}<b>${esc(t.label || t.tool || t.name || '工具')}</b>${t.summary ? `<span>${esc(t.summary)}</span>` : ''}${t.duration_ms != null ? `<i>${fmtMs(t.duration_ms)}</i>` : ''}</span>`).join('')}</div>` : ''}
        </div>
      </li>`;
    }).join('')}
  </ol>`;
}

function renderDetailBody(runId) {
  const detail = state.details.get(runId);
  if (state.pending.has(runId)) {
    return `<div class="run-card__loading">${icon('spinner', 15)}<span>正在调取运行步骤与工具痕迹…</span></div>`;
  }
  if (!detail) return `<div class="run-card__loading">${icon('info', 14)}<span>尚未读取步骤</span></div>`;
  if (detail.error) return `<div class="run-card__loading run-card__loading--err">${icon('alert', 14)}<span>${esc(detail.error)}</span></div>`;
  const run = detail.run || {};
  const steps = detail.steps || [];
  const tools = steps.reduce((n, s) => n + (s.tool_calls?.length || 0), 0);
  return `<div class="run-detail">
    <div class="run-detail__bar">
      <span class="kicker">STEPS &amp; TOOL TRACE</span>
      <span class="run-detail__meta">${icon('spine', 12)} ${steps.length} 步 · ${icon('wrench', 12)} ${tools} 次工具调用${run.finished_at ? ` · 完成于 ${esc(fmtDateTime(run.finished_at))}` : ''}</span>
      ${run.change_id ? `<button type="button" class="text-link" data-action="go-change" data-change-id="${esc(run.change_id)}">查看变更 ${esc(run.change_id)} ${icon('arrow-right', 12)}</button>` : ''}
    </div>
    ${renderSteps(detail)}
  </div>`;
}

function renderRunCard(run) {
  const c = runCounts(run);
  const expanded = state.expanded.has(run.id);
  const tone = STATUS_TONE[run.status] || 'muted';
  const iconName = kindIcon(run.kind);
  const statusLabel = run.status_label || runStatusLabel(run.status);
  const dur = run.duration_ms != null ? fmtMs(run.duration_ms) : '';
  return `<article class="run-card run-card--${esc(run.status || 'success')} ${expanded ? 'is-open' : ''}" data-run-id="${esc(run.id)}" data-run-kind="${esc(run.kind || '')}">
    <div class="run-card__head">
      <div class="run-card__kind" aria-hidden="true">${icon(iconName, 18)}</div>
      <div class="run-card__main">
        <div class="run-card__titleline">
          <h3 class="run-card__title">${esc(run.kind_label || runKindLabel(run.kind))}</h3>
          <span class="pill pill--${tone} pill--xs">${icon(run.status === 'success' ? 'check-circle' : run.status === 'partial' ? 'alert-circle' : 'x-circle', 11)} ${esc(statusLabel)}</span>
          <span class="pill pill--outline pill--xs run-card__trigger">${icon('user', 11)} ${esc(run.trigger_label || runTriggerLabel(run.trigger))}</span>
          ${run.change_id ? `<button type="button" class="pill pill--outline pill--xs run-card__change" data-action="go-change" data-change-id="${esc(run.change_id)}" title="查看变更单">${icon('branch', 11)} ${esc(run.change_id)}</button>` : ''}
        </div>
        <div class="run-card__meta">
          <span class="run-card__id">${esc(run.id || '')}</span>
          <span>${icon('clock', 12)} ${esc(fmtDateTime(run.started_at))}</span>
          ${dur ? `<span>${icon('timer', 12)} 耗时 ${esc(dur)}</span>` : ''}
        </div>
        ${run.summary ? `<p class="run-card__summary">${esc(run.summary)}</p>` : ''}
        ${run.error ? `<p class="run-card__error">${icon('alert', 13)} ${esc(run.error)}</p>` : ''}
      </div>
      <div class="run-card__side">
        <div class="run-card__counts" aria-label="生成计数">
          <span class="run-count run-count--gen" title="生成"><b>${c.generated}</b><i>生成</i></span>
          <span class="run-count run-count--skip" title="跳过"><b>${c.skipped}</b><i>跳过</i></span>
          <span class="run-count run-count--fail" title="失败"><b>${c.failed}</b><i>失败</i></span>
        </div>
        <button type="button" class="btn btn--quiet btn--sm run-card__toggle" data-action="run-toggle" data-run-id="${esc(run.id)}" aria-expanded="${expanded}" aria-controls="run-detail-${esc(run.id)}">
          ${icon(expanded ? 'chevron-up' : 'chevron-down', 14)}<span>${expanded ? '收起步骤' : '展开步骤'}</span>
        </button>
      </div>
    </div>
    ${expanded ? `<div class="run-card__detail" id="run-detail-${esc(run.id)}">${renderDetailBody(run.id)}</div>` : ''}
  </article>`;
}

function renderTimeline(data) {
  const items = data?.items || [];
  if (!items.length) {
    if (data.kind) {
      return `<div class="panel runs-empty reveal">${emptyState({
        iconName: 'filter',
        title: `暂无「${esc(runKindLabel(data.kind))}」类型的运行记录`,
        desc: '换一个类型，或清除筛选查看全部账本。',
        action: `<button type="button" class="btn btn--ghost btn--sm" data-action="runs-kind" data-kind="">${icon('history', 14)}<span>查看全部运行</span></button>`,
      })}</div>`;
    }
    return `<div class="panel runs-empty reveal">${emptyState({
      iconName: 'history',
      title: '还没有运行记录',
      desc: '每次生成、变更重算、待办重算或采纳建议，都会在这里留下一条可追溯的账本。去画布或流水线运行一次吧。',
      action: `<div class="runs-empty__actions"><button type="button" class="btn btn--primary btn--sm" data-action="recalc-todo">${icon('rotate', 14)}<span>重算待办</span></button><button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="canvas">${icon('grid', 14)}<span>去项目画布</span></button></div>`,
    })}</div>`;
  }
  return `<div class="runs-timeline" id="runs-timeline" aria-live="polite">
    ${items.map((r) => renderRunCard(r)).join('')}
  </div>
  ${(data.total || 0) > items.length ? `<p class="runs-foot">${icon('info', 13)} 当前显示最近 ${items.length} 条，共 ${esc(data.total)} 条运行；更早的记录已归档在账本中。</p>` : ''}`;
}

export function render(ctx, data) {
  if (!store.detail?.project || !data) return noProjectState({ meta: store.meta });
  return `<div class="view-runs" data-runs-view>
    ${renderHead(ctx, data)}
    ${renderStats(data)}
    ${renderKindChips(data)}
    ${renderTimeline(data)}
  </div>`;
}

/* --------------------------------- 局部更新 -------------------------------- */

function repaint(root, viewEl) {
  const host = viewEl.querySelector('.runs-timeline')?.parentElement || viewEl;
  // 用整体替换保持统计/筛选/时间线一致，但只替换 view 内部（保留滚动位置）
  const y = window.scrollY;
  viewEl.innerHTML = render(null, state.data);
  window.scrollTo(0, y);
  // 重新绑定由外层委托处理；无额外监听
  return host;
}

/* --------------------------------- 动作 ---------------------------------- */

function currentDetail() {
  return store.detail || null;
}

async function toggleRun(ctx, viewEl, runId) {
  if (!runId) return;
  if (state.expanded.has(runId)) {
    state.expanded.delete(runId);
    repaint(null, viewEl);
    return;
  }
  state.expanded.add(runId);
  if (!state.details.has(runId)) {
    state.pending.add(runId);
    repaint(null, viewEl);
    try {
      const res = await api.getRun(runId);
      const run = res?.run || res || {};
      const steps = Array.isArray(res?.steps) ? res.steps : (Array.isArray(run.steps) ? run.steps : []);
      state.details.set(runId, { run, steps });
    } catch (e) {
      state.expanded.delete(runId);
      errorToast(e, '运行步骤读取失败');
    } finally {
      state.pending.delete(runId);
    }
  }
  repaint(null, viewEl);
}

function hasTodo(detail) {
  return !!detail?.changes?.open || (detail?.progress?.stale || 0) > 0;
}

async function doRecalc(ctx, viewEl, button) {
  const id = store.currentId;
  const detail = currentDetail();
  if (!id) return;
  if (!hasTodo(detail)) {
    toast('没有待办需要重算：当前提示词均为最新，也没有待处理变更。', { type: 'info', title: '暂无待办', duration: 3200 });
    return;
  }
  const open = detail?.changes?.open;
  const stale = detail?.progress?.stale || 0;
  const overlay = showBatchOverlay({
    title: open ? `正在推进变更 ${open.id}` : '正在重算过期待办',
    subtitle: '只重算受影响的提示词，不补生成空节点；完成后自动刷新画布与运行记录。',
    count: Math.max(1, stale || open?.remaining?.length || 1),
  });
  try {
    const res = await api.recalculate(id, { use_ai: null, trigger: 'ui' });
    await ctx.refresh({ rerender: false });
    overlay.close();
    if (res?.nothing_to_do) {
      await ctx.rerender();
      toast('没有待办需要重算：当前提示词均为最新。', { type: 'info', title: '暂无待办' });
      return;
    }
    emitProjectAndRuns('runs');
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

export function mount(ctx, root, data) {
  if (!store.detail?.project) return;
  const viewEl = root.querySelector('[data-runs-view]');
  if (!viewEl) return;

  viewEl.addEventListener('click', async (ev) => {
    const btn = ev.target instanceof Element ? ev.target.closest('[data-action]') : null;
    if (!btn || !viewEl.contains(btn)) return;
    const action = btn.dataset.action;
    if (['go', 'go-agent', 'open-agent', 'go-change', 'export-zip', 'new-project', 'reset-demo'].includes(action)) return; // app.js 全局
    if (action === 'run-toggle') {
      ev.preventDefault();
      await toggleRun(ctx, viewEl, btn.dataset.runId || '');
    } else if (action === 'runs-kind') {
      ev.preventDefault();
      const kind = btn.dataset.kind || '';
      ctx.go('runs', null, kind ? { kind } : null);
    } else if (action === 'runs-refresh') {
      ev.preventDefault();
      await ctx.rerender();
    } else if (action === 'recalc-todo') {
      ev.preventDefault();
      await doRecalc(ctx, viewEl, btn);
    }
  });
}

export { state as runsState };
