/*
 * 真实浏览器验收脚本（Playwright + 本机 Edge）。
 * 用法：NODE_PATH=D:\tools\browser-tools\node_modules node tools\verify_ui.cjs
 * 前置：后端 8080（MySQL 3307）、前端 preview 4173（Vite proxy /api → 8080）。
 * 仅读取与截图，不改业务数据；截图输出 docs/acceptance/jinfengming/realrun/shots。
 */
const { chromium } = require('playwright-core')
const fs = require('node:fs')
const path = require('node:path')

const BASE = process.env.UI_BASE || 'http://127.0.0.1:4173'
const OUT = process.env.UI_OUT || path.resolve(__dirname, '../../../docs/acceptance/jinfengming/realrun/shots')
fs.mkdirSync(OUT, { recursive: true })

const results = []
const issues = []
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'

function bind(page, label) {
  page.on('console', (m) => { if (m.type() === 'error') issues.push(`[${label}] console: ${m.text()}`) })
  page.on('pageerror', (e) => issues.push(`[${label}] pageerror: ${e.message}`))
  page.on('requestfailed', (r) => {
    const f = r.failure()?.errorText || ''
    if (!f.includes('ERR_ABORTED')) issues.push(`[${label}] requestfailed: ${r.method()} ${r.url()} ${f}`)
  })
  page.on('response', (r) => {
    if (r.status() >= 400 && !r.url().includes('favicon')) issues.push(`[${label}] http ${r.status()}: ${r.request().method()} ${r.url()}`)
  })
}
async function shot(page, name, full = false) {
  await page.screenshot({ path: path.join(OUT, `${name}.png`), fullPage: full })
  console.log('  shot', name)
}
async function settle(page, ms = 900) {
  await page.waitForLoadState('networkidle').catch(() => {})
  await page.waitForTimeout(ms)
}
async function login(page, idx) {
  await page.goto(`${BASE}/#/login`, { waitUntil: 'networkidle' })
  await settle(page, 400)
  await page.locator('button.demo-btn').nth(idx).click()
  await page.locator('button[type=submit]').click()
  await page.waitForURL('**/dashboard', { timeout: 15000 })
  await settle(page, 900)
}
async function visit(page, label, route, file, full = false) {
  const before = issues.length
  await page.goto(`${BASE}/#${route}`, { waitUntil: 'networkidle' })
  await settle(page, 800)
  const h1 = (await page.locator('h1').first().innerText().catch(() => '')).replace(/\s+/g, ' ').trim()
  const rows = await page.locator('tbody tr').count().catch(() => 0)
  const cards = await page.locator('.card').count().catch(() => 0)
  results.push({ role: label, route, h1, rows, cards, newIssues: issues.slice(before) })
  console.log(`  ${label} ${route} -> h1="${h1}" rows=${rows} cards=${cards}`)
  await shot(page, file, full)
}

async function main() {
const browser = await chromium.launch({ executablePath: EDGE, headless: true })

// ---------- admin ----------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage(); bind(page, 'admin')
  await page.goto(`${BASE}/#/login`, { waitUntil: 'networkidle' }); await settle(page, 400)
  await shot(page, '01-login')
  await login(page, 0)
  results.push({ role: 'admin', route: '/login', h1: '', rows: 0, cards: 0, newIssues: issues.slice() })
  await shot(page, '02-admin-dashboard')
  await visit(page, 'admin', '/events', '03-admin-events')
  await visit(page, 'admin', '/registrations', '04-admin-registrations')
  await visit(page, 'admin', '/results', '05-admin-results')
  await visit(page, 'admin', '/rankings', '06-admin-rankings')
  await visit(page, 'admin', '/announcements', '07-admin-announcements')
  await visit(page, 'admin', '/statistics', '08-admin-statistics')
  await visit(page, 'admin', '/colleges', '09-admin-colleges')
  await visit(page, 'admin', '/users', '10-admin-users')
  await visit(page, 'admin', '/point-rules', '11-admin-point-rules')
  await visit(page, 'admin', '/audit-logs', '12-admin-audit-logs')
  await visit(page, 'admin', '/profile', '13-admin-profile')
  await ctx.close()
}

// ---------- staff ----------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage(); bind(page, 'staff')
  await login(page, 1)
  await shot(page, '20-staff-dashboard')
  await visit(page, 'staff', '/events', '21-staff-events')
  await visit(page, 'staff', '/registrations', '22-staff-registrations')
  await visit(page, 'staff', '/results', '23-staff-results')
  await visit(page, 'staff', '/rankings', '24-staff-rankings')
  // 无权限页面应被重定向回工作台
  await page.goto(`${BASE}/#/users`, { waitUntil: 'networkidle' }); await settle(page, 600)
  results.push({ role: 'staff', route: '/users (denied)', h1: (await page.locator('h1').first().innerText().catch(() => '')).trim(), rows: 0, cards: 0, newIssues: [] })
  console.log('  staff denied /users -> url', page.url(), 'h1', await page.locator('h1').first().innerText().catch(() => ''))
  await ctx.close()
}

// ---------- athlete ----------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage(); bind(page, 'athlete')
  await login(page, 2)
  await shot(page, '30-athlete-dashboard')
  await visit(page, 'athlete', '/events', '31-athlete-events')
  await visit(page, 'athlete', '/registrations', '32-athlete-registrations')
  await visit(page, 'athlete', '/rankings', '33-athlete-rankings')
  await visit(page, 'athlete', '/statistics', '34-athlete-statistics')
  await visit(page, 'athlete', '/profile', '35-athlete-profile')
  await ctx.close()
}

// ---------- public ----------
{
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 })
  const page = await ctx.newPage(); bind(page, 'public')
  await visit(page, 'public', '/events', '40-public-events')
  await visit(page, 'public', '/rankings', '41-public-rankings')
  await visit(page, 'public', '/announcements', '42-public-announcements')
  await visit(page, 'public', '/statistics', '43-public-statistics')
  await visit(page, 'public', '/login', '44-public-login')
  await ctx.close()
}

// ---------- mobile ----------
{
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true })
  const page = await ctx.newPage(); bind(page, 'mobile')
  await page.goto(`${BASE}/#/login`, { waitUntil: 'networkidle' }); await settle(page, 500)
  await shot(page, '50-mobile-login', true)
  await login(page, 2)
  await page.waitForTimeout(700)
  await shot(page, '51-mobile-athlete-dashboard', true)
  await page.goto(`${BASE}/#/events`, { waitUntil: 'networkidle' }); await settle(page, 700)
  await shot(page, '52-mobile-events', true)
  await ctx.close()
}

await browser.close()
fs.writeFileSync(path.join(OUT, 'ui-check.json'), JSON.stringify({ base: BASE, at: new Date().toISOString(), results, issues }, null, 2), 'utf-8')
console.log('\n=== SUMMARY ===')
console.log('visits:', results.length, 'issues:', issues.length)
if (issues.length) console.log(issues.join('\n'))
}
main().catch((e) => { console.error('FAILED:', e); process.exit(1) })
