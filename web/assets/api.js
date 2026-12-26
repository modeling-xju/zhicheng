/**
 * api.js — 后端 HTTP 契约封装（docs/API.md + docs/API-V2.md + docs/API-V3.md）。
 * 所有路径同源 /api；错误体统一为 { error: { code, message, details } }。
 * v3：同源 Cookie 会话 + X-ZC-CSRF 头 + 401 统一回调。
 */

const BASE = '/api';

export class ApiError extends Error {
  constructor(message, { code = 'ERROR', details = null, status = 0, payload = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.details = details;
    this.status = status;
    this.payload = payload;
  }
}

let csrfToken = '';
let hooks = { onUnauthorized: null, onForbidden: null };

export function setCsrfToken(token) {
  csrfToken = token ? String(token) : '';
}

export function getCsrfToken() {
  return csrfToken;
}

export function setAuthHooks(next = {}) {
  hooks = { ...hooks, ...next };
}

function isAbort(err) {
  return err && (err.name === 'AbortError' || err.code === 20);
}

function toastFromHooks() {
  try {
    hooks.onUnauthorized && hooks.onUnauthorized();
  } catch { /* ignore */ }
}

async function request(path, { method = 'GET', body, signal, auth = true, silent401 = false, raw = false } = {}) {
  const headers = { Accept: 'application/json' };
  const upper = String(method || 'GET').toUpperCase();
  if (csrfToken && !['GET', 'HEAD', 'OPTIONS'].includes(upper)) {
    headers['X-ZC-CSRF'] = csrfToken;
  }
  const init = { method: upper, headers, signal, cache: 'no-store', credentials: 'same-origin' };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  let res;
  try {
    res = await fetch(BASE + path, init);
  } catch (err) {
    if (isAbort(err)) throw err;
    throw new ApiError('无法连接工坊服务，请确认后端已启动（默认 127.0.0.1:8787）。', { code: 'NETWORK_ERROR' });
  }
  const ct = res.headers.get('content-type') || '';
  let payload = null;
  if (raw && res.ok) {
    return res;
  }
  if (ct.includes('application/json')) {
    try {
      payload = await res.json();
    } catch {
      payload = null;
    }
  } else {
    try {
      const text = await res.text();
      payload = text ? { message: text.slice(0, 300) } : null;
    } catch {
      payload = null;
    }
  }
  if (!res.ok) {
    const e = (payload && payload.error) || {};
    const msg = e.message || (payload && payload.message) || `请求失败（HTTP ${res.status}）`;
    const err = new ApiError(msg, { code: e.code || `HTTP_${res.status}`, details: e.details ?? null, status: res.status, payload });
    if (res.status === 401 && auth && !silent401) toastFromHooks();
    if (res.status === 403 && hooks.onForbidden) {
      try { hooks.onForbidden(err); } catch { /* ignore */ }
    }
    throw err;
  }
  return payload;
}

const enc = encodeURIComponent;

function qs(params = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && v !== undefined && v !== '') q.set(k, String(v));
  }
  const s = q.toString();
  return s ? `?${s}` : '';
}

export const api = {
  meta: () => request('/meta', { auth: false }),
  health: () => request('/health', { auth: false }),
  resetDemo: () => request('/demo/reset', { method: 'POST', body: {} }),

  /* --------------------------------- 认证 / 账号 --------------------------------- */
  authConfig: () => request('/auth/config', { auth: false }),
  me: () => request('/auth/me', { silent401: true }),
  sendCode: (payload) => request('/auth/send-code', { method: 'POST', body: payload, auth: false }),
  register: (payload) => request('/auth/register', { method: 'POST', body: payload, auth: false }),
  login: (payload) => request('/auth/login', { method: 'POST', body: payload, auth: false }),
  codeLogin: (payload) => request('/auth/code-login', { method: 'POST', body: payload, auth: false }),
  logout: () => request('/auth/logout', { method: 'POST', body: {} }),
  oauthStart: (payload) => request('/auth/oauth/start', { method: 'POST', body: payload, auth: false }),
  oauthPoll: (state) => request(`/auth/oauth/poll?state=${enc(state)}`, { auth: false }),
  oauthSandboxConfirm: (payload) => request('/auth/oauth/sandbox/confirm', { method: 'POST', body: payload, auth: false }),
  oauthExchange: (payload) => request('/auth/oauth/exchange', { method: 'POST', body: payload, auth: false }),
  updateMe: (payload) => request('/auth/me', { method: 'PATCH', body: payload }),

  /* --------------------------------- 项目 / V2 --------------------------------- */
  listProjects: () => request('/projects'),
  createProject: (data, settings, extra = null) => {
    const body = { data };
    if (settings) body.settings = settings;
    if (extra && extra.from_doc) body.from_doc = extra.from_doc;
    return request('/projects', { method: 'POST', body });
  },
  getProject: (id) => request(`/projects/${enc(id)}`),
  patchProject: (id, payload) => request(`/projects/${enc(id)}`, { method: 'PATCH', body: payload }),
  deleteProject: (id) => request(`/projects/${enc(id)}`, { method: 'DELETE' }),

  generateAgent: (id, key, payload = { use_ai: null }) =>
    request(`/projects/${enc(id)}/agents/${enc(key)}/generate`, { method: 'POST', body: payload }),
  generateAll: (id, payload = { use_ai: null }) =>
    request(`/projects/${enc(id)}/generate`, { method: 'POST', body: payload }),

  getPrompt: (id, key) => request(`/projects/${enc(id)}/prompts/${enc(key)}`),
  promptHistory: (id, key) => request(`/projects/${enc(id)}/prompts/${enc(key)}/history`),
  promptHistoryVersion: (id, key, version) => request(`/projects/${enc(id)}/prompts/${enc(key)}/history/${enc(version)}`),

  listChanges: (id) => request(`/projects/${enc(id)}/changes`),
  regenerateChange: (id, cid, payload = { use_ai: null }) =>
    request(`/projects/${enc(id)}/changes/${enc(cid)}/regenerate`, { method: 'POST', body: payload }),

  getFeedback: (id) => request(`/projects/${enc(id)}/feedback`),
  postFeedback: (id, payload) => request(`/projects/${enc(id)}/feedback`, { method: 'POST', body: payload }),
  applySuggestions: (id, payload) => request(`/projects/${enc(id)}/feedback/apply`, { method: 'POST', body: payload }),

  getDiagrams: (id) => request(`/projects/${enc(id)}/diagrams`),

  drawioUrl: (id, key) => `${BASE}/projects/${enc(id)}/diagrams/${enc(key)}/drawio`,
  exportUrl: (id) => `${BASE}/projects/${enc(id)}/export`,

  /* ------------------------------ v2：画布 / 运行 / 助手 ------------------------------ */
  getCanvas: (id) => request(`/projects/${enc(id)}/canvas`),
  recalculate: (id, payload = { use_ai: null, trigger: 'ui' }) =>
    request(`/projects/${enc(id)}/recalculate`, { method: 'POST', body: payload }),

  listRuns: (id, { limit = 50, kind = '' } = {}) => {
    return request(`/projects/${enc(id)}/runs${qs({ limit, kind })}`);
  },
  getRun: (runId) => request(`/runs/${enc(runId)}`),

  getAssistantSession: (projectId) => request(`/assistant/session${qs({ project_id: projectId })}`),
  resetAssistantSession: (projectId) => request(`/assistant/session${qs({ project_id: projectId })}`, { method: 'DELETE' }),
  sendAssistantMessage: (payload) => request('/assistant/messages', { method: 'POST', body: payload }),
  confirmAssistantAction: (actionId, payload = {}) =>
    request(`/assistant/actions/${enc(actionId)}/confirm`, { method: 'POST', body: payload }),

  /* ------------------------------ v3：成员 / 导入 ------------------------------ */
  getMembers: (projectId) => request(`/projects/${enc(projectId)}/members`),
  addMember: (projectId, payload) => request(`/projects/${enc(projectId)}/members`, { method: 'POST', body: payload }),
  updateMember: (projectId, userId, payload) => request(`/projects/${enc(projectId)}/members/${enc(userId)}`, { method: 'PATCH', body: payload }),
  removeMember: (projectId, userId) => request(`/projects/${enc(projectId)}/members/${enc(userId)}`, { method: 'DELETE' }),
  analyzeIntake: (payload) => request('/intake/analyze', { method: 'POST', body: payload }),

  /* ------------------------------ v3：社区 ------------------------------ */
  listShowcases: (params = {}) => request(`/community/showcases${qs(params)}`, { auth: false }),
  getShowcase: (id) => request(`/community/showcases/${enc(id)}`, { auth: false }),
  publishProject: (projectId, payload) => request(`/projects/${enc(projectId)}/publish`, { method: 'POST', body: payload }),
  updateShowcase: (id, payload) => request(`/community/showcases/${enc(id)}`, { method: 'PATCH', body: payload }),
  refreshShowcase: (id) => request(`/community/showcases/${enc(id)}/refresh`, { method: 'POST', body: {} }),
  deleteShowcase: (id) => request(`/community/showcases/${enc(id)}`, { method: 'DELETE' }),
  starShowcase: (id) => request(`/community/showcases/${enc(id)}/star`, { method: 'POST', body: {} }),
  unstarShowcase: (id) => request(`/community/showcases/${enc(id)}/star`, { method: 'DELETE' }),
  forkShowcase: (id) => request(`/community/showcases/${enc(id)}/fork`, { method: 'POST', body: {} }),
  addShowcaseArtifact: (id, payload) => request(`/community/showcases/${enc(id)}/artifacts`, { method: 'POST', body: payload }),
  deleteShowcaseArtifact: (id, artifactId) => request(`/community/showcases/${enc(id)}/artifacts/${enc(artifactId)}`, { method: 'DELETE' }),
  uploadShowcaseAsset: (id, payload) => request(`/community/showcases/${enc(id)}/assets`, { method: 'POST', body: payload }),

  /* ------------------------------ v3：钱包 / 密钥 / AI 设置 ------------------------------ */
  getWallet: () => request('/wallet'),
  createOrder: (payload) => request('/wallet/orders', { method: 'POST', body: payload }),
  getOrder: (orderId) => request(`/wallet/orders/${enc(orderId)}`),
  cancelOrder: (orderId) => request(`/wallet/orders/${enc(orderId)}/cancel`, { method: 'POST', body: {} }),
  sandboxConfirm: (payload) => request('/payments/sandbox/confirm', { method: 'POST', body: payload }),
  getTransactions: ({ limit = 30 } = {}) => request(`/wallet/transactions${qs({ limit })}`),

  getApiKeys: () => request('/account/api-keys'),
  createApiKey: (payload = {}) => request('/account/api-keys', { method: 'POST', body: payload }),
  revokeApiKey: (keyId) => request(`/account/api-keys/${enc(keyId)}`, { method: 'DELETE' }),

  getProviderKeys: () => request('/account/provider-keys'),
  createProviderKey: (payload) => request('/account/provider-keys', { method: 'POST', body: payload }),
  updateProviderKey: (pkId, payload) => request(`/account/provider-keys/${enc(pkId)}`, { method: 'PATCH', body: payload }),
  deleteProviderKey: (pkId) => request(`/account/provider-keys/${enc(pkId)}`, { method: 'DELETE' }),

  getAiSettings: () => request('/account/ai-settings'),
  updateAiSettings: (payload) => request('/account/ai-settings', { method: 'PATCH', body: payload }),

  /* ------------------------------ v3：AI 执行 / Bridge 任务 ------------------------------ */
  createExecution: (projectId, payload) => request(`/projects/${enc(projectId)}/executions`, { method: 'POST', body: payload }),
  listExecutions: (projectId, { agent_key = '', limit = 20 } = {}) => request(`/projects/${enc(projectId)}/executions${qs({ agent_key, limit })}`),
  getExecution: (executionId) => request(`/executions/${enc(executionId)}`),
  deleteExecution: (executionId) => request(`/executions/${enc(executionId)}`, { method: 'DELETE' }),

  listTasks: ({ status = '', project_id = '', limit = 50 } = {}) => request(`/ai/tasks${qs({ status, project_id, limit })}`),
  createTask: (payload) => request('/ai/tasks', { method: 'POST', body: payload }),
  getTask: (taskId) => request(`/ai/tasks/${enc(taskId)}`),
  claimTask: (taskId) => request(`/ai/tasks/${enc(taskId)}/claim`, { method: 'POST', body: {} }),
  submitTaskResult: (taskId, payload) => request(`/ai/tasks/${enc(taskId)}/result`, { method: 'POST', body: payload }),

  /* ------------------------------ v3：管理后台 ------------------------------ */
  adminOverview: () => request('/admin/overview'),
  adminUsers: ({ q = '' } = {}) => request(`/admin/users${qs({ q })}`),
  adminUpdateUser: (userId, payload) => request(`/admin/users/${enc(userId)}`, { method: 'PATCH', body: payload }),
  adminOrders: ({ status = '' } = {}) => request(`/admin/orders${qs({ status })}`),
  adminShowcases: ({ status = '', q = '' } = {}) => request(`/admin/showcases${qs({ status, q })}`),
  adminUpdateShowcase: (id, payload) => request(`/admin/showcases/${enc(id)}`, { method: 'PATCH', body: payload }),
};

export { request };
