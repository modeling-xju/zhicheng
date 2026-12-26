/**
 * v3ui.js — V3 共享小组件：头像、角色/可见性徽章、登录引导、金额/积分格式化、文件读取等。
 */
import { esc, fmtRelative, fmtDateTime, toast } from './ui.js';
import { icon } from './icons.js';
import { getUser, isLoggedIn, saveNext } from './auth.js';

const AVATAR_COLORS = ['#2d6254', '#b5402a', '#9a7426', '#37556b', '#6b4e7a', '#2c6a5c', '#8a5a2b', '#4f6b3a'];

export function avatarColor(user) {
  if (user?.avatar_color) return user.avatar_color;
  const name = String(user?.name || user?.email || '客');
  let h = 0;
  for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) % 997;
  return AVATAR_COLORS[h % AVATAR_COLORS.length];
}

export function avatar(user, { size = 34, className = '', ring = false } = {}) {
  const name = String(user?.name || user?.email || '访客').trim();
  const initial = name.slice(0, 1) || '客';
  const color = avatarColor(user);
  return `<span class="v3-avatar ${ring ? 'v3-avatar--ring' : ''} ${className}" style="--av-color:${esc(color)};--av-size:${Number(size) || 34}px" title="${esc(name)}" aria-hidden="true"><b>${esc(initial)}</b></span>`;
}

export function userInline(user, { size = 24, meta = '' } = {}) {
  if (!user) return '';
  return `<span class="v3-user-inline">${avatar(user, { size })}<span class="v3-user-inline__text"><b>${esc(user.name || '未署名')}</b>${meta ? `<i>${esc(meta)}</i>` : ''}</span></span>`;
}

export function roleLabel(role) {
  return ({ owner: '所有者', editor: '编辑者', viewer: '只读成员', admin: '管理员', user: '成员' }[role] || role || '成员');
}

export function roleBadge(role) {
  const tone = role === 'owner' || role === 'admin' ? 'cinnabar' : role === 'editor' ? 'green' : role === 'viewer' ? 'muted' : 'muted';
  return `<span class="v3-badge v3-badge--${tone}">${esc(roleLabel(role))}</span>`;
}

export function visibilityMeta(visibility, isMine = false) {
  if (visibility === 'private') return { key: 'private', label: isMine ? '私有 · 仅自己可见' : '私有', icon: 'lock', tone: 'muted' };
  if (visibility === 'hidden') return { key: 'hidden', label: '已下架', icon: 'eye', tone: 'muted' };
  return { key: 'public', label: '公开分享', icon: 'globe', tone: 'green' };
}

export function visibilityBadge(visibility, isMine = false) {
  const v = visibilityMeta(visibility, isMine);
  return `<span class="v3-badge v3-badge--${v.tone}">${icon(v.icon, 11)}<span>${esc(v.label)}</span></span>`;
}

export function statusBadge(status) {
  const map = {
    active: { label: '正常', tone: 'green' },
    disabled: { label: '已禁用', tone: 'cinnabar' },
    pending: { label: '待认领', tone: 'gold' },
    claimed: { label: '已认领', tone: 'blue' },
    queued: { label: '排队中', tone: 'gold' },
    running: { label: '执行中', tone: 'blue' },
    done: { label: '已完成', tone: 'green' },
    failed: { label: '失败', tone: 'cinnabar' },
    expired: { label: '已过期', tone: 'muted' },
    paid: { label: '已支付', tone: 'green' },
    cancelled: { label: '已取消', tone: 'muted' },
    timeout: { label: '已超时', tone: 'muted' },
    published: { label: '已发布', tone: 'green' },
    hidden: { label: '已下架', tone: 'cinnabar' },
  };
  const m = map[status] || { label: status || '—', tone: 'muted' };
  return `<span class="v3-badge v3-badge--${m.tone}">${esc(m.label)}</span>`;
}

export function executionSourceLabel(source) {
  return ({ auto: '自动选择', byok: '我的模型 Key', platform: '平台 AI', demo: '演示引擎', bridge: '外部 AI · Bridge' }[source] || source || '—');
}

export function providerLabel(provider) {
  return ({ deepseek: 'DeepSeek', openai: 'OpenAI', moonshot: 'Moonshot', qwen: '通义千问', custom: '自定义', external: '外部 AI', demo: '演示引擎', platform: '平台 AI', byok: '我的 Key' }[provider] || provider || '—');
}

export function paymentLabel(method) {
  return ({ wechat: '微信支付', qq: 'QQ 钱包', alipay: '支付宝', bank: '银行卡' }[method] || method || '在线支付');
}

export function paymentIcon(method) {
  return ({ wechat: 'wechat', qq: 'qq', alipay: 'alipay', bank: 'bank' }[method] || 'credit-card');
}

export function fmtCredits(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

export function yuan(cents) {
  const v = Number(cents || 0);
  return `¥${(v / 100).toFixed(2)}`;
}

export function fmtYuanShort(cents) {
  const v = Number(cents || 0);
  return Number.isInteger(v / 100) ? `¥${v / 100}` : `¥${(v / 100).toFixed(2)}`;
}

export function clip(text, max = 90) {
  const s = String(text ?? '').replace(/\s+/g, ' ').trim();
  return s.length > max ? s.slice(0, max - 1) + '…' : s;
}

export function timeAgo(iso) {
  if (!iso) return '—';
  return fmtRelative(iso);
}

export function fullTime(iso) {
  if (!iso) return '—';
  try {
    return fmtDateTime(iso, { withYear: true });
  } catch {
    return String(iso);
  }
}

/** 未登录时跳到登录页，并记住回跳地址。 */
export function gotoLogin(nextHash = null) {
  const next = nextHash || (window.location.hash && window.location.hash.startsWith('#/') ? window.location.hash : '#/overview');
  saveNext(next);
  const target = `#/login?next=${encodeURIComponent(next)}`;
  if (window.location.hash === target) {
    window.dispatchEvent(new HashChangeEvent('hashchange'));
  } else {
    window.location.hash = target;
  }
}

/** 需要登录的写操作守卫：返回 true 表示已登录，可以直接继续。 */
export function ensureLoggedIn(message = '登录后才能继续这一步') {
  if (isLoggedIn()) return true;
  toast(message, { type: 'info', duration: 2800 });
  gotoLogin();
  return false;
}

/** 把当前路由写进 next，然后去登录。 */
export function loginWithNext(nextHash = null) {
  gotoLogin(nextHash);
}

export function parseTagString(raw) {
  const parts = String(raw || '')
    .split(/[,，、\s#]+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const tags = [];
  for (const p of parts) {
    const t = p.slice(0, 12);
    if (t && !tags.includes(t)) tags.push(t);
  }
  return tags.slice(0, 5);
}

export function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('读取文件失败，请重试'));
    reader.onload = () => {
      const s = String(reader.result || '');
      const idx = s.indexOf(',');
      resolve(idx >= 0 ? s.slice(idx + 1) : s);
    };
    reader.readAsDataURL(file);
  });
}

export function fileToText(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('读取文件失败，请重试'));
    reader.onload = () => resolve(String(reader.result || ''));
    reader.readAsText(file, 'utf-8');
  });
}

export function isSvgDataUrl(url) {
  return typeof url === 'string' && /^data:image\/svg\+xml[;,]/.test(url);
}

export function isImageMime(mime) {
  return /^image\/(png|jpe?g|webp|gif)$/i.test(String(mime || ''));
}

export function isSafeHttpUrl(url) {
  return /^https?:\/\//i.test(String(url || '').trim());
}

/** 选择安全的图片 src：仅允许 /api/community/assets/ 与 data:image/svg+xml（后端二维码）。 */
export function safeAssetSrc(url) {
  const u = String(url || '').trim();
  if (/^\/api\/community\/assets\/[\w-]+$/.test(u)) return u;
  if (/^data:image\/svg\+xml[;,]/.test(u)) return u;
  return '';
}

export function toneForSeed(seed) {
  const tones = ['green', 'cinnabar', 'gold', 'dai', 'blue'];
  const s = String(seed || 'seed');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 33 + s.charCodeAt(i)) % 9973;
  return tones[h % tones.length];
}

export function relativeTime(iso) {
  return timeAgo(iso);
}

export function currentHash() {
  return window.location.hash || '#/overview';
}

export function selfUser() {
  return getUser();
}

export function pageTitle(label) {
  document.title = `${label} · 智程提示词工坊`;
}
