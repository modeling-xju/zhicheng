/**
 * execute.js — 项目内「用 AI 执行」：执行弹层、异步轮询、结果查看（复制 / 下载 / 发布到社区）。
 * 被流水线阅读区、项目画布节点检查器、账号页「执行记录」复用。
 */
import { api } from './api.js';
import { auth, getAi } from './auth.js';
import { store } from './store.js';
import { icon } from './icons.js';
import {
  esc, toast, errorToast, openModal, confirmDialog, copyWithButton, copyText, downloadBlob, spinner, runBusy,
} from './ui.js';
import { renderMarkdown } from './markdown.js';
import {
  executionSourceLabel, providerLabel, fmtCredits, fullTime, timeAgo, clip, loginWithNext, gotoLogin,
} from './v3ui.js';
import { openPublishModal } from './publish.js';
import { emitProjectChanged, emitRunsChanged } from './events.js';
import { execCacheBadge, execCacheNote, execCache, fmtInt } from './cacheui.js';

const POLL_MS = 900;
const POLL_MAX = 120000;

/* --------------------------------- 状态小工具 --------------------------------- */

export function executionStatusView(status) {
  const map = {
    queued: { label: '排队中', tone: 'gold', icon: 'clock' },
    running: { label: '执行中', tone: 'blue', icon: 'spinner' },
    done: { label: '已完成', tone: 'green', icon: 'check-circle' },
    failed: { label: '失败', tone: 'cinnabar', icon: 'x-circle' },
  };
  return map[String(status || '').toLowerCase()] || { label: status || '未知', tone: 'muted', icon: 'info' };
}

export function statusClass(status) {
  return executionStatusView(status).tone;
}

function agentLabel(ex) {
  return ex?.agent_name || ex?.agent_key || 'AI';
}

function resultTitle(ex) {
  return `${agentLabel(ex)} 执行成果`;
}

function safeFileName(ex) {
  const base = `${ex?.agent_key || 'execution'}-v${ex?.prompt_version || 1}`;
  return base.replace(/[\\/:*?"<>|\s]+/g, '-') + '.md';
}

export function executionMetaLine(ex) {
  const bits = [];
  if (ex?.source || ex?.mode) bits.push(executionSourceLabel(ex.source || ex.mode));
  if (ex?.provider) bits.push(providerLabel(ex.provider));
  if (ex?.model) bits.push(ex.model);
  return bits.filter(Boolean).join(' · ');
}

function copyTextOf(ex) {
  const head = `# ${resultTitle(ex)}\n\n> 来源：${executionMetaLine(ex) || 'AI 执行'}\n> 提示词版本：v${ex?.prompt_version || 1}\n> 生成时间：${fullTime(ex?.finished_at || ex?.created_at)}\n\n`;
  return `${head}${ex?.output || ''}`;
}

/* --------------------------------- 结果 HTML --------------------------------- */

export function resultBlockHtml(ex, { projectName = '', showHistoryLink = false } = {}) {
  const st = executionStatusView(ex?.status);
  const meta = executionMetaLine(ex);
  const cache = execCache(ex);
  const tokens = [];
  if (ex?.input_tokens != null || ex?.output_tokens != null) tokens.push(`tokens ${Number(ex.input_tokens || 0)} in / ${Number(ex.output_tokens || 0)} out`);
  if (ex?.credits != null) tokens.push(`扣费 ${fmtCredits(ex.credits)} 积分`);
  if (ex?.duration_ms != null) tokens.push(`耗时 ${ex.duration_ms < 1000 ? `${ex.duration_ms} ms` : `${(ex.duration_ms / 1000).toFixed(1)} s`}`);
  if (ex?.prompt_version) tokens.push(`提示词 v${ex.prompt_version}`);
  return `<section class="exe-result" data-exe-result="${esc(ex?.id || '')}">
    <header class="exe-result__head">
      <div class="exe-result__headline">
        <span class="exe-result__badge exe-result__badge--${st.tone}">${icon(st.icon, 13)} ${esc(st.label)}</span>
        <h3 class="exe-result__title">${esc(resultTitle(ex))}</h3>
        <p class="exe-result__meta">
          ${meta ? `<span>${esc(meta)}</span>` : ''}
          ${tokens.length ? `<span>${esc(tokens.join(' · '))}</span>` : ''}
          ${ex?.created_at ? `<span>${esc(fullTime(ex.finished_at || ex.created_at))}</span>` : ''}
          ${projectName ? `<span>${esc(projectName)}</span>` : ''}
        </p>
        ${cache ? `<div class="exe-result__cache" data-exe-cache="${esc(ex?.id || '')}">${execCacheBadge(ex)}<span class="exe-result__cache-note">${icon('info', 12)} ${esc(execCacheNote(ex))}</span></div>` : ''}
      </div>
    </header>
    ${ex?.error ? `<div class="exe-result__error">${icon('alert-circle', 15)}<div><b>执行失败</b><span>${esc(ex.error)}</span></div></div>` : ''}
    ${ex?.output ? `<div class="exe-result__output md-body" data-exe-output>${renderMarkdown(ex.output)}</div>` : (String(ex?.status || '').toLowerCase() === 'failed' ? '' : `<p class="exe-result__empty">${icon('info', 13)} 没有返回正文。</p>`)}
    ${ex?.id ? `<footer class="exe-result__foot">
      <div class="exe-result__actions">
        ${ex?.output ? `<button type="button" class="btn btn--ghost btn--sm" data-action="exe-copy">${icon('copy', 14)}<span>复制结果</span></button>
        <button type="button" class="btn btn--ghost btn--sm" data-action="exe-download">${icon('download', 14)}<span>下载 .md</span></button>
        <button type="button" class="btn btn--primary btn--sm" data-action="exe-publish">${icon('upload', 14)}<span>发布到社区 / 添加成果</span></button>` : ''}
        ${showHistoryLink ? `<a class="btn btn--quiet btn--sm" href="#/account?tab=executions">${icon('history', 14)}<span>查看全部执行记录</span></a>` : ''}
      </div>
      <p class="exe-result__note">${icon('info', 12)} ${ex?.source === 'demo' || ex?.provider === 'demo' ? (cache ? '演示引擎按真实前缀标记模拟命中，未调用模型、不扣积分。' : '演示引擎生成，未调用真实模型、不扣积分。') : '执行结果已记入「执行记录」，可随时回来复制、下载或发布为成果。'}</p>
    </footer>` : ''}
  </section>`;
}

async function fetchPublished(projectId) {
  try {
    const d = await api.getProject(projectId);
    return d?.published || d?.project?.published || null;
  } catch {
    return null;
  }
}

async function publishExecution(ctx, projectId, ex, { onPublished, close } = {}) {
  if (!auth.user) { loginWithNext(window.location.hash || '#/account'); return; }
  const pub = await fetchPublished(projectId);
  if (pub?.showcase_id) {
    const ok = await confirmDialog({
      title: '添加到已发布分享？',
      kicker: 'ADD TO PUBLISHED SHOWCASE',
      message: `会把「${resultTitle(ex)}」追加到你已发布的社区分享中，与对应的提示词一起展示；原项目与分享的其他内容不变。`,
      confirmLabel: '添加到分享',
      cancelLabel: '取消',
      iconName: 'upload',
    });
    if (!ok) return;
    try {
      await api.addShowcaseArtifact(pub.showcase_id, { kind: 'execution', execution_id: ex.id, title: resultTitle(ex) });
      toast('已添加到已发布分享', { type: 'success' });
      onPublished?.({ showcase_id: pub.showcase_id, visibility: pub.visibility });
      emitRunsChanged('execution');
      emitProjectChanged('execution');
    } catch (err) {
      errorToast(err, '添加到分享失败');
    }
    return;
  }
  // 先收起执行结果弹层，再打开发布弹窗（避免两层 modal 叠放、发布后仍被结果层挡住）
  try { if (typeof close === 'function') close(null); } catch { /* ignore */ }
  await openPublishModal({
    ctx,
    projectId,
    preselectExecution: ex.id,
    onDone: async (r) => {
      if (r?.showcase?.id) {
        onPublished?.({ showcase_id: r.showcase.id, visibility: r.showcase.visibility });
        toast('成果已随分享发布到社区', { type: 'success' });
      }
      try { await ctx?.refresh?.({ rerender: false }); } catch { /* ignore */ }
    },
  });
}

function bindResultActions(scope, { ctx, projectId, execution, onPublished, onDeleted, close } = {}) {
  const ex = execution;
  const onClick = async (ev) => {
    const t = ev.target instanceof Element ? ev.target.closest('[data-action]') : null;
    if (!t || !scope.contains(t)) return;
    const action = t.dataset.action;
    if (action === 'exe-copy') {
      ev.preventDefault();
      await copyWithButton(t, copyTextOf(ex), '执行结果已复制（含标题与元信息）');
    } else if (action === 'exe-download') {
      ev.preventDefault();
      const blob = new Blob([copyTextOf(ex)], { type: 'text/markdown;charset=utf-8' });
      downloadBlob(safeFileName(ex), blob);
      toast('已下载 .md 文件', { type: 'success' });
    } else if (action === 'exe-publish') {
      ev.preventDefault();
      await publishExecution(ctx, projectId, ex, { onPublished, close });
    } else if (action === 'exe-delete') {
      ev.preventDefault();
      const ok = await confirmDialog({
        title: '删除这条执行记录？',
        kicker: 'DELETE EXECUTION',
        message: '删除后结果正文不可恢复；已经发布到社区的执行成果快照不受影响。',
        confirmLabel: '删除',
        cancelLabel: '取消',
        danger: true,
        iconName: 'trash',
      });
      if (!ok) return;
      try {
        await api.deleteExecution(ex.id);
        toast('执行记录已删除', { type: 'success' });
        onDeleted?.(ex.id);
        close?.(true);
      } catch (err) {
        errorToast(err, '删除执行记录失败');
      }
    }
  };
  scope.addEventListener('click', onClick);
  return () => scope.removeEventListener('click', onClick);
}

/** 打开单条执行结果的查看弹层（执行记录 / 执行完成后使用）。 */
export async function openExecutionResult({ ctx, projectId, execution, onChanged, onDeleted } = {}) {
  const pid = projectId || execution?.project_id || store.currentId;
  await openModal({
    title: '执行结果',
    kicker: 'AI EXECUTION RESULT',
    subtitle: '可复制、下载为 .md，或发布为社区分享中的「执行成果」。',
    size: 'lg',
    className: 'modal--execution-result',
    body: `<div class="exe-loading">${spinner(22)}<span>正在读取执行结果…</span></div>`,
    actions: [],
    onMount: ({ body, close }) => {
      let cleanup = null;
      (async () => {
        try {
          const res = await api.getExecution(execution.id);
          const ex = res?.execution || res || execution;
          body.innerHTML = resultBlockHtml(ex, { projectName: store.detail?.project?.data?.name || '' });
          cleanup = bindResultActions(body, {
            ctx, projectId: pid, execution: ex,
            onPublished: () => onChanged?.(),
            onDeleted: (id) => onDeleted?.(id),
            close,
          });
        } catch (err) {
          body.innerHTML = `<div class="exe-loading exe-loading--error">${icon('alert-circle', 22)}<span>${esc(err?.message || '读取执行结果失败')}</span><button type="button" class="btn btn--ghost btn--sm" data-exe-close>关闭</button></div>`;
          body.querySelector('[data-exe-close]')?.addEventListener('click', () => close(null));
        }
      })();
      body.addEventListener('click', (ev) => {
        if (ev.target instanceof Element && ev.target.closest('[data-exe-close]')) close(null);
      });
      // 弹层关闭后移除绑定（scope 随弹层销毁，无需额外处理）
      void cleanup;
    },
  });
}

/* --------------------------------- 执行弹层 --------------------------------- */

/**
 * 打开「用 AI 执行」弹层。
 * @param {object} opts { ctx, projectId, agentKey, agentName, agentGlyph }
 */
export async function openExecuteModal({ ctx, projectId, agentKey, agentName = '', agentGlyph = '', onDone = null } = {}) {
  const pid = projectId || store.currentId;
  if (!pid || !agentKey) { toast('缺少项目或工序信息，无法执行', { type: 'error' }); return; }
  if (!auth.user) { loginWithNext(window.location.hash || '#/overview'); return; }

  await openModal({
    title: '用 AI 执行这道工序',
    kicker: 'RUN WITH AI',
    subtitle: '选择执行方式，确认将发送的提示词摘要；执行完成后可复制、下载或发布为成果。',
    size: 'lg',
    className: 'modal--execute',
    body: `<div class="exe-loading">${spinner(22)}<span>正在读取提示词与执行方式…</span></div>`,
    actions: [],
    onMount: ({ body, close }) => {
      let alive = true;
      let pollTimer = 0;
      let cleanup = null;
      let state = null;

      const stopPoll = () => {
        alive = false;
        if (pollTimer) { clearTimeout(pollTimer); pollTimer = 0; }
      };
      const origClose = close;
      const safeClose = (v) => { stopPoll(); cleanup?.(); origClose(v); };

      (async () => {
        try {
          const [projRes, aiSet, provRes, walletRes, promptRes] = await Promise.all([
            api.getProject(pid).catch(() => null),
            api.getAiSettings().catch(() => ({})),
            api.getProviderKeys().catch(() => ({ items: [] })),
            api.getWallet().catch(() => null),
            api.getPrompt(pid, agentKey).catch((err) => ({ __error: err })),
          ]);
          if (!alive) return;
          const detail = projRes || {};
          const project = detail.project || detail || {};
          const pdata = project.data || {};
          const projectName = pdata.name || project.name || store.detail?.project?.data?.name || '当前项目';
          const published = detail.published || project.published || null;
          const prompt = promptRes && !promptRes.__error ? (promptRes.prompt || promptRes) : null;
          const promptError = promptRes?.__error?.message || '';
          const providers = Array.isArray(provRes?.items) ? provRes.items : [];
          const aiEnabled = !!(aiSet?.platform_available ?? getAi()?.platform_available ?? getAi()?.enabled);
          const balance = Number(walletRes?.balance ?? 0);
          const nm = agentName || prompt?.agent_name || detail?.stages?.flatMap((s) => s.agents || []).find((a) => a.key === agentKey)?.name || agentKey.toUpperCase();
          const glyph = agentGlyph || prompt?.glyph || detail?.stages?.flatMap((s) => s.agents || []).find((a) => a.key === agentKey)?.glyph || '智';
          const text = String(prompt?.text || '');
          const version = prompt?.version || prompt?.prompt_version || 1;
          const tokens = prompt?.tokens || prompt?.token_count || null;

          const sources = [
            { key: 'byok', label: '我的模型密钥', icon: 'key', desc: '用你添加的 Provider Key 调用模型；不扣平台积分，密钥加密保存、不回显。', available: providers.length > 0, note: providers.length ? `将使用：${providers[0]?.label || providerLabel(providers[0]?.provider)}${providers[0]?.model ? ` · ${providers[0].model}` : ''}` : '还没有添加 Provider Key' },
            { key: 'platform', label: '平台模型', icon: 'spark', desc: '使用平台托管的模型；按 token 扣积分（1 积分/千输入、2 积分/千输出，最低 1 积分），失败不扣费。', available: aiEnabled, note: aiEnabled ? `当前余额 ${fmtCredits(balance)} 积分` : '平台模型未配置（ZC_PLATFORM_LLM_API_KEY）' },
            { key: 'demo', label: '演示引擎', icon: 'play', desc: '本地生成结构化示例交付物，明确标注「演示引擎 · 未调用真实模型」；不联网、不扣积分。', available: true, note: '推荐用于走通流程与验收演示' },
          ];
          const defaultSource = providers.length ? 'byok' : (aiEnabled ? 'platform' : 'demo');
          state = { projectName, published, prompt, promptError, text, version, tokens, nm, glyph, sources, source: defaultSource, submitting: false, execution: null };
          renderForm();
        } catch (err) {
          if (!alive) return;
          body.innerHTML = `<div class="exe-loading exe-loading--error">${icon('alert-circle', 22)}<span>${esc(err?.message || '读取执行配置失败')}</span><button type="button" class="btn btn--ghost btn--sm" data-exe-close>关闭</button></div>`;
          body.querySelector('[data-exe-close]')?.addEventListener('click', () => safeClose(null));
        }
      })();

      function renderForm() {
        const s = state;
        const excerpt = s.text ? clip(s.text.replace(/\s+/g, ' '), 220) : '';
        const pc = s.prompt?.cache || null;
        const cacheHint = pc && Number(pc.prefix_tokens || 0) > 0 ? ` · 共享前缀 ${fmtInt(pc.prefix_tokens)} tok` : '';
        body.innerHTML = `<form class="exe-form" data-exe-form novalidate>
          <section class="exe-target">
            <span class="exe-target__glyph" aria-hidden="true">${esc(s.glyph)}</span>
            <div class="exe-target__text">
              <span class="kicker kicker--muted">TARGET PROMPT</span>
              <h3 class="exe-target__name">${esc(s.nm)} <span class="exe-target__ver">v${esc(s.version)}</span></h3>
              <p class="exe-target__meta">${esc(s.projectName)} · ${s.tokens ? `${esc(s.tokens)} tokens · ` : ''}${s.text ? `${s.text.length.toLocaleString('zh-CN')} 字符` : '未读取到正文'}${esc(cacheHint)}</p>
            </div>
            <span class="pill pill--soft">${icon('spine', 11)} ${esc(String(agentKey).toUpperCase())}</span>
          </section>

          ${s.promptError ? `<p class="exe-warn">${icon('alert-circle', 14)} 提示词读取失败：${esc(s.promptError)}。请先在流水线生成这道工序的提示词再执行。</p>` : ''}

          <section class="exe-prompt">
            <details class="exe-prompt__details">
              <summary class="exe-prompt__summary">${icon('eye', 14)}<span>查看将发送的提示词摘要</span><small>${s.text ? `${s.text.length.toLocaleString('zh-CN')} 字符` : '暂无正文'}</small>${icon('chevron-down', 14)}</summary>
              ${s.text
    ? `<div class="exe-prompt__excerpt">${esc(excerpt)}${s.text.length > 220 ? '…' : ''}</div>
                 <pre class="exe-prompt__full" tabindex="0" aria-label="完整提示词预览">${esc(s.text)}</pre>
                 <p class="exe-prompt__hint">${icon('shield', 12)} 完整提示词（v${esc(s.version)}）将随请求发送；只包含当前项目脱敏后的档案与上游产物，不会发送任何未脱敏原文。${s.promptError ? '' : ''}</p>`
    : `<p class="exe-prompt__hint">${icon('info', 12)} 没有可预览的提示词正文。</p>`}
            </details>
          </section>

          <section class="exe-source">
            <div class="exe-source__head"><span class="kicker">EXECUTION SOURCE</span><h3 class="exe-source__title">选择执行方式</h3></div>
            <div class="exe-source__grid" role="radiogroup" aria-label="执行方式">
              ${s.sources.map((src) => `<label class="exe-source__opt ${s.source === src.key ? 'is-checked' : ''} ${src.available ? '' : 'is-disabled'}" data-exe-source-opt="${esc(src.key)}">
                <input type="radio" name="exe-source" value="${esc(src.key)}" ${s.source === src.key ? 'checked' : ''} ${src.available ? '' : 'disabled'}>
                <span class="exe-source__opt-body">
                  <b>${icon(src.icon, 14)} ${esc(src.label)}</b>
                  <small>${esc(src.desc)}</small>
                  <em class="${src.available ? '' : 'is-off'}">${esc(src.note)}</em>
                </span>
              </label>`).join('')}
            </div>
            <p class="exe-source__links">
              ${s.sources.find((x) => x.key === 'byok')?.available ? '' : `<a href="#/account?tab=providers">${icon('key', 12)} 去添加模型密钥</a>`}
              <a href="#/account?tab=wallet">${icon('wallet', 12)} 钱包与充值</a>
              <a href="#/account?tab=executions">${icon('history', 12)} 执行记录</a>
            </p>
          </section>

          <section class="exe-instruction">
            <label class="field__label" for="exe-instruction">补充要求 <span class="pub-count">可选 · 最多 1000 字</span></label>
            <textarea class="input" id="exe-instruction" name="instruction" rows="3" maxlength="1000" placeholder="例如：面向答辩评委，压缩到 1200 字以内，突出风险与应对；或：只输出表格。"></textarea>
            <p class="field__hint">${icon('info', 12)} 补充要求会附在提示词末尾一起发送；留空则按提示词原文执行。</p>
          </section>

          <p class="exe-error" data-exe-error hidden></p>
          <footer class="exe-actions">
            <span class="exe-actions__hint">${icon('info', 12)} ${s.source === 'platform' ? '平台模型按 token 扣积分；失败不扣费。' : s.source === 'byok' ? '使用你的模型密钥；不扣平台积分。' : '演示引擎不联网、不扣积分。'}</span>
            <div class="exe-actions__btns">
              <button type="button" class="btn btn--ghost" data-exe-cancel>取消</button>
              <button type="submit" class="btn btn--primary" data-exe-submit ${s.promptError || !s.text ? 'disabled' : ''}>${icon('play', 15)}<span>开始执行</span></button>
            </div>
          </footer>
        </form>`;

        const form = body.querySelector('[data-exe-form]');
        const errEl = body.querySelector('[data-exe-error]');
        const setErr = (m, link = '') => {
          if (!errEl) return;
          errEl.hidden = !m;
          errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>${link}` : '';
        };
        form.querySelector('[data-exe-cancel]')?.addEventListener('click', () => safeClose(null));
        form.addEventListener('change', (ev) => {
          const t = ev.target;
          if (t instanceof Element && t.matches('input[name="exe-source"]')) {
            state.source = t.value;
            form.querySelectorAll('.exe-source__opt').forEach((o) => o.classList.toggle('is-checked', !!o.querySelector('input')?.checked));
            const hint = form.querySelector('.exe-actions__hint');
            if (hint) hint.innerHTML = `${icon('info', 12)} ${state.source === 'platform' ? '平台模型按 token 扣积分；失败不扣费。' : state.source === 'byok' ? '使用你的模型密钥；不扣平台积分。' : '演示引擎不联网、不扣积分。'}`;
          }
        });
        form.addEventListener('submit', (ev) => {
          ev.preventDefault();
          runExecution(form, setErr);
        });
      }

      async function runExecution(form, setErr) {
        if (state.submitting) return;
        const instruction = String(form.querySelector('[name="instruction"]')?.value || '').trim();
        const source = state.source;
        const submit = form.querySelector('[data-exe-submit]');
        setErr('');
        state.submitting = true;
        if (submit) { submit.disabled = true; submit.innerHTML = `${spinner(15)}<span>提交中…</span>`; }
        let ex = null;
        try {
          const payload = { agent_key: agentKey, instruction, source: source === 'auto' ? 'auto' : source };
          const res = await api.createExecution(pid, payload);
          ex = res?.execution || res;
          if (!ex?.id) throw new Error('未返回执行记录');
          state.execution = ex;
          renderProgress(ex);
          poll(ex.id);
        } catch (err) {
          state.submitting = false;
          if (submit) { submit.disabled = false; submit.innerHTML = `${icon('play', 15)}<span>开始执行</span>`; }
          const code = err?.code || '';
          let msg = err?.message || '提交执行失败，请稍后重试';
          let link = '';
          if (err?.status === 402 || code === 'INSUFFICIENT_CREDITS') { msg = err?.message || '积分不足，无法使用平台模型执行'; link = `<a class="btn btn--ghost btn--sm" href="#/account?tab=wallet">${icon('wallet', 13)}<span>去充值</span></a>`; }
          else if (code === 'PROVIDER_KEY_REQUIRED') link = `<a class="btn btn--ghost btn--sm" href="#/account?tab=providers">${icon('key', 13)}<span>添加模型密钥</span></a>`;
          else if (code === 'PLATFORM_AI_NOT_CONFIGURED') msg = '平台模型尚未配置，请改用「我的模型密钥」或「演示引擎」。';
          else if (code === 'PROMPT_NOT_FOUND') msg = '当前工序还没有可执行的提示词，请先生成提示词。';
          setErr(msg, link);
        }
      }

      function renderProgress(ex) {
        const st = executionStatusView(ex?.status || 'queued');
        body.innerHTML = `<div class="exe-progress" data-exe-progress>
          <div class="exe-progress__orb ${st.tone === 'cinnabar' ? 'is-failed' : ''}">${st.tone === 'cinnabar' ? icon('x-circle', 26) : spinner(28)}</div>
          <span class="kicker kicker--muted">AI EXECUTION · ${esc(String(agentKey).toUpperCase())}</span>
          <h3 class="exe-progress__title" data-exe-progress-title>${esc(st.label)}…</h3>
          <p class="exe-progress__desc" data-exe-progress-desc>正在用${state.source === 'platform' ? '平台模型' : state.source === 'byok' ? '你的模型密钥' : '演示引擎'}执行「${esc(state.nm)}」，通常几秒内完成；请保持页面打开。</p>
          <div class="exe-progress__bar"><span></span></div>
          <p class="exe-progress__meta">${esc(state.projectName)} · 执行记录 <code>${esc(ex?.id || '')}</code></p>
          <div class="exe-progress__actions">
            <button type="button" class="btn btn--quiet btn--sm" data-exe-background>${icon('clock', 14)}<span>转入后台，去执行记录查看</span></button>
          </div>
          <p class="exe-progress__hint" data-exe-progress-hint>${icon('info', 12)} 关闭弹层不会中断执行；可稍后在「执行记录」中查看结果。</p>
        </div>`;
        body.querySelector('[data-exe-background]')?.addEventListener('click', () => {
          stopPoll();
          toast('执行在后台继续；完成后可在「执行记录」查看结果', { type: 'info', duration: 3200 });
          safeClose('background');
          if (ctx?.go) ctx.go('account', null, { tab: 'executions' });
        });
      }

      function poll(executionId) {
        if (!alive) return;
        const started = Date.now();
        const tick = async () => {
          if (!alive) return;
          try {
            const res = await api.getExecution(executionId);
            const ex = res?.execution || res;
            const status = String(ex?.status || '').toLowerCase();
            if (status === 'done' || status === 'failed') {
              state.submitting = false;
              showResult(ex);
              await ctx?.refresh?.({ rerender: false }).catch(() => {});
              try { emitProjectChanged('execution'); } catch { /* ignore */ }
              onDone?.(ex);
              return;
            }
            const title = body.querySelector('[data-exe-progress-title]');
            const desc = body.querySelector('[data-exe-progress-desc]');
            if (title && status === 'running') title.textContent = '模型正在思考与生成…';
            if (desc && status === 'running') desc.textContent = `「${state.nm}」已开始执行；完成后会自动展示结果，可复制、下载或发布为成果。`;
            if (Date.now() - started > POLL_MAX) throw new Error('执行超时，请到「执行记录」查看最新状态');
            pollTimer = setTimeout(tick, POLL_MS);
          } catch (err) {
            if (!alive) return;
            const ex = { id: executionId, agent_key: agentKey, agent_name: state.nm, prompt_version: state.version, status: 'failed', error: err?.message || '轮询执行结果失败' };
            state.submitting = false;
            showResult(ex);
          }
        };
        pollTimer = setTimeout(tick, 650);
      }

      function showResult(ex) {
        // 结果详情：列表可能不含 output 全文；若缺少 output 再取一次
        const finish = (full) => {
          if (!alive) return;
          body.innerHTML = resultBlockHtml(full, { projectName: state.projectName, showHistoryLink: true });
          const again = document.createElement('div');
          again.className = 'exe-again';
          again.innerHTML = `<button type="button" class="btn btn--ghost btn--sm" data-exe-again>${icon('rotate', 14)}<span>再执行一次</span></button>`;
          body.querySelector('.exe-result__foot')?.after(again);
          again.querySelector('[data-exe-again]')?.addEventListener('click', () => {
            state.submitting = false;
            state.execution = null;
            renderForm();
          });
          cleanup = bindResultActions(body, {
            ctx, projectId: pid, execution: full,
            onPublished: () => { state.published = { showcase_id: full?.showcase_id || state.published?.showcase_id, visibility: 'public' }; },
            onDeleted: () => {},
            close: safeClose,
          });
          const out = body.querySelector('[data-exe-result]');
          out?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        };
        if (ex?.output != null) { finish(ex); return; }
        if (String(ex?.status || '').toLowerCase() === 'failed') { finish(ex); return; }
        (async () => {
          try {
            const res = await api.getExecution(ex.id);
            finish(res?.execution || res || ex);
          } catch {
            finish(ex);
          }
        })();
      }

      body.addEventListener('click', (ev) => {
        if (ev.target instanceof Element && ev.target.closest('[data-exe-close]')) safeClose(null);
      });
      // 关闭弹层（X / Esc / 遮罩）时停止轮询
      const observer = new MutationObserver(() => {
        if (!document.body.contains(body)) { stopPoll(); observer.disconnect(); }
      });
      observer.observe(document.body, { childList: true, subtree: true });
    },
  });
}

/* ------------------------------ 选择工序（顶栏「AI 执行」入口） ------------------------------ */

/**
 * 打开「选择要执行的工序」弹层；选择后继续打开 openExecuteModal。
 * @param {{ ctx?: object, projectId?: string|null, onDone?: Function|null }} opts
 */
export async function openExecutePicker({ ctx = null, projectId = null, onDone = null } = {}) {
  const pid = projectId || store.currentId;
  if (!pid) { toast('还没有项目可执行，请先新建或切换项目', { type: 'info' }); return; }
  if (!auth.user) { loginWithNext(window.location.hash || '#/overview'); return; }

  await openModal({
    title: '用 AI 执行哪道工序？',
    kicker: 'RUN WITH AI · 选择工序',
    subtitle: '选一道工序，再决定用你的 Key、平台额度或演示模式执行；执行结果可保存为成果并发布到社区。',
    size: 'md',
    className: 'modal--execute-picker',
    body: `<div class="exe-picker"><div class="exe-loading">${spinner(22)}<span>正在读取工序清单…</span></div></div>`,
    actions: [{ label: '取消', value: null, variant: 'ghost' }],
    onMount: ({ body, close }) => {
      let alive = true;
      const wrap = body.querySelector('.exe-picker');
      window.setTimeout(() => { if (!alive) return; }, 0);
      (async () => {
        let detail = store.detail && store.currentId === pid ? store.detail : null;
        if (!detail) {
          try { detail = await api.getProject(pid); } catch (err) { detail = null; }
        }
        if (!alive || !wrap) return;
        if (!detail) {
          wrap.innerHTML = `<div class="exe-picker__empty">${icon('alert', 20)}<p>读取项目工序失败，请关闭后重试。</p></div>`;
          return;
        }
        const stages = detail.stages || [];
        const agents = stages.flatMap((s) => (s.agents || []).map((a) => ({ ...a, stage: s })));
        if (!agents.length) {
          wrap.innerHTML = `<div class="exe-picker__empty">${icon('file', 20)}<p>当前项目还没有可执行的工序。</p></div>`;
          return;
        }
        wrap.innerHTML = `<div class="exe-picker__hint">${icon('info', 13)}<span>点击任一道工序进入执行弹层；也可直接到「提示词流水线」或「项目画布」中执行。</span></div>
          <div class="exe-picker__list">
            ${stages.map((st) => {
              const list = (st.agents || []);
              if (!list.length) return '';
              return `<div class="exe-picker__stage">
                <div class="exe-picker__stage-head"><span class="exe-picker__verb">${esc(st.verb || '')}</span><b>${esc(st.label || '')}</b><small>${esc(st.english || '')}</small></div>
                ${list.map((a) => {
                  const glyph = a.glyph || '·';
                  const prompt = a.prompt || {};
                  const stKey = String(a.state || a.status || prompt.state || '');
                  const statusTxt = a.state_label || a.status_label || prompt.status_label || (prompt.generated ? '已生成' : '待生成');
                  return `<button type="button" class="exe-picker__item" data-exec-pick="${esc(a.key || a.id || '')}" data-agent-key="${esc(a.key || a.id || '')}" data-agent-name="${esc(a.name || '')}" data-agent-glyph="${esc(glyph)}">
                    <span class="seal seal--xs seal--ink" aria-hidden="true">${esc(glyph)}</span>
                    <span class="exe-picker__id">${esc(a.id || '')}</span>
                    <span class="exe-picker__name">${esc(a.name || '')}</span>
                    <span class="exe-picker__state ${prompt.generated ? 'is-ok' : ''}">${esc(statusTxt)}</span>
                    ${icon('chevron-right', 14)}
                  </button>`;
                }).join('')}
              </div>`;
            }).join('')}
          </div>`;
      })();
      body.addEventListener('click', (ev) => {
        const btn = ev.target instanceof Element ? ev.target.closest('[data-exec-pick]') : null;
        if (!btn) return;
        ev.preventDefault();
        const agentKey = btn.dataset.agentKey || btn.dataset.execPick || '';
        const agentName = btn.dataset.agentName || '';
        const agentGlyph = btn.dataset.agentGlyph || '';
        if (!agentKey) return;
        alive = false;
        close(null);
        window.setTimeout(() => {
          openExecuteModal({ ctx, projectId: pid, agentKey, agentName, agentGlyph, onDone });
        }, 80);
      });
      const observer = new MutationObserver(() => {
        if (!document.body.contains(body)) { alive = false; observer.disconnect(); }
      });
      observer.observe(document.body, { childList: true, subtree: true });
    },
  });
}

