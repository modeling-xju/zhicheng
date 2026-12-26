/**
 * views/login.js — V3 全屏登录 / 注册 / 扫码页（不套应用壳）。
 * 支持：验证码登录、密码登录、微信/QQ 扫码（沙箱轮询）、注册、演示账号一键登录。
 */
import {
  auth, loadAuthConfig, sendCode, registerAccount, loginPassword, loginCode,
  oauthStart, oauthPoll, oauthSandboxConfirm, oauthExchange,
} from '../auth.js';
import { icon, brandSeal } from '../icons.js';
import { esc, toast, errorToast, spinner } from '../ui.js';
import { isSvgDataUrl } from '../v3ui.js';

const STAGES = [
  { verb: '立', label: '立项与规划', en: 'INITIATE' },
  { verb: '绘', label: '规划设计', en: 'DESIGN' },
  { verb: '造', label: '开发实现', en: 'BUILD' },
  { verb: '守', label: '测试运维', en: 'ASSURE' },
  { verb: '炼', label: '复盘迭代', en: 'REFLECT' },
];

const DEMO_PASSWORD = 'Demo@123456';

export async function load(ctx) {
  const next = normalizeNext(ctx?.route?.query?.next);
  const config = await loadAuthConfig(true);
  return { config, next };
}

function normalizeNext(raw) {
  let n = String(raw || '').trim();
  if (!n) return '';
  try { n = decodeURIComponent(n); } catch { /* keep */ }
  if (!n.startsWith('#/') || n.startsWith('#/login')) return '';
  return n;
}

function panelTabs(active) {
  const items = [
    { key: 'code', label: '验证码登录', icon: 'message' },
    { key: 'password', label: '密码登录', icon: 'lock' },
    { key: 'wechat', label: '微信扫码', icon: 'wechat' },
    { key: 'qq', label: 'QQ 扫码', icon: 'qq' },
  ];
  return `<div class="login-tabs" role="tablist" aria-label="登录方式">
    ${items.map((it) => `<button type="button" role="tab" class="login-tab ${active === it.key ? 'is-active' : ''}" data-login-tab="${it.key}" aria-selected="${active === it.key}" id="login-tab-${it.key}">${icon(it.icon, 15)}<span>${it.label}</span></button>`).join('')}
  </div>`;
}

function brandSideHtml() {
  return `<aside class="login-brand" aria-label="智程提示词工坊">
    <div class="login-brand__grain" aria-hidden="true"></div>
    <div class="login-brand__top">
      <a class="brand brand--login" href="#/community" aria-label="智程提示词工坊">
        <span class="brand__seal" aria-hidden="true">${brandSeal ? brandSeal(44) : '智'}</span>
        <span class="brand__text">
          <span class="brand__name">智程提示词工坊</span>
          <span class="brand__en">ZHICHENG PROMPT ATELIER</span>
        </span>
      </a>
      <span class="login-brand__badge">${icon('lock', 12)} 本地沙箱 · 数据仅存本机</span>
    </div>
    <div class="login-brand__main">
      <span class="kicker kicker--gold">FIELD NOTES · 写在纸上，炼成提示词</span>
      <h1 class="login-brand__title">把项目流程，<br><em>炼成</em>提示词。</h1>
      <p class="login-brand__lead">一份脱敏项目档案，沿「立 · 绘 · 造 · 守 · 炼」五阶段，落成 13 条可追溯的提示词、5 张 Mermaid 图纸与一套挣值体检；再把成果分享到社区，用你的模型把提示词跑成交付物。</p>
      <div class="login-stages" aria-label="五阶段">
        ${STAGES.map((s, i) => `<div class="login-stage">
          <span class="login-stage__no">0${i + 1}</span>
          <span class="login-stage__verb">${s.verb}</span>
          <span class="login-stage__txt"><b>${s.label}</b><i>${s.en}</i></span>
        </div>`).join('')}
      </div>
      <ul class="login-points">
        <li>${icon('spine', 15)}<span><b>13 条提示词</b> · 版本可追溯，改档案即开变更单</span></li>
        <li>${icon('blueprint', 15)}<span><b>5 张图纸</b> · 用例 / 模块 / 架构 / 时序 / ER，Mermaid 实时渲染</span></li>
        <li>${icon('chart', 15)}<span><b>挣值体检</b> · SPI / CPI / EAC / TCPI 一页看懂</span></li>
        <li>${icon('globe', 15)}<span><b>社区与 AI 执行</b> · 分享成果，或用 BYOK / 平台 / 演示引擎跑出交付物</span></li>
      </ul>
    </div>
    <div class="login-brand__foot">
      <span class="login-brand__quote">「先立档案，再沿五阶段落笔；旧提示词不会被悄悄覆盖。」</span>
      <span class="login-brand__seal" aria-hidden="true">炼</span>
    </div>
  </aside>`;
}

function demoPanel(config) {
  const list = Array.isArray(config?.demo_accounts) ? config.demo_accounts : [];
  if (!list.length) return '';
  return `<div class="login-demo">
    <div class="login-demo__head"><span class="kicker kicker--muted">DEMO ACCOUNTS</span><span>沙箱演示账号 · 一键进入</span></div>
    <div class="login-demo__list">
      ${list.map((d, i) => `<button type="button" class="login-demo__item" data-login-demo="${i}">
        <span class="login-demo__seal ${d.role === 'admin' ? 'is-admin' : ''}" aria-hidden="true">${d.role === 'admin' ? '管' : '演'}</span>
        <span class="login-demo__body">
          <b>${esc(d.label || (d.role === 'admin' ? '管理员' : '演示用户'))}</b>
          <small>${esc(d.email || '')}${d.phone ? ` · ${esc(d.phone)}` : ''}</small>
        </span>
        <span class="login-demo__go">${icon('arrow-right', 14)}</span>
      </button>`).join('')}
    </div>
    <p class="login-demo__hint">${icon('info', 12)} 演示密码：${list.map((d) => `${esc(d.label || (d.role === 'admin' ? '管理员' : '演示用户'))} <code>${esc(d.password || DEMO_PASSWORD)}</code>`).join(' · ')}；点击上方账号可一键登录，也可以直接输入账号密码。</p>
  </div>`;
}

export function render(ctx, data) {
  const { config, next } = data || {};
  return `<div class="login-page" data-login-page>
    ${brandSideHtml()}
    <main class="login-main">
      <div class="login-card">
        <header class="login-card__head">
          <span class="kicker kicker--cinnabar">ENTER THE ATELIER</span>
          <h2 class="login-card__title">欢迎回到工坊</h2>
          <p class="login-card__sub">登录后继续你的项目、社区分享与 AI 执行。${next ? `登录后将回到刚才的页面。` : ''}</p>
        </header>
        <div id="login-panel" class="login-panel" aria-live="polite"></div>
        <div class="login-switch" id="login-switch"></div>
        ${demoPanel(config)}
        <footer class="login-card__foot">
          <span>${icon('lock', 12)} 密码与密钥加密保存，验证码不会真实发送</span>
          <a class="text-link" href="#/community">${icon('globe', 13)} 先逛逛社区 →</a>
        </footer>
      </div>
    </main>
  </div>`;
}

/* ------------------------------- 各面板 HTML ------------------------------- */

function codePanel({ channel, purpose = 'login', hint = '', cooldown = 0, busy = false } = {}) {
  const isRegister = purpose === 'register';
  return `<form class="login-form" data-login-form="${isRegister ? 'register' : 'code'}" novalidate>
    ${isRegister ? `<div class="field"><label class="field__label" for="lg-name">昵称 <span class="field__req" aria-hidden="true">必填</span></label><input class="input" id="lg-name" name="name" type="text" maxlength="24" autocomplete="nickname" placeholder="例如：林小满" required></div>` : ''}
    <div class="field">
      <span class="field__label">${isRegister ? '注册方式' : '登录方式'}</span>
      <div class="login-seg" role="group" aria-label="验证码接收方式">
        <button type="button" class="login-seg__btn ${channel === 'email' ? 'is-active' : ''}" data-login-channel="email" aria-pressed="${channel === 'email'}">${icon('message', 13)} 邮箱</button>
        <button type="button" class="login-seg__btn ${channel === 'phone' ? 'is-active' : ''}" data-login-channel="phone" aria-pressed="${channel === 'phone'}">${icon('send', 13)} 手机号</button>
      </div>
    </div>
    <div class="field">
      <label class="field__label" for="lg-target">${channel === 'phone' ? '手机号' : '邮箱'} <span class="field__req" aria-hidden="true">必填</span></label>
      <input class="input" id="lg-target" name="target" type="${channel === 'phone' ? 'tel' : 'email'}" inputmode="${channel === 'phone' ? 'numeric' : 'email'}" autocomplete="${channel === 'phone' ? 'tel' : 'email'}" placeholder="${channel === 'phone' ? '例如：13800138000' : '例如：you@example.com'}" value="" required>
    </div>
    <div class="field">
      <label class="field__label" for="lg-code">验证码 <span class="field__req" aria-hidden="true">必填</span></label>
      <div class="login-code-row">
        <input class="input" id="lg-code" name="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="8" placeholder="6 位验证码" required>
        <button type="button" class="btn btn--ghost btn--sm login-send" data-login-send ${cooldown > 0 || busy ? 'disabled' : ''}>${cooldown > 0 ? `${cooldown}s 后重发` : '获取验证码'}</button>
      </div>
      <p class="login-hint" data-code-hint ${hint ? '' : 'hidden'}>${hint ? `${icon('info', 12)} ${esc(hint)}` : ''}</p>
    </div>
    ${isRegister ? `<div class="field"><label class="field__label" for="lg-password">设置密码 <span class="field__req" aria-hidden="true">必填</span></label><input class="input" id="lg-password" name="password" type="password" autocomplete="new-password" placeholder="至少 8 位，含字母与数字" required><p class="login-hint">${icon('lock', 12)} 密码仅用于登录，加密保存；也可以只用验证码登录。</p></div>
    <div class="field"><label class="field__label" for="lg-password2">确认密码 <span class="field__req" aria-hidden="true">必填</span></label><input class="input" id="lg-password2" name="password2" type="password" autocomplete="new-password" placeholder="再输入一次密码" required></div>` : ''}
    <p class="login-error" data-login-error hidden></p>
    <button type="submit" class="btn btn--primary btn--block login-submit" ${busy ? 'disabled' : ''}>${busy ? `${spinner(15)} 正在进入…` : `${isRegister ? '创建账号并进入工坊' : '登录并进入工坊'} ${icon('arrow-right', 15)}`}</button>
    ${!isRegister ? `<p class="login-alt">还没有账号？<button type="button" class="text-link" data-login-tab="register">用邮箱或手机号注册</button></p>` : ''}
  </form>`;
}

function passwordPanel({ account = '', busy = false } = {}) {
  return `<form class="login-form" data-login-form="password" novalidate>
    <div class="field">
      <label class="field__label" for="lg-account">邮箱或手机号 <span class="field__req" aria-hidden="true">必填</span></label>
      <input class="input" id="lg-account" name="account" type="text" autocomplete="username" placeholder="例如：demo@zhicheng.local" value="${esc(account)}" required>
    </div>
    <div class="field">
      <label class="field__label" for="lg-pass">密码 <span class="field__req" aria-hidden="true">必填</span></label>
      <input class="input" id="lg-pass" name="password" type="password" autocomplete="current-password" placeholder="输入登录密码" required>
    </div>
    <p class="login-error" data-login-error hidden></p>
    <button type="submit" class="btn btn--primary btn--block login-submit" ${busy ? 'disabled' : ''}>${busy ? `${spinner(15)} 正在进入…` : `登录并进入工坊 ${icon('arrow-right', 15)}`}</button>
    <p class="login-alt">忘记密码？<button type="button" class="text-link" data-login-tab="code">用验证码登录</button>，或 <button type="button" class="text-link" data-login-tab="register">注册新账号</button></p>
  </form>`;
}

function oauthPanel(provider) {
  const isWechat = provider === 'wechat';
  return `<div class="login-oauth" data-login-oauth="${esc(provider)}">
    <div class="login-qr-wrap">
      <div class="login-qr" data-oauth-qr aria-live="polite">
        <div class="login-qr__loading">${spinner(22)}<span>正在生成二维码…</span></div>
      </div>
      <div class="login-qr__side">
        <span class="kicker kicker--muted">${isWechat ? 'WECHAT QR' : 'QQ QR'}</span>
        <h3 class="login-qr__title">${isWechat ? '打开微信扫一扫' : '打开 QQ 扫一扫'}</h3>
        <p class="login-qr__desc">用${isWechat ? '微信' : '手机 QQ'}扫描左侧二维码，在手机上确认后会自动登录。二维码约 5 分钟内有效。</p>
        <p class="login-oauth__status" data-oauth-status>${icon('clock', 13)}<span>等待扫码…</span></p>
        <div class="login-oauth__actions">
          <button type="button" class="btn btn--primary btn--sm" data-login-oauth-confirm hidden>${icon('check', 14)} 模拟扫码确认（沙箱）</button>
          <button type="button" class="btn btn--ghost btn--sm" data-login-oauth-refresh>${icon('refresh', 14)} 刷新二维码</button>
        </div>
        <p class="login-hint" data-oauth-hint></p>
      </div>
    </div>
    <p class="login-error" data-login-error hidden></p>
    <p class="login-alt">扫码遇到问题？<button type="button" class="text-link" data-login-tab="password">用密码登录</button> 或 <button type="button" class="text-link" data-login-tab="code">用验证码登录</button></p>
  </div>`;
}

function registerPanel(state) {
  return codePanel({ channel: state.channel || 'email', purpose: 'register', hint: state.hint || '', cooldown: state.cooldown || 0, busy: state.busy });
}

/* --------------------------------- mount --------------------------------- */

export function mount(ctx, root, data) {
  const state = {
    mode: 'password',
    channel: 'email',
    next: data?.next || '',
    config: data?.config || {},
    hint: '',
    hintPurpose: '',
    cooldown: 0,
    cooldownTimer: 0,
    busy: false,
    oauth: null,
    oauthTimer: 0,
    oauthBusy: false,
    prefillAccount: '',
    demoAccounts: Array.isArray(data?.config?.demo_accounts) ? data.config.demo_accounts : [],
  };
  const panelEl = () => root.querySelector('#login-panel');
  const switchEl = () => root.querySelector('#login-switch');
  const errorEl = () => root.querySelector('[data-login-error]');

  function setError(msg) {
    const el = errorEl();
    if (!el) return;
    el.hidden = !msg;
    el.innerHTML = msg ? `${icon('alert-circle', 14)}<span>${esc(msg)}</span>` : '';
  }

  function stopOauth() {
    clearInterval(state.oauthTimer);
    state.oauthTimer = 0;
    state.oauth = null;
  }

  function clearCooldown() {
    clearInterval(state.cooldownTimer);
    state.cooldownTimer = 0;
    state.cooldown = 0;
  }

  function renderSwitch() {
    const el = switchEl();
    if (!el) return;
    if (state.mode === 'register') {
      el.innerHTML = `<span>已经有账号了？</span><button type="button" class="text-link" data-login-tab="password">返回登录</button>`;
    } else {
      el.innerHTML = `<span>第一次来工坊？</span><button type="button" class="text-link" data-login-tab="register">${icon('plus', 13)} 注册新账号</button>`;
    }
  }

  function renderPanel(focus = true) {
    stopOauth();
    clearCooldown();
    const el = panelEl();
    if (!el) return;
    const isOauth = state.mode === 'wechat' || state.mode === 'qq';
    el.innerHTML = `<div class="login-panel__tabs-wrap">${panelTabs(state.mode)}</div>${
      isOauth
        ? oauthPanel(state.mode)
        : state.mode === 'register'
          ? registerPanel(state)
          : state.mode === 'code'
            ? codePanel({ channel: state.channel, purpose: 'login', hint: state.hintPurpose === 'login' ? state.hint : '', cooldown: state.cooldown })
            : passwordPanel({ account: state.prefillAccount, busy: state.busy })
    }`;
    state.prefillAccount = '';
    renderSwitch();
    if (isOauth) startOauth(state.mode);
    if (focus) {
      const target = el.querySelector('input:not([type="hidden"]), button[data-login-tab].is-active');
      if (target && target.focus) {
        try { target.focus({ preventScroll: true }); } catch { /* ignore */ }
      }
    }
    // 保持注册/验证码面板的提示与倒计时（重绘后恢复）
    if (state.mode === 'register' || state.mode === 'code') {
      const hintEl = el.querySelector('[data-code-hint]');
      if (hintEl && state.hint && state.hintPurpose === (state.mode === 'register' ? 'register' : 'login')) {
        hintEl.hidden = false;
        hintEl.innerHTML = `${icon('info', 12)} ${esc(state.hint)}`;
      }
      const sendBtn = el.querySelector('[data-login-send]');
      if (sendBtn && state.cooldown > 0) {
        sendBtn.disabled = true;
        sendBtn.textContent = `${state.cooldown}s 后重发`;
        tickCooldown();
      }
    }
  }

  function tickCooldown() {
    clearInterval(state.cooldownTimer);
    state.cooldownTimer = setInterval(() => {
      state.cooldown -= 1;
      const btn = root.querySelector('[data-login-send]');
      if (state.cooldown <= 0) {
        clearInterval(state.cooldownTimer);
        state.cooldown = 0;
        if (btn) {
          btn.disabled = false;
          btn.textContent = '获取验证码';
        }
        return;
      }
      if (btn) {
        btn.disabled = true;
        btn.textContent = `${state.cooldown}s 后重发`;
      }
    }, 1000);
  }

  function switchMode(mode) {
    if (mode === state.mode && mode !== 'register') return;
    setError('');
    state.mode = mode;
    state.hint = '';
    state.hintPurpose = '';
    if (mode === 'code' || mode === 'register') state.channel = state.channel || 'email';
    renderPanel(true);
  }

  function applyBusy(busy) {
    state.busy = busy;
    const btn = root.querySelector('.login-submit');
    if (btn) {
      btn.disabled = busy;
      const txt = state.mode === 'register' ? '创建账号并进入工坊' : '登录并进入工坊';
      btn.innerHTML = busy ? `${spinner(15)} 正在进入…` : `${txt} ${icon('arrow-right', 15)}`;
    }
  }

  async function afterLogin() {
    try {
      await ctx.loginSuccess(state.next);
    } catch (err) {
      errorToast(err, '登录成功，但进入工坊时遇到问题');
    }
  }

  /* ----------------------------- 验证码发送 ----------------------------- */
  async function handleSendCode(button) {
    setError('');
    const form = root.querySelector('[data-login-form]');
    const targetInput = form?.querySelector('[name="target"]');
    const channel = state.channel || 'email';
    const target = String(targetInput?.value || '').trim();
    if (!target) {
      setError(channel === 'phone' ? '请先填写手机号' : '请先填写邮箱');
      if (targetInput) targetInput.focus();
      return;
    }
    if (channel === 'email' && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(target)) {
      setError('邮箱格式看起来不太对，请检查一下');
      if (targetInput) targetInput.focus();
      return;
    }
    if (channel === 'phone' && !/^1\d{10}$/.test(target)) {
      setError('请填写 11 位手机号');
      if (targetInput) targetInput.focus();
      return;
    }
    const purpose = state.mode === 'register' ? 'register' : 'login';
    const prevText = button.textContent;
    button.disabled = true;
    button.innerHTML = `${spinner(13)} 发送中…`;
    try {
      const res = await sendCode({ channel, target, purpose });
      state.hintPurpose = purpose;
      const dev = res?.dev_code ? String(res.dev_code) : '';
      state.hint = `验证码已发送至 ${res?.target_masked || target}${dev ? `（开发模式验证码：${dev}，已自动填入）` : ''}`;
      const hintEl = root.querySelector('[data-code-hint]');
      if (hintEl) {
        hintEl.hidden = false;
        hintEl.innerHTML = `${icon('info', 12)} ${esc(state.hint)}`;
      }
      if (dev) {
        const codeInput = form?.querySelector('[name="code"]');
        if (codeInput) {
          codeInput.value = dev;
          codeInput.focus();
        }
      }
      state.cooldown = 30;
      tickCooldown();
      toast('验证码已发送', { type: 'success', duration: 2200 });
    } catch (err) {
      errorToast(err, '验证码发送失败');
      button.disabled = false;
      button.textContent = prevText;
      if (err?.status === 429) {
        state.cooldown = 30;
        tickCooldown();
      }
    }
  }

  /* ------------------------------- 表单提交 ------------------------------- */
  async function handleSubmit(form) {
    setError('');
    const kind = form.dataset.loginForm;
    const fd = new FormData(form);
    if (kind === 'code') {
      const channel = state.channel || 'email';
      const target = String(fd.get('target') || '').trim();
      const code = String(fd.get('code') || '').trim();
      if (!target) { setError(channel === 'phone' ? '请填写手机号' : '请填写邮箱'); return; }
      if (!code) { setError('请填写验证码（沙箱里点「获取验证码」会自动填入）'); return; }
      applyBusy(true);
      try {
        await loginCode({ channel, target, code });
        toast('登录成功，正在铺开纸面…', { type: 'success', duration: 2200 });
        await afterLogin();
      } catch (err) {
        applyBusy(false);
        setError(err?.message || '验证码登录失败');
        if (err?.status === 429) toast('请求有点频繁，请稍后再试', { type: 'error' });
      }
      return;
    }
    if (kind === 'password') {
      const account = String(fd.get('account') || '').trim();
      const password = String(fd.get('password') || '');
      if (!account || !password) { setError('请填写账号与密码'); return; }
      applyBusy(true);
      try {
        await loginPassword(account, password);
        toast('登录成功，正在铺开纸面…', { type: 'success', duration: 2200 });
        await afterLogin();
      } catch (err) {
        applyBusy(false);
        setError(err?.message || '账号或密码不正确');
      }
      return;
    }
    if (kind === 'register') {
      const name = String(fd.get('name') || '').trim();
      const channel = state.channel || 'email';
      const target = String(fd.get('target') || '').trim();
      const code = String(fd.get('code') || '').trim();
      const password = String(fd.get('password') || '');
      const password2 = String(fd.get('password2') || '');
      if (!name) { setError('请填写昵称'); return; }
      if (!target) { setError(channel === 'phone' ? '请填写手机号' : '请填写邮箱'); return; }
      if (!code) { setError('请填写验证码'); return; }
      if (password.length < 8) { setError('密码至少 8 位，建议包含字母与数字'); return; }
      if (password !== password2) { setError('两次输入的密码不一致'); return; }
      applyBusy(true);
      try {
        const payload = { name, password, code, channel, target };
        if (channel === 'email') payload.email = target;
        else payload.phone = target;
        await registerAccount(payload);
        toast('账号已创建，欢迎来到工坊', { type: 'success', duration: 2400 });
        await afterLogin();
      } catch (err) {
        applyBusy(false);
        setError(err?.message || '注册失败，请检查填写内容');
      }
    }
  }

  /* ------------------------------- 演示账号 ------------------------------- */
  async function handleDemo(index) {
    const d = state.demoAccounts[Number(index)];
    if (!d) return;
    setError('');
    const card = root.querySelector(`[data-login-demo="${index}"]`);
    if (card) card.classList.add('is-busy');
    try {
      await loginPassword(d.email || d.phone, d.password || DEMO_PASSWORD);
      toast(`已以「${d.label || d.email}」身份进入工坊`, { type: 'success', duration: 2200 });
      await afterLogin();
    } catch (err) {
      if (card) card.classList.remove('is-busy');
      errorToast(err, '演示账号登录失败');
    }
  }

  /* -------------------------------- 扫码登录 -------------------------------- */
  async function startOauth(provider) {
    stopOauth();
    state.oauthBusy = false;
    const qrEl = root.querySelector('[data-oauth-qr]');
    const statusEl = root.querySelector('[data-oauth-status]');
    const confirmBtn = root.querySelector('[data-login-oauth-confirm]');
    const hintEl = root.querySelector('[data-oauth-hint]');
    if (qrEl) qrEl.innerHTML = `<div class="login-qr__loading">${spinner(22)}<span>正在生成二维码…</span></div>`;
    try {
      const res = await oauthStart(provider);
      if (!res || !res.state) throw new Error('未能创建扫码会话');
      state.oauth = { provider, state: res.state, sandbox: !!res.sandbox, pollMs: Math.max(900, Number(res.poll_after_ms) || 1500), qrSvg: res.qr_svg || '' };
      if (qrEl) {
        const src = isSvgDataUrl(res.qr_svg) || /^data:image\/svg\+xml/.test(String(res.qr_svg || '')) ? res.qr_svg : '';
        qrEl.innerHTML = src
          ? `<img class="login-qr__img" src="${esc(src)}" alt="${provider === 'wechat' ? '微信' : 'QQ'}扫码登录二维码" width="188" height="188">`
          : `<div class="login-qr__missing">${icon('qr', 40)}<span>二维码暂不可用，请点击刷新</span></div>`;
      }
      if (confirmBtn) confirmBtn.hidden = !(res.sandbox || state.config?.sandbox);
      if (hintEl) {
        hintEl.innerHTML = res.sandbox
          ? `${icon('info', 12)} 当前离线沙箱：点击「模拟扫码确认」即可完成${provider === 'wechat' ? '微信' : 'QQ'}登录。`
          : `${icon('info', 12)} 也可在手机上确认；若页面未自动跳转，请稍候或刷新二维码。`;
      }
      if (statusEl) statusEl.innerHTML = `${icon('clock', 13)}<span>等待扫码…</span>`;
      const poll = async () => {
        if (!state.oauth || state.oauth.state !== res.state) return;
        try {
          const p = await oauthPoll(res.state);
          if (!state.oauth || state.oauth.state !== res.state) return;
          if (p?.status === 'confirmed') {
            stopOauth();
            if (statusEl) statusEl.innerHTML = `${icon('check-circle', 13)}<span>已确认，正在进入工坊…</span>`;
            const exchanged = await oauthExchange(res.state);
            if (exchanged) {
              toast('扫码登录成功', { type: 'success', duration: 2200 });
              await afterLogin();
            }
            return;
          }
          if (p?.status === 'expired') {
            stopOauth();
            if (statusEl) statusEl.innerHTML = `${icon('alert-circle', 13)}<span>二维码已过期，请刷新</span>`;
            if (confirmBtn) confirmBtn.hidden = true;
            if (qrEl) qrEl.classList.add('is-expired');
            return;
          }
          if (statusEl && !/已确认/.test(statusEl.textContent)) statusEl.innerHTML = `${icon('clock', 13)}<span>等待扫码…</span>`;
        } catch (err) {
          if (err?.status === 410 || err?.status === 404) {
            stopOauth();
            if (statusEl) statusEl.innerHTML = `${icon('alert-circle', 13)}<span>二维码已过期，请刷新</span>`;
            return;
          }
          // 网络抖动：继续轮询
          void err;
        }
      };
      state.oauthTimer = setInterval(poll, state.oauth.pollMs || 1500);
      void poll;
    } catch (err) {
      if (qrEl) qrEl.innerHTML = `<div class="login-qr__missing">${icon('alert-circle', 30)}<span>${esc(err?.message || '二维码生成失败')}</span></div>`;
      if (statusEl) statusEl.innerHTML = `${icon('alert-circle', 13)}<span>无法获取二维码</span>`;
      if (hintEl) hintEl.innerHTML = `${icon('info', 12)} 可以刷新重试，或改用密码 / 验证码登录。`;
    }
  }

  async function handleOauthConfirm() {
    if (!state.oauth || state.oauthBusy) return;
    const { provider, state: oauthState } = state.oauth;
    state.oauthBusy = true;
    const btn = root.querySelector('[data-login-oauth-confirm]');
    if (btn) { btn.disabled = true; btn.innerHTML = `${spinner(13)} 正在确认…`; }
    try {
      await oauthSandboxConfirm(oauthState);
      const statusEl = root.querySelector('[data-oauth-status]');
      if (statusEl) statusEl.innerHTML = `${icon('check-circle', 13)}<span>已模拟确认，正在登录…</span>`;
      // 立即轮询一次，加速完成
      try {
        const p = await oauthPoll(oauthState);
        if (p?.status === 'confirmed') {
          stopOauth();
          await oauthExchange(oauthState);
          toast(`${provider === 'wechat' ? '微信' : 'QQ'}扫码登录成功`, { type: 'success', duration: 2200 });
          await afterLogin();
          return;
        }
      } catch { /* 让定时轮询继续 */ }
      state.oauthBusy = false;
      if (state.oauth && state.oauth.state === oauthState) {
        // 轮询会继续；让按钮恢复（若尚未跳转）
        setTimeout(() => {
          const b = root.querySelector('[data-login-oauth-confirm]');
          if (b && state.oauth && state.oauth.state === oauthState) {
            b.disabled = false;
            b.innerHTML = `${icon('check', 14)} 模拟扫码确认（沙箱）`;
          }
        }, 600);
      }
    } catch (err) {
      state.oauthBusy = false;
      const b = root.querySelector('[data-login-oauth-confirm]');
      if (b) { b.disabled = false; b.innerHTML = `${icon('check', 14)} 模拟扫码确认（沙箱）`; }
      errorToast(err, '模拟确认失败，请刷新二维码重试');
    }
  }

  /* -------------------------------- 事件委托 -------------------------------- */
  const onClick = async (ev) => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const tab = target.closest('[data-login-tab]');
    if (tab) {
      ev.preventDefault();
      switchMode(tab.dataset.loginTab || 'password');
      return;
    }
    const demo = target.closest('[data-login-demo]');
    if (demo) {
      ev.preventDefault();
      await handleDemo(demo.dataset.loginDemo);
      return;
    }
    const channelBtn = target.closest('[data-login-channel]');
    if (channelBtn) {
      ev.preventDefault();
      const channel = channelBtn.dataset.loginChannel || 'email';
      if (channel === state.channel) return;
      state.channel = channel;
      const form = root.querySelector('[data-login-form]');
      const targetInput = form?.querySelector('[name="target"]');
      const keep = targetInput?.value || '';
      const codeInput = form?.querySelector('[name="code"]');
      const keepCode = codeInput?.value || '';
      const isRegister = state.mode === 'register';
      const panel = panelEl();
      if (panel) {
        panel.innerHTML = `<div class="login-panel__tabs-wrap">${panelTabs(state.mode)}</div>${isRegister ? registerPanel(state) : codePanel({ channel, purpose: 'login', hint: state.hintPurpose === 'login' ? state.hint : '', cooldown: state.cooldown })}`;
        const form2 = root.querySelector('[data-login-form]');
        const t2 = form2?.querySelector('[name="target"]');
        if (t2) { t2.value = keep; t2.focus(); }
        const c2 = form2?.querySelector('[name="code"]');
        if (c2) c2.value = keepCode;
        if (state.cooldown > 0) tickCooldown();
      }
      return;
    }
    const sendBtn = target.closest('[data-login-send]');
    if (sendBtn) {
      ev.preventDefault();
      await handleSendCode(sendBtn);
      return;
    }
    const confirmBtn = target.closest('[data-login-oauth-confirm]');
    if (confirmBtn) {
      ev.preventDefault();
      await handleOauthConfirm();
      return;
    }
    const refreshBtn = target.closest('[data-login-oauth-refresh]');
    if (refreshBtn) {
      ev.preventDefault();
      if (state.mode === 'wechat' || state.mode === 'qq') startOauth(state.mode);
      return;
    }
  };

  const onSubmit = async (ev) => {
    const form = ev.target.closest('[data-login-form]');
    if (!form) return;
    ev.preventDefault();
    if (state.busy) return;
    await handleSubmit(form);
  };

  const onKey = (ev) => {
    if (ev.key === 'Enter' && ev.target instanceof Element) {
      const form = ev.target.closest('[data-login-form]');
      if (form && ev.target.tagName !== 'BUTTON') {
        // 让浏览器原生提交即可
      }
    }
  };

  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit);
  root.addEventListener('keydown', onKey);

  // 默认：有演示账号时可先走密码登录；记住上一次成功方式
  renderPanel(true);

  // 清理：离开登录页时停止轮询
  return () => {
    stopOauth();
    clearCooldown();
    root.removeEventListener('click', onClick);
    root.removeEventListener('submit', onSubmit);
    root.removeEventListener('keydown', onKey);
  };
}

export function unmount() {
  /* 轮询在 mount 返回的清理函数中停止；由 app 在切换路由时调用 */
}

export { DEMO_PASSWORD };
