/**
 * ui.js — 通用界面原语：提示、弹层、抽屉、复制、下载、按钮忙碌态、格式化。
 */
import { icon, STAR_PATH } from './icons.js';
import { escapeHtml } from './markdown.js';

export const esc = escapeHtml;
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
export { icon };

let overlayCount = 0;
const LOCK_CLASS = 'is-overlay-open';

function lockScroll() {
  overlayCount += 1;
  document.documentElement.classList.add(LOCK_CLASS);
}
function unlockScroll() {
  overlayCount = Math.max(0, overlayCount - 1);
  if (overlayCount === 0) document.documentElement.classList.remove(LOCK_CLASS);
}

function focusables(root) {
  return $$('a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])', root).filter(
    (el) => el.offsetParent !== null || el === document.activeElement
  );
}

function trapTab(layer, event) {
  if (event.key !== 'Tab') return;
  const list = focusables(layer);
  if (!list.length) {
    event.preventDefault();
    return;
  }
  const first = list[0];
  const last = list[list.length - 1];
  if (event.shiftKey && (document.activeElement === first || !layer.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !layer.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

/* ---------------------------------- Toast --------------------------------- */

export function toast(message, { type = 'info', title = '', duration = 3600 } = {}) {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const iconName = { success: 'check-circle', error: 'alert-circle', warning: 'alert', info: 'info' }[type] || 'info';
  const node = document.createElement('div');
  node.className = `toast toast--${type}`;
  node.setAttribute('role', type === 'error' ? 'alert' : 'status');
  node.innerHTML = `
    <span class="toast__icon">${icon(iconName, 18)}</span>
    <div class="toast__body">${title ? `<strong class="toast__title">${esc(title)}</strong>` : ''}<span class="toast__msg">${esc(message)}</span></div>
    <button type="button" class="toast__close" aria-label="关闭提示">${icon('close', 14)}</button>`;
  root.appendChild(node);
  while (root.children.length > 4) root.firstElementChild.remove();
  let timer = null;
  const dismiss = () => {
    if (!node.isConnected) return;
    clearTimeout(timer);
    node.classList.add('is-leaving');
    setTimeout(() => node.remove(), 220);
  };
  node.querySelector('.toast__close').addEventListener('click', dismiss);
  timer = setTimeout(dismiss, duration);
  node.addEventListener('mouseenter', () => clearTimeout(timer));
  node.addEventListener('mouseleave', () => {
    timer = setTimeout(dismiss, 1400);
  });
  return dismiss;
}

export function errorToast(err, fallback = '操作失败，请稍后重试') {
  const message = (err && err.message) || fallback;
  const code = err && err.code && err.code !== 'ERROR' ? `（${err.code}）` : '';
  toast(`${message}${code}`, { type: 'error', title: '未能完成', duration: 5200 });
}

/* ---------------------------------- Modal --------------------------------- */

/**
 * 打开居中弹层。actions: [{ label, value, variant, icon, autofocus, onClick({event, close}) }]
 * onClick 返回 false 保持弹层打开；返回其他值则以其作为结果关闭。
 */
export function openModal({ title = '', kicker = '', subtitle = '', body = '', actions = [], size = 'md', className = '', dismissible = true, onMount = null, initialFocus = null }) {
  return new Promise((resolve) => {
    const root = document.getElementById('overlay-root') || document.body;
    const layer = document.createElement('div');
    layer.className = 'modal-layer';
    const actionsHtml = actions.length
      ? `<footer class="modal__footer">${actions
          .map((a, i) => {
            const variant = a.variant || 'ghost';
            const cls = variant === 'primary' ? 'btn btn--primary' : variant === 'danger' ? 'btn btn--danger' : variant === 'quiet' ? 'btn btn--quiet' : 'btn btn--ghost';
            return `<button type="button" class="${cls}" data-action="${i}" ${a.autofocus ? 'data-autofocus' : ''}>${a.icon ? icon(a.icon, 16) : ''}<span>${esc(a.label)}</span></button>`;
          })
          .join('')}</footer>`
      : '';
    layer.innerHTML = `
      <div class="modal-backdrop" data-close="1"></div>
      <section class="modal modal--${size} ${className}" role="dialog" aria-modal="true" aria-label="${esc(title || '对话框')}" tabindex="-1">
        <header class="modal__head">
          <div class="modal__head-text">
            ${kicker ? `<span class="kicker">${esc(kicker)}</span>` : ''}
            <h2 class="modal__title">${esc(title)}</h2>
            ${subtitle ? `<p class="modal__subtitle">${esc(subtitle)}</p>` : ''}
          </div>
          ${dismissible ? `<button type="button" class="icon-btn modal__close" data-close="1" aria-label="关闭">${icon('close', 18)}</button>` : ''}
        </header>
        <div class="modal__body"></div>
        ${actionsHtml}
      </section>`;
    const bodyEl = layer.querySelector('.modal__body');
    if (body instanceof Node) bodyEl.appendChild(body);
    else bodyEl.innerHTML = body;
    root.appendChild(layer);
    lockScroll();
    const modal = layer.querySelector('.modal');
    const prevFocus = document.activeElement;
    let closed = false;

    const close = (value) => {
      if (closed) return;
      closed = true;
      document.removeEventListener('keydown', onKey, true);
      layer.classList.add('is-leaving');
      unlockScroll();
      setTimeout(() => {
        layer.remove();
        if (prevFocus && prevFocus.isConnected && typeof prevFocus.focus === 'function') {
          try {
            prevFocus.focus({ preventScroll: true });
          } catch {
            /* ignore */
          }
        }
        resolve(value);
      }, 160);
    };

    const onKey = (event) => {
      if (!layer.isConnected) return;
      if (event.key === 'Escape') {
        if (!dismissible) return;
        event.preventDefault();
        event.stopPropagation();
        close(null);
        return;
      }
      trapTab(layer, event);
    };
    document.addEventListener('keydown', onKey, true);

    layer.addEventListener('click', (event) => {
      const closer = event.target.closest('[data-close]');
      if (closer && dismissible && layer.contains(closer)) close(null);
      const btn = event.target.closest('[data-action]');
      if (btn && layer.contains(btn)) {
        const idx = Number(btn.dataset.action);
        const action = actions[idx];
        if (!action) return;
        if (btn.disabled) return;
        const run = async () => {
          if (typeof action.onClick === 'function') {
            try {
              const res = await action.onClick({ event, close, button: btn });
              if (res === false) return;
              close(res !== undefined ? res : action.value ?? null);
            } catch (err) {
              errorToast(err);
              return;
            }
            return;
          }
          close(action.value ?? null);
        };
        run();
      }
    });

    requestAnimationFrame(() => {
      layer.classList.add('is-open');
      if (onMount) {
        try {
          onMount({ layer, modal, body: bodyEl, close });
        } catch (err) {
          console.error(err);
        }
      }
      const target =
        (initialFocus && layer.querySelector(initialFocus)) ||
        layer.querySelector('[data-autofocus]') ||
        layer.querySelector('.modal__body input:not([type="hidden"]), .modal__body select, .modal__body textarea') ||
        layer.querySelector('.modal__footer .btn--primary') ||
        modal;
      if (target && typeof target.focus === 'function') {
        try {
          target.focus({ preventScroll: true });
        } catch {
          /* ignore */
        }
      }
    });
  });
}

/* ---------------------------------- Drawer -------------------------------- */

export function openDrawer({ title = '', kicker = '', subtitle = '', body = '', width = 'wide', className = '', onClose = null, headerExtra = '' }) {
  const root = document.getElementById('overlay-root') || document.body;
  const layer = document.createElement('div');
  layer.className = 'drawer-layer';
  layer.innerHTML = `
    <div class="drawer-backdrop" data-close="1"></div>
    <aside class="drawer drawer--${width} ${className}" role="dialog" aria-modal="true" aria-label="${esc(title || '详情')}" tabindex="-1">
      <header class="drawer__head">
        <div class="drawer__head-text">
          ${kicker ? `<span class="kicker">${esc(kicker)}</span>` : ''}
          <h2 class="drawer__title">${esc(title)}</h2>
          ${subtitle ? `<p class="drawer__subtitle">${esc(subtitle)}</p>` : ''}
        </div>
        <div class="drawer__tools">${headerExtra}<button type="button" class="icon-btn drawer__close" data-close="1" aria-label="关闭">${icon('close', 19)}</button></div>
      </header>
      <div class="drawer__body"></div>
    </aside>`;
  const bodyEl = layer.querySelector('.drawer__body');
  if (body instanceof Node) bodyEl.appendChild(body);
  else bodyEl.innerHTML = body;
  root.appendChild(layer);
  lockScroll();
  const drawer = layer.querySelector('.drawer');
  const prevFocus = document.activeElement;
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    document.removeEventListener('keydown', onKey, true);
    layer.classList.add('is-leaving');
    unlockScroll();
    setTimeout(() => {
      layer.remove();
      if (prevFocus && prevFocus.isConnected && typeof prevFocus.focus === 'function') {
        try {
          prevFocus.focus({ preventScroll: true });
        } catch {
          /* ignore */
        }
      }
      if (onClose) onClose();
    }, 180);
  };
  const onKey = (event) => {
    if (!layer.isConnected) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      close();
      return;
    }
    trapTab(layer, event);
  };
  document.addEventListener('keydown', onKey, true);
  layer.addEventListener('click', (event) => {
    const closer = event.target.closest('[data-close]');
    if (closer && layer.contains(closer)) close();
  });
  requestAnimationFrame(() => {
    layer.classList.add('is-open');
    const target = layer.querySelector('.drawer__close') || drawer;
    if (target) {
      try {
        target.focus({ preventScroll: true });
      } catch {
        /* ignore */
      }
    }
  });
  return { layer, el: drawer, body: bodyEl, close };
}

/* --------------------------------- Confirm -------------------------------- */

export async function confirmDialog({ title = '请确认', message = '', confirmLabel = '确认', cancelLabel = '取消', danger = false, kicker = '', iconName = '' }) {
  const result = await openModal({
    title,
    kicker,
    size: 'sm',
    body: `<div class="confirm-body">${iconName ? `<span class="confirm-body__icon ${danger ? 'is-danger' : ''}">${icon(iconName, 22)}</span>` : ''}<p>${esc(message)}</p></div>`,
    actions: [
      { label: cancelLabel, value: false, variant: 'ghost' },
      { label: confirmLabel, value: true, variant: danger ? 'danger' : 'primary', autofocus: true },
    ],
  });
  return result === true;
}

/* ---------------------------------- Copy ---------------------------------- */

export async function copyText(text) {
  const value = String(text ?? '');
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value);
      return true;
    }
  } catch {
    /* fall through */
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = value;
    ta.setAttribute('readonly', 'readonly');
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, value.length);
    const ok = document.execCommand('copy');
    ta.remove();
    return !!ok;
  } catch {
    return false;
  }
}

/** 复制失败时的兜底：弹出可全选复制的文本域。 */
export function openCopyFallback(text, { title = '手动复制', hint = '浏览器未允许自动写入剪贴板，请全选下方文本后按 Ctrl/Cmd + C 复制。' } = {}) {
  const body = document.createElement('div');
  body.className = 'copy-fallback';
  body.innerHTML = `<p class="copy-fallback__hint">${esc(hint)}</p><textarea class="copy-fallback__text" readonly spellcheck="false" aria-label="待复制文本"></textarea>`;
  const ta = body.querySelector('textarea');
  ta.value = String(text ?? '');
  return openModal({
    title,
    kicker: '手动复制',
    size: 'md',
    body,
    actions: [
      {
        label: '全选文本',
        icon: 'copy',
        onClick: ({ close }) => {
          ta.focus();
          ta.select();
          try {
            document.execCommand('copy');
          } catch {
            /* ignore */
          }
          close(true);
          return false;
        },
      },
      { label: '完成', variant: 'primary', value: true },
    ],
    onMount: () => {
      setTimeout(() => {
        ta.focus();
        ta.select();
      }, 60);
    },
  });
}

/** 复制文本；返回是否成功。失败时调用方决定是否弹兜底。 */
export async function copyWithFeedback(text, successMessage = '已复制到剪贴板') {
  const ok = await copyText(text);
  if (ok) {
    toast(successMessage, { type: 'success', title: '已复制', duration: 2400 });
    return true;
  }
  openCopyFallback(text);
  return false;
}

/** 复制成功后让按钮短暂显示「已复制 ✓」，约 1.6s 后恢复。 */
export function flashCopied(button, label = '已复制 ✓') {
  if (!button) return;
  if (button.dataset.flashTimer) clearTimeout(Number(button.dataset.flashTimer));
  if (!button.dataset.origHtml) button.dataset.origHtml = button.innerHTML;
  button.classList.add('is-copied');
  button.innerHTML = `<span class="btn__copied">${esc(label)}</span>`;
  button.dataset.flashTimer = String(setTimeout(() => {
    if (!button.isConnected) return;
    button.classList.remove('is-copied');
    if (button.dataset.origHtml) button.innerHTML = button.dataset.origHtml;
    delete button.dataset.flashTimer;
  }, 1600));
}

/** 复制并给按钮反馈：供各视图统一使用。 */
export async function copyWithButton(button, text, successMessage = '已复制到剪贴板') {
  const ok = await copyWithFeedback(text, successMessage);
  if (ok) flashCopied(button);
  return ok;
}

/* --------------------------------- Download ------------------------------- */

export function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename || 'download';
  a.rel = 'noopener';
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

function filenameFromDisposition(header) {
  if (!header) return null;
  const star = header.match(/filename\*=UTF-8''([^;]+)/i);
  if (star) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ''));
    } catch {
      /* ignore */
    }
  }
  const plain = header.match(/filename="?([^";]+)"?/i);
  if (plain) {
    try {
      return decodeURIComponent(plain[1].trim());
    } catch {
      return plain[1].trim();
    }
  }
  return null;
}

/** 从同源 API 下载文件（带业务错误解析与文件名解析）。 */
export async function downloadFromApi(url, fallbackName = 'download') {
  let res;
  try {
    res = await fetch(url, { cache: 'no-store' });
  } catch {
    throw new Error('无法连接本地服务，请确认后端已启动。');
  }
  if (!res.ok) {
    let msg = `下载失败（HTTP ${res.status}）`;
    try {
      const data = await res.json();
      if (data && data.error && data.error.message) msg = data.error.message;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  const filename = filenameFromDisposition(res.headers.get('content-disposition')) || fallbackName;
  const blob = await res.blob();
  downloadBlob(filename, blob);
  return { filename, size: blob.size };
}

/* ---------------------------------- Busy ---------------------------------- */

/** 让按钮进入忙碌态并执行任务；任务抛错时恢复并向上抛出。 */
export async function runBusy(button, task, { busyText = '' } = {}) {
  if (!button) return task();
  if (button.dataset.busy === '1') return undefined;
  button.dataset.busy = '1';
  const original = button.innerHTML;
  button.disabled = true;
  button.classList.add('is-busy');
  button.setAttribute('aria-busy', 'true');
  button.innerHTML = `<span class="btn__spinner" aria-hidden="true"></span>${busyText ? `<span>${esc(busyText)}</span>` : ''}`;
  try {
    return await task();
  } finally {
    button.disabled = false;
    button.classList.remove('is-busy');
    button.removeAttribute('aria-busy');
    delete button.dataset.busy;
    if (button.isConnected) button.innerHTML = original;
  }
}

/* --------------------------------- Format --------------------------------- */

export function fmtDateTime(iso, { withYear = false } = {}) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const pad = (n) => String(n).padStart(2, '0');
  const base = `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return withYear ? `${d.getFullYear()}-${base}` : base;
}

export function fmtFullDate(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}.${pad(d.getMonth() + 1)}.${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function fmtRelative(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  const diff = Date.now() - d.getTime();
  const min = Math.round(diff / 60000);
  if (min < 1) return '刚刚';
  if (min < 60) return `${min} 分钟前`;
  const hours = Math.round(min / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} 天前`;
  return fmtDateTime(iso, { withYear: true });
}

export function fmtNumber(value, { digits = 0 } = {}) {
  if (value === null || value === undefined || value === '' || Number.isNaN(Number(value))) return '—';
  return Number(value).toLocaleString('zh-CN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return '—';
  const s = Number(seconds);
  if (s < 60) return `${s.toFixed(s < 10 ? 1 : 0)} 秒`;
  const m = Math.floor(s / 60);
  const rest = Math.round(s % 60);
  return rest ? `${m} 分 ${rest} 秒` : `${m} 分`;
}

export function fmtPercent(value, { digits = 0 } = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '—';
  return `${Number(value).toFixed(digits)}%`;
}

/* -------------------------------- Components ------------------------------ */

export function stars(rating, { showValue = true, size = 14 } = {}) {
  const n = Math.max(0, Math.min(5, Number(rating) || 0));
  let html = '<span class="stars" aria-label="评分">';
  for (let i = 0; i < 5; i += 1) {
    html += starSvg(Math.max(0, Math.min(1, n - i)), size);
  }
  if (showValue) html += `<span class="stars__value">${Number.isFinite(n) ? n.toFixed(1) : '—'}</span>`;
  html += '</span>';
  return html;
}

export function starSvg(fraction, size = 14) {
  const pct = Math.round(Math.max(0, Math.min(1, fraction)) * 100);
  return `<svg class="star" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><defs><linearGradient id="sg-${pct}-${Math.random().toString(36).slice(2, 7)}"><stop offset="${pct}%" stop-color="currentColor"/><stop offset="${pct}%" stop-color="transparent"/></linearGradient></defs><path d="${STAR_PATH}" fill="currentColor" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" opacity=".22"/><path d="${STAR_PATH}" fill="currentColor" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round" style="clip-path:inset(0 ${100 - pct}% 0 0)"/></svg>`;
}

export function spinner(size = 16) {
  return `<span class="spinner" style="width:${size}px;height:${size}px" aria-hidden="true"></span>`;
}

export function pill(text, tone = '') {
  return `<span class="pill ${tone ? `pill--${tone}` : ''}">${esc(text)}</span>`;
}

export function loadingBlock(lines = 3, label = '正在读取…') {
  return `<div class="loading-block" role="status" aria-live="polite"><div class="loading-block__label">${spinner(15)}<span>${esc(label)}</span></div>${Array.from({ length: lines })
    .map((_, i) => `<span class="skeleton-line" style="width:${[92, 78, 86, 64, 72][i % 5]}%"></span>`)
    .join('')}</div>`;
}

export function emptyState({ iconName = 'file', title = '暂无内容', desc = '', action = '' } = {}) {
  return `<div class="empty-state"><span class="empty-state__icon">${icon(iconName, 26)}</span><h3 class="empty-state__title">${esc(title)}</h3>${desc ? `<p class="empty-state__desc">${esc(desc)}</p>` : ''}${action || ''}</div>`;
}

export function errorBlock(message = '加载失败', { retryLabel = '重新加载', retryAttr = 'data-retry', detail = '' } = {}) {
  return `<div class="error-block" role="alert"><span class="error-block__icon">${icon('alert-circle', 24)}</span><div class="error-block__text"><strong>读取未果</strong><p>${esc(message)}</p>${detail ? `<p class="error-block__detail">${esc(detail)}</p>` : ''}</div>${retryLabel ? `<button type="button" class="btn btn--ghost btn--sm" ${retryAttr}>${icon('refresh', 15)}<span>${esc(retryLabel)}</span></button>` : ''}</div>`;
}

export function scoreBar(value, max = 100, { tone = '' } = {}) {
  const v = Math.max(0, Math.min(max, Number(value) || 0));
  const pct = max ? (v / max) * 100 : 0;
  return `<span class="score-bar ${tone ? `score-bar--${tone}` : ''}" role="img" aria-label="${v} / ${max}"><span class="score-bar__fill" style="width:${pct.toFixed(1)}%"></span></span>`;
}

/** 简易防抖。 */
export function debounce(fn, wait = 200) {
  let t = null;
  return (...args) => {
    clearTimeout(t);
    t = setTimeout(() => fn(...args), wait);
  };
}
