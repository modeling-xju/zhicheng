/**
 * assistant.js — 工坊 Agent「小工」抽屉（v2）。
 * 职责：会话恢复/新建、消息发送、工具痕迹、动作卡（预览 + 确认/取消）、快捷回复、
 * 待确认红点、`#/assistant?action=<id>` 路由定位。所有写操作都必须经用户确认后才生效。
 * 与 app.js 解耦：路由/刷新/角标通过 initAssistant 注入的回调完成，数据变化通过事件广播。
 */
import { api } from './api.js';
import {
  store, assistantInfo, toolLabel, fieldLabel, optionLabel, feedbackTagLabel, feedbackOutcomeLabel, agentByKey,
} from './store.js';
import { icon, esc, toast, errorToast, fmtDateTime, spinner } from './ui.js';
import { renderMarkdown } from './markdown.js';
import { fmtDuration as fmtMs } from './view-utils.js';
import { emitProjectAndRuns } from './events.js';

const hooks = {
  getProjectId: () => store.currentId,
  onBadge: null,
  onClosed: null,
  onNavigate: null,
};

const A = {
  open: false,
  projectId: null,
  loaded: false,
  loading: false,
  error: null,
  session: null,
  sessionId: null,
  messages: [],
  actions: [],
  pendingCount: 0,
  sending: false,
  sendingContent: '',
  input: '',
  errorBanner: '',
  resetting: false,
  confirming: new Set(),
  focusActionId: null,
  lastFocus: null,
  built: false,
  els: {},
  bound: false,
  eventBound: false,
};

const STATUS_LABEL = { pending: '待确认', done: '已执行', cancelled: '已取消', failed: '失败' };
const RISK_TONE = { low: 'dai', medium: 'gold', high: 'cinnabar' };
const RISK_FALLBACK = { low: '低风险', medium: '中风险', high: '高风险' };

/* --------------------------------- 归一化 --------------------------------- */

function actionState(a) {
  if (!a) return 'pending';
  const raw = String(a.state || a.status || '').toLowerCase();
  if (['pending', 'awaiting', 'awaiting_confirmation', 'proposed', 'open'].includes(raw)) return 'pending';
  if (['done', 'applied', 'executed', 'confirmed', 'completed', 'success', 'resolved'].includes(raw)) return 'done';
  if (['cancelled', 'canceled', 'rejected', 'dismissed', 'skipped'].includes(raw)) return 'cancelled';
  if (['failed', 'error'].includes(raw)) return 'failed';
  if (a.result && !a.error) return 'done';
  if (a.error) return 'failed';
  return 'pending';
}

function normalizeMessage(m) {
  if (!m || typeof m !== 'object') return null;
  const role = m.role === 'user' ? 'user' : 'assistant';
  return {
    ...m,
    role,
    content: typeof m.content === 'string' ? m.content : (m.text != null ? String(m.text) : ''),
    meta: m.meta && typeof m.meta === 'object' ? m.meta : {},
  };
}

function collectEmbeddedActions(messages) {
  const out = [];
  for (const m of messages || []) {
    for (const src of [m.actions, m.meta?.actions]) {
      if (Array.isArray(src)) {
        for (const a of src) if (a && typeof a === 'object' && a.id) out.push(a);
      }
    }
  }
  return out;
}

function mergeActions(...lists) {
  const map = new Map();
  for (const list of lists) {
    for (const a of Array.isArray(list) ? list : []) {
      if (a && a.id) map.set(a.id, { ...(map.get(a.id) || {}), ...a });
    }
  }
  return Array.from(map.values());
}

function recomputePending() {
  A.pendingCount = A.actions.filter((a) => actionState(a) === 'pending').length;
  updateBadge();
}

function updateBadge() {
  try { hooks.onBadge?.(A.pendingCount || 0); } catch { /* ignore */ }
  const el = A.els.pending;
  if (el) {
    if (A.pendingCount > 0) {
      el.hidden = false;
      el.textContent = `待确认 ${A.pendingCount}`;
    } else {
      el.hidden = true;
    }
  }
}

function extractTools(m) {
  const raw = m?.meta?.tools ?? m?.meta?.tool_calls ?? m?.tool_calls ?? m?.tools ?? [];
  const list = [];
  const push = (t) => {
    if (!t) return;
    if (typeof t === 'string') { list.push({ name: t, label: toolLabel(t), summary: '', duration_ms: null, status: 'success' }); return; }
    if (typeof t !== 'object') return;
    const name = t.name || t.tool || t.tool_name || t.key || '';
    list.push({
      name,
      label: t.label || toolLabel(name) || name || '工具',
      summary: t.summary || t.detail || t.description || t.message || '',
      duration_ms: t.duration_ms ?? t.elapsed_ms ?? t.duration ?? null,
      status: t.status || t.state || 'success',
    });
  };
  for (const item of Array.isArray(raw) ? raw : (raw ? [raw] : [])) push(item);
  return list;
}

function mergeSessionPayload(res) {
  if (!res || typeof res !== 'object') return;
  if (res.session && typeof res.session === 'object') A.session = res.session;
  if (res.session_id) A.sessionId = res.session_id;
  if (A.session?.id) A.sessionId = A.session.id;
  if (A.session?.session_id) A.sessionId = A.session.session_id;

  if (Array.isArray(res.messages)) {
    A.messages = res.messages.map(normalizeMessage).filter(Boolean);
  } else {
    const add = [];
    if (res.user_message) add.push(res.user_message);
    if (res.assistant_message) add.push(res.assistant_message);
    if (res.message && res.message.role) add.push(res.message);
    for (const m of add) upsertMessage(normalizeMessage(m));
  }

  const actions = [];
  if (Array.isArray(res.actions)) actions.push(...res.actions);
  if (res.action && res.action.id) actions.push(res.action);
  actions.push(...collectEmbeddedActions(A.messages));
  A.actions = mergeActions(A.actions, actions);
  // 把消息里内嵌的 action 详情补进 actions 列表
  A.actions = mergeActions(A.actions, collectEmbeddedActions(A.messages));

  if (res.pending_count != null && !Number.isNaN(Number(res.pending_count))) {
    A.pendingCount = Number(res.pending_count);
  } else {
    recomputePending();
    return;
  }
  updateBadge();
}

function upsertMessage(m) {
  if (!m) return;
  if (m.id) {
    const idx = A.messages.findIndex((x) => x.id === m.id);
    if (idx >= 0) { A.messages[idx] = { ...A.messages[idx], ...m }; return; }
  }
  // 同内容去重（无 id 时）
  if (!m.id && A.messages.some((x) => x.role === m.role && x.content === m.content)) return;
  A.messages.push(m);
}

function resetConversation() {
  A.session = null;
  A.sessionId = null;
  A.messages = [];
  A.actions = [];
  A.pendingCount = 0;
  A.error = null;
  A.errorBanner = '';
  A.sending = false;
  A.sendingContent = '';
  A.confirming.clear();
  A.focusActionId = null;
  updateBadge();
}

/* --------------------------------- 会话加载 -------------------------------- */

async function fetchSession(pid) {
  try {
    return await api.getAssistantSession(pid);
  } catch (e) {
    if (e?.status === 404 || e?.code === 'SESSION_NOT_FOUND' || e?.code === 'NOT_FOUND') return null;
    throw e;
  }
}

async function loadSession({ force = false, keepOpen = false } = {}) {
  const pid = hooks.getProjectId?.() || null;
  if (!pid) {
    resetConversation();
    A.loaded = true;
    A.projectId = null;
    A.loading = false;
    A.error = null;
    renderAll();
    return;
  }
  if (!force && A.loaded && A.projectId === pid) return;
  A.loading = true;
  A.error = null;
  A.projectId = pid;
  renderAll();
  try {
    const data = await fetchSession(pid);
    resetConversation();
    A.projectId = pid;
    A.loaded = true;
    if (data && (data.session || (data.messages || []).length || (data.actions || []).length)) {
      A.session = data.session || null;
      A.sessionId = data.session?.id || data.session?.session_id || data.session_id || null;
      A.messages = (data.messages || []).map(normalizeMessage).filter(Boolean);
      A.actions = mergeActions(data.actions || [], collectEmbeddedActions(A.messages));
      A.pendingCount = data.pending_count != null ? Number(data.pending_count) : A.actions.filter((a) => actionState(a) === 'pending').length;
      updateBadge();
    }
    A.loading = false;
    renderAll();
  } catch (e) {
    A.loading = false;
    A.error = e?.message || '会话加载失败，请稍后重试';
    renderAll();
  }
  if (keepOpen) focusComposer();
}

/* --------------------------------- 发送消息 -------------------------------- */

function buildLocalUserMessage(content) {
  return {
    id: `local-user-${Date.now()}`,
    role: 'user',
    content,
    created_at: new Date().toISOString(),
    local: true,
  };
}

function responseIndicatesProjectChange(res) {
  if (!res || typeof res !== 'object') return false;
  if (res.run || res.run_id || res.project_changed || res.changed || res.change || res.generated) return true;
  const msgs = [res.assistant_message, res.message].filter(Boolean);
  for (const m of msgs) {
    const tools = extractTools(m);
    if (tools.some((t) => ['run_generation', 'generate_agent', 'generate_all', 'recalculate', 'apply_suggestions', 'propose_patch'].includes(t.name) && t.status !== 'failed')) {
      if (['run_generation', 'generate_agent', 'generate_all', 'recalculate', 'apply_suggestions'].includes(tools.find((t) => t.status !== 'failed').name)) return true;
    }
    if (m.action && actionState(m.action) === 'done') return true;
  }
  return false;
}

async function sendMessage(rawText) {
  const content = String(rawText ?? A.input ?? '').trim();
  if (!content || A.sending) return;
  if (content.length > 500) {
    toast('消息最多 500 字，请精简后再发送。', { type: 'warning' });
    return;
  }
  const pid = hooks.getProjectId?.() || null;
  if (!pid) {
    toast('请先选择或新建一个项目，再向小工提问。', { type: 'info', title: '还没有项目' });
    return;
  }
  if (A.loading) {
    toast('会话还在加载，请稍候再发送。', { type: 'info' });
    return;
  }
  A.sending = true;
  A.sendingContent = content;
  A.input = '';
  A.errorBanner = '';
  syncComposer();
  renderBody({ scroll: 'bottom' });
  try {
    const payload = { project_id: pid, content };
    if (A.sessionId) payload.session_id = A.sessionId;
    let res;
    try {
      res = await api.sendAssistantMessage(payload);
    } catch (e) {
      if (e?.status === 404 && A.sessionId) {
        A.sessionId = null;
        res = await api.sendAssistantMessage({ project_id: pid, content });
      } else {
        throw e;
      }
    }
    A.sending = false;
    A.sendingContent = '';
    const beforeIds = new Set(A.messages.map((m) => m.id).filter(Boolean));
    mergeSessionPayload(res);
    // 服务端未返回完整消息流时的兜底
    const hasUser = A.messages.some((m) => m.role === 'user' && (m.content === content || (res?.user_message && m.id === res.user_message.id)));
    if (!hasUser) upsertMessage(buildLocalUserMessage(content));
    if (!res || (!res.assistant_message && !res.message && !Array.isArray(res.messages) && !res.reply)) {
      // 响应过于简略：重新拉一次会话
      try {
        const data = await fetchSession(pid);
        if (data) {
          A.session = data.session || A.session;
          A.sessionId = A.session?.id || A.session?.session_id || A.sessionId;
          A.messages = (data.messages || []).map(normalizeMessage).filter(Boolean);
          A.actions = mergeActions(data.actions || [], collectEmbeddedActions(A.messages));
          A.pendingCount = data.pending_count != null ? Number(data.pending_count) : A.actions.filter((a) => actionState(a) === 'pending').length;
          updateBadge();
        }
      } catch { /* 保留本地已合并内容 */ }
    }
    // 处理 assistant_message 中内嵌的 action（若顶层未给出）
    A.actions = mergeActions(A.actions, collectEmbeddedActions(A.messages));
    recomputePendingIfNeeded();
    if (responseIndicatesProjectChange(res)) emitProjectAndRuns('assistant');
    renderAll({ scroll: 'bottom' });
    if (A.focusActionId) setTimeout(() => scrollToAction(A.focusActionId), 120);
  } catch (e) {
    A.sending = false;
    A.sendingContent = '';
    A.input = content;
    if (e?.status === 404 && (e?.code === 'SESSION_NOT_FOUND' || e?.code === 'NOT_FOUND')) {
      A.sessionId = null;
      A.loaded = false;
    }
    syncComposer();
    errorToast(e, '消息发送失败，请稍后重试');
    toast(e?.message || '小工暂时没有回应，请稍后重试。', { type: 'error', title: '发送失败' });
    renderBody({ scroll: 'bottom' });
  }
}

function recomputePendingIfNeeded() {
  const derived = A.actions.filter((a) => actionState(a) === 'pending').length;
  if (A.pendingCount !== derived) {
    A.pendingCount = derived;
    updateBadge();
  }
}

/* --------------------------------- 动作确认 -------------------------------- */

function applyConfirmResponse(res, actionId, decision) {
  if (!res || typeof res !== 'object') {
    // 无响应体：本地乐观更新
    const cur = A.actions.find((a) => a.id === actionId);
    if (cur) {
      cur.state = decision === 'apply' ? 'done' : 'cancelled';
      recomputePending();
    }
    return;
  }
  if (res.session) A.session = res.session;
  if (res.session?.id) A.sessionId = res.session.id;
  if (res.session_id) A.sessionId = res.session_id;
  const list = [];
  if (Array.isArray(res.actions)) list.push(...res.actions);
  if (res.action && res.action.id) list.push(res.action);
  let merged = mergeActions(A.actions, list);
  if (!res.action && !Array.isArray(res.actions)) {
    // 响应未带动作状态：按 decision 做本地乐观更新，稍后以会话为准
    merged = merged.map((a) => {
      if (a.id !== actionId) return a;
      const next = { ...a };
      if (decision === 'apply') {
        next.state = res.error ? 'failed' : 'done';
        if (res.result !== undefined) next.result = res.result;
        if (res.error) next.error = res.error;
        if (res.run_id) next.run_id = res.run_id;
        if (res.change) next.result = { ...(typeof next.result === 'object' ? next.result : {}), change: res.change, change_id: res.change?.id };
      } else {
        next.state = 'cancelled';
      }
      return next;
    });
  }
  A.actions = merged;
  if (res.assistant_message) {
    upsertMessage(normalizeMessage(res.assistant_message));
    A.actions = mergeActions(A.actions, collectEmbeddedActions([res.assistant_message]));
  }
  if (Array.isArray(res.messages)) {
    A.messages = res.messages.map(normalizeMessage).filter(Boolean);
    A.actions = mergeActions(A.actions, collectEmbeddedActions(A.messages));
  }
  if (res.pending_count != null && !Number.isNaN(Number(res.pending_count))) A.pendingCount = Number(res.pending_count);
  else recomputePending();
  updateBadge();
}

async function decideAction(actionId, decision) {
  const action = A.actions.find((a) => a.id === actionId);
  if (!action || A.confirming.has(actionId)) return;
  if (actionState(action) !== 'pending') return;
  A.confirming.add(actionId);
  action._uiError = '';
  renderBody({ scroll: 'keep' });
  try {
    let res;
    try {
      res = await api.confirmAssistantAction(actionId, { decision, project_id: hooks.getProjectId?.() || undefined });
    } catch (e) {
      if (e?.status === 409 || e?.code === 'ACTION_DECIDED') {
        A.confirming.delete(actionId);
        toast('这个动作已经被处理过了，正在同步最新会话…', { type: 'info', title: '动作已处理' });
        await loadSession({ force: true });
        return;
      }
      if (e?.status === 404 || e?.code === 'ACTION_NOT_FOUND') {
        A.confirming.delete(actionId);
        toast('动作已失效或不存在，正在同步最新会话…', { type: 'info', title: '动作已失效' });
        await loadSession({ force: true });
        return;
      }
      throw e;
    }
    A.confirming.delete(actionId);
    applyConfirmResponse(res, actionId, decision);
    if (decision === 'apply') {
      emitProjectAndRuns('assistant');
      const current = A.actions.find((a) => a.id === actionId);
      const st = actionState(current);
      if (st === 'done') {
        toast('动作已执行，项目数据、运行记录与侧栏已刷新。', { type: 'success', title: '小工已完成', duration: 3400 });
      } else if (st === 'failed') {
        toast(current?.error || '动作执行失败，请查看动作卡中的说明。', { type: 'error', title: '执行失败', duration: 4200 });
      } else if (st === 'pending') {
        toast('动作已提交，请稍候查看结果。', { type: 'info' });
      }
    } else {
      toast('已取消该动作，项目数据未做任何改动。', { type: 'info' });
    }
    renderAll();
  } catch (e) {
    A.confirming.delete(actionId);
    const cur = A.actions.find((a) => a.id === actionId);
    if (cur) cur._uiError = e?.message || '执行失败，请稍后重试';
    if (e?.status === 409 || e?.code === 'ACTION_DECIDED') {
      toast('这个动作已经被处理过了，正在同步最新会话…', { type: 'info', title: '动作已处理' });
      await loadSession({ force: true });
      return;
    }
    errorToast(e, decision === 'apply' ? '动作执行失败' : '取消失败');
    renderBody({ scroll: 'keep' });
  }
}

async function newChat() {
  if (A.resetting) return;
  if (A.sending || A.confirming.size) {
    toast('小工还在处理上一条消息或动作，请稍候再开始新对话。', { type: 'info' });
    return;
  }
  const pid = hooks.getProjectId?.() || null;
  if (!pid) return;
  A.resetting = true;
  renderBody({ scroll: 'keep' });
  try {
    try {
      await api.resetAssistantSession(pid);
    } catch (e) {
      if (!(e?.status === 404 || e?.code === 'SESSION_NOT_FOUND' || e?.code === 'NOT_FOUND')) throw e;
    }
    resetConversation();
    A.projectId = pid;
    A.loaded = true;
    A.error = null;
    A.input = '';
    syncComposer();
    renderAll();
    focusComposer();
    toast('已开始新对话；旧会话已收起，项目数据不受影响。', { type: 'success', title: '新对话' });
  } catch (e) {
    errorToast(e, '新建对话失败');
    renderBody({ scroll: 'keep' });
  } finally {
    A.resetting = false;
    if (A.open) renderBody({ scroll: 'keep' });
  }
}

/* --------------------------------- 渲染：消息 ------------------------------- */

function actionLabelFor(tool) {
  const map = {
    propose_patch: '确认并保存档案',
    propose_generate_agent: '确认并生成提示词',
    propose_apply_suggestions: '确认并应用建议',
    propose_feedback: '确认并记录反馈',
  };
  return map[tool] || '确认执行';
}

function fmtVal(v) {
  if (v === null || v === undefined) return '（空）';
  if (typeof v === 'boolean') return v ? '是' : '否';
  if (Array.isArray(v)) return v.map((x) => (typeof x === 'object' ? JSON.stringify(x) : String(x))).join('、') || '（空）';
  if (typeof v === 'object') return JSON.stringify(v);
  return String(v);
}

function clampText(s, max = 260) {
  const t = String(s ?? '');
  return t.length > max ? `${t.slice(0, max)}…` : t;
}

function fieldDisplay(field, value) {
  if (value === null || value === undefined) return '（空）';
  try {
    if (field === 'project_type') return optionLabel('project_types', value);
    if (field === 'course_profile') return optionLabel('course_profiles', value);
    if (field === 'sensitivity_level') return optionLabel('sensitivity_levels', value);
    if (field === 'frontend_stack') return optionLabel('frontend_stacks', value);
    if (field === 'backend_stack') return optionLabel('backend_stacks', value);
    if (field === 'database') return optionLabel('databases', value);
    if (field === 'deployment') return optionLabel('deployments', value);
    if (field === 'diagram_tool') return optionLabel('diagram_tools', value);
  } catch { /* 回退原值 */ }
  return fmtVal(value);
}

function normalizeRows(raw, payload) {
  const rows = [];
  if (Array.isArray(raw)) {
    for (const r of raw) {
      if (!r) continue;
      if (typeof r === 'string') { rows.push({ label: '', before: undefined, after: r }); continue; }
      const field = r.field || r.key || r.name || '';
      rows.push({
        field,
        label: r.label || (field ? fieldLabel(field) : '') || r.title || '',
        before: r.before !== undefined ? r.before : r.old ?? r.from,
        after: r.after !== undefined ? r.after : r.new ?? r.value ?? r.to,
      });
    }
  }
  if (!rows.length && payload && typeof payload === 'object') {
    const patch = payload.data_patch || payload.patch || payload.fields || payload.data || null;
    const beforeMap = payload.before || payload.before_values || payload.old || null;
    if (patch && typeof patch === 'object' && !Array.isArray(patch)) {
      for (const [k, v] of Object.entries(patch)) {
        rows.push({
          field: k,
          label: fieldLabel(k),
          before: beforeMap && typeof beforeMap === 'object' ? beforeMap[k] : (store.detail?.project?.data?.[k]),
          after: v,
        });
      }
    }
  }
  return rows;
}

function renderDiffRows(rows) {
  return `<div class="asst-diff">
    <div class="asst-diff__head"><span>字段</span><span>修改前 → 修改后</span></div>
    ${rows.map((r) => {
      const label = r.label || (r.field ? fieldLabel(r.field) : '');
      const before = r.field ? fieldDisplay(r.field, r.before) : fmtVal(r.before);
      const after = r.field ? fieldDisplay(r.field, r.after) : fmtVal(r.after);
      return `<div class="asst-diff__row">
        <span class="asst-diff__label" title="${esc(label)}">${esc(label || '条目')}</span>
        <span class="asst-diff__vals">
          ${r.before !== undefined ? `<span class="asst-diff__before" title="${esc(before)}">${esc(clampText(before))}</span><span class="asst-diff__arrow" aria-hidden="true">${icon('arrow-right', 11)}</span>` : ''}
          <span class="asst-diff__after" title="${esc(after)}">${esc(clampText(after))}</span>
        </span>
      </div>`;
    }).join('')}
  </div>`;
}

function renderPreviewList(items) {
  if (!items?.length) return '';
  return `<ul class="asst-preview-list">${items.map((it) => `<li>${icon('check', 12)}<span>${esc(typeof it === 'string' ? it : (it.title || it.label || it.name || it.text || fmtVal(it)))}</span></li>`).join('')}</ul>`;
}

function renderActionPreview(a) {
  const payload = a.payload && typeof a.payload === 'object' ? a.payload : {};
  // 后端把预览放在 action.payload.preview（含可读 before/after）；顶层 a.preview 仅作兼容。
  // 用 preview 才能保留“修改前”的原值（执行后 store.detail 已是新值，不能拿来当 before）。
  const preview = a.preview ?? payload.preview ?? null;
  const tool = a.tool || '';
  const chunks = [];

  // 1) 后端给了成型的 rows / items
  if (preview && typeof preview === 'object' && !Array.isArray(preview)) {
    const rawRows = preview.rows || preview.changes || preview.fields || preview.diff || null;
    if (rawRows && (Array.isArray(rawRows) || typeof rawRows === 'object')) {
      const rows = normalizeRows(Array.isArray(rawRows) ? rawRows : Object.entries(rawRows).map(([field, after]) => ({ field, after })), payload);
      if (rows.length) chunks.push(renderDiffRows(rows));
    }
    if (Array.isArray(preview.items)) chunks.push(renderPreviewList(preview.items));
    if (Array.isArray(preview.lines)) chunks.push(`<ul class="asst-preview-list">${preview.lines.map((l) => `<li>${icon('info', 12)}<span>${esc(l)}</span></li>`).join('')}</ul>`);
    if (Array.isArray(preview.agents) && preview.agents.length) {
      chunks.push(`<div class="asst-preview-agents">${preview.agents.map((x) => {
        const key = typeof x === 'string' ? x : (x.key || x.agent_key);
        const ag = agentByKey(key || '');
        return `<span class="asst-agent-chip"><span class="asst-agent-chip__glyph">${esc(ag?.glyph || '·')}</span><b>${esc(ag?.id || x.id || '')}</b> ${esc(ag?.name || x.name || key || '')}</span>`;
      }).join('')}</div>`);
    }
    if (Array.isArray(preview.suggestions) && preview.suggestions.length) {
      chunks.push(`<div class="asst-preview-suggest">${preview.suggestions.map((s) => `<span class="asst-suggest-chip">${icon('spark', 11)} ${esc(typeof s === 'string' ? s : (s.title || s.label || s.id || ''))}</span>`).join('')}</div>`);
    }
    if (preview.summary && !chunks.length) chunks.push(`<p class="asst-action__preview-note">${icon('info', 12)} ${esc(preview.summary)}</p>`);
  } else if (typeof preview === 'string' && preview.trim()) {
    chunks.push(`<div class="asst-action__preview-prose prose">${renderMarkdown(preview)}</div>`);
  } else if (Array.isArray(preview) && preview.length) {
    const rows = normalizeRows(preview, payload);
    if (rows.length) chunks.push(renderDiffRows(rows));
  }

  // 2) 从 payload 推导（后端未带 preview 时）
  if (!chunks.length) {
    const rows = normalizeRows(null, payload);
    if (rows.length && (tool === 'propose_patch' || payload.data_patch || payload.patch || payload.fields)) {
      chunks.push(renderDiffRows(rows));
    }
  }
  if (!chunks.length && (tool === 'propose_generate_agent' || payload.agent_key)) {
    const keys = [payload.agent_key, ...(payload.agent_keys || [])].filter(Boolean);
    if (keys.length) {
      chunks.push(`<div class="asst-preview-agents">${keys.map((key) => {
        const ag = agentByKey(key);
        return `<span class="asst-agent-chip"><span class="asst-agent-chip__glyph">${esc(ag?.glyph || '·')}</span><b>${esc(ag?.id || '')}</b> ${esc(ag?.name || key)}</span>`;
      }).join('')}</div>`);
      chunks.push(`<p class="asst-action__preview-note">${icon('info', 12)} 确认后将生成新版本并写入运行记录；旧版本保留在版本历史中，可在流水线回看。</p>`);
    }
  }
  if (!chunks.length && (tool === 'propose_apply_suggestions' || (Array.isArray(payload.suggestion_ids) && payload.suggestion_ids.length))) {
    const ids = payload.suggestion_ids || [];
    const suggestions = store.detail?.feedback?.suggestions || [];
    const picked = suggestions.filter((s) => ids.includes(s.id));
    if (picked.length) {
      chunks.push(`<div class="asst-preview-suggest">${picked.map((s) => `<span class="asst-suggest-chip">${icon('spark', 11)} ${esc(s.title || s.id)}</span>`).join('')}</div>`);
    } else if (ids.length) {
      chunks.push(`<div class="asst-preview-suggest">${ids.map((id) => `<span class="asst-suggest-chip">${esc(id)}</span>`).join('')}</div>`);
    }
    chunks.push(`<p class="asst-action__preview-note">${icon('info', 12)} 确认后会把新偏好写入档案，并按 立 → 绘 → 造 → 守 → 炼 重生成全链路提示词。</p>`);
  }
  if (!chunks.length && (tool === 'propose_feedback' || payload.rating != null)) {
    const ag = agentByKey(payload.agent_key || '');
    const rows = [];
    if (payload.agent_key) rows.push({ label: '针对提示词', value: `${ag?.id || ''} ${ag?.name || payload.agent_key}` });
    if (payload.rating != null) rows.push({ label: '使用评分', value: `${payload.rating} / 5` });
    if (payload.outcome) rows.push({ label: '使用结果', value: feedbackOutcomeLabel(payload.outcome) });
    if (Array.isArray(payload.issue_tags) && payload.issue_tags.length) rows.push({ label: '问题标签', value: payload.issue_tags.map((t) => feedbackTagLabel(t)).join('、') });
    if (payload.comment) rows.push({ label: '评论', value: clampText(payload.comment, 200) });
    if (rows.length) chunks.push(`<dl class="asst-kv">${rows.map((r) => `<div><dt>${esc(r.label)}</dt><dd>${esc(r.value)}</dd></div>`).join('')}</dl>`);
  }

  // 3) 兜底：展示脱敏载荷
  if (!chunks.length && payload && Object.keys(payload).length) {
    const safe = { ...payload };
    delete safe.project_id;
    chunks.push(`<details class="asst-raw"><summary>${icon('code', 12)} 查看动作载荷</summary><pre>${esc(JSON.stringify(safe, null, 2))}</pre></details>`);
  }
  if (!chunks.length) return '';
  return `<div class="asst-action__preview">${chunks.join('')}</div>`;
}

function resultText(a) {
  const r = a.result;
  if (r === undefined || r === null) return a.state === 'done' ? '已完成。' : '';
  if (typeof r === 'string') return r;
  if (typeof r !== 'object') return String(r);
  const parts = [];
  if (r.summary) parts.push(String(r.summary));
  if (r.message) parts.push(String(r.message));
  if (r.changed_fields?.length) parts.push(`已更新 ${r.changed_fields.length} 个字段`);
  if (r.change?.id) parts.push(`变更 ${r.change.id}${r.change.status === 'resolved' ? ' 已闭环' : ' 已开出'}`);
  else if (r.change_id) parts.push(`变更 ${r.change_id}`);
  if (Array.isArray(r.generated) && r.generated.length) parts.push(`生成 ${r.generated.length} 条`);
  else if (r.generated_count != null) parts.push(`生成 ${r.generated_count} 条`);
  if (r.version != null) parts.push(`v${r.version}`);
  if (r.applied?.length) parts.push(`应用 ${r.applied.length} 条建议`);
  if (r.run_id && !r.change) parts.push(`运行 ${r.run_id}`);
  if (r.agent_key && !parts.length) parts.push(`${r.agent_key} 已处理`);
  if (r.nothing_to_do) parts.push('没有待办需要重算');
  if (r.error) parts.push(String(r.error));
  return parts.join(' · ') || (a.state === 'done' ? '已完成。' : '');
}

function actionLinks(a) {
  const r = a.result && typeof a.result === 'object' ? a.result : {};
  const changeId = r.change?.id || r.change_id || null;
  const links = [];
  if (changeId) links.push(`<button type="button" class="text-link" data-action="go-change" data-change-id="${esc(changeId)}">查看变更 ${esc(changeId)} ${icon('arrow-right', 12)}</button>`);
  if (r.agent_key || a.payload?.agent_key) {
    const key = r.agent_key || a.payload?.agent_key;
    links.push(`<button type="button" class="text-link" data-action="go-agent" data-agent-key="${esc(key)}">查看提示词 ${icon('arrow-right', 12)}</button>`);
  }
  return links.length ? `<div class="asst-action__links">${links.join('')}</div>` : '';
}

function renderActionCard(a) {
  const st = actionState(a);
  const risk = a.risk || 'low';
  const riskLabel = assistantInfo().risk_levels?.[risk] || RISK_FALLBACK[risk] || risk;
  const busy = A.confirming.has(a.id);
  const tool = a.tool || '';
  const toolText = a.tool_label || toolLabel(tool) || '动作';
  const title = a.title || toolText;
  const errorText = a._uiError || (st === 'failed' ? (a.error || a.result?.error || '动作执行失败，请重试或重新提问。') : '');
  const confirmLabel = actionLabelFor(tool);
  return `<div class="asst-action asst-action--${st}" id="asst-action-${esc(a.id)}" data-action-id="${esc(a.id)}" data-action-state="${st}" data-risk="${esc(risk)}">
    <div class="asst-action__head">
      <span class="asst-action__state"><i aria-hidden="true"></i>${esc(STATUS_LABEL[st] || st)}</span>
      <span class="pill pill--${RISK_TONE[risk] || 'muted'} pill--xs">${icon('shield', 11)} ${esc(riskLabel)}</span>
      <span class="asst-action__tool">${icon('wrench', 11)} ${esc(toolText)}</span>
      <span class="asst-action__id" title="动作 ID">${esc(a.id || '')}</span>
    </div>
    <h4 class="asst-action__title">${esc(title)}</h4>
    ${a.summary ? `<p class="asst-action__summary">${esc(a.summary)}</p>` : ''}
    ${renderActionPreview(a)}
    ${st === 'done' ? `<div class="asst-action__result">${icon('check-circle', 15)}<div class="asst-action__result-body"><b>已执行</b><span>${esc(resultText(a))}</span>${actionLinks(a)}</div></div>` : ''}
    ${st === 'cancelled' ? `<div class="asst-action__result asst-action__result--muted">${icon('info', 14)}<div class="asst-action__result-body"><b>已取消</b><span>未改动任何数据，也未产生运行记录。</span></div></div>` : ''}
    ${errorText ? `<div class="asst-action__error">${icon('alert', 14)}<div><b>${st === 'failed' ? '执行失败' : '没有成功'}</b><span>${esc(errorText)}</span></div></div>` : ''}
    ${st === 'pending' ? `<div class="asst-action__foot">
      <span class="asst-action__hint">${icon('info', 12)} 点确认后才会写入项目，并记录到运行账本。</span>
      <div class="asst-action__btns">
        <button type="button" class="btn btn--quiet btn--sm" data-action="assistant-cancel" data-action-id="${esc(a.id)}" ${busy ? 'disabled' : ''}>${icon('close', 13)}<span>取消</span></button>
        <button type="button" class="btn btn--primary btn--sm" data-action="assistant-confirm" data-action-id="${esc(a.id)}" ${busy ? 'disabled' : ''}>${busy ? spinner(13) : icon('check', 14)}<span>${busy ? '正在执行…' : confirmLabel}</span></button>
      </div>
    </div>` : ''}
  </div>`;
}

function renderTools(tools) {
  if (!tools.length) return '';
  const total = tools.reduce((n, t) => n + (t.duration_ms || 0), 0);
  return `<details class="asst-tools">
    <summary class="asst-tools__summary">${icon('wrench', 13)}<span>工具调用</span><b>${tools.length} 步</b>${total ? `<span class="asst-tools__total">${fmtMs(total)}</span>` : ''}${icon('chevron-down', 13)}</summary>
    <ul class="asst-tools__list">
      ${tools.map((t) => {
        const ok = t.status === 'success' || t.status === 'done' || !t.status;
        const bad = t.status === 'failed' || t.status === 'error';
        return `<li class="asst-tool ${bad ? 'asst-tool--bad' : ''}">
          <span class="asst-tool__icon">${icon(bad ? 'x-circle' : ok ? 'check-circle' : 'alert-circle', 13)}</span>
          <span class="asst-tool__main"><b>${esc(t.label || t.name)}</b>${t.summary ? `<span>${esc(t.summary)}</span>` : ''}</span>
          <span class="asst-tool__side">${t.duration_ms != null ? `<i>${fmtMs(t.duration_ms)}</i>` : ''}${t.status && !ok && !bad ? `<em>${esc(t.status)}</em>` : ''}</span>
        </li>`;
      }).join('')}
    </ul>
  </details>`;
}

function actionsForMessage(msg, actionMap, claimed) {
  const ids = [];
  for (const src of [msg.action_ids, msg.actions, msg.meta?.action_ids, msg.meta?.actions]) {
    if (Array.isArray(src)) {
      for (const x of src) {
        const id = typeof x === 'string' ? x : x?.id;
        if (id) ids.push(id);
      }
    }
  }
  for (const a of actionMap.values()) {
    const mid = a.message_id || a.assistant_message_id || a.source_message_id || a.msg_id;
    if (mid && (mid === msg.id || mid === msg.message_id)) ids.push(a.id);
  }
  const out = [];
  const seen = new Set();
  for (const id of ids) {
    const a = actionMap.get(id);
    if (a && !seen.has(id)) { seen.add(id); out.push(a); claimed.add(id); }
  }
  return out;
}

function normalizeQuickReplies(m) {
  const raw = m?.quick_replies || m?.meta?.quick_replies || [];
  return (Array.isArray(raw) ? raw : []).map((q) => {
    if (typeof q === 'string') return { label: q, text: q };
    if (q && typeof q === 'object') return { label: q.label || q.text || q.value || '', text: q.text || q.value || q.label || '' };
    return null;
  }).filter((q) => q && q.label && q.text);
}

function renderMessage(m, actionMap, claimed) {
  if (m.role === 'user') {
    const time = m.created_at ? fmtDateTime(m.created_at) : '';
    return `<div class="asst-msg asst-msg--user">
      <div class="asst-msg__main">
        <div class="asst-msg__meta"><span>你</span>${time ? `<span>${esc(time)}</span>` : ''}</div>
        <div class="asst-msg__bubble"><div class="asst-msg__text">${esc(m.content || '').replace(/\n/g, '<br>')}</div></div>
      </div>
    </div>`;
  }
  const acts = actionsForMessage(m, actionMap, claimed);
  const tools = extractTools(m);
  const quick = normalizeQuickReplies(m);
  const time = m.created_at ? fmtDateTime(m.created_at) : '';
  return `<div class="asst-msg asst-msg--assistant" data-msg-id="${esc(m.id || '')}">
    <div class="asst-msg__avatar" aria-hidden="true">工</div>
    <div class="asst-msg__main">
      <div class="asst-msg__meta"><span>小工</span>${time ? `<span>${esc(time)}</span>` : ''}</div>
      <div class="asst-msg__bubble"><div class="asst-msg__md prose">${renderMarkdown(m.content || '')}</div></div>
      ${tools.length ? renderTools(tools) : ''}
      ${acts.map((a) => renderActionCard(a)).join('')}
      ${quick.length ? `<div class="asst-quick" aria-label="快捷回复">${quick.map((q) => `<button type="button" class="asst-quick__chip" data-action="asst-quick" data-text="${esc(q.text)}">${icon('send', 11)}<span>${esc(q.label)}</span></button>`).join('')}</div>` : ''}
    </div>
  </div>`;
}

function renderWelcome() {
  const info = assistantInfo();
  const examples = info.examples || [];
  return `<div class="asst-welcome">
    <div class="asst-welcome__seal" aria-hidden="true">工</div>
    <span class="kicker kicker--cinnabar">ATELIER AGENT · 小工</span>
    <h3 class="asst-welcome__title">我是小工，工坊里的助手</h3>
    <p class="asst-welcome__desc">我知道这个项目的档案、提示词、EVM 与反馈。可以问我「现在卡在哪」「预算超没超」，也可以让我改档案、生成或重算某条提示词、采纳反馈建议。</p>
    <div class="asst-welcome__policy">${icon('shield', 14)}<span>任何写操作我都会先给出预览与风险等级；只有你点「确认」之后，才会真正修改项目并记录运行。</span></div>
    ${examples.length ? `<div class="asst-examples"><span class="context-label">试着这样问</span><div class="asst-examples__grid">${examples.map((ex) => `<button type="button" class="asst-example" data-action="asst-example" data-example="${esc(typeof ex === 'string' ? ex : ex.text || '')}">${icon('spark', 12)}<span>${esc(typeof ex === 'string' ? ex : ex.label || ex.text || '')}</span></button>`).join('')}</div></div>` : ''}
    <div class="asst-welcome__note">${icon('info', 12)} 示例问题点击后会填入输入框，按 Enter 发送；也可以直接用自己的话描述。</div>
  </div>`;
}

function renderTyping() {
  return `<div class="asst-msg asst-msg--assistant asst-msg--typing" aria-label="小工正在思考">
    <div class="asst-msg__avatar" aria-hidden="true">工</div>
    <div class="asst-msg__main">
      <div class="asst-msg__meta"><span>小工</span><span>正在翻档案…</span></div>
      <div class="asst-msg__bubble"><span class="asst-typing"><i></i><i></i><i></i></span></div>
    </div>
  </div>`;
}

/* --------------------------------- 渲染：整体 ------------------------------- */

function buildBodyHtml() {
  if (A.loading) {
    return `<div class="asst-state asst-state--loading">${spinner(22)}<p>正在唤醒小工，读取会话与项目上下文…</p></div>`;
  }
  if (A.error) {
    return `<div class="asst-state asst-state--error">
      <div class="asst-state__icon">${icon('alert', 22)}</div>
      <h3>小工暂时没有回应</h3>
      <p>${esc(A.error)}</p>
      <button type="button" class="btn btn--primary btn--sm" data-action="asst-retry">${icon('refresh', 14)}<span>重新加载会话</span></button>
    </div>`;
  }
  if (!hooks.getProjectId?.()) {
    return `<div class="asst-state">
      <div class="asst-state__icon">${icon('spark', 22)}</div>
      <h3>先选择一个项目</h3>
      <p>小工需要读取项目档案、提示词与反馈才能回答；请从侧栏切换项目，或新建一个项目后再来提问。</p>
      <button type="button" class="btn btn--primary btn--sm" data-action="new-project">${icon('plus', 14)}<span>新建项目</span></button>
    </div>`;
  }
  const actionMap = new Map(A.actions.map((a) => [a.id, a]));
  const claimed = new Set();
  const msgs = A.messages || [];
  if (!msgs.length && !A.sending && !A.actions.length) return renderWelcome();
  const parts = [];
  for (const m of msgs) parts.push(renderMessage(m, actionMap, claimed));
  const orphans = A.actions.filter((a) => !claimed.has(a.id));
  if (orphans.length) {
    parts.push(`<div class="asst-orphans"><span class="context-label">${icon('wrench', 12)} 待处理动作</span>${orphans.map((a) => renderActionCard(a)).join('')}</div>`);
  }
  if (A.sending) {
    if (A.sendingContent) {
      parts.push(`<div class="asst-msg asst-msg--user asst-msg--pending"><div class="asst-msg__main"><div class="asst-msg__meta"><span>你</span><span>发送中…</span></div><div class="asst-msg__bubble"><div class="asst-msg__text">${esc(A.sendingContent).replace(/\n/g, '<br>')}</div></div></div></div>`);
    }
    parts.push(renderTyping());
  }
  if (A.errorBanner) {
    parts.push(`<div class="asst-banner asst-banner--error">${icon('alert', 14)}<span>${esc(A.errorBanner)}</span></div>`);
  }
  return parts.join('');
}

function renderBody({ scroll = 'keep' } = {}) {
  const body = A.els.body;
  if (!body) return;
  const prevTop = body.scrollTop;
  const prevHeight = body.scrollHeight;
  body.innerHTML = buildBodyHtml();
  if (scroll === 'bottom' || (scroll === 'keep' && prevHeight - prevTop - body.clientHeight < 120)) {
    body.scrollTop = body.scrollHeight;
  } else if (scroll === 'keep') {
    body.scrollTop = Math.min(prevTop, Math.max(0, body.scrollHeight - body.clientHeight));
  }
  updateBadge();
}

function renderAll({ scroll = 'bottom' } = {}) {
  if (!A.built) return;
  const info = assistantInfo();
  if (A.els.engine) A.els.engine.textContent = info.mode_label || '本地规则引擎';
  if (A.els.notice) A.els.notice.textContent = info.notice || '所有写操作都需要你确认后才会执行。';
  renderBody({ scroll });
  // 发送/确认/取消/加载完成后同步输入框与发送键的可用状态
  syncComposer();
}

function syncComposer() {
  if (!A.built) return;
  const { input, send, count } = A.els;
  if (input) {
    if (input.value !== A.input) input.value = A.input;
    input.style.height = 'auto';
    input.style.height = `${Math.min(160, Math.max(46, input.scrollHeight))}px`;
    input.disabled = A.sending || A.resetting;
  }
  if (count) {
    const n = (A.input || '').length;
    count.textContent = `${n} / 500`;
    count.classList.toggle('is-near', n > 450);
  }
  if (send) {
    send.disabled = A.sending || A.resetting || !String(A.input || '').trim() || !hooks.getProjectId?.();
    send.classList.toggle('is-busy', A.sending);
  }
}

function focusComposer() {
  if (!A.open || !A.els.input) return;
  setTimeout(() => {
    try { A.els.input.focus({ preventScroll: true }); } catch { /* ignore */ }
  }, 40);
}

function scrollBodyToBottom() {
  const body = A.els.body;
  if (body) body.scrollTop = body.scrollHeight;
}

function scrollToAction(actionId) {
  if (!actionId || !A.els.layer) return;
  let el = null;
  try {
    el = A.els.layer.querySelector(`#asst-action-${CSS.escape(actionId)}`);
  } catch {
    el = A.els.layer.querySelector(`[data-action-id="${String(actionId).replace(/"/g, '')}"]`);
  }
  if (!el) return;
  try { el.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch { /* ignore */ }
  el.classList.add('is-focus');
  setTimeout(() => el.classList.remove('is-focus'), 2600);
}

/* --------------------------------- DOM 构建 -------------------------------- */

function ensureDrawer() {
  if (A.built) return;
  const host = document.getElementById('overlay-root') || document.body;
  const layer = document.createElement('div');
  layer.className = 'asst-layer';
  layer.hidden = true;
  layer.innerHTML = `<div class="asst-backdrop" data-asst-close aria-hidden="true"></div>
    <aside class="asst-drawer" role="dialog" aria-modal="true" aria-labelledby="asst-title" aria-describedby="asst-subtitle">
      <span class="asst-drawer__tape" aria-hidden="true"></span>
      <header class="asst-head">
        <div class="asst-head__brand">
          <span class="asst-seal" aria-hidden="true">工</span>
          <div class="asst-head__text">
            <div class="asst-head__titleline">
              <h2 class="asst-head__title" id="asst-title">工坊 Agent</h2>
              <span class="asst-head__name">小工</span>
              <span class="asst-head__pending" data-asst-pending hidden></span>
            </div>
            <p class="asst-head__sub" id="asst-subtitle"><span class="asst-head__engine" data-asst-engine>本地规则引擎</span><span class="asst-head__sep" aria-hidden="true">/</span><span>先预览、再确认，才会改动项目</span></p>
          </div>
        </div>
        <div class="asst-head__actions">
          <button type="button" class="btn btn--quiet btn--sm asst-head__new" data-action="asst-new" title="开始新对话">${icon('plus', 14)}<span>新对话</span></button>
          <button type="button" class="icon-btn asst-head__close" data-asst-close aria-label="关闭工坊 Agent">${icon('close', 18)}</button>
        </div>
      </header>
      <div class="asst-body" data-asst-body tabindex="-1"></div>
      <form class="asst-compose" data-asst-form novalidate autocomplete="off">
        <div class="asst-compose__box">
          <textarea class="asst-compose__input" data-asst-input rows="1" maxlength="500" placeholder="问进度、改档案、生成或重算某条提示词……" aria-label="给工坊 Agent 发消息"></textarea>
          <button type="submit" class="asst-send" data-asst-send aria-label="发送消息" title="发送（Enter）">${icon('send', 17)}</button>
        </div>
        <div class="asst-compose__foot">
          <span class="asst-compose__hint">${icon('info', 11)} Enter 发送 · Shift+Enter 换行</span>
          <span class="asst-compose__count" data-asst-count>0 / 500</span>
        </div>
        <p class="asst-compose__notice">${icon('shield', 12)}<span data-asst-notice>所有写操作都需要你确认后才会执行。</span></p>
      </form>
    </aside>`;
  host.appendChild(layer);
  A.els = {
    layer,
    drawer: layer.querySelector('.asst-drawer'),
    body: layer.querySelector('[data-asst-body]'),
    form: layer.querySelector('[data-asst-form]'),
    input: layer.querySelector('[data-asst-input]'),
    send: layer.querySelector('[data-asst-send]'),
    count: layer.querySelector('[data-asst-count]'),
    pending: layer.querySelector('[data-asst-pending]'),
    engine: layer.querySelector('[data-asst-engine]'),
    notice: layer.querySelector('[data-asst-notice]'),
  };
  A.built = true;
  bindLayerEvents();
  syncComposer();
}

function bindLayerEvents() {
  if (A.bound) return;
  A.bound = true;
  const { layer, form, input } = A.els;

  layer.addEventListener('click', (ev) => {
    const t = ev.target instanceof Element ? ev.target : null;
    if (!t) return;
    if (t.closest('[data-asst-close]')) {
      ev.preventDefault();
      closeAssistant();
      return;
    }
    const btn = t.closest('[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === 'asst-new') {
      ev.preventDefault();
      newChat();
    } else if (action === 'asst-example') {
      ev.preventDefault();
      A.input = btn.dataset.example || '';
      syncComposer();
      focusComposer();
      const el = A.els.input;
      try { el.setSelectionRange(el.value.length, el.value.length); } catch { /* ignore */ }
    } else if (action === 'asst-quick') {
      ev.preventDefault();
      if (!A.sending) sendMessage(btn.dataset.text || '');
    } else if (action === 'assistant-confirm') {
      ev.preventDefault();
      decideAction(btn.dataset.actionId || '', 'apply');
    } else if (action === 'assistant-cancel') {
      ev.preventDefault();
      decideAction(btn.dataset.actionId || '', 'cancel');
    } else if (action === 'asst-retry') {
      ev.preventDefault();
      loadSession({ force: true, keepOpen: true });
    }
    // 其余 go / go-agent / go-change / new-project 等由 app.js 全局处理
  });

  form.addEventListener('submit', (ev) => {
    ev.preventDefault();
    if (A.sending || A.resetting) return;
    sendMessage(A.input);
  });

  input.addEventListener('input', () => {
    A.input = input.value;
    input.style.height = 'auto';
    input.style.height = `${Math.min(160, Math.max(46, input.scrollHeight))}px`;
    const n = A.input.length;
    if (A.els.count) {
      A.els.count.textContent = `${n} / 500`;
      A.els.count.classList.toggle('is-near', n > 450);
    }
    if (A.els.send) A.els.send.disabled = A.sending || A.resetting || !A.input.trim() || !hooks.getProjectId?.();
  });

  input.addEventListener('keydown', (ev) => {
    if (ev.key === 'Enter' && !ev.shiftKey) {
      if (ev.isComposing || ev.keyCode === 229) return; // 中文输入法选词
      ev.preventDefault();
      if (A.sending || A.resetting) return;
      sendMessage(A.input);
    }
  });

  layer.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape') {
      // 若上层还有弹窗（例如确认框），让弹窗先处理
      if (document.querySelector('.modal-layer')) return;
      ev.preventDefault();
      closeAssistant();
      return;
    }
    if (ev.key === 'Tab') {
      const focusables = Array.from(layer.querySelectorAll('button:not([disabled]), textarea:not([disabled]), a[href], summary, [tabindex]:not([tabindex="-1"])'))
        .filter((el) => el.offsetParent !== null || el === document.activeElement);
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (ev.shiftKey && document.activeElement === first) {
        ev.preventDefault();
        last.focus();
      } else if (!ev.shiftKey && document.activeElement === last) {
        ev.preventDefault();
        first.focus();
      }
    }
  });

  // 点击遮罩关闭（仅桌面抽屉旁空白；移动端整屏）
  layer.querySelector('.asst-backdrop')?.addEventListener('click', () => closeAssistant());
}

/* --------------------------------- 打开 / 关闭 ------------------------------- */

function doOpenUi({ actionId = null } = {}) {
  ensureDrawer();
  A.open = true;
  A.lastFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  if (actionId) A.focusActionId = actionId;
  A.els.layer.hidden = false;
  document.body.classList.add('is-assistant-open');
  // 下一帧加 is-open 触发过渡
  requestAnimationFrame(() => {
    if (A.open) A.els.layer.classList.add('is-open');
    A.els.drawer?.focus?.({ preventScroll: true });
  });
  syncComposer();
  const pid = hooks.getProjectId?.() || null;
  if (!pid) {
    A.loaded = true;
    A.projectId = null;
    A.loading = false;
    A.error = null;
    renderAll({ scroll: 'keep' });
  } else if (A.loaded && A.projectId === pid) {
    renderAll({ scroll: A.focusActionId ? 'keep' : 'bottom' });
  } else {
    A.loaded = false;
    loadSession({ force: true, keepOpen: true });
  }
  if (A.focusActionId) {
    setTimeout(() => {
      if (A.open) scrollToAction(A.focusActionId);
    }, 420);
  }
}

/** 打开抽屉（顶部按钮 / 全局事件 / 路由）。 */
export function openAssistant({ actionId = null } = {}) {
  const pid = hooks.getProjectId?.() || null;
  if (A.open && A.projectId === pid && !actionId) {
    focusComposer();
    return;
  }
  // 切项目后旧会话作废
  if (A.projectId && pid && A.projectId !== pid) {
    resetConversation();
    A.loaded = false;
    A.projectId = null;
  }
  doOpenUi({ actionId });
  if (actionId) A.focusActionId = actionId;
  // 若动作卡已加载但不在当前筛选范围，滚动定位在 render 后执行
  if (actionId && A.loaded) setTimeout(() => { if (A.open) scrollToAction(actionId); }, 160);
}

/** 关闭抽屉；可指定是否通知 app 恢复 hash。 */
export function closeAssistant({ fromRoute = false, silent = false } = {}) {
  if (!A.open) return;
  A.open = false;
  A.focusActionId = null;
  if (A.els.layer) {
    A.els.layer.classList.remove('is-open');
    const layer = A.els.layer;
    setTimeout(() => { if (!A.open && layer) layer.hidden = true; }, 220);
  }
  document.body.classList.remove('is-assistant-open');
  const prev = A.lastFocus;
  A.lastFocus = null;
  if (!silent) {
    try { hooks.onClosed?.({ fromRoute }); } catch { /* ignore */ }
  }
  if (prev && prev.isConnected) {
    try { prev.focus({ preventScroll: true }); } catch { /* ignore */ }
  }
}

export function isAssistantOpen() {
  return A.open;
}

export function getAssistantPending() {
  return A.pendingCount || 0;
}

/** 项目切换 / 新建 / 删除 / 重置后由 app 调用：关闭抽屉、清空会话并刷新红点。 */
export function onProjectChanged({ close = true } = {}) {
  if (A.open && close) closeAssistant({ silent: true });
  resetConversation();
  A.loaded = false;
  A.projectId = null;
  A.loading = false;
  A.error = null;
  A.input = '';
  A.errorBanner = '';
  if (A.built) syncComposer();
  syncAssistantBadge();
}

/** 轻量同步待确认数量（启动、切项目、重置后），不打开抽屉、不覆盖进行中的会话。 */
export async function syncAssistantBadge() {
  const pid = hooks.getProjectId?.() || null;
  if (!pid) {
    A.pendingCount = 0;
    updateBadge();
    return;
  }
  try {
    const data = await fetchSession(pid);
    if (A.open && A.projectId === pid && A.loaded) return; // 会话进行中，不用异步结果覆盖
    const actions = Array.isArray(data?.actions) ? data.actions : collectEmbeddedActions(data?.messages || []);
    A.pendingCount = data?.pending_count != null ? Number(data.pending_count) : actions.filter((a) => actionState(a) === 'pending').length;
    if (!A.open) {
      A.projectId = pid;
      A.loaded = false;
    }
    updateBadge();
  } catch {
    /* 网络失败不显示红点 */
  }
}

/** 处理 `#/assistant` 路由：打开抽屉；`#/assistant?action=ID` 定位动作卡。 */
export function openAssistantFromRoute({ actionId = null } = {}) {
  doOpenUi({ actionId });
  if (actionId && A.loaded) setTimeout(() => { if (A.open) scrollToAction(actionId); }, 300);
}

/** app 初始化：注入回调并监听全局事件。 */
export function initAssistant(opts = {}) {
  Object.assign(hooks, opts);
  if (!A.eventBound) {
    A.eventBound = true;
    window.addEventListener('zc:open-assistant', (ev) => {
      openAssistant({ actionId: ev.detail?.actionId || null });
    });
    window.addEventListener('zc:assistant-project-changed', () => onProjectChanged());
  }
}

/** 暴露给测试/调试的只读快照。 */
export function assistantSnapshot() {
  return {
    open: A.open,
    loaded: A.loaded,
    loading: A.loading,
    projectId: A.projectId,
    sessionId: A.sessionId,
    messageCount: A.messages.length,
    actionCount: A.actions.length,
    pendingCount: A.pendingCount,
    sending: A.sending,
    error: A.error,
    focusActionId: A.focusActionId,
  };
}
