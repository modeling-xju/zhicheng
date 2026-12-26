/**
 * views/admin.js — V3 管理后台：总览 / 用户 / 订单 / 社区内容。
 * 路由：#/admin?tab=overview|users|orders|showcases（&q=&status=）。
 * 仅管理员可见；非管理员显示「无权限」而不是 404。
 */
import { api } from '../api.js';
import { auth, isAdmin } from '../auth.js';
import { icon } from '../icons.js';
import { esc, toast, errorToast, confirmDialog, spinner, emptyState } from '../ui.js';
import { ADMIN_TABS } from '../constants.js';
import {
  avatar, fmtCredits, yuan, fullTime, timeAgo, roleLabel, roleBadge, visibilityBadge, clip,
} from '../v3ui.js';

const TABS = Array.isArray(ADMIN_TABS) && ADMIN_TABS.length
  ? ADMIN_TABS
  : [
    { key: 'overview', label: '总览', icon: 'compass' },
    { key: 'users', label: '用户', icon: 'users' },
    { key: 'orders', label: '订单', icon: 'credit-card' },
    { key: 'showcases', label: '社区内容', icon: 'globe' },
  ];

const ORDER_STATUS = [
  { key: '', label: '全部' },
  { key: 'pending', label: '待支付' },
  { key: 'paid', label: '已支付' },
  { key: 'cancelled', label: '已取消' },
  { key: 'expired', label: '已过期' },
];

const SHOWCASE_STATUS = [
  { key: '', label: '全部' },
  { key: 'published', label: '已发布' },
  { key: 'hidden', label: '已下架' },
];

function hashFor(tab, extra = {}) {
  const q = new URLSearchParams();
  q.set('tab', tab);
  Object.entries(extra).forEach(([k, v]) => { if (v !== '' && v !== null && v !== undefined) q.set(k, v); });
  return `#/admin?${q.toString()}`;
}

/* ---------------------------------- load ---------------------------------- */

export async function load(ctx) {
  const q = ctx.route?.query || {};
  // 支持两种写法：#/admin?tab=users（标签链接）与 #/admin/users（路径式深链）
  const tabKey = String(q.tab || ctx.route?.sub || 'overview');
  const tab = TABS.some((t) => t.key === tabKey) ? tabKey : 'overview';
  const back = {
    tab,
    q: String(q.q || '').trim(),
    status: String(q.status || '').trim(),
  };
  if (!isAdmin()) return { forbidden: true, tab, back };
  if (tab === 'users') {
    const res = await api.adminUsers({ q: back.q });
    const items = Array.isArray(res?.items) ? res.items : (Array.isArray(res?.users) ? res.users : []);
    return { forbidden: false, tab, back, users: items, total: Number(res?.total ?? items.length) || items.length };
  }
  if (tab === 'orders') {
    const res = await api.adminOrders({ status: back.status });
    const items = Array.isArray(res?.items) ? res.items : (Array.isArray(res?.orders) ? res.orders : []);
    return {
      forbidden: false, tab, back, orders: items,
      total: Number(res?.total ?? items.length) || items.length,
      revenue_cents: res?.revenue_cents ?? null,
    };
  }
  if (tab === 'showcases') {
    const res = await api.adminShowcases({ status: back.status, q: back.q });
    const items = Array.isArray(res?.items) ? res.items : (Array.isArray(res?.showcases) ? res.showcases : []);
    return { forbidden: false, tab, back, showcases: items, total: Number(res?.total ?? items.length) || items.length };
  }
  const raw = (await api.adminOverview()) || {};
  // 后端返回 { overview:{...}, users:{...}, stats:{...} }；兼容直接返回扁平 overview 的情况
  const overview = raw && raw.overview && typeof raw.overview === 'object' ? raw.overview : raw;
  return { forbidden: false, tab: 'overview', back, overview };
}

/* --------------------------------- render --------------------------------- */

export function render(ctx, data) {
  if (data.forbidden) return renderForbidden();
  const tab = data.tab || 'overview';
  let panel = '';
  if (tab === 'users') panel = renderUsers(data);
  else if (tab === 'orders') panel = renderOrders(data);
  else if (tab === 'showcases') panel = renderShowcases(data);
  else panel = renderOverview(data);
  return `<div class="view-admin" data-admin-view data-admin-current="${esc(tab)}">
    ${renderHead(data, tab)}
    ${renderTabs(data)}
    ${panel}
  </div>`;
}

function renderForbidden() {
  return `<div class="view-admin"><section class="panel sc-missing reveal">
    <span class="sc-missing__seal sc-missing__seal--muted">${icon('shield', 34)}</span>
    <span class="kicker kicker--cinnabar">ADMINS ONLY</span>
    <h1 class="sc-missing__title">这里只对管理员开放</h1>
    <p class="sc-missing__desc">当前账号没有管理后台权限。如需查看运营数据、用户与社区治理，请使用管理员账号登录。</p>
    <div class="sc-missing__actions">
      <a class="btn btn--primary" href="#/overview">${icon('arrow-left', 15)}<span>返回工作台</span></a>
      <a class="btn btn--ghost" href="#/community">${icon('globe', 15)}<span>逛逛社区</span></a>
    </div>
  </section></div>`;
}

function renderHead(data, tab) {
  const meta = TABS.find((t) => t.key === tab) || TABS[0];
  return `<header class="view-head admin-head reveal">
    <div class="view-head__main">
      <span class="kicker kicker--cinnabar">${icon('shield', 11)} ADMIN CONSOLE · 工坊后台</span>
      <h1 class="view-title">管理后台</h1>
      <p class="view-sub">用户的账号与角色、订单与收入、社区分享的治理，都收在这张案台。数据来自当前工坊数据库；所有变更即时生效并写入服务器。</p>
      <div class="view-head__meta">
        <span class="meta-chip">${icon('compass', 13)} 当前：${esc(meta.label || '总览')}</span>
        <span class="meta-chip">${icon('shield', 13)} 仅管理员可见</span>
        <span class="meta-chip">${icon('lock', 13)} 敏感操作即时生效</span>
      </div>
    </div>
    <div class="view-head__actions">
      <button type="button" class="btn btn--ghost" data-action="admin-refresh">${icon('refresh', 15)}<span>刷新数据</span></button>
    </div>
  </header>`;
}

function renderTabs(data) {
  const current = data.tab || 'overview';
  return `<nav class="admin-tabs reveal" aria-label="管理后台分区">
    ${TABS.map((t) => `<a class="admin-tab${t.key === current ? ' is-active' : ''}" href="${esc(hashFor(t.key))}" ${t.key === current ? 'aria-current="page"' : ''}>
      ${icon(t.icon || 'compass', 14)}<span>${esc(t.label || t.key)}</span>
    </a>`).join('')}
  </nav>`;
}

/* --------------------------------- overview --------------------------------- */

function statCard(label, value, sub = '', tone = '') {
  return `<div class="admin-stat${tone ? ` admin-stat--${tone}` : ''}">
    <span class="admin-stat__label">${esc(label)}</span>
    <span class="admin-stat__value">${esc(String(value))}</span>
    ${sub ? `<span class="admin-stat__sub">${esc(sub)}</span>` : ''}
  </div>`;
}

function renderOverview(data) {
  const o = data.overview || {};
  const users = Number(o.users ?? 0);
  const active = Number(o.active_users ?? 0);
  const projects = Number(o.projects ?? 0);
  const showcases = Number(o.showcases ?? 0);
  const published = Number(o.published_showcases ?? 0);
  const orders = Number(o.orders ?? 0);
  const paid = Number(o.paid_orders ?? 0);
  const revenue = Number(o.revenue_cents ?? 0);
  const credits = Number(o.credits_outstanding ?? 0);
  const executions = Number(o.executions ?? 0);
  const recentUsers = Array.isArray(o.recent_users) ? o.recent_users : [];
  const recentOrders = Array.isArray(o.recent_orders) ? o.recent_orders : [];
  const paidRate = orders ? Math.round((paid / orders) * 100) : 0;

  return `<div class="admin-overview">
    <section class="admin-hero reveal">
      <div class="admin-hero__main">
        <span class="kicker kicker--onDark">${icon('spark', 12)} OPERATIONS AT A GLANCE · 运营总览</span>
        <h2 class="admin-hero__title">工坊今天的账本</h2>
        <p class="admin-hero__desc">注册用户 <b>${users}</b> 人，其中 <b>${active}</b> 人状态正常；已沉淀 <b>${projects}</b> 个项目、<b>${published}</b> 份公开分享。累计订单 <b>${orders}</b> 笔，已支付 <b>${paid}</b> 笔，收入 <b>${yuan(revenue)}</b>。</p>
        <div class="admin-hero__chips">
          <span class="admin-chip">${icon('users', 13)} 用户 ${users} · 正常 ${active}</span>
          <span class="admin-chip">${icon('globe', 13)} 社区 ${published} 公开 / ${showcases} 总计</span>
          <span class="admin-chip">${icon('credit-card', 13)} 付费转化 ${paidRate}%</span>
          <span class="admin-chip">${icon('spark', 13)} 积分余额合计 ${fmtCredits(credits)}</span>
        </div>
      </div>
      <div class="admin-hero__seal" aria-hidden="true"><span>管</span><small>ZC · ADMIN</small></div>
    </section>

    <section class="admin-stats reveal" aria-label="关键指标">
      ${statCard('注册用户', users, `正常 ${active} 人`, 'green')}
      ${statCard('今日新增', Number(o.new_users_today ?? o.today_new_users ?? 0), '按注册时间统计')}
      ${statCard('项目总数', projects, '含 fork 与演示项目')}
      ${statCard('社区分享', showcases, `公开 ${published} 份`)}
      ${statCard('订单总数', orders, `已支付 ${paid} 笔`, 'gold')}
      ${statCard('累计收入', yuan(revenue), '已支付订单金额', 'cinnabar')}
      ${statCard('积分余额合计', fmtCredits(credits), '用户尚未消费的积分')}
      ${statCard('AI 执行次数', executions, '全部执行记录')}
    </section>

    <div class="admin-cols">
      <section class="panel admin-panel reveal">
        <div class="admin-panel__head">
          <div><span class="kicker kicker--muted">RECENT USERS</span><h2 class="admin-panel__title">最近注册</h2></div>
          <a class="btn btn--quiet btn--sm" href="${esc(hashFor('users'))}">全部用户 ${icon('arrow-right', 13)}</a>
        </div>
        ${recentUsers.length ? `<ul class="admin-recent">
          ${recentUsers.map((u) => `<li class="admin-recent__row">
            ${avatar(u, { size: 32 })}
            <div class="admin-recent__main">
              <span class="admin-recent__name">${esc(u.name || '未命名用户')} ${roleBadge(u.role)}</span>
              <span class="admin-recent__meta">${esc(u.email || u.phone || '—')} · 加入 ${esc(timeAgo(u.created_at))}</span>
            </div>
            <span class="admin-recent__side">${fmtCredits(u.credits)} 积分</span>
          </li>`).join('')}
        </ul>` : emptyState({ iconName: 'users', title: '还没有用户', desc: '注册用户后会出现在这里。' })}
      </section>

      <section class="panel admin-panel reveal">
        <div class="admin-panel__head">
          <div><span class="kicker kicker--muted">RECENT ORDERS</span><h2 class="admin-panel__title">最近订单</h2></div>
          <a class="btn btn--quiet btn--sm" href="${esc(hashFor('orders'))}">全部订单 ${icon('arrow-right', 13)}</a>
        </div>
        ${recentOrders.length ? `<ul class="admin-recent">
          ${recentOrders.map((od) => `<li class="admin-recent__row">
            <span class="admin-recent__icon">${icon('credit-card', 15)}</span>
            <div class="admin-recent__main">
              <span class="admin-recent__name">${esc(od.title || od.package_title || '积分套餐')} <span class="admin-order-status admin-order-status--${esc(od.status || 'pending')}">${esc(orderStatusLabel(od.status))}</span></span>
              <span class="admin-recent__meta">${esc(od.user?.name || od.user_name || '—')} · ${esc(od.method ? payMethodLabel(od.method) : '—')} · ${esc(timeAgo(od.created_at))}</span>
            </div>
            <span class="admin-recent__side">${esc(yuan(od.amount_cents || 0))}</span>
          </li>`).join('')}
        </ul>` : emptyState({ iconName: 'credit-card', title: '还没有订单', desc: '用户充值后会出现在这里。' })}
      </section>
    </div>
  </div>`;
}

/* ---------------------------------- users ---------------------------------- */

function renderUsers(data) {
  const users = data.users || [];
  const q = data.back?.q || '';
  return `<section class="admin-section reveal">
    <form class="admin-toolbar" data-admin-search="users" role="search">
      <label class="admin-search">
        <span class="sr-only">搜索用户</span>
        ${icon('search', 15)}
        <input type="search" name="q" value="${esc(q)}" placeholder="搜索昵称 / 邮箱 / 手机号" autocomplete="off">
      </label>
      <button type="submit" class="btn btn--primary btn--sm">${icon('search', 14)}<span>搜索</span></button>
      ${q ? `<a class="btn btn--quiet btn--sm" href="${esc(hashFor('users'))}">${icon('close', 13)}<span>清除搜索</span></a>` : ''}
      <span class="admin-toolbar__note">共 ${Number(data.total ?? users.length)} 位用户${q ? ` · 关键词「${esc(q)}」` : ''}</span>
    </form>
    ${users.length ? `<div class="admin-table-wrap">
      <table class="admin-table admin-table--users">
        <thead><tr>
          <th>用户</th><th>角色</th><th>状态</th><th class="num">项目</th><th class="num">积分</th><th>最近登录</th><th class="admin-table__acts">操作</th>
        </tr></thead>
        <tbody>
          ${users.map((u) => {
            const status = u.status || 'active';
            const me = auth.user || {};
            const isSelf = !!u.is_self || (!!me.id && u.id === me.id) || (!!me.email && u.email === me.email);
            const projCount = Number(u.project_count ?? u.projects_count ?? u.projects ?? 0);
            return `<tr data-admin-user-row="${esc(u.id)}">
              <td>
                <div class="admin-user">
                  ${avatar(u, { size: 34 })}
                  <div class="admin-user__main">
                    <span class="admin-user__name">${esc(u.name || '未命名用户')}${isSelf ? ' <em class="admin-you">你</em>' : ''}</span>
                    <span class="admin-user__meta">${esc(u.email || '—')}${u.phone ? ` · ${esc(u.phone)}` : ''}</span>
                  </div>
                </div>
              </td>
              <td><span class="admin-role admin-role--${esc(u.role || 'user')}">${esc(roleLabel(u.role || 'user'))}</span></td>
              <td><span class="admin-status admin-status--${esc(status)}"><i></i>${status === 'disabled' ? '已禁用' : '正常'}</span></td>
              <td class="num">${projCount}</td>
              <td class="num">${fmtCredits(u.credits)}</td>
              <td><span title="${esc(fullTime(u.last_login_at))}">${esc(u.last_login_at ? timeAgo(u.last_login_at) : '从未登录')}</span></td>
              <td class="admin-table__acts">
                <div class="admin-acts">
                  ${u.role === 'admin'
                    ? `<button type="button" class="admin-act" data-action="admin-user-role" data-user-id="${esc(u.id)}" data-user-name="${esc(u.name || u.email || '')}" data-next-role="user" ${isSelf ? 'disabled title="不能修改自己的管理员角色"' : ''}>${icon('users', 13)}<span>设为普通用户</span></button>`
                    : `<button type="button" class="admin-act" data-action="admin-user-role" data-user-id="${esc(u.id)}" data-user-name="${esc(u.name || u.email || '')}" data-next-role="admin">${icon('shield', 13)}<span>设为管理员</span></button>`}
                  ${status === 'disabled'
                    ? `<button type="button" class="admin-act admin-act--ok" data-action="admin-user-status" data-user-id="${esc(u.id)}" data-user-name="${esc(u.name || u.email || '')}" data-next-status="active">${icon('check', 13)}<span>启用</span></button>`
                    : `<button type="button" class="admin-act admin-act--danger" data-action="admin-user-status" data-user-id="${esc(u.id)}" data-user-name="${esc(u.name || u.email || '')}" data-next-status="disabled" ${isSelf ? 'disabled title="不能禁用自己"' : ''}>${icon('lock', 13)}<span>禁用</span></button>`}
                </div>
              </td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>` : emptyState({ iconName: 'users', title: q ? '没有匹配的用户' : '还没有用户', desc: q ? '换一个关键词试试。' : '注册用户后会出现在这里。' })}
    <p class="admin-footnote">${icon('info', 13)} 禁用用户会立即注销其所有会话；管理员不能禁用或降级自己。角色与状态变更即时生效。</p>
  </section>`;
}

/* ---------------------------------- orders --------------------------------- */

function renderOrders(data) {
  const orders = data.orders || [];
  const status = data.back?.status || '';
  const revenue = data.revenue_cents !== null && data.revenue_cents !== undefined ? yuan(data.revenue_cents) : '—';
  return `<section class="admin-section reveal">
    <div class="admin-toolbar">
      <div class="admin-filter" role="group" aria-label="订单状态筛选">
        ${ORDER_STATUS.map((s) => `<a class="admin-filter__chip${s.key === status ? ' is-active' : ''}" href="${esc(hashFor('orders', { status: s.key }))}">${esc(s.label)}</a>`).join('')}
      </div>
      <span class="admin-toolbar__note">共 ${Number(data.total ?? orders.length)} 笔订单 · 已支付收入 ${esc(revenue)}</span>
    </div>
    ${orders.length ? `<div class="admin-table-wrap">
      <table class="admin-table admin-table--orders">
        <thead><tr>
          <th>订单</th><th>用户</th><th>套餐</th><th class="num">金额</th><th class="num">积分</th><th>方式</th><th>状态</th><th>创建 / 支付时间</th><th>操作</th>
        </tr></thead>
        <tbody>
          ${orders.map((od) => {
            const u = od.user || od.owner || {};
            return `<tr>
              <td><code class="admin-code">${esc(clip(od.id || '—', 26))}</code></td>
              <td><span class="admin-order-user">${esc(u.name || od.user_name || '—')}<small>${esc(u.email || '')}</small></span></td>
              <td>${esc(od.title || od.package_title || '积分套餐')}</td>
              <td class="num">${esc(yuan(od.amount_cents || 0))}</td>
              <td class="num">${fmtCredits(od.credits || 0)}</td>
              <td>${esc(od.method ? payMethodLabel(od.method) : '—')}</td>
              <td><span class="admin-order-status admin-order-status--${esc(od.status || 'pending')}">${esc(orderStatusLabel(od.status))}</span></td>
              <td><span class="admin-order-time">${esc(fullTime(od.created_at))}${od.paid_at ? `<small>支付 ${esc(fullTime(od.paid_at))}</small>` : ''}</span></td>
              <td>${od.status === 'pending' ? `<a class="admin-act" href="${esc(hashFor('orders', { status: 'pending' }))}" title="待支付订单">${icon('clock', 13)}<span>待支付</span></a>` : `<span class="admin-muted">—</span>`}</td>
            </tr>`;
          }).join('')}
        </tbody>
      </table>
    </div>` : emptyState({ iconName: 'credit-card', title: '没有符合条件的订单', desc: '切换状态筛选，或等用户充值后再来查看。' })}
    <p class="admin-footnote">${icon('info', 13)} 订单状态由支付确认流程写入；后台仅查看，不提供人工改单。</p>
  </section>`;
}

/* -------------------------------- showcases -------------------------------- */

function renderShowcases(data) {
  const items = data.showcases || [];
  const status = data.back?.status || '';
  const q = data.back?.q || '';
  return `<section class="admin-section reveal">
    <form class="admin-toolbar" data-admin-search="showcases" role="search">
      <label class="admin-search">
        <span class="sr-only">搜索社区内容</span>
        ${icon('search', 15)}
        <input type="search" name="q" value="${esc(q)}" placeholder="搜索标题 / 标签 / 作者" autocomplete="off">
      </label>
      <button type="submit" class="btn btn--primary btn--sm">${icon('search', 14)}<span>搜索</span></button>
      <div class="admin-filter" role="group" aria-label="内容状态筛选">
        ${SHOWCASE_STATUS.map((s) => `<a class="admin-filter__chip${s.key === status ? ' is-active' : ''}" href="${esc(hashFor('showcases', { status: s.key, q: s.key === status ? '' : '' }))}">${esc(s.label)}</a>`).join('')}
      </div>
      <span class="admin-toolbar__note">共 ${Number(data.total ?? items.length)} 份分享</span>
    </form>
    ${items.length ? `<div class="admin-showcases">
      ${items.map((sc) => {
        const u = sc.author || sc.owner || {};
        const st = sc.status || 'published';
        return `<article class="admin-sc" data-admin-showcase="${esc(sc.id)}">
          <div class="admin-sc__main">
            <span class="kicker kicker--muted">SHOWCASE · ${esc(String(sc.id || '').toUpperCase())}</span>
            <h3 class="admin-sc__title">${esc(sc.title || '未命名分享')} ${visibilityBadge(sc.visibility || 'public', true)} <span class="admin-order-status admin-order-status--${st === 'published' ? 'paid' : 'cancelled'}">${st === 'published' ? '已发布' : '已下架'}</span></h3>
            <p class="admin-sc__tagline">${esc(sc.tagline || '')}</p>
            <div class="admin-sc__meta">
              ${avatar(u, { size: 22 })}<span>${esc(u.name || '未知作者')}</span>
              <span>${icon('star', 12)} ${Number(sc.stars || 0)}</span>
              <span>${icon('fork', 12)} ${Number(sc.forks || 0)}</span>
              <span>${icon('file', 12)} ${Number(sc.prompt_count || 0)} 条提示词</span>
              <span>${icon('spark', 12)} ${Number(sc.artifact_count || 0)} 项成果</span>
              <span>${icon('clock', 12)} ${esc(timeAgo(sc.updated_at || sc.published_at || sc.created_at))}</span>
            </div>
            ${Array.isArray(sc.tags) && sc.tags.length ? `<div class="admin-sc__tags">${sc.tags.slice(0, 6).map((t) => `<span class="tag tag--soft">${esc(t)}</span>`).join('')}</div>` : ''}
          </div>
          <div class="admin-sc__acts">
            <a class="btn btn--ghost btn--sm" href="#/community/${esc(encodeURIComponent(sc.id))}" target="_self">${icon('eye', 14)}<span>查看详情</span></a>
            ${st === 'published'
              ? `<button type="button" class="btn btn--danger-ghost btn--sm" data-action="admin-showcase-status" data-showcase-id="${esc(sc.id)}" data-showcase-title="${esc(sc.title || '')}" data-next-status="hidden">${icon('lock', 14)}<span>下架</span></button>`
              : `<button type="button" class="btn btn--primary btn--sm" data-action="admin-showcase-status" data-showcase-id="${esc(sc.id)}" data-showcase-title="${esc(sc.title || '')}" data-next-status="published">${icon('check', 14)}<span>恢复上架</span></button>`}
          </div>
        </article>`;
      }).join('')}
    </div>` : emptyState({ iconName: 'globe', title: '没有符合条件的社区内容', desc: '调整搜索词或状态筛选后再试。' })}
    <p class="admin-footnote">${icon('info', 13)} 下架后该分享不再出现在社区列表与作者主页，也不能被 star / fork；恢复后重新公开。</p>
  </section>`;
}

/* --------------------------------- helpers --------------------------------- */

function orderStatusLabel(status) {
  const map = { pending: '待支付', paid: '已支付', cancelled: '已取消', expired: '已过期', failed: '失败', refunded: '已退款' };
  return map[status] || status || '未知';
}

function payMethodLabel(method) {
  const map = { wechat: '微信支付', qq: 'QQ 钱包', alipay: '支付宝', bank: '银行卡', sandbox: '沙箱支付' };
  return map[method] || method || '—';
}

/* ---------------------------------- mount ---------------------------------- */

export function mount(ctx, root, data) {
  if (data.forbidden) return;

  const rerender = () => ctx.rerender();
  const listeners = [];
  const on = (el, ev, fn) => { if (el) { el.addEventListener(ev, fn); listeners.push(() => el.removeEventListener(ev, fn)); } };

  on(root, 'click', async (ev) => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const el = target.closest('[data-action]');
    if (!el || !root.contains(el)) return;
    const action = el.dataset.action;
    try {
      if (action === 'admin-refresh') {
        ev.preventDefault();
        await rerender();
        toast('后台数据已刷新');
      } else if (action === 'admin-user-role') {
        ev.preventDefault();
        const id = el.dataset.userId || '';
        const name = el.dataset.userName || '该用户';
        const nextRole = el.dataset.nextRole || 'user';
        if (!id) return;
        const ok = await confirmDialog({
          title: nextRole === 'admin' ? '设为管理员？' : '取消管理员权限？',
          message: nextRole === 'admin'
            ? `将把「${name}」设为管理员，可访问管理后台并查看全部运营数据。`
            : `将把「${name}」降为普通用户，其管理后台权限会立即失效。`,
          confirmLabel: nextRole === 'admin' ? '设为管理员' : '设为普通用户',
          danger: nextRole !== 'admin',
          kicker: 'ADMIN · 用户角色',
        });
        if (!ok) return;
        await api.adminUpdateUser(id, { role: nextRole });
        toast(nextRole === 'admin' ? `已将「${name}」设为管理员` : `已将「${name}」设为普通用户`);
        await rerender();
      } else if (action === 'admin-user-status') {
        ev.preventDefault();
        const id = el.dataset.userId || '';
        const name = el.dataset.userName || '该用户';
        const nextStatus = el.dataset.nextStatus || 'disabled';
        if (!id) return;
        const disabling = nextStatus === 'disabled';
        const ok = await confirmDialog({
          title: disabling ? '禁用该用户？' : '启用该用户？',
          message: disabling
            ? `禁用「${name}」后，其所有登录会话会立即注销，且无法再登录。其项目与分享数据会保留。`
            : `启用「${name}」后，该用户可以重新登录并访问自己的项目。`,
          confirmLabel: disabling ? '确认禁用' : '确认启用',
          danger: disabling,
          kicker: 'ADMIN · 用户状态',
        });
        if (!ok) return;
        await api.adminUpdateUser(id, { status: nextStatus });
        toast(disabling ? `已禁用「${name}」` : `已启用「${name}」`);
        await rerender();
      } else if (action === 'admin-showcase-status') {
        ev.preventDefault();
        const id = el.dataset.showcaseId || '';
        const title = el.dataset.showcaseTitle || '该分享';
        const nextStatus = el.dataset.nextStatus || 'hidden';
        if (!id) return;
        const hiding = nextStatus === 'hidden';
        const ok = await confirmDialog({
          title: hiding ? '下架该社区分享？' : '恢复上架？',
          message: hiding
            ? `下架「${title}」后，它不会再出现在社区列表与作者主页，也不能被 star 或 fork。作者仍可在「我的社区」看到它。`
            : `恢复「${title}」后，该分享会重新出现在社区列表，并可被 star 与 fork。`,
          confirmLabel: hiding ? '确认下架' : '恢复上架',
          danger: hiding,
          kicker: 'ADMIN · 社区治理',
        });
        if (!ok) return;
        await api.adminUpdateShowcase(id, { status: nextStatus });
        toast(hiding ? `已下架「${title}」` : `已恢复「${title}」`);
        await rerender();
      }
    } catch (err) {
      errorToast(err);
    }
  });

  on(root, 'submit', (ev) => {
    const form = ev.target instanceof Element ? ev.target.closest('[data-admin-search]') : null;
    if (!form) return;
    ev.preventDefault();
    const kind = form.dataset.adminSearch;
    if (kind === 'users') {
      const q = (form.querySelector('[name="q"]')?.value || '').trim();
      ctx.go('admin', null, { tab: 'users', q });
    } else if (kind === 'showcases') {
      const q = (form.querySelector('[name="q"]')?.value || '').trim();
      ctx.go('admin', null, { tab: 'showcases', q, status: data.back?.status || '' });
    }
  });

  return () => {
    listeners.forEach((off) => { try { off(); } catch { /* ignore */ } });
  };
}
