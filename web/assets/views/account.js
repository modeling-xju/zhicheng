/**
 * views/account.js — V3「钱包与密钥」：钱包充值、API Key、模型密钥、AI 设置、执行记录、Bridge 任务。
 * 路由：#/account?tab=wallet|keys|providers|ai|executions|bridge（&project=<id>）。
 */
import { api } from '../api.js';
import { auth, getAi } from '../auth.js';
import { store, agentByKey } from '../store.js';
import { icon } from '../icons.js';
import {
  esc, toast, errorToast, confirmDialog, openModal, copyWithButton, copyText, downloadBlob, spinner, emptyState,
} from '../ui.js';
import { renderMarkdown } from '../markdown.js';
import { ACCOUNT_TABS } from '../constants.js';
import {
  providerLabel, paymentLabel, paymentIcon, fmtCredits, yuan, fmtYuanShort, fullTime, timeAgo, clip,
  safeAssetSrc, isSafeHttpUrl, loginWithNext,
} from '../v3ui.js';
import {
  openExecutionResult, executionStatusView, executionMetaLine, resultBlockHtml, statusClass,
} from '../execute.js';
import { emitProjectChanged, emitRunsChanged } from '../events.js';
import { execCacheBadge, execCacheNote } from '../cacheui.js';

const TABS = ACCOUNT_TABS;
const TAB_KEYS = TABS.map((t) => t.key);

/* --------------------------------- 小工具 --------------------------------- */

function tabHref(tab, extra = {}) {
  const params = new URLSearchParams();
  params.set('tab', tab);
  for (const [k, v] of Object.entries(extra)) if (v) params.set(k, v);
  return `#/account?${params.toString()}`;
}
function num(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}
function projectNameOf(p) {
  return String(p?.name || p?.data?.name || '未命名项目');
}
function orderStatusMeta(status) {
  const map = {
    pending: { label: '待支付', tone: 'gold', icon: 'clock' },
    paid: { label: '已支付', tone: 'green', icon: 'check-circle' },
    cancelled: { label: '已取消', tone: 'muted', icon: 'close' },
    expired: { label: '已过期', tone: 'muted', icon: 'clock' },
    failed: { label: '支付失败', tone: 'cinnabar', icon: 'x-circle' },
    refunded: { label: '已退款', tone: 'blue', icon: 'rotate' },
  };
  return map[String(status || '').toLowerCase()] || { label: status || '未知', tone: 'muted', icon: 'info' };
}
function taskStatusMeta(status) {
  const map = {
    pending: { label: '待认领', tone: 'gold', icon: 'clock' },
    claimed: { label: '已认领', tone: 'blue', icon: 'play' },
    done: { label: '已完成', tone: 'green', icon: 'check-circle' },
    failed: { label: '失败', tone: 'cinnabar', icon: 'x-circle' },
    expired: { label: '已过期', tone: 'muted', icon: 'clock' },
  };
  return map[String(status || '').toLowerCase()] || { label: status || '未知', tone: 'muted', icon: 'info' };
}
function txKindMeta(kind) {
  const map = {
    recharge: { label: '充值', icon: 'plus', tone: 'green' },
    consume: { label: '消费', icon: 'play', tone: 'cinnabar' },
    refund: { label: '退款', icon: 'rotate', tone: 'blue' },
    grant: { label: '赠送', icon: 'gift', tone: 'gold' },
  };
  return map[String(kind || '').toLowerCase()] || { label: kind || '变动', icon: 'coin', tone: 'muted' };
}
function normalizeMethod(m) {
  if (!m) return { key: 'wechat', label: '微信支付', kind: 'qr' };
  if (typeof m === 'string') return { key: m, label: paymentLabel(m), kind: m === 'bank' ? 'bank' : 'qr' };
  const key = m.key || m.id || m.method || m.code || 'wechat';
  return { key, label: m.label || paymentLabel(key), kind: m.kind || (key === 'bank' ? 'bank' : 'qr'), hint: m.hint || m.description || '' };
}

const BANK_FIELD_LABELS = {
  bank_name: '开户行', bank: '开户行', account_name: '户名', account: '账号', account_no: '账号', card_no: '卡号',
  holder: '户名', name: '户名', number: '账号', amount: '金额', note: '备注', memo: '备注', branch: '支行', pay_hint: '说明',
};
function bankRows(bank) {
  if (!bank || typeof bank !== 'object') return '';
  return Object.entries(bank)
    .filter(([, v]) => v !== null && v !== undefined && v !== '' && typeof v !== 'object')
    .map(([k, v]) => `<div class="pay-bank__row"><dt>${esc(BANK_FIELD_LABELS[k] || k)}</dt><dd>${esc(String(v))}</dd></div>`)
    .join('');
}

/* ---------------------------------- load ---------------------------------- */

export async function load(ctx) {
  if (!auth.user) return { tab: 'wallet', guard: true };
  const route = ctx.route || {};
  const q = route.query || {};
  const tab = TAB_KEYS.includes(String(q.tab || '')) ? String(q.tab) : 'wallet';
  const base = { tab };

  if (tab === 'wallet') {
    const [wallet, tx] = await Promise.all([
      api.getWallet(),
      api.getTransactions({ limit: 30 }).catch(() => ({ items: [] })),
    ]);
    return {
      ...base,
      wallet: wallet || {},
      transactions: Array.isArray(tx?.items) ? tx.items : (Array.isArray(wallet?.recent_transactions) ? wallet.recent_transactions : []),
    };
  }
  if (tab === 'keys') {
    const res = await api.getApiKeys();
    return { ...base, keys: Array.isArray(res?.items) ? res.items : [] };
  }
  if (tab === 'providers') {
    const [pk, aiSet] = await Promise.all([
      api.getProviderKeys(),
      api.getAiSettings().catch(() => ({})),
    ]);
    return { ...base, providers: Array.isArray(pk?.items) ? pk.items : [], providerDefs: Array.isArray(pk?.providers) ? pk.providers : [], aiSettings: aiSet || {} };
  }
  if (tab === 'ai') {
    const [aiSet, pk] = await Promise.all([
      api.getAiSettings(),
      api.getProviderKeys().catch(() => ({ items: [] })),
    ]);
    return { ...base, aiSettings: aiSet || {}, providerKeys: Array.isArray(pk?.items) ? pk.items : [] };
  }
  if (tab === 'executions') {
    let projects = [];
    try { const p = await api.listProjects(); projects = Array.isArray(p?.items) ? p.items : []; } catch { projects = store.projects || []; }
    const wanted = String(q.project || '');
    const pid = (wanted && projects.some((p) => String(p.id) === wanted)) ? wanted : (store.currentId && projects.some((p) => String(p.id) === store.currentId) ? store.currentId : (projects[0]?.id || null));
    let executions = [];
    let project = null;
    if (pid) {
      const [ex, proj] = await Promise.all([
        api.listExecutions(pid, { limit: 40 }),
        api.getProject(pid).catch(() => null),
      ]);
      executions = Array.isArray(ex?.items) ? ex.items : [];
      project = proj?.project || proj || null;
    }
    return { ...base, pid, projects, executions, project, total: executions.length };
  }
  // bridge
  const [projectsRes, taskRes] = await Promise.all([
    api.listProjects().catch(() => ({ items: [] })),
    api.listTasks({ limit: 50 }),
  ]);
  const projects = Array.isArray(projectsRes?.items) ? projectsRes.items : [];
  const wanted = String(q.project || '');
  const pid = (wanted && projects.some((p) => String(p.id) === wanted)) ? wanted : (store.currentId && projects.some((p) => String(p.id) === store.currentId) ? store.currentId : (projects[0]?.id || null));
  let agents = [];
  let detail = null;
  if (pid) {
    try {
      detail = await api.getProject(pid);
      agents = (detail?.stages || []).flatMap((st) => (st.agents || []).map((a) => ({ key: a.key, name: a.name, glyph: a.glyph, stage_label: st.label || st.title || '', has_prompt: !!a.prompt, status: a.status })));
    } catch { agents = []; }
  }
  return {
    ...base,
    projects,
    pid,
    agents,
    tasks: Array.isArray(taskRes?.items) ? taskRes.items : [],
    total: Number(taskRes?.total ?? 0),
  };
}

/* --------------------------------- 通用头部 --------------------------------- */

function renderHead(ctx, data, tab) {
  const u = auth.user || {};
  return `<header class="view-head acct-head">
    <div>
      <div class="view-head__kicker"><span class="kicker">WALLET &amp; KEYS</span><span class="rule rule--short"></span><span class="kicker kicker--muted">钱包与密钥</span></div>
      <h1 class="view-head__title">钱包<em class="comm-title-mark">·</em>密钥<em class="comm-title-mark">·</em>AI 设置</h1>
      <p class="view-head__desc">在这里管理积分余额与充值、给外部 AI / Bridge / MCP 使用的平台 API Key、你自己的模型密钥（Provider Key），以及决定提示词生成与 AI 执行使用哪种引擎。密钥只显示一次、加密保存，任何接口与日志都不会回显明文。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('user', 13)} ${esc(u.name || '已登录')}${u.email ? ` · ${esc(u.email)}` : ''}</span>
        <span class="meta-line">${icon('coin', 13)} 余额 <b>${num(data.balance ?? u.credits ?? 0)}</b> 积分</span>
        <span class="meta-line">${icon('shield', 13)} 本地沙箱 · 密钥加密存储</span>
      </div>
    </div>
    <div class="view-head__actions">
      <a class="btn btn--ghost" href="#/community">${icon('globe', 15)}<span>去社区</span></a>
      <a class="btn btn--ghost" href="#/overview">${icon('compass', 15)}<span>回工作台</span></a>
    </div>
  </header>`;
}

function renderTabs(data) {
  const tab = data.tab;
  const counts = {
    keys: data.tab === 'keys' ? (data.keys || []).filter((k) => !k.revoked_at).length : null,
    providers: data.tab === 'providers' ? (data.providers || []).length : null,
    executions: data.tab === 'executions' ? (data.executions || []).length : null,
    bridge: data.tab === 'bridge' ? (data.tasks || []).filter((t) => t.status === 'pending').length : null,
  };
  return `<nav class="acct-tabs reveal" role="tablist" aria-label="钱包与密钥分区">
    ${TABS.map((t) => `<a class="acct-tab ${tab === t.key ? 'is-active' : ''}" role="tab" aria-selected="${tab === t.key}" href="${esc(tabHref(t.key, t.key === 'executions' || t.key === 'bridge' ? { project: data.pid || '' } : {}))}">
      ${icon(t.icon, 15)}<span>${esc(t.label)}</span>${counts[t.key] != null ? `<small>${counts[t.key]}</small>` : ''}
    </a>`).join('')}
  </nav>`;
}

/* --------------------------------- 钱包渲染 --------------------------------- */

function renderWallet(ctx, data) {
  const w = data.wallet || {};
  const balance = Number(w.balance ?? 0);
  const packages = Array.isArray(w.packages) ? w.packages : [];
  const methods = (Array.isArray(w.methods) ? w.methods : ['wechat', 'qq', 'alipay', 'bank']).map(normalizeMethod);
  const orders = Array.isArray(w.recent_orders) ? w.recent_orders : [];
  const txs = data.transactions || [];
  const sandbox = !!w.sandbox;
  const pendingOrders = orders.filter((o) => String(o.status) === 'pending');
  const defaultPkg = packages.find((p) => p.tag)?.id || packages[1]?.id || packages[0]?.id || '';
  const defaultMethod = (methods.find((m) => m.key === 'wechat') || methods[0] || { key: 'wechat' }).key;
  const paidTotal = orders.filter((o) => String(o.status) === 'paid').reduce((s, o) => s + Number(o.amount_cents || 0), 0);

  return `<div class="acct-panel" data-acct-panel="wallet">
    <section class="wallet-hero reveal">
      <div class="wallet-hero__main">
        <span class="kicker kicker--light">CREDIT BALANCE</span>
        <div class="wallet-hero__balance"><span class="wallet-hero__num" data-wallet-balance>${num(balance)}</span><span class="wallet-hero__unit">积分</span></div>
        <p class="wallet-hero__sub">1 元 = 100 积分 · 充值即时到账（沙箱环境不产生真实扣款）</p>
        <div class="wallet-hero__chips">
          <span class="wallet-chip">${icon('coin', 13)} 平台模型执行按 token 扣费：1 积分/千输入、2 积分/千输出，最低 1 积分</span>
          <span class="wallet-chip">${icon('play', 13)} 演示引擎与自带 Key 执行不扣积分</span>
        </div>
      </div>
      <div class="wallet-hero__side">
        <div class="wallet-hero__stat"><span>已支付订单</span><b>${num(orders.filter((o) => String(o.status) === 'paid').length)}</b></div>
        <div class="wallet-hero__stat"><span>最近充值合计</span><b>${fmtYuanShort(paidTotal)}</b></div>
        <div class="wallet-hero__stat"><span>待支付订单</span><b>${num(pendingOrders.length)}</b></div>
        <span class="wallet-hero__seal" aria-hidden="true">${sandbox ? '沙箱' : '实付'}</span>
      </div>
    </section>

    ${pendingOrders.length ? `<section class="panel wallet-pending reveal">
      <header class="wallet-pending__head"><span class="kicker">PENDING ORDERS</span><h2 class="wallet-pending__title">${icon('clock', 16)} 有待支付的订单 <span class="sc-col__count">${pendingOrders.length}</span></h2></header>
      <div class="wallet-pending__list">
        ${pendingOrders.map((o) => {
    const st = orderStatusMeta(o.status);
    return `<div class="pay-order-row" data-order-id="${esc(o.id)}">
            <span class="pay-order-row__icon">${icon(paymentIcon(o.method), 16)}</span>
            <div class="pay-order-row__text"><b>${esc(o.title || '充值订单')}</b><small>${esc(o.id)} · ${esc(paymentLabel(o.method))} · ${esc(fullTime(o.created_at))}${o.expires_at ? ` · 有效至 ${esc(fullTime(o.expires_at))}` : ''}</small></div>
            <span class="pay-order-row__amount">${esc(yuan(o.amount_cents))}</span>
            <span class="v3-badge v3-badge--${st.tone}">${icon(st.icon, 11)} ${esc(st.label)}</span>
            <div class="pay-order-row__actions">
              <button type="button" class="btn btn--primary btn--sm" data-action="wallet-resume-order" data-order-id="${esc(o.id)}">${icon('qr', 14)}<span>继续支付</span></button>
              <button type="button" class="btn btn--quiet btn--sm" data-action="wallet-cancel-order" data-order-id="${esc(o.id)}">${icon('close', 13)}<span>取消</span></button>
            </div>
          </div>`;
  }).join('')}
      </div>
    </section>` : ''}

    <section class="wallet-recharge reveal" aria-label="充值套餐与支付方式">
      <div class="wallet-recharge__head">
        <div>
          <span class="kicker">TOP UP</span>
          <h2 class="wallet-recharge__title">选择充值套餐</h2>
          <p class="wallet-recharge__desc">积分即时到账，可用于平台模型执行；赠送积分已计入到账总数。选择套餐与支付方式后生成订单与沙箱二维码。</p>
        </div>
        <span class="wallet-recharge__sandbox ${sandbox ? 'is-on' : ''}">${icon(sandbox ? 'shield' : 'info', 13)} ${sandbox ? '沙箱支付已开启：可模拟支付成功' : '真实支付未配置：仅可生成订单与二维码'}</span>
      </div>
      ${packages.length ? `<div class="wallet-pkgs" role="radiogroup" aria-label="充值套餐">
        ${packages.map((p) => {
    const bonus = Number(p.bonus || 0);
    const base = Number(p.credits || 0) - bonus;
    return `<label class="wallet-pkg ${p.id === defaultPkg ? 'is-checked' : ''}" data-wallet-pkg="${esc(p.id)}">
            <input type="radio" name="wallet-pkg" value="${esc(p.id)}" ${p.id === defaultPkg ? 'checked' : ''}>
            ${p.tag ? `<span class="wallet-pkg__tag">${esc(p.tag)}</span>` : ''}
            <span class="wallet-pkg__name">${esc(p.name || '充值包')}</span>
            <span class="wallet-pkg__credits"><b>${num(p.credits)}</b><small>积分</small></span>
            <span class="wallet-pkg__break"><span>到账 ${num(p.credits)}</span>${bonus ? `<span class="wallet-pkg__bonus">含赠送 ${num(bonus)}</span>` : '<span class="wallet-pkg__bonus wallet-pkg__bonus--none">无赠送</span>'}</span>
            <span class="wallet-pkg__price">${esc(yuan(p.price_cents))}</span>
            <span class="wallet-pkg__check">${icon('check', 12)}</span>
          </label>`;
  }).join('')}
      </div>` : `<p class="acct-empty-note">${icon('info', 13)} 暂无可用充值套餐，请稍后再试或联系管理员。</p>`}
      <div class="wallet-pay">
        <div class="wallet-pay__methods">
          <span class="wallet-pay__label">${icon('credit-card', 14)} 支付方式</span>
          <div class="wallet-pay__options" role="radiogroup" aria-label="支付方式">
            ${methods.map((m) => `<label class="wallet-method ${m.key === defaultMethod ? 'is-checked' : ''}" data-wallet-method="${esc(m.key)}">
              <input type="radio" name="wallet-method" value="${esc(m.key)}" ${m.key === defaultMethod ? 'checked' : ''}>
              <span class="wallet-method__icon">${icon(paymentIcon(m.key), 18)}</span>
              <span class="wallet-method__text"><b>${esc(m.label)}</b><small>${m.kind === 'bank' ? '演示收款信息' : '扫码支付'}</small></span>
            </label>`).join('')}
          </div>
        </div>
        <div class="wallet-pay__cta">
          <div class="wallet-pay__total"><span>应付金额</span><b data-wallet-total>—</b></div>
          <button type="button" class="btn btn--primary wallet-pay__go" data-action="wallet-create-order" ${packages.length ? '' : 'disabled'}>${icon('qr', 16)}<span>生成支付订单</span></button>
          <p class="wallet-pay__hint">${icon('info', 12)} 订单 30 分钟内有效；${sandbox ? '沙箱环境可在弹窗内一键模拟支付成功。' : '支付完成后请等待回调入账。'}</p>
        </div>
      </div>
    </section>

    <div class="wallet-cols">
      <section class="panel wallet-tx reveal">
        <header class="wallet-tx__head"><div><span class="kicker">LEDGER</span><h2 class="wallet-tx__title">积分流水</h2></div><span class="sc-col__count">${txs.length} 条</span></header>
        ${txs.length ? `<ul class="tx-list">
          ${txs.map((t) => {
    const k = txKindMeta(t.kind);
    const amt = Number(t.amount || 0);
    return `<li class="tx-row">
              <span class="tx-row__icon tx-row__icon--${k.tone}">${icon(k.icon, 14)}</span>
              <div class="tx-row__main"><b>${esc(t.title || k.label)}</b><small>${esc(fullTime(t.created_at))}${t.ref_id ? ` · ${esc(clip(String(t.ref_id), 22))}` : ''}</small></div>
              <span class="tx-row__amount ${amt >= 0 ? 'is-plus' : 'is-minus'}">${amt >= 0 ? '+' : ''}${num(amt)}</span>
              <span class="tx-row__after">余 ${num(t.balance_after)}</span>
            </li>`;
  }).join('')}
        </ul>` : `<div class="acct-empty">${emptyState({ iconName: 'coin', title: '还没有积分流水', desc: '完成一笔充值或平台模型执行后，流水会记录在这里。' })}</div>`}
      </section>

      <section class="panel wallet-orders reveal">
        <header class="wallet-tx__head"><div><span class="kicker">ORDERS</span><h2 class="wallet-tx__title">最近订单</h2></div><span class="sc-col__count">${orders.length} 笔</span></header>
        ${orders.length ? `<ul class="order-list">
          ${orders.map((o) => {
    const st = orderStatusMeta(o.status);
    return `<li class="order-row" data-order-id="${esc(o.id)}">
              <div class="order-row__main">
                <b>${esc(o.title || '充值订单')}</b>
                <small>${esc(o.id)} · ${esc(paymentLabel(o.method))} · ${esc(fullTime(o.created_at))}</small>
              </div>
              <span class="order-row__amount">${esc(yuan(o.amount_cents))}</span>
              <span class="v3-badge v3-badge--${st.tone}">${icon(st.icon, 11)} ${esc(st.label)}</span>
              ${String(o.status) === 'pending' ? `<button type="button" class="btn btn--ghost btn--sm" data-action="wallet-resume-order" data-order-id="${esc(o.id)}">${icon('qr', 13)}<span>支付</span></button>` : ''}
            </li>`;
  }).join('')}
        </ul>` : `<div class="acct-empty">${emptyState({ iconName: 'credit-card', title: '还没有订单', desc: '选择套餐并生成支付订单后，会出现在这里。' })}</div>`}
      </section>
    </div>
    <p class="acct-note">${icon('shield', 12)} 沙箱支付仅用于演示与验收：不会向第三方发起真实扣款；真实商户密钥未配置时，生产回调接口会返回 501。</p>
  </div>`;
}

/* --------------------------------- 支付弹窗 --------------------------------- */

function payOrderHtml(order, { sandbox = false } = {}) {
  const o = order || {};
  const st = orderStatusMeta(o.status);
  const qrRaw = String(o.qr_svg || '');
  const qrSrc = safeAssetSrc(qrRaw);
  const pending = String(o.status) === 'pending';
  const bank = o.bank && typeof o.bank === 'object' ? bankRows(o.bank) : '';
  return `<div class="pay-modal" data-pay-order="${esc(o.id || '')}" data-pay-status="${esc(o.status || '')}">
    <div class="pay-modal__top">
      <span class="pay-modal__method">${icon(paymentIcon(o.method), 18)} ${esc(paymentLabel(o.method))}</span>
      <span class="v3-badge v3-badge--${st.tone}" data-pay-status-badge>${icon(st.icon, 11)} ${esc(st.label)}</span>
    </div>
    <div class="pay-modal__amount"><b>${esc(yuan(o.amount_cents))}</b><span>到账 ${num(o.credits)} 积分${o.package_name ? ` · ${esc(o.package_name)}` : ''}</span></div>
    <div class="pay-modal__body">
      ${qrSrc ? `<figure class="pay-modal__qr"><img src="${esc(qrSrc)}" alt="支付二维码" width="188" height="188"><figcaption>${esc(o.pay_hint || '请使用对应 App 扫码支付')}</figcaption></figure>`
    : (bank ? `<div class="pay-modal__bank"><span class="kicker kicker--muted">BANK TRANSFER</span><dl class="pay-bank">${bank}</dl><p class="pay-modal__hint">${esc(o.pay_hint || '请按以上演示收款信息完成转账（沙箱环境不会真实扣款）')}</p></div>`
      : `<div class="pay-modal__noqr">${icon('qr', 44)}<p>${esc(o.pay_hint || '支付二维码准备中，请稍候…')}</p></div>`)}
      <div class="pay-modal__info">
        <div><span>订单号</span><code>${esc(o.id || '—')}</code></div>
        <div><span>创建时间</span><b>${esc(fullTime(o.created_at))}</b></div>
        <div><span>有效至</span><b data-pay-expire>${esc(o.expires_at ? fullTime(o.expires_at) : '30 分钟内')}</b></div>
        ${o.provider_txn ? `<div><span>支付流水</span><code>${esc(o.provider_txn)}</code></div>` : ''}
        ${o.paid_at ? `<div><span>支付时间</span><b>${esc(fullTime(o.paid_at))}</b></div>` : ''}
      </div>
    </div>
    <p class="pay-modal__hint">${icon('info', 12)} ${sandbox ? '沙箱环境：点击「模拟支付成功」即可完成入账，不会产生真实扣款。' : '当前为真实支付模式：请按提示完成支付，入账以支付回调为准。'}</p>
    <div class="pay-modal__actions">
      <button type="button" class="btn btn--ghost" data-action="pay-close">关闭</button>
      ${pending ? `<button type="button" class="btn btn--quiet" data-action="pay-cancel-order">${icon('close', 14)}<span>取消订单</span></button>` : ''}
      ${pending && sandbox ? `<button type="button" class="btn btn--primary" data-action="pay-sandbox-confirm">${icon('check', 15)}<span>模拟支付成功</span></button>` : ''}
      ${pending && !sandbox ? `<button type="button" class="btn btn--ghost" data-action="pay-refresh">${icon('refresh', 15)}<span>我已完成支付，刷新状态</span></button>` : ''}
    </div>
  </div>`;
}

async function openPayModal({ order, sandbox = false, onPaid = null, onChanged = null } = {}) {
  if (!order?.id) return null;
  let current = order;
  let paidResult = null;
  let pollTimer = 0;
  let countdownTimer = 0;
  let closed = false;

  const stopTimers = () => {
    closed = true;
    if (pollTimer) clearInterval(pollTimer);
    if (countdownTimer) clearInterval(countdownTimer);
  };

  const result = await openModal({
    title: '扫码支付',
    kicker: 'SANDBOX CHECKOUT',
    subtitle: '订单 30 分钟内有效；支付完成后积分即时到账。',
    size: 'md',
    className: 'modal--pay',
    body: payOrderHtml(order, { sandbox }),
    actions: [],
    onMount: ({ layer, body, close }) => {
      const safeClose = (v) => { stopTimers(); close(v); };
      const rerender = () => {
        body.innerHTML = payOrderHtml(current, { sandbox });
        const expireEl = body.querySelector('[data-pay-expire]');
        updateCountdown(expireEl);
      };
      const updateCountdown = (el) => {
        const target = el || body.querySelector('[data-pay-expire]');
        if (!target || !current?.expires_at) return;
        const left = new Date(current.expires_at).getTime() - Date.now();
        if (left <= 0) { target.textContent = '已过期'; return; }
        const m = Math.floor(left / 60000);
        const s = Math.floor((left % 60000) / 1000);
        target.textContent = `剩余 ${m}:${String(s).padStart(2, '0')}`;
      };
      const doConfirm = async (btn) => {
        if (btn.disabled) return;
        btn.disabled = true;
        btn.innerHTML = `${spinner(14)}<span>确认中…</span>`;
        try {
          const res = await api.sandboxConfirm({ order_id: current.id });
          paidResult = res || { ok: true, order: { ...current, status: 'paid' }, balance: res?.balance };
          const paidOrder = res?.order || { ...current, status: 'paid' };
          current = paidOrder;
          toast('支付成功，积分已到账（沙箱）', { type: 'success', duration: 2600 });
          safeClose({ paid: true, order: paidOrder, balance: res?.balance });
        } catch (err) {
          btn.disabled = false;
          btn.innerHTML = `${icon('check', 15)}<span>模拟支付成功</span>`;
          errorToast(err, '模拟支付失败');
        }
      };
      const doCancel = async (btn) => {
        if (btn.disabled) return;
        btn.disabled = true;
        try {
          const res = await api.cancelOrder(current.id);
          current = res?.order || { ...current, status: 'cancelled' };
          toast('订单已取消', { type: 'info' });
          rerender();
          onChanged?.();
        } catch (err) {
          btn.disabled = false;
          errorToast(err, '取消订单失败');
        }
      };
      layer.addEventListener('click', async (ev) => {
        const t = ev.target instanceof Element ? ev.target.closest('[data-action]') : null;
        if (!t) return;
        const action = t.dataset.action;
        if (action === 'pay-close') { ev.preventDefault(); safeClose(null); }
        else if (action === 'pay-sandbox-confirm') { ev.preventDefault(); await doConfirm(t); }
        else if (action === 'pay-cancel-order') { ev.preventDefault(); await doCancel(t); }
        else if (action === 'pay-refresh') { ev.preventDefault(); await refreshOrder(t); }
      });
      const refreshOrder = async (btn) => {
        if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>查询中…</span>`; }
        try {
          const res = await api.getOrder(current.id);
          const o = res?.order || res;
          if (o) {
            current = o;
            if (String(o.status) === 'paid') {
              paidResult = { paid: true, order: o };
              toast('支付成功，积分已到账', { type: 'success' });
              safeClose(paidResult);
              return;
            }
            rerender();
          }
        } catch (err) { errorToast(err, '查询订单失败'); }
        if (btn?.isConnected) { btn.disabled = false; btn.innerHTML = `${icon('refresh', 15)}<span>我已完成支付，刷新状态</span>`; }
      };
      updateCountdown();
      countdownTimer = setInterval(() => {
        if (closed || !document.body.contains(body)) { stopTimers(); return; }
        updateCountdown();
      }, 1000);
      pollTimer = setInterval(async () => {
        if (closed || !document.body.contains(body)) { stopTimers(); return; }
        try {
          const res = await api.getOrder(current.id);
          const o = res?.order || res;
          if (!o) return;
          if (String(o.status) !== String(current.status)) {
            current = o;
            if (String(o.status) === 'paid') {
              paidResult = { paid: true, order: o };
              toast('支付成功，积分已到账', { type: 'success' });
              safeClose(paidResult);
            } else if (String(o.status) === 'cancelled' || String(o.status) === 'expired') {
              rerender();
              onChanged?.();
            }
          }
        } catch { /* 忽略轮询错误 */ }
      }, 2600);
    },
  });
  stopTimers();
  if (paidResult?.paid) onPaid?.(paidResult);
  onChanged?.();
  return paidResult || result;
}

/* --------------------------------- API Keys --------------------------------- */

function bridgeDocsHtml() {
  const base = `${window.location.origin}`;
  const mcpConfig = `{
  "mcpServers": {
    "zhicheng": {
      "command": "python",
      "args": ["tools/mcp_server.py"],
      "env": {
        "ZC_BASE_URL": "${base}",
        "ZC_API_KEY": "zc_<你的 API Key>"
      }
    }
  }
}`;
  const curl = `# 1) 创建 Bridge 任务（外部 AI 拉取提示词）
curl -s -X POST "${base}/api/ai/tasks" \\
  -H "Authorization: Bearer zc_<你的 API Key>" \\
  -H "Content-Type: application/json" \\
  -d '{"project_id":"p_demo_main","agent_key":"a03","instruction":"面向答辩评委，压缩到 1200 字以内"}'

# 2) 认领任务（返回完整 prompt_text）
curl -s -X POST "${base}/api/ai/tasks/<task_id>/claim" \\
  -H "Authorization: Bearer zc_<你的 API Key>"

# 3) 回填结果（生成一条 source=bridge 的执行记录，可发布到社区）
curl -s -X POST "${base}/api/ai/tasks/<task_id>/result" \\
  -H "Authorization: Bearer zc_<你的 API Key>" \\
  -H "Content-Type: application/json" \\
  -d '{"status":"done","model":"external-ai","output":"# 挣值分析\\n..."}'`;
  return `<section class="panel bridge-docs reveal" id="bridge-docs">
    <header class="bridge-docs__head">
      <div><span class="kicker">BRIDGE · MCP</span><h2 class="bridge-docs__title">让外部 AI / MCP 帮你干活</h2><p class="bridge-docs__desc">用平台 API Key，外部 AI 或 MCP 客户端可以列出项目、读取提示词、认领 Bridge 任务并回填结果；回填后会生成一条「外部 AI · Bridge」执行记录，可直接发布为社区成果。</p></div>
      <a class="btn btn--ghost btn--sm" href="${esc(tabHref('bridge'))}">${icon('share', 14)}<span>去 Bridge 任务</span></a>
    </header>
    <div class="bridge-docs__grid">
      <div class="bridge-docs__block">
        <div class="bridge-docs__block-head"><span class="kicker kicker--muted">MCP 配置（mcp.json）</span><button type="button" class="btn btn--quiet btn--sm" data-action="acct-copy" data-copy="${esc(mcpConfig)}">${icon('copy', 13)}<span>复制</span></button></div>
        <pre class="code-block" tabindex="0">${esc(mcpConfig)}</pre>
      </div>
      <div class="bridge-docs__block">
        <div class="bridge-docs__block-head"><span class="kicker kicker--muted">Bridge API 三步走</span><button type="button" class="btn btn--quiet btn--sm" data-action="acct-copy" data-copy="${esc(curl)}">${icon('copy', 13)}<span>复制</span></button></div>
        <pre class="code-block" tabindex="0">${esc(curl)}</pre>
      </div>
    </div>
    <p class="acct-note">${icon('shield', 12)} 环境变量：<code>ZC_BASE_URL</code>（默认 <code>${esc(base)}</code>）、<code>ZC_API_KEY</code>（你的平台 API Key，需 <code>read</code>/<code>run</code> 权限）；MCP 服务器位于仓库 <code>tools/mcp_server.py</code>（stdio，零第三方依赖），暴露 <code>zc_list_projects</code>、<code>zc_get_prompt</code>、<code>zc_create_task</code>、<code>zc_list_tasks</code>、<code>zc_claim_task</code>、<code>zc_submit_result</code>、<code>zc_get_execution</code> 七个工具。</p>
  </section>`;
}

function renderKeys(ctx, data) {
  const keys = data.keys || [];
  const active = keys.filter((k) => !k.revoked_at);
  return `<div class="acct-panel" data-acct-panel="keys">
    <div class="acct-two">
      <section class="panel keys-panel reveal">
        <header class="keys-panel__head">
          <div><span class="kicker">PLATFORM API KEYS</span><h2 class="keys-panel__title">平台 API Key</h2><p class="keys-panel__desc">用于外部 AI、Bridge 任务与 MCP 调用工坊接口。明文只在创建时显示一次，之后只保留前缀与末 4 位；可随时吊销。</p></div>
          <span class="sc-col__count">${active.length} 个有效</span>
        </header>
        <form class="keys-create" data-keys-create novalidate>
          <div class="keys-create__row">
            <input class="input" name="name" type="text" maxlength="40" placeholder="Key 名称，例如：我的 MCP 客户端" aria-label="API Key 名称" autocomplete="off">
            <label class="keys-scope"><input type="checkbox" name="scope" value="read" checked><span>read 读取</span></label>
            <label class="keys-scope"><input type="checkbox" name="scope" value="run" checked><span>run 执行</span></label>
            <button type="submit" class="btn btn--primary" data-keys-create-btn>${icon('plus', 15)}<span>新建 Key</span></button>
          </div>
          <p class="keys-create__hint">${icon('info', 12)} 每个用户最多 10 个有效 Key；建议按用途各建一个，泄露时单独吊销。</p>
        </form>
        ${keys.length ? `<ul class="key-list">
          ${keys.map((k) => {
    const revoked = !!k.revoked_at;
    const scopes = Array.isArray(k.scopes) ? k.scopes : String(k.scopes || 'read,run').split(',');
    return `<li class="key-row ${revoked ? 'is-revoked' : ''}" data-key-id="${esc(k.id)}">
              <span class="key-row__icon">${icon('key', 16)}</span>
              <div class="key-row__main">
                <b>${esc(k.name || '未命名 Key')} ${revoked ? '<span class="v3-badge v3-badge--muted">已吊销</span>' : '<span class="v3-badge v3-badge--green">有效</span>'}</b>
                <code class="key-row__hint">${esc(k.prefix || '')}${esc(k.key_hint || '')}</code>
                <small>创建 ${esc(fullTime(k.created_at))}${k.last_used_at ? ` · 最近使用 ${esc(timeAgo(k.last_used_at))}` : ' · 尚未使用'}${k.revoked_at ? ` · 吊销于 ${esc(fullTime(k.revoked_at))}` : ''}</small>
              </div>
              <div class="key-row__scopes">${scopes.map((s) => `<span class="pill pill--soft">${esc(String(s).trim())}</span>`).join('')}</div>
              ${revoked ? '' : `<button type="button" class="btn btn--quiet btn--sm sc-danger-quiet" data-action="key-revoke" data-key-id="${esc(k.id)}" data-key-name="${esc(k.name || '')}">${icon('trash', 14)}<span>吊销</span></button>`}
            </li>`;
  }).join('')}
        </ul>` : `<div class="acct-empty">${emptyState({ iconName: 'key', title: '还没有 API Key', desc: '新建一个平台 API Key，就可以让外部 AI / MCP 通过 Bridge 接入工坊。', action: '' })}</div>`}
        <p class="acct-note">${icon('shield', 12)} 鉴权方式：<code>Authorization: Bearer zc_...</code>；无效、吊销或用户被禁用统一返回 401；Key 泄露时请立即吊销并新建。</p>
      </section>
      <aside class="keys-side">
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('shield', 15)} 安全提示</h3>
          <ul class="pub-checks">
            <li>${icon('check', 12)} API Key 明文<b>仅显示一次</b>，库中只存哈希与末 4 位提示</li>
            <li>${icon('check', 12)} 不要写进前端代码、仓库或聊天记录</li>
            <li>${icon('check', 12)} 只勾选需要的 scope：只读给 <code>read</code>，要执行再加 <code>run</code></li>
            <li>${icon('check', 12)} 怀疑泄露时先吊销，再新建一把</li>
          </ul>
        </section>
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('play', 15)} 用 AI 执行（服务端）</h3>
          <p class="pub-box__hint">如果不方便跑外部 AI，也可以直接在流水线 / 项目画布里点「用 AI 执行」：选择我的 Key、平台模型或演示引擎，结果会进入「执行记录」，并可一键发布为成果。</p>
          <a class="btn btn--ghost btn--sm" href="${esc(tabHref('executions'))}">${icon('history', 14)}<span>查看执行记录</span></a>
        </section>
      </aside>
    </div>
    ${bridgeDocsHtml()}
  </div>`;
}

/* -------------------------------- Provider Keys -------------------------------- */

const PROVIDER_FALLBACK = [
  { key: 'deepseek', label: 'DeepSeek', default_base_url: 'https://api.deepseek.com/v1', models: ['deepseek-chat'] },
  { key: 'openai', label: 'OpenAI', default_base_url: 'https://api.openai.com/v1', models: ['gpt-4o-mini'] },
  { key: 'moonshot', label: 'Moonshot', default_base_url: 'https://api.moonshot.cn/v1', models: ['moonshot-v1-8k'] },
  { key: 'qwen', label: '通义千问', default_base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1', models: ['qwen-plus'] },
  { key: 'custom', label: '自定义（OpenAI 兼容）', default_base_url: '', models: [] },
];

function renderProviders(ctx, data) {
  const list = data.providers || [];
  const defs = (data.providerDefs && data.providerDefs.length ? data.providerDefs : PROVIDER_FALLBACK);
  const aiSet = data.aiSettings || {};
  const defaultId = aiSet.provider_key_id || '';
  const activeDefault = aiSet.mode === 'byok' && defaultId ? list.find((p) => String(p.id) === String(defaultId)) : null;
  return `<div class="acct-panel" data-acct-panel="providers">
    <div class="acct-two">
      <section class="panel prov-add reveal">
        <header class="keys-panel__head">
          <div><span class="kicker">ADD PROVIDER KEY</span><h2 class="keys-panel__title">添加模型密钥</h2><p class="keys-panel__desc">把你自己的模型 API Key 接进来：流水线生成时可用它润色提示词（校验失败自动回退本地规则、不扣积分），「用 AI 执行」也可选它作为执行方式。</p></div>
        </header>
        <form class="prov-form" data-prov-form novalidate>
          <div class="field-row">
            <div class="field">
              <label class="field__label" for="prov-provider">模型服务商 <span class="field__req" aria-hidden="true">必填</span></label>
              <select class="input" id="prov-provider" name="provider">
                ${defs.map((d) => `<option value="${esc(d.key)}">${esc(d.label || providerLabel(d.key))}</option>`).join('')}
              </select>
            </div>
            <div class="field">
              <label class="field__label" for="prov-label">显示名称</label>
              <input class="input" id="prov-label" name="label" type="text" maxlength="40" placeholder="例如：我的 DeepSeek 账号" autocomplete="off">
            </div>
          </div>
          <div class="field">
            <label class="field__label" for="prov-key">API Key <span class="field__req" aria-hidden="true">必填</span></label>
            <input class="input" id="prov-key" name="api_key" type="password" placeholder="粘贴你的模型服务商 API Key（sk-…）" autocomplete="new-password" spellcheck="false">
            <p class="field__hint">${icon('lock', 12)} 使用加密存储；保存后任何接口与日志都只返回前 6 后 4 位提示，不再回显明文。</p>
          </div>
          <div class="field-row">
            <div class="field">
              <label class="field__label" for="prov-base">Base URL <span class="pub-count" data-prov-base-hint>可选</span></label>
              <input class="input" id="prov-base" name="base_url" type="url" placeholder="https://api.deepseek.com/v1" autocomplete="off" spellcheck="false">
            </div>
            <div class="field">
              <label class="field__label" for="prov-model">默认模型 <span class="pub-count" data-prov-model-hint>可选</span></label>
              <input class="input" id="prov-model" name="model" type="text" list="prov-model-list" placeholder="deepseek-chat" autocomplete="off" spellcheck="false">
              <datalist id="prov-model-list"></datalist>
            </div>
          </div>
          <label class="prov-default-check"><input type="checkbox" name="set_default" checked><span>添加后设为默认：AI 设置切到「使用我的模型密钥（BYOK）」并选它</span></label>
          <p class="prov-form__hint" data-prov-hint>${icon('info', 12)} 选择「自定义」时必须填写 Base URL 与模型名（OpenAI 兼容接口）。</p>
          <p class="exe-error" data-prov-error hidden></p>
          <div class="prov-form__actions">
            <button type="submit" class="btn btn--primary" data-prov-submit>${icon('plus', 15)}<span>保存 Provider Key</span></button>
            <button type="reset" class="btn btn--ghost">清空表单</button>
          </div>
        </form>
      </section>
      <aside class="keys-side">
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('spark', 15)} 当前 AI 设置</h3>
          <div class="prov-current">
            <div class="prov-current__row"><span>提示词生成模式</span><b>${esc(aiSet.mode === 'byok' ? '使用我的模型密钥（BYOK）' : '本地规则引擎（deterministic）')}</b></div>
            <div class="prov-current__row"><span>默认 Provider Key</span><b>${activeDefault ? `${esc(activeDefault.label || providerLabel(activeDefault.provider))} · ${esc(activeDefault.model || '')}` : (aiSet.mode === 'byok' ? '未设置（将使用第一把可用 Key）' : '—')}</b></div>
            <div class="prov-current__row"><span>平台模型</span><b>${aiSet.platform_available ? '可用' : '未配置'}</b></div>
          </div>
          <a class="btn btn--ghost btn--sm" href="${esc(tabHref('ai'))}">${icon('sliders', 14)}<span>去 AI 设置</span></a>
        </section>
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('shield', 15)} 安全与计费</h3>
          <ul class="pub-checks">
            <li>${icon('check', 12)} Provider Key 仅用于你本人的生成与执行，不会共享给其他用户</li>
            <li>${icon('check', 12)} 用你自带的 Key 执行提示词：<b>不扣平台积分</b></li>
            <li>${icon('check', 12)} 密钥可随时删除；删除后若它是默认引用，会自动清理</li>
            <li>${icon('check', 12)} 流水线生成 BYOK 失败时自动回退本地规则引擎，不中断生成</li>
          </ul>
        </section>
      </aside>
    </div>
    <section class="panel prov-list-panel reveal">
      <header class="keys-panel__head">
        <div><span class="kicker">MY PROVIDER KEYS</span><h2 class="keys-panel__title">我的模型密钥 <span class="sc-col__count">${list.length}</span></h2></div>
        <span class="acct-note-inline">${icon('lock', 12)} 只显示前 6 后 4 位提示</span>
      </header>
      ${list.length ? `<ul class="key-list prov-list">
        ${list.map((p) => {
    const isDefault = aiSet.mode === 'byok' && String(defaultId) === String(p.id);
    const statusBadge = p.status === 'invalid'
      ? '<span class="v3-badge v3-badge--cinnabar">校验失败</span>'
      : p.status === 'disabled' ? '<span class="v3-badge v3-badge--muted">已停用</span>' : '<span class="v3-badge v3-badge--green">可用</span>';
    return `<li class="key-row prov-row ${isDefault ? 'is-default' : ''}" data-provider-key-id="${esc(p.id)}">
              <span class="key-row__icon key-row__icon--prov">${icon('spark', 16)}</span>
              <div class="key-row__main">
                <b>${esc(p.label || providerLabel(p.provider))} <span class="pill pill--soft">${esc(providerLabel(p.provider))}</span> ${isDefault ? '<span class="v3-badge v3-badge--cinnabar">默认</span>' : ''} ${statusBadge}</b>
                <code class="key-row__hint">${esc(p.key_hint || '••••')}</code>
                <small>${esc(p.model || '默认模型')}${p.base_url ? ` · ${esc(clip(p.base_url, 48))}` : ''} · 添加 ${esc(fullTime(p.created_at))}${p.last_used_at ? ` · 最近使用 ${esc(timeAgo(p.last_used_at))}` : ''}</small>
              </div>
              <div class="key-row__actions">
                ${isDefault ? '' : `<button type="button" class="btn btn--ghost btn--sm" data-action="prov-set-default" data-key-id="${esc(p.id)}">${icon('check', 14)}<span>设为默认</span></button>`}
                <button type="button" class="btn btn--ghost btn--sm" data-action="prov-edit" data-key-id="${esc(p.id)}" data-label="${esc(p.label || '')}" data-model="${esc(p.model || '')}" data-base="${esc(p.base_url || '')}" data-provider="${esc(p.provider || '')}">${icon('edit', 14)}<span>编辑</span></button>
                <button type="button" class="btn btn--quiet btn--sm sc-danger-quiet" data-action="prov-delete" data-key-id="${esc(p.id)}" data-label="${esc(p.label || providerLabel(p.provider))}">${icon('trash', 14)}<span>删除</span></button>
              </div>
            </li>`;
  }).join('')}
      </ul>` : `<div class="acct-empty">${emptyState({ iconName: 'key', title: '还没有添加模型密钥', desc: '添加一把你自己的模型 API Key，就可以在流水线生成与 AI 执行中使用 BYOK；不添加也能使用演示引擎。' })}</div>`}
    </section>
  </div>`;
}

/* --------------------------------- AI 设置 --------------------------------- */

function renderAi(ctx, data) {
  const s = data.aiSettings || {};
  const keys = (data.providerKeys || []).filter((p) => p.status !== 'disabled');
  const mode = s.mode === 'byok' ? 'byok' : 'deterministic';
  const rawModes = Array.isArray(s.generation_modes) ? s.generation_modes : null;
  const allowed = rawModes && rawModes.length
    ? rawModes.map((m) => (typeof m === 'string' ? m : (m.key || m.value || m.mode))).filter(Boolean)
    : ['deterministic', 'byok'];
  const modes = [
    { key: 'deterministic', label: '本地规则引擎', icon: 'wrench', tone: 'ink', desc: '确定性规则生成提示词，不调用任何模型、不联网、不扣积分；当前默认，最稳。', note: '适合课程交付与离线验收' },
    { key: 'byok', label: '使用我的模型密钥（BYOK）', icon: 'key', tone: 'gold', desc: '流水线生成时用你的 Provider Key 调模型润色提示词；校验失败自动回退本地规则引擎，不扣积分。', note: keys.length ? `可用密钥 ${keys.length} 把` : '需要先添加 Provider Key' },
    { key: 'platform', label: '平台模型', icon: 'spark', tone: 'dai', desc: '使用平台托管的模型生成/润色；若后端开放该模式，按 token 扣积分（失败回退，不扣费）。', note: s.platform_available ? '平台模型已配置' : '平台模型未配置' },
    { key: 'demo', label: '演示引擎', icon: 'play', tone: 'blue', desc: '本地生成示例交付物，标注「演示引擎 · 未调用真实模型」；免费、不联网，适合演示流程。', note: '执行时也可选择演示引擎' },
  ].filter((m) => allowed.includes(m.key) || m.key === mode);
  const selectedKey = String(s.provider_key_id || '');
  return `<div class="acct-panel" data-acct-panel="ai">
    <div class="acct-two">
      <section class="panel ai-panel reveal">
        <header class="keys-panel__head">
          <div><span class="kicker">AI SETTINGS</span><h2 class="keys-panel__title">提示词生成引擎</h2><p class="keys-panel__desc">决定流水线「生成 / 重算」时用哪种引擎。AI 执行（用 AI 执行）的来源在每次执行时单独选择；BYOK 与演示引擎不扣积分。</p></div>
        </header>
        <form class="ai-form" data-ai-form novalidate>
          <div class="ai-modes" role="radiogroup" aria-label="提示词生成模式">
            ${modes.map((m) => `<label class="ai-mode ${mode === m.key ? 'is-checked' : ''} ${allowed.includes(m.key) ? '' : 'is-disabled'}" data-ai-mode="${esc(m.key)}">
              <input type="radio" name="ai-mode" value="${esc(m.key)}" ${mode === m.key ? 'checked' : ''} ${allowed.includes(m.key) ? '' : 'disabled'}>
              <span class="ai-mode__icon ai-mode__icon--${m.tone}">${icon(m.icon, 18)}</span>
              <span class="ai-mode__body"><b>${esc(m.label)}${m.key === 'deterministic' ? '<span class="pill pill--green">默认</span>' : ''}</b><small>${esc(m.desc)}</small><em>${esc(m.note)}</em></span>
            </label>`).join('')}
          </div>
          <div class="ai-provider ${mode === 'byok' ? '' : 'is-muted'}" data-ai-provider>
            <label class="field__label" for="ai-provider-key">BYOK 使用的 Provider Key <span class="field__req" aria-hidden="true">必填</span></label>
            ${keys.length ? `<select class="input" id="ai-provider-key" name="provider_key_id">
              <option value="">自动选择（第一把可用密钥）</option>
              ${keys.map((p) => `<option value="${esc(p.id)}" ${selectedKey === String(p.id) ? 'selected' : ''}>${esc(p.label || providerLabel(p.provider))} · ${esc(p.model || '')} · ${esc(p.key_hint || '')}</option>`).join('')}
            </select>` : `<div class="ai-nokey">${icon('alert-circle', 14)}<span>还没有可用的 Provider Key，BYOK 无法启用。</span><a class="btn btn--ghost btn--sm" href="${esc(tabHref('providers'))}">${icon('key', 13)}<span>去添加模型密钥</span></a></div>`}
            <p class="field__hint">${icon('info', 12)} 只有切到 BYOK 时才会使用；生成失败或校验不通过会自动回退本地规则引擎，不扣积分、不中断。</p>
          </div>
          <p class="exe-error" data-ai-error hidden></p>
          <footer class="ai-actions">
            <span class="acct-note-inline">${icon('shield', 12)} 当前生效：<b>${esc(mode === 'byok' ? 'BYOK · 我的模型密钥' : '本地规则引擎')}</b></span>
            <div class="ai-actions__btns">
              <a class="btn btn--ghost" href="${esc(tabHref('providers'))}">${icon('key', 15)}<span>管理模型密钥</span></a>
              <button type="submit" class="btn btn--primary" data-ai-save>${icon('check', 15)}<span>保存 AI 设置</span></button>
            </div>
          </footer>
        </form>
      </section>
      <aside class="keys-side">
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('play', 15)} 执行来源怎么选？</h3>
          <ul class="ai-explain">
            <li><b>${icon('key', 13)} 我的模型密钥</b><span>用你添加的 Provider Key 执行；不扣平台积分，结果可发布到社区。</span></li>
            <li><b>${icon('spark', 13)} 平台模型</b><span>按 token 扣积分：1 积分/千输入、2 积分/千输出，最低 1；失败不扣费。</span></li>
            <li><b>${icon('play', 13)} 演示引擎</b><span>本地生成示例交付物，不联网、不扣积分；明确标注未调用真实模型。</span></li>
          </ul>
          <p class="pub-box__hint">每次在流水线或画布点「用 AI 执行」时都可以重新选择来源；这里只决定提示词生成阶段是否使用 BYOK。</p>
        </section>
        <section class="panel keys-sec reveal">
          <h3 class="keys-sec__title">${icon('info', 15)} 当前状态</h3>
          <div class="prov-current">
            <div class="prov-current__row"><span>平台模型</span><b>${s.platform_available ? '已配置' : '未配置（可用演示引擎 / BYOK）'}</b></div>
            <div class="prov-current__row"><span>可用 Provider Key</span><b>${keys.length} 把</b></div>
            <div class="prov-current__row"><span>可用生成模式</span><b>${allowed.map((k) => ({ deterministic: '本地规则', byok: 'BYOK', platform: '平台模型', demo: '演示引擎' }[k] || k)).join(' / ')}</b></div>
          </div>
          <p class="acct-note">${icon('info', 12)} ${esc(s.note || '生成模式由本地规则引擎与你的模型密钥共同决定；切换后仅影响之后的生成，不改写已生成的版本。')}</p>
        </section>
      </aside>
    </div>
  </div>`;
}

/* --------------------------------- 执行记录 --------------------------------- */

function renderExecutions(ctx, data) {
  const list = data.executions || [];
  const projects = data.projects || [];
  const pid = data.pid || '';
  const pname = projectNameOf(data.project || {});
  return `<div class="acct-panel" data-acct-panel="executions">
    <section class="panel exe-head reveal">
      <div class="exe-head__left">
        <span class="kicker">AI EXECUTIONS</span>
        <h2 class="exe-head__title">执行记录 <span class="sc-col__count">${list.length}</span></h2>
        <p class="exe-head__desc">每次「用 AI 执行」或 Bridge 回填都会生成一条执行记录：谁执行、用什么来源、消耗多少 token/积分、结果正文是什么，都可以在这里回看、复制、下载或发布为社区成果。</p>
      </div>
      <div class="exe-head__right">
        <label class="exe-head__select"><span>项目</span>
          <select class="input input--sm" data-exec-project>
            ${projects.length ? projects.map((p) => `<option value="${esc(p.id)}" ${String(p.id) === String(pid) ? 'selected' : ''}>${esc(p.code || '')} · ${esc(projectNameOf(p))}</option>`).join('') : '<option value="">暂无项目</option>'}
          </select>
        </label>
        <button type="button" class="btn btn--ghost btn--sm" data-action="acct-refresh">${icon('refresh', 14)}<span>刷新</span></button>
        <a class="btn btn--primary btn--sm" href="#/pipeline">${icon('play', 14)}<span>去流水线执行</span></a>
      </div>
    </section>
    ${!pid ? `<div class="panel acct-empty">${emptyState({ iconName: 'folder', title: '还没有项目', desc: '先新建一个项目并生成提示词，再用 AI 执行。', action: `<a class="btn btn--primary btn--sm" href="#/overview">${icon('plus', 14)}<span>去工作台</span></a>` })}</div>`
    : (list.length ? `<div class="exe-list" data-exe-list>
        ${list.map((ex) => {
    const st = executionStatusView(ex.status);
    const glyph = agentByKey(ex.agent_key)?.glyph || (ex.agent_name || 'A').slice(0, 1);
    const meta = executionMetaLine(ex);
    return `<article class="exe-row reveal" data-execution-row="${esc(ex.id)}">
            <span class="exe-row__glyph" aria-hidden="true">${esc(glyph)}</span>
            <div class="exe-row__main">
              <div class="exe-row__top">
                <b class="exe-row__name">${esc(ex.agent_name || ex.agent_key || 'AI 执行')}</b>
                <span class="v3-badge v3-badge--${st.tone}">${icon(st.icon, 11)} ${esc(st.label)}</span>
                ${meta ? `<span class="exe-row__meta">${esc(meta)}</span>` : ''}
                ${ex.prompt_version ? `<span class="pill pill--soft">v${esc(ex.prompt_version)}</span>` : ''}
                ${execCacheBadge(ex, { compact: true })}
              </div>
              <p class="exe-row__excerpt">${esc(clip(ex.output_excerpt || ex.output || ex.error || '（无正文）', 130))}</p>
              <div class="exe-row__sub">
                <span>${icon('clock', 12)} ${esc(fullTime(ex.finished_at || ex.created_at))}</span>
                ${ex.input_tokens != null || ex.output_tokens != null ? `<span>${icon('scale', 12)} ${Number(ex.input_tokens || 0)} in / ${Number(ex.output_tokens || 0)} out</span>` : ''}
                ${ex.credits != null ? `<span>${icon('coin', 12)} 扣费 ${fmtCredits(ex.credits)} 积分</span>` : ''}
                ${ex.duration_ms != null ? `<span>${icon('timer', 12)} ${ex.duration_ms < 1000 ? `${ex.duration_ms} ms` : `${(ex.duration_ms / 1000).toFixed(1)} s`}</span>` : ''}
              </div>
            </div>
            <div class="exe-row__actions">
              <button type="button" class="btn btn--ghost btn--sm" data-action="exec-view" data-execution-id="${esc(ex.id)}">${icon('eye', 14)}<span>查看结果</span></button>
              <button type="button" class="btn btn--quiet btn--sm sc-danger-quiet" data-action="exec-delete" data-execution-id="${esc(ex.id)}" title="删除执行记录">${icon('trash', 14)}</button>
            </div>
          </article>`;
  }).join('')}
      </div>`
      : `<div class="panel acct-empty">${emptyState({
        iconName: 'play',
        title: `「${pname || '当前项目'}」还没有执行记录`,
        desc: '到流水线阅读区或项目画布节点检查器点「用 AI 执行」：可选你的 Key、平台模型或演示引擎；也可以让外部 AI 通过 Bridge 回填结果。',
        action: `<a class="btn btn--primary btn--sm" href="#/pipeline">${icon('play', 14)}<span>去流水线用 AI 执行</span></a><a class="btn btn--ghost btn--sm" href="#/canvas">${icon('canvas', 14)}<span>去项目画布</span></a>`,
      })}</div>`)}
    <p class="acct-note">${icon('info', 12)} 执行记录按项目归属；切换项目可在上方下拉框选择。发布到社区时，可把某条执行结果作为「执行成果」与提示词一一对照展示。</p>
  </div>`;
}

/* --------------------------------- Bridge 任务 --------------------------------- */

function bridgeTaskRow(task) {
  const st = taskStatusMeta(task.status);
  const canClaim = String(task.status) === 'pending';
  const canFill = ['pending', 'claimed'].includes(String(task.status));
  return `<article class="bridge-task reveal" data-bridge-task="${esc(task.id)}" data-task-status="${esc(task.status || '')}">
    <div class="bridge-task__head">
      <span class="bridge-task__glyph" aria-hidden="true">${esc((task.agent_name || task.agent_key || 'A').slice(0, 1))}</span>
      <div class="bridge-task__title">
        <b>${esc(task.agent_name || task.agent_key || 'AI 任务')}</b>
        <small>${esc(task.project_name || task.project_code || '')} · ${esc(task.agent_key ? String(task.agent_key).toUpperCase() : '')}${task.prompt_version ? ` · 提示词 v${esc(task.prompt_version)}` : ''}</small>
      </div>
      <span class="v3-badge v3-badge--${st.tone}">${icon(st.icon, 11)} ${esc(st.label)}</span>
    </div>
    <p class="bridge-task__excerpt">${esc(clip(task.prompt_excerpt || task.instruction || '（外部 AI 认领后可读取完整提示词）', 150))}</p>
    <div class="bridge-task__meta">
      <span>${icon('clock', 12)} 创建 ${esc(timeAgo(task.created_at))}</span>
      ${task.expires_at ? `<span>${icon('timer', 12)} 有效至 ${esc(fullTime(task.expires_at))}</span>` : ''}
      ${task.prompt_chars ? `<span>${icon('scale', 12)} ${esc(task.prompt_chars)} 字符</span>` : ''}
      <code class="bridge-task__id">${esc(task.id)}</code>
    </div>
    <div class="bridge-task__actions">
      ${canClaim ? `<button type="button" class="btn btn--primary btn--sm" data-action="bridge-open" data-task-id="${esc(task.id)}" data-claim="1">${icon('play', 14)}<span>认领并查看</span></button>` : ''}
      ${!canClaim && canFill ? `<button type="button" class="btn btn--primary btn--sm" data-action="bridge-open" data-task-id="${esc(task.id)}" data-claim="0">${icon('edit', 14)}<span>查看 / 回填结果</span></button>` : ''}
      ${!canFill && String(task.status) !== 'expired' ? `<button type="button" class="btn btn--ghost btn--sm" data-action="bridge-open" data-task-id="${esc(task.id)}" data-claim="0">${icon('eye', 14)}<span>查看任务</span></button>` : ''}
      ${task.execution_id ? `<button type="button" class="btn btn--ghost btn--sm" data-action="exec-view" data-execution-id="${esc(task.execution_id)}">${icon('layers', 14)}<span>查看执行成果</span></button>` : ''}
      <button type="button" class="btn btn--quiet btn--sm" data-action="bridge-copy-id" data-task-id="${esc(task.id)}" title="复制任务 ID">${icon('copy', 14)}<span>复制 ID</span></button>
    </div>
  </article>`;
}

function renderBridge(ctx, data) {
  const tasks = data.tasks || [];
  const projects = data.projects || [];
  const agents = data.agents || [];
  const pid = data.pid || '';
  const defaultAgent = (agents.find((a) => a.key === 'a03') || agents.find((a) => a.has_prompt) || agents[0] || {}).key || '';
  const pending = tasks.filter((t) => t.status === 'pending').length;
  return `<div class="acct-panel" data-acct-panel="bridge">
    <section class="panel bridge-create reveal">
      <header class="keys-panel__head">
        <div><span class="kicker">BRIDGE TASKS</span><h2 class="keys-panel__title">Bridge 任务 <span class="sc-col__count">${tasks.length}</span></h2><p class="keys-panel__desc">把一条提示词交给外部 AI（ChatGPT / Claude / 本地模型 / MCP 客户端）：在这里创建任务 → 外部 AI 用 API Key 认领并读取完整提示词 → 回填结果 → 自动生成一条「外部 AI · Bridge」执行记录，可发布为社区成果。</p></div>
        <div class="bridge-create__stats">
          <span class="bridge-stat"><b>${pending}</b><small>待认领</small></span>
          <span class="bridge-stat"><b>${tasks.filter((t) => t.status === 'claimed').length}</b><small>已认领</small></span>
          <span class="bridge-stat"><b>${tasks.filter((t) => String(t.status) === 'done').length}</b><small>已完成</small></span>
        </div>
      </header>
      <form class="bridge-form" data-bridge-form novalidate>
        <div class="field-row">
          <div class="field">
            <label class="field__label" for="bridge-project">项目 <span class="field__req" aria-hidden="true">必填</span></label>
            <select class="input" id="bridge-project" name="project_id" data-bridge-project>
              ${projects.length ? projects.map((p) => `<option value="${esc(p.id)}" ${String(p.id) === String(pid) ? 'selected' : ''}>${esc(p.code || '')} · ${esc(projectNameOf(p))}</option>`).join('') : '<option value="">暂无项目</option>'}
            </select>
          </div>
          <div class="field">
            <label class="field__label" for="bridge-agent">工序（提示词） <span class="field__req" aria-hidden="true">必填</span></label>
            <select class="input" id="bridge-agent" name="agent_key" data-bridge-agent>
              ${agents.length ? agents.map((a) => `<option value="${esc(a.key)}" ${a.key === defaultAgent ? 'selected' : ''}>${esc(a.key.toUpperCase())} · ${esc(a.name || '')}${a.has_prompt ? '' : '（未生成）'}</option>`).join('') : '<option value="">请先选择有提示词的项目</option>'}
            </select>
          </div>
        </div>
        <div class="field">
          <label class="field__label" for="bridge-instruction">给外部 AI 的补充要求 <span class="pub-count">可选 · 最多 1000 字</span></label>
          <input class="input" id="bridge-instruction" name="instruction" type="text" maxlength="1000" placeholder="例如：面向答辩评委，输出一页 1200 字以内的挣值分析摘要">
        </div>
        <p class="exe-error" data-bridge-error hidden></p>
        <div class="bridge-form__actions">
          <button type="submit" class="btn btn--primary" data-bridge-submit ${projects.length && agents.length ? '' : 'disabled'}>${icon('plus', 15)}<span>创建 Bridge 任务</span></button>
          <a class="btn btn--ghost" href="${esc(tabHref('keys'))}#bridge-docs">${icon('key', 15)}<span>查看 MCP / Bridge 接入说明</span></a>
          <button type="button" class="btn btn--quiet" data-action="acct-refresh">${icon('refresh', 15)}<span>刷新任务</span></button>
        </div>
        <p class="bridge-form__hint">${icon('info', 12)} 创建后任务状态为「待认领」，24 小时内有效；外部 AI 认领后返回完整提示词，回填结果时生成执行记录（来源：外部 AI · Bridge）。</p>
      </form>
    </section>
    ${tasks.length ? `<div class="bridge-list" data-bridge-list>${tasks.map(bridgeTaskRow).join('')}</div>`
    : `<div class="panel acct-empty">${emptyState({
      iconName: 'share',
      title: '还没有 Bridge 任务',
      desc: '在上方选择一个项目与工序，创建一条 Bridge 任务；外部 AI 或 MCP 客户端认领并回填后，会生成一条外部 AI 执行记录。',
      action: '',
    })}</div>`}
    <p class="acct-note">${icon('shield', 12)} 外部 AI 使用平台 API Key 访问（见下方 MCP / Bridge 接入说明）；每个任务只能被认领一次；回填结果长度 ≤ 50,000 字符。</p>
    ${bridgeDocsHtml()}
  </div>`;
}

/* ---------------------------------- render ---------------------------------- */

export function render(ctx, data) {
  if (data.guard || !auth.user) {
    return `<div class="view-account"><section class="panel sc-missing reveal"><span class="sc-missing__seal">${icon('lock', 34)}</span><span class="kicker kicker--cinnabar">SIGN IN REQUIRED</span><h1 class="sc-missing__title">登录后查看钱包与密钥</h1><p class="sc-missing__desc">钱包充值、API Key、模型密钥、AI 设置、执行记录与 Bridge 任务都需要登录后使用。</p><div class="sc-missing__actions"><a class="btn btn--primary" href="${esc(`#/login?next=${encodeURIComponent(currentHash())}`)}">${icon('lock', 15)}<span>去登录</span></a></div></section></div>`;
  }
  const tab = data.tab || 'wallet';
  let panel = '';
  if (tab === 'wallet') panel = renderWallet(ctx, data);
  else if (tab === 'keys') panel = renderKeys(ctx, data);
  else if (tab === 'providers') panel = renderProviders(ctx, data);
  else if (tab === 'ai') panel = renderAi(ctx, data);
  else if (tab === 'executions') panel = renderExecutions(ctx, data);
  else panel = renderBridge(ctx, data);
  return `<div class="view-account" data-account-view data-acct-current="${esc(tab)}">
    ${renderHead(ctx, data, tab)}
    ${renderTabs(data)}
    ${panel}
  </div>`;
}

function currentHash() {
  return window.location.hash || '#/account';
}

/* ---------------------------------- mount ---------------------------------- */

export function mount(ctx, root, data) {
  const tab = data.tab || 'wallet';
  let cleanupFn = null;

  const clickHandlers = [];
  const on = (el, ev, fn) => { if (el) { el.addEventListener(ev, fn); clickHandlers.push(() => el.removeEventListener(ev, fn)); } };

  const rerender = () => ctx.rerender();
  const refresh = async () => { await ctx.refresh({ rerender: false }).catch(() => {}); await rerender(); };

  /* ------------------------------ 通用点击分发 ------------------------------ */

  async function handleClick(ev) {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const el = target.closest('[data-action]');
    if (!el || !root.contains(el)) return;
    const action = el.dataset.action;
    try {
      if (action === 'acct-copy') {
        ev.preventDefault();
        await copyWithButton(el, el.dataset.copy || '', '已复制到剪贴板');
      } else if (action === 'acct-refresh') {
        ev.preventDefault();
        await refresh();
      } else if (action === 'wallet-resume-order') {
        ev.preventDefault();
        await resumeOrder(el.dataset.orderId);
      } else if (action === 'wallet-cancel-order') {
        ev.preventDefault();
        await cancelOrder(el.dataset.orderId, el);
      } else if (action === 'wallet-create-order') {
        ev.preventDefault();
        await createOrder();
      } else if (action === 'key-revoke') {
        ev.preventDefault();
        await revokeKey(el.dataset.keyId, el.dataset.keyName || '', el);
      } else if (action === 'prov-set-default') {
        ev.preventDefault();
        await setDefaultProvider(el.dataset.keyId, el);
      } else if (action === 'prov-edit') {
        ev.preventDefault();
        await editProvider(el);
      } else if (action === 'prov-delete') {
        ev.preventDefault();
        await deleteProvider(el.dataset.keyId, el.dataset.label || '', el);
      } else if (action === 'exec-view') {
        ev.preventDefault();
        await viewExecution(el.dataset.executionId);
      } else if (action === 'exec-delete') {
        ev.preventDefault();
        await deleteExecution(el.dataset.executionId, el);
      } else if (action === 'bridge-open') {
        ev.preventDefault();
        await openBridgeTask(el.dataset.taskId, el.dataset.claim === '1');
      } else if (action === 'bridge-copy-id') {
        ev.preventDefault();
        await copyWithButton(el, el.dataset.taskId || '', '任务 ID 已复制');
      }
    } catch (err) {
      errorToast(err);
    }
  }
  on(root, 'click', handleClick);

  /* --------------------------------- 钱包 --------------------------------- */

  let selectedPkg = '';
  let selectedMethod = '';
  function readWalletSelection() {
    const pkg = root.querySelector('input[name="wallet-pkg"]:checked')?.value || '';
    const method = root.querySelector('input[name="wallet-method"]:checked')?.value || '';
    selectedPkg = pkg;
    selectedMethod = method;
    const pkgs = data.wallet?.packages || [];
    const p = pkgs.find((x) => String(x.id) === pkg);
    const totalEl = root.querySelector('[data-wallet-total]');
    if (totalEl) totalEl.textContent = p ? yuan(p.price_cents) : '—';
    root.querySelectorAll('.wallet-pkg').forEach((el) => el.classList.toggle('is-checked', !!el.querySelector('input')?.checked));
    root.querySelectorAll('.wallet-method').forEach((el) => el.classList.toggle('is-checked', !!el.querySelector('input')?.checked));
  }
  on(root, 'change', (ev) => {
    const t = ev.target;
    if (t instanceof Element && (t.matches('input[name="wallet-pkg"]') || t.matches('input[name="wallet-method"]'))) readWalletSelection();
  });
  if (tab === 'wallet') readWalletSelection();

  async function createOrder() {
    readWalletSelection();
    if (!selectedPkg) { toast('请先选择一个充值套餐', { type: 'info' }); return; }
    if (!selectedMethod) { toast('请选择支付方式', { type: 'info' }); return; }
    const btn = root.querySelector('[data-action="wallet-create-order"]');
    if (btn?.disabled) return;
    if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(15)}<span>正在创建订单…</span>`; }
    try {
      const res = await api.createOrder({ package_id: selectedPkg, method: selectedMethod });
      const order = res?.order || res;
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon('qr', 16)}<span>生成支付订单</span>`; }
      if (!order?.id) throw new Error('未返回订单信息');
      const paid = await openPayModal({ order, sandbox: !!(order.sandbox ?? data.wallet?.sandbox), onChanged: async () => { try { await ctx.refresh({ rerender: false }); } catch { /* ignore */ } } });
      if (paid?.paid) {
        try { await ctx.refresh({ rerender: false }); } catch { /* ignore */ }
        await rerender();
      } else {
        await refresh();
      }
    } catch (err) {
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon('qr', 16)}<span>生成支付订单</span>`; }
      errorToast(err, '创建订单失败');
    }
  }

  async function resumeOrder(orderId) {
    if (!orderId) return;
    try {
      const res = await api.getOrder(orderId);
      const order = res?.order || res;
      if (!order?.id) throw new Error('订单不存在');
      if (String(order.status) !== 'pending') { toast(`订单状态：${orderStatusMeta(order.status).label}`, { type: 'info' }); await refresh(); return; }
      const paid = await openPayModal({ order, sandbox: !!(order.sandbox ?? data.wallet?.sandbox), onChanged: async () => { try { await ctx.refresh({ rerender: false }); } catch { /* ignore */ } } });
      if (paid?.paid) {
        try { await ctx.refresh({ rerender: false }); } catch { /* ignore */ }
        await rerender();
      } else {
        await refresh();
      }
    } catch (err) {
      errorToast(err, '读取订单失败');
    }
  }

  async function cancelOrder(orderId, btn) {
    if (!orderId) return;
    const ok = await confirmDialog({
      title: '取消这笔订单？', kicker: 'CANCEL ORDER', message: '取消后订单不可继续支付；如需充值可重新下单。', confirmLabel: '取消订单', cancelLabel: '保留订单', danger: true, iconName: 'close',
    });
    if (!ok) return;
    if (btn) btn.disabled = true;
    try {
      await api.cancelOrder(orderId);
      toast('订单已取消', { type: 'info' });
      await refresh();
    } catch (err) {
      if (btn) btn.disabled = false;
      errorToast(err, '取消订单失败');
    }
  }

  /* ------------------------------- API Keys ------------------------------- */

  const keysForm = root.querySelector('[data-keys-create]');
  on(keysForm, 'submit', async (ev) => {
    ev.preventDefault();
    const btn = keysForm.querySelector('[data-keys-create-btn]');
    const name = String(keysForm.querySelector('[name="name"]')?.value || '').trim();
    const scopes = Array.from(keysForm.querySelectorAll('input[name="scope"]:checked')).map((x) => x.value);
    if (!scopes.length) { toast('至少勾选一个 scope（read 或 run）', { type: 'info' }); return; }
    if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>生成中…</span>`; }
    try {
      const res = await api.createApiKey({ name: name || undefined, scopes: scopes.join(',') });
      const secret = res?.secret || '';
      const key = res?.key || {};
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon('plus', 15)}<span>新建 Key</span>`; }
      keysForm.reset();
      if (secret) await showSecretModal({ secret, key });
      await refresh();
    } catch (err) {
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon('plus', 15)}<span>新建 Key</span>`; }
      errorToast(err, '创建 API Key 失败');
    }
  });

  async function showSecretModal({ secret, key = {} }) {
    let copied = false;
    await openModal({
      title: '新的 API Key 已生成',
      kicker: 'SECRET SHOWN ONCE',
      subtitle: '明文只显示这一次；关闭弹窗后将无法再次查看，请立即复制并妥善保存。',
      size: 'md',
      className: 'modal--secret',
      body: `<div class="secret-box">
        <div class="secret-box__head"><span class="kicker kicker--muted">${esc(key.name || 'API Key')}</span><span class="v3-badge v3-badge--green">${icon('key', 11)} 仅显示一次</span></div>
        <code class="secret-box__value" data-secret-value>${esc(secret)}</code>
        <div class="secret-box__actions">
          <button type="button" class="btn btn--primary" data-secret-copy>${icon('copy', 15)}<span>复制 API Key</span></button>
          <button type="button" class="btn btn--ghost" data-secret-download>${icon('download', 15)}<span>下载 .txt</span></button>
        </div>
        <p class="secret-box__warn">${icon('alert-circle', 13)} 请勿把 Key 贴到公开仓库、聊天记录或前端代码中；泄露后到本页吊销并重新生成。</p>
      </div>`,
      actions: [{ label: '我已保存，关闭', variant: 'ghost', value: 'ok', autofocus: true }],
      onMount: ({ layer, close }) => {
        layer.addEventListener('click', async (ev) => {
          const t = ev.target instanceof Element ? ev.target.closest('[data-secret-copy],[data-secret-download]') : null;
          if (!t) return;
          if (t.hasAttribute('data-secret-copy')) {
            await copyWithButton(t, secret, 'API Key 已复制，请妥善保存');
            copied = true;
          } else {
            downloadBlob(`zhicheng-api-key-${key.name || 'key'}.txt`, new Blob([`# 智程提示词工坊 API Key\n# 名称：${key.name || '未命名'}\n# 创建时间：${fullTime(key.created_at || new Date().toISOString())}\n# 仅显示一次，请妥善保存；泄露后请吊销。\n\n${secret}\n`], { type: 'text/plain;charset=utf-8' }));
            toast('已下载 Key 文件', { type: 'success' });
          }
        });
        // 未复制也允许关闭；不做强制
        void close;
      },
    });
    if (!copied) toast('请确认已保存 API Key；之后无法再次查看明文', { type: 'info', duration: 3200 });
  }

  async function revokeKey(keyId, name, btn) {
    if (!keyId) return;
    const ok = await confirmDialog({
      title: '吊销这个 API Key？', kicker: 'REVOKE API KEY', message: `「${name || '此 Key'}」吊销后立即失效，使用它的外部 AI / MCP 客户端会收到 401；记录会保留但不再可用。`, confirmLabel: '吊销', cancelLabel: '取消', danger: true, iconName: 'trash',
    });
    if (!ok) return;
    if (btn) btn.disabled = true;
    try {
      await api.revokeApiKey(keyId);
      toast('API Key 已吊销', { type: 'success' });
      await refresh();
    } catch (err) {
      if (btn) btn.disabled = false;
      errorToast(err, '吊销失败');
    }
  }

  /* ------------------------------ Provider Keys ------------------------------ */

  const provForm = root.querySelector('[data-prov-form]');
  const providerDefs = (data.providerDefs && data.providerDefs.length ? data.providerDefs : PROVIDER_FALLBACK);
  function syncProviderForm() {
    if (!provForm) return;
    const key = provForm.querySelector('[name="provider"]')?.value || 'deepseek';
    const def = providerDefs.find((d) => d.key === key) || {};
    const baseEl = provForm.querySelector('[name="base_url"]');
    const modelEl = provForm.querySelector('[name="model"]');
    const listEl = provForm.querySelector('#prov-model-list');
    const hintEl = provForm.querySelector('[data-prov-hint]');
    const baseHint = provForm.querySelector('[data-prov-base-hint]');
    const modelHint = provForm.querySelector('[data-prov-model-hint]');
    const models = Array.isArray(def.models) ? def.models : [];
    const custom = key === 'custom';
    if (baseEl) baseEl.placeholder = def.default_base_url || (custom ? 'https://your-endpoint/v1' : '使用服务商默认地址');
    if (modelEl) modelEl.placeholder = models[0] || (custom ? 'your-model-name' : '使用服务商默认模型');
    if (listEl) listEl.innerHTML = models.map((m) => `<option value="${esc(m)}"></option>`).join('');
    if (baseHint) baseHint.textContent = custom ? '自定义必填' : '可选 · 默认用服务商地址';
    if (modelHint) modelHint.textContent = custom ? '自定义必填' : '可选 · 默认用推荐模型';
    if (hintEl) hintEl.innerHTML = `${icon('info', 12)} ${custom
      ? '选择「自定义」时必须填写 Base URL 与模型名（OpenAI 兼容接口，如 https://your-host/v1 + model）。'
      : `将使用 ${esc(def.label || providerLabel(key))} 的 OpenAI 兼容接口${def.default_base_url ? `（默认 ${esc(def.default_base_url)}）` : ''}；Base URL 与模型可留空使用默认值。`}`;
  }
  if (provForm) {
    syncProviderForm();
    on(provForm, 'change', (ev) => { if (ev.target instanceof Element && ev.target.matches('[name="provider"]')) syncProviderForm(); });
    on(provForm, 'submit', async (ev) => {
      ev.preventDefault();
      const errEl = provForm.querySelector('[data-prov-error]');
      const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>` : ''; } };
      setErr('');
      const fd = new FormData(provForm);
      const provider = String(fd.get('provider') || 'deepseek');
      const apiKey = String(fd.get('api_key') || '').trim();
      const label = String(fd.get('label') || '').trim();
      const baseUrl = String(fd.get('base_url') || '').trim();
      const model = String(fd.get('model') || '').trim();
      const setDefault = !!fd.get('set_default');
      if (!apiKey) { setErr('请填写 API Key'); return; }
      if (provider === 'custom' && (!baseUrl || !model)) { setErr('自定义服务商必须填写 Base URL 与默认模型'); return; }
      if (baseUrl && !/^https?:\/\//i.test(baseUrl)) { setErr('Base URL 需以 http:// 或 https:// 开头'); return; }
      const btn = provForm.querySelector('[data-prov-submit]');
      if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>保存中…</span>`; }
      try {
        const res = await api.createProviderKey({ provider, api_key: apiKey, label: label || undefined, base_url: baseUrl || undefined, model: model || undefined });
        const pk = res?.provider_key || res?.key || res;
        if (setDefault && pk?.id) {
          try { await api.updateAiSettings({ mode: 'byok', provider_key_id: pk.id }); } catch (e) { errorToast(e, '已添加密钥，但设为默认失败'); }
        }
        toast(setDefault ? '模型密钥已保存，并设为 BYOK 默认' : '模型密钥已保存', { type: 'success' });
        await refresh();
      } catch (err) {
        if (btn) { btn.disabled = false; btn.innerHTML = `${icon('plus', 15)}<span>保存 Provider Key</span>`; }
        setErr(err?.message || '保存模型密钥失败');
      }
    });
  }

  async function setDefaultProvider(keyId, btn) {
    if (!keyId) return;
    if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(13)}<span>设置中…</span>`; }
    try {
      await api.updateAiSettings({ mode: 'byok', provider_key_id: keyId });
      toast('已设为默认：AI 设置切到「使用我的模型密钥」', { type: 'success' });
      await refresh();
    } catch (err) {
      if (btn) { btn.disabled = false; btn.innerHTML = `${icon('check', 14)}<span>设为默认</span>`; }
      errorToast(err, '设置默认密钥失败');
    }
  }

  async function editProvider(el) {
    const id = el.dataset.keyId;
    const provider = el.dataset.provider || '';
    const body = `<form class="prov-edit-form" data-prov-edit-form novalidate>
      <div class="field"><label class="field__label" for="pe-label">显示名称</label><input class="input" id="pe-label" name="label" type="text" maxlength="40" value="${esc(el.dataset.label || '')}" autocomplete="off"></div>
      <div class="field"><label class="field__label" for="pe-base">Base URL</label><input class="input" id="pe-base" name="base_url" type="url" value="${esc(el.dataset.base || '')}" placeholder="留空使用服务商默认地址" autocomplete="off" spellcheck="false"></div>
      <div class="field"><label class="field__label" for="pe-model">默认模型</label><input class="input" id="pe-model" name="model" type="text" value="${esc(el.dataset.model || '')}" placeholder="留空使用服务商默认模型" autocomplete="off" spellcheck="false"></div>
      <div class="field"><label class="field__label" for="pe-key">更换 API Key <span class="pub-count">可选 · 留空不修改</span></label><input class="input" id="pe-key" name="api_key" type="password" placeholder="粘贴新的 API Key（留空保持原密钥）" autocomplete="new-password" spellcheck="false"><p class="field__hint">${icon('lock', 12)} 新密钥会加密保存；保存后仍然只显示前 6 后 4 位提示。</p></div>
      <p class="exe-error" data-pe-error hidden></p>
      <div class="prov-form__actions"><button type="button" class="btn btn--ghost" data-pe-cancel>取消</button><button type="submit" class="btn btn--primary" data-pe-submit>${icon('check', 15)}<span>保存修改</span></button></div>
    </form>`;
    await openModal({
      title: `编辑模型密钥${provider ? ` · ${providerLabel(provider)}` : ''}`,
      kicker: 'EDIT PROVIDER KEY',
      subtitle: '只修改你填写的字段；API Key 留空表示不更换。',
      size: 'sm',
      body,
      actions: [],
      onMount: ({ layer, close }) => {
        const form = layer.querySelector('[data-prov-edit-form]');
        const errEl = layer.querySelector('[data-pe-error]');
        const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.textContent = m || ''; } };
        layer.querySelector('[data-pe-cancel]')?.addEventListener('click', () => close(null));
        form?.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          setErr('');
          const fd = new FormData(form);
          const payload = {};
          const label = String(fd.get('label') || '').trim();
          const baseUrl = String(fd.get('base_url') || '').trim();
          const model = String(fd.get('model') || '').trim();
          const apiKey = String(fd.get('api_key') || '').trim();
          if (label) payload.label = label;
          if (baseUrl) payload.base_url = baseUrl; else payload.base_url = '';
          if (model) payload.model = model;
          if (apiKey) payload.api_key = apiKey;
          if (baseUrl && !/^https?:\/\//i.test(baseUrl)) { setErr('Base URL 需以 http:// 或 https:// 开头'); return; }
          const btn = form.querySelector('[data-pe-submit]');
          if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>保存中…</span>`; }
          try {
            await api.updateProviderKey(id, payload);
            toast('模型密钥已更新', { type: 'success' });
            close(true);
            await refresh();
          } catch (err) {
            if (btn) { btn.disabled = false; btn.innerHTML = `${icon('check', 15)}<span>保存修改</span>`; }
            setErr(err?.message || '保存失败');
          }
        });
      },
    });
  }

  async function deleteProvider(keyId, label, btn) {
    if (!keyId) return;
    const ok = await confirmDialog({
      title: '删除这把模型密钥？', kicker: 'DELETE PROVIDER KEY', message: `「${label || '此密钥'}」删除后无法恢复；若它正被 AI 设置用作默认，默认引用会被清理，生成会回退到本地规则引擎。`, confirmLabel: '删除', cancelLabel: '取消', danger: true, iconName: 'trash',
    });
    if (!ok) return;
    if (btn) btn.disabled = true;
    try {
      await api.deleteProviderKey(keyId);
      toast('模型密钥已删除', { type: 'success' });
      await refresh();
    } catch (err) {
      if (btn) btn.disabled = false;
      errorToast(err, '删除模型密钥失败');
    }
  }

  /* --------------------------------- AI 设置 --------------------------------- */

  const aiForm = root.querySelector('[data-ai-form]');
  if (aiForm) {
    const syncAi = () => {
      const checked = aiForm.querySelector('input[name="ai-mode"]:checked')?.value || 'deterministic';
      aiForm.querySelectorAll('.ai-mode').forEach((m) => m.classList.toggle('is-checked', !!m.querySelector('input')?.checked));
      const prov = aiForm.querySelector('[data-ai-provider]');
      if (prov) prov.classList.toggle('is-muted', checked !== 'byok');
    };
    on(aiForm, 'change', (ev) => { if (ev.target instanceof Element && ev.target.matches('input[name="ai-mode"]')) syncAi(); });
    on(aiForm, 'submit', async (ev) => {
      ev.preventDefault();
      const errEl = aiForm.querySelector('[data-ai-error]');
      const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>` : ''; } };
      setErr('');
      const mode = aiForm.querySelector('input[name="ai-mode"]:checked')?.value || 'deterministic';
      const providerKeyId = String(aiForm.querySelector('[name="provider_key_id"]')?.value || '');
      const keyCount = (data.providerKeys || []).filter((p) => p.status !== 'disabled').length;
      if (mode === 'byok' && !keyCount) { setErr('启用 BYOK 前，请先在「模型密钥」里添加一把可用的 Provider Key'); return; }
      const btn = aiForm.querySelector('[data-ai-save]');
      if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>保存中…</span>`; }
      try {
        const payload = { mode, provider_key_id: mode === 'byok' ? (providerKeyId || undefined) : '' };
        await api.updateAiSettings(payload);
        toast(mode === 'byok' ? '已保存：提示词生成将使用你的模型密钥（失败自动回退本地规则）' : '已保存：提示词生成使用本地规则引擎', { type: 'success', duration: 3000 });
        await refresh();
      } catch (err) {
        if (btn) { btn.disabled = false; btn.innerHTML = `${icon('check', 15)}<span>保存 AI 设置</span>`; }
        if (err?.code === 'PROVIDER_KEY_REQUIRED') setErr('启用 BYOK 需要先添加并选择一把可用的 Provider Key');
        else setErr(err?.message || '保存 AI 设置失败');
      }
    });
  }

  /* ------------------------------- 执行记录 ------------------------------- */

  const execSelect = root.querySelector('[data-exec-project]');
  on(execSelect, 'change', () => {
    const pid = execSelect.value;
    ctx.go('account', null, { tab: 'executions', project: pid || '' });
  });

  async function viewExecution(executionId) {
    if (!executionId) return;
    await openExecutionResult({
      ctx,
      projectId: data.pid,
      execution: { id: executionId, project_id: data.pid },
      onChanged: async () => { await refresh(); },
      onDeleted: async () => { await refresh(); },
    });
  }

  async function deleteExecution(executionId, btn) {
    if (!executionId) return;
    const ok = await confirmDialog({
      title: '删除这条执行记录？', kicker: 'DELETE EXECUTION', message: '删除后结果正文不可恢复；已经发布到社区的执行成果快照不受影响。', confirmLabel: '删除', cancelLabel: '取消', danger: true, iconName: 'trash',
    });
    if (!ok) return;
    if (btn) btn.disabled = true;
    try {
      await api.deleteExecution(executionId);
      toast('执行记录已删除', { type: 'success' });
      await refresh();
    } catch (err) {
      if (btn) btn.disabled = false;
      errorToast(err, '删除执行记录失败');
    }
  }

  /* ------------------------------- Bridge 任务 ------------------------------- */

  const bridgeForm = root.querySelector('[data-bridge-form]');
  const bridgeProjectSel = root.querySelector('[data-bridge-project]');
  const bridgeAgentSel = root.querySelector('[data-bridge-agent]');
  const bridgeAgentsByProject = new Map();
  if (tab === 'bridge' && data.pid) bridgeAgentsByProject.set(String(data.pid), data.agents || []);

  async function loadBridgeAgents(pid) {
    if (!pid) return [];
    if (bridgeAgentsByProject.has(String(pid))) return bridgeAgentsByProject.get(String(pid));
    try {
      const detail = await api.getProject(pid);
      const agents = (detail?.stages || []).flatMap((st) => (st.agents || []).map((a) => ({ key: a.key, name: a.name, glyph: a.glyph, stage_label: st.label || st.title || '', has_prompt: !!a.prompt, status: a.status })));
      bridgeAgentsByProject.set(String(pid), agents);
      return agents;
    } catch {
      return [];
    }
  }
  on(bridgeProjectSel, 'change', async () => {
    if (!bridgeAgentSel || !bridgeProjectSel) return;
    const pid = bridgeProjectSel.value;
    const agents = await loadBridgeAgents(pid);
    const prev = bridgeAgentSel.value;
    bridgeAgentSel.innerHTML = agents.length
      ? agents.map((a) => `<option value="${esc(a.key)}" ${a.key === prev ? 'selected' : ''}>${esc(a.key.toUpperCase())} · ${esc(a.name || '')}${a.has_prompt ? '' : '（未生成）'}</option>`).join('')
      : '<option value="">请先选择有提示词的项目</option>';
  });

  if (bridgeForm) {
    on(bridgeForm, 'submit', async (ev) => {
      ev.preventDefault();
      const errEl = bridgeForm.querySelector('[data-bridge-error]');
      const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>` : ''; } };
      setErr('');
      const pid = bridgeForm.querySelector('[name="project_id"]')?.value || '';
      const agentKey = bridgeForm.querySelector('[name="agent_key"]')?.value || '';
      const instruction = String(bridgeForm.querySelector('[name="instruction"]')?.value || '').trim();
      if (!pid || !agentKey) { setErr('请选择项目与工序'); return; }
      const btn = bridgeForm.querySelector('[data-bridge-submit]');
      if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>创建中…</span>`; }
      try {
        const res = await api.createTask({ project_id: pid, agent_key: agentKey, instruction: instruction || undefined });
        const task = res?.task || res;
        toast(`Bridge 任务已创建（${task?.id || ''}），等待外部 AI 认领`, { type: 'success', duration: 3000 });
        await refresh();
      } catch (err) {
        if (btn) { btn.disabled = false; btn.innerHTML = `${icon('plus', 15)}<span>创建 Bridge 任务</span>`; }
        setErr(err?.message || '创建 Bridge 任务失败');
      }
    });
  }

  async function openBridgeTask(taskId, claim = false) {
    if (!taskId) return;
    let task = null;
    try {
      if (claim) { await api.claimTask(taskId); }
      const res = await api.getTask(taskId);
      task = res?.task || res;
    } catch (err) {
      errorToast(err, claim ? '认领任务失败（可能已被认领或过期）' : '读取任务失败');
      await refresh();
      return;
    }
    if (!task) { toast('任务不存在', { type: 'error' }); return; }
    await openTaskModal(task, claim);
  }

  async function openTaskModal(task, claim = false) {
    const st = taskStatusMeta(task.status);
    const fillable = ['pending', 'claimed'].includes(String(task.status));
    const texec = task.execution || task.execution_view || null;
    const meta = [
      task.project_name ? `${task.project_name}` : '',
      task.agent_key ? String(task.agent_key).toUpperCase() : '',
      task.prompt_version ? `提示词 v${task.prompt_version}` : '',
      task.prompt_chars ? `${task.prompt_chars} 字符` : '',
    ].filter(Boolean).join(' · ');
    const body = `<div class="task-modal" data-task-modal="${esc(task.id)}">
      <div class="task-modal__top">
        <div class="task-modal__title"><span class="exe-row__glyph" aria-hidden="true">${esc((task.agent_name || task.agent_key || 'A').slice(0, 1))}</span><div><b>${esc(task.agent_name || task.agent_key || 'AI 任务')}</b><small>${esc(meta)}</small></div></div>
        <span class="v3-badge v3-badge--${st.tone}">${icon(st.icon, 11)} ${esc(st.label)}</span>
      </div>
      ${texec ? `<div class="task-modal__cache" data-task-cache>${execCacheBadge(texec)}<span class="task-modal__cache-note">${icon('info', 12)} ${esc(execCacheNote(texec))}</span></div>` : ''}
      ${task.instruction ? `<p class="task-modal__instruction">${icon('quote', 13)} 补充要求：${esc(task.instruction)}</p>` : ''}
      <div class="task-modal__id"><span>任务 ID</span><code>${esc(task.id)}</code><button type="button" class="btn btn--quiet btn--sm" data-task-copy-id>${icon('copy', 13)}<span>复制</span></button></div>
      ${task.prompt_text ? `<section class="task-modal__prompt">
        <div class="task-modal__prompt-head"><span class="kicker kicker--muted">PROMPT TEXT · 认领后可见</span><button type="button" class="btn btn--quiet btn--sm" data-task-copy-prompt>${icon('copy', 13)}<span>复制提示词</span></button></div>
        <pre class="task-modal__prompt-text md-body" tabindex="0">${esc(task.prompt_text)}</pre>
      </section>` : (fillable ? `<p class="acct-note">${icon('lock', 12)} 提示词正文会在认领任务后返回；请先点「认领任务」。</p>` : '')}
      ${task.output ? `<section class="task-modal__output"><span class="kicker kicker--muted">EXTERNAL AI OUTPUT</span><div class="md-body">${renderMarkdown(task.output)}</div></section>` : ''}
      ${task.error ? `<div class="exe-result__error">${icon('alert-circle', 15)}<div><b>外部 AI 回填失败</b><span>${esc(task.error)}</span></div></div>` : ''}
      ${fillable ? `<form class="task-modal__form" data-task-result-form novalidate>
        <div class="field">
          <label class="field__label" for="task-output">回填结果 <span class="field__req" aria-hidden="true">必填</span></label>
          <textarea class="input" id="task-output" name="output" rows="7" placeholder="把外部 AI 的完整输出粘贴到这里（≤ 50,000 字符）；提交后会生成一条「外部 AI · Bridge」执行记录。"></textarea>
          <p class="field__hint">${icon('info', 12)} 回填后可到「执行记录」查看，并发布为社区分享中的执行成果。</p>
        </div>
        <div class="field-row">
          <div class="field"><label class="field__label" for="task-model">模型标识 <span class="pub-count">可选</span></label><input class="input" id="task-model" name="model" type="text" placeholder="例如：gpt-4o / claude-3.5 / external-ai" autocomplete="off"></div>
          <div class="field"><label class="field__label" for="task-fail">若外部 AI 失败</label><label class="task-fail-check"><input type="checkbox" name="as_failed" id="task-fail"><span>标记为失败并填写错误原因</span></label><input class="input" name="error" type="text" placeholder="失败原因（勾选失败时填写）" data-task-error-input hidden></div>
        </div>
        <p class="exe-error" data-task-error hidden></p>
        <div class="task-modal__actions">
          <button type="button" class="btn btn--ghost" data-task-close>关闭</button>
          <button type="submit" class="btn btn--primary" data-task-submit>${icon('upload', 15)}<span>提交回填结果</span></button>
        </div>
      </form>` : ''}
      ${!fillable ? `<div class="task-modal__actions"><button type="button" class="btn btn--ghost" data-task-close>关闭</button>${task.execution_id ? `<button type="button" class="btn btn--primary" data-task-view-exec>${icon('layers', 14)}<span>查看执行成果</span></button>` : ''}</div>` : ''}
    </div>`;
    await openModal({
      title: claim ? '认领并查看 Bridge 任务' : 'Bridge 任务',
      kicker: 'BRIDGE TASK',
      subtitle: '外部 AI 通过 API Key 认领任务、读取提示词并回填结果；回填后自动生成执行记录。',
      size: 'lg',
      className: 'modal--bridge-task',
      body,
      actions: [],
      onMount: ({ layer, close }) => {
        const stop = () => {};
        layer.addEventListener('click', async (ev) => {
          const t = ev.target instanceof Element ? ev.target.closest('[data-task-copy-id],[data-task-copy-prompt],[data-task-close],[data-task-view-exec]') : null;
          if (!t) return;
          if (t.hasAttribute('data-task-copy-id')) { await copyWithButton(t, task.id || '', '任务 ID 已复制'); return; }
          if (t.hasAttribute('data-task-copy-prompt')) { await copyWithButton(t, task.prompt_text || '', '提示词已复制'); return; }
          if (t.hasAttribute('data-task-close')) { close(null); return; }
          if (t.hasAttribute('data-task-view-exec') && task.execution_id) {
            close(null);
            await viewExecution(task.execution_id);
          }
        });
        const failCb = layer.querySelector('#task-fail');
        const errInput = layer.querySelector('[data-task-error-input]');
        failCb?.addEventListener('change', () => { if (errInput) { errInput.hidden = !failCb.checked; errInput.required = failCb.checked; } });
        const form = layer.querySelector('[data-task-result-form]');
        form?.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          const errEl = layer.querySelector('[data-task-error]');
          const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.innerHTML = m ? `${icon('alert-circle', 14)}<span>${esc(m)}</span>` : ''; } };
          setErr('');
          const fd = new FormData(form);
          const asFailed = !!fd.get('as_failed');
          const output = String(fd.get('output') || '');
          const error = String(fd.get('error') || '').trim();
          const model = String(fd.get('model') || '').trim();
          if (asFailed && !error) { setErr('勾选失败时请填写失败原因'); return; }
          if (!asFailed && !output.trim()) { setErr('请粘贴外部 AI 的输出结果'); return; }
          if (output.length > 50000) { setErr('输出超过 50,000 字符，请精简后再提交'); return; }
          const btn = form.querySelector('[data-task-submit]');
          if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(14)}<span>提交中…</span>`; }
          try {
            const payload = asFailed ? { output: '', status: 'failed', error, model: model || undefined } : { output, status: 'done', model: model || undefined };
            const res = await api.submitTaskResult(task.id, payload);
            const taskNew = res?.task || res;
            toast(asFailed ? '已标记为失败' : '回填成功，已生成执行记录', { type: 'success' });
            emitRunsChanged('bridge');
            if (res?.execution) emitProjectChanged('bridge');
            close(true);
            await refresh();
            if (!asFailed && taskNew?.execution_id) {
              await viewExecution(taskNew.execution_id);
            }
          } catch (err) {
            if (btn) { btn.disabled = false; btn.innerHTML = `${icon('upload', 15)}<span>提交回填结果</span>`; }
            setErr(err?.message || '提交回填失败');
          }
        });
        void stop;
      },
    });
  }

  // 页面卸载 / 重新渲染时清理
  cleanupFn = () => {
    clickHandlers.forEach((off) => { try { off(); } catch { /* ignore */ } });
  };
  root.__acctCleanup = cleanupFn;
  return cleanupFn;
}
