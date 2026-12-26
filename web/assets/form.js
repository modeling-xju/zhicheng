/**
 * form.js — 项目档案表单与生成偏好表单（档案页 / 新建项目弹窗共用）。
 *
 * 约定：
 *  - 表单控件统一带 data-field="<key>"（radio 组每个 radio 都带）；
 *  - 生成偏好控件统一带 data-setting="<key>"；
 *  - 校验在前端先做一轮，错误定位到字段；后端错误仍会回填。
 */
import { PROFILE_SECTIONS, ALL_FIELDS } from './constants.js';
import { fieldLabel, fieldImpact, optionRows, optionItem, allAgents, store } from './store.js';
import { icon } from './icons.js';
import { esc } from './ui.js';

const INTEGER_FIELDS = new Set(['team_size', 'planned_weeks', 'elapsed_weeks', 'percent_complete']);
const MONEY_FIELDS = new Set(['budget', 'actual_cost']);
const TEXT_FIELDS = ALL_FIELDS.filter((f) => f.kind === 'text' || f.kind === 'textarea');

/* --------------------------------- 影响提示 -------------------------------- */

export function renderImpactChips(fieldKey) {
  const imp = fieldImpact(fieldKey);
  if (!imp.agents || !imp.agents.length) {
    return '<span class="impact impact--none" title="此字段只存档，不直接进入提示词">仅存档</span>';
  }
  const title = `改动此字段将直接影响到：${imp.agents.map((a) => `${a.id} ${a.name}`).join('、')}，并沿依赖链传递`;
  return `<span class="impact" title="${esc(title)}"><span class="impact__label">影响</span>${imp.agents
    .map((a) => `<span class="impact-chip"><b>${esc(a.id)}</b>${esc(a.glyph)}</span>`)
    .join('')}</span>`;
}

/** 计算一次改动将直接/传递影响哪些 Agent（仅用于表单页的即时提示）。 */
export function impactPreview(changedKeys) {
  const direct = new Set();
  for (const key of changedKeys || []) {
    for (const a of fieldImpact(key).agents || []) direct.add(a.key);
  }
  const agents = allAgents();
  const all = new Set(direct);
  let grew = true;
  while (grew) {
    grew = false;
    for (const a of agents) {
      if (all.has(a.key)) continue;
      if ((a.deps || []).some((d) => all.has(d))) {
        all.add(a.key);
        grew = true;
      }
    }
  }
  const order = store.meta?.executionOrder?.length ? store.meta.executionOrder : agents.map((a) => a.key);
  const orderedDirect = order.filter((k) => direct.has(k));
  const orderedAll = order.filter((k) => all.has(k));
  return { direct: orderedDirect, all: orderedAll, directCount: orderedDirect.length, total: orderedAll.length };
}

/* --------------------------------- 字段渲染 -------------------------------- */

function selectedOptionDetail(field, value) {
  if (!field.optionsKey) return '';
  const item = optionItem(field.optionsKey, value);
  return item?.detail || item?.hint || '';
}

function renderField(field, value, idPrefix) {
  const id = `${idPrefix}-${field.key}`;
  const key = field.key;
  const label = fieldLabel(key);
  const req = field.required ? '<span class="field__req" aria-hidden="true">必填</span>' : '<span class="field__opt">选填</span>';
  const wide = field.span === 2 || field.kind === 'textarea' || field.kind === 'segmented';
  const errorId = `${id}-error`;
  const hintId = `${id}-hint`;
  let control = '';
  let extra = '';

  if (field.kind === 'text') {
    control = `<input class="input" type="text" id="${id}" name="${key}" data-field="${key}" value="${esc(value ?? '')}" maxlength="${field.max || 200}" placeholder="${esc(field.placeholder || '')}" autocomplete="off" spellcheck="false" aria-describedby="${hintId} ${errorId}" />`;
  } else if (field.kind === 'textarea') {
    control = `<textarea class="textarea" id="${id}" name="${key}" data-field="${key}" rows="${field.rows || 3}" maxlength="${field.max || 2000}" placeholder="${esc(field.placeholder || '')}" aria-describedby="${hintId} ${errorId}">${esc(value ?? '')}</textarea>`;
    extra = `<span class="field__count" data-counter-for="${key}" aria-hidden="true">${String(value ?? '').length} / ${field.max || 2000}</span>`;
  } else if (field.kind === 'select') {
    const rows = optionRows(field.optionsKey);
    const current = String(value ?? '');
    const opts = rows
      .map((o) => `<option value="${esc(o.value)}" ${String(o.value) === current ? 'selected' : ''}>${esc(o.label)}</option>`)
      .join('');
    const detail = selectedOptionDetail(field, current);
    control = `<div class="select-wrap"><select class="select" id="${id}" name="${key}" data-field="${key}" data-options-key="${esc(field.optionsKey || '')}" aria-describedby="${hintId} ${errorId}">${opts}</select><span class="select-wrap__chev" aria-hidden="true">${icon('chevron-down', 16)}</span></div>${
      detail ? `<p class="field__picked" data-picked-for="${key}">${esc(detail)}</p>` : `<p class="field__picked" data-picked-for="${key}" hidden></p>`
    }`;
  } else if (field.kind === 'segmented') {
    const rows = optionRows(field.optionsKey);
    const current = String(value ?? '');
    control = `<div class="segmented" role="radiogroup" aria-label="${esc(label)}" aria-describedby="${hintId} ${errorId}">${rows
      .map((o) => {
        const oid = `${id}-${o.value}`;
        return `<label class="seg-option" for="${oid}"><input class="seg-option__input" type="radio" id="${oid}" name="${id}" value="${esc(o.value)}" data-field="${key}" ${
          String(o.value) === current ? 'checked' : ''
        } /><span class="seg-option__body"><span class="seg-option__label">${esc(o.label)}</span>${
          o.detail ? `<span class="seg-option__detail">${esc(o.detail)}</span>` : ''
        }</span><span class="seg-option__dot" aria-hidden="true"></span></label>`;
      })
      .join('')}</div>`;
  } else if (field.kind === 'number') {
    control = `<div class="input-affix"><input class="input input--num" type="number" id="${id}" name="${key}" data-field="${key}" value="${esc(value ?? '')}" min="${field.min ?? 0}" max="${field.max ?? ''}" step="${field.step || 1}" inputmode="numeric" aria-describedby="${hintId} ${errorId}" /><span class="input-affix__unit">${esc(field.unit || '')}</span></div>`;
  } else if (field.kind === 'percent') {
    const v = value === '' || value === null || value === undefined ? 0 : Number(value);
    control = `<div class="range-field">
      <input class="range" type="range" data-range-for="${key}" min="${field.min ?? 0}" max="${field.max ?? 100}" step="${field.step || 1}" value="${esc(v)}" aria-label="${esc(label)} 滑块" />
      <div class="input-affix input-affix--pct"><input class="input input--num" type="number" id="${id}" name="${key}" data-field="${key}" value="${esc(value ?? '')}" min="${field.min ?? 0}" max="${field.max ?? 100}" step="${field.step || 1}" inputmode="numeric" aria-describedby="${hintId} ${errorId}" /><span class="input-affix__unit">%</span></div>
    </div>`;
  }

  return `<div class="field ${wide ? 'field--wide' : ''} field--${field.kind}" data-field-wrap="${key}">
    <div class="field__head">
      <label class="field__label" for="${id}">${esc(label)}${req}</label>
      <div class="field__meta">${extra}${renderImpactChips(key)}</div>
    </div>
    ${control}
    <div class="field__foot">
      <p class="field__hint" id="${hintId}">${esc(field.hint || '')}</p>
    </div>
    <p class="field__error" id="${errorId}" data-error-for="${key}" role="alert" hidden></p>
  </div>`;
}

/** 渲染完整档案表单（四个分区）。 */
export function renderProfileForm({ data = {}, idPrefix = 'pf' } = {}) {
  return `<div class="profile-form" data-profile-form>
    ${PROFILE_SECTIONS.map(
      (section) => `<section class="form-section" id="${idPrefix}-sec-${section.id}" data-section="${section.id}">
        <header class="form-section__head">
          <div class="form-section__no" aria-hidden="true">${esc(section.no)}</div>
          <div class="form-section__title-wrap">
            <span class="kicker kicker--ink">${esc(section.english)}</span>
            <h3 class="form-section__title">${esc(section.title)}</h3>
            <p class="form-section__desc">${esc(section.desc)}</p>
          </div>
        </header>
        <div class="field-grid">${section.fields.map((f) => renderField(f, data[f.key], idPrefix)).join('')}</div>
      </section>`
    ).join('')}
  </div>`;
}

/* --------------------------------- 偏好渲染 -------------------------------- */

export function normalizeSettings(raw, meta) {
  const defaults = meta?.settingsDefaults || {};
  const base = { detail_level: 'standard', token_budget: 5000, include_examples: true, extra_checks: [], ...defaults, ...(raw || {}) };
  const levels = meta?.detailLevels?.length ? meta.detailLevels : [];
  if (!levels.some((l) => l.value === base.detail_level)) base.detail_level = 'standard';
  const n = Number(base.token_budget);
  base.token_budget = Number.isFinite(n) ? Math.round(n) : 5000;
  base.include_examples = !!base.include_examples;
  base.extra_checks = Array.isArray(base.extra_checks) ? base.extra_checks.map(String).filter(Boolean) : [];
  return base;
}

export function renderSettingsForm({ settings, meta, idPrefix = 'st' } = {}) {
  const s = normalizeSettings(settings, meta);
  const levels = meta?.detailLevels?.length ? meta.detailLevels : [];
  const [minB, maxB] = meta?.tokenRange || [1800, 7200];
  return `<div class="settings-form" data-settings-form>
    <div class="settings-block">
      <div class="settings-block__head">
        <div>
          <h4 class="settings-block__title">详情档位</h4>
          <p class="settings-block__desc">决定每条提示词的篇幅与细节密度；切换档位会带出该档默认预算，之后仍可手动覆盖。</p>
        </div>
        <span class="settings-block__tag">${icon('layers', 14)} 直接影响生成</span>
      </div>
      <div class="level-grid" role="radiogroup" aria-label="详情档位">
        ${levels
          .map((lv) => {
            const active = lv.value === s.detail_level;
            return `<label class="level-card ${active ? 'is-active' : ''}" for="${idPrefix}-level-${lv.value}">
              <input type="radio" class="level-card__input" id="${idPrefix}-level-${lv.value}" name="${idPrefix}-detail" value="${esc(lv.value)}" data-setting="detail_level" ${active ? 'checked' : ''} />
              <span class="level-card__top"><span class="level-card__name">${esc(lv.label)}</span><span class="level-card__budget">≈ ${esc(lv.budget)} tokens</span></span>
              <span class="level-card__desc">${esc(lv.desc || '')}</span>
              <span class="level-card__check" aria-hidden="true">${icon('check', 14)}</span>
            </label>`;
          })
          .join('')}
      </div>
    </div>

    <div class="settings-block">
      <div class="settings-block__head">
        <div>
          <h4 class="settings-block__title">Token 预算</h4>
          <p class="settings-block__desc">单条提示词的目标上限（${minB}–${maxB}，步进 200）。超出预算时质检会给出提醒，但不会截断硬约束。</p>
        </div>
        <output class="budget-readout" data-budget-readout for="${idPrefix}-budget">${esc(s.token_budget)}<small>tokens</small></output>
      </div>
      <div class="budget-range">
        <span class="budget-range__edge">${esc(minB)}</span>
        <input class="range" type="range" id="${idPrefix}-budget" data-setting="token_budget" min="${esc(minB)}" max="${esc(maxB)}" step="200" value="${esc(s.token_budget)}" aria-label="Token 预算" />
        <span class="budget-range__edge">${esc(maxB)}</span>
      </div>
      <div class="budget-scale" aria-hidden="true">${[0, 1, 2, 3, 4, 5, 6, 7, 8]
        .map((i) => `<span>${Math.round(minB + ((maxB - minB) * i) / 8)}</span>`)
        .join('')}</div>
    </div>

    <div class="settings-row">
      <div class="settings-row__text">
        <h4 class="settings-block__title">包含示例指令</h4>
        <p class="settings-block__desc">在提示词中附上输入 / 输出示例，帮助模型对齐格式；对上下文敏感时可关闭以节省预算。</p>
      </div>
      <label class="switch" for="${idPrefix}-examples">
        <input type="checkbox" id="${idPrefix}-examples" data-setting="include_examples" ${s.include_examples ? 'checked' : ''} />
        <span class="switch__track" aria-hidden="true"><span class="switch__thumb"></span></span>
        <span class="switch__state" data-switch-state>${s.include_examples ? '开启' : '关闭'}</span>
      </label>
    </div>

    <div class="settings-block">
      <div class="settings-block__head">
        <div>
          <h4 class="settings-block__title">追加校验项 <span class="settings-block__count" data-extra-count>${s.extra_checks.length}</span></h4>
          <p class="settings-block__desc">来自「反馈迭代」中应用的建议；会追加进相关提示词的校验与验收清单。可逐条移除，保存后生效。</p>
        </div>
        ${s.extra_checks.length ? `<button type="button" class="btn btn--quiet btn--sm" data-action="clear-extra-checks">${icon('trash', 14)}<span>清空追加校验</span></button>` : ''}
      </div>
      <div class="extra-checks" data-extra-checks>
        ${
          s.extra_checks.length
            ? s.extra_checks
                .map(
                  (text, i) => `<span class="extra-chip" data-extra-check data-extra-index="${i}"><span class="extra-chip__no">${String(i + 1).padStart(2, '0')}</span><span class="extra-chip__text">${esc(text)}</span><button type="button" class="extra-chip__remove" data-remove-check="${i}" aria-label="移除追加校验：${esc(text.slice(0, 24))}" title="移除">${icon('close', 13)}</button></span>`
                )
                .join('')
            : `<p class="extra-empty" data-extra-empty>${icon('spark', 15)}<span>暂无追加校验项。到「反馈迭代」页应用建议后，会在这里出现并自动追加到后续生成中。</span></p>`
        }
      </div>
    </div>
  </div>`;
}

/* --------------------------------- 读取表单 -------------------------------- */

function normText(value) {
  return String(value ?? '').replace(/\r\n/g, '\n').replace(/\r/g, '\n').trim();
}

function normNumberish(value) {
  if (value === '' || value === null || value === undefined) return '';
  const n = Number(value);
  return Number.isNaN(n) ? value : n;
}

/** 按字段类型归一化一个值（与后端 cleaned 值对齐，用于前后对比）。 */
export function normalizeFieldValue(field, value) {
  if (field.kind === 'number' || field.kind === 'percent') {
    if (value === '' || value === null || value === undefined) return '';
    const n = Number(value);
    if (Number.isNaN(n)) return String(value);
    return n;
  }
  if (field.kind === 'text' || field.kind === 'textarea') return normText(value);
  return value === null || value === undefined ? '' : String(value);
}

/** 从 DOM 读取档案数据（按 ALL_FIELDS 归一化）。 */
export function collectProfileData(root) {
  const data = {};
  for (const field of ALL_FIELDS) {
    const els = Array.from(root.querySelectorAll(`[data-field="${field.key}"]`));
    let raw = '';
    if (field.kind === 'segmented') {
      const checked = els.find((el) => el.checked);
      raw = checked ? checked.value : '';
    } else if (els.length) {
      const el = els[0];
      raw = field.kind === 'number' || field.kind === 'percent' ? (el.value === '' ? '' : el.value) : el.value;
    }
    data[field.key] = normalizeFieldValue(field, raw);
  }
  return data;
}

/** 从 DOM 读取生成偏好。 */
export function collectSettings(root, meta) {
  const levels = meta?.detailLevels?.length ? meta.detailLevels : [];
  const levelRadio = root.querySelector('[data-setting="detail_level"]:checked');
  const budgetEl = root.querySelector('[data-setting="token_budget"]');
  const examplesEl = root.querySelector('[data-setting="include_examples"]');
  const checks = Array.from(root.querySelectorAll('[data-extra-check] .extra-chip__text')).map((el) => el.textContent.trim()).filter(Boolean);
  const settings = {
    detail_level: levelRadio ? levelRadio.value : 'standard',
    token_budget: budgetEl ? Number(budgetEl.value) : 5000,
    include_examples: !!examplesEl?.checked,
    extra_checks: checks,
  };
  if (!levels.some((l) => l.value === settings.detail_level)) settings.detail_level = 'standard';
  return settings;
}

/* --------------------------------- 校验逻辑 -------------------------------- */

export function validateProfileData(data) {
  const errors = {};
  for (const field of ALL_FIELDS) {
    const key = field.key;
    const value = data[key];
    const label = fieldLabel(key);
    const empty = value === '' || value === null || value === undefined || (typeof value === 'string' && !value.trim());
    if (field.required && empty) {
      errors[key] = `${label}不能为空`;
      continue;
    }
    if (field.kind === 'number' || field.kind === 'percent') {
      if (empty) continue;
      if (typeof value !== 'number' || Number.isNaN(value)) {
        errors[key] = `${label}必须是数字`;
        continue;
      }
      if (INTEGER_FIELDS.has(key) && !Number.isInteger(value)) {
        errors[key] = `${label}必须是整数`;
        continue;
      }
      if (MONEY_FIELDS.has(key) && typeof value === 'number') {
        if (value < 0 || value > 100000000) errors[key] = `${label}必须在 0–100000000 之间`;
        continue;
      }
      if (field.min !== undefined && value < field.min) {
        errors[key] = `${label}不能小于 ${field.min}${field.unit || ''}`;
        continue;
      }
      if (field.max !== undefined && value > field.max) {
        errors[key] = `${label}不能大于 ${field.max}${field.unit || ''}`;
        continue;
      }
      continue;
    }
    if (field.kind === 'select' || field.kind === 'segmented') {
      const allowed = optionRows(field.optionsKey).map((o) => o.value);
      if (allowed.length && !allowed.includes(String(value))) {
        errors[key] = `${label}取值无效`;
      }
      continue;
    }
    if (typeof value === 'string' && field.max && value.length > field.max) {
      errors[key] = `${label}不能超过 ${field.max} 字（当前 ${value.length} 字）`;
    }
  }
  const planned = data.planned_weeks;
  const elapsed = data.elapsed_weeks;
  if (typeof planned === 'number' && typeof elapsed === 'number' && Number.isInteger(planned) && Number.isInteger(elapsed) && elapsed > planned) {
    errors.elapsed_weeks = '当前周不能大于计划周数';
    if (!errors.planned_weeks) errors.planned_weeks = '计划周数不能小于当前周';
  }
  const firstField = ALL_FIELDS.map((f) => f.key).find((k) => errors[k]) || null;
  return { errors, firstField };
}

export function validateSettings(settings, meta = null) {
  const errors = {};
  const [minB, maxB] = meta?.tokenRange || [1800, 7200];
  const budget = Number(settings.token_budget);
  if (!Number.isFinite(budget) || !Number.isInteger(budget)) errors.token_budget = 'Token 预算必须是整数';
  else if (budget < minB || budget > maxB) errors.token_budget = `Token 预算必须在 ${minB}–${maxB} 之间`;
  if (!['concise', 'standard', 'detailed'].includes(settings.detail_level)) errors.detail_level = '详情档位取值无效';
  if (!Array.isArray(settings.extra_checks)) errors.extra_checks = '追加校验项格式无效';
  else {
    if (settings.extra_checks.length > 8) errors.extra_checks = '追加校验项最多 8 条';
    else if (settings.extra_checks.some((x) => String(x).length > 160)) errors.extra_checks = '每条追加校验不能超过 160 字';
  }
  return errors;
}

export function clearFieldErrors(root) {
  root.querySelectorAll('[data-field-wrap]').forEach((wrap) => {
    wrap.classList.remove('has-error');
    const err = wrap.querySelector('[data-error-for]');
    if (err) {
      err.hidden = true;
      err.textContent = '';
    }
    wrap.querySelectorAll('[aria-invalid="true"]').forEach((el) => el.removeAttribute('aria-invalid'));
  });
}

/** 将字段错误回填到表单；返回第一个错误控件（已滚动到视野）。 */
export function applyFieldErrors(root, errors) {
  clearFieldErrors(root);
  let firstEl = null;
  for (const [key, message] of Object.entries(errors || {})) {
    const wrap = root.querySelector(`[data-field-wrap="${key}"]`);
    if (!wrap) continue;
    wrap.classList.add('has-error');
    const err = wrap.querySelector('[data-error-for]');
    if (err) {
      err.textContent = message;
      err.hidden = false;
    }
    const control = wrap.querySelector('[data-field]');
    if (control) control.setAttribute('aria-invalid', 'true');
    if (!firstEl) firstEl = control || wrap;
  }
  if (firstEl) {
    try {
      firstEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } catch {
      /* ignore */
    }
    setTimeout(() => {
      try {
        firstEl.focus({ preventScroll: true });
      } catch {
        /* ignore */
      }
    }, 80);
  }
  return firstEl;
}

/** 将后端 400 校验错误（details:[{field,message}] 或 details.errors）转成字段错误映射。 */
export function errorsFromApi(details, knownKeys) {
  const out = {};
  if (!details) return out;
  const list = Array.isArray(details) ? details : Array.isArray(details.errors) ? details.errors : Array.isArray(details.fields) ? details.fields : [];
  for (const item of list) {
    if (!item) continue;
    const field = item.field || item.key || item.name;
    if (field && (!knownKeys || knownKeys.has(field))) {
      if (!out[field]) out[field] = item.message || item.msg || '取值无效';
    }
  }
  return out;
}

/* --------------------------------- 差异比较 -------------------------------- */

function sameValue(a, b) {
  if (a === b) return true;
  if (typeof a === 'number' && typeof b === 'number') return Math.abs(a - b) < 1e-9;
  return false;
}

/** 返回本次提交需要发送的改动字段（只含变化项，避免回写脱敏值）。 */
export function diffProfileData(current, original) {
  const changed = {};
  for (const field of ALL_FIELDS) {
    const cur = normalizeFieldValue(field, current[field.key]);
    const old = normalizeFieldValue(field, original?.[field.key]);
    if (!sameValue(cur, old)) changed[field.key] = cur;
  }
  return changed;
}

export function diffSettings(current, original, meta) {
  const cur = normalizeSettings(current, meta);
  const old = normalizeSettings(original, meta);
  const changed = {};
  for (const key of ['detail_level', 'token_budget', 'include_examples', 'extra_checks']) {
    if (key === 'extra_checks') {
      if (JSON.stringify(cur[key]) !== JSON.stringify(old[key])) changed[key] = cur[key];
    } else if (cur[key] !== old[key]) changed[key] = cur[key];
  }
  return changed;
}

/* --------------------------------- 事件绑定 -------------------------------- */

/**
 * 初始化表单交互：字数计数、百分比联动、档位/预算联动、追加校验移除、字段选中说明。
 * onChange(reason) 在任意值变化时调用。
 */
export function initProfileForm(root, { onChange = null, meta = null } = {}) {
  const levels = meta?.detailLevels?.length ? meta.detailLevels : [];
  let budgetTouched = false;

  const updateCounter = (el) => {
    const key = el.dataset.field;
    const counter = root.querySelector(`[data-counter-for="${key}"]`);
    if (!counter) return;
    const max = Number(el.getAttribute('maxlength')) || 0;
    counter.textContent = `${el.value.length} / ${max || '∞'}`;
    counter.classList.toggle('is-near', max > 0 && el.value.length > max * 0.9);
  };

  const syncPercent = (key, source) => {
    const range = root.querySelector(`[data-range-for="${key}"]`);
    const num = root.querySelector(`[data-field="${key}"]`);
    if (!range || !num) return;
    if (source === 'range') {
      num.value = range.value;
    } else {
      const v = Number(num.value);
      if (num.value !== '' && Number.isFinite(v)) range.value = String(Math.min(Number(range.max), Math.max(Number(range.min), v)));
    }
  };

  const updateLevelCards = () => {
    root.querySelectorAll('.level-card').forEach((card) => {
      const input = card.querySelector('input[type="radio"]');
      card.classList.toggle('is-active', !!input?.checked);
    });
  };

  const updateBudgetUI = () => {
    const range = root.querySelector('[data-setting="token_budget"]');
    const out = root.querySelector('[data-budget-readout]');
    if (range && out) out.innerHTML = `${esc(range.value)}<small>tokens</small>`;
  };

  const updatePicked = (select) => {
    const key = select.dataset.field;
    const optionsKey = select.dataset.optionsKey;
    const picked = root.querySelector(`[data-picked-for="${key}"]`);
    if (!picked || !optionsKey) return;
    const item = optionItem(optionsKey, select.value);
    const text = item?.detail || item?.hint || '';
    picked.textContent = text;
    picked.hidden = !text;
  };

  const updateExtraMeta = () => {
    const chips = root.querySelectorAll('[data-extra-check]');
    const counter = root.querySelector('[data-extra-count]');
    if (counter) counter.textContent = String(chips.length);
    const empty = root.querySelector('[data-extra-empty]');
    if (empty) empty.hidden = chips.length > 0;
    const clearBtn = root.querySelector('[data-action="clear-extra-checks"]');
    if (clearBtn) clearBtn.hidden = chips.length === 0;
    const box = root.querySelector('[data-extra-checks]');
    if (box) {
      // 重新编号
      box.querySelectorAll('[data-extra-check]').forEach((chip, i) => {
        chip.dataset.extraIndex = String(i);
        const no = chip.querySelector('.extra-chip__no');
        if (no) no.textContent = String(i + 1).padStart(2, '0');
      });
    }
  };

  const emit = (reason) => {
    if (typeof onChange === 'function') onChange(reason);
  };

  root.addEventListener('input', (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    if (target.matches('[data-field]')) {
      if (target.tagName === 'TEXTAREA') updateCounter(target);
      if (target.dataset.field === 'percent_complete') syncPercent('percent_complete', 'number');
    }
    if (target.matches('[data-range-for]')) {
      syncPercent(target.dataset.rangeFor, 'range');
    }
    if (target.matches('[data-setting="token_budget"]')) {
      budgetTouched = true;
      updateBudgetUI();
    }
    if (target.matches('[data-setting="include_examples"]')) {
      const state = root.querySelector('[data-switch-state]');
      if (state) state.textContent = target.checked ? '开启' : '关闭';
    }
    emit('input');
  });

  root.addEventListener('change', (event) => {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;
    if (target.matches('select[data-field]')) updatePicked(target);
    if (target.matches('[data-setting="detail_level"]')) {
      updateLevelCards();
      if (!budgetTouched) {
        const lv = levels.find((l) => l.value === target.value);
        const range = root.querySelector('[data-setting="token_budget"]');
        if (lv && range && lv.budget) {
          range.value = String(lv.budget);
          updateBudgetUI();
        }
      }
    }
    if (target.matches('[data-setting="include_examples"]')) {
      const state = root.querySelector('[data-switch-state]');
      if (state) state.textContent = target.checked ? '开启' : '关闭';
    }
    emit('change');
  });

  root.addEventListener('click', (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (!target) return;
    const removeBtn = target.closest('[data-remove-check]');
    if (removeBtn) {
      const chip = removeBtn.closest('[data-extra-check]');
      if (chip) {
        chip.remove();
        updateExtraMeta();
        emit('settings');
      }
      return;
    }
    const clearBtn = target.closest('[data-action="clear-extra-checks"]');
    if (clearBtn) {
      root.querySelectorAll('[data-extra-check]').forEach((c) => c.remove());
      updateExtraMeta();
      emit('settings');
    }
  });

  // 初始化一次
  root.querySelectorAll('textarea[data-field]').forEach(updateCounter);
  root.querySelectorAll('select[data-field]').forEach(updatePicked);
  root.querySelectorAll('.level-card').forEach((card) => {
    const input = card.querySelector('input[type="radio"]');
    card.classList.toggle('is-active', !!input?.checked);
  });
  updateBudgetUI();
  updateExtraMeta();
}

/** 更新字段影响/错误等对 DOM 的可访问性辅助：渲染后调用。 */
export function decorateFormA11y(root) {
  root.querySelectorAll('.field__label').forEach((label) => {
    if (label.getAttribute('for')) return;
    const wrap = label.closest('[data-field-wrap]');
    const control = wrap?.querySelector('[data-field]');
    if (control?.id) label.setAttribute('for', control.id);
  });
}
