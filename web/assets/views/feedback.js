/**
 * views/feedback.js — 反馈迭代：用后反馈 → 模板建议 → 一键应用 → 按序重生成 → A13 沉淀。
 */
import { api } from '../api.js';
import { store, allAgents, agentByKey } from '../store.js';
import { icon } from '../icons.js';
import { emitProjectChanged, emitRunsChanged } from '../events.js';
import {
  esc, toast, errorToast, fmtDateTime, fmtRelative, runBusy, openModal, stars,
  copyWithButton,
} from '../ui.js';
import { noProjectState, qualityMeta, fmtTokens } from '../view-utils.js';

const PRIORITY = {
  high: { label: '高优先', tone: 'cinnabar', icon: 'alert' },
  medium: { label: '中优先', tone: 'gold', icon: 'eye' },
  low: { label: '低优先', tone: 'muted', icon: 'info' },
};

const uiState = {
  draft: null,
  selected: new Set(),
  commentExpanded: new Set(),
};

function ensureDraft() {
  if (uiState.draft) return uiState.draft;
  const agents = allAgents();
  const q = store.route.query?.agent;
  const hit = q && agents.find((a) => a.key === q || a.id === q);
  const def = hit?.key || (agents.find((a) => a.key === 'diagrams')?.key) || agents[0]?.key || '';
  uiState.draft = { agentKey: def, rating: 0, outcome: '', tags: new Set(), comment: '', error: '' };
  return uiState.draft;
}

export async function load(ctx) {
  const id = store.currentId;
  if (!id) return { data: null, error: null };
  try {
    const data = await api.getFeedback(id);
    return { data, error: null };
  } catch (e) {
    return { data: null, error: e?.message || '反馈数据读取失败' };
  }
}

function findAgent(detail, key) {
  return (detail?.stages || []).flatMap((s) => s.agents || []).find((a) => a.key === key) || agentByKey(key);
}

function agentChip(detail, key, extra = '') {
  const a = findAgent(detail, key);
  if (!a) return '';
  return `<button type="button" class="fb-agent-chip" data-action="open-agent" data-agent-key="${esc(a.key)}"><span class="seal seal--xs seal--ink">${esc(a.glyph || '·')}</span><span>${esc(a.id)} ${esc(a.name)}</span>${extra}</button>`;
}

/* --------------------------------- 概览 ---------------------------------- */

function renderMetrics(summary) {
  const count = summary?.count ?? 0;
  const avg = Number(summary?.avg_rating ?? 0);
  const outcomes = summary?.outcomes || {};
  const total = (outcomes.success || 0) + (outcomes.partial || 0) + (outcomes.failed || 0);
  const pct = (n) => (total ? Math.round((n / total) * 100) : 0);
  const rows = [
    { value: 'success', label: '有效', color: '#2f6b5a', n: outcomes.success || 0 },
    { value: 'partial', label: '部分可用', color: '#b78a3c', n: outcomes.partial || 0 },
    { value: 'failed', label: '效果不佳', color: '#c0532b', n: outcomes.failed || 0 },
  ];
  return `<section class="fb-metrics reveal" aria-label="反馈概览">
    <div class="fb-metric fb-metric--count">
      <span class="kicker">FEEDBACKS</span>
      <div class="fb-metric__value">${count}<small>条</small></div>
      <span class="fb-metric__label">已收集的真实使用反馈</span>
    </div>
    <div class="fb-metric fb-metric--avg">
      <span class="kicker">AVG RATING</span>
      <div class="fb-metric__value">${count ? avg.toFixed(1) : '—'}<small>/ 5</small></div>
      <div class="fb-metric__stars">${count ? stars(avg, { showValue: false, size: 15 }) : '<span class="muted">还没有评分</span>'}</div>
    </div>
    <div class="fb-metric fb-metric--outcomes">
      <span class="kicker">OUTCOMES</span>
      <div class="fb-outcome-bar" role="img" aria-label="使用结果分布：有效 ${outcomes.success || 0}，部分可用 ${outcomes.partial || 0}，效果不佳 ${outcomes.failed || 0}">
        ${rows.map((r) => (r.n ? `<span style="width:${pct(r.n)}%;background:${r.color}" title="${r.label} ${r.n} 条"></span>` : '')).join('')}
        ${total === 0 ? '<span class="fb-outcome-bar__empty"></span>' : ''}
      </div>
      <div class="fb-outcome-legend">
        ${rows.map((r) => `<span><i style="background:${r.color}"></i>${r.label} <b>${r.n}</b></span>`).join('')}
      </div>
    </div>
    <div class="fb-metric fb-metric--flow">
      <span class="kicker">LOOP</span>
      <div class="fb-loop-mini">
        <span>反馈</span><i>${icon('arrow-right', 11)}</i><span>建议</span><i>${icon('arrow-right', 11)}</i><span>重生成</span><i>${icon('arrow-right', 11)}</i><span>A13</span>
      </div>
      <span class="fb-metric__label">每一条反馈，都会进入模板建议与 A13 复盘</span>
    </div>
  </section>`;
}

function renderTagBars(summary) {
  const tags = summary?.tags || {};
  const rows = Object.entries(tags).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  if (!rows.length) return '';
  const max = rows[0][1] || 1;
  return `<section class="panel fb-tags reveal">
    <div class="panel__head"><div><span class="kicker">ISSUE TAGS</span><h3 class="panel__title">高频问题标签</h3><p class="panel__desc">反馈里反复出现的问题，是下一轮提示词模板最该修的地方。</p></div></div>
    <ul class="fb-tagbars">
      ${rows.slice(0, 8).map(([key, n]) => {
        const label = store.meta?.feedback?.tagMap?.[key] || key;
        return `<li>
          <span class="fb-tagbars__label">${esc(label)}</span>
          <span class="fb-tagbars__track"><i style="width:${Math.max(8, Math.round((n / max) * 100))}%"></i></span>
          <b class="fb-tagbars__n">${n}</b>
        </li>`;
      }).join('')}
    </ul>
  </section>`;
}

function renderByAgent(detail, summary) {
  const byAgent = (summary?.by_agent || []).filter((x) => x.count > 0);
  if (!byAgent.length) return '';
  return `<section class="panel fb-byagent reveal">
    <div class="panel__head"><div><span class="kicker">BY AGENT</span><h3 class="panel__title">哪些工序最需要打磨</h3></div></div>
    <ul class="fb-byagent-list">
      ${byAgent.map((x) => {
        const a = findAgent(detail, x.agent_key);
        const tags = (x.top_tags || []).map((t) => store.meta?.feedback?.tagMap?.[t] || t);
        return `<li>
          <button type="button" class="fb-byagent__row" data-action="open-agent" data-agent-key="${esc(x.agent_key)}">
            <span class="seal seal--sm seal--ink">${esc(a?.glyph || '·')}</span>
            <span class="fb-byagent__main"><b>${esc(x.agent_id || a?.id || '')} ${esc(x.agent_name || a?.name || x.agent_key)}</b><span>${esc(tags.join(' · ') || '暂无标签')}</span></span>
            <span class="fb-byagent__stat"><b>${x.count}</b> 条 · 均分 ${Number(x.avg_rating || 0).toFixed(1)}</span>
            ${icon('chevron-right', 14)}
          </button>
        </li>`;
      }).join('')}
    </ul>
  </section>`;
}

/* -------------------------------- 建议区 --------------------------------- */

function renderSuggestions(ctx, detail, data) {
  const suggestions = data?.data?.summary?.suggestions || data?.summary?.suggestions || [];
  const agents = allAgents();
  return `<section class="fb-suggest reveal" id="fb-suggestions">
    <div class="fb-suggest__head">
      <div>
        <span class="kicker">TEMPLATE SUGGESTIONS</span>
        <h2 class="fb-suggest__title">模板优化建议</h2>
        <p class="fb-suggest__desc">由确定性规则引擎根据当前反馈与偏好生成：勾选采纳的建议，一键写入生成偏好并按顺序重生成全链路（已有提示词会各升一个版本，旧版自动归档）。</p>
      </div>
      <span class="pill pill--${suggestions.length ? 'gold' : 'muted'}">${icon(suggestions.length ? 'spark' : 'check-circle', 12)} ${suggestions.length ? `${suggestions.length} 条待应用` : '暂无待应用'}</span>
    </div>
    ${suggestions.length ? `<div class="fb-suggest__list">
      ${suggestions.map((s) => {
        const pr = PRIORITY[s.priority] || PRIORITY.medium;
        const checked = uiState.selected.has(s.id);
        return `<label class="suggest-card ${checked ? 'is-checked' : ''}" data-suggest-card="${esc(s.id)}">
          <span class="suggest-card__check">
            <input type="checkbox" data-suggestion-check value="${esc(s.id)}" ${checked ? 'checked' : ''} aria-label="选择建议：${esc(s.title)}">
            <span class="suggest-card__box">${icon('check', 13)}</span>
          </span>
          <span class="suggest-card__body">
            <span class="suggest-card__top">
              <span class="pill pill--${pr.tone} pill--xs">${icon(pr.icon, 10)} ${esc(pr.label)}</span>
              <span class="suggest-card__id">${esc(s.id)}</span>
              <h3 class="suggest-card__title">${esc(s.title)}</h3>
            </span>
            <p class="suggest-card__rationale">${esc(s.rationale || '')}</p>
            <div class="suggest-card__action">
              <span class="context-label">${icon('wrench', 12)} 将修改</span>
              <p>${esc(s.action || '')}</p>
              ${s.patch && Object.keys(s.patch).length ? `<div class="suggest-card__patch">${Object.entries(s.patch).map(([k, v]) => `<code>${esc(k)}: ${esc(Array.isArray(v) ? v.join(', ') : String(v))}</code>`).join('')}</div>` : ''}
            </div>
            <div class="suggest-card__meta">
              ${(s.evidence || []).length ? `<div class="suggest-card__evidence"><span class="context-label">证据</span><div class="tag-row">${s.evidence.map((e) => `<span class="tag tag--soft">${esc(e)}</span>`).join('')}</div></div>` : ''}
              ${(s.agents || []).length ? `<div class="suggest-card__agents"><span class="context-label">涉及工序</span><div class="tag-row">${s.agents.map((k) => agentChip(detail, k)).join('')}</div></div>` : ''}
            </div>
          </span>
        </label>`;
      }).join('')}
    </div>
    <div class="fb-suggest__bar">
      <div class="fb-suggest__bar-info">
        <span class="fb-suggest__count"><b data-suggest-count>${uiState.selected.size}</b> / ${suggestions.length} 条已选</span>
        <span class="fb-suggest__hint">${icon('info', 12)} 应用后将按 立 → 绘 → 造 → 守 → 炼 顺序重生成全部可生成提示词；若存在待处理变更会一并闭环。</span>
      </div>
      <div class="fb-suggest__bar-actions">
        <button type="button" class="btn btn--ghost btn--sm" data-action="select-all-suggestions">${icon('check', 14)}<span>全选</span></button>
        <button type="button" class="btn btn--primary" data-action="apply-suggestions" data-agent-count="${agents.length}" ${uiState.selected.size ? '' : 'disabled'}>${icon('spark', 16)}<span>应用所选并重生成全链路</span></button>
      </div>
    </div>` : `<div class="fb-suggest__empty">
      ${icon('check-circle', 26)}
      <div><b>暂无待应用建议</b><p>规则引擎会持续读取反馈：若出现「提示词太长 / 缺细节 / 技术栈不适配 / 图纸报错 / 评分点没对齐」等信号，就会在这里给出可一键应用的模板调整建议。也可以先提交一条新反馈，或直接查看 A13 沉淀。</p></div>
      <button type="button" class="btn btn--ghost btn--sm" data-action="focus-feedback-form">${icon('bubble', 14)}<span>去写一条反馈</span></button>
    </div>`}
  </section>`;
}

/* -------------------------------- 表单区 --------------------------------- */

function renderForm(ctx, detail, data) {
  const draft = ensureDraft();
  const detailAgents = (detail?.stages || []).flatMap((s) => s.agents || []);
  const agents = detailAgents.length ? detailAgents : allAgents();
  const outcomes = store.meta?.feedback?.outcomeRows || [];
  const tags = store.meta?.feedback?.tagRows || [];
  const agent = findAgent(detail, draft.agentKey);
  const selectedAgent = agent || agents[0];
  const pv = selectedAgent?.prompt?.version;
  return `<section class="panel fb-form-card reveal" id="feedback-form-card">
    <div class="panel__head">
      <div><span class="kicker">ADD FEEDBACK</span><h3 class="panel__title">写一条使用反馈</h3><p class="panel__desc">跑完一条提示词后，回来告诉我们它好不好用。评论会先脱敏再入库；提交后 A13 会被标记为需重生成。</p></div>
    </div>
    <form class="fb-form" id="feedback-form" novalidate>
      <div class="field">
        <label class="field__label" for="fb-agent">针对哪条提示词 <span class="field__req">*</span></label>
        <div class="select-wrap">
          <select class="input select" id="fb-agent" name="agent_key" data-fb-agent>
            ${agents.map((a) => `<option value="${esc(a.key)}" ${a.key === draft.agentKey ? 'selected' : ''}>${esc(a.id)} ${esc(a.name)}${a.prompt ? ` · v${a.prompt.version}` : ' · 未生成'}</option>`).join('')}
          </select>
          ${icon('chevron-down', 15)}
        </div>
        <p class="field__hint">${selectedAgent?.prompt ? `当前版本 v${pv}，反馈会记录在该版本上。` : '该提示词尚未生成；反馈仍会记录，但不会绑定版本。'}</p>
      </div>

      <div class="field">
        <span class="field__label" id="fb-rating-label">使用体验评分 <span class="field__req">*</span></span>
        <div class="fb-stars" role="radiogroup" aria-labelledby="fb-rating-label" data-fb-stars>
          ${[1, 2, 3, 4, 5].map((n) => `<label class="fb-stars__item ${draft.rating >= n ? 'is-on' : ''}" title="${n} 星">
            <input type="radio" name="fb-rating" value="${n}" ${draft.rating === n ? 'checked' : ''} aria-label="${n} 星">
            ${icon('star', 22)}
            <span>${n}</span>
          </label>`).join('')}
        </div>
        <p class="field__hint" data-fb-rating-hint>${draft.rating ? `${draft.rating} 星 · ${['', '完全不能用', '效果不佳', '勉强可用', '基本好用', '非常顺手'][draft.rating]}` : '1 = 完全不能用，5 = 非常顺手。'}</p>
      </div>

      <div class="field">
        <span class="field__label" id="fb-outcome-label">使用结果 <span class="field__req">*</span></span>
        <div class="fb-outcomes" role="radiogroup" aria-labelledby="fb-outcome-label">
          ${outcomes.map((o) => `<label class="fb-outcome-opt ${draft.outcome === o.value ? 'is-on' : ''}">
            <input type="radio" name="fb-outcome" value="${esc(o.value)}" ${draft.outcome === o.value ? 'checked' : ''}>
            <b>${esc(o.short || o.label)}</b><span>${esc(o.label)}</span>
          </label>`).join('')}
        </div>
      </div>

      <div class="field">
        <span class="field__label" id="fb-tags-label">问题标签 <span class="field__opt">可多选</span></span>
        <div class="fb-tagpick" role="group" aria-labelledby="fb-tags-label">
          ${tags.map((t) => `<label class="fb-tagchip ${draft.tags.has(t.value) ? 'is-on' : ''}">
            <input type="checkbox" name="fb-tag" value="${esc(t.value)}" ${draft.tags.has(t.value) ? 'checked' : ''}>
            <span>${esc(t.label)}</span>
          </label>`).join('')}
        </div>
      </div>

      <div class="field">
        <label class="field__label" for="fb-comment">具体评论 <span class="field__opt">选填 · ≤ 1000 字</span></label>
        <textarea class="input textarea" id="fb-comment" name="comment" rows="4" maxlength="1000" placeholder="哪一段最有用？哪一段太空泛？如果重写，你希望它补上什么？" data-fb-comment>${esc(draft.comment)}</textarea>
        <div class="field__foot"><span class="field__hint">${icon('lock', 12)} 手机号 / 邮箱 / 学号等敏感信息会在入库前自动脱敏。</span><span class="field__count" data-fb-count>${draft.comment.length} / 1000</span></div>
      </div>

      <div class="fb-form__error" data-fb-error role="alert" ${draft.error ? '' : 'hidden'}>${icon('alert-circle', 14)}<span>${esc(draft.error)}</span></div>
      <div class="fb-form__actions">
        <button type="submit" class="btn btn--primary" data-fb-submit>${icon('send', 15)}<span>提交反馈</span></button>
        <button type="button" class="btn btn--quiet btn--sm" data-action="reset-feedback-form" ${draft.comment || draft.rating || draft.outcome || draft.tags.size ? '' : 'disabled'}>${icon('refresh', 14)}<span>清空草稿</span></button>
        <span class="fb-form__note">${icon('info', 12)} 提交后可在下方列表看到，并触发 A13 过期提示。</span>
      </div>
    </form>
  </section>`;
}

/* ------------------------------- A13 联动 -------------------------------- */

function renderA13(ctx, detail) {
  const a13 = findAgent(detail, 'feedback');
  if (!a13) return '';
  const q = a13.prompt?.quality ? qualityMeta(a13.prompt.quality.status) : null;
  const st = a13.status;
  const p = a13.prompt;
  let tone = 'muted';
  let label = '尚未生成';
  if (p) {
    tone = p.stale ? 'gold' : 'dai';
    label = p.stale ? '需重生成' : '最新';
  } else if (st === 'ready') { tone = 'ink'; label = '可生成'; }
  const canGenerate = !p || p.stale;
  return `<section class="fb-a13 reveal" aria-label="A13 反馈迭代 Agent">
    <div class="fb-a13__seal">${icon('bubble', 22)}</div>
    <div class="fb-a13__body">
      <span class="kicker">A13 · FEEDBACK SYNTHESIS</span>
      <h2>反馈迭代 Agent</h2>
      <p>把反馈、模板建议与变更记录炼成下一轮改进清单，让每次使用结果都变成下一次的顺手。</p>
      <div class="fb-a13__status">
        <span class="pill pill--${tone}">${icon(tone === 'dai' ? 'check-circle' : tone === 'gold' ? 'alert-circle' : tone === 'ink' ? 'spark' : 'lock', 12)} ${esc(p ? `v${p.version} · ${label}` : label)}</span>
        ${p ? `<span class="fb-a13__meta">${icon('clock', 12)} ${esc(fmtDateTime(p.generated_at))} · ${esc(fmtTokens(p.tokens))} tokens</span>` : ''}
        ${q ? `<span class="pill pill--${q.tone} pill--xs">${icon(q.icon, 10)} ${esc(q.label)}${typeof p.quality.score === 'number' ? ` ${p.quality.score}` : ''}</span>` : ''}
        ${p?.stale ? `<span class="fb-a13__stale">${icon('alert-circle', 12)} ${esc((a13.stale_reasons || [])[0] || '反馈或上游已变化')}</span>` : ''}
      </div>
    </div>
    <div class="fb-a13__actions">
      ${canGenerate ? `<button type="button" class="btn btn--primary btn--sm" data-action="generate-a13" ${st === 'locked' ? 'disabled' : ''}>${icon('spark', 14)}<span>${p ? '重新生成 A13' : '生成 A13'}</span></button>` : ''}
      <button type="button" class="btn btn--ghost btn--sm" data-action="go-agent" data-agent-key="feedback">${icon('file-text', 14)}<span>${p ? '查看 A13 提示词' : '去阅读器'}</span></button>
      ${p ? `<button type="button" class="btn btn--ghost btn--sm" data-action="copy-a13">${icon('copy', 14)}<span>复制 A13</span></button>` : ''}
      ${st === 'locked' ? `<span class="fb-a13__hint">${icon('lock', 12)} 需先完成 A11 文档对齐与 A12 变更感知</span>` : ''}
    </div>
  </section>`;
}

/* ------------------------------- 反馈列表 -------------------------------- */

function renderList(detail, data) {
  const items = data?.data?.items || data?.items || [];
  if (!items.length) {
    return `<section class="panel fb-list reveal">
      <div class="panel__head"><div><span class="kicker">FEEDBACK LOG</span><h3 class="panel__title">反馈记录</h3></div></div>
      <div class="mini-empty">${icon('bubble', 24)}<p>还没有反馈。跑一条提示词，回来写下第一条真实体验；它会驱动模板建议与 A13 复盘。</p><button type="button" class="btn btn--ghost btn--sm" data-action="focus-feedback-form">${icon('edit', 14)}<span>写第一条反馈</span></button></div>
    </section>`;
  }
  return `<section class="panel fb-list reveal" id="fb-list">
    <div class="panel__head">
      <div><span class="kicker">FEEDBACK LOG</span><h3 class="panel__title">反馈记录</h3><p class="panel__desc">共 ${items.length} 条，最新在前。评论仅在入库前脱敏后的版本；点击 Agent 可跳到对应提示词。</p></div>
    </div>
    <ul class="fb-items">
      ${items.map((it) => {
        const tone = { success: 'dai', partial: 'gold', failed: 'cinnabar' }[it.outcome] || 'muted';
        const a = findAgent(detail, it.agent_key);
        const expanded = uiState.commentExpanded.has(it.id);
        const long = (it.comment || '').length > 120;
        return `<li class="fb-item" data-feedback-id="${esc(it.id)}">
          <div class="fb-item__head">
            <button type="button" class="fb-item__agent" data-action="open-agent" data-agent-key="${esc(it.agent_key)}">
              <span class="seal seal--sm seal--ink">${esc(a?.glyph || '·')}</span>
              <span><b>${esc(it.agent_id || a?.id || '')} ${esc(it.agent_name || a?.name || it.agent_key)}</b><small>${it.prompt_version ? `针对 v${it.prompt_version}` : '未绑定版本'} · ${esc(fmtDateTime(it.created_at, { withYear: true }))} · ${esc(fmtRelative(it.created_at))}</small></span>
            </button>
            <div class="fb-item__score">
              ${stars(it.rating, { showValue: true, size: 14 })}
              <span class="pill pill--${tone} pill--xs">${esc(it.outcome_label || it.outcome || '')}</span>
            </div>
          </div>
          ${(it.issue_tag_labels || it.issue_tags || []).length ? `<div class="tag-row fb-item__tags">${(it.issue_tag_labels || it.issue_tags || []).map((t) => `<span class="tag tag--soft">${esc(t)}</span>`).join('')}</div>` : ''}
          ${it.comment ? `<div class="fb-item__comment ${long && !expanded ? 'is-clamped' : ''}">
            <p>${esc(it.comment)}</p>
            ${long ? `<button type="button" class="text-link fb-item__more" data-action="toggle-comment" data-feedback-id="${esc(it.id)}">${icon(expanded ? 'chevron-up' : 'chevron-down', 13)}<span>${expanded ? '收起评论' : '展开全文'}</span></button>` : ''}
          </div>` : ''}
        </li>`;
      }).join('')}
    </ul>
  </section>`;
}

/* --------------------------------- 渲染 ---------------------------------- */

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  if (data?.error) {
    return `<div class="view-feedback">
      <header class="view-head"><div><div class="view-head__kicker"><span class="kicker">FEEDBACK LOOP</span><span class="rule rule--short"></span><span class="kicker kicker--muted">反馈迭代</span></div><h1 class="view-head__title">反馈迭代</h1></div></header>
      <div class="panel error-panel">${icon('alert', 20)}<div><b>反馈数据读取失败</b><p>${esc(data.error)}</p><button type="button" class="btn btn--ghost btn--sm" data-action="retry-view">${icon('refresh', 14)}<span>重新加载</span></button></div></div>
    </div>`;
  }
  if (!data?.data) return `<div class="view-feedback"><div class="view-loading">${icon('spinner', 18)} 正在整理反馈…</div></div>`;
  const summary = data.data.summary || {};
  const suggestions = summary.suggestions || [];
  if (uiState.selected.size) {
    const valid = new Set(suggestions.map((s) => s.id));
    uiState.selected = new Set([...uiState.selected].filter((id) => valid.has(id)));
  }
  return `<div class="view-feedback">
    <header class="view-head">
      <div>
        <div class="view-head__kicker"><span class="kicker">FEEDBACK LOOP</span><span class="rule rule--short"></span><span class="kicker kicker--muted">反馈迭代</span></div>
        <h1 class="view-head__title">反馈迭代</h1>
        <p class="view-head__desc">提示词不是写完就结束：把真实使用结果写回来，规则引擎会把它翻译成模板优化建议；采纳后一键更新偏好、按序重生成，再由 A13 反馈迭代 Agent 沉淀成下一轮的改进清单。</p>
        <div class="view-head__meta">
          <span class="meta-line">${icon('bubble', 13)} 已收集 <b>${summary.count ?? 0}</b> 条反馈</span>
          <span class="meta-line">${icon('spark', 13)} 待应用建议 <b>${suggestions.length}</b> 条</span>
          <span class="meta-line">${icon('branch', 13)} 当前档案 v<b>${esc(String(detail.project.metadata_version ?? 1))}</b></span>
          ${detail.changes?.open ? `<span class="meta-line meta-line--alert">${icon('alert', 13)} 变更 ${esc(detail.changes.open.id)} 待闭环</span>` : ''}
        </div>
      </div>
      <div class="view-head__actions">
        <button type="button" class="btn btn--ghost" data-action="go-agent" data-agent-key="feedback">${icon('bubble', 15)}<span>查看 A13 反馈迭代</span></button>
        <button type="button" class="btn btn--primary" data-action="focus-feedback-form">${icon('edit', 15)}<span>写一条反馈</span></button>
      </div>
    </header>

    ${renderMetrics(summary)}
    ${renderA13(ctx, detail)}

    <div class="fb-layout">
      <div class="fb-main">
        ${renderSuggestions(ctx, detail, data)}
        ${renderList(detail, data)}
      </div>
      <aside class="fb-side">
        ${renderForm(ctx, detail, data)}
        ${renderTagBars(summary)}
        ${renderByAgent(detail, summary)}
        <section class="panel fb-tips reveal">
          <div class="panel__head"><div><span class="kicker">WHY IT MATTERS</span><h3 class="panel__title">反馈如何变成改进？</h3></div></div>
          <ol class="how-list">
            <li><b>记录真实体验</b><span>评分、结果、问题标签与评论会绑定到具体提示词版本与当前档案。</span></li>
            <li><b>规则引擎给建议</b><span>例如多条反馈说「太长」，会建议切到精简档并降低预算；说「图纸报错」，会追加图纸语法与异常分支校验。</span></li>
            <li><b>一键应用并重生成</b><span>建议写入生成偏好 → 全链路按序重生成 → 新偏好进入上下文指纹，A13 同步更新。</span></li>
            <li><b>沉淀到 A13</b><span>反馈变化会使 A13 过期；重新生成后，改进清单与下一轮行动才会反映最新反馈。</span></li>
          </ol>
        </section>
      </aside>
    </div>
  </div>`;
}

/* --------------------------------- 行为 ---------------------------------- */

function setFormError(form, message) {
  const box = form.querySelector('[data-fb-error]');
  if (!box) return;
  if (message) {
    box.hidden = false;
    box.querySelector('span').textContent = message;
    ensureDraft().error = message;
  } else {
    box.hidden = true;
    ensureDraft().error = '';
  }
}

function syncSuggestionBar(view) {
  const checks = Array.from(view.querySelectorAll('[data-suggestion-check]'));
  if (!checks.length) return;
  const n = checks.filter((c) => c.checked).length;
  const countEl = view.querySelector('[data-suggest-count]');
  if (countEl) countEl.textContent = String(n);
  const btn = view.querySelector('[data-action="apply-suggestions"]');
  if (btn) btn.disabled = n === 0;
  checks.forEach((c) => c.closest('.suggest-card')?.classList.toggle('is-checked', c.checked));
}

function paintStars(form) {
  const draft = ensureDraft();
  const items = Array.from(form.querySelectorAll('.fb-stars__item'));
  items.forEach((it) => it.classList.toggle('is-on', Number(it.querySelector('input')?.value) <= draft.rating));
  const hint = form.querySelector('[data-fb-rating-hint]');
  if (hint) hint.textContent = draft.rating ? `${draft.rating} 星 · ${['', '完全不能用', '效果不佳', '勉强可用', '基本好用', '非常顺手'][draft.rating]}` : '1 = 完全不能用，5 = 非常顺手。';
}

async function submitFeedback(ctx, view) {
  const form = view.querySelector('#feedback-form');
  if (!form) return;
  const draft = ensureDraft();
  const commentEl = form.querySelector('[data-fb-comment]');
  const agentEl = form.querySelector('[data-fb-agent]');
  draft.agentKey = agentEl?.value || draft.agentKey;
  draft.comment = commentEl?.value || '';
  if (!draft.rating || draft.rating < 1 || draft.rating > 5) { setFormError(form, '请先选择 1–5 星评分。'); form.querySelector('.fb-stars__item')?.focus(); return; }
  if (!draft.outcome) { setFormError(form, '请选择使用结果：有效 / 部分可用 / 效果不佳。'); return; }
  if (draft.comment.length > 1000) { setFormError(form, '评论不能超过 1000 字，请精简后再提交。'); return; }
  setFormError(form, '');
  const submitBtn = form.querySelector('[data-fb-submit]');
  try {
    await runBusy(submitBtn, async () => {
      const res = await api.postFeedback(store.currentId, {
        agent_key: draft.agentKey,
        rating: draft.rating,
        outcome: draft.outcome,
        issue_tags: Array.from(draft.tags),
        comment: draft.comment.trim(),
      });
      uiState.draft = null;
      uiState.selected.clear();
      await ctx.refresh({ rerender: false });
      emitProjectChanged({ source: 'feedback' });
      emitRunsChanged({ source: 'feedback' });
      toast('反馈已记录，A13 反馈迭代 Agent 已标记需重生成', { type: 'success', title: '谢谢你的反馈', duration: 4000 });
      if (res?.a13_stale) {
        const a13 = findAgent(store.detail, 'feedback');
        if (a13?.prompt) toast('A13 当前版本已过期：可回到顶部重新生成 A13，让复盘纳入这条反馈。', { type: 'info', duration: 4200 });
      }
      await ctx.rerender();
    }, { busyText: '正在提交…' });
  } catch (e) {
    setFormError(form, e?.message || '提交失败，请稍后重试');
    errorToast(e, '反馈提交失败');
  }
}

async function applySuggestions(ctx, view, btn) {
  const ids = Array.from(view.querySelectorAll('[data-suggestion-check]:checked')).map((c) => c.value);
  if (!ids.length) return;
  const detail = store.detail;
  const prog = detail?.progress || {};
  const generated = prog.generated ?? 0;
  const suggestions = (detail?.feedback?.suggestions || []);
  if (generated > 0) {
    const chosen = suggestions.filter((s) => ids.includes(s.id));
    const ok = await openModal({
      title: '应用建议并重生成全链路',
      kicker: 'APPLY SUGGESTIONS',
      subtitle: '偏好更新后，所有可生成的提示词都会按执行顺序重新落笔并升版本。',
      body: `<div class="confirm-body">
        <p>将应用 <b>${chosen.length}</b> 条建议：</p>
        <ul class="confirm-list">${chosen.map((s) => `<li><b>${esc(s.title)}</b><span>${esc(s.action || '')}</span></li>`).join('')}</ul>
        <div class="inline-note inline-note--warn">${icon('alert', 13)}<span>当前已有 <b>${generated}</b> 条提示词；重生成会各升一个版本并归档旧版，A13 也会一并更新。期间请勿关闭页面。</span></div>
      </div>`,
      actions: [
        { label: '再想想', variant: 'ghost', value: false },
        { label: '应用并重生成', variant: 'primary', icon: 'spark', value: true, autofocus: true },
      ],
    });
    if (!ok) return;
  }
  const overlay = document.createElement('div');
  overlay.className = 'batch-overlay';
  overlay.setAttribute('role', 'status');
  overlay.setAttribute('aria-live', 'polite');
  overlay.innerHTML = `<div class="batch-overlay__card">
    <div class="batch-overlay__seal">${icon('spark', 24)}</div>
    <span class="kicker">APPLYING · ${ids.length} SUGGESTIONS</span>
    <h3>正在更新偏好并重生成…</h3>
    <p>先写入生成偏好，再按 立 → 绘 → 造 → 守 → 炼 顺序逐条落笔；A13 反馈迭代 Agent 会同步纳新。</p>
    <div class="batch-overlay__bar"><span></span></div>
  </div>`;
  document.body.appendChild(overlay);
  try {
    const res = await api.applySuggestions(store.currentId, { suggestion_ids: ids, regenerate: true, use_ai: null, trigger: 'feedback' });
    uiState.selected.clear();
    await ctx.refresh({ rerender: false });
    emitProjectChanged({ source: 'feedback' });
    emitRunsChanged({ source: 'feedback' });
    await ctx.rerender();
    const applied = res.applied || [];
    const gen = res.generated?.length || 0;
    const skipped = res.skipped?.length || 0;
    const failed = res.failed?.length || 0;
    const runId = res.run_id || '';
    toast(`已应用 ${applied.length} 条建议，重生成 ${gen} 条提示词${skipped ? `，跳过 ${skipped} 条` : ''}${failed ? `，失败 ${failed} 条` : ''}${runId ? ` · 运行 ${runId}` : ''}。`, { type: failed ? 'warning' : 'success', title: '建议已落地', duration: 4800 });
    const rows = (res.generated || []).map((g) => `<li class="result-row result-row--ok"><span class="result-row__icon">${icon('check-circle', 16)}</span><span class="result-row__main"><b>${esc(g.id || '')} ${esc(g.name || g.agent_key || '')}</b><span>v${esc(String(g.version ?? '—'))} · ${esc(fmtTokens(g.tokens))} tokens · 质检 ${esc(g.quality?.status === 'pass' ? '通过' : g.quality?.status === 'warn' ? '有提醒' : g.quality?.status === 'fail' ? '未通过' : '—')}${g.quality?.score != null ? ` ${g.quality.score} 分` : ''}</span></span></li>`).join('');
    const skipRows = (res.skipped || []).map((s) => `<li class="result-row result-row--skip"><span class="result-row__icon">${icon('alert-circle', 16)}</span><span class="result-row__main"><b>${esc(s.id || s.agent_key || '')} ${esc(s.name || '')}</b><span>${esc(s.reason || '上游未就绪')}</span></span></li>`).join('');
    const body = `<div class="batch-result">
      <div class="batch-result__summary">
        <span class="pill pill--dai">${icon('spark', 12)} 已应用 ${applied.length} 条建议</span>
        <span class="pill pill--ink">${icon('layers', 12)} 重生成 ${gen} 条</span>
        ${skipped ? `<span class="pill pill--gold">${icon('alert-circle', 12)} 跳过 ${skipped} 条</span>` : ''}
        ${res.change ? `<span class="pill pill--${res.change.status === 'resolved' ? 'dai' : 'cinnabar'}">${icon('branch', 12)} ${esc(res.change.id)} ${res.change.status === 'resolved' ? '已闭环' : '仍待处理'}</span>` : ''}
        ${runId ? `<span class="pill pill--muted run-id-pill">${icon('history', 12)} ${esc(runId)}</span>` : ''}
      </div>
      <div class="batch-result__applied">
        <span class="context-label">已应用建议</span>
        <ul>${applied.map((a) => `<li>${icon('check-circle', 14)} <b>${esc(a.title || a.id)}</b></li>`).join('')}</ul>
      </div>
      ${rows || skipRows ? `<ul class="result-list">${rows}${skipRows}</ul>` : ''}
      <div class="inline-note">${icon('info', 13)}<span>新的生成偏好已写入档案；A13 反馈迭代 Agent 已随全链路重生成。可查看 A13 或在生成偏好区核对变化。</span></div>
    </div>`;
    const picked = await openModal({
      title: '建议已应用，全链路已重生成',
      kicker: 'SUGGESTIONS APPLIED',
      subtitle: '新偏好已进入上下文指纹；旧版本已归档，可在阅读器的版本历史中回看。',
      body,
      size: 'md',
      actions: [
        { label: '留在反馈页', variant: 'ghost', value: 0 },
        ...(runId ? [{ label: '查看运行记录', variant: 'ghost', icon: 'history', value: 2 }] : []),
        { label: '查看 A13 提示词', variant: 'primary', icon: 'file-text', value: 1, autofocus: true },
      ],
    });
    if (picked === 2 && runId) ctx.go('runs', runId);
    else if (picked === 1) ctx.goAgent('feedback');
  } catch (e) {
    errorToast(e, '应用建议失败');
  } finally {
    overlay.remove();
  }
}

async function generateA13(ctx, btn) {
  try {
    await runBusy(btn, async () => {
      try {
        const res = await api.generateAgent(store.currentId, 'feedback', { use_ai: null, trigger: 'feedback' });
        await ctx.refresh({ rerender: false });
        emitProjectChanged({ source: 'feedback' });
        emitRunsChanged({ source: 'feedback' });
        await ctx.rerender();
        const q = res?.generation?.quality;
        const runNote = res?.run_id ? ` · 运行 ${res.run_id}` : '';
        toast(`A13 已生成${res?.prompt?.version ? ` v${res.prompt.version}` : ''}${q ? `，质检 ${q.status === 'pass' ? '通过' : q.status === 'warn' ? '有提醒' : '未通过'} ${q.score ?? ''}` : ''}${runNote}。`, { type: 'success', title: '反馈迭代 Agent 已更新', duration: 3600 });
      } catch (e) {
        if (e?.code === 'DEPS_MISSING') {
          const missing = e.details?.missing_deps || [];
          const detail = store.detail;
          const names = missing.map((k) => {
            const d = findAgent(detail, k);
            return d ? `${d.id} ${d.name}` : k;
          });
          const go = await openModal({
            title: '上游还没就绪',
            kicker: 'DEPS MISSING',
            body: `<div class="confirm-body"><p>A13 反馈迭代 Agent 依赖以下上游先完成：</p><ul class="confirm-list">${names.map((n) => `<li><b>${esc(n)}</b></li>`).join('')}</ul><div class="inline-note">${icon('info', 13)}<span>先到流水线补齐上游工序，再回来生成 A13。</span></div></div>`,
            actions: [{ label: '留在反馈页', variant: 'ghost', value: false }, { label: '去流水线', variant: 'primary', icon: 'arrow-right', value: true, autofocus: true }],
          });
          if (go) ctx.go('pipeline');
        } else {
          throw e;
        }
      }
    }, { busyText: '正在生成 A13…' });
  } catch (e) {
    errorToast(e, 'A13 生成失败');
  }
}

export function mount(ctx, root, data) {
  const view = root.querySelector('.view-feedback');
  if (!view || !data?.data) return;
  ensureDraft();
  syncSuggestionBar(view);

  // 表单事件
  const form = view.querySelector('#feedback-form');
  if (form) {
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      await submitFeedback(ctx, view);
    });
    form.addEventListener('change', (ev) => {
      const t = ev.target;
      const draft = ensureDraft();
      if (t.matches('input[name="fb-rating"]')) {
        draft.rating = Number(t.value) || 0;
        paintStars(form);
      } else if (t.matches('input[name="fb-outcome"]')) {
        draft.outcome = t.value;
        form.querySelectorAll('.fb-outcome-opt').forEach((el) => el.classList.toggle('is-on', el.querySelector('input')?.checked));
      } else if (t.matches('input[name="fb-tag"]')) {
        if (t.checked) draft.tags.add(t.value); else draft.tags.delete(t.value);
        t.closest('.fb-tagchip')?.classList.toggle('is-on', t.checked);
      } else if (t.matches('[data-fb-agent]')) {
        draft.agentKey = t.value;
      }
    });
    form.addEventListener('input', (ev) => {
      const t = ev.target;
      if (t.matches('[data-fb-comment]')) {
        const draft = ensureDraft();
        draft.comment = t.value;
        const c = form.querySelector('[data-fb-count]');
        if (c) { c.textContent = `${t.value.length} / 1000`; c.classList.toggle('is-over', t.value.length >= 1000); }
      }
    });
  }

  // 建议勾选变化
  view.addEventListener('change', (ev) => {
    const t = ev.target;
    if (t.matches('[data-suggestion-check]')) {
      if (t.checked) uiState.selected.add(t.value); else uiState.selected.delete(t.value);
      syncSuggestionBar(view);
    }
  });

  // 点击委托
  view.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-action]');
    if (!btn || !view.contains(btn)) return;
    const action = btn.dataset.action;
    if (['go', 'open-agent', 'go-change', 'go-stage', 'export-zip', 'new-project', 'reset-demo'].includes(action)) return;
    if (action === 'apply-suggestions') {
      ev.preventDefault();
      await applySuggestions(ctx, view, btn);
    } else if (action === 'select-all-suggestions') {
      ev.preventDefault();
      const checks = Array.from(view.querySelectorAll('[data-suggestion-check]'));
      const allOn = checks.every((c) => c.checked);
      checks.forEach((c) => { c.checked = !allOn; if (c.checked) uiState.selected.add(c.value); else uiState.selected.delete(c.value); });
      syncSuggestionBar(view);
    } else if (action === 'generate-a13') {
      ev.preventDefault();
      await generateA13(ctx, btn);
    } else if (action === 'copy-a13') {
      ev.preventDefault();
      try {
        const p = await api.getPrompt(store.currentId, 'feedback');
        await copyWithButton(btn, p.text || '', 'A13 提示词已复制（含隐藏绑定注释）');
      } catch (e) { errorToast(e, 'A13 提示词读取失败'); }
    } else if (action === 'focus-feedback-form') {
      ev.preventDefault();
      const card = view.querySelector('#feedback-form-card');
      card?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      setTimeout(() => view.querySelector('#fb-comment')?.focus({ preventScroll: true }), 320);
    } else if (action === 'reset-feedback-form') {
      ev.preventDefault();
      uiState.draft = null;
      await ctx.rerender();
      toast('草稿已清空', { type: 'info', duration: 1800 });
    } else if (action === 'toggle-comment') {
      ev.preventDefault();
      const id = btn.dataset.feedbackId;
      if (uiState.commentExpanded.has(id)) uiState.commentExpanded.delete(id); else uiState.commentExpanded.add(id);
      const item = btn.closest('.fb-item');
      const cm = item?.querySelector('.fb-item__comment');
      const open = uiState.commentExpanded.has(id);
      cm?.classList.toggle('is-clamped', !open);
      btn.innerHTML = `${icon(open ? 'chevron-up' : 'chevron-down', 13)}<span>${open ? '收起评论' : '展开全文'}</span>`;
    } else if (action === 'retry-view') {
      ev.preventDefault();
      await ctx.rerender();
    }
  });
}
