/**
 * cacheui.js — V3.1 提示词缓存命中展示工具（共享缓存前缀 / 缓存 chip / 执行缓存徽章）。
 * 数据来源：detail.cache、meta.cache、prompt.cache、execution.cached_tokens|cache_hit_rate|cache_savings_credits。
 * 纯展示：不发起请求、不改变业务状态；字段缺失时优雅降级（不渲染或显示「—」）。
 */
import { esc } from './ui.js';
import { icon } from './icons.js';

export function fmtInt(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}

export function fmtRatio(ratio, digits = 1) {
  const n = Number(ratio);
  if (!Number.isFinite(n)) return '—';
  return `${(n * 100).toFixed(digits)}%`;
}

export function cacheKeyTail(key) {
  const parts = String(key || '').split(':');
  return parts.length > 1 ? parts[parts.length - 1] : String(key || '');
}

/** 共享缓存前缀是否可用（有 prefix_tokens 且未被明确标为不可缓存）。 */
export function cacheUsable(cache) {
  return !!(cache && typeof cache === 'object' && Number(cache.prefix_tokens || 0) > 0 && cache.cacheable !== false);
}

/** 汇总缓存状态：对齐数量、键是否错位、是否存在待对齐条目。 */
export function cacheSummary(cache) {
  if (!cache || typeof cache !== 'object') return null;
  const prompts = Array.isArray(cache.prompts) ? cache.prompts : [];
  const agents = Number(cache.agents ?? prompts.length ?? 0);
  const alignedRaw = cache.aligned;
  const aligned = alignedRaw != null
    ? Number(alignedRaw)
    : prompts.filter((p) => p.generated && p.matches && !p.stale).length;
  const ready = Number(cache.prompts_ready ?? prompts.filter((p) => p.generated).length);
  const staleCount = prompts.filter((p) => p.stale || (p.generated && p.matches === false)).length;
  const expectedKey = cache.expected?.key || '';
  const keyMismatch = !!(expectedKey && cache.key && expectedKey !== cache.key);
  const allAligned = agents > 0 && aligned >= agents && staleCount === 0 && !keyMismatch;
  const prefix = Number(cache.prefix_tokens || 0);
  const total = Number(cache.total_tokens || 0);
  const saved = Number(cache.saved_tokens || 0);
  const ratio = Number.isFinite(Number(cache.saved_ratio)) && cache.saved_ratio != null
    ? Number(cache.saved_ratio)
    : (total > 0 ? saved / total : 0);
  const share = Number.isFinite(Number(cache.prefix_share)) && cache.prefix_share != null
    ? Number(cache.prefix_share)
    : (total > 0 ? prefix / total : 0);
  return {
    prompts, agents, aligned, ready, staleCount, expectedKey, keyMismatch, allAligned,
    prefix, total, saved, ratio, share,
    key: cache.key || '',
    layout: cache.layout || 'zc-cache-v1',
    detail: cache.detail || '',
    notice: cache.notice || '',
    cacheable: cache.cacheable !== false,
    active: cache.active !== false,
  };
}

/* ------------------------------- 流水线 · 缓存带 ------------------------------- */

export function cacheBandHtml(cache, metaCache = {}) {
  if (!cache || typeof cache !== 'object' || !cache.key || !Number(cache.prefix_tokens || 0)) return '';
  const s = cacheSummary(cache);
  if (!s) return '';
  const heading = metaCache?.heading || '共享缓存前缀';
  const layoutTag = s.layout === 'zc-cache-v1' ? 'CACHE v1' : String(s.layout || '').toUpperCase();
  const tone = s.allAligned ? 'ok' : 'warn';
  const stateLabel = s.keyMismatch
    ? `缓存键待更新 · 已对齐 ${s.aligned}/${s.agents}`
    : s.allAligned
      ? `已对齐 ${s.aligned}/${s.agents}`
      : `待对齐 ${s.aligned}/${s.agents}`;
  const notice = s.notice || metaCache?.notice || '';
  const savingsNote = metaCache?.savings_note || '';
  return `<section class="cache-band cache-band--${tone} reveal" data-cache-band data-cache-key="${esc(s.key)}" data-cache-aligned="${esc(String(s.aligned))}" data-cache-agents="${esc(String(s.agents))}" data-cache-prefix="${esc(String(s.prefix))}" aria-label="${esc(heading)}">
    <div class="cache-band__seal" aria-hidden="true"><span>缓</span><i>${esc(layoutTag)}</i></div>
    <div class="cache-band__main">
      <div class="cache-band__kicker">
        <span class="kicker kicker--gold">PROMPT CACHE</span>
        <span class="kicker kicker--muted">${esc(heading)}</span>
        <span class="cache-band__state cache-band__state--${tone}" data-cache-state>${icon(tone === 'ok' ? 'check' : 'alert', 11)} ${esc(stateLabel)}</span>
      </div>
      <p class="cache-band__title">${esc(String(s.agents))} 条提示词共用 <b>${esc(fmtInt(s.prefix))}</b> token 前缀，后续每条可复用</p>
      <p class="cache-band__desc">${icon('spark', 12)} <span>预计省 <b>${esc(fmtInt(s.saved))}</b> tok（<b>${esc(fmtRatio(s.ratio))}</b>）· 前缀占比 ${esc(fmtRatio(s.share))} · 共 ${esc(fmtInt(s.total))} tok · 对齐 <b>${esc(String(s.aligned))}/${esc(String(s.agents))}</b></span></p>
      <div class="cache-band__keyline">
        <span class="cache-band__keylabel">${icon('key', 12)} 缓存键</span>
        <code class="cache-band__key" title="共享缓存键：${esc(s.key)}">${esc(s.key)}</code>
        <span class="cache-band__tail">尾号 <b>${esc(cacheKeyTail(s.key))}</b></span>
        ${s.keyMismatch ? `<span class="cache-band__warn" data-cache-mismatch>${icon('alert', 11)} 档案已变化，重新生成后将启用新键</span>` : ''}
      </div>
      ${notice ? `<p class="cache-band__notice">${icon('info', 12)} <span>${esc(notice)}</span></p>` : ''}
    </div>
    <div class="cache-band__stats" aria-label="缓存前缀统计">
      <div class="cache-stat"><span>共享前缀</span><b>${esc(fmtInt(s.prefix))}</b><small>tok</small></div>
      <div class="cache-stat" title="${esc(savingsNote || '按共享前缀可复用 token 估算的理论节省')}"><span>预计节省</span><b>${esc(fmtInt(s.saved))}</b><small>tok · ${esc(fmtRatio(s.ratio))}</small></div>
      <div class="cache-stat"><span>对齐</span><b>${esc(String(s.aligned))}<i>/${esc(String(s.agents))}</i></b><small>条提示词</small></div>
    </div>
  </section>`;
}

/* ------------------------------ 流水线 · Agent chip ------------------------------ */

/** 每个 Agent 行/卡的缓存 chip：前缀 1,181 · 已对齐 / 待对齐 / 待生成。 */
export function agentCacheChip(cache, agentKey) {
  if (!cache || typeof cache !== 'object' || !Number(cache.prefix_tokens || 0)) return '';
  const s = cacheSummary(cache);
  if (!s) return '';
  const entry = s.prompts.find((p) => p.agent_key === agentKey);
  const total = s.prefix;
  if (!entry) {
    return `<span class="cache-chip cache-chip--muted agent-row__cache" data-agent-cache="${esc(agentKey)}" data-cache-state="none" title="共享缓存前缀 ${esc(fmtInt(total))} tok；当前工序尚未生成带前缀的提示词"><span class="cache-chip__ico">${icon('link', 10)}</span>前缀 ${esc(fmtInt(total))} · 待生成</span>`;
  }
  let tone = 'ok';
  let label = '已对齐';
  if (!entry.generated) { tone = 'muted'; label = '待生成'; }
  else if (entry.stale) { tone = 'warn'; label = '待对齐'; }
  else if (entry.matches === false || (s.key && entry.key && entry.key !== s.key)) { tone = 'warn'; label = '待对齐'; }
  const prefix = Number(entry.prefix_tokens || total);
  const title = `共享缓存前缀 ${fmtInt(prefix)} tok · ${label}${entry.key ? ` · 键 ${entry.key}` : ''}${entry.version ? ` · v${entry.version}` : ''}${entry.stale ? '（提示词待重算 / 版式升级）' : ''}`;
  return `<span class="cache-chip cache-chip--${tone} agent-row__cache" data-agent-cache="${esc(agentKey)}" data-cache-state="${tone}" title="${esc(title)}"><span class="cache-chip__ico">${icon(tone === 'ok' ? 'link' : tone === 'warn' ? 'alert' : 'link', 10)}</span>前缀 ${esc(fmtInt(prefix))} · ${esc(label)}</span>`;
}

/* ------------------------------ 阅读器 · 提示词 chip ------------------------------ */

export function promptCacheChip(promptCache, detailCache, isStale = false) {
  if (!promptCache || typeof promptCache !== 'object' || promptCache.cacheable === false || !Number(promptCache.prefix_tokens || 0)) return '';
  const key = promptCache.key || '';
  const detailKey = detailCache?.key || '';
  const expectedKey = detailCache?.expected?.key || '';
  const keyMismatch = !!(detailKey && key && key !== detailKey) || !!(expectedKey && detailKey && expectedKey !== detailKey);
  const aligned = !isStale && !keyMismatch;
  const tone = aligned ? 'dai' : 'cinnabar';
  const label = aligned ? '已对齐' : (keyMismatch ? '键不匹配' : '待对齐');
  const prefix = Number(promptCache.prefix_tokens || 0);
  const title = `共享缓存前缀 ${fmtInt(prefix)} tok（${fmtInt(promptCache.prefix_chars || 0)} 字符）· 布局 ${promptCache.layout || 'zc-cache-v1'}${key ? ` · 键 ${key}` : ''}${aligned ? '；本条提示词以共享前缀开头，可命中缓存' : '；重新生成后将对齐最新前缀'}`;
  return `<span class="pill pill--${tone} cache-pill" data-prompt-cache="${esc(key)}" data-cache-state="${aligned ? 'ok' : 'warn'}" title="${esc(title)}">${icon(aligned ? 'link' : 'alert', 11)} 共享前缀 ${esc(fmtInt(prefix))} tok · ${esc(label)}</span>`;
}

/* ------------------------------ 执行 · 缓存命中徽章 ------------------------------ */

function fmtSavings(n) {
  const v = Number(n || 0);
  if (!Number.isFinite(v)) return '0';
  return Number.isInteger(v) ? String(v) : v.toFixed(2);
}

/** 归一化执行视图中的缓存字段；无命中返回 null。 */
export function execCache(ex) {
  if (!ex || typeof ex !== 'object') return null;
  const cached = Number(ex.cached_tokens || 0);
  const flagged = ex.cache_hit === true;
  if (!(flagged || cached > 0) || cached <= 0) return null;
  const rate = Number(ex.cache_hit_rate || 0);
  const savings = Number(ex.cache_savings_credits || 0);
  const demo = ex.source === 'demo' || ex.provider === 'demo' || ex.mode === 'demo';
  return {
    cached, rate: Number.isFinite(rate) ? rate : 0, savings: Number.isFinite(savings) ? savings : 0, demo,
  };
}

/** 执行结果 / 执行记录 / Bridge 任务详情里的「缓存命中」徽章。 */
export function execCacheBadge(ex, { compact = false } = {}) {
  const c = execCache(ex);
  if (!c) return '';
  const bits = [`缓存命中 ${fmtInt(c.cached)} tok`];
  if (c.rate > 0) bits.push(fmtRatio(c.rate));
  if (c.savings > 0) bits.push(`理论省 ${fmtSavings(c.savings)} 积分`);
  const title = `本次输入有 ${fmtInt(c.cached)} token 命中共享缓存前缀${c.rate > 0 ? `（命中率 ${fmtRatio(c.rate)}）` : ''}；${c.savings > 0 ? `按缓存折扣理论节省 ${fmtSavings(c.savings)} 积分（实际扣费以计费规则为准）` : '按缓存折扣计费'}。${c.demo ? '演示引擎按真实前缀标记模拟命中。' : ''}`;
  return `<span class="cache-badge cache-badge--hit${compact ? ' cache-badge--sm' : ''}" data-exec-cache="${esc(ex?.id || '')}" data-cached-tokens="${esc(String(c.cached))}" data-cache-rate="${esc(String(c.rate))}" data-cache-savings="${esc(String(c.savings))}" title="${esc(title)}">${icon('link', 11)}<span>${esc(bits.join(' · '))}</span></span>`;
}

/** 缓存命中说明（demo 为模拟标记；BYOK/平台为真实 usage）。 */
export function execCacheNote(ex) {
  const c = execCache(ex);
  if (!c) return '';
  if (c.demo) return '演示引擎按真实前缀标记模拟命中，未调用模型、不扣积分。';
  return '命中 token 由模型真实 usage 返回；实际扣费已按缓存折扣结算。';
}

export function execCacheTitle(ex) {
  const c = execCache(ex);
  if (!c) return '';
  return `缓存命中 ${fmtInt(c.cached)} tok${c.rate > 0 ? `（${fmtRatio(c.rate)}）` : ''}${c.savings > 0 ? ` · 理论省 ${fmtSavings(c.savings)} 积分` : ''}`;
}
