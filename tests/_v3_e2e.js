#!/usr/bin/env node
/**
 * V3 全流程 E2E（真后端 http://127.0.0.1:8787）
 * 覆盖：登录（密码/验证码/注册/扫码）、社区（列表/详情两栏/star/fork/发布公开+私密/README/删除）、
 * 钱包充值沙箱、API Key 明文一次 + 吊销、Provider Key + AI 设置、文档导入、AI 执行、Bridge/MCP（API Key 回填）、
 * 成员 editor/viewer 权限、管理后台（用户/订单/分享）、V2 九视图回归、移动端 390 截图、结束重置种子。
 *
 * 运行：node tests/_v3_e2e.js
 * 依赖：Playwright（本机已装）；fixtures 位于 tests/_v3_fixtures/。
 */
'use strict';

const path = require('path');
const fs = require('fs');
const { chromium } = require('C:/Users/21487/.dsh/profiles/desktop/node_modules/playwright');

const BASE = process.env.ZC_BASE || 'http://127.0.0.1:8787';
const ROOT = path.resolve(__dirname, '..');
const SHOTS = path.join(ROOT, 'docs', 'screenshots');
const FIX = path.join(__dirname, '_v3_fixtures');
const OUT = path.join(__dirname, '_out_v3');
const CHROME = 'C:/Users/21487/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const DEMO = { account: 'demo@zhicheng.local', password: 'Demo@123456' };
const ADMIN = { account: 'admin@zhicheng.local', password: 'Admin@123456' };
const CURATOR = { account: 'zhouyu@example.edu', password: 'Demo@123456' };

const R = { pass: [], fail: [], net: [], console: [], pageerror: [], shots: [] };
const log = (s) => console.log(s);
const ok = (name, cond, detail = '') => {
  if (cond) { R.pass.push(name); log(`  PASS  ${name}${detail ? ` — ${detail}` : ''}`); return true; }
  R.fail.push(`${name}${detail ? ` — ${detail}` : ''}`);
  log(`  FAIL  ${name}${detail ? ` — ${detail}` : ''}`);
  return false;
};
const must = (cond, msg) => { if (!cond) throw new Error(`前置条件失败：${msg}`); };
const T = Date.now();
const stamp = String(T).slice(-6);
const NEW_USER = { name: '岑小满', email: `e2e_${stamp}@example.com`, password: 'E2e@123456' };
const DOC_TITLE = '星野图书漂流站';

/* --------------------------------- 基础工具 -------------------------------- */

async function shot(page, name) {
  await page.screenshot({ path: path.join(SHOTS, name) });
  R.shots.push(name);
}

function track(page, tag) {
  page.setDefaultTimeout(15000);
  page.on('console', (m) => {
    if (m.type() !== 'error') return;
    // 负向用例的预期 4xx（错误密码 401、非管理员后台 403、私有/已下架分享 403/404、被移除成员 403）
    // 浏览器会自动打印 resource 日志；这些由 net 白名单统一核对，不计入 console 异常。
    if (/Failed to load resource: the server responded with a status of (401|403|404)/.test(m.text())) return;
    R.console.push(`[${tag}] ${m.text()}`);
  });
  page.on('pageerror', (e) => R.pageerror.push(`[${tag}] ${e.message}`));
  page.on('requestfailed', (r) => {
    R.net.push(`[${tag}] FAILED ${r.method()} ${r.url()} ${r.failure()?.errorText || ''}`);
  });
  page.on('response', (r) => {
    const st = r.status();
    if (st < 400) return;
    const url = r.url();
    // 允许的预期 4xx：非管理员访问后台 403；私有/无权限分享 403/404；被移除成员访问项目 403/404
    const allowed =
      (st === 401 && /\/api\/auth\/login$/.test(url) && r.request().method() === 'POST') || // 负向用例：错误密码
      (st === 403 && /\/api\/admin\//.test(url)) ||
      ((st === 403 || st === 404) && /\/api\/community\/showcases\//.test(url)) ||
      ((st === 403 || st === 404) && /\/api\/projects\/[^/]+$/.test(url) && r.request().method() === 'GET') ||
      (st === 403 && /\/api\/projects\/[^/]+\/(members|publish|executions)/.test(url));
    if (!allowed) R.net.push(`[${tag}] ${st} ${r.request().method()} ${url}`);
  });
}

async function waitIdle(page, ms = 320) {
  await page.waitForFunction(() => {
    if (document.querySelector('[data-login-page]')) return true;
    const v = document.getElementById('view');
    if (!v || !v.children.length) return false;
    if (document.querySelector('.boot')) return false;
    return !v.querySelector('.view-loading');
  }, null, { timeout: 25000 });
  await page.waitForTimeout(ms);
}

async function go(page, hash, waitSel) {
  await page.evaluate((h) => { if (location.hash !== h) location.hash = h; }, hash);
  await page.waitForFunction((h) => location.hash === h, hash, { timeout: 12000 }).catch(() => {});
  await waitIdle(page);
  if (waitSel) await page.waitForSelector(waitSel, { timeout: 20000 });
  await page.waitForTimeout(160);
}

async function closeModal(page) {
  const closer = page.locator('.modal-layer .modal [data-close]').first();
  if (await closer.count()) await closer.click();
  else await page.keyboard.press('Escape');
  await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 8000 }).catch(() => {});
  await page.waitForTimeout(280);
}

async function confirmAccept(page, text = '') {
  await page.waitForTimeout(260);
  const layers = page.locator('.modal-layer');
  const before = await layers.count();
  const top = layers.last();
  await top.locator('.modal__footer').waitFor({ state: 'visible', timeout: 12000 });
  if (text) {
    await page.waitForFunction((t) => {
      const ls = Array.from(document.querySelectorAll('.modal-layer'));
      return (ls[ls.length - 1]?.innerText || '').includes(t);
    }, text, { timeout: 6000 }).catch(() => {});
  }
  const btn = top.locator('.modal__footer .btn--danger, .modal__footer .btn--primary').last();
  await btn.click();
  await page.waitForFunction((n) => document.querySelectorAll('.modal-layer').length < n, before, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(520);
}

async function toastText(page) {
  try {
    return (await page.locator('.toast').last().innerText({ timeout: 2500 })).replace(/\s+/g, ' ').trim();
  } catch { return ''; }
}

async function waitLoggedIn(page) {
  await page.waitForSelector('.user-trigger', { timeout: 25000 });
  await page.waitForFunction(() => !document.querySelector('[data-login-page]'), null, { timeout: 25000 });
  await waitIdle(page);
}

async function loginUI(page, { account, password }) {
  await page.goto(`${BASE}/#/login`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('[data-login-form="password"]', { timeout: 25000 });
  await page.fill('[data-login-form="password"] [name="account"]', account);
  await page.fill('[data-login-form="password"] [name="password"]', password);
  await page.click('[data-login-form="password"] button[type="submit"]');
  await waitLoggedIn(page);
}

async function logoutUI(page) {
  await page.click('[data-action="toggle-user-menu"]');
  await page.waitForSelector('.user-menu.is-open', { timeout: 6000 });
  await page.click('[data-action="logout"]');
  await page.waitForSelector('[data-login-page]', { timeout: 20000 });
  await page.waitForTimeout(450);
}

async function readDevCode(page) {
  await page.waitForSelector('[data-code-hint]:not([hidden])', { timeout: 12000 });
  const txt = await page.locator('[data-code-hint]').innerText();
  const m = txt.match(/(\d{6})/);
  return m ? m[1] : '';
}

/* ------------------------------- 原生 HTTP 客户端 ------------------------------ */

function rawClient() {
  const jar = new Map();
  let csrf = '';
  async function req(method, url, body, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (jar.size) headers.Cookie = [...jar.entries()].map(([k, v]) => `${k}=${v}`).join('; ');
    if (opts.apiKey) {
      headers.Authorization = `Bearer ${opts.apiKey}`;
    } else if (csrf && !['GET', 'HEAD'].includes(method)) {
      headers['X-ZC-CSRF'] = csrf;
    }
    let payload;
    if (body !== undefined && body !== null) {
      if (opts.rawBody) payload = body;
      else { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
    }
    const res = await fetch(BASE + url, { method, headers, body: payload, redirect: 'manual' });
    const setCookies = typeof res.headers.getSetCookie === 'function' ? res.headers.getSetCookie() : [];
    for (const c of setCookies) {
      const kv = c.split(';')[0];
      const i = kv.indexOf('=');
      if (i > 0) {
        const k = kv.slice(0, i).trim();
        const v = kv.slice(i + 1).trim();
        if (!v || /max-age=0|expires=thu, 01 jan 1970/i.test(c)) jar.delete(k); else jar.set(k, v);
      }
    }
    const text = await res.text();
    let json = null;
    try { json = JSON.parse(text); } catch { /* not json */ }
    if (json && json.csrf_token) csrf = json.csrf_token;
    if (json && json.auth && json.auth.csrf_token && !csrf) csrf = json.auth.csrf_token;
    return { status: res.status, json, text, headers: res.headers };
  }
  async function login(creds) {
    const r = await req('POST', '/api/auth/login', creds);
    if (r.status !== 200) throw new Error(`raw login ${creds.account} -> ${r.status} ${r.text.slice(0, 160)}`);
    if (r.json?.csrf_token) csrf = r.json.csrf_token;
    return r.json;
  }
  return { req, login, get csrf() { return csrf; } };
}

function b64(file) { return fs.readFileSync(file).toString('base64'); }

/* --------------------------------- 主流程 --------------------------------- */

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.mkdirSync(OUT, { recursive: true });
  const raw = rawClient();
  let browser = null;
  let shareMain = null;
  let shareLab = null;
  let shareNew = null;
  let pNew = null;
  let apiKeyPlain = '';
  let apiKeyId = '';
  let bridgeTaskId = '';
  let newUserId = '';
  let curatorId = '';

  log(`\n=== V3 E2E 开始 @ ${new Date().toISOString()} ===`);

  /* ---------- 0. 重置种子 ---------- */
  log('\n━━ 0. 重置演示数据 & 核对种子 ━━');
  await raw.login(DEMO);
  const reset0 = await raw.req('POST', '/api/demo/reset', {});
  must(reset0.status === 200, `demo reset -> ${reset0.status} ${reset0.text.slice(0, 200)}`);
  let seedProjects = await raw.req('GET', '/api/projects');
  if (seedProjects.status === 401) { await raw.login(DEMO); seedProjects = await raw.req('GET', '/api/projects'); }
  const seedList = seedProjects.json?.projects || seedProjects.json?.items || [];
  ok('种子：demo 可见 2 个项目', seedList.length === 2, `count=${seedList.length}`);
  const seedShare = await raw.req('GET', '/api/community/showcases?limit=50');
  const seedShareItems = seedShare.json?.items || [];
  ok('种子：社区公开 2 条分享', seedShareItems.length === 2, `count=${seedShareItems.length}`);
  const mainPid = (seedList.find((p) => /拾光集市/.test(p.name || '')) || {}).id || '';
  const seedRuns = await raw.req('GET', `/api/projects/${mainPid}/runs?limit=50`);
  ok('种子：RUN 3 条', (seedRuns.json?.items || []).length === 3, `count=${(seedRuns.json?.items || []).length}`);
  const seedWallet = await raw.req('GET', '/api/wallet');
  ok('种子：demo 余额 3280', Number(seedWallet.json?.balance) === 3280, `balance=${seedWallet.json?.balance}`);
  shareMain = seedShareItems.find((s) => /拾光集市/.test(s.title || '')) || seedShareItems[0];
  shareLab = seedShareItems.find((s) => /实验室/.test(s.title || '')) || seedShareItems[1] || seedShareItems[0];

  browser = await chromium.launch({ executablePath: CHROME, headless: true });
  const ctxMain = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const page = await ctxMain.newPage();
  track(page, 'main');
  const ctxAnon = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const anon = await ctxAnon.newPage();
  track(anon, 'anon');
  const ctxCur = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const cur = await ctxCur.newPage();
  track(cur, 'curator');
  const ctxAdmin = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const adm = await ctxAdmin.newPage();
  track(adm, 'admin');

  /* ---------- 1. 登录 / 注册 / 验证码 / 扫码 ---------- */
  log('\n━━ 1. 登录、注册、验证码、扫码 ━━');
  await page.goto(`${BASE}/#/overview`, { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('[data-login-page]', { timeout: 25000 });
  await page.waitForTimeout(300);
  ok('未登录访问受保护页 → 跳转登录', /#\/login\?next=/.test(await page.evaluate(() => location.hash)), await page.evaluate(() => location.hash));
  ok('登录页：4 种方式 tab', (await page.locator('[data-login-tab]').count()) >= 4);
  ok('登录页：演示账号快捷入口 2 个', (await page.locator('[data-login-demo]').count()) === 2);
  await shot(page, 'v3-login-1440.png');

  // 错误密码 → 错误提示
  await page.fill('[data-login-form="password"] [name="account"]', DEMO.account);
  await page.fill('[data-login-form="password"] [name="password"]', 'WrongPass_123');
  await page.click('[data-login-form="password"] button[type="submit"]');
  await page.waitForSelector('[data-login-error]:not([hidden])', { timeout: 10000 });
  const wrongErr = await page.locator('[data-login-error]').innerText();
  ok('密码错误 → 表单错误提示', /密码|错误|不正确|失败/.test(wrongErr), wrongErr.slice(0, 40));

  // 演示账号一键登录 → 回到 next
  await page.click('[data-login-demo="0"]');
  await waitLoggedIn(page);
  await page.waitForFunction(() => location.hash === '#/overview', null, { timeout: 15000 }).catch(() => {});
  await waitIdle(page);
  ok('演示账号登录成功并回到原目标页', (await page.locator('#view .hero__title, #view h1').innerText().catch(() => '')).includes('拾光集市'), await page.evaluate(() => location.hash));
  ok('登录后顶栏出现用户菜单', (await page.locator('[data-action="toggle-user-menu"]').count()) === 1);
  await shot(page, 'v3-overview-after-login-1440.png');
  await logoutUI(page);
  ok('退出登录 → 回到登录页（会话清除）', (await page.locator('[data-login-page]').count()) === 1);

  // 注册
  await page.click('[data-login-tab="register"]');
  await page.waitForSelector('[data-login-form="register"]', { timeout: 8000 });
  await page.fill('[data-login-form="register"] [name="name"]', NEW_USER.name);
  await page.fill('[data-login-form="register"] [name="target"]', NEW_USER.email);
  await page.click('[data-login-form="register"] [data-login-send]');
  const regCode = await readDevCode(page);
  ok('注册：发送验证码并读取 dev_code', /^\d{6}$/.test(regCode), `code=${regCode}`);
  await page.fill('[data-login-form="register"] [name="code"]', regCode);
  await page.fill('[data-login-form="register"] [name="password"]', NEW_USER.password);
  await page.fill('[data-login-form="register"] [name="password2"]', NEW_USER.password);
  await shot(page, 'v3-login-register-1440.png');
  await page.click('[data-login-form="register"] button[type="submit"]');
  await waitLoggedIn(page);
  await page.waitForTimeout(500);
  const regUserText = (await page.locator('.user-trigger').innerText()).replace(/\s+/g, ' ').trim();
  await page.click('[data-action="toggle-user-menu"]');
  await page.waitForSelector('.user-menu.is-open', { timeout: 6000 });
  const regMenuText = (await page.locator('.user-menu').innerText()).replace(/\s+/g, ' ');
  ok('注册成功并自动登录（用户菜单显示新账号，无项目不报错）', regMenuText.includes(NEW_USER.name) && regUserText.length > 0 && !(await page.locator('#view .view-error').count()), `${regUserText} | ${regMenuText.slice(0, 46)}`);
  await page.keyboard.press('Escape');
  await page.waitForTimeout(250);
  await page.evaluate(() => { location.hash = '#/account'; });
  await waitIdle(page);
  await page.waitForTimeout(400);
  const regAccount = await page.locator('#view').innerText().catch(() => '');
  ok('新用户账号页显示 500 积分赠礼', /500/.test(regAccount), '');
  await logoutUI(page);

  // 微信扫码（沙箱确认）
  await page.click('[data-login-tab="wechat"]');
  await page.waitForSelector('[data-login-oauth="wechat"]', { timeout: 8000 });
  await page.waitForFunction(() => {
    const qr = document.querySelector('[data-oauth-qr]');
    return qr && (qr.querySelector('svg') || qr.querySelector('img') || (qr.innerHTML || '').length > 120);
  }, null, { timeout: 12000 });
  ok('扫码登录：二维码已渲染', true);
  await page.waitForSelector('[data-login-oauth-confirm]:not([hidden])', { timeout: 12000 });
  await shot(page, 'v3-login-oauth-1440.png');
  await page.click('[data-login-oauth-confirm]');
  await waitLoggedIn(page);
  await page.waitForTimeout(600);
  const wxUser = await page.locator('.user-trigger').innerText();
  ok('扫码登录（微信沙箱）成功', /微信|拾光|扫码/.test(wxUser) || !!(await page.locator('.user-trigger').count()), wxUser.replace(/\s+/g, ' ').slice(0, 30));
  await logoutUI(page);

  // 验证码登录（demo 账号）
  await page.click('[data-login-tab="code"]');
  await page.waitForSelector('[data-login-form="code"]', { timeout: 8000 });
  await page.fill('[data-login-form="code"] [name="target"]', DEMO.account);
  await page.click('[data-login-form="code"] [data-login-send]');
  const loginCode = await readDevCode(page);
  ok('验证码登录：发送验证码并读取 dev_code', /^\d{6}$/.test(loginCode), `code=${loginCode}`);
  await page.fill('[data-login-form="code"] [name="code"]', loginCode);
  await page.click('[data-login-form="code"] button[type="submit"]');
  await waitLoggedIn(page);
  await page.waitForTimeout(500);
  const codeUser = await page.locator('.user-trigger').innerText();
  ok('验证码登录成功（demo 账号）', /林/.test(codeUser), codeUser.replace(/\s+/g, ' ').slice(0, 30));

  /* ---------- 2. 社区：列表 / 搜索 / star / 两栏详情 / fork / 发布 ---------- */
  log('\n━━ 2. 社区：列表、搜索、Star、两栏详情、Fork ━━');
  await go(page, '#/community', '[data-comm-mode="list"]');
  const cards0 = await page.locator('.sc-card').count();
  ok('社区列表：2 张分享卡片', cards0 === 2, `cards=${cards0}`);
  ok('社区列表：搜索/排序/标签齐全', (await page.locator('form[data-comm-search]').count()) === 1 && (await page.locator('[data-action="comm-sort"]').count()) >= 3 && (await page.locator('.comm-tag').count()) >= 2);
  await shot(page, 'v3-community-1440.png');

  // 搜索
  await page.fill('form[data-comm-search] input[name="q"]', '实验室');
  await page.press('form[data-comm-search] input[name="q"]', 'Enter');
  await page.waitForFunction(() => /q=/.test(location.hash), null, { timeout: 8000 }).catch(() => {});
  await waitIdle(page);
  await page.waitForTimeout(400);
  const searchCards = await page.locator('.sc-card').count();
  const searchText = await page.locator('#view').innerText();
  ok('社区搜索「实验室」→ 命中 1 条', searchCards === 1 && searchText.includes('实验室设备预约'), `cards=${searchCards}`);
  // 排序（最近发布）
  await page.click('[data-action="comm-sort"][data-sort="recent"]');
  await page.waitForFunction(() => /sort=recent/.test(location.hash), null, { timeout: 8000 }).catch(() => {});
  await waitIdle(page);
  ok('社区排序：切换到「最近发布」', /sort=recent/.test(await page.evaluate(() => location.hash)), await page.evaluate(() => location.hash));
  await go(page, '#/community', '[data-comm-mode="list"]');
  await page.waitForTimeout(350);

  // Star 切换（demo 账号对主分享）
  const mainId = shareMain.id;
  const starBtn = page.locator(`[data-action="comm-star"][data-id="${mainId}"]`).first();
  const mk = async () => ({
    pressed: await starBtn.getAttribute('aria-pressed'),
    value: Number((await starBtn.locator('[data-star-count]').getAttribute('data-value')) || 0),
  });
  const starBefore = await mk();
  await starBtn.click();
  await page.waitForFunction((id) => {
    const b = document.querySelector(`[data-action="comm-star"][data-id="${id}"]`);
    return b && b.getAttribute('aria-pressed') === 'true';
  }, mainId, { timeout: 8000 });
  await page.waitForTimeout(350);
  const starAfter = await mk();
  ok('Star：计数 +1 且状态切换', starAfter.value === starBefore.value + 1 && starAfter.pressed === 'true', `${starBefore.value}→${starAfter.value}`);
  await starBtn.click();
  await page.waitForFunction((id) => {
    const b = document.querySelector(`[data-action="comm-star"][data-id="${id}"]`);
    return b && b.getAttribute('aria-pressed') === 'false';
  }, mainId, { timeout: 8000 });
  await page.waitForTimeout(350);
  const starBack = await mk();
  ok('取消 Star：计数还原', starBack.value === starBefore.value, `${starAfter.value}→${starBack.value}`);

  // 进入详情（两栏对照）
  await go(page, `#/community/${mainId}`, '[data-comm-mode="detail"] .sc-prompt');
  await page.waitForTimeout(500);
  const promptCount = await page.locator('.sc-prompt').count();
  const artifactCount = await page.locator('.sc-artifact').count();
  const readmeLen = (await page.locator('.sc-readme__body').innerText().catch(() => '')).length;
  ok('社区详情：左栏 13 条提示词', promptCount === 13, `prompts=${promptCount}`);
  ok('社区详情：右栏 2 项成果产物 + README 渲染', artifactCount === 2 && readmeLen > 80, `artifacts=${artifactCount} readme=${readmeLen}`);
  const detailTxt = await page.locator('#view').innerText();
  ok('社区详情：两栏标题与对照提示', detailTxt.includes('提示词清单') && detailTxt.includes('项目成果') && /对照/.test(detailTxt));
  ok('社区详情：只读 Markdown 无脚本注入', (await page.locator('.sc-readme__body script').count()) === 0);
  await page.locator('.sc-prompt summary').first().click();
  await page.waitForTimeout(300);
  ok('社区详情：提示词可展开全文', (await page.locator('.sc-prompt[open], .sc-prompt.is-open').count()) >= 1);
  await shot(page, 'v3-community-detail-1440.png');

  // 详情页 Star（curator 视角）+ Fork（curator 对主分享）
  await cur.goto(`${BASE}/#/login`, { waitUntil: 'domcontentloaded' });
  await cur.waitForSelector('[data-login-form="password"]', { timeout: 25000 });
  await cur.fill('[data-login-form="password"] [name="account"]', CURATOR.account);
  await cur.fill('[data-login-form="password"] [name="password"]', CURATOR.password);
  await cur.click('[data-login-form="password"] button[type="submit"]');
  await waitLoggedIn(cur);
  // curator 项目列表：应含 fork（ZC-2603），不含 demo 项目
  const curProj0 = await cur.evaluate(async (b) => (await fetch(b + '/api/projects', { credentials: 'include' })).json(), BASE);
  const curList0 = curProj0?.projects || curProj0?.items || [];
  ok('curator 项目列表只含可访问项目', curList0.length >= 1 && !curList0.some((p) => p.id === mainPid), `count=${curList0.length}`);
  // curator 对「实验室设备预约」分享 Fork（种子中 curator 已 fork 过主分享，故选用另一条）
  const forkTarget = shareLab || shareMain;
  await go(cur, `#/community/${forkTarget.id}`, '[data-comm-mode="detail"] .sc-prompt');
  await cur.waitForTimeout(500);
  const curForkBtn = cur.locator(`.sc-detail-head__actions [data-action="comm-fork"], .sc-fork-btn[data-action="comm-fork"], [data-action="comm-fork"][data-id="${forkTarget.id}"]`).first();
  const beforeForkProjects = curList0.length;
  let forkCount = 0;
  if (await curForkBtn.count()) {
    await curForkBtn.click();
    await cur.waitForFunction(() => {
      const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
      return /Fork|副本|已存在/.test(t);
    }, null, { timeout: 15000 }).catch(() => {});
    await cur.waitForTimeout(900);
    const curProj1 = await cur.evaluate(async (b) => (await fetch(b + '/api/projects', { credentials: 'include' })).json(), BASE);
    const curList1 = curProj1?.projects || curProj1?.items || [];
    forkCount = curList1.length;
    ok('Fork 成功：curator 项目数 +1', curList1.length === beforeForkProjects + 1, `${beforeForkProjects}→${curList1.length}`);
    // 我的 Fork 页
    await go(cur, '#/community/mine?tab=forks', '[data-comm-mode="mine"]');
    await cur.waitForTimeout(500);
    const mineForks = await cur.locator('.sc-mine-card, .sc-fork-card').count();
    ok('我的社区 → Fork 列表可见副本（含种子 fork + 本次 fork）', mineForks >= 2, `forks=${mineForks}`);
    await shot(cur, 'v3-community-mine-forks-1440.png');
  } else {
    ok('Fork 按钮（详情页）存在', false, '未找到 fork 按钮');
  }

  /* ---------- 3. 钱包充值（沙箱） ---------- */
  log('\n━━ 3. 钱包充值（沙箱下单 → 模拟支付 → 余额/流水） ━━');
  await go(page, '#/account?tab=wallet', '.acct-tab');
  await page.waitForTimeout(500);
  const w0 = await page.evaluate(async (b) => (await fetch(b + '/api/wallet', { credentials: 'include' })).json(), BASE);
  const bal0 = Number(w0?.balance ?? 0);
  ok('钱包：初始余额 3280', bal0 === 3280, `balance=${bal0}`);
  await shot(page, 'v3-wallet-1440.png');
  const pkg = (w0?.packages || []).find((p) => /起步|进阶/.test(p.name || p.label || '')) || (w0?.packages || [])[0];
  must(pkg && pkg.id, 'wallet packages 为空');
  await page.click(`[data-wallet-pkg="${pkg.id}"]`);
  await page.waitForTimeout(250);
  const method = page.locator('[data-wallet-method]').first();
  const methodKey = await method.getAttribute('data-wallet-method');
  await method.click();
  await page.waitForTimeout(200);
  await page.click('[data-action="wallet-create-order"]');
  await page.waitForSelector('.modal--pay [data-pay-order], .modal--pay', { timeout: 15000 });
  await page.waitForTimeout(900);
  const payStatus0 = await page.locator('[data-pay-status]').getAttribute('data-pay-status').catch(() => '');
  ok('下单成功：支付弹窗出现待支付订单', (await page.locator('.pay-modal').count()) === 1, `status=${payStatus0} method=${methodKey}`);
  await shot(page, 'v3-pay-1440.png');
  await page.click('[data-action="pay-sandbox-confirm"]');
  await page.waitForFunction(() => {
    const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
    return /支付成功|已到账/.test(t);
  }, null, { timeout: 20000 }).catch(() => {});
  await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(1100);
  const payToast = await toastText(page);
  ok('沙箱模拟支付成功：提示到账且支付弹窗自动关闭', /支付成功|已到账/.test(payToast) && (await page.locator('.modal-layer').count()) === 0, payToast.slice(0, 70));
  await shot(page, 'v3-pay-paid-1440.png');
  if (await page.locator('.modal-layer').count()) await closeModal(page);
  await go(page, '#/account?tab=wallet', '.acct-tab');
  await page.waitForTimeout(900);
  const w1 = await page.evaluate(async (b) => (await fetch(b + '/api/wallet', { credentials: 'include' })).json(), BASE);
  const bal1 = Number(w1?.balance ?? 0);
  const expectBal = bal0 + Number(pkg.credits || pkg.total_credits || 0);
  ok('支付后余额增加（含赠送积分）', bal1 === expectBal, `${bal0}→${bal1} (expect ${expectBal})`);
  const txTxt = await page.locator('#view').innerText();
  ok('钱包流水/订单已记录本次充值', /充值|订单/.test(txTxt) && (bal1 !== bal0), `balance=${bal1}`);
  await shot(page, 'v3-wallet-after-pay-1440.png');

  /* ---------- 4. API Key + Provider Key + AI 设置 ---------- */
  log('\n━━ 4. API Key（明文仅一次/打码/吊销）与 Provider Key、AI 设置 ━━');
  await go(page, '#/account?tab=keys', '.acct-tab');
  await page.waitForTimeout(600);
  await page.fill('form[data-keys-create] [name="name"]', 'e2e-bridge-key');
  await page.click('[data-keys-create-btn]');
  await page.waitForSelector('[data-secret-value]', { timeout: 12000 });
  await page.waitForTimeout(400);
  apiKeyPlain = (await page.locator('[data-secret-value]').innerText()).trim();
  ok('新建 API Key：明文仅弹窗显示一次', /^zc_[A-Za-z0-9_-]{12,}$/.test(apiKeyPlain), `${apiKeyPlain.slice(0, 10)}…len=${apiKeyPlain.length}`);
  await shot(page, 'v3-keys-secret-1440.png');
  await closeModal(page);
  await page.waitForTimeout(500);
  const keyPageTxt = await page.locator('#view').innerText();
  ok('关闭弹窗后页面不再出现完整明文', !keyPageTxt.includes(apiKeyPlain) && /zc_/.test(keyPageTxt));
  ok('API Key 列表打码显示', /zc_.*…|zc_.*\*|e2e-bridge-key/.test(keyPageTxt), '');
  const keyRow = page.locator('.key-row').first();
  apiKeyId = (await keyRow.getAttribute('data-key-id')) || '';
  ok('API Key 行带 id/名称', !!apiKeyId && keyPageTxt.includes('e2e-bridge-key'), `id=${apiKeyId}`);
  await shot(page, 'v3-keys-1440.png');
  // 第二把 key：创建后吊销
  await page.fill('form[data-keys-create] [name="name"]', 'e2e-revoke-key');
  await page.click('[data-keys-create-btn]');
  await page.waitForSelector('[data-secret-value]', { timeout: 12000 });
  await page.waitForTimeout(300);
  await closeModal(page);
  await page.waitForTimeout(600);
  const revokeBtn = page.locator('.key-row', { hasText: 'e2e-revoke-key' }).locator('[data-action="key-revoke"]').first();
  must((await revokeBtn.count()) > 0, '找不到待吊销的 key 行');
  await revokeBtn.click();
  await confirmAccept(page, '吊销');
  await page.waitForTimeout(700);
  const keyTxt2 = await page.locator('#view').innerText();
  ok('吊销 API Key：列表标记已吊销/已移除', /已吊销|已撤销|revoked/.test(keyTxt2) || !keyTxt2.includes('e2e-revoke-key'), '');

  // Provider Key
  await go(page, '#/account?tab=providers', '.acct-tab');
  await page.waitForTimeout(600);
  const provForm = page.locator('form[data-prov-form]').first();
  must((await provForm.count()) > 0, '未找到 provider 表单');
  await provForm.locator('select[name="provider"]').selectOption('deepseek').catch(async () => {
    const opts = await provForm.locator('select[name="provider"] option').evaluateAll((els) => els.map((o) => o.value));
    await provForm.locator('select[name="provider"]').selectOption(opts[0]);
  });
  await provForm.locator('input[name="label"]').fill('E2E DeepSeek');
  await provForm.locator('input[name="api_key"]').fill('sk-e2e-deepseek-1234567890abcdef');
  const modelInput = provForm.locator('input[name="model"]');
  if (!(await modelInput.inputValue())) await modelInput.fill('deepseek-chat');
  const defBox = provForm.locator('input[name="set_default"]');
  if (await defBox.count()) await defBox.check().catch(() => {});
  await page.click('[data-prov-submit]');
  await page.waitForFunction(() => {
    const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
    return /模型|密钥|DeepSeek|已添加|保存/.test(t);
  }, null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(900);
  const provTxt = await page.locator('#view').innerText();
  ok('Provider Key 已添加并出现在列表', provTxt.includes('E2E DeepSeek') && (await page.locator('.prov-row').count()) >= 1);
  ok('Provider Key 列表不回显明文', !provTxt.includes('sk-e2e-deepseek-1234567890abcdef') && /sk-/.test(provTxt));
  await shot(page, 'v3-providers-1440.png');

  // AI 设置：byok → 保存 → 切回 deterministic
  await go(page, '#/account?tab=ai', '.acct-tab');
  await page.waitForTimeout(600);
  const aiTxt0 = await page.locator('#view').innerText();
  ok('AI 设置：模式选项与当前模式可见', /确定|规则|演示|BYOK|平台/.test(aiTxt0) && (await page.locator('[data-ai-mode]').count()) >= 3);
  await page.locator('input[data-ai-mode="byok"]').check({ force: true }).catch(async () => { await page.locator('[data-ai-mode="byok"]').click(); });
  await page.waitForTimeout(450);
  const provSel = page.locator('select[data-ai-provider]');
  if (await provSel.count()) {
    const vals = await provSel.locator('option').evaluateAll((els) => els.map((o) => o.value).filter(Boolean));
    if (vals.length) await provSel.selectOption(vals[0]);
  }
  await page.click('[data-ai-save]');
  await page.waitForFunction(() => {
    const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
    return /保存|已更新|AI 设置|模式/.test(t);
  }, null, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(800);
  await shot(page, 'v3-ai-settings-1440.png');
  const aiAfter = await page.evaluate(async (b) => (await fetch(b + '/api/account/ai-settings', { credentials: 'include' })).json(), BASE);
  const modeNow = aiAfter?.mode || aiAfter?.ai?.mode || aiAfter?.settings?.mode || '';
  ok('AI 设置保存：byok 模式生效', modeNow === 'byok', `mode=${modeNow}`);
  await page.locator('input[data-ai-mode="deterministic"]').check({ force: true }).catch(async () => { await page.locator('[data-ai-mode="deterministic"]').click(); });
  await page.waitForTimeout(350);
  await page.click('[data-ai-save]');
  await page.waitForTimeout(1000);
  const aiBack = await page.evaluate(async (b) => (await fetch(b + '/api/account/ai-settings', { credentials: 'include' })).json(), BASE);
  ok('AI 设置切回 deterministic', (aiBack?.mode || aiBack?.ai?.mode || aiBack?.settings?.mode || '') === 'deterministic', `mode=${aiBack?.mode || aiBack?.ai?.mode}`);

  /* ---------- 5. 文档导入建项 ---------- */
  log('\n━━ 5. 文档导入建档（md 上传 → 识别 → 创建；txt/docx/pdf 解析；超 2MB 拦截） ━━');
  const analyses = {};
  for (const [fmt, file] of [['txt', 'e2e-星野图书漂流站.txt'], ['docx', 'e2e-星野图书漂流站.docx'], ['pdf', 'e2e-星野图书漂流站.pdf']]) {
    const fp = path.join(FIX, file);
    const res = await raw.req('POST', '/api/intake/analyze', { filename: file, content_b64: b64(fp) });
    analyses[fmt] = res;
    ok(`文档解析（${fmt}）→ 200 且识别字段`, res.status === 200 && Number(res.json?.stats?.filled || 0) > 0, `status=${res.status} filled=${res.json?.stats?.filled}/${res.json?.stats?.total_fields}`);
  }
  const overFp = path.join(FIX, 'e2e-oversize.txt');
  const overRes = await raw.req('POST', '/api/intake/analyze', { filename: 'e2e-oversize.txt', content_b64: b64(overFp) });
  ok('超过 2MB 文档 → 413', overRes.status === 413, `status=${overRes.status}`);

  // UI 上传 md → 自动识别 → 创建
  await go(page, '#/overview', '.view-head, .hero');
  await page.click('.topbar [data-action="new-project"]');
  await page.waitForSelector('[data-new-project]', { timeout: 15000 });
  await page.waitForTimeout(450);
  const fileInput = page.locator('input[data-intake-file]');
  must((await fileInput.count()) > 0, '未找到文档上传 input');
  await fileInput.setInputFiles(path.join(FIX, 'e2e-星野图书漂流站.md'));
  await page.waitForSelector('[data-intake-result]', { timeout: 25000 });
  await page.waitForTimeout(700);
  const intakeTxt = await page.locator('[data-intake-result]').innerText();
  ok('上传 md 自动识别：展示 x/22 字段与摘要', /\/22\s*字段/.test(intakeTxt) && intakeTxt.includes('星野'), intakeTxt.replace(/\s+/g, ' ').slice(0, 70));
  await page.locator('[data-intake-result]').scrollIntoViewIfNeeded().catch(() => {});
  await page.waitForTimeout(450);
  await shot(page, 'v3-intake-1440.png');
  // 补齐文档未覆盖的必填字段（合规要求），再创建
  const compEl = page.locator('[data-new-project] [data-field="compliance"]');
  if ((await compEl.count()) && !(await compEl.inputValue())) {
    await compEl.fill('遵循《个人信息保护法》，敏感字段脱敏后入库，仅用于课程设计演示');
  }
  // 创建
  const createBtn = page.locator('.modal-layer .modal__footer .btn--primary').last();
  await createBtn.click();
  await page.waitForFunction(() => /#\/pipeline/.test(location.hash), null, { timeout: 20000 }).catch(() => {});
  await waitIdle(page);
  await page.waitForTimeout(700);
  const projList = await page.evaluate(async (b) => (await fetch(b + '/api/projects', { credentials: 'include' })).json(), BASE);
  const plist = projList?.projects || projList?.items || [];
  pNew = plist.find((p) => /星野/.test(p.name || '')) || null;
  ok('文档导入创建项目成功（带 from_doc）', !!pNew, pNew ? `id=${pNew.id}` : 'not found');
  must(pNew, '文档导入的项目未创建');
  const pNewDetail = await page.evaluate(async ({ b, id }) => (await fetch(b + `/api/projects/${id}`, { credentials: 'include' })).json(), { b: BASE, id: pNew.id });
  const fromDoc = pNewDetail?.from_doc || pNewDetail?.project?.from_doc || null;
  ok('项目详情顶层 from_doc 保留来源文件名', !!fromDoc && /e2e-星野图书漂流站/.test(fromDoc.filename || ''), JSON.stringify(fromDoc));
  await go(page, '#/overview', '.view-head, .hero');
  await page.waitForTimeout(600);
  const ovTxt = await page.locator('#view').innerText();
  ok('工作台显示项目名与文档来源', ovTxt.includes('星野图书漂流站') && /来源/.test(ovTxt), '');
  await shot(page, 'v3-project-from-doc-1440.png');

  // 超 2MB 文件前端拦截（不发请求）
  await page.click('.topbar [data-action="new-project"]');
  await page.waitForSelector('[data-new-project]', { timeout: 12000 });
  await page.waitForTimeout(400);
  await page.locator('input[data-intake-file]').setInputFiles(overFp);
  await page.waitForTimeout(700);
  const intakeStatus = await page.locator('[data-intake-status]').innerText().catch(() => '');
  ok('超 2MB 文件：前端提示大小超限', /2\s*MB|大小|超过|上限/.test(intakeStatus), intakeStatus.replace(/\s+/g, ' ').slice(0, 50));
  await closeModal(page);

  /* ---------- 6. 流水线生成 + AI 执行（demo）+ 结果发布到社区 ---------- */
  log('\n━━ 6. AI 执行（demo 源）+ 结果发布到社区（含成果产物） ━━');
  await go(page, '#/pipeline?agent=privacy', '.view-pipeline');
  await page.waitForTimeout(700);
  if (await page.locator('[data-action="generate-one"]').count()) {
    await page.locator('[data-action="generate-one"]').first().click();
    await page.waitForSelector('.reader__ai-btn, [data-action="execute-agent"]', { timeout: 30000 });
    await page.waitForTimeout(700);
  }
  await page.waitForSelector('[data-action="execute-agent"]', { timeout: 20000 });
  ok('流水线阅读区出现「用 AI 执行」入口', true);
  await page.locator('.reader__ai-btn[data-action="execute-agent"], [data-action="execute-agent"]').first().click();
  await page.waitForSelector('form[data-exe-form]', { timeout: 15000 });
  await page.waitForTimeout(500);
  const exeTxt = await page.locator('.modal--execute').innerText();
  ok('执行弹层：提示词摘要 + 执行方式 + 说明', /执行方式|执行引擎|演示/.test(exeTxt) && exeTxt.length > 120);
  const demoOpt = page.locator('[data-exe-source-opt="demo"]');
  must((await demoOpt.count()) > 0, '缺少 demo 执行源');
  await demoOpt.click();
  await page.waitForTimeout(300);
  await shot(page, 'v3-execute-modal-1440.png');
  await page.click('[data-exe-submit]');
  await page.waitForSelector('[data-exe-result] [data-exe-output]', { timeout: 40000 });
  await page.waitForTimeout(700);
  const outLen = (await page.locator('[data-exe-output]').innerText()).length;
  ok('AI 执行（demo 引擎）成功返回正文', outLen > 40, `output=${outLen} chars`);
  await shot(page, 'v3-execute-result-1440.png');
  // 发布到社区（未发布 → 打开预选执行记录的发布弹窗）
  await page.click('[data-action="exe-publish"]');
  await page.waitForSelector('form[data-pub-form]', { timeout: 20000 });
  await page.waitForTimeout(700);
  const pubTitleVal = await page.inputValue('#pub-title').catch(() => '');
  const preselect = await page.locator('input[name="exec"]:checked').count();
  ok('发布弹窗：预选本次执行成果', preselectedOr(preselect), `preselect=${preselect} title=${pubTitleVal.slice(0, 20)}`);
  await page.fill('#pub-title', '星野图书漂流站 · 校园旧书循环');
  await page.fill('#pub-tagline', '让闲置旧书在校园里继续漂流 —— 从需求到交付的 13 道提示词与 AI 执行成果。');
  await page.fill('#pub-tags', '校园 二手书 课程设计');
  const readmeBefore = await page.inputValue('#pub-readme').catch(() => '');
  await page.fill('#pub-readme', `${readmeBefore || '# 星野图书漂流站\n'}\n\n> E2E 备注：本 README 在发布弹窗中编辑并验证渲染。\n`);
  await page.locator('input[name="visibility"][value="public"]').check({ force: true });
  await page.waitForTimeout(300);
  await shot(page, 'v3-publish-1440.png');
  await page.click('[data-pub-submit]');
  await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(1500);
  const pubToast = await toastText(page);
  ok('发布成功（公开）并提示', /发布|成功|已发布/.test(pubToast) || !(await page.locator('.modal-layer').count()), pubToast.slice(0, 50));
  // 校验社区列表 & 详情
  const sharesAfter = await raw.req('GET', '/api/community/showcases?limit=50');
  const newShare = (sharesAfter.json?.items || []).find((s) => /星野图书漂流站/.test(s.title || ''));
  ok('社区公开列表出现新发布分享', !!newShare, newShare ? `id=${newShare.id}` : 'not found');
  must(newShare, '新分享未出现在社区列表');
  shareNew = newShare;
  await go(page, `#/community/${shareNew.id}`, '[data-comm-mode="detail"]');
  await page.waitForTimeout(900);
  const newDetTxt = await page.locator('#view').innerText();
  const newArt = await page.locator('.sc-artifact').count();
  const newPrompts = await page.locator('.sc-prompt').count();
  const newReadme = await page.locator('.sc-readme__body').innerText().catch(() => '');
  ok('新分享详情：提示词清单 + 执行成果产物', newPrompts >= 1 && newArt >= 1, `prompts=${newPrompts} artifacts=${newArt}`);
  ok('新分享详情：README 含弹窗编辑的备注且安全渲染', newReadme.includes('E2E 备注') && (await page.locator('.sc-readme__body script').count()) === 0);
  ok('新分享详情：已产出成果锚点/对照提示', /已产出成果|成果对照|对照/.test(newDetTxt), '');
  await shot(page, 'v3-community-detail-new-1440.png');

  // 执行记录 tab
  await go(page, '#/account?tab=executions', '.acct-tab');
  await page.waitForTimeout(800);
  const execTxt = await page.locator('#view').innerText();
  ok('执行记录列表包含本次 demo 执行', /演示|demo|星野|脱敏预检/.test(execTxt) && (await page.locator('[data-execution-row]').count()) >= 1, '');
  ok('执行记录：可查看/删除/发布入口', (await page.locator('[data-action="exec-view"]').count()) >= 1);
  await shot(page, 'v3-executions-1440.png');

  // 画布检查器也有「用 AI 执行」
  await go(page, '#/canvas', '.cv-board, [data-cv-node]');
  await page.waitForTimeout(900);
  const node = page.locator('[data-cv-node]').first();
  await node.click();
  await page.waitForTimeout(500);
  ok('画布检查器出现「用 AI 执行」入口', (await page.locator('.cv-insp__node [data-action="execute-agent"], [data-inspector-key] [data-action="execute-agent"]').count()) >= 1);

  // 执行弹层来源可用性：byok 已可用，platform 未配置禁用
  await page.click('[data-action="execute-picker"]');
  await page.waitForSelector('.exe-picker__item', { timeout: 15000 });
  await page.waitForTimeout(400);
  await page.locator('.exe-picker__item').first().click();
  await page.waitForSelector('form[data-exe-form]', { timeout: 15000 });
  await page.waitForTimeout(600);
  const srcStates = await page.evaluate(() => {
    const out = {};
    document.querySelectorAll('[data-exe-source-opt]').forEach((el) => {
      const k = el.getAttribute('data-exe-source-opt');
      const radio = el.querySelector('input[type="radio"]');
      out[k] = { disabled: el.classList.contains('is-disabled') || (radio ? radio.disabled : false), checked: radio ? radio.checked : false };
    });
    return out;
  });
  ok('执行源：demo 可用且默认选中', !!srcStates.demo && !srcStates.demo.disabled, JSON.stringify(srcStates));
  ok('执行源：byok 在配置 Provider Key 后可用', !!srcStates.byok && !srcStates.byok.disabled, JSON.stringify(srcStates.byok || {}));
  ok('执行源：platform 未配置平台 Key 时禁用', !!srcStates.platform && srcStates.platform.disabled, JSON.stringify(srcStates.platform || {}));
  await closeModal(page);

  /* ---------- 7. Bridge 任务 / MCP 展示 + API Key 真实调用 ---------- */
  log('\n━━ 7. Bridge 任务与 MCP 展示（API Key 认领 / 回填） ━━');
  await go(page, '#/account?tab=bridge', '.acct-tab');
  await page.waitForTimeout(900);
  const bridgeTxt = await page.locator('#view').innerText();
  ok('Bridge/MCP 文档：ZC_API_KEY、mcp_server.py、/api/ai/tasks', bridgeTxt.includes('ZC_API_KEY') && bridgeTxt.includes('mcp_server.py') && bridgeTxt.includes('/api/ai/tasks'));
  ok('Bridge/MCP 文档：MCP 七个工具说明', /zc_list_projects/.test(bridgeTxt) && /zc_submit_result/.test(bridgeTxt));
  // 创建 Bridge 任务（针对 p_demo_main + A03）
  const bForm = page.locator('form[data-bridge-form]');
  must((await bForm.count()) > 0, '未找到 Bridge 表单');
  const projOpts = await bForm.locator('[data-bridge-project] option').evaluateAll((els) => els.map((o) => ({ v: o.value, t: o.textContent.trim() })));
  const pickProj = projOpts.find((o) => o.v === 'p_demo_main') || projOpts.find((o) => /拾光集市/.test(o.t)) || projOpts.find((o) => o.v);
  must(pickProj, 'Bridge 项目选项为空');
  await bForm.locator('[data-bridge-project]').selectOption(pickProj.v);
  await page.waitForTimeout(900);
  const agentOpts = await bForm.locator('[data-bridge-agent] option').evaluateAll((els) => els.map((o) => ({ v: o.value, t: o.textContent.trim() })));
  const pickAgent = agentOpts.find((o) => /evm|挣值|A03/.test(o.t) || /evm/.test(o.v)) || agentOpts.find((o) => o.v);
  must(pickAgent, 'Bridge 工序选项为空');
  await bForm.locator('[data-bridge-agent]').selectOption(pickAgent.v);
  const instr = bForm.locator('textarea[name="instruction"]');
  if (await instr.count()) await instr.fill('E2E Bridge：请输出 3 条挣值分析要点。');
  await page.waitForTimeout(300);
  await bForm.locator('[data-bridge-submit]').click();
  await page.waitForFunction(() => {
    const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
    return /任务|Bridge|创建/.test(t);
  }, null, { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(1000);
  const tasksRes = await raw.req('GET', '/api/ai/tasks?limit=20');
  const tasks = tasksRes.json?.items || [];
  const pendingTask = tasks.find((t) => t.status === 'pending') || tasks[0];
  ok('Bridge 任务创建成功（pending）', !!pendingTask, pendingTask ? `task=${pendingTask.id}` : `status=${tasksRes.status} tasks=${tasks.length}`);
  must(pendingTask, 'Bridge 任务未创建');
  bridgeTaskId = pendingTask.id;
  await shot(page, 'v3-bridge-1440.png');

  // 使用 API Key 走 Bridge：认领 → 取回 prompt_text → 回填结果
  const keyClient = rawClient();
  const claim = await keyClient.req('POST', `/api/ai/tasks/${bridgeTaskId}/claim`, undefined, { apiKey: apiKeyPlain });
  ok('API Key 鉴权：认领 Bridge 任务成功（Bearer zc_…）', claim.status === 200 && /prompt_text/.test(JSON.stringify(claim.json || {})), `status=${claim.status}`);
  const promptText = claim.json?.task?.prompt_text || claim.json?.prompt_text || '';
  ok('认领后返回完整提示词正文', String(promptText).length > 300, `len=${String(promptText).length}`);
  const bridgeOutput = '# 挣值分析要点（Bridge 回填）\n\n1. SPI = 0.825，进度滞后约 11.7 个百分点。\n2. CPI = 0.859，成本超支，EAC ≈ ¥7,454.55。\n3. 剩余工作需 TCPI ≈ 1.25 的效率，建议压缩范围并优先保障关键路径。\n';
  const submit = await keyClient.req('POST', `/api/ai/tasks/${bridgeTaskId}/result`, { status: 'done', model: 'e2e-external', output: bridgeOutput }, { apiKey: apiKeyPlain });
  ok('API Key 鉴权：回填 Bridge 结果成功', submit.status === 200 || submit.status === 201, `status=${submit.status}`);
  await go(page, '#/account?tab=bridge', '.acct-tab');
  await page.waitForTimeout(900);
  const bridgeTxt2 = await page.locator('#view').innerText();
  ok('Bridge 列表显示回填后的任务状态', /已完成|已回填|done/.test(bridgeTxt2) && /Bridge|外部 AI|e2e-external|挣值分析要点/.test(bridgeTxt2), '');
  await shot(page, 'v3-bridge-done-1440.png');
  // 执行记录中出现 Bridge 回填
  await go(page, '#/account?tab=executions', '.acct-tab');
  await page.waitForTimeout(900);
  const execTxt2 = await page.locator('#view').innerText();
  ok('回填生成「外部 AI · Bridge」执行记录', /Bridge|外部 AI|e2e-external/.test(execTxt2), '');

  // 任务弹窗打开展示（只查看，不重复认领）
  await go(page, '#/account?tab=bridge', '.acct-tab');
  await page.waitForTimeout(800);
  const openTaskBtn = page.locator(`[data-action="bridge-open"][data-task-id="${bridgeTaskId}"]`).first();
  if (await openTaskBtn.count()) {
    await openTaskBtn.click();
    await page.waitForSelector('[data-task-modal], .modal--bridge-task', { timeout: 12000 });
    await page.waitForTimeout(700);
    const taskTxt = await page.locator('.modal--bridge-task').innerText();
    ok('Bridge 任务弹窗展示 prompt 摘要与回填结果', /挣值分析|提示词|回填|已完成/.test(taskTxt), '');
    await shot(page, 'v3-bridge-task-1440.png');
    await closeModal(page);
  } else {
    ok('Bridge 任务弹窗入口存在', false, '未找到 bridge-open');
  }

  /* ---------- 8. 成员管理 / editor / viewer 只读 ---------- */
  log('\n━━ 8. 成员管理（邀请 editor → 可编辑；改 viewer → 只读拦截；移除） ━━');
  await go(page, '#/overview', '.view-head, .hero');
  await page.waitForTimeout(500);
  await page.click('[data-action="open-members"]');
  await page.waitForSelector('.members-inner', { timeout: 15000 });
  await page.waitForTimeout(500);
  await page.fill('form[data-member-invite] [name="account"]', CURATOR.account);
  await page.selectOption('form[data-member-invite] [name="role"]', 'editor');
  await page.click('[data-member-invite-btn]');
  await page.waitForFunction(() => !!document.querySelector('[data-member-row="u_curator"]'), null, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(1100);
  const memberInfo = await page.evaluate(() => {
    const row = document.querySelector('[data-member-row="u_curator"]');
    if (!row) return null;
    const sel = row.querySelector('[data-member-role]');
    return {
      text: row.innerText.replace(/\s+/g, ' ').slice(0, 90),
      role: sel ? sel.value : '',
      userId: sel?.getAttribute('data-user-id') || row.getAttribute('data-member-row') || '',
    };
  });
  ok('邀请 curator 为 editor 成功', !!memberInfo && memberInfo.role === 'editor' && /周屿|zhouyu/i.test(memberInfo.text), memberInfo ? `role=${memberInfo.role} row=${memberInfo.text}` : 'row missing');
  await shot(page, 'v3-members-1440.png');
  // 取 curator user id（DOM 行）
  curatorId = memberInfo?.userId || 'u_curator';
  await closeModal(page);

  // 成员可访问性：curator 项目列表包含 pNew，不含 p_demo_main
  await cur.reload({ waitUntil: 'domcontentloaded' });
  await cur.waitForSelector('.topbar', { timeout: 20000 });
  await waitIdle(cur);
  const curProj2 = await cur.evaluate(async (b) => (await fetch(b + '/api/projects', { credentials: 'include' })).json(), BASE);
  const curList2 = curProj2?.projects || curProj2?.items || [];
  ok('被邀请后 curator 项目列表含新项目', curList2.some((p) => p.id === pNew.id), `count=${curList2.length}`);
  ok('非成员项目对 curator 隐藏（不含 p_demo_main）', !curList2.some((p) => p.id === mainPid));
  await go(cur, '#/overview', '.view-head, .hero');
  // 切到被邀请项目
  await cur.click('[data-action="toggle-project-menu"]');
  await cur.waitForSelector('.proj-menu', { timeout: 8000 });
  await cur.click(`[data-action="switch-project"][data-project-id="${pNew.id}"]`);
  await cur.waitForTimeout(1000);
  await waitIdle(cur);
  ok('editor 打开项目：无只读横幅', (await cur.locator('.readonly-banner').count()) === 0);
  ok('editor 可见发布/执行入口', (await cur.locator('[data-action="publish-project"]').count()) === 1 && (await cur.locator('[data-action="execute-picker"]').count()) === 1);
  // editor 生成 A02（可写）
  await go(cur, '#/pipeline?agent=requirements', '.view-pipeline');
  await cur.waitForTimeout(700);
  if (await cur.locator('[data-action="generate-one"]').count()) {
    await cur.locator('[data-action="generate-one"]').first().click();
    await cur.waitForFunction(() => !!document.querySelector('.reader__ai-btn, [data-action="execute-agent"]'), null, { timeout: 30000 }).catch(() => {});
    await cur.waitForTimeout(700);
  }
  const pNewAfterEditor = await page.evaluate(async ({ b, id }) => (await fetch(b + `/api/projects/${id}`, { credentials: 'include' })).json(), { b: BASE, id: pNew.id });
  const genAfterEditor = Number(pNewAfterEditor?.progress?.generated || 0);
  ok('editor 可生成提示词（A02 生成成功）', genAfterEditor >= 2, `generated=${genAfterEditor}`);

  // 主账号把 curator 改成 viewer
  await go(page, '#/overview', '.view-head, .hero');
  await page.waitForTimeout(500);
  await page.click('[data-action="open-members"]');
  await page.waitForSelector('.members-inner', { timeout: 15000 });
  await page.waitForTimeout(700);
  const roleSel = page.locator(`[data-member-role][data-user-id="${curatorId}"]`).first();
  must((await roleSel.count()) > 0, '未找到成员角色选择器');
  await roleSel.selectOption('viewer');
  await confirmAccept(page, '只读');
  await page.waitForFunction(() => {
    const t = Array.from(document.querySelectorAll('.toast')).map((x) => x.innerText).join(' ');
    return /角色|只读|viewer|更新|已调整/.test(t);
  }, null, { timeout: 12000 }).catch(() => {});
  await page.waitForTimeout(1100);
  await closeModal(page);

  // curator 重新加载 → 只读
  await cur.reload({ waitUntil: 'domcontentloaded' });
  await cur.waitForSelector('.topbar', { timeout: 20000 });
  await waitIdle(cur);
  await cur.waitForTimeout(700);
  const roBanner = await cur.locator('.readonly-banner').count();
  const roTxt = await cur.locator('#view').innerText();
  ok('viewer 打开项目：显示只读横幅', roBanner === 1 && /只读|viewer/.test(roTxt), `banner=${roBanner}`);
  ok('viewer 隐藏发布与 AI 执行入口', (await cur.locator('[data-action="publish-project"]').count()) === 0 && (await cur.locator('[data-action="execute-picker"]').count()) === 0);
  await shot(cur, 'v3-viewer-readonly-1440.png');
  // viewer 尝试写操作 → 被拦截并提示
  await go(cur, '#/pipeline?agent=privacy', '.view-pipeline');
  await cur.waitForTimeout(800);
  const genAll = cur.locator('[data-action="generate-all"]').first();
  const genCountBefore = Number((await page.evaluate(async ({ b, id }) => (await fetch(b + `/api/projects/${id}`, { credentials: 'include' })).json(), { b: BASE, id: pNew.id }))?.progress?.generated || 0);
  if (await genAll.count()) {
    await genAll.click({ force: true });
    await cur.waitForTimeout(900);
    const roToast = await toastText(cur);
    ok('viewer 写操作被拦截并提示只读', /只读|viewer|权限|无权限/.test(roToast), roToast.slice(0, 50));
    await cur.waitForTimeout(900);
    const genCountAfter = Number((await page.evaluate(async ({ b, id }) => (await fetch(b + `/api/projects/${id}`, { credentials: 'include' })).json(), { b: BASE, id: pNew.id }))?.progress?.generated || 0);
    ok('被拦截的写操作未改变项目数据', genCountAfter === genCountBefore, `${genCountBefore}→${genCountAfter}`);
  } else {
    ok('viewer 页面仍有写按钮可供拦截验证', false, '未找到 generate-all');
  }
  // 成员弹窗在 viewer 视角为只读查看
  await cur.click('[data-action="open-members"]');
  await cur.waitForSelector('.members-inner', { timeout: 12000 });
  await cur.waitForTimeout(600);
  const curMemTxt = await cur.locator('.members-inner').innerText();
  ok('viewer 打开成员弹窗为只读查看（无邀请表单）', /只读查看成员/.test(curMemTxt) && (await cur.locator('form[data-member-invite]').count()) === 0);
  await closeModal(cur);

  // 主账号移除 curator
  await page.click('[data-action="open-members"]');
  await page.waitForSelector('.members-inner', { timeout: 15000 });
  await page.waitForTimeout(700);
  const rmBtn = page.locator(`[data-member-remove][data-user-id="${curatorId}"], [data-member-row] [data-member-remove]`).first();
  must((await rmBtn.count()) > 0, '未找到移除成员按钮');
  await rmBtn.click();
  await confirmAccept(page, '移除');
  await page.waitForTimeout(900);
  const memTxtAfter = await page.locator('.members-inner').innerText().catch(() => '');
  const curRowAfter = await page.locator(`[data-member-row="${curatorId}"]`).count();
  ok('移除成员：列表中不再有 curator', curRowAfter === 0 && !/周屿|zhouyu/i.test(memTxtAfter), `rows=${curRowAfter}`);
  await closeModal(page);
  const curProj3 = await cur.evaluate(async (b) => (await fetch(b + '/api/projects', { credentials: 'include' })).json(), BASE);
  const curList3 = curProj3?.projects || curProj3?.items || [];
  ok('被移除后 curator 不再能看到该项目', !curList3.some((p) => p.id === pNew.id));

  /* ---------- 9. 管理后台 ---------- */
  log('\n━━ 9. 管理后台（概览 / 用户 / 订单 / 内容 / 非管理员无权限） ━━');
  await loginUI(adm, ADMIN);
  await go(adm, '#/admin', '[data-admin-view][data-admin-current="overview"]');
  await adm.waitForTimeout(900);
  const admTxt = await adm.locator('#view').innerText();
  ok('后台概览：统计卡片与数字有效', /用户|订单|收入|积分|分享|内容/.test(admTxt) && !/NaN|undefined/.test(admTxt), '');
  await shot(adm, 'v3-admin-1440.png');

  // 用户管理
  await go(adm, '#/admin/users', 'tr[data-admin-user-row]');
  await adm.waitForTimeout(900);
  const usersTxt0 = await adm.locator('#view').innerText();
  ok('用户表：展示角色/状态/项目数', /zhouyu@example\.edu/.test(usersTxt0) && /角色|状态|项目/.test(usersTxt0));
  await adm.fill('form[data-admin-search="users"] input[name="q"]', 'zhouyu');
  await adm.press('form[data-admin-search="users"] input[name="q"]', 'Enter');
  await adm.waitForTimeout(900);
  await waitIdle(adm);
  const row = adm.locator('tr[data-admin-user-row]', { hasText: 'zhouyu@example.edu' }).first();
  must((await row.count()) > 0, '后台用户搜索未找到 curator');
  curatorId = (await row.getAttribute('data-admin-user-row')) || curatorId;
  // 禁用 → 登录被拒 → 启用
  await row.locator('[data-action="admin-user-status"]').click();
  await confirmAccept(adm, '禁用');
  await adm.waitForTimeout(1100);
  const rowTextDisabled = await adm.locator(`tr[data-admin-user-row="${curatorId}"]`).innerText().catch(() => '');
  ok('后台禁用用户：行状态更新', /已禁用|禁用/.test(rowTextDisabled), '');
  const curRaw = rawClient();
  const disabledLogin = await curRaw.req('POST', '/api/auth/login', CURATOR);
  ok('被禁用用户无法登录', disabledLogin.status === 403 || disabledLogin.status === 401, `status=${disabledLogin.status}`);
  const row2 = adm.locator(`tr[data-admin-user-row="${curatorId}"]`);
  await row2.locator('[data-action="admin-user-status"]').click();
  await confirmAccept(adm, '启用');
  await adm.waitForTimeout(1100);
  const curRaw2 = rawClient();
  const enabledLogin = await curRaw2.req('POST', '/api/auth/login', CURATOR);
  ok('重新启用后用户可登录', enabledLogin.status === 200, `status=${enabledLogin.status}`);
  // 角色调整：升管理员 → 降回普通用户
  const row3 = adm.locator(`tr[data-admin-user-row="${curatorId}"]`);
  await row3.locator('[data-action="admin-user-role"]').click();
  await confirmAccept(adm, '管理员');
  await adm.waitForTimeout(1100);
  const curRaw3 = rawClient();
  await curRaw3.login(CURATOR);
  const meAdmin = await curRaw3.req('GET', '/api/auth/me');
  ok('角色调整：curator 升为管理员', (meAdmin.json?.user?.role || meAdmin.json?.role) === 'admin', `role=${meAdmin.json?.user?.role || meAdmin.json?.role}`);
  const row4 = adm.locator(`tr[data-admin-user-row="${curatorId}"]`);
  await row4.locator('[data-action="admin-user-role"]').click();
  await confirmAccept(adm, '普通');
  await adm.waitForTimeout(1100);
  const curRaw4 = rawClient();
  await curRaw4.login(CURATOR);
  const meUser = await curRaw4.req('GET', '/api/auth/me');
  ok('角色调整：curator 降回普通用户', (meUser.json?.user?.role || meUser.json?.role) === 'user', `role=${meUser.json?.user?.role || meUser.json?.role}`);
  await shot(adm, 'v3-admin-users-1440.png');

  // 订单
  await go(adm, '#/admin/orders', '.admin-table--orders');
  await adm.waitForTimeout(900);
  const ordTxt = await adm.locator('#view').innerText();
  const ordRows = await adm.locator('.admin-table--orders tbody tr').count();
  ok('订单表：含本次沙箱充值订单', ordRows >= 1 && /已支付|paid/.test(ordTxt), `rows=${ordRows}`);
  await shot(adm, 'v3-admin-orders-1440.png');
  // 订单状态筛选
  const paidChip = adm.locator('a.admin-filter__chip', { hasText: '已支付' }).first();
  if (await paidChip.count()) {
    await paidChip.click();
    await adm.waitForTimeout(800);
    await waitIdle(adm);
    ok('订单筛选：已支付视图', /status=paid/.test(await adm.evaluate(() => location.hash)), await adm.evaluate(() => location.hash));
  }

  // 社区内容：下架 / 恢复
  await go(adm, '#/admin/showcases', 'article.admin-sc, .admin-sc');
  await adm.waitForTimeout(1000);
  const scCard = adm.locator('article.admin-sc', { hasText: '星野图书漂流站' }).first();
  must((await scCard.count()) > 0, '后台未找到新发布分享');
  await scCard.locator('[data-action="admin-showcase-status"]').click();
  await confirmAccept(adm, '下架');
  await adm.waitForTimeout(1300);
  if (!anon.url().startsWith(BASE)) {
    await anon.goto(`${BASE}/#/community`, { waitUntil: 'domcontentloaded' });
    await waitIdle(anon);
    await anon.waitForSelector('[data-comm-mode="list"]', { timeout: 20000 });
  } else {
    await go(anon, '#/community', '[data-comm-mode="list"]');
  }
  await anon.waitForTimeout(800);
  const anonTxtHidden = await anon.locator('#view').innerText();
  ok('管理员下架后：社区公开列表不再展示', !anonTxtHidden.includes('星野图书漂流站'));
  const hiddenDetail = await anon.goto(`${BASE}/#/community/${shareNew.id}`, { waitUntil: 'domcontentloaded' });
  await anon.waitForSelector('[data-comm-mode="missing"], [data-comm-mode="detail"]', { timeout: 20000 });
  await anon.waitForTimeout(700);
  const anonMissing = await anon.locator('#view').innerText();
  ok('被下架分享对匿名访问显示不可见提示', /暂不可见|不存在|下架/.test(anonMissing), anonMissing.replace(/\s+/g, ' ').slice(0, 40));
  // 恢复上架
  await go(adm, '#/admin/showcases', 'article.admin-sc, .admin-sc');
  await adm.waitForTimeout(1000);
  const scCard2 = adm.locator('article.admin-sc', { hasText: '星野图书漂流站' }).first();
  await scCard2.locator('[data-action="admin-showcase-status"]').click();
  await confirmAccept(adm, '恢复');
  await adm.waitForTimeout(1300);
  await go(anon, '#/community', '[data-comm-mode="list"]');
  await anon.waitForTimeout(900);
  const anonTxtBack = await anon.locator('#view').innerText();
  ok('管理员恢复上架后：社区公开列表重新展示', anonTxtBack.includes('星野图书漂流站'));
  await shot(adm, 'v3-admin-showcases-1440.png');

  // 非管理员访问后台 → 无权限页
  await go(page, '#/admin', '[data-admin-view], .sc-missing__title');
  await page.waitForTimeout(900);
  const forbidTxt = await page.locator('#view').innerText();
  ok('非管理员访问 #/admin → 显示无权限（非 404/白屏）', /只对管理员开放|无权限/.test(forbidTxt), forbidTxt.replace(/\s+/g, ' ').slice(0, 40));
  await shot(page, 'v3-admin-forbidden-1440.png');

  /* ---------- 10. 私密发布 / 私有不可见 / 我的社区 ---------- */
  log('\n━━ 10. 私密发布、私有不可见提示、我的社区、撤回分享 ━━');
  await go(page, '#/overview', '.view-head, .hero');
  await page.waitForTimeout(500);
  // 种子主/次项目均已发布；克隆导入项目数据新建一个未发布项目来测「未发布 → 私密发布」
  const srcProj = await raw.req('GET', `/api/projects/${pNew.id}`);
  const srcData = srcProj.json?.project?.data || srcProj.json?.data || {};
  const privCreate = await raw.req('POST', '/api/projects', { data: Object.assign({}, srcData, { name: '实验室设备预约系统 · 私密草稿' }) });
  const privPid = privCreate.json?.project?.id || privCreate.json?.project?.project?.id || privCreate.json?.id;
  must(privPid, `创建私密发布测试项目失败 status=${privCreate.status}`);
  await go(page, '#/community', '[data-comm-mode="list"]');
  await page.waitForTimeout(700);
  await page.click('[data-action="comm-publish-pick"]');
  await page.waitForSelector('.pub-pick [data-pick-project]', { timeout: 15000 });
  await page.waitForTimeout(500);
  await page.click(`[data-pick-project="${privPid}"]`);
  await page.waitForSelector('form[data-pub-form]', { timeout: 20000 });
  await page.waitForTimeout(800);
  await page.fill('#pub-title', '实验室设备预约系统 · 私密草稿');
  await page.fill('#pub-tagline', '仅自己可见的发布草稿，用于验证私密分享与下架逻辑。');
  await page.fill('#pub-tags', '实验室 设备预约');
  await page.locator('input[name="visibility"][value="private"]').check({ force: true });
  await page.waitForTimeout(350);
  await page.click('[data-pub-submit]');
  await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(1400);
  const mineRes = await raw.req('GET', '/api/community/showcases?mine=1&limit=50');
  const mineItems = mineRes.json?.items || [];
  const privShare = mineItems.find((s) => /私密草稿/.test(s.title || ''));
  ok('私密发布成功（我的分享可见）', !!privShare, privShare ? `id=${privShare.id} visibility=${privShare.visibility}` : `status=${mineRes.status}`);
  if (privShare) {
    // 匿名访问 → 不可见提示
    await anon.goto(`${BASE}/#/community/${privShare.id}`, { waitUntil: 'domcontentloaded' });
    await anon.waitForSelector('[data-comm-mode="missing"], [data-comm-mode="detail"]', { timeout: 20000 });
    await anon.waitForTimeout(800);
    const anonPriv = await anon.locator('#view').innerText();
    ok('私有分享对匿名访问不泄露内容（统一不可见页）', /暂不可见|私有|不存在/.test(anonPriv) && !anonPriv.includes('仅自己可见的发布草稿'), anonPriv.replace(/\s+/g, ' ').slice(0, 40));
    await shot(anon, 'v3-community-private-1440.png');
    // 匿名列表不含私密标题
    await go(anon, '#/community', '[data-comm-mode="list"]');
    await anon.waitForTimeout(700);
    ok('匿名社区列表不出现私密分享', !(await anon.locator('#view').innerText()).includes('私密草稿'));
    // 我的社区：含私密
    await go(page, '#/community/mine', '[data-comm-mode="mine"]');
    await page.waitForTimeout(900);
    const mineTxt = await page.locator('#view').innerText();
    ok('我的社区：列出公开与私密分享', mineTxt.includes('星野图书漂流站') && mineTxt.includes('私密草稿') && /私密/.test(mineTxt));
    await shot(page, 'v3-community-mine-1440.png');
    // 编辑分享（PATCH）
    await go(page, `#/community/${privShare.id}`, '[data-comm-mode="detail"]');
    await page.waitForTimeout(800);
    await page.click('[data-action="comm-edit"]');
    await page.waitForSelector('form[data-pub-form]', { timeout: 20000 });
    await page.waitForTimeout(700);
    await page.fill('#pub-tagline', '已编辑：仅自己可见的私密草稿。');
    await page.click('[data-pub-submit]');
    await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 25000 }).catch(() => {});
    await page.waitForTimeout(1200);
    const edited = await raw.req('GET', `/api/community/showcases/${privShare.id}`);
    ok('编辑分享（PATCH）：简介已更新', (edited.json?.showcase?.tagline || edited.json?.tagline || '').includes('已编辑'), `status=${edited.status}`);
    // 撤回私密分享
    await page.click('[data-action="comm-delete"]');
    await confirmAccept(page, '撤回');
    await page.waitForTimeout(1300);
    const mineRes2 = await raw.req('GET', '/api/community/showcases?mine=1&limit=50');
    const stillThere = (mineRes2.json?.items || []).some((s) => s.id === privShare.id);
    ok('撤回私密分享成功（我的分享中移除）', !stillThere);
  }

  if (await page.locator('.modal-layer').count()) await closeModal(page);

  /* ---------- 11. V2 九视图回归 + 助手 ---------- */
  log('\n━━ 11. V2 九视图回归 + 工坊 Agent ━━');
  // 切回主项目
  await go(page, '#/overview', '.view-head, .hero');
  await page.waitForTimeout(500);
  await page.click('[data-action="toggle-project-menu"]');
  await page.waitForSelector('.proj-menu', { timeout: 8000 });
  await page.click('[data-action="switch-project"][data-project-id="p_demo_main"]');
  await page.waitForTimeout(1200);
  await waitIdle(page);
  const v2views = [
    ['overview', '#/overview', '.hero__title'],
    ['canvas', '#/canvas', '[data-cv-node]'],
    ['pipeline', '#/pipeline', '.view-pipeline'],
    ['diagrams', '#/diagrams', '.view-diagrams'],
    ['evm', '#/evm', '.view-evm'],
    ['changes', '#/changes', '.view-changes'],
    ['feedback', '#/feedback', '.view-feedback'],
    ['runs', '#/runs', '.run-card'],
    ['profile', '#/profile', '.view-profile'],
  ];
  for (const [key, hash, sel] of v2views) {
    await go(page, hash, sel);
    await page.waitForTimeout(key === 'diagrams' ? 2200 : 700);
    const vErr = await page.locator('#view .view-error').count();
    ok(`V2 回归：${key} 正常渲染`, (await page.locator(sel).count()) >= 1 && vErr === 0, `hash=${hash}`);
  }
  // 图纸 Mermaid 实际渲染
  await go(page, '#/diagrams', '.view-diagrams');
  await page.waitForTimeout(2600);
  const svgCount = await page.locator('.dg-canvas svg, .mermaid svg').count();
  ok('V2 回归：图纸 Mermaid 渲染', svgCount >= 1, `svg=${svgCount}`);
  // 画布节点/边
  await go(page, '#/canvas', '[data-cv-node]');
  await page.waitForTimeout(1200);
  const nodesC = await page.locator('[data-cv-node]').count();
  ok('V2 回归：画布节点与依赖边', nodesC >= 13, `nodes=${nodesC}`);
  // 助手（只读提问）
  await page.click('[data-action="open-assistant"]');
  await page.waitForSelector('.asst-layer.is-open, .asst-drawer', { timeout: 12000 });
  await page.waitForTimeout(600);
  await page.fill('.asst-compose__input', '现在最该做什么？');
  await page.locator('.asst-send, [data-asst-send], .asst-compose__send').first().click();
  await page.waitForFunction(() => {
    const body = document.querySelector('.asst-body');
    return body && /下一步|项目进度|已落笔/.test(body.innerText || '');
  }, null, { timeout: 25000 }).catch(() => {});
  await page.waitForTimeout(700);
  const asstTxt = await page.locator('.asst-body').innerText();
  ok('V2 回归：工坊 Agent 回复正常', /下一步|项目进度|已落笔/.test(asstTxt), '');
  await page.keyboard.press('Escape');
  await page.waitForTimeout(500);

  /* ---------- 12. 移动端 390×844 ---------- */
  log('\n━━ 12. 移动端 390×844（登录/社区/详情/钱包/密钥/导入/执行/成员/后台） ━━');
  const ctxMob = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2, locale: 'zh-CN' });
  const mob = await ctxMob.newPage();
  track(mob, 'mobile');
  await mob.goto(`${BASE}/#/login`, { waitUntil: 'domcontentloaded' });
  await mob.waitForSelector('[data-login-page]', { timeout: 25000 });
  await mob.waitForTimeout(500);
  ok('移动端：登录页可用', (await mob.locator('[data-login-form="password"]').count()) === 1);
  await shot(mob, 'v3-mobile-login-390.png');
  await mob.fill('[data-login-form="password"] [name="account"]', DEMO.account);
  await mob.fill('[data-login-form="password"] [name="password"]', DEMO.password);
  await mob.click('[data-login-form="password"] button[type="submit"]');
  await waitLoggedIn(mob);
  await mob.waitForTimeout(700);
  const overflowOf = async (p) => p.evaluate(() => ({ doc: document.documentElement.scrollWidth, win: window.innerWidth }));
  const noOverflow = async (p, name) => {
    const o = await overflowOf(p);
    return ok(`移动端无横向溢出：${name}`, o.doc <= o.win + 1, `doc=${o.doc} vw=${o.win}`);
  };
  await go(mob, '#/community', '[data-comm-mode="list"]');
  await mob.waitForTimeout(700);
  const mobCards = await mob.locator('.sc-card').count();
  ok('移动端：社区列表展示公开卡片（≥2）', mobCards >= 2, `cards=${mobCards}`);
  await shot(mob, 'v3-mobile-community-390.png');
  await noOverflow(mob, '社区列表');
  const mobDetailHash = `#/community/${mainId}`;
  await go(mob, mobDetailHash, '[data-comm-mode="detail"] .sc-prompt');
  await mob.waitForTimeout(1000);
  ok('移动端：社区两栏详情可读', (await mob.locator('.sc-prompt').count()) === 13 && (await mob.locator('.sc-artifact').count()) === 2);
  await shot(mob, 'v3-mobile-detail-390.png');
  await noOverflow(mob, '社区详情');
  await go(mob, '#/account?tab=wallet', '.acct-tab');
  await mob.waitForTimeout(800);
  await shot(mob, 'v3-mobile-wallet-390.png');
  await noOverflow(mob, '钱包与密钥');
  await go(mob, '#/account?tab=keys', '.acct-tab');
  await mob.waitForTimeout(800);
  await shot(mob, 'v3-mobile-keys-390.png');
  await noOverflow(mob, 'API Key');
  await go(mob, '#/account?tab=bridge', '.acct-tab');
  await mob.waitForTimeout(800);
  await shot(mob, 'v3-mobile-bridge-390.png');
  await noOverflow(mob, 'Bridge');
  // 导入弹层
  await go(mob, '#/overview', '.view-head, .hero');
  await mob.waitForTimeout(500);
  await mob.click('.topbar [data-action="new-project"]');
  await mob.waitForSelector('[data-new-project]', { timeout: 15000 });
  await mob.waitForTimeout(500);
  await mob.locator('input[data-intake-file]').setInputFiles(path.join(FIX, 'e2e-星野图书漂流站.md'));
  await mob.waitForSelector('[data-intake-result]', { timeout: 25000 });
  await mob.waitForTimeout(900);
  await mob.locator('[data-intake-result]').scrollIntoViewIfNeeded().catch(() => {});
  await mob.waitForTimeout(400);
  await shot(mob, 'v3-mobile-intake-390.png');
  await noOverflow(mob, '文档导入弹层');
  await closeModal(mob);
  // 执行弹层
  await go(mob, '#/pipeline?agent=privacy', '.view-pipeline');
  await mob.waitForTimeout(900);
  if (await mob.locator('[data-action="generate-one"]').count()) {
    await mob.locator('[data-action="generate-one"]').first().click().catch(() => {});
    await mob.waitForTimeout(2500);
  }
  if (await mob.locator('[data-action="execute-agent"]').count()) {
    await mob.locator('[data-action="execute-agent"]').first().click();
    await mob.waitForSelector('form[data-exe-form]', { timeout: 15000 });
    await mob.waitForTimeout(700);
    await shot(mob, 'v3-mobile-execute-390.png');
    await noOverflow(mob, 'AI 执行弹层');
    await closeModal(mob);
  } else {
    ok('移动端：执行入口可见', false, '未找到 execute-agent');
  }
  // 成员弹层（V3.1 起窄屏隐藏顶栏成员按钮，入口收进用户菜单）
  await go(mob, '#/overview', '.view-head, .hero');
  await mob.waitForTimeout(600);
  await mob.click('[data-action="toggle-user-menu"]');
  await mob.waitForSelector('.user-menu.is-open', { timeout: 6000 });
  await mob.click('.user-menu [data-action="open-members"]');
  await mob.waitForSelector('.members-inner', { timeout: 15000 });
  await mob.waitForTimeout(800);
  await shot(mob, 'v3-mobile-members-390.png');
  await noOverflow(mob, '成员弹层');
  await closeModal(mob);
  // 移动端后台（admin 登录）
  const ctxMobAdmin = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2, locale: 'zh-CN' });
  const mAdm = await ctxMobAdmin.newPage();
  track(mAdm, 'mobile-admin');
  await mAdm.goto(`${BASE}/#/login`, { waitUntil: 'domcontentloaded' });
  await mAdm.waitForSelector('[data-login-form="password"]', { timeout: 25000 });
  await mAdm.fill('[data-login-form="password"] [name="account"]', ADMIN.account);
  await mAdm.fill('[data-login-form="password"] [name="password"]', ADMIN.password);
  await mAdm.click('[data-login-form="password"] button[type="submit"]');
  await waitLoggedIn(mAdm);
  await go(mAdm, '#/admin', '[data-admin-view]');
  await mAdm.waitForTimeout(1000);
  await shot(mAdm, 'v3-mobile-admin-390.png');
  await noOverflow(mAdm, '管理后台概览');
  await go(mAdm, '#/admin/users', 'tr[data-admin-user-row]');
  await mAdm.waitForTimeout(900);
  await shot(mAdm, 'v3-mobile-admin-users-390.png');
  await noOverflow(mAdm, '管理后台用户表');
  await go(mAdm, '#/admin/orders', '.admin-table--orders');
  await mAdm.waitForTimeout(900);
  await noOverflow(mAdm, '管理后台订单表');
  await go(mAdm, '#/community', '[data-comm-mode="list"]');
  await mAdm.waitForTimeout(800);
  await shot(mAdm, 'v3-mobile-community-loggedin-390.png');
  await noOverflow(mAdm, '移动端社区（已登录）');
  await ctxMobAdmin.close();

  /* ---------- 13. 收尾：重置种子并核对 ---------- */
  log('\n━━ 13. 收尾：重置演示数据并核对干净种子 ━━');
  const rawEnd = rawClient();
  await rawEnd.login(DEMO);
  const resetEnd = await rawEnd.req('POST', '/api/demo/reset', {});
  ok('结束重置演示数据 → 200', resetEnd.status === 200, `status=${resetEnd.status}`);
  await rawEnd.login(DEMO);
  const endProj = await rawEnd.req('GET', '/api/projects');
  const endList = endProj.json?.projects || endProj.json?.items || [];
  ok('重置后：demo 仅 2 个种子项目（导入/发布测试项目已清除）', endList.length === 2 && !endList.some((p) => /星野/.test(p.name || '')), `count=${endList.length}`);
  const endMain = endList.find((p) => /拾光集市/.test(p.name || ''));
  if (endMain) {
    const d = await rawEnd.req('GET', `/api/projects/${endMain.id}`);
    const gen = Number(d.json?.progress?.generated || 0);
    const fresh = Number(d.json?.progress?.fresh || d.json?.progress?.latest || 0);
    const openCh = d.json?.changes?.open;
    ok('重置后：主项目 13 条已生成/最新、无 open 变更', gen === 13 && fresh === 13 && !openCh, `generated=${gen} fresh=${fresh} open=${JSON.stringify(openCh)}`);
  }
  const endShares = await rawEnd.req('GET', '/api/community/showcases?limit=50');
  const endShareItems = endShares.json?.items || [];
  ok('重置后：社区公开分享恢复 2 条', endShareItems.length === 2, `count=${endShareItems.length}`);
  const endRuns = await rawEnd.req('GET', `/api/projects/${endMain?.id || mainPid}/runs?limit=50`);
  ok('重置后：RUN 恢复 3 条', (endRuns.json?.items || []).length === 3, `count=${(endRuns.json?.items || []).length}`);
  const endWallet = await rawEnd.req('GET', '/api/wallet');
  ok('重置后：demo 余额恢复 3280', Number(endWallet.json?.balance) === 3280, `balance=${endWallet.json?.balance}`);
  const endAdmin = rawClient();
  const admLogin = await endAdmin.req('POST', '/api/auth/login', ADMIN);
  ok('重置后：admin 账号可登录', admLogin.status === 200, `status=${admLogin.status}`);
  const endCur = rawClient();
  const curLogin = await endCur.req('POST', '/api/auth/login', CURATOR);
  ok('重置后：curator 账号可登录', curLogin.status === 200, `status=${curLogin.status}`);

  /* ---------- 汇总 ---------- */
  log('\n================ V3 E2E 汇总 ================');
  log(`PASS ${R.pass.length} / FAIL ${R.fail.length}`);
  if (R.fail.length) R.fail.forEach((f) => log(`  FAIL  ${f}`));
  log(`console errors: ${R.console.length}; pageerrors: ${R.pageerror.length}; network anomalies: ${R.net.length}`);
  R.console.slice(0, 10).forEach((x) => log(`  console: ${x.slice(0, 220)}`));
  R.pageerror.slice(0, 10).forEach((x) => log(`  pageerror: ${x.slice(0, 220)}`));
  R.net.slice(0, 12).forEach((x) => log(`  net: ${x.slice(0, 220)}`));
  log(`screenshots: ${R.shots.length} -> ${R.shots.join(', ')}`);
  const report = {
    at: new Date().toISOString(),
    base: BASE,
    pass: R.pass.length,
    fail: R.fail,
    console: R.console,
    pageerror: R.pageerror,
    net: R.net,
    screenshots: R.shots,
    ids: { pNew: pNew?.id || null, shareNew: shareNew?.id || null, newUserId, bridgeTaskId, apiKeyId },
  };
  fs.writeFileSync(path.join(OUT, 'e2e-report.json'), JSON.stringify(report, null, 2), 'utf8');
  await browser.close();
  const okAll = R.fail.length === 0 && R.console.length === 0 && R.pageerror.length === 0 && R.net.length === 0;
  log(okAll ? 'RESULT: ALL GREEN' : 'RESULT: HAS FAILURES (see above)');
  process.exit(okAll ? 0 : 1);
})().catch(async (err) => {
  console.error('\n[E2E ABORT]', err && err.stack ? err.stack : err);
  R.fail.push(`脚本中断：${err?.message || err}`);
  try {
    fs.mkdirSync(OUT, { recursive: true });
    fs.writeFileSync(path.join(OUT, 'e2e-report.json'), JSON.stringify({ at: new Date().toISOString(), pass: R.pass.length, fail: R.fail, console: R.console, pageerror: R.pageerror, net: R.net, screenshots: R.shots, aborted: true }, null, 2), 'utf8');
  } catch { /* ignore */ }
  process.exit(1);
});

function preselectedOr(n) { return n >= 1; }
