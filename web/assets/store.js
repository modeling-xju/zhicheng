/**
 * store.js — 全局状态、元数据归一化与查询助手。
 * 后端 /api/meta 为唯一事实来源；常量仅作字段缺失时的兜底。
 */
import { api } from './api.js';
import {
  APP_FALLBACK,
  STAGES_FALLBACK,
  AGENTS_FALLBACK,
  OPTIONS_FALLBACK,
  FIELD_LABELS_FALLBACK,
  TEMPLATES_FALLBACK,
  FEEDBACK_TAGS_FALLBACK,
  FEEDBACK_OUTCOMES_FALLBACK,
  DETAIL_LEVELS_FALLBACK,
  ALL_FIELDS,
  VIEW_META,
  NAV_ORDER,
  RUN_KINDS_FALLBACK,
  RUN_TRIGGERS_FALLBACK,
  RUN_STATUSES_FALLBACK,
  ASSISTANT_FALLBACK,
} from './constants.js';

const LS_PROJECT = 'zc.projectId';

function uniq(list) {
  return Array.from(new Set(list));
}

function lsGet(key) {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
function lsSet(key, value) {
  try {
    if (value === null || value === undefined) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, String(value));
  } catch {
    /* ignore */
  }
}

function normalizeAgents(rawAgents) {
  const source = Array.isArray(rawAgents) && rawAgents.length ? rawAgents : AGENTS_FALLBACK;
  return source.map((a, i) => {
    const fb = AGENTS_FALLBACK.find((x) => x.key === a.key || x.id === a.id) || {};
    const key = a.key || fb.key || `agent${i + 1}`;
    return {
      ...fb,
      ...a,
      key,
      id: a.id || fb.id || `A${String(i + 1).padStart(2, '0')}`,
      stage: a.stage || fb.stage || 'initiation',
      name: a.name || fb.name || key,
      glyph: a.glyph || fb.glyph || '智',
      en: a.en || fb.en || '',
      tagline: a.tagline || fb.tagline || '',
      deps: (a.deps || fb.deps || []).map((d) => (typeof d === 'string' ? d : d.key || d.agent_key || '')).filter(Boolean),
      feeds: (a.feeds || fb.feeds || []).map((d) => (typeof d === 'string' ? d : d.key || d.agent_key || '')).filter(Boolean),
      inputs: a.inputs || fb.inputs || [],
      outputs: a.outputs || fb.outputs || [],
      produces: a.produces || [],
      rubric: a.rubric || [],
      gates: a.gates || [],
    };
  });
}

function normalizeOptions(raw) {
  const out = {};
  for (const [key, fallback] of Object.entries(OPTIONS_FALLBACK)) {
    const val = raw && Array.isArray(raw[key]) && raw[key].length ? raw[key] : fallback;
    out[key] = val.map((item) => (typeof item === 'string' ? { value: item, label: item } : item));
  }
  if (raw && Array.isArray(raw.outcomes) && raw.outcomes.length) out.outcomes = raw.outcomes;
  if (raw && Array.isArray(raw.issue_tags) && raw.issue_tags.length) out.issue_tags = raw.issue_tags;
  // 某些版本把 outcomes/issue_tags 放在 feedback_*_map 中
  if (raw && raw.feedback_outcome_map && !out.outcomes?.length) {
    out.outcomes = Object.entries(raw.feedback_outcome_map).map(([value, label]) => ({ value, label }));
  }
  if (raw && raw.feedback_tag_map && !out.issue_tags?.length) {
    out.issue_tags = Object.entries(raw.feedback_tag_map).map(([value, label]) => ({ value, label }));
  }
  if (!out.detail_levels || !out.detail_levels.length) out.detail_levels = DETAIL_LEVELS_FALLBACK;
  return out;
}

function normalizeStages(rawStages, agents) {
  let source = Array.isArray(rawStages) && rawStages.length ? rawStages : STAGES_FALLBACK;
  source = source.map((s, i) => {
    const fb = STAGES_FALLBACK.find((x) => x.key === s.key) || STAGES_FALLBACK[i] || {};
    let stageAgents = s.agents || fb.agents || [];
    stageAgents = stageAgents.map((a) => (typeof a === 'string' ? a : a.key || a.agent_key || '')).filter(Boolean);
    if (!stageAgents.length) stageAgents = agents.filter((a) => a.stage === (s.key || fb.key)).map((a) => a.key);
    return {
      key: s.key || fb.key || `stage-${i}`,
      no: s.no ?? fb.no ?? i + 1,
      verb: s.verb || fb.verb || '',
      label: s.label || fb.label || '',
      english: s.english || fb.english || fb.english || '',
      subtitle: s.subtitle || fb.subtitle || '',
      description: s.description || fb.description || '',
      agents: stageAgents,
    };
  });
  // 确保每个 agent 都被归入某个阶段
  for (const a of agents) {
    if (!source.some((s) => s.agents.includes(a.key))) {
      const s = source.find((x) => x.key === a.stage);
      if (s) s.agents.push(a.key);
    }
  }
  return source;
}

function normalizeTemplates(raw) {
  const list = Array.isArray(raw) && raw.length ? raw : TEMPLATES_FALLBACK;
  return list.map((t, i) => ({
    id: t.id || `tpl-${i}`,
    name: t.name || `模板 ${i + 1}`,
    tagline: t.tagline || '',
    data: t.data || {},
  }));
}

function normalizeFeedbackMeta(raw, options) {
  const tagMap = {};
  const outcomeMap = {};
  const tagRows = [];
  const outcomeRows = [];
  const rawTags = raw?.feedback_tag_map;
  if (rawTags && typeof rawTags === 'object' && !Array.isArray(rawTags)) {
    for (const [value, label] of Object.entries(rawTags)) {
      tagMap[value] = label;
      tagRows.push({ value, label });
    }
  } else {
    for (const item of options.issue_tags || FEEDBACK_TAGS_FALLBACK) {
      const t = typeof item === 'string' ? { value: item, label: item } : item;
      tagMap[t.value] = t.label;
      tagRows.push(t);
    }
  }
  const rawOutcomes = raw?.feedback_outcome_map;
  if (rawOutcomes && typeof rawOutcomes === 'object' && !Array.isArray(rawOutcomes)) {
    for (const [value, label] of Object.entries(rawOutcomes)) {
      outcomeMap[value] = label;
      const fb = FEEDBACK_OUTCOMES_FALLBACK.find((x) => x.value === value);
      outcomeRows.push({ value, label, short: fb?.short || label.slice(0, 3) });
    }
  } else {
    for (const item of options.outcomes || FEEDBACK_OUTCOMES_FALLBACK) {
      const o = typeof item === 'string' ? { value: item, label: item } : item;
      outcomeMap[o.value] = o.label;
      outcomeRows.push(o);
    }
  }
  return { tagMap, outcomeMap, tagRows, outcomeRows };
}

function normalizeFieldImpact(raw, agents, fieldLabel) {
  const out = {};
  if (!raw || typeof raw !== 'object') return out;
  const knownFields = new Set(ALL_FIELDS.map((f) => f.key));
  const agentKeys = new Set(agents.map((a) => a.key));
  const agentIds = new Set(agents.map((a) => a.id));
  const isAgentRef = (x) => agentKeys.has(x) || agentIds.has(x);
  const push = (field, refs, label) => {
    if (!field) return;
    const entry = out[field] || (out[field] = { label: label || fieldLabel(field), agents: [] });
    if (label) entry.label = label;
    for (const ref of refs || []) {
      const a = agents.find((x) => x.key === ref || x.id === ref);
      if (a && !entry.agents.some((x) => x.key === a.key)) entry.agents.push(a);
    }
  };
  for (const [key, value] of Object.entries(raw)) {
    if (isAgentRef(key) && Array.isArray(value) && value.every((x) => knownFields.has(x))) {
      for (const f of value) push(f, [key]);
      continue;
    }
    if (value && typeof value === 'object' && !Array.isArray(value)) {
      push(key, value.agents || value.agent_keys || [], value.label);
      continue;
    }
    if (Array.isArray(value)) {
      if (value.every(isAgentRef)) push(key, value);
      else if (value.every((x) => knownFields.has(x))) for (const f of value) push(f, [key]);
    }
  }
  return out;
}

/** 后端 run_kinds / run_triggers / run_statuses 为 [{key,label}]；统一成 {key: label} 映射。 */
function normalizeRunMap(input, fallback) {
  const out = { ...fallback };
  if (Array.isArray(input)) {
    for (const it of input) {
      if (it && typeof it === 'object') {
        const key = it.key ?? it.value ?? it.id;
        if (key != null) out[key] = it.label ?? it.name ?? String(key);
      } else if (typeof it === 'string' && it) {
        out[it] = out[it] || it;
      }
    }
  } else if (input && typeof input === 'object') {
    for (const [k, v] of Object.entries(input)) {
      if (v && typeof v === 'object') out[k] = v.label ?? v.name ?? k;
      else if (v != null) out[k] = v;
    }
  }
  return out;
}

export function normalizeMeta(raw) {
  const data = raw && typeof raw === 'object' ? raw : {};
  const app = { ...APP_FALLBACK, ...(data.app || {}) };
  const agents = normalizeAgents(data.agents);
  const stages = normalizeStages(data.stages, agents);
  const options = normalizeOptions(data.options);
  const fieldLabels = { ...FIELD_LABELS_FALLBACK, ...(data.field_labels || {}) };
  const fieldLabel = (key) => fieldLabels[key] || key;
  const feedback = normalizeFeedbackMeta(data, options);
  const templates = normalizeTemplates(data.project_templates || data.templates);
  const executionOrder = Array.isArray(data.execution_order) && data.execution_order.length ? data.execution_order : agents.map((a) => a.key);
  const agentMap = new Map(agents.map((a) => [a.key, a]));
  const stageMap = new Map(stages.map((s) => [s.key, s]));
  const detailLevels = options.detail_levels || DETAIL_LEVELS_FALLBACK;
  const detailBudgets = { ...Object.fromEntries(detailLevels.map((d) => [d.value, d.budget])), ...(data.detail_budgets || {}) };
  const tokenRange = Array.isArray(data.token_budget_range) && data.token_budget_range.length === 2 ? data.token_budget_range : [1800, 7200];
  const settingsDefaults = { detail_level: 'standard', token_budget: detailBudgets.standard || 5000, include_examples: true, extra_checks: [], ...(data.defaults?.settings || {}) };
  const ai = {
    enabled: false,
    provider: 'deterministic',
    model: null,
    mode_label: '本地规则引擎',
    note: '设置 ZC_LLM_API_KEY 后可启用 DeepSeek 润色；失败会自动回退规则引擎。',
    ...(data.ai || {}),
  };
  const fieldImpact = normalizeFieldImpact(data.field_impact, agents, fieldLabel);
  const assistantRaw = data.assistant && typeof data.assistant === 'object' ? data.assistant : {};
  const assistant = {
    ...ASSISTANT_FALLBACK,
    ...assistantRaw,
    examples: Array.isArray(assistantRaw.examples) && assistantRaw.examples.length ? assistantRaw.examples : ASSISTANT_FALLBACK.examples,
    tools: Array.isArray(assistantRaw.tools) && assistantRaw.tools.length ? assistantRaw.tools : ASSISTANT_FALLBACK.tools,
    risk_levels: { ...ASSISTANT_FALLBACK.risk_levels, ...(assistantRaw.risk_levels || {}) },
  };
  const toolDefs = [...(Array.isArray(data.tools) && data.tools.length ? data.tools : assistant.tools || [])];
  return {
    app,
    agents,
    stages,
    options,
    fieldLabels,
    fieldImpact,
    templates,
    feedback,
    executionOrder,
    agentMap,
    stageMap,
    detailLevels,
    detailBudgets,
    tokenRange,
    settingsDefaults,
    ai,
    rubric: data.rubric || { se: [], pm: [], gates: [] },
    handoffs: data.handoffs || [],
    demoResetAvailable: data.demo_reset_available !== false,
    // v2：助手、运行记录与画布连线元数据
    assistant,
    toolDefs,
    runKinds: normalizeRunMap(data.run_kinds, RUN_KINDS_FALLBACK),
    runTriggers: normalizeRunMap(data.run_triggers, RUN_TRIGGERS_FALLBACK),
    runStatuses: normalizeRunMap(data.run_statuses, RUN_STATUSES_FALLBACK),
    edges: Array.isArray(data.edges) ? data.edges : [],
    // v3：认证 / 版本 / 功能开关（公开 meta 也返回）
    version: data.version || '2.0.0',
    auth: data.auth && typeof data.auth === 'object' ? data.auth : null,
    self: data.self ?? null,
    features: data.features || data.auth?.features || { doc_intake: true, ai_execution: true, community: true, billing: true },
    // v3.1：提示词缓存命中元信息（共享前缀 / 计费说明）
    cache: data.cache && typeof data.cache === 'object' ? data.cache : null,
    raw: data,
  };
}

export const store = {
  meta: null,
  projects: [],
  currentId: null,
  detail: null,
  route: { view: 'overview', sub: null, query: {} },
  booted: false,
  loadingView: false,
  lastError: null,
  viewToken: 0,
};

export function persistProjectId(id) {
  lsSet(LS_PROJECT, id);
}

export function storedProjectId() {
  return lsGet(LS_PROJECT);
}

export async function loadMeta() {
  const raw = await api.meta();
  store.meta = normalizeMeta(raw);
  return store.meta;
}

export async function loadProjects() {
  const data = await api.listProjects();
  const list = Array.isArray(data?.projects) ? data.projects : [];
  store.projects = list;
  const wanted = [store.currentId, storedProjectId()].filter(Boolean);
  let id = wanted.find((x) => list.some((p) => p.id === x)) || list[0]?.id || null;
  store.currentId = id;
  if (id) persistProjectId(id);
  return list;
}

export async function loadDetail(id = store.currentId) {
  if (!id) {
    store.detail = null;
    return null;
  }
  const detail = await api.getProject(id);
  store.detail = detail;
  store.currentId = detail?.project?.id || id;
  persistProjectId(store.currentId);
  syncSummaryFromDetail(detail);
  return detail;
}

function syncSummaryFromDetail(detail) {
  if (!detail?.project) return;
  const p = detail.project;
  const idx = store.projects.findIndex((x) => x.id === p.id);
  if (idx === -1) return;
  const old = store.projects[idx];
  store.projects[idx] = {
    ...old,
    name: p.data?.name || old.name,
    progress: detail.progress || old.progress,
    updated_at: p.updated_at || old.updated_at,
    open_changes: detail.changes?.open ? 1 : 0,
    latest_change: detail.changes?.latest || old.latest_change || null,
    evm: detail.evm ? { spi: detail.evm.spi, cpi: detail.evm.cpi, health: detail.evm.health, health_label: detail.evm.health_label, status_label: detail.evm.status_label, eac: detail.evm.eac, vac: detail.evm.vac } : old.evm,
    feedback: detail.feedback ? { count: detail.feedback.count, avg_rating: detail.feedback.avg_rating } : old.feedback,
    masking: p.masking ? { count: p.masking.count || 0, has_sensitive: !!p.masking.has_sensitive } : old.masking,
    stage: old.stage,
    // v3：权限与社区状态（详情顶层）
    owner: detail.owner ?? old.owner ?? null,
    role: detail.role ?? old.role ?? null,
    members_count: detail.members_count ?? old.members_count ?? 0,
    forked_from: detail.forked_from ?? old.forked_from ?? null,
    published: detail.published ?? old.published ?? null,
    from_doc: detail.from_doc ?? old.from_doc ?? null,
  };
}

/** 切换当前项目并加载聚合详情。 */
export async function selectProject(id) {
  store.currentId = id;
  persistProjectId(id);
  return loadDetail(id);
}

export async function refreshData() {
  await loadProjects();
  if (store.currentId) await loadDetail(store.currentId);
  else store.detail = null;
  return store.detail;
}

/* --------------------------------- 查询助手 -------------------------------- */

export function meta() {
  return store.meta;
}
export function detail() {
  return store.detail;
}
export function project() {
  return store.detail?.project || null;
}
export function projectData() {
  return store.detail?.project?.data || {};
}
export function currentSummary() {
  return store.projects.find((p) => p.id === store.currentId) || null;
}
export function allAgents() {
  return store.meta?.agents || [];
}
export function agentByKey(key) {
  if (!key) return null;
  return store.meta?.agentMap?.get(key) || null;
}
export function agentByRef(ref) {
  if (!ref) return null;
  return allAgents().find((a) => a.key === ref || a.id === ref) || null;
}
export function stageByKey(key) {
  if (!key) return null;
  return store.meta?.stageMap?.get(key) || null;
}
export function stageOfAgent(agentOrKey) {
  const a = typeof agentOrKey === 'string' ? agentByKey(agentOrKey) : agentOrKey;
  if (!a) return null;
  const d = store.detail;
  if (d?.stages) {
    const found = d.stages.find((s) => s.key === a.stage || (s.agents || []).some((x) => x.key === a.key));
    if (found) return found;
  }
  return stageByKey(a.stage);
}
export function fieldLabel(key) {
  return store.meta?.fieldLabels?.[key] || FIELD_LABELS_FALLBACK[key] || key;
}
export function fieldImpact(fieldKey) {
  const entry = store.meta?.fieldImpact?.[fieldKey];
  return entry || { label: fieldLabel(fieldKey), agents: [] };
}
export function optionRows(optionsKey) {
  return store.meta?.options?.[optionsKey] || OPTIONS_FALLBACK[optionsKey] || [];
}
export function optionItem(optionsKey, value) {
  return optionRows(optionsKey).find((o) => o.value === value) || null;
}
export function optionLabel(optionsKey, value) {
  if (value === null || value === undefined || value === '') return '—';
  return optionItem(optionsKey, value)?.label || String(value);
}
export function optionDetail(optionsKey, value) {
  return optionItem(optionsKey, value)?.detail || optionItem(optionsKey, value)?.hint || '';
}
export function feedbackTagLabel(value) {
  return store.meta?.feedback?.tagMap?.[value] || value;
}
export function feedbackOutcomeLabel(value) {
  return store.meta?.feedback?.outcomeMap?.[value] || value;
}
export function feedbackOutcomeShort(value) {
  const row = store.meta?.feedback?.outcomeRows?.find((x) => x.value === value);
  if (row?.short) return row.short;
  return { success: '有效', partial: '部分可用', failed: '效果不佳' }[value] || value || '—';
}
export function feedbackOutcomeTone(value) {
  return { success: 'dai', partial: 'gold', failed: 'cinnabar' }[value] || 'muted';
}
export function templateList() {
  return store.meta?.templates || TEMPLATES_FALLBACK;
}

/* --------------------------- v2：画布缓存（几何重绘用） --------------------------- */

const canvasCache = new Map();

export function writeCanvasCache(id, canvas) {
  if (id && canvas) canvasCache.set(id, canvas);
}
export function readCanvasCache(id) {
  return id ? canvasCache.get(id) || null : null;
}
export function clearCanvasCache(id) {
  if (id) canvasCache.delete(id);
}

/* --------------------------- v2：运行 / 助手元数据 --------------------------- */

export function runKindLabel(kind) {
  return store.meta?.runKinds?.[kind] || kind || '运行';
}
export function runTriggerLabel(trigger) {
  return store.meta?.runTriggers?.[trigger] || trigger || '—';
}
export function runStatusLabel(status) {
  return store.meta?.runStatuses?.[status] || status || '—';
}
export function assistantInfo() {
  return store.meta?.assistant || ASSISTANT_FALLBACK;
}
export function toolLabel(nameOrKey) {
  if (!nameOrKey) return '';
  const list = store.meta?.toolDefs || assistantInfo().tools || [];
  const hit = list.find((t) => t.name === nameOrKey || t.key === nameOrKey || t.tool === nameOrKey);
  return hit?.label || nameOrKey;
}

/** 项目当前状态的快速统计。 */
export function progressStats() {
  const d = store.detail;
  if (!d) return { generated: 0, total: 0, fresh: 0, stale: 0, ready: 0, locked: 0, percent: 0 };
  return d.progress || { generated: 0, total: 13, fresh: 0, stale: 0, ready: 0, locked: 0, percent: 0 };
}

export function promptQualitySummary() {
  const d = store.detail;
  if (!d?.stages) return { pass: 0, warn: 0, fail: 0, scored: 0, avg: 0, remind: [] };
  let pass = 0;
  let warn = 0;
  let fail = 0;
  let sum = 0;
  let scored = 0;
  const remind = [];
  for (const s of d.stages) {
    for (const a of s.agents || []) {
      if (!a.prompt) continue;
      const q = a.prompt.quality || {};
      if (q.status === 'pass') pass += 1;
      else if (q.status === 'warn') warn += 1;
      else if (q.status === 'fail') fail += 1;
      if (typeof q.score === 'number') {
        sum += q.score;
        scored += 1;
      }
      if (q.status && q.status !== 'pass') {
        remind.push({ agent: a, status: q.status, score: q.score, message: (q.checks || []).filter((c) => c.status !== 'pass').map((c) => c.message).filter(Boolean).slice(0, 2) });
      }
    }
  }
  return { pass, warn, fail, scored, avg: scored ? sum / scored : 0, remind };
}

export function routeToHash(view, sub = null, query = null) {
  if (!VIEW_META[view]) view = 'overview';
  let hash = `#/${view}`;
  if (sub) hash += `/${encodeURIComponent(sub)}`;
  const params = new URLSearchParams();
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== null && v !== undefined && v !== '') params.set(k, v);
    }
  }
  const qs = params.toString();
  if (qs) hash += `?${qs}`;
  return hash;
}

export function parseHash(hash = window.location.hash) {
  let raw = String(hash || '').replace(/^#\/?/, '');
  const [pathPart, queryPart = ''] = raw.split('?');
  const segs = pathPart.split('/').filter(Boolean).map((s) => {
    try {
      return decodeURIComponent(s);
    } catch {
      return s;
    }
  });
  let view = VIEW_META[segs[0]] ? segs[0] : 'overview';
  if (view === 'wallet') view = 'account';
  const sub = segs[1] || null;
  const query = {};
  const params = new URLSearchParams(queryPart);
  for (const [k, v] of params.entries()) query[k] = v;
  return { view, sub, query };
}

export { NAV_ORDER, VIEW_META, ALL_FIELDS };
export { lsGet, lsSet };
