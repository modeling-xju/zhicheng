// 临时截图脚本：node tests/_shot.js <out.png> [path] [width] [height] [fullPage]
const { chromium } = require('C:/Users/21487/.dsh/profiles/desktop/node_modules/playwright');
const fs = require('fs');
(async () => {
  const out = process.argv[2] || 'tests/_shot.png';
  const path = process.argv[3] || '/';
  const width = parseInt(process.argv[4] || '1440', 10);
  const height = parseInt(process.argv[5] || '1000', 10);
  const fullPage = (process.argv[6] || '0') === '1';
  const browser = await chromium.launch({
    executablePath: 'C:/Users/21487/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe',
    headless: true,
  });
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()); });
  page.on('pageerror', (err) => errors.push('PAGEERROR: ' + err.message));
  await page.goto('http://127.0.0.1:8787' + path, { waitUntil: 'networkidle', timeout: 30000 });
  await page.waitForTimeout(1200);
  fs.mkdirSync(require('path').dirname(out), { recursive: true });
  await page.screenshot({ path: out, fullPage });
  console.log(JSON.stringify({ out, path, width, height, title: await page.title(), errors }, null, 2));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
