/**
 * views/profile.js — 项目档案：四大板块表单 + 生成偏好 + 脱敏记录 + 保存生成变更单 + 危险区。
 * 保存逻辑：只提交差异字段；字段变化 → 生成变更单并跳转变更感知；仅偏好变化 → 不生成变更单、提示词待重生成。
 */
import { api } from '../api.js';
import {
  store, meta as getMeta, refreshData, projectData, fieldLabel, templateList,
} from '../store.js';
import { icon, glyphSeal } from '../icons.js';
import { emitProjectChanged, emitRunsChanged } from '../events.js';
import { onProjectChanged as onAssistantProjectChanged } from '../assistant.js';
import {
  esc, toast, errorToast, fmtDateTime, fmtRelative, runBusy, confirmDialog,
} from '../ui.js';
import {
  renderProfileForm, renderSettingsForm, initProfileForm, collectProfileData,
  collectSettings, validateProfileData, validateSettings, applyFieldErrors,
  clearFieldErrors, errorsFromApi, diffProfileData, diffSettings, impactPreview,
} from '../form.js';
import {
  noProjectState, healthMeta, fmtMoney, fmtRatio, fmtTokens, splitTitle,
} from '../view-utils.js';
import { CHANGE_NOTE_PRESETS, ALL_FIELDS } from '../constants.js';

const KNOWN_KEYS = new Set(ALL_FIELDS.map((f) => f.key));
const SETTING_LABELS = {
  detail_level: '详情档位',
  token_budget: 'Token 预算',
  include_examples: '示例指令',
  extra_checks: '追加校验项',
};

let ui = {
  original: null,
  originalSettings: null,
  note: '',
  maskingOpen: false,
  saveError: '',
};

/* --------------------------------- 辅助 --------------------------------- */

function safeSettings(raw) {
  const m = getMeta();
  const defaults = m?.settingsDefaults || {};
  const base = { detail_level: 'standard', token_budget: 5000, include_examples: true, extra_checks: [], ...defaults, ...(raw || {}) };
  base.extra_checks = Array.isArray(base.extra_checks) ? base.extra_checks : [];
  return base;
}

function snapshot(root) {
  return {
    data: collectProfileData(root),
    settings: collectSettings(root, getMeta()),
  };
}

function levelLabel(value) {
  const lv = (getMeta()?.detailLevels || []).find((x) => x.value === value);
  if (lv) return lv.label;
  return { concise: '精简', standard: '标准', detailed: '详尽' }[value] || value;
}

function maskChip(types) {
  const entries = Object.entries(types || {});
  if (!entries.length) return '';
  return entries.map(([t, n]) => `<span class="mask-type">${esc(t)}<i>×${esc(n)}</i></span>`).join('');
}

/** 根据当前表单值估算 EVM（与服务端口径一致的最简公式；保存后以服务端为准）。 */
function estimateEvm(data) {
  const budget = Number(data.budget);
  const actual = Number(data.actual_cost);
  const planned = Number(data.planned_weeks);
  const elapsed = Number(data.elapsed_weeks);
  const percent = Number(data.percent_complete);
  if (![budget, actual, planned, elapsed, percent].every(Number.isFinite)) return null;
  if (planned <= 0 || budget <= 0 || actual <= 0) return null;
  const ratio = Math.max(0, Math.min(elapsed / planned, 1));
  const pv = budget * ratio;
  const ev = budget * (Math.max(0, Math.min(percent, 100)) / 100);
  const spi = pv > 0 ? ev / pv : null;
  const cpi = actual > 0 ? ev / actual : null;
  if (spi === null || cpi === null) return null;
  return { spi, cpi };
}

/* --------------------------------- 渲染 --------------------------------- */

function renderHeader(ctx, detail) {
  const p = detail.project;
  const data = p.data || {};
  const openChange = detail.changes?.open;
  const masking = p.masking || { count: 0 };
  return `<header class="view-head">
    <div class="view-head__main">
      <span class="kicker kicker--cinnabar">${icon('edit', 13)} PROJECT DOSSIER · 档案</span>
      <h1 class="view-title">项目档案</h1>
      <p class="view-desc">档案是一切提示词的源头：改一个字段，系统会算清「哪些提示词必须重生成、为什么」，并开出一张可闭环的变更单。带 <span class="ink-mark">朱砂点</span> 的是必填项。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('book', 13)} ${esc(p.code || 'ZC')}</span>
        <span class="meta-line">${icon('layers', 13)} 档案版本 v${esc(p.metadata_version ?? 1)}</span>
        <span class="meta-line">${icon('clock', 13)} 最近保存 ${esc(fmtRelative(p.updated_at))}</span>
        <span class="meta-line">${icon('shield', 13)} 脱敏记录 ${esc(masking.count ?? 0)} 条</span>
        ${detail.from_doc?.filename ? `<span class="meta-line">${icon('file', 13)} 来源：《${esc(detail.from_doc.filename)}》</span>` : ''}
      </div>
    </div>
    <div class="view-head__actions">
      <button type="button" class="btn btn--ghost" data-action="go" data-view="changes">${icon('branch', 15)}<span>变更记录${detail.changes?.count ? ` · ${detail.changes.count}` : ''}</span></button>
      <button type="button" class="btn btn--primary" data-profile-save disabled>${icon('check', 15)}<span data-save-label>保存更改</span></button>
    </div>
  </header>
  ${openChange ? `<div class="open-change-strip" role="note">
    <span class="open-change-strip__icon">${icon('branch', 16)}</span>
    <div class="open-change-strip__text"><b>有一张待处理的变更单 ${esc(openChange.id)}</b><span>${esc(openChange.note || '档案字段已更新')} · 影响 ${esc((openChange.affected || []).length || openChange.affected_count || 0)} 条提示词尚未全部重生成。</span></div>
    <button type="button" class="btn btn--primary btn--sm" data-action="go" data-change-id="${esc(openChange.id)}">${icon('arrow-right', 14)}<span>去处理变更单</span></button>
  </div>` : ''}`;
}

function renderSaveCard(ctx, detail) {
  const p = detail.project;
  const masking = p.masking || {};
  return `<section class="panel side-card save-card" aria-labelledby="save-card-title">
    <header class="side-card__head">
      <div>
        <span class="kicker kicker--ink">BEFORE YOU SAVE</span>
        <h3 class="side-card__title" id="save-card-title">保存前，先看清影响</h3>
      </div>
      <span class="save-state" data-save-state>${icon('check', 13)} 已同步</span>
    </header>
    <div class="dirty-summary" data-dirty-summary>
      <p class="dirty-empty">${icon('info', 14)} 还没有改动。改一个档案字段，这里会即时列出将受影响的提示词与传递链。</p>
    </div>
    <div class="note-wrap" data-note-wrap hidden>
      <label class="note-label" for="profile-change-note">变更说明 <small>可选 · ≤200 字 · 会脱敏后写入变更单</small></label>
      <textarea id="profile-change-note" class="input" rows="2" maxlength="200" placeholder="例如：范围调整，新增「评价信用」模块" data-change-note>${esc(ui.note || '')}</textarea>
      <div class="note-presets" role="group" aria-label="常用变更说明">
        ${CHANGE_NOTE_PRESETS.map((t) => `<button type="button" class="note-preset" data-note-preset="${esc(t)}">${esc(t)}</button>`).join('')}
      </div>
    </div>
    <div class="save-error" data-save-error role="alert" hidden></div>
    <div class="save-actions">
      <button type="button" class="btn btn--primary btn--block" data-profile-save disabled>${icon('check', 15)}<span data-save-label>保存更改</span></button>
      <div class="save-actions__row">
        <button type="button" class="btn btn--quiet btn--sm" data-profile-discard disabled>${icon('rotate', 14)}<span>放弃改动</span></button>
        <button type="button" class="btn btn--quiet btn--sm" data-action="go-agent" data-agent-key="metadata">${icon('file', 14)}<span>看 A11 元数据</span></button>
      </div>
    </div>
    <ul class="save-rules">
      <li>${icon('branch', 13)} <span><b>改动字段</b>：保存后生成变更单，跳转变更感知，逐条闭环重生成。</span></li>
      <li>${icon('sliders', 13)} <span><b>只改偏好</b>：不生成变更单；提示词指纹变化，标记为待重生成。</span></li>
      <li>${icon('lock', 13)} <span>敏感信息在入库与展示前脱敏，原始值仅留在本机 SQLite。</span></li>
    </ul>
  </section>`;
}

function renderEvmCard(ctx, detail) {
  const evm = detail.evm || {};
  const hm = healthMeta(evm.health) || { label: evm.health_label || '—', tone: 'ink' };
  return `<section class="panel side-card evm-snapshot" aria-labelledby="evm-snap-title">
    <header class="side-card__head">
      <div>
        <span class="kicker kicker--ink">EARNED VALUE</span>
        <h3 class="side-card__title" id="evm-snap-title">挣值快照</h3>
      </div>
      <span class="health-pill health-pill--${esc(hm.tone || 'ink')}">${esc(evm.health_label || hm.label || '—')}</span>
    </header>
    <div class="evm-snap-grid">
      <div class="evm-snap-cell"><span class="evm-snap-cell__k">SPI</span><b class="evm-snap-cell__v" data-evm-spi>${esc(fmtRatio(evm.spi))}</b><small>进度绩效</small></div>
      <div class="evm-snap-cell"><span class="evm-snap-cell__k">CPI</span><b class="evm-snap-cell__v" data-evm-cpi>${esc(fmtRatio(evm.cpi))}</b><small>成本绩效</small></div>
      <div class="evm-snap-cell"><span class="evm-snap-cell__k">EAC</span><b class="evm-snap-cell__v">${esc(evm.eac != null ? fmtMoney(evm.eac, { compact: true }) : '—')}</b><small>完工估算</small></div>
      <div class="evm-snap-cell"><span class="evm-snap-cell__k">VAC</span><b class="evm-snap-cell__v">${esc(evm.vac != null ? fmtMoney(evm.vac, { compact: true }) : '—')}</b><small>完工偏差</small></div>
    </div>
    <div class="evm-preview" data-evm-preview hidden></div>
    <p class="side-card__foot">${esc(evm.status_label || evm.summary || '按当前预算、周期与完成度换算；保存后由服务端重新计算。')}</p>
    <button type="button" class="text-link" data-action="go" data-view="evm">打开挣值体检 ${icon('arrow-right', 14)}</button>
  </section>`;
}

function renderMaskingCard(detail) {
  const masking = detail.project?.masking || { count: 0, fields: [], types: {} };
  const fields = Array.isArray(masking.fields) ? masking.fields : [];
  const count = masking.count ?? 0;
  return `<section class="panel side-card masking-card" aria-labelledby="masking-title">
    <header class="side-card__head">
      <div>
        <span class="kicker kicker--ink">PRIVACY TRACE</span>
        <h3 class="side-card__title" id="masking-title">脱敏记录</h3>
      </div>
      <span class="count-badge ${count ? 'count-badge--cinnabar' : ''}">${icon('shield', 13)} ${esc(count)} 条</span>
    </header>
    <p class="side-card__desc">${count
      ? '下列敏感信息在进入提示词、图纸与导出包之前已被替换为掩码；原始值只保留在本机 SQLite。'
      : '当前档案未命中手机号、邮箱、身份证等敏感模式；原始值仅保存在本机 SQLite，不会出现在提示词或导出包中。'}</p>
    ${fields.length ? `<div class="mask-list" data-mask-list ${ui.maskingOpen ? '' : 'hidden'}>
      ${fields.map((f) => `<div class="mask-item">
        <div class="mask-item__head"><b>${esc(f.label || fieldLabel(f.field))}</b><span>${esc(f.field || '')}</span></div>
        <div class="mask-item__chips">${maskChip(f.types)}</div>
        ${Array.isArray(f.previews) && f.previews.length ? `<div class="mask-item__previews">${f.previews.map((x) => `<code>${esc(x)}</code>`).join('')}</div>` : ''}
      </div>`).join('')}
    </div>` : ''}
    ${fields.length ? `<button type="button" class="text-link mask-toggle" data-mask-toggle aria-expanded="${ui.maskingOpen}">${ui.maskingOpen ? '收起明细' : `展开 ${fields.length} 个字段的脱敏明细`} ${icon('arrow-right', 13)}</button>` : ''}
    ${count ? `<div class="mask-types">${maskChip(masking.types)}</div>` : ''}
  </section>`;
}

function renderDangerCard(detail) {
  const p = detail.project;
  const count = detail.progress?.generated ?? 0;
  return `<section class="panel side-card danger-card" aria-labelledby="danger-title">
    <header class="side-card__head">
      <div>
        <span class="kicker kicker--cinnabar">DANGER ZONE</span>
        <h3 class="side-card__title" id="danger-title">危险区</h3>
      </div>
    </header>
    <p class="side-card__desc">重置演示数据会恢复到初始 seed（主项目 13 条提示词、次项目 5 条、无 open 变更）；删除项目会连同提示词版本、变更单与反馈一并清除，不可恢复。</p>
    <div class="danger-actions">
      <button type="button" class="btn btn--ghost btn--sm" data-profile-reset-demo>${icon('reset', 14)}<span>重置演示数据</span></button>
      <button type="button" class="btn btn--danger btn--sm" data-profile-delete>${icon('trash', 14)}<span>删除当前项目</span></button>
    </div>
    <p class="side-card__foot">当前项目「${esc(splitTitle(p.data?.name || '未命名').main || '—')}」已有 ${esc(count)} 条提示词、${esc(detail.changes?.count ?? 0)} 条变更记录。</p>
  </section>`;
}

export function render(ctx, data) {
  const { meta } = ctx;
  if (!store.detail?.project) {
    return `<div class="view view-profile">${noProjectState({ meta })}</div>`;
  }
  const detail = store.detail;
  const p = detail.project;
  const s = safeSettings(p.settings);
  const openChange = detail.changes?.open;
  const templates = templateList();
  return `<div class="view view-profile">
    ${renderHeader(ctx, detail)}
    <div class="profile-layout">
      <div class="profile-main">
        <section class="panel form-panel" aria-label="项目档案表单">
          <div class="form-panel__ribbon" aria-hidden="true"><span>档案 · 脱敏后入库</span><i></i></div>
          ${renderProfileForm({ data: p.data || {}, idPrefix: 'pf' })}
        </section>
        <section class="panel prefs-panel" id="profile-prefs" aria-labelledby="prefs-title">
          <header class="form-section__head form-section__head--slim">
            <div class="form-section__no" aria-hidden="true">05</div>
            <div class="form-section__title-wrap">
              <span class="kicker kicker--ink">GENERATION PREFERENCES</span>
              <h3 class="form-section__title" id="prefs-title">生成偏好</h3>
              <p class="form-section__desc">档位、预算、示例与追加校验会进入每条提示词的上下文指纹；改动后旧提示词会被标记为待重生成，但不生成变更单。</p>
            </div>
            <span class="prefs-current">当前：${esc(levelLabel(s.detail_level))} · ${esc(fmtTokens(s.token_budget))} tokens${s.extra_checks.length ? ` · 追加校验 ${esc(s.extra_checks.length)} 条` : ''}</span>
          </header>
          ${renderSettingsForm({ settings: s, meta: getMeta(), idPrefix: 'pfset' })}
          <p class="prefs-footnote">${icon('info', 13)} 保存偏好后，已生成的提示词不会自动变化；请到提示词流水线点「重生成」或「一键生成全部」以应用新偏好。</p>
        </section>
      </div>
      <aside class="profile-aside" aria-label="保存与档案侧栏">
        ${renderSaveCard(ctx, detail)}
        ${renderEvmCard(ctx, detail)}
        ${renderMaskingCard(detail)}
        ${renderDangerCard(detail)}
        ${templates.length ? `<section class="panel side-card tpl-hint-card">
          <span class="kicker kicker--ink">TEMPLATES</span>
          <h3 class="side-card__title">想再开一个项目？</h3>
          <p class="side-card__desc">基于 3 套课程模板或空白档案新建；新项目不会自动生成提示词，由你沿五阶段逐步推进。</p>
          <button type="button" class="btn btn--ghost btn--sm btn--block" data-action="new-project">${icon('plus', 14)}<span>从模板新建项目</span></button>
        </section>` : ''}
      </aside>
    </div>
    <div class="save-bar" data-save-bar hidden>
      <div class="save-bar__info">
        <span class="save-bar__dot" aria-hidden="true"></span>
        <span data-save-bar-text>有未保存的改动</span>
      </div>
      <div class="save-bar__actions">
        <button type="button" class="btn btn--quiet btn--sm" data-profile-discard>${icon('rotate', 14)}<span>放弃</span></button>
        <button type="button" class="btn btn--primary btn--sm" data-profile-save>${icon('check', 14)}<span data-save-label>保存更改</span></button>
      </div>
    </div>
  </div>`;
}

/* --------------------------------- 脏状态同步 --------------------------------- */

function setSaveError(root, message) {
  ui.saveError = message || '';
  const el = root.querySelector('[data-save-error]');
  if (el) {
    el.hidden = !message;
    el.textContent = message || '';
  }
}

function currentDirty(root) {
  if (!ui.original) return { data: {}, settings: {}, dataKeys: [], settingKeys: [] };
  const cur = snapshot(root);
  const data = diffProfileData(cur.data, ui.original.data);
  const settings = diffSettings(cur.settings, ui.original.settings, getMeta());
  return {
    data,
    settings,
    dataKeys: Object.keys(data),
    settingKeys: Object.keys(settings),
  };
}

function saveLabelText(d) {
  if (!d) return '保存更改';
  if (d.dataKeys.length) return '保存并生成变更单';
  if (d.settingKeys.length) return '保存生成偏好';
  return '保存更改';
}

function renderDirtySummary(root, d) {
  const box = root.querySelector('[data-dirty-summary]');
  if (!box) return;
  if (!d.dataKeys.length && !d.settingKeys.length) {
    box.innerHTML = `<p class="dirty-empty">${icon('info', 14)} 还没有改动。改一个档案字段，这里会即时列出将受影响的提示词与传递链。</p>`;
    return;
  }
  const parts = [];
  if (d.dataKeys.length) {
    const imp = impactPreview(d.dataKeys);
    const agents = (imp.all || []).map((k) => (getMeta()?.agents || []).find((a) => a.key === k)).filter(Boolean);
    parts.push(`<div class="dirty-block">
      <div class="dirty-block__head"><span class="dirty-block__k">档案字段</span><span class="dirty-block__n">${esc(d.dataKeys.length)} 项改动</span></div>
      <div class="dirty-fields">${d.dataKeys.map((k) => `<span class="dirty-field">${esc(fieldLabel(k))}</span>`).join('')}</div>
      <div class="dirty-impact">
        <span class="dirty-impact__arrow">${icon('branch', 14)}</span>
        <div>
          <p><b>直接触发 ${esc(imp.directCount)} 条</b> · 沿依赖链传递共 <b>${esc(imp.total)} 条</b>提示词将标记为待重生成。</p>
          <div class="dirty-impact__chips">${agents.map((a) => `<span class="agent-mini" title="${esc(a.id)} ${esc(a.name)}"><b>${esc(a.id)}</b>${esc(a.glyph || '')}</span>`).join('')}</div>
        </div>
      </div>
      <p class="dirty-note">${icon('info', 13)} 保存后生成变更单并跳转变更感知；旧提示词不会被自动覆盖，直到你逐条重生成。</p>
    </div>`);
  }
  if (d.settingKeys.length) {
    const labels = d.settingKeys.map((k) => SETTING_LABELS[k] || k);
    parts.push(`<div class="dirty-block dirty-block--prefs">
      <div class="dirty-block__head"><span class="dirty-block__k">生成偏好</span><span class="dirty-block__n">${esc(d.settingKeys.length)} 项改动</span></div>
      <div class="dirty-fields">${labels.map((k) => `<span class="dirty-field dirty-field--pref">${esc(k)}</span>`).join('')}</div>
      <p class="dirty-note">${icon('info', 13)} 偏好只改上下文指纹：不生成变更单，已生成提示词将变为「待重生成」。</p>
    </div>`);
  }
  box.innerHTML = parts.join('');
}

function updateEvmPreview(root, d) {
  const box = root.querySelector('[data-evm-preview]');
  if (!box) return;
  if (!d || !d.dataKeys.length || !ui.original) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  const cur = snapshot(root).data;
  const est = estimateEvm(cur);
  const old = estimateEvm(ui.original.data);
  if (!est) {
    box.hidden = false;
    box.innerHTML = `<span class="evm-preview__k">按当前填写</span><span class="evm-preview__none">预算 / 实际成本 / 周期 / 完成度尚不完整，保存后由服务端重算 EVM。</span>`;
    return;
  }
  const delta = (a, b) => {
    if (a == null || b == null || !Number.isFinite(a) || !Number.isFinite(b)) return '';
    const diff = a - b;
    if (Math.abs(diff) < 0.0005) return '';
    return `<em class="${diff >= 0 ? 'up' : 'down'}">${diff >= 0 ? '▲' : '▼'} ${Math.abs(diff).toFixed(2)}</em>`;
  };
  box.hidden = false;
  box.innerHTML = `<span class="evm-preview__k">${icon('spark', 13)} 按当前填写预估</span>
    <span class="evm-preview__v">SPI ${esc(est.spi.toFixed(3))} ${delta(est.spi, old?.spi)}</span>
    <span class="evm-preview__v">CPI ${esc(est.cpi.toFixed(3))} ${delta(est.cpi, old?.cpi)}</span>
    <span class="evm-preview__hint">保存后以服务端重算为准</span>`;
}

/** 同步脏状态到所有保存按钮、保存条、变更说明区与侧栏摘要。 */
function syncDirty(root) {
  const d = currentDirty(root);
  const dirty = d.dataKeys.length > 0 || d.settingKeys.length > 0;
  const label = saveLabelText(d);

  root.querySelectorAll('[data-save-label]').forEach((el) => { el.textContent = label; });
  root.querySelectorAll('[data-profile-save]').forEach((btn) => {
    btn.disabled = !dirty || ui.saving;
    btn.classList.toggle('is-dirty', dirty);
    btn.setAttribute('aria-disabled', String(!dirty || ui.saving));
  });
  root.querySelectorAll('[data-profile-discard]').forEach((btn) => { btn.disabled = !dirty || ui.saving; });
  root.querySelectorAll('[data-save-bar]').forEach((el) => { el.hidden = !dirty; });
  root.querySelectorAll('[data-note-wrap]').forEach((el) => { el.hidden = d.dataKeys.length === 0; });

  const state = root.querySelector('[data-save-state]');
  if (state) {
    state.classList.toggle('is-dirty', dirty);
    state.innerHTML = dirty ? `${icon('edit', 13)} ${d.dataKeys.length ? `改动 ${esc(d.dataKeys.length)} 个字段` : ''}${d.dataKeys.length && d.settingKeys.length ? ' + ' : ''}${d.settingKeys.length ? `偏好 ${esc(d.settingKeys.length)} 项` : ''}未保存` : `${icon('check', 13)} 已同步`;
  }
  const barText = root.querySelector('[data-save-bar-text]');
  if (barText) {
    barText.textContent = d.dataKeys.length
      ? `有 ${d.dataKeys.length} 个字段改动未保存${d.settingKeys.length ? `，另有 ${d.settingKeys.length} 项偏好改动` : ''}`
      : `有 ${d.settingKeys.length} 项生成偏好改动未保存`;
  }
  renderDirtySummary(root, d);
  updateEvmPreview(root, d);
  return d;
}

/* --------------------------------- 保存 --------------------------------- */

function keysOf(obj) {
  return Object.keys(obj || {});
}

async function doSave(ctx, root) {
  if (ui.saving) return;
  const d = currentDirty(root);
  if (!d.dataKeys.length && !d.settingKeys.length) {
    toast('还没有改动需要保存', { type: 'info' });
    return;
  }
  clearFieldErrors(root);
  setSaveError(root, '');
  const { data, settings } = snapshot(root);

  // 局部校验：只校验被改动的字段 + 完整偏好
  const dataErrors = validateProfileData(data).errors || {};
  const relevantDataErrors = {};
  for (const key of d.dataKeys) {
    if (dataErrors[key]) relevantDataErrors[key] = dataErrors[key];
  }
  const settingErrors = d.settingKeys.length ? validateSettings(settings, getMeta()) : {};
  if (Object.keys(relevantDataErrors).length || Object.keys(settingErrors).length) {
    if (Object.keys(relevantDataErrors).length) applyFieldErrors(root, relevantDataErrors);
    const firstMsg = Object.values(relevantDataErrors)[0] || Object.values(settingErrors)[0] || '请检查填写内容';
    setSaveError(root, firstMsg);
    errorToast({ message: firstMsg }, '保存失败，请先修正标红的字段');
    return;
  }

  const payload = {};
  if (d.dataKeys.length) payload.data = d.data;
  if (d.settingKeys.length) payload.settings = settings;
  if (d.dataKeys.length) {
    const noteEl = root.querySelector('[data-change-note]');
    const note = (noteEl?.value || '').trim();
    if (note) payload.change_note = note;
  }

  ui.saving = true;
  const buttons = Array.from(root.querySelectorAll('[data-profile-save]'));
  buttons.forEach((b) => { b.disabled = true; });
  const active = buttons[0];
  let res;
  try {
    res = await runBusy(active, () => api.patchProject(store.currentId, payload), { busyText: '正在保存并计算影响…' });
  } catch (err) {
    ui.saving = false;
    syncDirty(root);
    const details = err?.details;
    const mapped = errorsFromApi(details, KNOWN_KEYS);
    if (Object.keys(mapped).length) {
      applyFieldErrors(root, mapped);
      setSaveError(root, Object.values(mapped)[0]);
    } else {
      setSaveError(root, err?.message || '保存失败，请稍后重试');
    }
    errorToast(err, '保存失败');
    return;
  }
  ui.saving = false;

  const changed = res?.changed_fields || [];
  const change = res?.change || null;
  const settingsChanged = !!res?.settings_changed || d.settingKeys.length > 0;
  ui.note = '';

  // 刷新本地数据（不立即重绘，避免打断跳转/提示）
  try {
    await ctx.refresh({ rerender: false });
  } catch {
    /* 刷新失败不阻塞主流程，后续 rerender 会再次读取 */
  }
  emitProjectChanged({ source: 'profile' });

  if (change?.id) {
    toast(`档案已保存，已生成变更单 ${change.id}${changed.length ? `（${changed.length} 个字段）` : ''}`, {
      type: 'success', title: '变更单已开出', duration: 3600,
    });
    ctx.go('changes', change.id);
    return;
  }

  if (changed.length && settingsChanged) {
    toast(`档案与生成偏好已保存；${changed.length} 个字段已更新，相关提示词待重生成`, { type: 'success', title: '保存成功' });
  } else if (changed.length) {
    toast(`档案已保存（${changed.length} 个字段）；本次未产生变更单`, { type: 'success', title: '保存成功' });
  } else {
    toast('生成偏好已保存；已生成提示词被标记为待重生成，请到流水线重生成以应用新偏好', {
      type: 'success', title: '偏好已保存', duration: 4600,
    });
  }
  await ctx.rerender();
}

async function doDiscard(ctx, root) {
  const d = currentDirty(root);
  if (!d.dataKeys.length && !d.settingKeys.length) return;
  ui.note = '';
  await ctx.rerender();
  toast('已放弃未保存的改动', { type: 'info' });
}

async function doDelete(ctx) {
  const p = store.detail?.project;
  if (!p) return;
  const name = splitTitle(p.data?.name || '未命名项目').main || '未命名项目';
  const ok = await confirmDialog({
    kicker: 'DELETE PROJECT',
    title: `删除「${name}」？`,
    message: `将永久删除项目档案、${store.detail?.progress?.generated ?? 0} 条提示词及其历史版本、${store.detail?.changes?.count ?? 0} 条变更记录与全部反馈。此操作不可恢复，也不会自动恢复演示数据。`,
    confirmLabel: '确认删除项目',
    cancelLabel: '先不删',
    danger: true,
    iconName: 'trash',
  });
  if (!ok) return;
  try {
    const res = await api.deleteProject(p.id);
    toast(`已删除项目「${name}」${res?.deleted ? '' : ''}`, { type: 'success', title: '项目已删除' });
    onAssistantProjectChanged();
    await refreshData();
    emitProjectChanged({ source: 'profile' });
    emitRunsChanged({ source: 'profile' });
    await ctx.rerender();
    ctx.go('overview');
  } catch (err) {
    errorToast(err, '删除项目失败');
  }
}

async function doResetDemo(ctx, root, btn) {
  const ok = await confirmDialog({
    kicker: 'RESET DEMO DATA',
    title: '重置演示数据？',
    message: '会清空当前所有项目、提示词版本、变更记录与反馈，并恢复初始 seed：主项目「拾光集市」13 条提示词、次项目 5 条提示词、无 open 变更。你新建的项目也会被删除。',
    confirmLabel: '重置为初始演示数据',
    cancelLabel: '取消',
    danger: true,
    iconName: 'reset',
  });
  if (!ok) return;
  ui.saving = true;
  try {
    await runBusy(btn || root.querySelector('[data-profile-reset-demo]'), () => api.resetDemo(), { busyText: '正在恢复 seed…' });
    onAssistantProjectChanged();
    await refreshData();
    emitProjectChanged({ source: 'profile' });
    emitRunsChanged({ source: 'profile' });
    toast('演示数据已恢复到初始状态：主项目 13 条、次项目 5 条、无待处理变更', { type: 'success', title: '已重置演示数据', duration: 4200 });
    await ctx.rerender();
    ctx.go('overview');
  } catch (err) {
    errorToast(err, '重置演示数据失败');
  } finally {
    ui.saving = false;
  }
}

/* --------------------------------- 挂载 --------------------------------- */

export function mount(ctx, root, data) {
  const detail = store.detail;
  if (!detail?.project) {
    root.querySelectorAll('[data-action="new-project"]').forEach((b) => b.addEventListener('click', () => ctx.openNewProject?.()));
    return;
  }
  const viewEl = root.querySelector('.view-profile') || root;
  const p = detail.project;

  // 原始快照
  ui.original = {
    data: { ...(p.data || {}) },
    settings: safeSettings(p.settings),
  };
  ui.saving = false;
  ui.saveError = '';
  const noteEl = viewEl.querySelector('[data-change-note]');
  if (noteEl && ui.note) noteEl.value = ui.note;

  initProfileForm(viewEl, {
    meta: getMeta(),
    onChange: () => {
      setSaveError(viewEl, '');
      syncDirty(viewEl);
    },
  });

  if (noteEl) {
    noteEl.addEventListener('input', () => {
      ui.note = noteEl.value;
    });
  }

  viewEl.addEventListener('click', async (ev) => {
    const target = ev.target.closest('[data-action], [data-profile-save], [data-profile-discard], [data-profile-delete], [data-profile-reset-demo], [data-note-preset], [data-mask-toggle]');
    if (!target || !viewEl.contains(target)) return;

    // 全局动作交给 app.js
    if (target.matches('[data-action]')) {
      const globalActions = ['go', 'open-agent', 'go-agent', 'go-change', 'go-stage', 'export-zip', 'new-project', 'reset-demo', 'stage-filter'];
      if (globalActions.includes(target.dataset.action)) return;
    }

    if (target.matches('[data-profile-save]')) {
      ev.preventDefault();
      await doSave(ctx, viewEl);
      return;
    }
    if (target.matches('[data-profile-discard]')) {
      ev.preventDefault();
      if (ui.saving) return;
      await doDiscard(ctx, viewEl);
      return;
    }
    if (target.matches('[data-profile-delete]')) {
      ev.preventDefault();
      await doDelete(ctx);
      return;
    }
    if (target.matches('[data-profile-reset-demo]')) {
      ev.preventDefault();
      await doResetDemo(ctx, viewEl, target);
      return;
    }
    if (target.matches('[data-note-preset]')) {
      ev.preventDefault();
      const text = target.dataset.notePreset || '';
      if (noteEl) {
        noteEl.value = text;
        ui.note = text;
        noteEl.focus();
        try { noteEl.setSelectionRange(text.length, text.length); } catch { /* ignore */ }
      }
      return;
    }
    if (target.matches('[data-mask-toggle]')) {
      ev.preventDefault();
      ui.maskingOpen = !ui.maskingOpen;
      const list = viewEl.querySelector('[data-mask-list]');
      if (list) list.hidden = !ui.maskingOpen;
      target.setAttribute('aria-expanded', String(ui.maskingOpen));
      target.innerHTML = `${ui.maskingOpen ? '收起明细' : `展开 ${(p.masking?.fields || []).length} 个字段的脱敏明细`} ${icon('arrow-right', 13)}`;
      return;
    }
  });

  // 键盘：Ctrl/Cmd + Enter 保存；Esc 收起遮罩
  viewEl.addEventListener('keydown', async (ev) => {
    if ((ev.ctrlKey || ev.metaKey) && ev.key === 'Enter') {
      ev.preventDefault();
      await doSave(ctx, viewEl);
    }
  });

  syncDirty(viewEl);
}

export async function load() {
  return { data: null, error: null };
}

export default { load, render, mount };
