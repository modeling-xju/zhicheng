/**
 * runflow.js — 画布 / 运行记录共用的运行反馈：生成遮罩 + 结果回执弹窗。
 * 与流水线既有的 batch-overlay / batch-result 视觉语言保持一致。
 */
import { icon, esc, fmtDateTime, openModal } from './ui.js';
import { fmtTokens } from './view-utils.js';
import { runKindLabel, runTriggerLabel } from './store.js';

const RUN_LINES = [
  '正在铺纸，请稍候……',
  '研读脱敏上下文与上游版本……',
  '按 立 · 绘 · 造 · 守 · 炼 顺序落笔……',
  '做结构、追溯与预算自检……',
  '收笔归档，写入运行记录……',
];

export function showBatchOverlay({ title = '正在落笔', subtitle = '按执行顺序生成提示词，过程中请勿关闭页面。', count = 13 } = {}) {
  const host = document.getElementById('overlay-root') || document.body;
  const el = document.createElement('div');
  el.className = 'batch-overlay';
  el.setAttribute('role', 'status');
  el.setAttribute('aria-live', 'polite');
  el.innerHTML = `<div class="batch-overlay__sheet">
    <div class="batch-overlay__seal">${icon('spark', 26)}</div>
    <span class="kicker kicker--cinnabar">RUN IN PROGRESS</span>
    <h2 class="batch-overlay__title">${esc(title)}</h2>
    <p class="batch-overlay__sub" data-batch-sub>${esc(subtitle)}</p>
    <div class="batch-overlay__bar"><span data-batch-bar></span></div>
    <p class="batch-overlay__step"><span data-batch-step>${esc(RUN_LINES[0])}</span><span class="batch-overlay__count">0 / ${count}</span></p>
    <p class="batch-overlay__hint">${icon('info', 13)} 完成后会自动刷新画布、版本与运行记录，可在「运行记录」回看每一步。</p>
  </div>`;
  host.appendChild(el);
  let i = 0;
  const tick = setInterval(() => {
    i = Math.min(i + 1, count - 1);
    const bar = el.querySelector('[data-batch-bar]');
    const step = el.querySelector('[data-batch-step]');
    const cnt = el.querySelector('.batch-overlay__count');
    if (bar) bar.style.width = `${Math.max(6, Math.round(((i + 0.5) / count) * 92))}%`;
    if (step) step.textContent = RUN_LINES[Math.min(i, RUN_LINES.length - 1)];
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

export function renderResultRows({ generated = [], skipped = [], failed = [] } = {}) {
  const rows = [];
  for (const g of generated) {
    rows.push(`<li class="result-row result-row--ok">
      <span class="result-row__icon">${icon('check-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(g.id || '')} ${esc(g.name || '')}</b><span>v${g.version ?? '—'} · ${fmtTokens(g.tokens)} tokens${g.quality?.status ? ` · 质检 ${g.quality.status === 'pass' ? '通过' : g.quality.status === 'warn' ? '有提醒' : '未通过'}` : ''}${g.source?.ai ? ' · DeepSeek 增强' : ''}</span></span>
    </li>`);
  }
  for (const s of skipped) {
    rows.push(`<li class="result-row result-row--skip">
      <span class="result-row__icon">${icon('alert-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(s.id || '')} ${esc(s.name || '')}</b><span>已跳过：${esc(s.reason || s.skip_reason || '上游未就绪')}</span></span>
    </li>`);
  }
  for (const f of failed) {
    rows.push(`<li class="result-row result-row--fail">
      <span class="result-row__icon">${icon('x-circle', 16)}</span>
      <span class="result-row__main"><b>${esc(f.id || f.agent_key || '')} ${esc(f.name || '')}</b><span>${esc(f.error || f.message || '生成失败')}</span></span>
    </li>`);
  }
  return rows.join('');
}

/** 运行结果回执：用于画布与运行记录页的生成 / 重算。 */
export function showRunResult({
  title = '运行完成',
  kicker = 'RUN REPORT',
  subtitle = '本次运行已写入运行记录；旧版本仍保存在各提示词的版本历史中。',
  generated = [],
  skipped = [],
  failed = [],
  change = null,
  note = '',
  run = null,
  extraHtml = '',
  actions = null,
} = {}) {
  const counts = run?.counts || { generated: generated.length, skipped: skipped.length, failed: failed.length };
  const body = `<div class="batch-result">
    <div class="batch-result__summary">
      ${counts.generated ? `<span class="pill pill--dai">${icon('check-circle', 12)} 生成 ${counts.generated} 条</span>` : ''}
      ${counts.skipped ? `<span class="pill pill--gold">${icon('alert-circle', 12)} 跳过 ${counts.skipped} 条</span>` : ''}
      ${counts.failed ? `<span class="pill pill--cinnabar">${icon('x-circle', 12)} 失败 ${counts.failed} 条</span>` : ''}
      ${run ? `<span class="pill pill--outline">${icon('history', 12)} ${esc(runKindLabel(run.kind))} · ${esc(runTriggerLabel(run.trigger))}</span>` : ''}
      ${run?.id ? `<span class="pill pill--muted run-id-pill">${esc(run.id)}</span>` : ''}
      ${change ? `<span class="pill pill--${change.status === 'resolved' ? 'dai' : 'cinnabar'}">${icon('branch', 12)} ${esc(change.id)} ${change.status === 'resolved' ? '已闭环' : '仍待处理'}</span>` : ''}
    </div>
    ${note ? `<p class="batch-result__note">${icon('info', 13)} ${esc(note)}</p>` : ''}
    ${extraHtml || ''}
    ${generated.length || skipped.length || failed.length ? `<ul class="result-list">${renderResultRows({ generated, skipped, failed })}</ul>` : '<p class="muted">本次没有生成任何条目。</p>'}
  </div>`;
  return openModal({
    title,
    kicker,
    subtitle,
    body,
    size: 'md',
    actions: actions || [{ label: '知道了', variant: 'primary', value: true }],
  });
}

export function runResultNote({ res, remaining = [] } = {}) {
  const parts = [];
  if (res?.change) {
    parts.push(`变更 ${res.change.id}：${res.change.status === 'resolved' ? '已闭环' : `仍待处理（剩余 ${res.change.remaining?.length ?? remaining.length ?? 0} 条）`}。`);
  }
  if (remaining.length) parts.push(`仍有 ${remaining.length} 条因上游未就绪被跳过，补齐上游后再运行即可继续。`);
  return parts.join(' ');
}

export { fmtDateTime };
