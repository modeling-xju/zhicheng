/**
 * publish.js — 「发布到社区 / 编辑分享」弹窗。
 * - 未发布项目：选择可见性、标题、简介、标签、README（留空自动生成）、勾选要展示的 AI 执行成果。
 * - 已发布项目 / 编辑已有分享：更新标题、简介、标签、README 与可见性（提示词快照在详情页「刷新快照」）。
 * - 可从「执行记录」带 preselectExecution 进入：未发布时预选该执行；已发布时追加为执行成果。
 */
import { api } from './api.js';
import { icon } from './icons.js';
import { esc, toast, errorToast, openModal, spinner } from './ui.js';
import { providerLabel, executionSourceLabel, fullTime, timeAgo } from './v3ui.js';

function normalizeTags(raw) {
  const list = String(raw || '')
    .split(/[,，、\s]+/)
    .map((t) => t.trim().replace(/^#/, ''))
    .filter(Boolean);
  const out = [];
  for (const t of list) {
    if (!out.includes(t)) out.push(t);
  }
  return out;
}

function executionTitle(e) {
  return `${e.agent_name || e.agent_key || 'AI'} 执行成果`;
}

function statusIsDone(e) {
  const s = String(e?.status || '').toLowerCase();
  return s === 'done' || s === 'success' || s === 'succeeded' || s === 'completed' || !s;
}

function readmePlaceholder() {
  return `留空将由系统按项目档案、五阶段与提示词清单自动生成 README。

也可以自己写：支持 Markdown（标题、列表、表格、代码块、链接）。
例如：
## 项目亮点
- 说明这个项目解决了什么问题
- 附上一段你的 AI 执行成果摘要

> 小提示：图片请用「上传附件」方式添加，README 只渲染文字与链接。`;
}

function formHtml(state) {
  const { project, showcase, existing, executions, preselectExecution, mode, loadNote } = state;
  const pname = project?.data?.name || project?.name || '';
  const ptag = project?.data?.tagline || project?.tagline || '';
  const title = showcase?.title ?? pname;
  const tagline = showcase?.tagline ?? ptag;
  const tagsText = (Array.isArray(showcase?.tags) ? showcase.tags : []).join('，');
  const readme = showcase?.readme ?? '';
  const visibility = showcase?.visibility || (state.defaultVisibility || 'public');
  const doneExecs = executions.filter(statusIsDone);
  const selected = new Set(state.selected || []);
  const isEdit = !!existing;

  return `<form class="pub-form" data-pub-form novalidate>
    ${loadNote ? `<p class="pub-note">${icon('info', 13)} ${esc(loadNote)}</p>` : ''}
    <div class="pub-grid">
      <div class="pub-main">
        <div class="field">
          <label class="field__label" for="pub-title">分享标题 <span class="field__req" aria-hidden="true">必填</span></label>
          <input class="input" id="pub-title" name="title" type="text" maxlength="80" value="${esc(title)}" placeholder="例如：拾光集市 · 校园二手交易平台" autocomplete="off">
          <p class="field__hint">${icon('info', 12)} 默认使用项目名称；会显示在社区卡片与详情页大标题。</p>
        </div>
        <div class="field">
          <label class="field__label" for="pub-tagline">一句话简介</label>
          <input class="input" id="pub-tagline" name="tagline" type="text" maxlength="120" value="${esc(tagline)}" placeholder="用一句话说清这个项目做了什么、适合谁看" autocomplete="off">
          <p class="field__hint">${icon('info', 12)} 展示在卡片标题下方与详情页副标题，建议 20–60 字。</p>
        </div>
        <div class="field">
          <label class="field__label" for="pub-tags">标签 <span class="pub-count" data-tag-count>0 / 5</span></label>
          <input class="input" id="pub-tags" name="tags" type="text" value="${esc(tagsText)}" placeholder="用逗号或空格分隔，例如：校园，二手交易，课程设计" autocomplete="off">
          <p class="field__hint">${icon('tag', 12)} 最多 5 个，每个不超过 12 个字；标签会用于社区筛选与搜索。</p>
          <div class="pub-tag-preview" data-tag-preview></div>
        </div>
        <div class="field">
          <label class="field__label" for="pub-readme">README / 项目说明 <span class="pub-count">${isEdit ? '编辑现有 README' : '留空自动生成'}</span></label>
          <textarea class="input pub-readme-input" id="pub-readme" name="readme" rows="9" placeholder="${esc(readmePlaceholder())}">${esc(readme)}</textarea>
          <p class="field__hint">${icon('book', 12)} ${isEdit ? '修改 README 不会改变已固化的提示词快照；需要更新提示词请到详情页点「刷新快照」。' : 'README 会展示在社区详情页右栏最上方；留空则由系统自动生成（按项目档案、五阶段与提示词清单）。'}</p>
        </div>
      </div>
      <aside class="pub-side">
        <section class="pub-box">
          <h3 class="pub-box__title">${icon('globe', 14)} 可见性</h3>
          <label class="pub-radio ${visibility === 'public' ? 'is-checked' : ''}">
            <input type="radio" name="visibility" value="public" ${visibility === 'public' ? 'checked' : ''}>
            <span class="pub-radio__body"><b>${icon('globe', 13)} 公开到社区</b><small>出现在社区列表与搜索中；所有人可浏览、Star、Fork。</small></span>
          </label>
          <label class="pub-radio ${visibility === 'private' ? 'is-checked' : ''}">
            <input type="radio" name="visibility" value="private" ${visibility === 'private' ? 'checked' : ''}>
            <span class="pub-radio__body"><b>${icon('lock', 13)} 仅自己可见</b><small>作为私密草稿/私藏；仅你与管理员可见，不会出现在社区列表。</small></span>
          </label>
        </section>
        ${isEdit
    ? `<section class="pub-box">
            <h3 class="pub-box__title">${icon('layers', 14)} 成果产物</h3>
            <p class="pub-box__note">${showcase?.artifact_count != null ? `当前分享已有 <b>${esc(showcase.artifact_count)}</b> 项成果产物。` : '已有成果产物会保留。'}</p>
            <p class="pub-box__hint">${icon('info', 12)} 提示词与项目快照需在详情页点「刷新快照」；AI 执行成果请到「钱包与密钥 → 执行记录」点「添加到已发布分享」，或上传附件（详情页右栏）。</p>
            ${preselectExecution ? `<p class="pub-box__preselect">${icon('play', 12)} 保存后将把选中的执行记录追加为执行成果。</p>` : ''}
          </section>`
    : `<section class="pub-box pub-box--execs">
            <h3 class="pub-box__title">${icon('layers', 14)} 展示哪些 AI 执行成果 <span class="pub-count" data-exec-count></span></h3>
            <p class="pub-box__hint">${icon('info', 12)} 勾选已完成的执行记录，它们会固化为右栏「执行成果」，与左栏提示词按工序对照。发布后还可以继续追加。</p>
            ${doneExecs.length
    ? `<div class="pub-execs" data-pub-execs>
                ${doneExecs.map((e) => `<label class="pub-exec ${selected.has(String(e.id)) ? 'is-checked' : ''}" data-pub-exec="${esc(e.id)}">
                  <input type="checkbox" name="exec" value="${esc(e.id)}" ${selected.has(String(e.id)) ? 'checked' : ''}>
                  <span class="pub-exec__body">
                    <b>${esc(executionTitle(e))}</b>
                    <small>${esc(e.agent_key ? String(e.agent_key).toUpperCase() : '')}${e.source || e.mode ? ` · ${esc(executionSourceLabel(e.source || e.mode))}` : ''}${e.provider ? ` · ${esc(providerLabel(e.provider))}` : ''}${e.created_at ? ` · ${esc(timeAgo(e.created_at))}` : ''}</small>
                  </span>
                </label>`).join('')}
              </div>
              ${preselectExecution && !doneExecs.some((e) => String(e.id) === String(preselectExecution)) ? `<p class="pub-box__preselect">${icon('play', 12)} 已预选执行记录 <code>${esc(preselectExecution)}</code>（不在最近列表中，仍会作为成果展示）。</p>` : ''}`
    : `<p class="pub-box__empty">${icon('play', 12)} 还没有已完成的 AI 执行记录。可以先发布，之后在「执行记录」里用 AI 跑出结果，再点「添加到已发布分享」。</p>`}
          </section>`}
        <section class="pub-box pub-box--check">
          <h3 class="pub-box__title">${icon('shield', 14)} 发布前确认</h3>
          <ul class="pub-checks">
            <li>${icon('check', 12)} 快照仅包含脱敏后的项目档案与提示词，不含敏感原文</li>
            <li>${icon('check', 12)} 发布后项目继续迭代不会自动改写已发布内容</li>
            <li>${icon('check', 12)} 可随时编辑、改可见性、刷新快照或撤回分享</li>
          </ul>
        </section>
      </aside>
    </div>
    <p class="pub-error" data-pub-error hidden></p>
    <footer class="pub-actions">
      <span class="pub-actions__hint">${icon('lock', 12)} ${isEdit ? '保存修改后立即生效；已 Star / Fork 的用户不受影响。' : '发布后可在「我的分享」中管理。'}</span>
      <div class="pub-actions__btns">
        <button type="button" class="btn btn--ghost" data-pub-cancel>取消</button>
        <button type="submit" class="btn btn--primary" data-pub-submit>${icon(isEdit ? 'check' : 'upload', 15)}<span>${isEdit ? '保存修改' : (visibility === 'private' ? '保存为私密分享' : '发布到社区')}</span></button>
      </div>
    </footer>
  </form>`;
}

/**
 * 打开「发布到社区 / 编辑分享」弹窗。
 * @param {object} opts
 * @param {object} opts.ctx 应用 ctx
 * @param {string|null} opts.projectId 项目 id（从项目内发布时提供）
 * @param {object|null} opts.showcase 已有分享（编辑时提供；也可从 project.published 推断）
 * @param {string|null} opts.preselectExecution 预选的执行记录 id
 * @param {(result:{showcase:object, mode:'create'|'edit', refreshed?:boolean})=>void} opts.onDone
 * @param {()=>void} opts.onCancel
 */
export async function openPublishModal({ ctx, projectId = null, showcase = null, preselectExecution = null, onDone = null, onCancel = null } = {}) {
  let settled = false;
  let dataRef = null;

  const result = await openModal({
    title: '发布到社区',
    kicker: 'PUBLISH TO COMMUNITY',
    subtitle: '把提示词、脱敏项目档案与 AI 执行成果固化成一份可对照的分享。',
    size: 'lg',
    className: 'modal--publish',
    body: `<div class="pub-loading">${spinner(22)}<span>正在读取项目档案与执行记录…</span></div>`,
    actions: [],
    onMount: ({ body, close }) => {
      (async () => {
        try {
          const [projRes, execRes] = await Promise.all([
            projectId ? api.getProject(projectId).catch(() => null) : Promise.resolve(null),
            projectId ? api.listExecutions(projectId, { limit: 40 }).catch(() => ({ items: [] })) : Promise.resolve({ items: [] }),
          ]);
          const detail = projRes || {};
          const project = detail.project || detail || null;
          const published = detail.published || project?.published || null;
          let existing = showcase || null;
          if (!existing && published?.showcase_id) {
            try { existing = await api.getShowcase(published.showcase_id); } catch { existing = { id: published.showcase_id, visibility: published.visibility || 'public' }; }
          }
          if (existing && !existing.title && !showcase) existing = { ...existing, title: project?.data?.name || '', tagline: project?.data?.tagline || '' };
          const executions = Array.isArray(execRes?.items) ? execRes.items : [];
          const state = {
            project, showcase: existing || { title: project?.data?.name || '', tagline: project?.data?.tagline || '', tags: [], readme: '', visibility: 'public' },
            existing, executions, preselectExecution, selected: preselectExecution ? [String(preselectExecution)] : [],
            mode: existing ? 'edit' : 'create',
            loadNote: existing ? '正在编辑已有分享：修改标题、简介、标签、README 与可见性；提示词快照请在详情页点「刷新快照」。' : '',
          };
          dataRef = state;
          const render = () => {
            const isEdit = !!state.existing;
            body.innerHTML = formHtml(state);
            const form = body.querySelector('[data-pub-form]');
            if (!form) return;
            const errEl = body.querySelector('[data-pub-error]');
            const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>` : ''; } };
            const updateTags = () => {
              const tags = normalizeTags(form.querySelector('[name="tags"]')?.value);
              const counter = form.querySelector('[data-tag-count]');
              if (counter) { counter.textContent = `${tags.length} / 5`; counter.classList.toggle('is-over', tags.length > 5); }
              const preview = form.querySelector('[data-tag-preview]');
              if (preview) preview.innerHTML = tags.slice(0, 8).map((t) => `<span class="tag tag--soft">${esc(t)}</span>`).join('');
            };
            const updateExecCount = () => {
              const n = form.querySelectorAll('input[name="exec"]:checked').length;
              const c = form.querySelector('[data-exec-count]');
              if (c) c.textContent = n ? `已选 ${n} 项` : '可多选';
              form.querySelectorAll('.pub-exec').forEach((row) => {
                const cb = row.querySelector('input[name="exec"]');
                row.classList.toggle('is-checked', !!cb?.checked);
              });
            };
            const updateSubmit = () => {
              const btn = form.querySelector('[data-pub-submit] span');
              if (!btn) return;
              const vis = form.querySelector('input[name="visibility"]:checked')?.value || 'public';
              if (isEdit) btn.textContent = '保存修改';
              else btn.textContent = vis === 'private' ? '保存为私密分享' : '发布到社区';
              form.querySelectorAll('.pub-radio').forEach((r) => r.classList.toggle('is-checked', !!r.querySelector('input')?.checked));
            };
            updateTags();
            updateExecCount();
            updateSubmit();
            form.addEventListener('change', (ev) => {
              const t = ev.target;
              if (!(t instanceof Element)) return;
              if (t.matches('input[name="exec"]')) updateExecCount();
              if (t.matches('input[name="visibility"]')) updateSubmit();
            });
            form.querySelector('[name="tags"]')?.addEventListener('input', updateTags);
            form.querySelector('[data-pub-cancel]')?.addEventListener('click', () => {
              settled = true;
              onCancel?.();
              close(null);
            });
            form.addEventListener('submit', async (ev) => {
              ev.preventDefault();
              setErr('');
              const fd = new FormData(form);
              const title = String(fd.get('title') || '').trim();
              const tagline = String(fd.get('tagline') || '').trim();
              const tags = normalizeTags(fd.get('tags'));
              const readmeRaw = String(fd.get('readme') || '');
              const readme = readmeRaw.trim();
              const visibility = String(fd.get('visibility') || 'public');
              if (!title) { setErr('请填写分享标题（可默认使用项目名称）'); return; }
              if (tags.length > 5) { setErr('标签最多 5 个，请精简一下'); return; }
              const longTag = tags.find((t) => t.length > 12);
              if (longTag) { setErr(`标签「${longTag}」超过 12 个字，请缩短`); return; }
              if (tagline.length > 120) { setErr('一句话简介请控制在 120 字以内'); return; }
              const submit = form.querySelector('[data-pub-submit]');
              if (submit) { submit.disabled = true; submit.innerHTML = `${spinner(14)}<span>${isEdit ? '正在保存…' : '正在发布…'}</span>`; }
              try {
                if (isEdit) {
                  const sid = state.existing.id;
                  const payload = { visibility, title, tagline, tags };
                  if (readme) payload.readme = readme;
                  else if (state.existing.readme) payload.readme = '';
                  let updated = await api.updateShowcase(sid, payload);
                  let appended = false;
                  if (preselectExecution) {
                    try {
                      const exec = state.executions.find((e) => String(e.id) === String(preselectExecution));
                      await api.addShowcaseArtifact(sid, { kind: 'execution', execution_id: preselectExecution, title: executionTitle(exec || {}) });
                      appended = true;
                    } catch (e) {
                      if (e?.status === 409 || e?.status === 400) { /* 已添加或不允许重复，忽略为已存在 */ } else throw e;
                    }
                  }
                  const sh = updated?.showcase || updated || state.existing;
                  toast(appended ? '分享已更新，执行成果已追加' : '分享修改已保存', { type: 'success' });
                  settled = true;
                  onDone?.({ showcase: sh, mode: 'edit', appended });
                  close({ showcase: sh, mode: 'edit', appended });
                } else {
                  if (!projectId) throw new Error('缺少项目信息，无法发布');
                  const execIds = Array.from(form.querySelectorAll('input[name="exec"]:checked')).map((x) => x.value);
                  if (preselectExecution && !execIds.includes(String(preselectExecution))) execIds.unshift(String(preselectExecution));
                  const payload = { visibility, title, tagline, tags };
                  if (readme) payload.readme = readme;
                  if (execIds.length) payload.artifact_execution_ids = execIds;
                  const res = await api.publishProject(projectId, payload);
                  const sh = res?.showcase || res;
                  toast(visibility === 'private' ? '已保存为私密分享，可在「我的分享」中管理' : '已发布到社区，快去看看你的作品', { type: 'success', duration: 3000 });
                  settled = true;
                  onDone?.({ showcase: sh, mode: 'create' });
                  close({ showcase: sh, mode: 'create' });
                }
              } catch (err) {
                if (submit) { submit.disabled = false; submit.innerHTML = `${icon(isEdit ? 'check' : 'upload', 15)}<span>${isEdit ? '保存修改' : '发布到社区'}</span>`; }
                setErr(err?.message || '操作失败，请稍后重试');
              }
            });
          };
          render();
        } catch (err) {
          body.innerHTML = `<div class="pub-loading pub-loading--error">${icon('alert-circle', 22)}<span>${esc(err?.message || '读取项目信息失败')}</span><button type="button" class="btn btn--ghost btn--sm" data-pub-close>关闭</button></div>`;
          body.querySelector('[data-pub-close]')?.addEventListener('click', () => { settled = true; onCancel?.(); close(null); });
        }
      })();
    },
  });
  if (!settled) onCancel?.();
  return result;
}
