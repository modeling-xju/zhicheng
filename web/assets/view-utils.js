/**
 * view-utils.js — 视图共用的小工具：标题拆分、状态映射、next_action 文案与图标等。
 */
import { icon } from './icons.js';
import { esc } from './ui.js';

/** 把项目名拆成「主名 + 副名」，用于工作台与侧栏的两行排版。 */
export function splitTitle(name) {
  const raw = String(name || '').trim();
  if (!raw) return { main: '未命名项目', sub: '' };
  const parts = raw.split(/\s*[·｜|]\s*/).filter(Boolean);
  if (parts.length >= 2) return { main: parts[0], sub: parts.slice(1).join(' · ') };
  const m = raw.match(/^(.{2,18}?)[：:]\s*(.+)$/);
  if (m) return { main: m[1], sub: m[2] };
  return { main: raw, sub: '' };
}

export const AGENT_STATUS = {
  fresh: { label: '最新', short: '最新', tone: 'dai', icon: 'check-circle', desc: '提示词已生成，且与当前档案一致' },
  stale: { label: '待重算', short: '待重算', tone: 'gold', icon: 'alert-circle', desc: '上游或档案已变化，当前版本已过期' },
  ready: { label: '可生成', short: '可生成', tone: 'ink', icon: 'spark', desc: '上游已就绪，可以生成本条提示词' },
  locked: { label: '待上游', short: '待上游', tone: 'muted', icon: 'lock', desc: '还需先生成上游工序' },
};

export function agentStatusMeta(status) {
  return AGENT_STATUS[status] || AGENT_STATUS.ready;
}

export const PROMPT_STATUS = {
  pass: { label: '质检通过', tone: 'dai', icon: 'check-circle' },
  warn: { label: '有提醒', tone: 'gold', icon: 'alert-circle' },
  fail: { label: '未通过', tone: 'cinnabar', icon: 'x-circle' },
  unknown: { label: '待质检', tone: 'muted', icon: 'info' },
};

export function qualityMeta(status) {
  return PROMPT_STATUS[status] || PROMPT_STATUS.unknown;
}

export const HEALTH_META = {
  good: { label: '健康', tone: 'dai', icon: 'shield', note: '进度与成本均在基线内' },
  watch: { label: '关注', tone: 'gold', icon: 'eye', note: '出现偏差苗头，建议调整' },
  risk: { label: '预警', tone: 'cinnabar', icon: 'alert', note: '进度或成本明显偏离基线' },
  unknown: { label: '待评估', tone: 'muted', icon: 'info', note: '档案数据不足，无法评估' },
};

export function healthMeta(key) {
  return HEALTH_META[key] || HEALTH_META.unknown;
}

/** 统一解析 next_action：兼容字段缺省与旧结构。 */
export function resolveNextAction(detail) {
  const d = detail || {};
  const na = d.next_action;
  if (na && typeof na === 'object' && na.type) {
    return {
      type: na.type,
      label: na.label || '',
      message: na.message || '',
      agentKey: na.agent_key || null,
      changeId: na.change_id || null,
    };
  }
  // 兜底：自行推导
  const agents = d.stages?.flatMap((s) => s.agents || []) || [];
  const open = d.changes?.open;
  if (open) {
    return {
      type: 'change',
      label: '有变更待重算',
      message: `变更单 ${open.id} 已生效，${open.remaining?.length ?? open.total ?? 0} 条提示词待按影响顺序重生成。`,
      agentKey: open.remaining?.[0] || null,
      changeId: open.id,
    };
  }
  const next = agents.find((a) => a.is_next);
  if (next) {
    if (next.status === 'stale') {
      return { type: 'generate', label: '待重算', message: `${next.id} ${next.name} 已过期，建议重新生成。`, agentKey: next.key, changeId: null };
    }
    if (next.status === 'ready') {
      return { type: 'generate', label: '下一步', message: `下一步建议生成 ${next.id} ${next.name}。`, agentKey: next.key, changeId: null };
    }
  }
  const waiting = agents.find((a) => a.status === 'ready' || a.status === 'stale');
  if (waiting) {
    return { type: 'generate', label: '可继续', message: `可以生成 ${waiting.id} ${waiting.name}。`, agentKey: waiting.key, changeId: null };
  }
  return { type: 'done', label: '已全部完成', message: '13 条提示词均已生成且为最新；可去体检、反馈或导出交付包。', agentKey: null, changeId: null };
}

export function nextActionIcon(type) {
  if (type === 'change') return 'branch';
  if (type === 'done') return 'check-circle';
  return 'spark';
}

/** 项目进度环/刻度用：返回 stage 级统计（来自 detail.stages[].stats 或自行计算）。 */
export function stageStats(stage) {
  const agents = stage.agents || [];
  const stats = stage.stats || {};
  const total = stats.total ?? agents.length;
  let fresh = stats.fresh ?? 0;
  let stale = stats.stale ?? 0;
  let ready = stats.ready ?? 0;
  let locked = stats.locked ?? 0;
  if (!stage.stats) {
    for (const a of agents) {
      if (a.status === 'fresh') fresh += 1;
      else if (a.status === 'stale') stale += 1;
      else if (a.status === 'ready') ready += 1;
      else if (a.status === 'locked') locked += 1;
    }
  }
  const generated = fresh + stale;
  return { total, fresh, stale, ready, locked, generated, percent: stats.percent ?? (total ? Math.round((generated / total) * 100) : 0) };
}

/** 档案摘要标签（工作台/侧栏用）。 */
export function projectChips(detail, { meta } = {}) {
  const p = detail?.project;
  if (!p) return [];
  const data = p.data || {};
  const opt = (key, value) => meta?.options?.[key]?.find((o) => o.value === value)?.label || value || '—';
  const chips = [];
  if (data.project_type) chips.push({ label: opt('project_types', data.project_type), tone: 'ink' });
  if (data.course_profile) chips.push({ label: opt('course_profiles', data.course_profile), tone: 'muted' });
  if (data.frontend_stack || data.backend_stack) chips.push({ label: [opt('frontend_stacks', data.frontend_stack), opt('backend_stacks', data.backend_stack)].filter(Boolean).join(' + '), tone: 'muted' });
  if (data.database) chips.push({ label: opt('databases', data.database), tone: 'muted' });
  if (data.planned_weeks) chips.push({ label: `${data.elapsed_weeks ?? 0} / ${data.planned_weeks} 周`, tone: 'muted' });
  return chips;
}

/** 空态（无项目）HTML —— 工作台与其他视图共用。 */
export function noProjectState({ meta, compact = false } = {}) {
  const app = meta?.app || {};
  return `<div class="empty-workspace ${compact ? 'empty-workspace--compact' : ''}">
    <div class="empty-workspace__seal">${icon('book', 30)}</div>
    <span class="kicker kicker--cinnabar">NO PROJECT YET</span>
    <h2 class="empty-workspace__title">还没有项目档案</h2>
    <p class="empty-workspace__desc">${esc(app.name || '智程提示词工坊')} 以「项目档案」为起点：先立一份脱敏档案，再沿 立 · 绘 · 造 · 守 · 炼 五阶段，生成 13 条可追溯的提示词与 5 张图纸。</p>
    <div class="empty-workspace__actions">
      <button type="button" class="btn btn--primary" data-action="new-project">${icon('plus', 16)}<span>新建项目</span></button>
      <button type="button" class="btn btn--ghost" data-action="reset-demo">${icon('reset', 16)}<span>恢复演示数据</span></button>
    </div>
    <p class="empty-workspace__hint">${icon('info', 13)} 演示数据会恢复「拾光集市 · 校园二手交易平台」及其全部提示词、图纸与反馈。</p>
  </div>`;
}

/** 格式化阶段英文标签（用于印章/刻度）。 */
export function stageEnglish(stage, fallback = 'INITIATE') {
  return String(stage?.english || fallback || '').toUpperCase();
}

export function fmtMoney(value, { compact = false } = {}) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (compact && Math.abs(n) >= 10000) return `¥${(n / 10000).toFixed(2)} 万`;
  return `¥${n.toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

export function fmtSignedMoney(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return `${n >= 0 ? '+' : '−'}¥${Math.abs(n).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
}

export function fmtRatio(value, digits = 3) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  return n.toFixed(digits);
}

/** 耗时（毫秒）→ 易读时长。 */
export function fmtDuration(ms) {
  const n = Number(ms);
  if (!Number.isFinite(n) || n < 0) return '—';
  if (n < 1000) return `${Math.round(n)} ms`;
  if (n < 60000) return `${(n / 1000).toFixed(1)} s`;
  return `${Math.floor(n / 60000)} 分 ${Math.round((n % 60000) / 1000)} 秒`;
}

export function fmtTokens(value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
  return String(n);
}

/** 当前阶段：第一个未完成阶段，否则最后一阶段。 */
export function currentStage(detail) {
  const stages = detail?.stages || [];
  if (!stages.length) return null;
  const p = detail?.progress || {};
  for (const st of stages) {
    const g = st.stats?.generated ?? 0;
    const t = st.stats?.total ?? (st.agents?.length || 0);
    if (g < t) return st;
  }
  return stages[stages.length - 1];
}

/** 提示词质检汇总：基于各 Agent 当前 prompt。 */
export function qualitySummary(detail) {
  const agents = detail?.stages?.flatMap((s) => s.agents || []) || [];
  const prompts = agents.filter((a) => a.prompt);
  const counts = { pass: 0, warn: 0, fail: 0 };
  let scoreSum = 0;
  for (const a of prompts) {
    const st = a.prompt.quality?.status || 'pass';
    if (counts[st] !== undefined) counts[st] += 1;
    scoreSum += Number(a.prompt.quality?.score ?? 0);
  }
  return {
    count: prompts.length,
    avgScore: prompts.length ? Math.round(scoreSum / prompts.length) : null,
    ...counts,
  };
}
