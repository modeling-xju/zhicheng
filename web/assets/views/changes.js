/**
 * views/changes.js — 变更感知：档案一改，算清「哪些提示词要重生成、为什么」，并按影响顺序闭环。
 */
import { api } from '../api.js';
import { store, allAgents, agentByKey } from '../store.js';
import { icon } from '../icons.js';
import { emitProjectChanged, emitRunsChanged } from '../events.js';
import {
  esc, toast, errorToast, fmtDateTime, fmtRelative, runBusy, loadingBlock, openModal,
} from '../ui.js';
import { noProjectState, qualityMeta } from '../view-utils.js';

const STATUS_META = {
  open: { label: '待处理', tone: 'cinnabar', icon: 'alert-circle', desc: '变更已生效，受影响提示词尚未全部重生成' },
  resolved: { label: '已闭环', tone: 'dai', icon: 'check-circle', desc: '所有受影响提示词均已按新档案重生成' },
  superseded: { label: '已被取代', tone: 'muted', icon: 'archive', desc: '被更新的一次变更取代，仅供追溯' },
};

export async function load(ctx) {
  const id = store.currentId;
  if (!id) return { data: null, error: null };
  try {
    const data = await api.listChanges(id);
    return { data, error: null };
  } catch (e) {
    return { data: null, error: e?.message || '变更记录读取失败' };
  }
}

function changeStatus(ev) {
  return STATUS_META[ev?.status] || STATUS_META.open;
}

function findAgent(detail, key) {
  return (detail?.stages || []).flatMap((s) => s.agents || []).find((a) => a.key === key) || agentByKey(key);
}

function agentDisplay(detail, key, fallback) {
  const a = findAgent(detail, key);
  return {
    key,
    id: fallback?.agent_id || a?.id || 'A??',
    name: fallback?.agent_name || a?.name || key,
    glyph: a?.glyph || '·',
    stage: fallback?.stage || a?.stage || '',
    stage_label: fallback?.stage_label || a?.stage_label || '',
  };
}

function pickSelected(data) {
  const list = data?.changes || [];
  const sub = store.route.sub;
  if (sub) {
    const hit = list.find((c) => c.id === sub);
    if (hit) return hit;
  }
  const open = data?.open_change || list.find((c) => c.status === 'open');
  return open || list[0] || null;
}

/* --------------------------------- 子组件 --------------------------------- */

function renderOpenCard(ctx, detail, ev) {
  const st = changeStatus(ev);
  const total = ev.impacted?.length || ev.total || 0;
  const done = ev.resolved_count ?? 0;
  const pct = total ? Math.round((done / total) * 100) : 0;
  const remaining = ev.remaining || [];
  const remainingNames = remaining.map((k) => {
    const d = agentDisplay(detail, k);
    return `${d.id} ${d.name}`;
  });
  return `<section class="change-open change-open--${esc(ev.status)} reveal" aria-label="待处理变更">
    <div class="change-open__head">
      <div class="change-open__mark">
        <span class="change-open__pin"></span>
        <div>
          <span class="kicker kicker--cinnabar">OPEN CHANGE · 待处理变更</span>
          <div class="change-open__title-row">
            <h2 class="change-open__id">${esc(ev.id)}</h2>
            <span class="pill pill--${st.tone}">${icon(st.icon, 12)} ${esc(st.label)}</span>
            <span class="change-open__time">${icon('clock', 12)} ${esc(fmtDateTime(ev.created_at, { withYear: true }))} · ${esc(fmtRelative(ev.created_at))}</span>
          </div>
          <p class="change-open__summary">${esc(ev.summary || '项目档案已更新')}</p>
          ${ev.note ? `<p class="change-open__note">${icon('edit', 12)} 变更说明：${esc(ev.note)}</p>` : ''}
        </div>
      </div>
      <div class="change-open__actions">
        <button type="button" class="btn btn--primary" data-action="regen-change" data-change-id="${esc(ev.id)}" data-regenerate="1">${icon('refresh', 16)}<span>按影响顺序重生成${remaining.length ? `（${remaining.length}）` : ''}</span></button>
        <button type="button" class="btn btn--ghost btn--sm" data-action="go-agent" data-agent-key="change">${icon('branch', 14)}<span>查看 A12 变更清单</span></button>
      </div>
    </div>
    <div class="change-open__progress">
      <div class="change-open__progress-top">
        <span>闭环进度 <b>${done}</b> / ${total} 条</span>
        <span>${pct}%</span>
      </div>
      <div class="change-open__bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}" aria-label="变更闭环进度"><span style="width:${Math.max(2, pct)}%"></span></div>
      <div class="change-open__stats">
        <span class="change-stat"><span class="change-stat__dot change-stat__dot--direct"></span>直接命中 <b>${(ev.impacted || []).filter((x) => x.direct).length}</b></span>
        <span class="change-stat"><span class="change-stat__dot change-stat__dot--indirect"></span>传递影响 <b>${(ev.impacted || []).filter((x) => !x.direct).length}</b></span>
        <span class="change-stat"><span class="change-stat__dot change-stat__dot--total"></span>共计 <b>${total}</b> 条提示词</span>
        <span class="change-stat change-stat--meta">${icon('layers', 12)} 元数据 v${esc(String(ev.from_version))} → v${esc(String(ev.to_version))}</span>
      </div>
    </div>
    ${remaining.length ? `<div class="change-open__remaining">
      ${icon('alert-circle', 15)}
      <div><b>还有 ${remaining.length} 条未重生成：</b>${esc(remainingNames.join('、'))}。<span>完成前置阶段后继续点击「按影响顺序重生成」，或先去流水线补齐上游。</span></div>
      <button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="pipeline">${icon('arrow-right', 13)}<span>去流水线</span></button>
    </div>` : ''}
  </section>`;
}

function renderDiff(ev) {
  const changes = ev.changes || [];
  if (!changes.length) return '';
  return `<section class="panel change-diff reveal">
    <div class="panel__head">
      <div><span class="kicker">FIELD DIFF</span><h3 class="panel__title">这次改了什么</h3><p class="panel__desc">灰底为修改前的脱敏值，朱砂高亮为修改后的脱敏值；长文本截断展示。</p></div>
      <span class="pill pill--muted">${icon('edit', 12)} ${changes.length} 个字段</span>
    </div>
    <div class="diff-table-wrap">
      <table class="diff-table">
        <thead><tr><th scope="col">字段</th><th scope="col">修改前</th><th scope="col">修改后</th></tr></thead>
        <tbody>
          ${changes.map((c) => `<tr>
            <th scope="row"><span class="diff-field">${esc(c.label || c.field || '字段')}</span>${c.field ? `<code class="diff-field__key">${esc(c.field)}</code>` : ''}</th>
            <td><div class="diff-old">${esc(c.old === '' || c.old === null || c.old === undefined ? '（空）' : String(c.old))}</div></td>
            <td><div class="diff-new">${esc(c.new === '' || c.new === null || c.new === undefined ? '（空）' : String(c.new))}</div></td>
          </tr>`).join('')}
        </tbody>
      </table>
    </div>
  </section>`;
}

function renderChain(detail, ev) {
  const direct = (ev.impacted || []).filter((x) => x.direct);
  const indirect = (ev.impacted || []).filter((x) => !x.direct);
  if (!direct.length && !indirect.length) return '';
  const fields = ev.changes?.map((c) => c.label || c.field).filter(Boolean) || [];
  const chip = (x, indirectFlag) => {
    const d = agentDisplay(detail, x.agent_key, x);
    return `<button type="button" class="chain-chip ${indirectFlag ? 'chain-chip--indirect' : 'chain-chip--direct'}" data-action="open-agent" data-agent-key="${esc(d.key)}">
      <span class="seal seal--xs ${indirectFlag ? 'seal--outline' : 'seal--cinnabar'}">${esc(d.glyph)}</span>${esc(d.id)} ${esc(d.name)}
    </button>`;
  };
  return `<section class="panel change-chain reveal">
    <div class="panel__head">
      <div><span class="kicker">IMPACT PATH</span><h3 class="panel__title">影响链路：字段 → 直接命中 → 传递影响</h3><p class="panel__desc">直连 Agent 直接读取了被改字段；其余 Agent 因为上游版本变化而一并失效——这就是「改一处，只重算该重算的那几处」。</p></div>
    </div>
    <div class="chain-flow">
      <div class="chain-flow__col">
        <span class="chain-flow__label"><span class="change-stat__dot change-stat__dot--field"></span>被改字段</span>
        <div class="chain-flow__chips">${fields.map((f) => `<span class="tag tag--outline">${esc(f)}</span>`).join('') || '<span class="muted">—</span>'}</div>
      </div>
      <span class="chain-flow__arrow" aria-hidden="true">${icon('arrow-right', 16)}</span>
      <div class="chain-flow__col">
        <span class="chain-flow__label"><span class="change-stat__dot change-stat__dot--direct"></span>直接命中 ${direct.length} 条</span>
        <div class="chain-flow__chips">${direct.map((x) => chip(x, false)).join('') || '<span class="muted">—</span>'}</div>
      </div>
      <span class="chain-flow__arrow" aria-hidden="true">${icon('arrow-right', 16)}</span>
      <div class="chain-flow__col">
        <span class="chain-flow__label"><span class="change-stat__dot change-stat__dot--indirect"></span>传递影响 ${indirect.length} 条</span>
        <div class="chain-flow__chips">${indirect.map((x) => chip(x, true)).join('') || '<span class="muted">—</span>'}</div>
      </div>
    </div>
  </section>`;
}

function renderMatrix(ctx, detail, ev) {
  if (!ev) return '';
  const impacted = ev.impacted || [];
  if (!impacted.length) {
    return `<section class="panel change-matrix reveal"><div class="mini-empty">${icon('branch', 22)}<p>这次变更没有命中任何提示词。</p></div></section>`;
  }
  const resolvedSet = new Set(ev.resolved_agents || []);
  const remainingSet = new Set(ev.remaining || []);
  const byKey = new Map(impacted.map((x) => [x.agent_key, x]));

  // 按阶段（执行顺序）分组
  const groups = [];
  for (const st of detail.stages || []) {
    const rows = [];
    for (const a of st.agents || []) {
      if (byKey.has(a.key)) rows.push(byKey.get(a.key));
    }
    if (rows.length) groups.push({ stage: st, rows });
  }
  for (const x of impacted) {
    if (!groups.some((g) => g.rows.includes(x))) {
      groups.push({ stage: { no: 0, verb: '·', label: x.stage_label || '其他', key: x.stage || 'other' }, rows: [x] });
    }
  }

  const isResolvedAll = ev.status === 'resolved';
  const rowState = (x) => {
    if (isResolvedAll || resolvedSet.has(x.agent_key)) return { cls: 'done', label: '已重生成', icon: 'check-circle', tone: 'dai' };
    if (remainingSet.has(x.agent_key)) return { cls: 'pending', label: '待重生成', icon: 'alert-circle', tone: 'cinnabar' };
    return { cls: 'pending', label: '待重生成', icon: 'alert-circle', tone: 'cinnabar' };
  };

  return `<section class="panel change-matrix reveal" id="impact-matrix">
    <div class="panel__head">
      <div>
        <span class="kicker">IMPACT MATRIX</span>
        <h3 class="panel__title">影响矩阵 · ${esc(ev.id)}</h3>
        <p class="panel__desc">按执行顺序（立 → 绘 → 造 → 守 → 炼）列出每条受影响提示词：为什么被命中、读取了哪些字段、是否已经重生成。</p>
      </div>
      <div class="matrix-legend">
        <span><i class="change-stat__dot change-stat__dot--direct"></i>直接读取被改字段</span>
        <span><i class="change-stat__dot change-stat__dot--indirect"></i>因上游变化而传递受影响</span>
      </div>
    </div>
    <div class="matrix">
      ${groups.map(({ stage, rows }) => `<div class="matrix__group">
        <div class="matrix__stage">
          <span class="matrix__stage-no">${stage.no ? `0${stage.no}` : '··'}</span>
          <span class="matrix__stage-verb">${esc(stage.verb || '')}</span>
          <span class="matrix__stage-label">${esc(stage.label || '')}</span>
          <span class="matrix__stage-count">${rows.length} 条</span>
        </div>
        <div class="matrix__rows">
          ${rows.map((x, idx) => {
            const d = agentDisplay(detail, x.agent_key, x);
            const rs = rowState(x);
            const flagged = ev.status === 'open' && (x.direct || remainingSet.has(x.agent_key));
            return `<div class="matrix-row matrix-row--${x.direct ? 'direct' : 'indirect'} matrix-row--${rs.cls} ${flagged ? 'is-flagged' : ''}" data-impact-agent="${esc(x.agent_key)}" data-impact-state="${rs.cls}">
              <div class="matrix-row__rail" aria-hidden="true">
                <span class="matrix-row__node matrix-row__node--${x.direct ? 'direct' : 'indirect'}">${x.direct ? icon('target', 11) : icon('link', 11)}</span>
                ${idx < rows.length - 1 ? '<span class="matrix-row__line"></span>' : ''}
              </div>
              <button type="button" class="matrix-row__agent" data-action="open-agent" data-agent-key="${esc(d.key)}" title="打开 ${esc(d.id)} 提示词">
                <span class="seal seal--sm ${x.direct ? 'seal--cinnabar' : 'seal--ink'}">${esc(d.glyph)}</span>
                <span class="matrix-row__agent-text"><b>${esc(d.id)} ${esc(d.name)}</b><span>${esc(x.stage_label || d.stage_label || '')}</span></span>
              </button>
              <div class="matrix-row__why">
                <div class="matrix-row__tags">
                  <span class="tag tag--${x.direct ? 'cinnabar' : 'outline'}">${x.direct ? '直接命中' : '传递影响'}</span>
                  ${(x.fields || []).map((f) => `<span class="tag tag--soft">${esc((store.meta?.fieldLabels || {})[f] || f)}</span>`).join('')}
                </div>
                <p class="matrix-row__reason">${esc(x.reason || (x.direct ? '直接读取被修改字段' : '上游提示词受影响'))}</p>
              </div>
              <div class="matrix-row__state">
                <span class="pill pill--${rs.tone}">${icon(rs.icon, 12)} ${esc(rs.label)}</span>
                ${ev.status === 'open' && rs.cls === 'pending' ? `<button type="button" class="btn btn--quiet btn--sm matrix-row__go" data-action="open-agent" data-agent-key="${esc(d.key)}">${icon('arrow-right', 12)}<span>去重生成</span></button>` : ''}
                ${rs.cls === 'done' ? `<span class="matrix-row__done-time">${esc(fmtRelative(ev.resolved_at || ev.created_at))}</span>` : ''}
              </div>
            </div>`;
          }).join('')}
        </div>
      </div>`).join('')}
    </div>
    <div class="matrix__foot">
      <span>${icon('info', 13)} 重生成顺序按执行顺序串行：上游先生成，下游才能读到最新版本；全部 impacted 重生成后变更单自动标记为「已闭环」。</span>
      ${ev.status === 'open' ? `<button type="button" class="btn btn--primary btn--sm" data-action="regen-change" data-change-id="${esc(ev.id)}" data-regenerate="1">${icon('refresh', 14)}<span>按影响顺序重生成</span></button>` : `<button type="button" class="btn btn--ghost btn--sm" data-action="export-zip">${icon('download', 14)}<span>导出闭环后的项目包</span></button>`}
    </div>
  </section>`;
}

function renderTimeline(detail, data, selected) {
  const list = data.changes || [];
  return `<section class="panel change-timeline reveal" aria-label="变更历史">
    <div class="panel__head">
      <div><span class="kicker">CHANGE LOG</span><h3 class="panel__title">变更时间线</h3><p class="panel__desc">每次保存档案的字段变化都会留下变更单；点选查看当时的字段差异、影响矩阵与闭环结果。</p></div>
      <span class="pill pill--muted">${icon('history', 12)} 共 ${list.length} 次</span>
    </div>
    ${list.length ? `<ol class="timeline">
      ${list.map((ev) => {
        const st = changeStatus(ev);
        const total = ev.impacted?.length || ev.total || 0;
        const done = ev.resolved_count ?? 0;
        const active = selected?.id === ev.id;
        return `<li class="timeline__item timeline__item--${esc(ev.status)} ${active ? 'is-active' : ''}">
          <button type="button" class="timeline__btn" data-action="select-change" data-change-id="${esc(ev.id)}" aria-current="${active ? 'true' : 'false'}">
            <span class="timeline__rail" aria-hidden="true"><i class="timeline__dot"></i></span>
            <span class="timeline__body">
              <span class="timeline__top">
                <b class="timeline__id">${esc(ev.id)}</b>
                <span class="pill pill--${st.tone} pill--xs">${icon(st.icon, 10)} ${esc(st.label)}</span>
                <span class="timeline__time">${esc(fmtDateTime(ev.created_at, { withYear: true }))}</span>
              </span>
              <span class="timeline__summary">${esc(ev.summary || '项目档案更新')}</span>
              <span class="timeline__meta">
                <span>${icon('layers', 11)} 影响 ${total} 条 · 闭环 ${done}/${total}</span>
                <span>${icon('edit', 11)} ${(ev.changes || []).length} 个字段</span>
                ${ev.status === 'resolved' && ev.resolved_at ? `<span>${icon('check-circle', 11)} ${esc(fmtDateTime(ev.resolved_at, { withYear: true }))} 闭环</span>` : ''}
                ${ev.status === 'superseded' ? `<span>${icon('archive', 11)} 已被新变更取代</span>` : ''}
              </span>
            </span>
            ${icon('chevron-right', 15)}
          </button>
        </li>`;
      }).join('')}
    </ol>` : `<div class="mini-empty">${icon('history', 22)}<p>还没有变更记录。到项目档案里改一个字段并保存，系统会自动生成第一张变更单。</p><button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="profile">${icon('edit', 14)}<span>去项目档案</span></button></div>`}
  </section>`;
}

function renderA12Card(ctx, detail, ev, open) {
  const a12 = findAgent(detail, 'change');
  if (!a12) return '';
  const q = a12.prompt?.quality ? qualityMeta(a12.prompt.quality.status) : null;
  const st = a12.status;
  const impactedHere = open && (open.impacted || []).some((x) => x.agent_key === 'change');
  let stateLine = '尚未生成';
  let tone = 'muted';
  if (a12.prompt) {
    stateLine = a12.prompt.stale ? `v${a12.prompt.version} · 待重算` : `v${a12.prompt.version} · 最新`;
    tone = a12.prompt.stale ? 'gold' : 'dai';
  } else if (st === 'ready') { stateLine = '可生成'; tone = 'ink'; }
  return `<section class="panel change-a12 reveal">
    <div class="change-a12__head">
      <span class="seal seal--md seal--ink">${esc(a12.glyph || '变')}</span>
      <div class="change-a12__title">
        <span class="kicker">A12 · CHANGE AWARENESS</span>
        <h3>${esc(a12.name || '变更感知 Agent')}</h3>
        <p>把每一次档案修改翻译成「改了什么、影响哪些提示词、按什么顺序重生成」，并沉淀为可追溯的变更清单。</p>
      </div>
      <span class="pill pill--${tone}">${icon(tone === 'dai' ? 'check-circle' : tone === 'gold' ? 'alert-circle' : tone === 'ink' ? 'spark' : 'lock', 12)} ${esc(stateLine)}</span>
    </div>
    ${impactedHere ? `<div class="inline-note inline-note--warn">${icon('branch', 13)}<span>当前待处理变更 <b>${esc(open.id)}</b> 也命中了 A12；按影响顺序重生成后，A12 变更清单会同步更新并自动闭环。</span></div>` : ''}
    ${a12.prompt?.stale ? `<div class="inline-note inline-note--warn">${icon('alert-circle', 13)}<span>${esc((a12.stale_reasons || [])[0] || '档案或反馈已变化')}，建议重生成 A12。</span></div>` : ''}
    ${!a12.prompt && st === 'locked' ? `<div class="inline-note">${icon('lock', 13)}<span>A12 依赖 A11 文档对齐 Agent 等上游；完成前置阶段后再生成。</span></div>` : ''}
    <div class="change-a12__actions">
      <button type="button" class="btn btn--primary btn--sm" data-action="go-agent" data-agent-key="change">${icon('file-text', 14)}<span>${a12.prompt ? '查看 A12 变更清单' : '去生成 A12'}</span></button>
      ${a12.prompt ? `<button type="button" class="btn btn--ghost btn--sm" data-action="copy-a12">${icon('copy', 14)}<span>复制 A12 提示词</span></button>` : ''}
      <button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="profile">${icon('edit', 14)}<span>去档案触发一次变更</span></button>
    </div>
  </section>`;
}

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  if (data?.error) {
    return `<div class="view-changes">
      <header class="view-head"><div><div class="view-head__kicker"><span class="kicker">CHANGE MATRIX</span><span class="rule rule--short"></span><span class="kicker kicker--muted">变更感知</span></div><h1 class="view-head__title">变更感知</h1></div></header>
      <div class="panel error-panel">${icon('alert', 20)}<div><b>变更记录读取失败</b><p>${esc(data.error)}</p><button type="button" class="btn btn--ghost btn--sm" data-action="retry-view">${icon('refresh', 14)}<span>重新加载</span></button></div></div>
    </div>`;
  }
  if (!data?.data) return `<div class="view-changes"><div class="view-loading">${icon('spinner', 18)} 正在翻阅变更记录…</div></div>`;

  const list = data.data.changes || [];
  const open = data.data.open_change || list.find((c) => c.status === 'open') || null;
  const selected = pickSelected(data.data);
  const selectedIsOpen = !!open && selected?.id === open.id;
  const selectedSt = selected ? changeStatus(selected) : null;
  const resolvedCount = list.filter((c) => c.status === 'resolved').length;

  return `<div class="view-changes">
    <header class="view-head">
      <div>
        <div class="view-head__kicker"><span class="kicker">CHANGE MATRIX</span><span class="rule rule--short"></span><span class="kicker kicker--muted">变更感知</span></div>
        <h1 class="view-head__title">变更感知</h1>
        <p class="view-head__desc">需求一变，不必把 13 条提示词全部推倒重来。修改档案后，系统按依赖链算出「直接命中」与「传递影响」，再按 立 → 绘 → 造 → 守 → 炼 的顺序逐条重生成，全部完成后自动闭环。</p>
        <div class="view-head__meta">
          <span class="meta-line">${icon('history', 13)} 变更记录 <b>${list.length}</b> 次</span>
          <span class="meta-line">${icon('check-circle', 13)} 已闭环 <b>${resolvedCount}</b> 次</span>
          <span class="meta-line">${icon('layers', 13)} 当前档案 v<b>${esc(String(detail.project.metadata_version ?? 1))}</b></span>
          ${open ? `<span class="meta-line meta-line--alert">${icon('alert', 13)} ${esc(open.id)} 待处理 · 剩余 ${open.remaining?.length ?? 0} 条</span>` : `<span class="meta-line meta-line--dai">${icon('shield', 13)} 当前没有待处理变更</span>`}
        </div>
      </div>
      <div class="view-head__actions">
        <button type="button" class="btn btn--ghost" data-action="go-agent" data-agent-key="change">${icon('branch', 15)}<span>查看 A12 变更清单</span></button>
        <button type="button" class="btn btn--primary" data-action="go" data-view="profile">${icon('edit', 15)}<span>去档案修改字段</span></button>
      </div>
    </header>

    ${open ? renderOpenCard(ctx, detail, open) : `<section class="change-clear reveal">
      <div class="change-clear__seal">${icon('shield', 26)}</div>
      <div class="change-clear__body">
        <span class="kicker kicker--dai">ALL CLEAR · 当前没有待处理变更</span>
        <h2>提示词与当前档案保持一致</h2>
        <p>${list.length ? `最近一次变更 ${esc(list[0].id)} ${list[0].status === 'resolved' ? '已闭环' : ''}：${esc(list[0].summary || '')}。` : '还没有变更记录。'}想看看影响面怎么算？到项目档案里修改任意字段并保存，系统会立刻生成一张变更单并计算影响矩阵。</p>
        <div class="change-clear__actions">
          <button type="button" class="btn btn--primary" data-action="go" data-view="profile">${icon('edit', 15)}<span>去档案改一个字段试试</span></button>
          ${list.length ? `<button type="button" class="btn btn--ghost" data-action="select-change" data-change-id="${esc(list[0].id)}">${icon('eye', 15)}<span>回看最近变更 ${esc(list[0].id)}</span></button>` : ''}
          <button type="button" class="btn btn--ghost" data-action="export-zip">${icon('download', 15)}<span>导出项目包</span></button>
        </div>
      </div>
      <div class="change-clear__stamp"><span>已闭环</span><small>${esc(String(resolvedCount).padStart(2, '0'))} 次</small></div>
    </section>`}

    ${selected ? `<div class="change-detail-head reveal">
      <div class="change-detail-head__left">
        <span class="kicker kicker--muted">${selectedIsOpen ? 'CURRENT OPEN CHANGE' : 'SELECTED EVENT'}</span>
        <h2 class="change-detail-head__title">${esc(selected.id)} <span class="change-detail-head__sep">/</span> ${esc(selected.summary || '变更详情')}</h2>
        <div class="change-detail-head__meta">
          <span class="pill pill--${selectedSt.tone}">${icon(selectedSt.icon, 12)} ${esc(selectedSt.label)}</span>
          <span>${icon('clock', 12)} ${esc(fmtDateTime(selected.created_at, { withYear: true }))}</span>
          <span>${icon('layers', 12)} v${esc(String(selected.from_version))} → v${esc(String(selected.to_version))}</span>
          <span>${icon('edit', 12)} 修改 ${(selected.changed_fields || []).length} 个字段</span>
          ${selected.resolved_at ? `<span>${icon('check-circle', 12)} 闭环于 ${esc(fmtDateTime(selected.resolved_at, { withYear: true }))}</span>` : ''}
        </div>
        ${selected.status === 'superseded' ? `<div class="inline-note inline-note--muted">${icon('archive', 13)}<span>这张变更单已被更新的变更取代（superseded）；以下为当时记录的影响与字段差异，仅供追溯。</span></div>` : ''}
        ${selectedSt.desc ? `<p class="change-detail-head__desc">${esc(selectedSt.desc)}</p>` : ''}
      </div>
      ${selectedIsOpen ? `<div class="change-detail-head__actions"><button type="button" class="btn btn--primary" data-action="regen-change" data-change-id="${esc(selected.id)}" data-regenerate="1">${icon('refresh', 15)}<span>按影响顺序重生成</span></button></div>` : ''}
    </div>
    ${renderDiff(selected)}
    ${renderChain(detail, selected)}
    ${renderMatrix(ctx, detail, selected)}` : ''}

    <div class="change-lower">
      ${renderTimeline(detail, data.data, selected)}
      <div class="change-lower__side">
        ${renderA12Card(ctx, detail, selected, open)}
        <section class="panel change-how reveal">
          <div class="panel__head"><div><span class="kicker">HOW IT WORKS</span><h3 class="panel__title">变更如何被感知？</h3></div></div>
          <ol class="how-list">
            <li><b>保存档案</b><span>只有字段值真的变化，元数据版本才 +1，并生成一张新的变更单；旧的开变更会被标记为「已被取代」。</span></li>
            <li><b>直连命中</b><span>每个字段都登记了读取它的 Agent：比如改了「预算 / 实际成本」，A03 挣值分析、A11 文档对齐会直接命中。</span></li>
            <li><b>沿依赖传递</b><span>被命中的 Agent 一变，依赖它的下游也全部需要重算，直到 A13 反馈迭代。</span></li>
            <li><b>按序重生成</b><span>按执行顺序串行重生成受影响提示词；上游完成后再生成下游，全部完成即自动闭环。</span></li>
          </ol>
          <p class="change-how__note">${icon('info', 12)} 只改生成偏好（档位 / 预算）不会产生变更单，但同样会让已生成提示词过期，需要重生成。</p>
        </section>
      </div>
    </div>
  </div>`;
}

/* --------------------------------- 行为 ---------------------------------- */

async function doRegenerate(ctx, cid, btn) {
  if (!cid) return;
  const selectedIsOpen = store.detail?.changes?.open?.id === cid;
  const total = store.detail?.changes?.open?.impacted?.length || 0;
  if (selectedIsOpen && total > 5) {
    const ok = await openModal({
      title: `按影响顺序重生成（${total} 条）`,
      kicker: 'REGENERATE IMPACTED',
      subtitle: '将按 立 → 绘 → 造 → 守 → 炼 的执行顺序串行重生成受影响提示词；每条都会升一个版本，旧版本自动归档。',
      body: `<div class="confirm-body"><p>当前待处理变更 <b>${esc(cid)}</b> 命中 <b>${total}</b> 条提示词。重生成期间请勿关闭页面；完成后变更单自动闭环（若上游未就绪的条目会保留为待处理）。</p><div class="inline-note">${icon('info', 13)}<span>也可以逐条进入阅读器重生成；两种方式都会记录到同一张变更单。</span></div></div>`,
      actions: [
        { label: '再想想', variant: 'ghost', value: false },
        { label: '开始重生成', variant: 'primary', icon: 'refresh', value: true, autofocus: true },
      ],
    });
    if (!ok) return;
  }
  const overlay = document.createElement('div');
  overlay.className = 'batch-overlay';
  overlay.setAttribute('role', 'status');
  overlay.setAttribute('aria-live', 'polite');
  overlay.innerHTML = `<div class="batch-overlay__card">
    <div class="batch-overlay__seal">${icon('branch', 24)}</div>
    <span class="kicker">REGENERATING · ${esc(cid)}</span>
    <h3>正在按影响顺序重生成…</h3>
    <p>先上游、后下游，逐条落笔并升版本；完成后自动闭环变更单。</p>
    <div class="batch-overlay__bar"><span></span></div>
  </div>`;
  document.body.appendChild(overlay);
  try {
    const res = await api.regenerateChange(store.currentId, cid, { use_ai: null, trigger: 'changes' });
    await ctx.refresh({ rerender: false });
    emitProjectChanged({ source: 'changes' });
    emitRunsChanged({ source: 'changes' });
    await ctx.rerender();
    const ch = res.change || {};
    const gen = res.generated?.length || 0;
    const rem = res.remaining?.length || 0;
    const skipped = res.skipped?.length || 0;
    const runNote = res.run_id ? ` · 运行 ${res.run_id}` : '';
    if (rem > 0) {
      toast(`已重生成 ${gen} 条，仍有 ${rem} 条因上游未就绪未重生成。完成前置阶段后可继续${runNote}。`, { type: 'warning', title: `变更 ${cid} 尚未闭环`, duration: 5600 });
    } else if (ch.status === 'resolved' || rem === 0) {
      toast(`变更 ${cid} 已闭环：${gen} 条受影响提示词已重生成${skipped ? `，跳过 ${skipped} 条` : ''}${runNote}。`, { type: 'success', title: '影响面已全部重算', duration: 4600 });
    }
    // 剩余未闭环时，补充引导弹窗
    if (rem > 0) {
      const remaining = res.remaining || [];
      const detail = store.detail;
      const rows = remaining.map((k) => {
        const d = agentDisplay(detail, k);
        return `<li class="result-row result-row--skip"><span class="result-row__icon">${icon('alert-circle', 16)}</span><span class="result-row__main"><b>${esc(d.id)} ${esc(d.name)}</b><span>上游尚未就绪，暂未重生成</span></span></li>`;
      }).join('');
      await openModal({
        title: '变更尚未完全闭环',
        kicker: 'PARTIALLY RESOLVED',
        subtitle: `已重生成 ${gen} 条；以下 ${rem} 条需要先补齐前置阶段。`,
        body: `<div class="batch-result"><div class="batch-result__summary"><span class="pill pill--dai">${icon('check-circle', 12)} 生成 ${gen} 条</span>${skipped ? `<span class="pill pill--gold">${icon('alert-circle', 12)} 跳过 ${skipped} 条</span>` : ''}<span class="pill pill--cinnabar">${icon('clock', 12)} 剩余 ${rem} 条</span></div><ul class="result-list">${rows}</ul><p class="batch-result__note">${icon('info', 13)} 完成前序阶段（例如 A01–A05）后，回到本页再次点击「按影响顺序重生成」即可继续闭环。</p></div>`,
        actions: [
          { label: '留在变更页', variant: 'ghost', value: false },
          { label: '去流水线补齐上游', variant: 'primary', icon: 'arrow-right', value: true, autofocus: true },
        ],
      }).then((go) => { if (go) ctx.go('pipeline'); });
    }
  } catch (e) {
    errorToast(e, '按影响顺序重生成失败');
  } finally {
    overlay.remove();
  }
}

export function mount(ctx, root, data) {
  const view = root.querySelector('.view-changes');
  if (!view || !data?.data) return;
  view.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-action]');
    if (!btn || !view.contains(btn)) return;
    const action = btn.dataset.action;
    if (['go', 'open-agent', 'go-change', 'go-stage', 'export-zip', 'new-project', 'reset-demo'].includes(action)) return;
    if (action === 'regen-change') {
      ev.preventDefault();
      await doRegenerate(ctx, btn.dataset.changeId, btn);
    } else if (action === 'select-change') {
      ev.preventDefault();
      ctx.go('changes', btn.dataset.changeId);
    } else if (action === 'copy-a12') {
      ev.preventDefault();
      const { copyWithButton } = await import('../ui.js');
      try {
        const p = await api.getPrompt(store.currentId, 'change');
        await copyWithButton(btn, p.text || '', 'A12 变更清单提示词已复制（含隐藏绑定注释）');
      } catch (e) {
        errorToast(e, 'A12 提示词读取失败');
      }
    } else if (action === 'retry-view') {
      ev.preventDefault();
      await ctx.rerender();
    }
  });
}
