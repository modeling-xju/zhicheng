/**
 * auth.js — V3 账号会话、CSRF 与权限小助手。
 * 会话以 HttpOnly Cookie 保存；这里只在内存里保存 user / csrf_token / ai 摘要。
 */
import { api, setCsrfToken, getCsrfToken } from './api.js';
import { lsGet, lsSet } from './store.js';

const LS_NEXT = 'zc.auth.next';

export const auth = {
  user: null,
  csrf: '',
  ai: null,
  config: null,
  authMeta: null,
  loaded: false,
  configured: false,
};

export function getUser() {
  return auth.user || null;
}
export function isLoggedIn() {
  return !!auth.user;
}
export function isAdmin() {
  return auth.user?.role === 'admin';
}
export function getAi() {
  return auth.ai || { mode: 'deterministic', platform_available: false, has_provider_key: false };
}
export function getConfig() {
  return auth.config || { sandbox: true, demo_accounts: [], oauth_providers: [], payment_methods: [], packages: [], features: {} };
}
export function getCsrf() {
  return auth.csrf || getCsrfToken() || '';
}

/** 项目级权限：详情顶层 role（兼容 project.role）。 */
export function projectRole(detail) {
  if (!detail) return null;
  return detail.role || detail.project?.role || detail.project?.project?.role || null;
}
export function canWriteProject(detail) {
  const role = projectRole(detail);
  if (isAdmin()) return true;
  return role === 'owner' || role === 'editor' || role === 'admin';
}
export function canManageProject(detail) {
  const role = projectRole(detail);
  if (isAdmin()) return true;
  return role === 'owner' || role === 'admin';
}
export function isViewer(detail) {
  return !isAdmin() && projectRole(detail) === 'viewer';
}

/** 把登录/注册/exchange 响应写入内存。 */
export function applySession(payload) {
  if (!payload) return null;
  const user = payload.user || payload.self || null;
  if (user) auth.user = user;
  const csrf = payload.csrf_token || payload.csrf || '';
  if (csrf) {
    auth.csrf = csrf;
    setCsrfToken(csrf);
  }
  if (payload.ai) auth.ai = payload.ai;
  auth.authMeta = payload.auth && typeof payload.auth === 'object' ? payload.auth : auth.authMeta;
  auth.loaded = true;
  try { window.dispatchEvent(new CustomEvent('zc:auth', { detail: { user: auth.user } })); } catch { /* ignore */ }
  return auth.user;
}

export function clearSession() {
  auth.user = null;
  auth.csrf = '';
  auth.ai = null;
  auth.loaded = true;
  setCsrfToken('');
  try { window.dispatchEvent(new CustomEvent('zc:auth', { detail: { user: null } })); } catch { /* ignore */ }
}

/** boot 时从公开 /api/meta 吸收 auth / self 信息（未登录时也 200）。 */
export function ingestMeta(rawMeta) {
  if (!rawMeta || typeof rawMeta !== 'object') return;
  const am = rawMeta.auth && typeof rawMeta.auth === 'object' ? rawMeta.auth : null;
  if (am) {
    auth.authMeta = am;
    if (am.csrf_token) {
      auth.csrf = am.csrf_token;
      setCsrfToken(am.csrf_token);
    }
  }
  if (Object.prototype.hasOwnProperty.call(rawMeta, 'self')) {
    if (rawMeta.self) {
      auth.user = rawMeta.self;
      auth.loaded = true;
    } else if (!auth.user) {
      auth.user = null;
    }
  }
}

export async function loadAuthConfig(force = false) {
  if (auth.configured && !force && auth.config) return auth.config;
  try {
    const cfg = await api.authConfig();
    auth.config = cfg || {};
    auth.configured = true;
    return auth.config;
  } catch (err) {
    if (!auth.config) auth.config = { sandbox: true, demo_accounts: [], oauth_providers: [], payment_methods: [], packages: [], features: {} };
    return auth.config;
  }
}

/** 以 /auth/me 为准刷新会话（401 时清空）。 */
export async function refreshSession() {
  try {
    const me = await api.me();
    applySession(me);
    return auth.user;
  } catch (err) {
    if (err?.status === 401) {
      clearSession();
      return null;
    }
    throw err;
  }
}

export async function loginPassword(account, password) {
  const res = await api.login({ account, password });
  return applySession(res);
}

export async function loginCode({ channel, target, code }) {
  const res = await api.codeLogin({ channel, target, code });
  return applySession(res);
}

export async function registerAccount({ name, email, phone, password, code, channel, target }) {
  const payload = { name, password, code };
  if (email) payload.email = email;
  if (phone) payload.phone = phone;
  if (channel) payload.channel = channel;
  if (target) payload.target = target;
  const res = await api.register(payload);
  return applySession(res);
}

export async function sendCode(payload) {
  return api.sendCode(payload);
}

export async function oauthStart(provider) {
  return api.oauthStart({ provider });
}
export async function oauthPoll(state) {
  return api.oauthPoll(state);
}
export async function oauthSandboxConfirm(state) {
  return api.oauthSandboxConfirm({ state });
}
export async function oauthExchange(state) {
  const res = await api.oauthExchange({ state });
  return applySession(res);
}

export async function logout() {
  try {
    await api.logout();
  } catch { /* 即使后端失败也清掉本地会话 */ }
  clearSession();
}

export function saveNext(hash) {
  const next = String(hash || '').trim();
  if (next && next.startsWith('#/') && !next.startsWith('#/login')) lsSet(LS_NEXT, next);
}
export function takeNext() {
  const next = lsGet(LS_NEXT) || '';
  try { localStorage.removeItem(LS_NEXT); } catch { /* ignore */ }
  return next.startsWith('#/') && !next.startsWith('#/login') ? next : '';
}
export function peekNext() {
  const next = lsGet(LS_NEXT) || '';
  return next.startsWith('#/') && !next.startsWith('#/login') ? next : '';
}
