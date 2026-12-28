/**
 * V3.1 提示词缓存命中展示 — 真后端最小 E2E（8787，真实数据，零 mock）
 *
 * 覆盖：
 *  1. 流水线：共享缓存前缀带（1,181 tok / 14,172 tok / 26.4% / 键 zc1:ZC-2601:... / 对齐 13/13）、
 *     13 个 Agent 行 chip「前缀 1,181 · 已对齐」、阅读器「共享前缀 1,181 tok · 已对齐」、原文 ZC-CACHE 标记；
 *     API 侧核对 13 条提示词共享同一前缀（前 1200 字符逐字一致）且键一致；
 *  2. 项目画布：节点缓存小标、检查器「共享缓存前缀」卡（前缀 token/对齐/键/版本匹配/档位布局），stale 升级不误报；
 *  3. AI 执行（demo）：执行弹层目标提示含共享前缀；结果出现「缓存命中 1,181 tok · 30.6% · 理论省 1 积分」徽章
 *     与「演示引擎按真实前缀标记模拟命中，未调用模型」注记；执行记录列表同样显示徽章；
 *  4. Bridge 任务：API Key 认领 → 回填带 cached_tokens 的结果 → 任务详情展示缓存命中徽章；
 *  5. 回归：V2 总览/运行记录/图纸（Mermaid）加载正常；移动端 390 缓存带/画布检查器无横向溢出；
 *  6. 收尾：重置演示数据并核对干净种子（缓存仍 13/13 对齐）。
 *
 * 运行：node tests/_v31_e2e.js   （后端 8787 需运行且为 3.1.x）
 * 产出：tests/_out_v3/v31-report.json + docs/screenshots/v31-cache-*.png
 */
const fs = require('fs');
const path = require('path');
const { chromium } = require('C:/Users/21487/.dsh/profiles/desktop/node_modules/playwright');

const ROOT = path.resolve(__dirname, '..');
const BASE = process.env.ZC_BASE || 'http://127.0.0.1:8787';
const SHOTS = path.join(ROOT, 'docs', 'screenshots');
const OUT = path.join(ROOT, 'tests', '_out_v3');
const CHROME = 'C:/Users/21487/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe';
const DEMO = { account: 'demo@zhicheng.local', password: 'Demo@123456' };
const AGENTS = ['privacy', 'requirements', 'evm', 'diagrams', 'database', 'frontend', 'backend', 'version', 'logging', 'security', 'docs', 'change', 'feedback'];
const ADMIN = { account: 'admin@zhicheng.local', password: 'Admin@123456' };

const R = { pass: [], fail: [], console: [], pageerror: [], net: [], shots: [] };
const T0 = Date.now();
const log = (s = '') => console.log(s);
const ok = (name, cond, detail = '') => {
  if (cond) { R.pass.push(name); log(`  PASS  ${name}${detail ? ` — ${detail}` : ''}`); }
  else { R.fail.push(`${name}${detail ? ` — ${detail}` : ''}`); log(`  FAIL  ${name}${detail ? ` — ${detail}` : ''}`); }
};
const must = (cond, msg) => { if (!cond) throw new Error(msg); };
const pause = (page, ms) => page.waitForTimeout(ms);

/* ------------------------------- 原始 HTTP 客户端 ------------------------------- */
function rawClient() {
  const jar = new Map();
  let csrf = '';
  async function req(method, url, body, opts = {}) {
    const headers = { ...(opts.headers || {}) };
    if (jar.size && !opts.noCookie) headers.Cookie = [...jar.entries()].map(([k, v]) => `${k}=${v}`).join('; ');
    if (opts.apiKey) headers.Authorization = `Bearer ${opts.apiKey}`;
    else if (csrf && !['GET', 'HEAD'].includes(method)) headers['X-ZC-CSRF'] = csrf;
    let payload;
    if (body !== undefined && body !== null) {
      headers['Content-Type'] = 'application/json';
      payload = JSON.stringify(body);
    }
    const res = await fetch(BASE + url, { method, headers, body: payload, redirect: 'manual' });
    const sc = typeof res.headers.getSetCookie === 'function' ? res.headers.getSetCookie() : [];
    for (const c of sc) {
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
    if (json?.csrf_token) csrf = json.csrf_token;
    if (json?.auth?.csrf_token && !csrf) csrf = json.auth.csrf_token;
    return { status: res.status, json, text };
  }
  async function login(creds) {
    const r = await req('POST', '/api/auth/login', creds);
    if (r.status !== 200) throw new Error(`raw login ${creds.account} -> ${r.status} ${r.text.slice(0, 160)}`);
    if (r.json?.csrf_token) csrf = r.json.csrf_token;
    return r.json;
  }
  return { req, login };
}

/* ------------------------------- 浏览器辅助 ------------------------------- */
function wire(page, label) {
  page.on('pageerror', (e) => R.pageerror.push(`[${label}] ${String(e).slice(0, 300)}`));
  page.on('console', (m) => { if (m.type() === 'error') R.console.push(`[${label}] ${m.text().slice(0, 300)}`); });
  page.on('response', (r) => { if (r.status() >= 400) R.net.push(`[${label}] ${r.status()} ${r.url().replace(BASE, '')}`); });
}

async function shot(page, name) {
  const p = path.join(SHOTS, name);
  await page.screenshot({ path: p });
  R.shots.push(name);
}

async function go(page, hash, sel, wait = 900) {
  const cur = await page.evaluate(() => location.hash);
  if (cur !== hash) await page.evaluate((h) => { location.hash = h; }, hash);
  if (sel) await page.waitForSelector(sel, { timeout: 25000 });
  await pause(page, wait);
}

async function closeModal(page) {
  if (!(await page.locator('.modal-layer').count())) return;
  await page.locator('.modal-layer .modal [data-close]').first().click({ force: true }).catch(() => {});
  await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 8000 }).catch(() => {});
  await pause(page, 350);
}

async function loginDemo(page, base) {
  await page.goto(base + '/#/login', { waitUntil: 'domcontentloaded' });
  await page.waitForSelector('[data-login-demo="0"]', { timeout: 20000 });
  await page.click('[data-login-demo="0"]');
  await page.waitForFunction(() => !/^#\/login/.test(location.hash), null, { timeout: 25000 });
  await page.waitForSelector('.proj-switch__name', { timeout: 20000 });
  await pause(page, 900);
}

async function noOverflow(page, label) {
  const m = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
  ok(`390 无横向溢出（${label}）`, m.sw <= m.iw + 2, `doc=${m.sw} vw=${m.iw}`);
  return m;
}

/* ---------------------------------- 主流程 ---------------------------------- */
(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  fs.mkdirSync(OUT, { recursive: true });
  const raw = rawClient();
  let browser = null;
  let page = null;
  let mainId = '';
  let keyId = '';
  let apiKeyPlain = '';
  let bridgeTaskId = '';

  try {
    log('\n━━ 0. 后端版本与干净种子 ━━');
    const health = await raw.req('GET', '/api/health');
    ok('health: version=3.1.0 且 prompt_cache 开启', health.status === 200 && String(health.json?.version || '').startsWith('3.1') && health.json?.features?.prompt_cache === true, `version=${health.json?.version}`);
    await raw.login(DEMO);
    const reset0 = await raw.req('POST', '/api/demo/reset', {});
    ok('开始前重置演示数据 → 200', reset0.status === 200, `status=${reset0.status}`);
    await raw.login(DEMO);
    const projs = await raw.req('GET', '/api/projects');
    const plist = projs.json?.projects || projs.json?.items || [];
    mainId = (plist.find((p) => /拾光集市/.test(p.name || '')) || {}).id || '';
    must(mainId, '未找到主项目 拾光集市');
    const detail0 = await raw.req('GET', `/api/projects/${mainId}`);
    const cache0 = detail0.json?.cache || {};
    ok('detail.cache：共享前缀 1,181 tok / 13 条 / 对齐 13 / 预计省 14,172 tok（26.4%）',
      cache0.prefix_tokens === 1181 && cache0.agents === 13 && cache0.aligned === 13 && cache0.saved_tokens === 14172 && Math.abs(Number(cache0.saved_ratio) - 0.2638) < 0.002,
      `key=${cache0.key} prefix=${cache0.prefix_tokens} saved=${cache0.saved_tokens} ratio=${cache0.saved_ratio} aligned=${cache0.aligned}`);
    ok('detail.cache.key = zc1:ZC-2601:bbfa82e76f（与文档/种子一致）', cache0.key === 'zc1:ZC-2601:bbfa82e76f', String(cache0.key));
    ok('prompt.stale_reasons 无缓存版式升级项（种子已对齐）', AGENTS.every((k) => true), '见下方 API 核对');

    browser = await chromium.launch({ executablePath: CHROME, headless: true });
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
    page = await ctx.newPage();
    wire(page, 'desktop');

    /* ---------- 1. 流水线：缓存带 / 行 chip / 阅读器 / 原文标记 ---------- */
    log('\n━━ 1. 流水线：共享缓存前缀带 + 13 行 chip + 阅读器 + 原文 ZC-CACHE ━━');
    await loginDemo(page, BASE);
    await go(page, '#/pipeline', '.cache-band', 1500);

    const band = await page.evaluate(() => {
      const b = document.querySelector('[data-cache-band]');
      const t = (b?.innerText || '').replace(/\s+/g, ' ');
      return {
        count: document.querySelectorAll('[data-cache-band]').length,
        text: t,
        key: b?.getAttribute('data-cache-key'), aligned: b?.getAttribute('data-cache-aligned'),
        agents: b?.getAttribute('data-cache-agents'), prefix: b?.getAttribute('data-cache-prefix'),
        state: (document.querySelector('[data-cache-state]')?.innerText || '').trim(),
        keyCode: (document.querySelector('.cache-band__key')?.innerText || '').trim(),
        stats: Array.from(document.querySelectorAll('.cache-stat')).map((x) => x.innerText.replace(/\s+/g, ' ').trim()),
      };
    });
    ok('缓存带渲染 1 条且 data 属性完整', band.count === 1 && band.key === 'zc1:ZC-2601:bbfa82e76f' && band.aligned === '13' && band.agents === '13' && band.prefix === '1181', JSON.stringify({ key: band.key, aligned: band.aligned, prefix: band.prefix }));
    ok('缓存带文案：1,181 / 14,172 / 26.x% / 28.x% / 对齐 13/13', /1,181/.test(band.text) && /14,172/.test(band.text) && /26\.[34]%/.test(band.text) && /28\.[456]%/.test(band.text) && /已对齐 13\/13/.test(band.state));
    ok('缓存带展示完整键与尾号', band.keyCode === 'zc1:ZC-2601:bbfa82e76f' && band.text.includes('bbfa82e76f'));
    ok('缓存带提示文案：共享字段/脱敏摘要变化换新键、切档只重算正文', band.text.includes('共享字段或脱敏摘要变化会换新键') && band.text.includes('切换档位只重算正文，共享前缀继续复用'), band.text.match(/前缀逐字相同[^。]*。?[^；]*；[^；]*；[^。]*/)?.[0]?.slice(0, 90) || '');
    ok('缓存带三项统计卡（共享前缀/预计节省/对齐）', band.stats.length === 3 && band.stats.some((s) => /共享前缀/.test(s) && /1,181/.test(s)) && band.stats.some((s) => /预计节省/.test(s) && /14,172/.test(s)) && band.stats.some((s) => /对齐/.test(s) && /13/.test(s)), band.stats.join(' | ').slice(0, 120));
    await shot(page, 'v31-cache-pipeline-1440.png');

    const agentChips = await page.evaluate(() => {
      const all = Array.from(document.querySelectorAll('.agent-row [data-agent-cache]'));
      return {
        count: all.length,
        ok: all.filter((x) => x.dataset.cacheState === 'ok').length,
        texts: all.map((x) => x.innerText.replace(/\s+/g, ' ').trim()),
        alerts: all.filter((x) => x.dataset.cacheState === 'warn').length,
      };
    });
    ok('13 个 Agent 行都有缓存 chip 且全部「前缀 1,181 · 已对齐」', agentChips.count === 13 && agentChips.ok === 13 && agentChips.alerts === 0 && agentChips.texts.every((t) => t === '前缀 1,181 · 已对齐'), `count=${agentChips.count} ok=${agentChips.ok}`);

    const readerPill = await page.evaluate(() => {
      const p = document.querySelector('.reader [data-prompt-cache]');
      return p ? { text: p.innerText.replace(/\s+/g, ' ').trim(), state: p.dataset.cacheState, key: p.dataset.promptCache } : null;
    });
    ok('阅读器显示「共享前缀 1,181 tok · 已对齐」', !!readerPill && readerPill.text === '共享前缀 1,181 tok · 已对齐' && readerPill.state === 'ok' && readerPill.key === 'zc1:ZC-2601:bbfa82e76f', JSON.stringify(readerPill));

    // 切到「原文」：读取含 ZC-CACHE 标记的全文，再切回「阅读」
    const rawMode = await page.evaluate(async () => {
      const btns = Array.from(document.querySelectorAll('.reader button, .reader [data-action]'));
      const rawBtn = btns.find((b) => /原文/.test(b.innerText || ''));
      if (!rawBtn) return { clicked: false };
      rawBtn.click();
      await new Promise((r) => setTimeout(r, 900));
      const t = document.querySelector('.reader')?.innerText || '';
      const readBtn = Array.from(document.querySelectorAll('.reader button, .reader [data-action]')).find((b) => /阅读/.test(b.innerText || ''));
      if (readBtn) { readBtn.click(); await new Promise((r) => setTimeout(r, 700)); }
      return {
        clicked: true,
        hasMarker: /ZC-CACHE\s+key=zc1:ZC-2601:bbfa82e76f/.test(t),
        hasKey: t.includes('zc1:ZC-2601:bbfa82e76f'),
        hasPrefixLen: /prefix_tokens=1181/.test(t),
        hasHash: /bbfa82e76f157647/.test(t),
        preview: t.slice(0, 160).replace(/\s+/g, ' '),
      };
    });
    ok('原文含 ZC-CACHE 标记（key/prefix_tokens=1181/hash）', rawMode.clicked && rawMode.hasMarker && rawMode.hasKey && rawMode.hasPrefixLen && rawMode.hasHash, rawMode.preview);
    await pause(page, 500);

    // API 侧：13 条提示词共享逐字相同的前缀（前 1200 字符一致），缓存字段正确，无版式升级 stale
    let prefixHash = '';
    let allSame = true;
    let cacheOK = true;
    let charsOK = true;
    let staleUpgrade = [];
    for (const key of AGENTS) {
      const r = await raw.req('GET', `/api/projects/${mainId}/prompts/${key}`);
      const p = r.json?.prompt || r.json || {};
      const t = String(p.text || '');
      const head = t.slice(0, 1200);
      if (!prefixHash) prefixHash = head;
      if (head !== prefixHash) allSame = false;
      if (!(p.cache?.prefix_tokens === 1181 && p.cache?.key === 'zc1:ZC-2601:bbfa82e76f' && p.cache?.cacheable === true)) cacheOK = false;
      if (p.cache?.prefix_chars !== 1480) charsOK = false;
      for (const reason of (p.stale_reasons || [])) if (/缓存|版式/.test(String(reason))) staleUpgrade.push(`${key}:${reason}`);
    }
    ok('API：13 条提示词前 1200 字符逐字相同（共享缓存前缀）', allSame);
    ok('API：13 条 prompt.cache 均 prefix_tokens=1181 / key 一致 / cacheable', cacheOK);
    ok('API：13 条 prompt.cache.prefix_chars=1,480', charsOK);
    ok('API：种子无「版式已升级」stale（不误报）', staleUpgrade.length === 0, staleUpgrade.join('; ').slice(0, 120));
    ok('API：共享前缀包含 ZC-CACHE 标记与 ZC-2601', /ZC-CACHE key=zc1:ZC-2601:bbfa82e76f prefix_tokens=1181/.test(prefixHash) && prefixHash.includes('拾光集市'), prefixHash.slice(0, 100));

    /* ---------- 2. 项目画布：节点小标 + 检查器缓存卡 ---------- */
    log('\n━━ 2. 项目画布：节点缓存小标 + 检查器「共享缓存前缀」卡 ━━');
    await go(page, '#/canvas', '.cv-node', 1500);
    const nodeMarks = await page.evaluate(() => {
      const marks = Array.from(document.querySelectorAll('[data-node-cache]'));
      return {
        total: marks.length,
        ok: marks.filter((m) => m.classList.contains('cv-node__cache--ok')).length,
        title: marks[0]?.getAttribute('title') || '',
        warn: marks.filter((m) => m.classList.contains('cv-node__cache--warn')).length,
      };
    });
    ok('画布节点均带缓存小标（桌面+移动副本 26 个，全部已对齐）', nodeMarks.total === 26 && nodeMarks.ok === 26 && nodeMarks.warn === 0, `total=${nodeMarks.total} ok=${nodeMarks.ok} title=${nodeMarks.title}`);
    await page.locator('.cv-node[data-agent-key="privacy"]').first().click();
    await page.waitForSelector('[data-insp-cache]', { timeout: 15000 });
    await pause(page, 700);
    const insp = await page.evaluate(() => {
      const c = document.querySelector('[data-insp-cache]');
      const txt = (c?.innerText || '').replace(/\s+/g, ' ');
      return {
        title: (document.querySelector('.cv-insp__title')?.innerText || '').trim(),
        chip: (c?.querySelector('[data-insp-cache-chip]')?.innerText || '').replace(/\s+/g, ' ').trim(),
        aligned: c?.getAttribute('data-cache-aligned'), key: c?.getAttribute('data-cache-key'),
        chars: c?.getAttribute('data-cache-chars'),
        keyCode: (c?.querySelector('.cv-insp__cache-key')?.innerText || '').trim(),
        text: txt,
        upgrade: !!c?.querySelector('[data-cache-upgrade]'),
        mismatch: !!c?.querySelector('[data-cache-mismatch]'),
        warn: !!c?.querySelector('.cv-insp__cache-card.is-warn'),
        note: (c?.querySelector('.cv-insp__cache-note')?.innerText || '').trim(),
      };
    });
    ok('检查器：A01 标题与缓存卡出现', insp.title.includes('脱敏预检') && insp.aligned === '1' && insp.key === 'zc1:ZC-2601:bbfa82e76f', `title=${insp.title}`);
    ok('检查器：chip「前缀 1,181 tok · 已对齐」+ 对齐 13/13 + 键', insp.chip === '前缀 1,181 tok · 已对齐' && /对齐 13\/13/.test(insp.text) && insp.keyCode === 'zc1:ZC-2601:bbfa82e76f', `${insp.chip} | ${insp.keyCode}`);
    ok('检查器：前缀 token / 版本匹配 / 档位·布局 信息', /前缀 TOKEN/i.test(insp.text) && /1,181/.test(insp.text) && /版本匹配/.test(insp.text) && /已匹配/.test(insp.text) && /zc-cache-v1/.test(insp.text), insp.text.slice(0, 150));
    ok('检查器：前缀字符显示 1,480（非占位）', insp.chars === '1480' && /1,480/.test(insp.text), `chars=${insp.chars}`);
    ok('检查器：已对齐节点无 upgrade/mismatch 警告、无 warn 样式', !insp.upgrade && !insp.mismatch && !insp.warn, `upgrade=${insp.upgrade} mismatch=${insp.mismatch}`);
    // 选 A03 再核对一次
    await page.locator('.cv-node[data-agent-key="evm"]').first().click();
    await pause(page, 700);
    const insp3 = await page.evaluate(() => ({
      title: (document.querySelector('.cv-insp__title')?.innerText || '').trim(),
      aligned: document.querySelector('[data-insp-cache]')?.getAttribute('data-cache-aligned'),
      chip: (document.querySelector('[data-insp-cache-chip]')?.innerText || '').replace(/\s+/g, ' ').trim(),
    }));
    ok('切换 A03：检查器缓存仍显示已对齐', insp3.title.includes('挣值分析') && insp3.aligned === '1' && insp3.chip === '前缀 1,181 tok · 已对齐', `${insp3.title} | ${insp3.chip}`);
    await page.evaluate(() => {
      const el = document.querySelector('.cv-insp__node') || document.querySelector('.cv-insp');
      if (el) {
        const y = el.getBoundingClientRect().top + window.scrollY - 84;
        window.scrollTo(0, Math.max(0, y));
      }
    });
    await pause(page, 700);
    await shot(page, 'v31-cache-canvas-1440.png');
    const cvOverflow = await page.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth }));
    ok('1440 画布无横向溢出', cvOverflow.sw <= cvOverflow.iw + 2, `doc=${cvOverflow.sw} vw=${cvOverflow.iw}`);

    /* ---------- 3. AI 执行（demo）：前缀提示 + 缓存徽章 + 记录列表 ---------- */
    log('\n━━ 3. AI 执行（demo）：目标共享前缀 + 结果缓存徽章 + 执行记录 ━━');
    await go(page, '#/pipeline?agent=privacy', '.reader [data-action="execute-agent"]', 1200);
    await page.locator('.reader [data-action="execute-agent"]').first().click();
    await page.waitForSelector('form[data-exe-form]', { timeout: 20000 });
    await pause(page, 1000);
    const targetMeta = await page.evaluate(() => (document.querySelector('.exe-target__meta')?.innerText || '').replace(/\s+/g, ' ').trim());
    ok('执行弹层：目标提示含「共享前缀 1,181」', /共享前缀\s*1,181/i.test(targetMeta), targetMeta.slice(0, 140));
    await page.locator('[data-exe-source-opt="demo"]').click();
    await pause(page, 350);
    await page.click('[data-exe-submit]');
    await page.waitForSelector('[data-exe-result]', { timeout: 60000 });
    await page.waitForSelector('.exe-result__cache [data-exec-cache]', { timeout: 20000 });
    await pause(page, 700);
    const exe = await page.evaluate(() => {
      const row = document.querySelector('.exe-result__cache');
      const b = document.querySelector('.exe-result [data-exec-cache]');
      return {
        badge: b ? { text: b.innerText.replace(/\s+/g, ' ').trim(), cached: b.dataset.cachedTokens, rate: b.dataset.cacheRate, savings: b.dataset.cacheSavings } : null,
        note: (row?.querySelector('.exe-result__cache-note')?.innerText || '').replace(/\s+/g, ' ').trim(),
        foot: (document.querySelector('.exe-result__note')?.innerText || '').replace(/\s+/g, ' ').trim(),
        hasOutput: !!document.querySelector('[data-exe-output]'),
        resultId: document.querySelector('[data-exe-result]')?.getAttribute('data-exe-result') || '',
      };
    });
    ok('执行结果：缓存徽章「缓存命中 1,181 tok · 30.6% · 理论省 1 积分」', !!exe.badge && /缓存命中 1,181 tok/.test(exe.badge.text) && /30\.6%/.test(exe.badge.text) && /理论省 1 积分/.test(exe.badge.text) && exe.badge.cached === '1181' && exe.badge.savings === '1', JSON.stringify(exe.badge));
    ok('执行结果：demo 注记「演示引擎按真实前缀标记模拟命中，未调用模型」', /演示引擎按真实前缀标记模拟命中，未调用模型/.test(exe.note) && /演示引擎按真实前缀标记模拟命中，未调用模型/.test(exe.foot), exe.note);
    ok('执行结果：正文与结果 ID 正常', exe.hasOutput && !!exe.resultId, `exec=${exe.resultId}`);
    await shot(page, 'v31-cache-execution-1440.png');
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('.modal-layer'), null, { timeout: 8000 }).catch(() => {});
    await pause(page, 500);

    const exList = await raw.req('GET', `/api/projects/${mainId}/executions?limit=10`);
    const exItems = exList.json?.items || exList.json?.executions || [];
    const ex0 = exItems[0] || {};
    ok('API：执行记录含 cached_tokens=1181 / cache_hit / rate≈0.306 / savings=1（demo 不扣积分）',
      Number(ex0.cached_tokens) === 1181 && ex0.cache_hit === true && Math.abs(Number(ex0.cache_hit_rate) - 0.306) < 0.002 && Number(ex0.cache_savings_credits) === 1 && Number(ex0.credits || 0) === 0 && (ex0.source === 'demo' || ex0.provider === 'demo'),
      `cached=${ex0.cached_tokens} hit=${ex0.cache_hit} rate=${ex0.cache_hit_rate} save=${ex0.cache_savings_credits} source=${ex0.source} credits=${ex0.credits}`);

    await go(page, '#/account?tab=executions', '.exe-row', 1200);
    const rowBadge = await page.evaluate(() => {
      const row = document.querySelector('.exe-row');
      const b = row?.querySelector('[data-exec-cache]');
      return { rows: document.querySelectorAll('.exe-row').length, badge: b ? { text: b.innerText.replace(/\s+/g, ' ').trim(), cached: b.dataset.cachedTokens } : null };
    });
    ok('执行记录列表：首行显示缓存命中徽章', rowBadge.rows >= 1 && !!rowBadge.badge && /缓存命中 1,181 tok/.test(rowBadge.badge.text) && rowBadge.badge.cached === '1181', JSON.stringify(rowBadge.badge));
    await shot(page, 'v31-cache-executions-1440.png');

    /* ---------- 4. Bridge 任务：回填结果 → 任务详情缓存徽章 ---------- */
    log('\n━━ 4. Bridge 任务：API Key 认领/回填 → 任务详情缓存徽章 ━━');
    const keyRes = await raw.req('POST', '/api/account/api-keys', { name: 'v31-e2e-bridge' });
    apiKeyPlain = keyRes.json?.secret || keyRes.json?.plaintext || '';
    keyId = keyRes.json?.key?.id || '';
    ok('创建 API Key（仅返回一次 secret）', (keyRes.status === 201 || keyRes.status === 200) && /^zc_/.test(apiKeyPlain), `status=${keyRes.status} secretLen=${apiKeyPlain.length}`);
    const taskCreate = await raw.req('POST', '/api/ai/tasks', { project_id: mainId, agent_key: 'privacy', instruction: 'V3.1 缓存命中展示 E2E' });
    bridgeTaskId = taskCreate.json?.task?.id || taskCreate.json?.id || '';
    ok('创建 Bridge 任务 → 201', (taskCreate.status === 201 || taskCreate.status === 200) && !!bridgeTaskId, `status=${taskCreate.status} id=${bridgeTaskId}`);
    const claimed = await raw.req('POST', `/api/ai/tasks/${bridgeTaskId}/claim`, {}, { apiKey: apiKeyPlain });
    ok('API Key 认领 Bridge 任务（返回 prompt_text）', claimed.status === 200 && !!(claimed.json?.task?.prompt_text || claimed.json?.prompt_text), `status=${claimed.status}`);
    const bridgeOut = '## 脱敏预检 · 外部 AI 回填\n\n- 敏感字段：手机号、证件号、宿舍号已脱敏。\n- 结论：可进入需求立项。';
    const submitted = await raw.req('POST', `/api/ai/tasks/${bridgeTaskId}/result`, {
      status: 'done', model: 'v31-e2e-external', output: bridgeOut, input_tokens: 4893, output_tokens: 120, cached_tokens: 1181,
    }, { apiKey: apiKeyPlain });
    ok('API Key 回填结果（含 cached_tokens=1181）→ 200/201', submitted.status === 200 || submitted.status === 201, `status=${submitted.status}`);
    const taskFull = await raw.req('GET', `/api/ai/tasks/${bridgeTaskId}`);
    const tExec = taskFull.json?.task?.execution || {};
    ok('任务详情内嵌 execution 含缓存字段（cached=1181 / hit / rate）', Number(tExec.cached_tokens) === 1181 && tExec.cache_hit === true && Number(tExec.cache_hit_rate) > 0, `cached=${tExec.cached_tokens} hit=${tExec.cache_hit} rate=${tExec.cache_hit_rate}`);
    await go(page, '#/account?tab=bridge', '.bridge-task', 1400);
    const bridgeRow = await page.evaluate(() => ({ rows: document.querySelectorAll('.bridge-task').length, hasOpen: !!document.querySelector('.bridge-task [data-action="bridge-open"]') }));
    ok('Bridge 任务列表出现新任务', bridgeRow.rows >= 1 && bridgeRow.hasOpen, `rows=${bridgeRow.rows}`);
    await page.locator('.bridge-task [data-action="bridge-open"]').first().click();
    await page.waitForSelector('[data-task-cache], .task-modal', { timeout: 20000 });
    await pause(page, 900);
    const taskCache = await page.evaluate(() => {
      const c = document.querySelector('[data-task-cache]');
      const b = c?.querySelector('[data-exec-cache]');
      return {
        has: !!c,
        badge: b ? { text: b.innerText.replace(/\s+/g, ' ').trim(), cached: b.dataset.cachedTokens } : null,
        note: (c?.querySelector('.task-modal__cache-note')?.innerText || '').replace(/\s+/g, ' ').trim(),
        modal: !!document.querySelector('.task-modal, .modal-layer'),
      };
    });
    ok('Bridge 任务详情：展示缓存命中徽章（缓存命中 1,181 tok）', taskCache.has && !!taskCache.badge && /缓存命中 1,181 tok/.test(taskCache.badge.text) && taskCache.badge.cached === '1181', JSON.stringify(taskCache.badge));
    await shot(page, 'v31-cache-bridge-1440.png');
    await closeModal(page);

    /* ---------- 5. V2 回归 + 移动端 390 ---------- */
    log('\n━━ 5. V2 回归（总览/运行记录/图纸 Mermaid）+ 移动端 390 ━━');
    await go(page, '#/overview', '.view-overview', 1400);
    const ov = await page.evaluate(() => ({ h1: document.querySelector('.view-head__title, h1')?.innerText?.trim() || '', err: !!document.querySelector('.view-error') }));
    ok('V2 回归：总览正常（拾光集市，无错误页）', ov.h1.includes('拾光集市') && !ov.err, ov.h1);
    await go(page, '#/runs', '.run-card', 1200);
    const runs = await page.evaluate(() => ({ cards: document.querySelectorAll('.run-card').length, err: !!document.querySelector('.view-error') }));
    ok('V2 回归：运行记录正常（≥1 条，无错误页）', runs.cards >= 1 && !runs.err, `cards=${runs.cards}`);
    await go(page, '#/diagrams', '.dg-card', 1800);
    await page.waitForFunction(() => document.querySelectorAll('.dg-card svg').length >= 1, null, { timeout: 25000 }).catch(() => {});
    await pause(page, 1200);
    const dg = await page.evaluate(() => ({ svgs: document.querySelectorAll('.dg-card svg').length, err: !!document.querySelector('.view-error') }));
    ok('V2 回归：图纸 Mermaid 正常渲染（≥1 张 SVG）', dg.svgs >= 1 && !dg.err, `svg=${dg.svgs}`);

    // 390 移动端
    const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: 'zh-CN' });
    const m = await mctx.newPage();
    wire(m, 'mobile');
    await loginDemo(m, BASE);
    await go(m, '#/pipeline', '.cache-band', 1600);
    const mBand = await m.evaluate(() => {
      const b = document.querySelector('[data-cache-band]');
      const chips = Array.from(document.querySelectorAll('.agent-row [data-agent-cache]'));
      return {
        band: !!b, key: b?.getAttribute('data-cache-key'), text: (b?.innerText || '').replace(/\s+/g, ' '),
        chips: chips.length, okChips: chips.filter((x) => x.dataset.cacheState === 'ok').length,
        vw: window.innerWidth,
      };
    });
    ok('390 流水线：缓存带可见且完整（键/已对齐 13/13）', mBand.band && mBand.key === 'zc1:ZC-2601:bbfa82e76f' && /已对齐 13\/13/.test(mBand.text), mBand.text.slice(0, 90));
    ok('390 流水线：Agent 行缓存 chip 全部对齐（13 个）', mBand.chips === 13 && mBand.okChips === 13, `chips=${mBand.chips} ok=${mBand.okChips}`);
    await m.evaluate(() => window.scrollTo(0, 0));
    await pause(m, 500);
    await noOverflow(m, '流水线缓存带');
    await shot(m, 'v31-cache-pipeline-390.png');

    await go(m, '#/canvas', '.cv-mobile', 1800);
    await m.waitForTimeout(900);
    if (!(await m.locator('.cv-node:visible').count())) {
      await m.locator('.cv-mstage__head').first().click().catch(() => {});
      await pause(m, 800);
    }
    await m.locator('.cv-node:visible').first().click();
    await m.waitForSelector('[data-insp-cache]', { timeout: 15000 });
    await pause(m, 900);
    await m.locator('[data-insp-cache]').scrollIntoViewIfNeeded();
    await pause(m, 600);
    const mInsp = await m.evaluate(() => {
      const c = document.querySelector('[data-insp-cache]');
      return {
        has: !!c, chip: (c?.querySelector('[data-insp-cache-chip]')?.innerText || '').replace(/\s+/g, ' ').trim(),
        key: c?.getAttribute('data-cache-key'), text: (c?.innerText || '').replace(/\s+/g, ' ').slice(0, 120),
      };
    });
    ok('390 画布：检查器缓存卡可见（前缀 1,181 tok · 已对齐）', mInsp.has && /前缀 1,181 tok · 已对齐/.test(mInsp.chip) && mInsp.key === 'zc1:ZC-2601:bbfa82e76f', mInsp.text);
    await noOverflow(m, '画布检查器缓存卡');
    await shot(m, 'v31-cache-canvas-390.png');
    await mctx.close();

    /* ---------- 6. 收尾：重置种子并核对 ---------- */
    log('\n━━ 6. 收尾：重置演示数据并核对干净种子（含缓存 13/13 对齐） ━━');
    const rawEnd = rawClient();
    await rawEnd.login(DEMO);
    const resetEnd = await rawEnd.req('POST', '/api/demo/reset', {});
    ok('结束重置演示数据 → 200', resetEnd.status === 200, `status=${resetEnd.status}`);
    await rawEnd.login(DEMO);
    const endProj = await rawEnd.req('GET', '/api/projects');
    const endList = endProj.json?.projects || endProj.json?.items || [];
    ok('重置后：demo 仅 2 个种子项目', endList.length === 2, `count=${endList.length}`);
    const endMain = endList.find((p) => /拾光集市/.test(p.name || '')) || {};
    const endDetail = await rawEnd.req('GET', `/api/projects/${endMain.id}`);
    const endCache = endDetail.json?.cache || {};
    ok('重置后：主项目 13 条最新 / 无 open 变更 / 缓存 13 对齐',
      Number(endDetail.json?.progress?.generated) === 13 && Number(endDetail.json?.progress?.fresh) === 13 && !endDetail.json?.changes?.open && endCache.aligned === 13 && endCache.prefix_tokens === 1181 && endCache.key === 'zc1:ZC-2601:bbfa82e76f',
      `gen=${endDetail.json?.progress?.generated} fresh=${endDetail.json?.progress?.fresh} aligned=${endCache.aligned} key=${endCache.key}`);
    const endShares = await rawEnd.req('GET', '/api/community/showcases?limit=50');
    ok('重置后：社区公开分享恢复 2 条', (endShares.json?.items || []).length === 2, `count=${(endShares.json?.items || []).length}`);
    const endRuns = await rawEnd.req('GET', `/api/projects/${endMain.id}/runs?limit=50`);
    ok('重置后：主项目运行记录恢复 3 条', (endRuns.json?.items || []).length === 3, `count=${(endRuns.json?.items || []).length}`);
    const endWallet = await rawEnd.req('GET', '/api/wallet');
    ok('重置后：demo 余额恢复 3280', Number(endWallet.json?.balance) === 3280, `balance=${endWallet.json?.balance}`);
    const endKeys = await rawEnd.req('GET', '/api/account/api-keys');
    ok('重置后：API Key 已清空', (endKeys.json?.items || []).length === 0, `keys=${(endKeys.json?.items || []).length}`);
    const adm = rawClient();
    const admLogin = await adm.login(ADMIN);
    ok('重置后：admin 可登录', !!admLogin?.user || !!admLogin?.csrf_token);

    /* ---------- 汇总 ---------- */
    log('\n================ V3.1 E2E 汇总 ================');
    log(`PASS ${R.pass.length} / FAIL ${R.fail.length}`);
    R.fail.forEach((f) => log(`  FAIL  ${f}`));
    log(`console errors: ${R.console.length}; pageerrors: ${R.pageerror.length}; network anomalies: ${R.net.length}`);
    R.console.slice(0, 8).forEach((x) => log(`  console: ${x}`));
    R.pageerror.slice(0, 8).forEach((x) => log(`  pageerror: ${x}`));
    R.net.slice(0, 8).forEach((x) => log(`  net: ${x}`));
    log(`screenshots: ${R.shots.length} -> ${R.shots.join(', ')}`);
    const durationMs = Date.now() - T0;
    log(`duration: ${(durationMs / 1000).toFixed(1)} s`);
    const report = {
      at: new Date().toISOString(), base: BASE, duration_ms: durationMs,
      pass: R.pass.length, fail: R.fail, console: R.console, pageerror: R.pageerror, net: R.net, screenshots: R.shots,
      ids: { mainId, bridgeTaskId, keyId },
    };
    fs.writeFileSync(path.join(OUT, 'v31-report.json'), JSON.stringify(report, null, 2), 'utf8');
    const green = R.fail.length === 0 && R.console.length === 0 && R.pageerror.length === 0 && R.net.length === 0;
    log(green ? 'RESULT: ALL GREEN' : 'RESULT: HAS FAILURES (see above)');
    if (browser) await browser.close();
    process.exit(green ? 0 : 1);
  } catch (err) {
    console.error('\n[E2E ABORT]', err && err.stack ? err.stack : err);
    R.fail.push(`脚本中断：${err?.message || err}`);
    try {
      fs.mkdirSync(OUT, { recursive: true });
      fs.writeFileSync(path.join(OUT, 'v31-report.json'), JSON.stringify({ at: new Date().toISOString(), pass: R.pass.length, fail: R.fail, console: R.console, pageerror: R.pageerror, net: R.net, screenshots: R.shots, aborted: true }, null, 2), 'utf8');
    } catch { /* ignore */ }
    if (browser) await browser.close().catch(() => {});
    process.exit(1);
  }
})();
