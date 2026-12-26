// QA 截图：node tests/_qa_shots.js
const { chromium } = require('C:/Users/21487/.dsh/profiles/desktop/node_modules/playwright');
const fs = require('fs');
const path = require('path');

const ROUTES = [
  ['overview', '#/overview', 1500],
  ['pipeline', '#/pipeline', 1500],
  ['pipeline-change', '#/pipeline/change', 2200],
  ['diagrams', '#/diagrams', 4500],
  ['evm', '#/evm', 1800],
  ['changes', '#/changes', 1500],
  ['change-detail', '#/changes/CHG-0002', 1600],
  ['feedback', '#/feedback', 1600],
  ['profile', '#/profile', 1600],
];
const VIEWPORTS = [
  ['desktop', 1440, 1000],
  ['mobile', 390, 844],
];

(async () => {
  const outDir = path.join(__dirname, '_out', 'qa');
  fs.mkdirSync(outDir, { recursive: true });
  const browser = await chromium.launch({
    executablePath: 'C:/Users/21487/AppData/Local/ms-playwright/chromium-1248/chrome-win64/chrome.exe',
    headless: true,
  });
  const report = [];
  for (const [vpName, width, height] of VIEWPORTS) {
    const ctx = await browser.newContext({ viewport: { width, height }, deviceScaleFactor: 1 });
    const page = await ctx.newPage();
    const errors = [];
    page.on('console', (msg) => { if (msg.type() === 'error') errors.push(msg.text()); });
    page.on('pageerror', (err) => errors.push('PAGEERROR: ' + err.message));
    page.on('requestfailed', (req) => errors.push('REQFAIL: ' + req.url() + ' ' + (req.failure()?.errorText || '')));
    for (const [name, hash, wait] of ROUTES) {
      errors.length = 0;
      await page.goto('http://127.0.0.1:8787/' + hash, { waitUntil: 'networkidle', timeout: 30000 });
      await page.waitForTimeout(wait);
      // 触发懒渲染：滚到底再回顶，确保图表/懒加载内容进入视口
      await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
      await page.waitForTimeout(700);
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.waitForTimeout(300);
      const file = path.join(outDir, `${name}_${vpName}.png`);
      await page.screenshot({ path: file, fullPage: true });
      const info = await page.evaluate(() => ({
        title: document.title,
        h1: (document.querySelector('h1')?.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 80),
        bodyH: document.body.scrollHeight,
        mermaidSvg: document.querySelectorAll('.diagram-preview svg, .mermaid svg, [data-mermaid] svg').length,
        viewClass: document.querySelector('.view')?.className || '',
      }));
      report.push({ vp: vpName, name, hash, file: path.relative(path.join(__dirname, '..'), file), ...info, errors: [...errors] });
      console.log(`${vpName} ${name} -> ${info.bodyH}px, svg=${info.mermaidSvg}, errors=${errors.length}`);
    }
    await ctx.close();
  }
  fs.writeFileSync(path.join(outDir, 'report.json'), JSON.stringify(report, null, 2));
  const bad = report.filter((r) => r.errors.length);
  console.log('DONE. routes=' + report.length + ' withErrors=' + bad.length);
  if (bad.length) console.log(JSON.stringify(bad, null, 2).slice(0, 4000));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
