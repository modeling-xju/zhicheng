/**
 * newproject.js — 「新建项目」弹窗：模板卡片 + 与档案页一致的表单 + 生成偏好。
 */
import { openModal, runBusy, toast, esc, errorToast, spinner } from './ui.js';
import { icon } from './icons.js';
import { fileToBase64 } from './v3ui.js';
import {
  renderProfileForm,
  renderSettingsForm,
  initProfileForm,
  collectProfileData,
  collectSettings,
  validateProfileData,
  validateSettings,
  applyFieldErrors,
  clearFieldErrors,
  errorsFromApi,
  normalizeSettings,
} from './form.js';
import { api } from './api.js';
import { optionLabel, templateList, meta as getMeta } from './store.js';
import { ALL_FIELDS } from './constants.js';

const BLANK_DEFAULTS = {
  name: '',
  project_type: 'course',
  course_profile: 'dual',
  description: '',
  target_users: '',
  scope: '',
  entities: '',
  sensitivity_level: 'internal',
  compliance: '',
  frontend_stack: 'vue3',
  backend_stack: 'fastapi',
  database: 'postgres',
  deployment: 'docker',
  diagram_tool: 'both',
  team_size: 4,
  planned_weeks: 12,
  elapsed_weeks: 4,
  percent_complete: 30,
  budget: 5000,
  actual_cost: 2000,
  raw_notes: '',
  extra_requirements: '',
};

const KNOWN_KEYS = new Set(ALL_FIELDS.map((f) => f.key));

function templateChips(tpl) {
  const d = tpl.data || {};
  const chips = [];
  if (d.project_type) chips.push(optionLabel('project_types', d.project_type));
  if (d.course_profile) chips.push(optionLabel('course_profiles', d.course_profile));
  if (d.frontend_stack || d.backend_stack) chips.push([optionLabel('frontend_stacks', d.frontend_stack), optionLabel('backend_stacks', d.backend_stack)].filter(Boolean).join(' + '));
  if (d.planned_weeks) chips.push(`${d.planned_weeks} 周`);
  if (d.budget) chips.push(`预算 ¥${Number(d.budget).toLocaleString('zh-CN')}`);
  return chips;
}

function renderTemplateCards() {
  const templates = templateList();
  const cards = templates
    .map(
      (tpl, i) => `<button type="button" class="tpl-card" data-template-card data-tpl-id="${esc(tpl.id)}" aria-pressed="false">
        <span class="tpl-card__top"><span class="tpl-card__no">模板 ${String(i + 1).padStart(2, '0')}</span><span class="tpl-card__pick">${icon('arrow-up-right', 14)}</span></span>
        <span class="tpl-card__name">${esc(tpl.name)}</span>
        <span class="tpl-card__tagline">${esc(tpl.tagline || '')}</span>
        <span class="tpl-card__chips">${templateChips(tpl).map((c) => `<span>${esc(c)}</span>`).join('')}</span>
        <span class="tpl-card__hint">点击套用，随后可继续修改</span>
      </button>`
    )
    .join('');
  return `<section class="tpl-section" aria-label="项目模板">
    <div class="tpl-section__head">
      <div>
        <span class="kicker kicker--ink">START FROM A TEMPLATE</span>
        <h3 class="tpl-section__title">从模板开始，或从空白填写</h3>
        <p class="tpl-section__desc">模板会预填全部档案字段；套用后仍可逐项修改。创建只落档案，不会自动消耗生成。</p>
      </div>
      <button type="button" class="btn btn--quiet btn--sm" data-template-card data-tpl-id="__blank" aria-pressed="false">${icon('file', 14)}<span>从空白开始</span></button>
    </div>
    <div class="tpl-grid">${cards}</div>
    <p class="tpl-status" data-tpl-status hidden></p>
  </section>`;
}

/** 把字段值写入表单 DOM（模板套用 / 空白重置）。 */
function fillForm(root, data) {
  clearFieldErrors(root);
  for (const field of ALL_FIELDS) {
    if (!(field.key in data)) continue;
    const value = data[field.key];
    const els = Array.from(root.querySelectorAll(`[data-field="${field.key}"]`));
    if (!els.length) continue;
    if (field.kind === 'segmented') {
      els.forEach((el) => {
        el.checked = String(el.value) === String(value);
      });
      continue;
    }
    const el = els[0];
    el.value = value === null || value === undefined ? '' : String(value);
    if (field.kind === 'number' || field.kind === 'percent') {
      const range = root.querySelector(`[data-range-for="${field.key}"]`);
      if (range && value !== '' && value !== null && value !== undefined) range.value = String(value);
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    if (el.tagName === 'SELECT') el.dispatchEvent(new Event('change', { bubbles: true }));
  }
  // 逐个字段调用 input 后，所有计数与联动已刷新
}

/* ----------------------------- 文档导入（V3） ----------------------------- */

const INTAKE_MAX_BYTES = 2 * 1024 * 1024;
const INTAKE_ACCEPT = '.md,.markdown,.txt,.docx,.doc,.pdf';
const INTAKE_EXT = new Set(['md', 'markdown', 'txt', 'docx', 'doc', 'pdf']);

function extOf(name) {
  const m = /\.([a-z0-9]+)$/i.exec(String(name || ''));
  return m ? m[1].toLowerCase() : '';
}

function textToBase64(text) {
  const bytes = new TextEncoder().encode(String(text || ''));
  let bin = '';
  for (let i = 0; i < bytes.length; i += 1) bin += String.fromCharCode(bytes[i]);
  return btoa(bin);
}

function clipText(text, max = 120) {
  const s = String(text ?? '').replace(/\s+/g, ' ').trim();
  return s.length > max ? `${s.slice(0, max)}…` : s;
}

function renderIntakeSection() {
  return `<section class="intake-section" data-intake aria-label="从文档导入项目档案">
    <div class="intake-section__head">
      <div>
        <span class="kicker kicker--cinnabar">${icon('upload', 11)} IMPORT FROM DOCUMENT · 文档导入</span>
        <h3 class="tpl-section__title">从文档导入，或手动填写</h3>
        <p class="tpl-section__desc">上传需求说明（Markdown / TXT / DOCX / DOC / PDF，≤ 2 MB）或粘贴文本；本地规则抽取档案字段并填入下方表单，核对修改后再创建，不调用外部模型。</p>
      </div>
      <span class="pill pill--soft intake-section__pill">${icon('info', 11)} 本地规则抽取 · 请核对识别结果</span>
    </div>
    <div class="intake-grid">
      <div class="intake-drop" data-intake-drop tabindex="0" role="button" aria-label="上传文档并识别字段">
        <span class="intake-drop__icon">${icon('upload', 22)}</span>
        <b>拖拽文档到这里，或点击选择文件</b>
        <span>支持 .md / .txt / .docx / .doc / .pdf · 最大 2 MB</span>
        <input type="file" accept="${INTAKE_ACCEPT}" data-intake-file hidden>
      </div>
      <details class="intake-paste">
        <summary class="intake-paste__summary">${icon('file', 14)}<span>没有文件？粘贴需求文本</span>${icon('chevron-down', 14)}</summary>
        <div class="intake-paste__body">
          <textarea class="input intake-paste__text" rows="4" data-intake-text placeholder="把需求说明、任务书或项目简介粘贴到这里……"></textarea>
          <button type="button" class="btn btn--ghost btn--sm" data-intake-analyze>${icon('spark', 14)}<span>识别粘贴文本</span></button>
        </div>
      </details>
    </div>
    <div class="intake-status" data-intake-status hidden></div>
    <div class="intake-result" data-intake-result hidden></div>
  </section>`;
}

function renderIntakeResult(result) {
  const r = result || {};
  const detected = Array.isArray(r.detected) ? r.detected : [];
  const missing = Array.isArray(r.missing) ? r.missing : [];
  const warnings = Array.isArray(r.warnings) ? r.warnings : [];
  const stats = r.stats || {};
  const filled = Number(stats.filled ?? detected.length);
  const totalFields = Number(stats.total_fields ?? 12);
  return `<div class="intake-result__head">
      <span class="kicker kicker--muted">${icon('check', 11)} ANALYZED · 识别结果</span>
      <b class="intake-result__file">${icon('file', 14)} ${esc(r.filename || '文档')}${r.format ? ` <small>${esc(String(r.format).toUpperCase())}</small>` : ''}</b>
      <span class="intake-result__stat">${filled}/${totalFields} 字段已识别${stats.chars ? ` · ${Number(stats.chars).toLocaleString('zh-CN')} 字符` : ''}${stats.sections ? ` · ${stats.sections} 个小节` : ''}</span>
    </div>
    <p class="intake-result__summary">${icon('spark', 13)} ${esc(r.summary || '识别完成，已按字段填入下方档案。')}</p>
    ${detected.length
      ? `<details class="intake-result__details" open>
          <summary>${icon('list', 13)}<span>识别到的字段</span><small>${detected.length} 项</small>${icon('chevron-down', 13)}</summary>
          <ul class="intake-detected">
            ${detected.map((d) => `<li><b>${esc(d.label || d.field || '字段')}</b><span>${esc(clipText(d.value, 120))}</span>${d.source ? `<em>${esc(d.source)}</em>` : ''}</li>`).join('')}
          </ul>
        </details>`
      : ''}
    ${missing.length
      ? `<div class="intake-missing">${icon('alert', 13)}<span>还缺 ${missing.length} 项，可在下方表单补充：</span>${missing.map((m) => `<span class="tag tag--soft">${esc(m.label || m.field || '字段')}</span>`).join('')}</div>`
      : ''}
    ${warnings.length
      ? `<ul class="intake-warnings">${warnings.map((w) => `<li>${icon('info', 13)}<span>${esc(w)}</span></li>`).join('')}</ul>`
      : ''}
    <p class="intake-result__hint">${icon('edit', 13)} 识别结果已填入下方档案，请逐项核对修改；套用模板或从空白开始会清除本次文档来源。</p>`;
}

/**
 * 打开新建项目弹窗。成功创建后返回项目详情（并调用 onCreated）。
 * @param {{ onCreated?: (project: object) => Promise<void>|void }} opts
 */
export async function openNewProjectModal({ onCreated = null } = {}) {
  const meta = getMeta();
  const templates = templateList();
  const defaults = normalizeSettings(null, meta);
  const formHtml = `<div class="new-project" data-new-project>
    ${renderIntakeSection()}
    ${renderTemplateCards()}
    <section class="new-form-section" aria-label="项目档案">
      <div class="new-form-section__head">
        <span class="kicker kicker--ink">PROJECT DOSSIER</span>
        <h3 class="tpl-section__title">项目档案</h3>
        <p class="tpl-section__desc">带 <span class="ink-mark">朱砂点</span> 的字段会进入对应 Agent 的上下文；右侧「影响」标签提示改动会触达哪些工序。</p>
      </div>
      ${renderProfileForm({ data: { ...BLANK_DEFAULTS }, idPrefix: 'np' })}
    </section>
    <details class="new-settings">
      <summary class="new-settings__summary">
        <span class="new-settings__title">${icon('sliders', 15)} 生成偏好（可选）</span>
        <span class="new-settings__hint">默认：标准档位 · ${esc(defaults.token_budget)} tokens · 含示例指令</span>
      </summary>
      <div class="new-settings__body">${renderSettingsForm({ settings: defaults, meta, idPrefix: 'nps' })}</div>
    </details>
    <p class="new-project__note">${icon('info', 14)}<span>创建后不会自动生成提示词：你可以在流水线里逐条生成，或一键跑完全链路。所有内容保存在本机 <code>data/workshop.db</code>。</span></p>
  </div>`;

  const body = document.createElement('div');
  body.innerHTML = formHtml;
  /** 文档导入来源（创建时随请求带上 from_doc）；模板/空白会清除。 */
  let fromDoc = null;
  const modalPromise = openModal({
    title: '新建项目',
    kicker: 'NEW PROJECT · 立',
    subtitle: '先立档案，再炼提示词。一个项目 = 一份脱敏后的项目档案 + 13 条可追溯的提示词。',
    size: 'xl',
    className: 'new-project-modal',
    body,
    initialFocus: '.new-project [data-field="name"]',
    actions: [
      { label: '取消', value: false, variant: 'ghost' },
      {
        label: '创建项目',
        icon: 'plus',
        variant: 'primary',
        onClick: async ({ button }) => {
          const formRoot = body.querySelector('[data-profile-form]');
          const settingsRoot = body.querySelector('[data-settings-form]');
          const data = collectProfileData(formRoot);
          const settings = collectSettings(settingsRoot, meta);
          const { errors } = validateProfileData(data);
          const sErrors = validateSettings(settings, meta);
          const allErrors = { ...errors, ...sErrors };
          if (Object.keys(allErrors).length) {
            const applied = applyFieldErrors(formRoot, errors);
            if (sErrors.token_budget) toast(sErrors.token_budget, { type: 'error', title: '生成偏好有误' });
            if (!applied && Object.keys(sErrors).length) {
              const budgetRange = settingsRoot.querySelector('[data-setting="token_budget"]');
              if (budgetRange) budgetRange.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            return false;
          }
          let created = null;
          await runBusy(
            button,
            async () => {
              try {
                const res = await api.createProject(data, settings, fromDoc ? { from_doc: { ...fromDoc } } : null);
                created = res?.project || res;
                const src = res?.from_doc || res?.project?.from_doc || (fromDoc ? { ...fromDoc } : null);
                if (created && src) created = { ...created, from_doc: src };
              } catch (err) {
                if (err?.status === 400 && err.details) {
                  const fieldErrors = errorsFromApi(err.details, new Set([...KNOWN_KEYS, 'settings', 'token_budget', 'detail_level', 'include_examples', 'extra_checks']));
                  if (Object.keys(fieldErrors).length) {
                    const formErrors = {};
                    for (const [k, v] of Object.entries(fieldErrors)) {
                      if (KNOWN_KEYS.has(k)) formErrors[k] = v;
                    }
                    applyFieldErrors(formRoot, formErrors);
                    if (!Object.keys(formErrors).length) errorToast(err, '创建失败，请检查填写内容');
                    else toast(err.message || '请检查标红的字段', { type: 'error', title: '表单有误' });
                    return;
                  }
                }
                throw err;
              }
            },
            { busyText: '正在创建…' }
          );
          if (!created) return false;
          return created;
        },
      },
    ],
    onMount: ({ body: bodyEl }) => {
      const formRoot = bodyEl.querySelector('[data-profile-form]');
      const settingsRoot = bodyEl.querySelector('[data-settings-form]');
      let selectedTpl = null;

      const statusEl = bodyEl.querySelector('[data-tpl-status]');
      const setStatus = (text) => {
        if (!statusEl) return;
        if (!text) {
          statusEl.hidden = true;
          statusEl.textContent = '';
          return;
        }
        statusEl.hidden = false;
        statusEl.innerHTML = `${icon('check', 14)}<span>${esc(text)}</span>`;
      };

      const markSelected = (id) => {
        bodyEl.querySelectorAll('[data-template-card]').forEach((card) => {
          const on = card.dataset.tplId === id;
          card.classList.toggle('is-selected', on);
          card.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
      };

      /* ---------- 文档导入：上传 / 拖拽 / 粘贴 → 识别 → 回填档案 ---------- */
      const intakeDrop = bodyEl.querySelector('[data-intake-drop]');
      const intakeFile = bodyEl.querySelector('[data-intake-file]');
      const intakeStatus = bodyEl.querySelector('[data-intake-status]');
      const intakeResultEl = bodyEl.querySelector('[data-intake-result]');
      const intakeText = bodyEl.querySelector('[data-intake-text]');
      const intakeAnalyzeBtn = bodyEl.querySelector('[data-intake-analyze]');
      let intakeBusy = false;

      const setIntakeStatus = (kind, html) => {
        if (!intakeStatus) return;
        if (!html) {
          intakeStatus.hidden = true;
          intakeStatus.innerHTML = '';
          intakeStatus.className = 'intake-status';
          return;
        }
        intakeStatus.hidden = false;
        intakeStatus.className = `intake-status intake-status--${kind}`;
        intakeStatus.innerHTML = html;
      };

      const setIntakeResult = (result) => {
        if (!intakeResultEl) return;
        if (!result) {
          intakeResultEl.hidden = true;
          intakeResultEl.innerHTML = '';
          return;
        }
        intakeResultEl.innerHTML = renderIntakeResult(result);
        intakeResultEl.hidden = false;
      };

      const clearDocSource = () => {
        fromDoc = null;
        setIntakeResult(null);
      };

      const doAnalyze = async ({ filename, content_b64 }) => {
        if (intakeBusy) return;
        intakeBusy = true;
        if (intakeAnalyzeBtn) intakeAnalyzeBtn.disabled = true;
        fromDoc = null;
        setIntakeResult(null);
        setIntakeStatus('loading', `${spinner(16)}<span>正在识别《${esc(filename)}》…（本地解析，不调用外部模型）</span>`);
        try {
          const res = await api.analyzeIntake({ filename, content_b64 });
          const fields = (res && res.fields) || {};
          const patch = {};
          for (const [k, v] of Object.entries(fields)) {
            if (v === null || v === undefined || v === '') continue;
            if (KNOWN_KEYS.has(k)) patch[k] = v;
          }
          const tagline = typeof fields.tagline === 'string' ? fields.tagline.trim() : '';
          const mainName = typeof fields.name === 'string' ? fields.name.trim() : '';
          if (tagline || mainName) {
            if (tagline && mainName) patch.name = mainName.includes(tagline) ? mainName : `${mainName} · ${tagline}`;
            else patch.name = mainName || tagline;
          }
          fillForm(formRoot, patch);
          markSelected(null);
          fromDoc = { filename: res?.filename || filename, format: res?.format || extOf(filename) || 'txt' };
          setIntakeResult(res);
          setIntakeStatus('ok', `${icon('check', 14)}<span>已识别并填入下方档案；来源：《${esc(fromDoc.filename)}》。请核对后创建。</span>`);
          toast('文档识别完成，档案字段已自动填入', { type: 'success', title: '识别成功' });
          const target = bodyEl.querySelector('.new-form-section');
          if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        } catch (err) {
          let msg = err?.message || '文档解析失败，请稍后重试';
          if (err?.status === 422) msg = err?.message || '该文档格式暂不支持，请改用 DOCX / DOC / TXT / MD / PDF。';
          else if (err?.status === 413 || err?.status === 400) msg = err?.message || '文件无法解析，请检查内容或改用其他格式。';
          else if (err?.status === 401) msg = '登录状态已失效，请重新登录后再导入。';
          setIntakeStatus('error', `${icon('alert-circle', 14)}<span>${esc(msg)}</span>`);
          errorToast(err, '文档解析失败');
        } finally {
          intakeBusy = false;
          if (intakeAnalyzeBtn) intakeAnalyzeBtn.disabled = false;
          if (intakeFile) intakeFile.value = '';
        }
      };

      const analyzeFile = async (file) => {
        if (!file) return;
        const name = file.name || '文档';
        const ext = extOf(name);
        if (!INTAKE_EXT.has(ext)) {
          setIntakeStatus('error', `${icon('alert-circle', 14)}<span>不支持的文件类型${ext ? ` .${esc(ext)}` : ''}；请上传 Markdown / TXT / DOCX / DOC / PDF。</span>`);
          return;
        }
        if (file.size > INTAKE_MAX_BYTES) {
          setIntakeStatus('error', `${icon('alert-circle', 14)}<span>文件大小 ${(file.size / 1024 / 1024).toFixed(1)} MB 超过 2 MB 上限，请压缩后上传，或改用「粘贴需求文本」。</span>`);
          return;
        }
        if (!file.size) {
          setIntakeStatus('error', `${icon('alert-circle', 14)}<span>文件是空的，请检查后重试。</span>`);
          return;
        }
        try {
          setIntakeStatus('loading', `${spinner(16)}<span>正在读取《${esc(name)}》…</span>`);
          const b64 = await fileToBase64(file);
          await doAnalyze({ filename: name, content_b64: b64 });
        } catch (err) {
          setIntakeStatus('error', `${icon('alert-circle', 14)}<span>读取文件失败：${esc(err?.message || '请重试')}</span>`);
        }
      };

      if (intakeDrop) {
        intakeDrop.addEventListener('click', () => { if (!intakeBusy && intakeFile) intakeFile.click(); });
        intakeDrop.addEventListener('keydown', (event) => {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            if (!intakeBusy && intakeFile) intakeFile.click();
          }
        });
        ['dragenter', 'dragover'].forEach((evName) => {
          intakeDrop.addEventListener(evName, (event) => {
            event.preventDefault();
            if (event.dataTransfer) event.dataTransfer.dropEffect = 'copy';
            intakeDrop.classList.add('is-drag');
          });
        });
        intakeDrop.addEventListener('dragleave', (event) => {
          if (!intakeDrop.contains(event.relatedTarget)) intakeDrop.classList.remove('is-drag');
        });
        intakeDrop.addEventListener('drop', (event) => {
          event.preventDefault();
          intakeDrop.classList.remove('is-drag');
          const file = event.dataTransfer?.files?.[0];
          if (file) analyzeFile(file);
        });
      }
      if (intakeFile) {
        intakeFile.addEventListener('change', () => {
          const file = intakeFile.files?.[0];
          if (file) analyzeFile(file);
        });
      }
      if (intakeAnalyzeBtn) {
        intakeAnalyzeBtn.addEventListener('click', async () => {
          if (intakeBusy) return;
          const raw = (intakeText?.value || '').trim();
          if (!raw) {
            setIntakeStatus('error', `${icon('alert-circle', 14)}<span>请先把需求文本粘贴到输入框，再点击识别。</span>`);
            intakeText?.focus();
            return;
          }
          if (raw.length > 200000) {
            setIntakeStatus('error', `${icon('alert-circle', 14)}<span>文本过长（${raw.length.toLocaleString('zh-CN')} 字符），请精简到 20 万字符以内，或改用文件上传。</span>`);
            return;
          }
          await doAnalyze({ filename: '粘贴文本.md', content_b64: textToBase64(raw) });
        });
      }

      bodyEl.addEventListener('click', (event) => {
        const card = event.target instanceof Element ? event.target.closest('[data-template-card]') : null;
        if (!card) return;
        const id = card.dataset.tplId;
        if (id === '__blank') {
          clearDocSource();
          fillForm(formRoot, BLANK_DEFAULTS);
          markSelected('__blank');
          setStatus('已重置为空白档案，请从项目名称开始填写。');
          const nameInput = formRoot.querySelector('[data-field="name"]');
          if (nameInput) nameInput.focus();
          return;
        }
        const tpl = templates.find((t) => t.id === id);
        if (!tpl) return;
        clearDocSource();
        const filled = { ...BLANK_DEFAULTS, ...(tpl.data || {}) };
        fillForm(formRoot, filled);
        markSelected(id);
        setStatus(`已套用模板「${tpl.name}」，可继续修改后创建。`);
        if (statusEl) statusEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });

      initProfileForm(formRoot, { onChange: null, meta });
      initProfileForm(settingsRoot, { onChange: null, meta });
      // 初始同步一次（确保计数/选中态正确）
      formRoot.querySelectorAll('textarea[data-field]').forEach((el) => el.dispatchEvent(new Event('input', { bubbles: true })));
    },
  });

  const result = await modalPromise;
  if (result && typeof result === 'object') {
    const srcName = result?.from_doc?.filename || '';
    toast(
      srcName
        ? `项目已创建（来源：《${srcName}》），13 条提示词待生成——可逐条生成，或一键跑完全链路。`
        : '项目已创建，13 条提示词待生成——可逐条生成，或一键跑完全链路。',
      { type: 'success', title: '项目创建成功', duration: 4200 }
    );
    if (typeof onCreated === 'function') await onCreated(result);
    return result;
  }
  return null;
}
