const { chromium } = require('C:/Users/21487/.dsh/profiles/desktop/node_modules/playwright');
(async () => {
  const browser = await chromium.launch({ headless: true, executablePath: 'C:/Users/21487/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe' });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errs = [], perr = [];
  page.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  page.on('pageerror', e => perr.push(String(e)));
  await page.goto('http://127.0.0.1:8787/#/login', { waitUntil: 'networkidle' });
  await page.fill('#lg-account', 'demo@zhicheng.local');
  await page.fill('#lg-pass', 'Demo@123456');
  await page.click('.login-submit');
  await page.waitForSelector('.topbar', { timeout: 15000 });
  await page.waitForTimeout(1200);
  await page.locator('.topbar button:has-text("新建项目")').first().click();
  await page.waitForSelector('[data-intake-file]', { state: 'attached', timeout: 10000 });
  await page.setInputFiles('[data-intake-file]', 'docs/projectdoc-samples/乒乓球.docx');
  await page.waitForFunction(() => {
    const el = document.querySelector('input[name="name"]');
    return el && el.value && el.value.includes('乒乓球');
  }, { timeout: 30000 });
  const vals = await page.evaluate(() => {
    const get = (n) => { const e = document.querySelector(`[name="${n}"]`); return e ? e.value : null; };
    return {
      name: get('name'), project_type: get('project_type'), course_profile: get('course_profile'),
      scope: get('scope'), target_users: get('target_users'), entities: get('entities'),
      tech_stack: get('tech_stack'), duration_weeks: get('duration_weeks'),
      status: document.querySelector('[data-intake-status]')?.innerText || '',
      result: document.querySelector('[data-intake-result]')?.innerText || '',
    };
  });
  console.log(JSON.stringify(vals, null, 2));
  await page.screenshot({ path: 'docs/screenshots/v3-intake-doc-1440.png' });
  console.log('console errors:', errs.length, errs.slice(0,3));
  console.log('page errors:', perr.length, perr.slice(0,3));
  await browser.close();
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });

