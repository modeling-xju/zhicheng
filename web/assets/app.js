/**
 * app.js — 智程提示词工坊前端入口：应用壳、哈希路由、项目切换、全局动作与视图编排。
 * 零构建 ES Modules；所有视图按 load → render → mount 生命周期挂载到 #view。
 */
import { api } from './api.js';
import {
  store, loadMeta, refreshData, selectProject, persistProjectId,
  routeToHash, parseHash, meta as getMeta,
} from './store.js';
import { icon, brandSeal, glyphSeal } from './icons.js';
import {
  esc, toast, errorToast, confirmDialog, downloadFromApi, runBusy, spinner,
} from './ui.js';
import { openNewProjectModal } from './newproject.js';
import { NAV_ORDER, SECONDARY_NAV, VIEW_META } from './constants.js';
import { stageStats, splitTitle, fmtRatio, healthMeta } from './view-utils.js';
import { EVENTS } from './events.js';
import {
  auth, isLoggedIn, isAdmin, ingestMeta, refreshSession, clearSession, logout as authLogout,
  saveNext, takeNext, peekNext, isViewer, canWriteProject, canManageProject, projectRole,
} from './auth.js';
import { avatar, currentHash as hashNow } from './v3ui.js';
import { openPublishModal } from './publish.js';
import { openMembersModal } from './members.js';
import { openExecuteModal, openExecutePicker } from './execute.js';
import {
  initAssistant, openAssistant, closeAssistant, isAssistantOpen, getAssistantPending,
  onProjectChanged as onAssistantProjectChanged, syncAssistantBadge, openAssistantFromRoute,
} from './assistant.js';
import * as overview from './views/overview.js';
import * as canvas from './views/canvas.js';
import * as pipeline from './views/pipeline.js';
import * as diagrams from './views/diagrams.js';
import * as evm from './views/evm.js';
import * as changes from './views/changes.js';
import * as feedback from './views/feedback.js';
import * as runs from './views/runs.js';
import * as profile from './views/profile.js';
import * as login from './views/login.js';
import * as community from './views/community.js';
import * as account from './views/account.js';
import * as admin from './views/admin.js';

const VIEWS = {
  overview, canvas, pipeline, diagrams, evm, changes, feedback, runs, profile,
  login, community, account, wallet: account, admin,
};
const APP_NAME = '智程提示词工坊';
const STAGE_VERBS = ['立', '绘', '造', '守', '炼'];
const PROJECT_VIEWS = new Set(['overview', 'canvas', 'pipeline', 'diagrams', 'evm', 'changes', 'feedback', 'runs', 'profile']);
/** 受保护路由：未登录访问时 → 跳登录并记录 next。社区列表/详情可匿名浏览。 */
function isProtectedRoute(route) {
  if (!route) return true;
  if (route.view === 'login') return false;
  if (route.view === 'community') return route.sub === 'mine';
  return true;
}
/** viewer 只读拦截：写操作 action（点击捕获阶段）。 */
const VIEWER_BLOCK_ACTIONS = new Set([
  'generate-one', 'generate-stage', 'generate-all', 'generate-a13',
  'recalc-todo', 'regen-change', 'apply-suggestions',
  'assistant-confirm', 'publish-project', 'execute-picker', 'execute-agent',
  'reset-demo',
]);
const VIEWER_BLOCK_PREFIX = ['generate-', 'recalc-', 'regen-', 'apply-', 'publish-', 'execute-'];
function isWriteAction(action) {
  if (!action) return false;
  if (VIEWER_BLOCK_ACTIONS.has(action)) return true;
  return VIEWER_BLOCK_PREFIX.some((p) => action.startsWith(p));
}

const ui = {
  booted: false,
  booting: false,
  sidebarOpen: false,
  projMenuOpen: false,
  userMenuOpen: false,
  assistantRoute: false,
  lastBaseRoute: null,
  lastRawHash: undefined,
  shellMode: null,
  readOnly: false,
};
let externalRefreshTimer = 0;
let pendingExternal = null;
let renderSeq = 0;
let currentCtx = null;
let viewCleanup = null;

/** 视图卸载清理：V3 的登录/社区/钱包等视图把事件绑在持久 #view 上，重渲染前必须解绑，避免监听器叠加（如重复弹窗）。 */
function runViewCleanup() {
  const fn = viewCleanup;
  viewCleanup = null;
  if (typeof fn === 'function') {
    try { fn(); } catch { /* ignore */ }
  }
}

/* --------------------------------- 工具 --------------------------------- */

const $ = (sel, root = document) => root.querySelector(sel);
const appEl = () => document.getElementById('app');
const shellEl = () => document.getElementById('shell');
const viewEl = () => document.getElementById('view');

function safeName(name) {
  return String(name || '未命名项目').replace(/[\\/:*?"<>|]/g, ' ').trim() || '未命名项目';
}

function projectLabel(detail) {
  const p = detail?.project;
  if (!p) return { code: '', main: '未命名项目', sub: '' };
  const parts = splitTitle(p.data?.name || '未命名项目');
  return { code: p.code || 'ZC', main: parts.main || p.data?.name || '未命名项目', sub: parts.sub || '' };
}

function aiInfo() {
  return store.detail?.ai || store.meta?.ai || { enabled: false, mode_label: '本地规则引擎', provider: 'deterministic', model: null };
}

function renderAiChip({ compact = false } = {}) {
  const ai = aiInfo();
  const label = ai.mode_label || (ai.enabled ? 'AI 增强' : '本地规则引擎');
  const title = ai.enabled
    ? `当前生成模式：${label}${ai.model ? `（${ai.model}）` : ''}；生成请求按此模式执行。`
    : `当前生成模式：${label}；未启用远程模型时全部由本地确定性规则生成。`;
  return `<span class="ai-chip ${ai.enabled ? 'ai-chip--ai' : ''} ${compact ? 'ai-chip--compact' : ''}" title="${esc(title)}">
    <span class="ai-chip__dot" aria-hidden="true"></span>
    <span class="ai-chip__label">${esc(label)}</span>
  </span>`;
}

/* --------------------------------- V3：账号 / 社区 / 只读 --------------------------------- */

function loginHash(next = '') {
  const n = String(next || '');
  return n ? `#/login?next=${encodeURIComponent(n)}` : '#/login';
}

function goLogin(next = '') {
  const target = loginHash(next);
  if (window.location.hash === target) return renderCurrent({ scrollTop: false });
  window.location.hash = target;
  return Promise.resolve();
}

function renderReadonlyBanner() {
  return `<div class="readonly-banner" role="status">
    ${icon('lock', 15)}
    <div class="readonly-banner__text"><b>只读视图 · viewer 身份</b><span>你可以浏览、复制与导出当前项目，但不能修改档案、生成提示词、发布、执行或管理成员。</span></div>
    <button type="button" class="btn btn--ghost btn--sm" data-action="open-members">${icon('users', 14)}<span>查看成员</span></button>
  </div>`;
}

function renderUserTrigger() {
  const u = auth.user;
  if (!u) return '';
  const role = u.role === 'admin' ? '管理员' : '';
  return `<div class="user-menu ${ui.userMenuOpen ? 'is-open' : ''}" data-user-menu>
    <button type="button" class="user-trigger" data-action="toggle-user-menu" aria-haspopup="menu" aria-expanded="${ui.userMenuOpen}" aria-controls="user-menu-pop">
      ${avatar(u, { size: 28 })}
      <span class="user-trigger__meta">
        <span class="user-trigger__name">${esc(u.name || u.email || '用户')}</span>
        <span class="user-trigger__sub">${esc(role || `积分 ${Number(u.credits || 0).toLocaleString('zh-CN')}`)}</span>
      </span>
      ${icon('chevron-down', 13)}
    </button>
    <div class="user-menu__pop" id="user-menu-pop" role="menu" aria-label="账号菜单" ${ui.userMenuOpen ? '' : 'hidden'}>
      <div class="user-menu__head">
        ${avatar(u, { size: 40 })}
        <div class="user-menu__who">
          <b>${esc(u.name || '用户')}</b>
          <span>${esc(u.email || u.phone || '')}</span>
          <div class="user-menu__chips">
            <span class="tag tag--soft">${icon('coin', 11)} 积分 ${Number(u.credits || 0).toLocaleString('zh-CN')}</span>
            ${u.role === 'admin' ? `<span class="tag tag--cinnabar">${icon('shield', 11)} 管理员</span>` : ''}
          </div>
        </div>
      </div>
      <div class="user-menu__list">
        <a class="user-menu__item" href="#/overview" role="menuitem">${icon('grid', 15)}<span>我的项目</span><small>${esc((store.projects || []).length)} 个</small></a>
        ${store.detail ? `<button type="button" class="user-menu__item" data-action="open-members" role="menuitem">${icon('users', 15)}<span>项目成员</span><small>邀请 / 角色</small></button>` : ''}
        <a class="user-menu__item" href="#/community/mine" role="menuitem">${icon('globe', 15)}<span>我的社区</span><small>分享 / Fork</small></a>
        <a class="user-menu__item" href="#/account" role="menuitem">${icon('wallet', 15)}<span>钱包与密钥</span><small>充值 / API Key</small></a>
        ${isAdmin() ? `<a class="user-menu__item" href="#/admin" role="menuitem">${icon('shield', 15)}<span>管理后台</span><small>运营</small></a>` : ''}
      </div>
      <div class="user-menu__sep" role="separator"></div>
      <button type="button" class="user-menu__item user-menu__item--danger" data-action="logout" role="menuitem">${icon('logout', 15)}<span>退出登录</span></button>
    </div>
  </div>`;
}

/** 侧栏底部：社区 / 钱包与密钥 / 管理后台（始终可见，避免长导航把次级入口挤出首屏）。 */
function renderSideLinks() {
  const route = store.route || { view: 'overview' };
  const items = SECONDARY_NAV.filter((k) => k !== 'admin' || isAdmin()).map((key) => {
    const m = VIEW_META[key] || {};
    if (!m.label) return null;
    const active = route.view === key;
    return { key, href: routeToHash(key), label: key === 'account' ? '钱包与密钥' : m.label, icon: m.icon || 'compass', active };
  }).filter(Boolean);
  const mineActive = route.view === 'community' && route.sub === 'mine';
  return `<div class="side-links" aria-label="社区与账户">
    ${items.map((it) => `<a class="side-link ${it.active ? 'is-active' : ''}" href="${esc(it.href)}" ${it.active ? 'aria-current="page"' : ''}>${icon(it.icon, 13)}<span>${esc(it.label)}</span></a>`).join('')}
    ${items.some((it) => it.key === 'community') ? `<a class="side-link side-link--sub ${mineActive ? 'is-active' : ''}" href="#/community/mine" title="我的分享与 Fork" ${mineActive ? 'aria-current="page"' : ''}>${icon('bookmark', 13)}<span>我的</span></a>` : ''}
  </div>`;
}

function renderPublicTopbar() {
  return `<div class="topbar__left">
      <a class="brand brand--topbar" href="#/community" aria-label="${APP_NAME} 社区">
        <span class="brand__seal" aria-hidden="true">${brandSeal ? brandSeal() : '智'}</span>
        <span class="brand__text"><span class="brand__name">${APP_NAME}</span><span class="brand__en">PROMPT ATELIER</span></span>
      </a>
      <nav class="public-nav" aria-label="公开导航">
        <a class="public-nav__item is-active" href="#/community">${icon('globe', 14)}<span>社区</span></a>
        <a class="public-nav__item" href="#/login?mode=register">${icon('spark', 14)}<span>加入工坊</span></a>
      </nav>
    </div>
    <div class="topbar__right">
      ${renderAiChip({ compact: true })}
      <a class="btn btn--ghost btn--sm" href="${esc(loginHash(hashNow()))}">${icon('lock', 14)}<span>登录</span></a>
      <a class="btn btn--primary btn--sm" href="${esc(loginHash(hashNow() || '#/overview'))}">${icon('spark', 14)}<span>进入工坊</span></a>
    </div>`;
}

async function handleLoginSuccess(next = '') {
  // 会话已由 login.js 写入 auth；刷新 meta/项目数据后整页重载，保证各模块状态干净
  let target = String(next || '') || takeNext() || '';
  if (!target || !target.startsWith('#/') || target.startsWith('#/login')) target = '#/overview';
  try { await refreshSession(); } catch { /* cookie 会话应可用；失败时 reload 后由 boot 兜底 */ }
  try {
    history.replaceState(null, '', target);
  } catch { /* ignore */ }
  toast('登录成功，正在进入工坊……', { type: 'success', duration: 1600 });
  window.location.reload();
}

async function handleLogout() {
  ui.userMenuOpen = false;
  try {
    await authLogout();
  } catch { /* 即使网络失败也清本地状态 */ }
  try {
    history.replaceState(null, '', '#/login');
  } catch { /* ignore */ }
  window.location.reload();
}

async function openPublishForCurrent() {
  const projectId = store.currentId;
  if (!projectId) {
    toast('还没有项目可发布，请先新建或切换项目', { type: 'info' });
    return;
  }
  try {
    await openPublishModal({
      ctx,
      projectId,
      onDone: async () => {
        try { await refresh({ rerender: false }); } catch { /* ignore */ }
        await renderCurrent({ scrollTop: false });
      },
    });
  } catch (err) {
    errorToast(err, '发布到社区失败');
  }
}

async function openMembersForCurrent() {
  const projectId = store.currentId;
  if (!projectId) {
    toast('还没有项目，请先新建项目', { type: 'info' });
    return;
  }
  try {
    await openMembersModal({
      ctx,
      projectId,
      onChanged: async () => {
        try { await refresh({ rerender: false }); } catch { /* ignore */ }
        renderSidebar();
        renderTopbar();
        await renderCurrent({ scrollTop: false });
      },
    });
  } catch (err) {
    errorToast(err, '成员管理失败');
  }
}

async function openExecuteForCurrent() {
  const projectId = store.currentId;
  if (!projectId) {
    toast('还没有项目可执行，请先新建项目', { type: 'info' });
    return;
  }
  try {
    await openExecutePicker({ ctx, projectId });
  } catch (err) {
    errorToast(err, '打开执行面板失败');
  }
}

async function openExecuteForAgent(el) {
  if (isViewer(store.detail) && store.currentId) {
    toast('当前项目为只读（viewer）身份，不能执行提示词', { type: 'error' });
    return;
  }
  try {
    await openExecuteModal({
      ctx,
      agentKey: el.dataset.agentKey || '',
      agentName: el.dataset.agentName || '',
      agentGlyph: el.dataset.agentGlyph || '',
      onDone: async () => {
        try { await refresh({ rerender: false }); } catch { /* ignore */ }
        await renderCurrent({ scrollTop: false });
      },
    });
  } catch (err) {
    errorToast(err, '打开执行面板失败');
  }
}

/* --------------------------------- 侧栏 --------------------------------- */

function renderLoading() {
  return `<div class="view view-loading" role="status" aria-live="polite">
    <div class="view-loading__inner">
      <span class="view-loading__seal" aria-hidden="true">智</span>
      <p class="view-loading__text">正在铺纸，请稍候……</p>
      <span class="view-loading__rule" aria-hidden="true"><i></i></span>
    </div>
  </div>`;
}

function renderError(err, title = '这一页没有铺开') {
  const msg = err?.message || '未知错误';
  return `<div class="view view-error">
    <div class="error-panel">
      <div class="error-panel__seal" aria-hidden="true">${icon('alert', 26)}</div>
      <span class="kicker kicker--cinnabar">CANNOT REACH THE ATELIER</span>
      <h2 class="error-panel__title">${esc(title)}</h2>
      <p class="error-panel__msg">${esc(msg)}</p>
      <div class="error-panel__hint">${icon('info', 14)}<span>本地服务可能尚未启动。请确认已运行 <code>python run.py</code>（默认 <code>http://127.0.0.1:8787</code>），然后重试；无需刷新页面。</span></div>
      <div class="error-panel__actions">
        <button type="button" class="btn btn--primary" data-action="retry-route">${icon('refresh', 15)}<span>重新铺纸</span></button>
        <button type="button" class="btn btn--ghost" data-action="retry-boot">${icon('reset', 15)}<span>重新连接服务</span></button>
      </div>
      <p class="error-panel__code">${esc(String(err?.code || 'NETWORK_ERROR'))}</p>
    </div>
  </div>`;
}

function renderBootError(err) {
  const msg = err?.message || '无法连接本地服务';
  return `<div class="boot-error">
    <div class="boot-error__sheet">
      <div class="boot-error__seal" aria-hidden="true">智</div>
      <span class="kicker kicker--cinnabar">${icon('alert', 13)} CANNOT REACH THE ATELIER</span>
      <h1 class="boot-error__title">纸还没铺开</h1>
      <p class="boot-error__msg">${esc(msg)}</p>
      <p class="boot-error__hint">请确认后端已启动：在项目目录运行 <code>python run.py</code>，默认监听 <code>http://127.0.0.1:8787</code>。启动后点击下方按钮重试，无需刷新页面。</p>
      <div class="boot-error__actions">
        <button type="button" class="btn btn--primary" data-action="retry-boot">${icon('refresh', 15)}<span>重新连接</span></button>
      </div>
      <div class="boot-error__trace">
        <span>排查线索</span>
        <ul>
          <li>终端里 <code>python run.py</code> 是否仍在运行、有无报错？</li>
          <li>地址应为 <code>http://127.0.0.1:8787</code>，而非直接打开 HTML 文件。</li>
          <li>若端口被占用，请先释放 8787 再启动。</li>
        </ul>
      </div>
      <p class="boot-error__code">${esc(String(err?.code || 'NETWORK_ERROR'))}</p>
    </div>
  </div>`;
}

function renderBootScreen() {
  return `<div class="boot" role="status" aria-live="polite">
    <div class="boot__seal" aria-hidden="true">智</div>
    <p class="boot__brand">${APP_NAME}</p>
    <p class="boot__sub">正在铺纸，请稍候……</p>
    <div class="boot__rule" aria-hidden="true"><i></i></div>
  </div>`;
}

function renderProjectSwitcher() {
  const projects = store.projects || [];
  const detail = store.detail;
  const cur = detail?.project;
  const curLabel = projectLabel(detail);
  const prog = detail?.progress || {};
  const openChange = detail?.changes?.open;
  const openCount = projects.filter((p) => (p.open_changes || 0) > 0).length;

  if (!projects.length) {
    return `<div class="proj-switch proj-switch--empty" data-proj-switch>
      <div class="proj-switch__empty">
        <span class="proj-switch__seal">${icon('book', 16)}</span>
        <div><b>尚无项目</b><small>从模板立一份档案，开始五阶段旅程</small></div>
      </div>
      <button type="button" class="btn btn--primary btn--sm btn--block" data-action="new-project">${icon('plus', 14)}<span>新建项目</span></button>
    </div>`;
  }

  return `<div class="proj-switch ${ui.projMenuOpen ? 'is-open' : ''}" data-proj-switch>
    <button type="button" class="proj-switch__btn" data-action="toggle-project-menu" aria-expanded="${ui.projMenuOpen}" aria-haspopup="true" aria-controls="proj-menu">
      <span class="proj-switch__seal" aria-hidden="true">${esc(curLabel.code.slice(-2) || '项')}</span>
      <span class="proj-switch__text">
        <span class="proj-switch__label">当前项目 <em>${esc(curLabel.code)}</em><span class="proj-switch__caret">${icon('expand', 12)}</span></span>
        <span class="proj-switch__name">${esc(curLabel.main)}</span>
        <span class="proj-switch__meta">${icon('spine', 12)} ${esc(prog.generated ?? 0)}/${esc(prog.total ?? 13)} 已落笔${openChange ? ` · <b class="proj-switch__alert">1 张变更单待处理</b>` : ''}</span>
      </span>
    </button>
    <div class="proj-menu" id="proj-menu" ${ui.projMenuOpen ? '' : 'hidden'} role="menu" aria-label="切换项目">
      <div class="proj-menu__head"><span>项目档案</span><span class="proj-menu__count">${esc(projects.length)} 份</span></div>
      <div class="proj-menu__list">
        ${projects.map((p) => {
          const label = projectLabel({ project: { data: { name: p.name }, code: p.code } });
          const active = p.id === store.currentId;
          const pg = p.progress || {};
          const oc = p.open_changes || 0;
          return `<button type="button" class="proj-menu__item ${active ? 'is-active' : ''}" data-action="switch-project" data-project-id="${esc(p.id)}" role="menuitemradio" aria-checked="${active}">
            <span class="proj-menu__code">${esc(p.code || 'ZC')}</span>
            <span class="proj-menu__body">
              <b>${esc(label.main)}</b>
              <small>${esc(pg.generated ?? 0)}/${esc(pg.total ?? 13)} 条提示词${oc ? ` · <i>${esc(oc)} 张待处理</i>` : ' · 已闭环'}</small>
            </span>
            <span class="proj-menu__mark" aria-hidden="true">${active ? icon('check', 14) : ''}</span>
          </button>`;
        }).join('')}
      </div>
      <div class="proj-menu__sep" role="separator"></div>
      <button type="button" class="proj-menu__item proj-menu__item--new" data-action="new-project" role="menuitem">${icon('plus', 15)}<span>从模板新建项目</span></button>
      <button type="button" class="proj-menu__item proj-menu__item--quiet" data-action="go" data-view="profile" role="menuitem">${icon('edit', 15)}<span>编辑当前项目档案</span></button>
      ${openCount ? `<p class="proj-menu__foot">${icon('branch', 12)} 共 ${esc(openCount)} 个项目存在待处理变更</p>` : ''}
    </div>
  </div>`;
}

function renderNav() {
  const route = store.route || { view: 'overview' };
  const prog = store.detail?.progress || {};
  const openChange = store.detail?.changes?.open;
  return `<nav class="nav" aria-label="视图导航">
    <div class="nav__head"><span>工作台</span><span class="nav__head-en">WORKSPACE</span></div>
    ${NAV_ORDER.map((key, i) => {
      const m = VIEW_META[key];
      const active = route.view === key;
      let badge = '';
      if (key === 'changes' && (store.detail?.changes?.count || 0) > 0) {
        badge = openChange
          ? `<span class="nav-item__badge nav-item__badge--alert" title="有变更单待处理">${icon('branch', 11)}<span>1</span></span>`
          : `<span class="nav-item__badge nav-item__badge--ok" title="变更均已闭环">${icon('check', 11)}</span>`;
      } else if (key === 'pipeline' && store.detail) {
        badge = `<span class="nav-item__frac" title="已生成提示词">${esc(prog.generated ?? 0)}/${esc(prog.total ?? 13)}</span>`;
      } else if (key === 'feedback' && (store.detail?.feedback?.count || 0) > 0) {
        badge = `<span class="nav-item__frac">${esc(store.detail.feedback.count)} 条</span>`;
      }
      return `<a class="nav-item ${active ? 'is-active' : ''}" href="${esc(routeToHash(key))}" data-nav="${esc(key)}" ${active ? 'aria-current="page"' : ''}>
        <span class="nav-item__no" aria-hidden="true">${String(i + 1).padStart(2, '0')}</span>
        <span class="nav-item__icon" aria-hidden="true">${icon(m.icon, 17)}</span>
        <span class="nav-item__text">
          <span class="nav-item__label">${esc(m.label)}</span>
          <span class="nav-item__en">${esc(m.en)}</span>
        </span>
        ${badge}
      </a>`;
    }).join('')}
  </nav>`;
}

function renderFlowMini() {
  const detail = store.detail;
  if (!detail?.stages?.length) return '';
  const stages = detail.stages;
  const prog = detail.progress || {};
  const cur = stages.find((s) => {
    const st = stageStats(s);
    return st.generated < st.total;
  }) || stages[stages.length - 1];
  return `<div class="flow-mini" aria-label="五阶段刻度">
    <div class="flow-mini__head">
      <span class="flow-mini__title">五阶段刻度</span>
      <span class="flow-mini__count"><b>${esc(prog.generated ?? 0)}</b> / ${esc(prog.total ?? 13)} 已落笔</span>
    </div>
    <div class="flow-mini__track">
      ${stages.map((st, i) => {
        const ss = stageStats(st);
        const done = ss.total > 0 && ss.generated >= ss.total;
        const isCur = cur && st.key === cur.key;
        const verb = st.verb || STAGE_VERBS[i] || '·';
        return `<button type="button" class="flow-mini__step ${done ? 'is-done' : ''} ${isCur ? 'is-current' : ''}" data-action="go-stage" data-stage-key="${esc(st.key)}" title="${esc(`阶段 ${st.no ?? i + 1} ${verb} · ${st.label || ''}：${ss.generated}/${ss.total} 已生成`)}" aria-label="进入阶段 ${esc(verb)} ${esc(st.label || '')}">
          <span class="flow-mini__verb">${esc(verb)}</span>
          <span class="flow-mini__bar" aria-hidden="true"><i style="width:${Math.max(0, Math.min(100, ss.percent))}%"></i></span>
          <span class="flow-mini__num">${esc(ss.generated)}/${esc(ss.total)}</span>
        </button>`;
      }).join('')}
    </div>
    <div class="flow-mini__legend"><span>立 · 绘 · 造 · 守 · 炼</span><span>${cur ? `当前：${esc(cur.verb || '')} ${esc(cur.label || '')}` : ''}</span></div>
  </div>`;
}

function renderSidebar() {
  const el = document.getElementById('sidebar');
  if (!el) return;
  const route = store.route || { view: 'overview' };
  const detail = store.detail;
  const label = projectLabel(detail);
  const prog = detail?.progress || {};
  const openChange = detail?.changes?.open;
  el.innerHTML = `<div class="sidebar__top">
      <a class="brand" href="${esc(routeToHash('overview'))}" aria-label="${APP_NAME} 首页">
        <span class="brand__seal" aria-hidden="true">${brandSeal ? brandSeal() : '智'}</span>
        <span class="brand__text">
          <span class="brand__name">${APP_NAME}</span>
          <span class="brand__en">ZHICHENG PROMPT ATELIER</span>
        </span>
      </a>
      <button type="button" class="icon-btn sidebar__close" data-action="close-sidebar" aria-label="关闭导航">${icon('close', 18)}</button>
    </div>
    <div class="sidebar__scroll">
      ${renderProjectSwitcher()}
      ${renderNav()}
      ${renderFlowMini()}
      <div class="sidebar__note">
        <span class="kicker kicker--cinnabar">FIELD NOTES</span>
        <p>先立档案，再沿五阶段落笔；改档案即开变更单，旧提示词不会被悄悄覆盖。</p>
        <div class="sidebar__note-links">
          <button type="button" class="text-link" data-action="go" data-view="profile">${icon('edit', 13)} 档案与偏好</button>
          <button type="button" class="text-link" data-action="go" data-view="changes">${icon('branch', 13)} 变更感知${openChange ? ` · 待处理 1` : ''}</button>
          <button type="button" class="text-link text-link--agent" data-action="open-assistant">${icon('spark', 13)} 工坊 Agent${getAssistantPending() ? ` · 待确认 ${getAssistantPending()}` : ''}</button>
        </div>
      </div>
    </div>
    <div class="sidebar__foot">
      ${renderSideLinks()}
      <div class="sidebar__ai">
        ${renderAiChip()}
        <span class="sidebar__ai-note">${icon('lock', 12)} 数据仅存本机</span>
      </div>
      <div class="sidebar__actions">
        <button type="button" class="side-action" data-action="new-project">${icon('plus', 15)}<span>新建项目</span></button>
        <button type="button" class="side-action" data-action="export-zip" ${store.currentId ? '' : 'disabled'}>${icon('download', 15)}<span>导出项目包</span></button>
        <button type="button" class="side-action side-action--quiet" data-action="reset-demo">${icon('reset', 15)}<span>重置演示数据</span></button>
      </div>
      <div class="sidebar__fine">
        <span>${esc(label.code || 'ZC')} · 档案 v${esc(detail?.project?.metadata_version ?? '—')}</span>
        <span>${esc(prog.generated ?? 0)}/${esc(prog.total ?? 13)} 已落笔</span>
      </div>
    </div>`;
  applyDrawerState();
}

function renderTopbar() {
  const el = document.getElementById('topbar');
  if (!el) return;
  if (!isLoggedIn()) {
    el.innerHTML = renderPublicTopbar();
    return;
  }
  const route = store.route || { view: 'overview' };
  const m = VIEW_META[route.view] || VIEW_META.overview;
  const detail = store.detail;
  const label = projectLabel(detail);
  const openChange = detail?.changes?.open;
  const pending = getAssistantPending();
  const pendingLabel = pending > 99 ? '99+' : String(pending);
  const inProject = PROJECT_VIEWS.has(route.view);
  const role = detail ? projectRole(detail) : null;
  const viewer = !!(detail && isViewer(detail));
  const canWrite = !!(detail && canWriteProject(detail));
  const canManage = !!(detail && canManageProject(detail));
  const published = !!detail?.published?.showcase_id || detail?.published?.published === true;
  const publishLabel = published ? '已发布' : '发布';
  const roleText = role === 'owner' ? 'owner' : role === 'editor' ? 'editor' : role === 'viewer' ? 'viewer' : role === 'admin' ? 'admin' : '';
  el.innerHTML = `<div class="topbar__left">
      <button type="button" class="icon-btn topbar__menu" data-action="open-sidebar" aria-label="打开导航" aria-controls="sidebar">${icon('menu', 19)}</button>
      <nav class="crumbs" aria-label="面包屑">
        <a class="crumbs__home" href="${esc(routeToHash('overview'))}">${icon('compass', 13)}<span>智程工坊</span></a>
        <span class="crumbs__sep" aria-hidden="true">/</span>
        <span class="crumbs__view">${esc(m.label)}</span>
        ${inProject && label.main ? `<span class="crumbs__sep" aria-hidden="true">/</span><span class="crumbs__proj" title="${esc(detail?.project?.data?.name || '')}"><b>${esc(label.code)}</b> ${esc(label.main)}${label.sub ? ` <i>· ${esc(label.sub)}</i>` : ''}</span>` : ''}
      </nav>
    </div>
    <div class="topbar__right">
      ${inProject && openChange ? `<button type="button" class="topbar__alert" data-action="go-change" data-change-id="${esc(openChange.id)}" title="进入变更单 ${esc(openChange.id)} 处理影响面">${icon('branch', 14)}<span class="topbar__alert-text">变更 ${esc(openChange.id)} 待处理</span></button>` : ''}
      ${renderAiChip({ compact: true })}
      ${inProject && detail ? `<div class="topbar__project-actions">
        ${canWrite ? `<button type="button" class="btn btn--ghost btn--sm topbar__publish ${published ? 'is-published' : ''}" data-action="publish-project" title="${published ? '管理社区分享与成果' : '发布到社区，分享提示词与项目成果'}">${icon(published ? 'globe' : 'upload', 14)}<span class="topbar__btn-text">${publishLabel}</span></button>` : ''}
        ${role && !canWrite ? `<span class="role-badge role-badge--${esc(role)}" title="你在本项目中的角色">${esc(role)}</span>` : ''}
        <button type="button" class="btn btn--ghost btn--sm topbar__members" data-action="open-members" title="项目成员与角色${roleText ? ` · 我的角色：${roleText}` : ''}">${icon('users', 14)}<span class="topbar__btn-text">成员</span>${role && canWrite ? `<span class="role-badge role-badge--${esc(role)}">${esc(role)}</span>` : ''}</button>
        ${canWrite ? `<button type="button" class="icon-btn topbar__exec" data-action="execute-picker" title="用 AI 执行某道工序（BYOK / 平台 / 演示）" aria-label="用 AI 执行工序">${icon('spark', 16)}</button>` : ''}
      </div>` : ''}
      <button type="button" class="topbar__agent ${pending ? 'has-pending' : ''}" data-action="open-assistant" aria-haspopup="dialog" aria-label="打开工坊 Agent${pending ? `（${pending} 个动作待确认）` : ''}" title="工坊 Agent · 小工：问进度、改档案、生成或重算（先预览，确认后执行）">
        <span class="topbar__agent-icon" aria-hidden="true">${icon('spark', 15)}</span>
        <span class="topbar__agent-text">工坊 Agent</span>
        <span class="topbar__agent-dot" id="agent-badge" ${pending ? '' : 'hidden'}>${pending ? pendingLabel : ''}</span>
      </button>
      <button type="button" class="btn btn--ghost btn--sm topbar__export" data-action="export-zip" ${store.currentId ? '' : 'disabled'} title="导出项目包（ZIP）">${icon('download', 15)}<span class="topbar__btn-text">导出</span></button>
      <button type="button" class="btn btn--primary btn--sm topbar__new" data-action="new-project" title="新建项目">${icon('plus', 15)}<span class="topbar__btn-text">新建项目</span></button>
      ${renderUserTrigger()}
      <button type="button" class="icon-btn topbar__scroll" data-action="scroll-top" aria-label="回到顶部">${icon('arrow-up', 17)}</button>
    </div>`;
}

function applyDrawerState() {
  const shell = shellEl();
  if (shell) shell.classList.toggle('is-sidebar-open', !!ui.sidebarOpen);
  document.body.classList.toggle('is-drawer-open', !!ui.sidebarOpen && window.innerWidth <= 1080);
}

function closeDrawer() {
  if (!ui.sidebarOpen) return;
  ui.sidebarOpen = false;
  applyDrawerState();
}

function openDrawer() {
  ui.sidebarOpen = true;
  ui.projMenuOpen = false;
  renderSidebar();
}

function toggleProjectMenu() {
  ui.projMenuOpen = !ui.projMenuOpen;
  renderSidebar();
  if (ui.projMenuOpen) {
    const first = document.querySelector('#proj-menu [data-action="switch-project"]');
    if (first) setTimeout(() => { try { first.focus({ preventScroll: true }); } catch { /* ignore */ } }, 30);
  }
}

function closeProjectMenu({ rerender = true } = {}) {
  if (!ui.projMenuOpen) return;
  ui.projMenuOpen = false;
  if (rerender) renderSidebar();
}

function footerHtml() {
  return `<footer class="site-footer" aria-label="页脚">
        <div class="site-footer__brand">
          <span class="site-footer__seal" aria-hidden="true">智</span>
          <span><b>${APP_NAME}</b><i>把项目流程，炼成提示词</i></span>
        </div>
        <div class="site-footer__mid">
          <span class="site-footer__stages">立 <i>·</i> 绘 <i>·</i> 造 <i>·</i> 守 <i>·</i> 炼</span>
          <span class="site-footer__tag">课程设计 × 软件工程 × 项目管理</span>
        </div>
        <div class="site-footer__right">
          <span>${icon('lock', 12)} 本地优先 · 数据仅存本机 SQLite</span>
          <span>${icon('shield', 12)} 生成前自动脱敏</span>
        </div>
      </footer>`;
}

function mountShell() {
  const app = appEl();
  if (!app) return;
  const logged = isLoggedIn();
  ui.shellMode = logged ? 'app' : 'public';
  if (logged) {
    app.innerHTML = `<div class="app-shell" id="shell">
    <aside class="sidebar" id="sidebar" aria-label="主导航"></aside>
    <button type="button" class="sidebar-scrim" data-action="close-sidebar" aria-label="关闭导航" tabindex="-1"></button>
    <div class="main-col">
      <header class="topbar" id="topbar"></header>
      <main class="view-root" id="view" tabindex="-1"></main>
      ${footerHtml()}
    </div>
  </div>`;
  } else {
    app.innerHTML = `<div class="app-shell app-shell--public" id="shell">
    <div class="main-col main-col--public">
      <header class="topbar topbar--public" id="topbar"></header>
      <main class="view-root" id="view" tabindex="-1"></main>
      ${footerHtml()}
    </div>
  </div>`;
  }
  renderSidebar();
  renderTopbar();
}

/** 全屏登录页（无侧栏/顶栏/页脚）。 */
function mountLoginShell() {
  const app = appEl();
  if (!app) return;
  ui.shellMode = 'login';
  ui.readOnly = false;
  app.innerHTML = `<div class="login-shell" id="shell"><main class="view-root login-root" id="view" tabindex="-1"></main></div>`;
}

/* --------------------------------- 路由与渲染 --------------------------------- */

const ctx = {
  get meta() { return getMeta(); },
  get route() { return store.route; },
  get readOnly() { return !!ui.readOnly; },
  go,
  goAgent,
  goChange,
  goStage,
  goLogin,
  refresh,
  rerender,
  openNewProject,
  openAssistant,
  exportZip,
  resetDemo,
  loginSuccess: handleLoginSuccess,
  openPublish: openPublishForCurrent,
  openMembers: openMembersForCurrent,
  openExecutePicker: openExecuteForCurrent,
  openExecuteForAgent,
};

function go(view, sub = null, query = null) {
  if (!VIEW_META[view]) view = 'overview';
  const target = routeToHash(view, sub || null, query);
  ui.projMenuOpen = false;
  closeDrawer();
  if (window.location.hash === target) {
    return renderCurrent({ scrollTop: false });
  }
  window.location.hash = target;
  return Promise.resolve();
}

/** 跳转流水线并选中指定 Agent（v2 统一使用 `#/pipeline?agent=key`，兼容旧的 `#/pipeline/key`）。 */
function goAgent(key) {
  if (key) return go('pipeline', null, { agent: key });
  return go('pipeline');
}

function goChange(id) {
  return go('changes', id || null);
}

function goStage(stageKey, { keepSub = false } = {}) {
  const inPipeline = store.route?.view === 'pipeline';
  const keepAgent = (inPipeline || keepSub) ? (store.route?.query?.agent || store.route?.sub || null) : null;
  const query = {};
  if (keepAgent) query.agent = keepAgent;
  if (stageKey) query.stage = stageKey;
  const clean = Object.keys(query).length ? query : null;
  return go('pipeline', null, clean);
}

/* --------------------------- 工坊 Agent 角标 / 路由回收 --------------------------- */

function updateAgentBadge(count = getAssistantPending()) {
  const dot = document.getElementById('agent-badge');
  if (!dot) return;
  const n = Number(count) || 0;
  dot.hidden = n <= 0;
  dot.textContent = n > 99 ? '99+' : String(n);
  const btn = dot.closest('.topbar__agent');
  if (btn) {
    btn.classList.toggle('has-pending', n > 0);
    btn.setAttribute('aria-label', n > 0 ? `打开工坊 Agent（${n} 个动作待确认）` : '打开工坊 Agent');
  }
}

function handleAssistantClosed() {
  // 如果抽屉是由 `#/assistant` 路由打开的，关闭时把地址还原为底层视图
  if (ui.assistantRoute) {
    ui.assistantRoute = false;
    const base = store.route || ui.lastBaseRoute || { view: 'overview', sub: null, query: {} };
    const target = routeToHash(base.view || 'overview', base.sub || null, base.query || null);
    try { history.replaceState(null, '', target); } catch { /* ignore */ }
  }
}

/* --------------------------- 跨视图刷新（事件） --------------------------- */

const CORE_REFRESH_VIEWS = ['overview', 'canvas', 'pipeline', 'runs'];

function handleExternalChange(ev) {
  const source = ev?.detail?.source || 'ui';
  pendingExternal = pendingExternal || { project: false, runs: false };
  if (ev.type === EVENTS.runs) pendingExternal.runs = true;
  else pendingExternal.project = true;
  clearTimeout(externalRefreshTimer);
  externalRefreshTimer = setTimeout(async () => {
    const flags = pendingExternal;
    pendingExternal = null;
    try {
      await refreshData();
    } catch { /* 保留旧数据 */ }
    renderSidebar();
    renderTopbar();
    syncAssistantBadge();
    const view = store.route?.view || 'overview';
    // 视图自己做过的刷新不重复触发；其余核心视图（画布/流水线/运行记录/工作台）跟随刷新
    if (CORE_REFRESH_VIEWS.includes(view) && view !== source) {
      await renderCurrent({ scrollTop: false });
    }
  }, 90);
}

async function refresh({ rerender: doRerender = true } = {}) {
  await refreshData();
  renderSidebar();
  renderTopbar();
  if (doRerender) return renderCurrent({ scrollTop: false });
  return undefined;
}

async function rerender() {
  return renderCurrent({ scrollTop: false });
}

function renderLoginPage(route) {
  const seq = ++renderSeq;
  ui.userMenuOpen = false;
  ui.projMenuOpen = false;
  ui.sidebarOpen = false;
  runViewCleanup();
  store.route = route;
  mountLoginShell();
  const root = viewEl();
  if (!root) return;
  root.innerHTML = renderLoading();
  document.title = `登录 · ${APP_NAME}`;
  (async () => {
    let data;
    try {
      data = await login.load(ctx);
    } catch (err) {
      if (seq !== renderSeq) return;
      root.innerHTML = renderError(err, '登录页暂时无法打开');
      return;
    }
    if (seq !== renderSeq) return;
    try {
      root.innerHTML = login.render(ctx, data);
    } catch (err) {
      console.error('[zhicheng] 登录页渲染失败', err);
      root.innerHTML = renderError(err, '登录页渲染出错');
      return;
    }
    try {
      const ret = login.mount?.(ctx, root, data);
      if (typeof ret === 'function') viewCleanup = ret;
    } catch (err) {
      console.error('[zhicheng] 登录页交互初始化失败', err);
      toast(`交互初始化遇到问题：${err?.message || '未知错误'}`, { type: 'error', duration: 4200 });
    }
    ui.lastRawHash = window.location.hash;
  })();
}

async function renderCurrent({ scrollTop = false } = {}) {
  const rawHash = window.location.hash || '#/overview';
  const rawRoute = parseHash(rawHash);
  const logged = isLoggedIn();

  // 登录页：未登录直接渲染；已登录则回到 next / 总览
  if (rawRoute.view === 'login') {
    if (!logged) return renderLoginPage(rawRoute);
    let target = rawRoute.query?.next ? String(rawRoute.query.next) : '';
    if (!target) target = takeNext() || peekNext() || '';
    if (!target || !target.startsWith('#/') || target.startsWith('#/login')) target = '#/overview';
    try { history.replaceState(null, '', target); } catch { /* ignore */ }
    ui.lastRawHash = target;
    return renderCurrent({ scrollTop: true });
  }

  // 未登录：受保护路由 → 记录 next 并跳登录；社区列表/详情 → 公开壳
  if (!logged) {
    if (isProtectedRoute(rawRoute)) {
      const next = rawHash && rawHash !== '#/' ? rawHash : '';
      saveNext(next);
      const target = loginHash(next);
      if (window.location.hash === target) return renderLoginPage(parseHash(target));
      window.location.hash = target;
      return;
    }
    if (ui.shellMode !== 'public') mountShell();
    return renderView(rawRoute, rawHash, { scrollTop, publicMode: true });
  }

  if (ui.shellMode !== 'app') mountShell();
  return renderView(rawRoute, rawHash, { scrollTop, publicMode: false });
}

async function renderView(rawRoute, rawHash, { scrollTop = false, publicMode = false } = {}) {
  const seq = ++renderSeq;
  const currentHash = rawHash || window.location.hash;
  const prevRawHash = ui.lastRawHash;
  let assistantRoute = false;
  let route = rawRoute;

  if (rawRoute.view === 'assistant') {
    // 抽屉路由：底层保留进入前的视图，不切换页面内容
    assistantRoute = true;
    const base = ui.lastBaseRoute && VIEW_META[ui.lastBaseRoute.view] && ui.lastBaseRoute.view !== 'assistant'
      ? ui.lastBaseRoute
      : { view: 'overview', sub: null, query: {} };
    route = { view: base.view || 'overview', sub: base.sub || null, query: base.query || {} };
  } else {
    ui.lastBaseRoute = { view: rawRoute.view, sub: rawRoute.sub || null, query: rawRoute.query || {} };
    // 只有真正发生了导航（地址变化）才收起抽屉；后台数据刷新不能把抽屉关掉
    const navigated = prevRawHash !== undefined && prevRawHash !== currentHash;
    if ((isAssistantOpen() || ui.assistantRoute) && (navigated || ui.assistantRoute)) {
      ui.assistantRoute = false;
      closeAssistant({ silent: true });
    }
  }
  ui.assistantRoute = assistantRoute;

  const prev = store.route || {};
  const sameView = prev.view === route.view && prev.sub === route.sub
    && (prev.query?.agent || null) === (route.query?.agent || null)
    && (prev.query?.stage || null) === (route.query?.stage || null);
  store.route = route;
  ui.sidebarOpen = false;
  ui.projMenuOpen = false;
  ui.userMenuOpen = false;
  applyDrawerState();

  // viewer 只读：仅项目内页面；社区/钱包/后台/公开浏览不受影响
  const viewer = !publicMode && !!store.detail && isViewer(store.detail);
  ui.readOnly = viewer && PROJECT_VIEWS.has(route.view);
  const shell = shellEl();
  if (shell) shell.classList.toggle('is-readonly-project', ui.readOnly);

  renderSidebar();
  renderTopbar();
  updateAgentBadge();

  const root = viewEl();
  if (!root) return;
  runViewCleanup();
  root.classList.toggle('is-readonly-view', ui.readOnly);

  if (!sameView || scrollTop) {
    root.innerHTML = renderLoading();
  } else if (!root.firstElementChild) {
    root.innerHTML = renderLoading();
  }

  const mod = VIEWS[route.view] || VIEWS.overview;
  let data;
  try {
    data = await mod.load(ctx);
  } catch (err) {
    if (seq !== renderSeq) return;
    root.innerHTML = renderError(err);
    document.title = `连接中断 · ${APP_NAME}`;
    return;
  }
  if (seq !== renderSeq) return;

  try {
    const html = mod.render(ctx, data);
    root.innerHTML = (ui.readOnly && PROJECT_VIEWS.has(route.view) ? renderReadonlyBanner() : '') + html;
  } catch (err) {
    console.error('[zhicheng] 视图渲染失败', route.view, err);
    root.innerHTML = renderError(err, '页面渲染出错');
    return;
  }
  try {
    const ret = mod.mount?.(ctx, root, data);
    if (typeof ret === 'function') viewCleanup = ret;
  } catch (err) {
    console.error('[zhicheng] 视图交互初始化失败', route.view, err);
    toast(`交互初始化遇到问题：${err?.message || '未知错误'}`, { type: 'error', duration: 4200 });
  }

  const viewMeta = VIEW_META[route.view] || VIEW_META.overview;
  const appName = getMeta()?.app?.name || APP_NAME;
  document.title = assistantRoute ? `工坊 Agent · ${appName}` : `${viewMeta.label} · ${appName}`;

  renderSidebar();
  renderTopbar();
  updateAgentBadge();

  if (scrollTop) {
    try { window.scrollTo({ top: 0, behavior: 'auto' }); } catch { /* ignore */ }
  }

  ui.lastRawHash = currentHash;
  if (assistantRoute) openAssistantFromRoute({ actionId: rawRoute.query?.action || null });
}

/* --------------------------------- 全局动作 --------------------------------- */

async function openNewProject() {
  ui.projMenuOpen = false;
  closeDrawer();
  renderSidebar();
  try {
    await openNewProjectModal({
      onCreated: async (created) => {
        const id = created?.project?.id || created?.id;
        if (!id) return;
        store.currentId = id;
        persistProjectId(id);
        try {
          await refreshData();
        } catch {
          /* 列表刷新失败时，视图加载仍会尝试读取详情 */
        }
        onAssistantProjectChanged();
        renderSidebar();
        renderTopbar();
        syncAssistantBadge();
        await go('pipeline');
      },
    });
  } catch (err) {
    errorToast(err, '新建项目失败');
  }
}

async function exportZip(btn) {
  const id = store.currentId;
  if (!id) {
    toast('还没有项目可导出，请先新建项目', { type: 'info' });
    return;
  }
  const label = projectLabel(store.detail);
  const filename = `${label.code || 'ZC'}-${safeName(label.main)}-项目包.zip`;
  try {
    const res = await runBusy(btn || null, () => downloadFromApi(api.exportUrl(id), filename), { busyText: '正在打包…' });
    if (res) {
      const kb = res.size >= 1024 * 1024 ? `${(res.size / 1024 / 1024).toFixed(2)} MB` : `${Math.max(1, Math.round(res.size / 1024))} KB`;
      toast(`已开始下载 ${res.filename || filename}（${kb}）`, { type: 'success', title: '导出完成', duration: 3200 });
    }
  } catch (err) {
    errorToast(err, '导出项目包失败');
  }
}

async function resetDemo(btn) {
  ui.projMenuOpen = false;
  closeDrawer();
  const ok = await confirmDialog({
    kicker: 'RESET DEMO DATA',
    title: '重置演示数据？',
    message: '会清空当前全部项目、提示词版本、变更记录与反馈，并恢复初始 seed：主项目「拾光集市 · 校园二手交易平台」13 条提示词、次项目 5 条提示词、无 open 变更。你新建的项目也会被删除。',
    confirmLabel: '重置为初始演示数据',
    cancelLabel: '取消',
    danger: true,
    iconName: 'reset',
  });
  if (!ok) return;
  try {
    await runBusy(btn || null, () => api.resetDemo(), { busyText: '正在恢复 seed…' });
    await refreshData();
    onAssistantProjectChanged();
    renderSidebar();
    renderTopbar();
    toast('演示数据已恢复：主项目 13 条、次项目 5 条、无待处理变更', { type: 'success', title: '已重置演示数据', duration: 4200 });
    await go('overview');
    if ((parseHash(window.location.hash).view === 'overview')) await renderCurrent({ scrollTop: false });
  } catch (err) {
    errorToast(err, '重置演示数据失败');
  }
}

async function switchProject(id) {
  if (!id) return;
  if (id === store.currentId) {
    closeProjectMenu();
    return;
  }
  ui.projMenuOpen = false;
  closeDrawer();
  try {
    await selectProject(id);
    onAssistantProjectChanged();
    renderSidebar();
    renderTopbar();
    syncAssistantBadge();
    await renderCurrent({ scrollTop: true });
    const label = projectLabel(store.detail);
    toast(`已切换到「${label.main}」`, { type: 'info', duration: 2200 });
  } catch (err) {
    errorToast(err, '切换项目失败');
    renderSidebar();
    renderTopbar();
  }
}

function handleGlobalClick(ev) {
  const target = ev.target instanceof Element ? ev.target : null;
  if (!target) return;

  const insideAssistant = !!target.closest('.asst-layer');
  const NAV_ACTIONS = new Set(['go', 'go-agent', 'open-agent', 'go-change', 'go-stage', 'stage-filter']);

  // 跳转链接：关闭移动端抽屉 / 工坊 Agent 抽屉 / 用户菜单
  const anchor = target.closest('a[href^="#/"]');
  if (anchor && !anchor.dataset.action) {
    if (ui.projMenuOpen) ui.projMenuOpen = false;
    if (ui.userMenuOpen) { ui.userMenuOpen = false; renderTopbar(); }
    closeDrawer();
    if (insideAssistant) closeAssistant({ silent: true });
    return;
  }

  // 点击项目菜单之外 → 收起
  if (ui.projMenuOpen && !target.closest('[data-proj-switch]')) {
    closeProjectMenu();
  }
  // 点击用户菜单之外 → 收起
  if (ui.userMenuOpen && !target.closest('[data-user-menu]')) {
    ui.userMenuOpen = false;
    renderTopbar();
  }

  const skip = target.closest('.skip-link');
  if (skip) {
    ev.preventDefault();
    const main = viewEl();
    if (main) {
      main.focus({ preventScroll: true });
      try { main.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch { /* ignore */ }
    }
    return;
  }

  const el = target.closest('[data-action]');
  if (!el) return;
  const action = el.dataset.action;
  if (insideAssistant && NAV_ACTIONS.has(action)) closeAssistant({ silent: true });
  if (action === 'open-assistant') {
    ev.preventDefault();
    closeProjectMenu({ rerender: false });
    openAssistant({ actionId: el.dataset.actionId || null });
    return;
  }
  if (action === 'toggle-user-menu') {
    ev.preventDefault();
    ui.userMenuOpen = !ui.userMenuOpen;
    ui.projMenuOpen = false;
    renderSidebar();
    renderTopbar();
    return;
  }
  if (action === 'close-user-menu') {
    ev.preventDefault();
    ui.userMenuOpen = false;
    renderTopbar();
    return;
  }
  if (action === 'logout') {
    ev.preventDefault();
    handleLogout();
    return;
  }
  if (action === 'publish-project') {
    ev.preventDefault();
    ui.userMenuOpen = false;
    closeProjectMenu({ rerender: false });
    openPublishForCurrent();
    return;
  }
  if (action === 'open-members') {
    ev.preventDefault();
    ui.userMenuOpen = false;
    closeProjectMenu({ rerender: false });
    openMembersForCurrent();
    return;
  }
  if (action === 'execute-picker') {
    ev.preventDefault();
    ui.userMenuOpen = false;
    closeProjectMenu({ rerender: false });
    openExecuteForCurrent();
    return;
  }
  if (action === 'execute-agent') {
    ev.preventDefault();
    closeProjectMenu({ rerender: false });
    openExecuteForAgent(el);
    return;
  }

  if (action === 'go') {
    ev.preventDefault();
    if (el.dataset.agentKey) { goAgent(el.dataset.agentKey); return; }
    if (el.dataset.changeId) { goChange(el.dataset.changeId); return; }
    if (el.dataset.stageKey) { goStage(el.dataset.stageKey); return; }
    go(el.dataset.view || 'overview', el.dataset.sub || null, null);
    return;
  }
  if (action === 'go-agent' || action === 'open-agent') {
    ev.preventDefault();
    if (store.route?.view === 'pipeline') closeDrawer();
    goAgent(el.dataset.agentKey || '');
    return;
  }
  if (action === 'go-change') {
    ev.preventDefault();
    goChange(el.dataset.changeId || null);
    return;
  }
  if (action === 'go-stage') {
    ev.preventDefault();
    goStage(el.dataset.stageKey || '');
    return;
  }
  if (action === 'stage-filter') {
    ev.preventDefault();
    goStage(el.dataset.stageKey || '', { keepSub: true });
    return;
  }
  if (action === 'toggle-project-menu') {
    ev.preventDefault();
    toggleProjectMenu();
    return;
  }
  if (action === 'switch-project') {
    ev.preventDefault();
    switchProject(el.dataset.projectId || '');
    return;
  }
  if (action === 'close-project-menu') {
    ev.preventDefault();
    closeProjectMenu();
    return;
  }
  if (action === 'new-project') {
    ev.preventDefault();
    closeProjectMenu({ rerender: false });
    openNewProject();
    return;
  }
  if (action === 'export-zip') {
    ev.preventDefault();
    closeProjectMenu({ rerender: false });
    exportZip(el);
    return;
  }
  if (action === 'reset-demo') {
    ev.preventDefault();
    closeProjectMenu({ rerender: false });
    resetDemo(el);
    return;
  }
  if (action === 'open-sidebar') {
    ev.preventDefault();
    openDrawer();
    return;
  }
  if (action === 'close-sidebar') {
    ev.preventDefault();
    closeDrawer();
    return;
  }
  if (action === 'retry-route') {
    ev.preventDefault();
    renderCurrent({ scrollTop: false });
    return;
  }
  if (action === 'retry-boot') {
    ev.preventDefault();
    boot();
    return;
  }
  if (action === 'scroll-top') {
    ev.preventDefault();
    try { window.scrollTo({ top: 0, behavior: 'smooth' }); } catch { window.scrollTo(0, 0); }
    return;
  }
}

function handleGlobalKeydown(ev) {
  if (ev.key === 'Escape' && isAssistantOpen()) {
    if (document.querySelector('.modal-layer')) return; // 让上层弹窗先处理
    ev.preventDefault();
    closeAssistant();
    return;
  }
  if (ev.key === 'Escape') {
    if (ui.userMenuOpen) {
      ui.userMenuOpen = false;
      renderTopbar();
      const btn = document.querySelector('[data-action="toggle-user-menu"]');
      if (btn) btn.focus();
      return;
    }
    if (ui.projMenuOpen) {
      closeProjectMenu();
      const btn = document.querySelector('[data-action="toggle-project-menu"]');
      if (btn) btn.focus();
      return;
    }
    if (ui.sidebarOpen) {
      closeDrawer();
      return;
    }
  }
  if (ev.key === 'Tab' && ui.sidebarOpen) {
    // 抽屉打开时保持焦点在侧栏内
    const sidebar = document.getElementById('sidebar');
    if (!sidebar) return;
    const focusables = Array.from(sidebar.querySelectorAll('a[href], button:not([disabled]), input, select, textarea')).filter((x) => x.offsetParent !== null);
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
}

/* --------------------------------- 只读（viewer）拦截 --------------------------------- */

function readonlyToast() {
  toast('当前项目为只读（viewer）身份，不能修改档案、生成、发布或执行。可切换到你有编辑权限的项目，或联系 owner 调整角色。', { type: 'info', title: '只读视图', duration: 3800 });
}

function handleReadonlyClick(ev) {
  if (!ui.readOnly) return;
  const target = ev.target instanceof Element ? ev.target : null;
  if (!target || target.closest('.modal-layer') || target.closest('.asst-layer')) return;
  if (target.closest('[data-action="open-members"]')) return;
  const actionEl = target.closest('[data-action]');
  if (actionEl) {
    const action = actionEl.dataset.action || '';
    if (isWriteAction(action)) {
      ev.preventDefault();
      ev.stopPropagation();
      ev.stopImmediatePropagation();
      readonlyToast();
    }
    return;
  }
  if (target.closest('[data-profile-save], [data-profile-delete], [data-profile-reset-demo]')) {
    ev.preventDefault();
    ev.stopPropagation();
    ev.stopImmediatePropagation();
    readonlyToast();
  }
}

function handleReadonlySubmit(ev) {
  if (!ui.readOnly) return;
  const form = ev.target;
  if (form instanceof Element && form.closest('#feedback-form')) {
    ev.preventDefault();
    ev.stopPropagation();
    ev.stopImmediatePropagation();
    readonlyToast();
  }
}

/* --------------------------------- 启动 --------------------------------- */

async function boot() {
  if (ui.booting) return;
  ui.booting = true;
  const app = appEl();
  if (!app) { ui.booting = false; return; }
  app.innerHTML = renderBootScreen();
  let logged = false;
  try {
    await loadMeta();
    try { ingestMeta(store.meta); } catch { /* ignore */ }
    logged = isLoggedIn();
    if (logged) {
      try {
        await refreshSession();
      } catch (err) {
        if (err?.status === 401) { clearSession(); logged = false; } else throw err;
      }
    }
    if (logged) await refreshData();
  } catch (err) {
    if (err?.status === 401 || err?.status === 403) {
      logged = false;
      try { clearSession(); } catch { /* ignore */ }
    } else {
      ui.booting = false;
      ui.booted = false;
      app.innerHTML = renderBootError(err);
      return;
    }
  }
  ui.booting = false;
  ui.booted = true;
  mountShell();

  const route = parseHash(window.location.hash);
  if (!window.location.hash || !window.location.hash.startsWith('#/')) {
    try { history.replaceState(null, '', routeToHash(route.view, route.sub, route.query)); } catch { /* ignore */ }
  }
  await renderCurrent({ scrollTop: false });
  syncAssistantBadge();
}

function start() {
  initAssistant({
    getProjectId: () => store.currentId || null,
    onBadge: updateAgentBadge,
    onClosed: handleAssistantClosed,
    onNavigate: (view, sub, query) => go(view, sub, query),
  });
  document.addEventListener('click', handleReadonlyClick, true);
  document.addEventListener('submit', handleReadonlySubmit, true);
  document.addEventListener('click', handleGlobalClick);
  document.addEventListener('keydown', handleGlobalKeydown);
  window.addEventListener(EVENTS.project, handleExternalChange);
  window.addEventListener(EVENTS.runs, handleExternalChange);
  window.addEventListener('hashchange', () => {
    if (!ui.booted) return;
    renderCurrent({ scrollTop: true });
  });
  window.addEventListener('popstate', () => {
    if (!ui.booted) return;
    renderCurrent({ scrollTop: true });
  });
  // 移动端断点切换时清理抽屉锁定
  window.addEventListener('resize', () => {
    if (window.innerWidth > 1080 && ui.sidebarOpen) closeDrawer();
    applyDrawerState();
  });
  boot();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', start, { once: true });
} else {
  start();
}

export { ctx, renderCurrent, boot };
