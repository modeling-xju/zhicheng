/**
 * views/evm.js — 挣值体检：把 SPI / CPI / EAC 讲成人话，并给出可执行动作。
 */
import { icon } from '../icons.js';
import { store } from '../store.js';
import { esc, fmtDateTime, toast } from '../ui.js';
import {
  noProjectState, healthMeta, fmtMoney, fmtSignedMoney, fmtRatio, qualityMeta,
} from '../view-utils.js';
import { icon as _icon } from '../icons.js';

export function load(ctx) {
  return { data: null, error: null };
}

function ratioTone(v, { invert = false } = {}) {
  const n = Number(v);
  if (!Number.isFinite(n)) return 'muted';
  const good = invert ? n <= 1 : n >= 0.98;
  const bad = invert ? n > 1.05 : n < 0.9;
  if (bad) return 'cinnabar';
  if (!good) return 'gold';
  return 'dai';
}

function toneColor(tone) {
  return { dai: '#2f6b5a', gold: '#b78a3c', cinnabar: '#c0532b', ink: '#1c2a24', muted: '#8b8778' }[tone] || '#1c2a24';
}

function statusWord(kind, value) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '—';
  const eps = 0.005;
  if (kind === 'spi') return n > 1 + eps ? '进度超前' : n < 1 - eps ? '进度滞后' : '进度符合';
  return n > 1 + eps ? '成本节约' : n < 1 - eps ? '成本超支' : '成本符合';
}

function formulaValue(evm, name) {
  const list = evm?.formulas || [];
  const hit = list.find((f) => (f.name || '').toUpperCase() === name.toUpperCase());
  return hit?.formula || '';
}

function renderGauge({ label, value, kind, status, note }) {
  const n = Number(value);
  const has = Number.isFinite(n);
  const clamped = has ? Math.max(0.6, Math.min(1.4, n)) : 1;
  const left = ((clamped - 0.6) / 0.8) * 100;
  const tone = kind === 'cpi' ? ratioTone(n) : ratioTone(n);
  const zoneLeft = ((0.8 - 0.6) / 0.8) * 100;
  const zoneWidth = ((1.2 - 0.8) / 0.8) * 100;
  const oneLeft = ((1.0 - 0.6) / 0.8) * 100;
  return `<div class="gauge gauge--${tone}">
    <div class="gauge__head">
      <div class="gauge__headline">
        <span class="kicker">${esc(label)}</span>
        <div class="gauge__value-row">
          <span class="gauge__value" data-evm-kpi="${esc(kind)}">${has ? fmtRatio(n, 3) : '—'}</span>
          <span class="pill pill--${tone}">${icon(tone === 'dai' ? 'check-circle' : tone === 'gold' ? 'eye' : 'alert', 12)} ${esc(status)}</span>
        </div>
      </div>
      <div class="gauge__note">
        <b>${kind === 'spi' ? '进度绩效指数' : '成本绩效指数'}</b>
        <span>${esc(note)}</span>
      </div>
    </div>
    <div class="gauge__track" role="img" aria-label="${esc(label)} ${has ? fmtRatio(n, 3) : '无数据'}，基准 1.0">
      <span class="gauge__zone" style="left:${zoneLeft}%;width:${zoneWidth}%"></span>
      <span class="gauge__tick" style="left:0%"><i></i><em>0.6</em></span>
      <span class="gauge__tick gauge__tick--one" style="left:${oneLeft}%"><i></i><em>1.0</em></span>
      <span class="gauge__tick" style="left:100%"><i></i><em>1.4</em></span>
      ${has ? `<span class="gauge__pin gauge__pin--${tone}" style="left:${left}%"><i></i><b>${fmtRatio(n, 3)}</b></span>` : ''}
    </div>
    <div class="gauge__foot"><span>0.6 严重偏离</span><span>0.8–1.2 可接受区间</span><span>1.4 以上</span></div>
  </div>`;
}

function renderBars(evm) {
  const rows = [
    { key: 'pv', label: 'PV 计划价值', value: evm.pv, color: '#2f6b5a', hint: '按计划应完成的工作价值' },
    { key: 'ev', label: 'EV 挣得价值', value: evm.ev, color: '#b78a3c', hint: '实际完成工作对应的预算价值' },
    { key: 'ac', label: 'AC 实际成本', value: evm.ac, color: '#c0532b', hint: '实际已发生的成本' },
  ];
  const max = Math.max(1, ...rows.map((r) => Number(r.value) || 0), Number(evm.bac) || 0);
  return `<div class="evm-bars" role="img" aria-label="PV、EV 与 AC 对比条">
    ${rows.map((r) => {
      const n = Number(r.value) || 0;
      const pct = Math.max(1.2, Math.round((n / max) * 1000) / 10);
      return `<div class="evm-bars__row" data-evm-bar="${r.key}">
        <div class="evm-bars__label"><span class="legend-dot" style="background:${r.color}"></span><b>${esc(r.label)}</b><span class="evm-bars__hint">${esc(r.hint)}</span></div>
        <div class="evm-bars__track"><span class="evm-bars__fill" style="width:${pct}%;background:${r.color}"><i>${fmtMoney(n)}</i></span></div>
      </div>`;
    }).join('')}
    <div class="evm-bars__scale"><span>0</span><span>${fmtMoney(Math.round(max * 0.5))}</span><span>${fmtMoney(max)}</span></div>
  </div>`;
}

function renderDeltaChart(evm) {
  const sv = Number(evm.sv) || 0;
  const cv = Number(evm.cv) || 0;
  const max = Math.max(1, Math.abs(sv), Math.abs(cv));
  const rows = [
    { key: 'sv', label: 'SV 进度偏差', sub: 'EV − PV', value: sv, positive: '进度超前', negative: '进度滞后', posColor: '#2f6b5a', negColor: '#b56a2c' },
    { key: 'cv', label: 'CV 成本偏差', sub: 'EV − AC', value: cv, positive: '成本节约', negative: '成本超支', posColor: '#2f6b5a', negColor: '#c0532b' },
  ];
  return `<div class="evm-delta" role="img" aria-label="SV 与 CV 偏差条">
    ${rows.map((r) => {
      const pct = Math.max(2, Math.round((Math.abs(r.value) / max) * 46));
      const pos = r.value >= 0;
      return `<div class="evm-delta__row" data-evm-delta="${r.key}">
        <div class="evm-delta__label"><b>${esc(r.label)}</b><span>${esc(r.sub)}</span></div>
        <div class="evm-delta__track">
          <span class="evm-delta__zero"></span>
          <span class="evm-delta__fill" style="left:${pos ? 50 : 50 - pct}%;width:${pct}%;background:${pos ? r.posColor : r.negColor}"></span>
        </div>
        <div class="evm-delta__value"><b class="tone-${pos ? 'dai' : 'cinnabar'}">${fmtSignedMoney(r.value)}</b><span>${esc(pos ? r.positive : r.negative)}</span></div>
      </div>`;
    }).join('')}
  </div>`;
}

function renderEacChart(evm) {
  const bac = Number(evm.bac) || 0;
  const eac = Number(evm.eac) || 0;
  const max = Math.max(1, bac, eac);
  const bacPct = Math.max(1.2, Math.round((bac / max) * 1000) / 10);
  const eacPct = Math.max(1.2, Math.round((eac / max) * 1000) / 10);
  const over = eac > bac;
  return `<div class="evm-eac" role="img" aria-label="完工估算 EAC 与预算 BAC 对比">
    <div class="evm-eac__row">
      <div class="evm-eac__label"><span class="legend-dot" style="background:#2f6b5a"></span><b>BAC 预算</b><span>原计划总预算</span></div>
      <div class="evm-bars__track"><span class="evm-bars__fill" style="width:${bacPct}%;background:#2f6b5a"><i>${fmtMoney(bac)}</i></span></div>
    </div>
    <div class="evm-eac__row">
      <div class="evm-eac__label"><span class="legend-dot" style="background:${over ? '#c0532b' : '#2f6b5a'}"></span><b>EAC 完工估算</b><span>按当前 CPI 推算</span></div>
      <div class="evm-bars__track"><span class="evm-bars__fill" style="width:${eacPct}%;background:${over ? '#c0532b' : '#2f6b5a'}"><i>${fmtMoney(eac)}</i></span></div>
    </div>
    <p class="evm-eac__conclusion">${over
    ? `${icon('alert', 14)} 按当前效率推演，完工时预计超出预算 <b>${fmtMoney(Math.abs(Number(evm.vac) || (eac - bac)))}</b>（VAC 为负）。`
    : `${icon('check-circle', 14)} 按当前效率推演，完工时预计结余 <b>${fmtMoney(Math.abs(Number(evm.vac) || Math.abs(eac - bac)))}</b>（VAC 为正）。`}</p>
  </div>`;
}

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  const evm = detail.evm || {};
  const hm = healthMeta(evm.health);
  const inputs = evm.inputs || {};
  const valid = evm.valid !== false;
  const a03 = (detail.stages || []).flatMap((s) => s.agents || []).find((a) => a.key === 'evm');
  const a11 = (detail.stages || []).flatMap((s) => s.agents || []).find((a) => a.key === 'docs');
  const a03q = a03?.prompt?.quality ? qualityMeta(a03.prompt.quality.status) : null;
  const warnings = evm.warnings || [];
  const alerts = evm.alerts || [];
  const insights = evm.insights || [];
  const actions = evm.actions || [];
  const formulas = evm.formulas || [];
  const spiTone = ratioTone(evm.spi);
  const cpiTone = ratioTone(evm.cpi);

  const metrics = [
    { key: 'bac', label: 'BAC', name: '完工预算', value: fmtMoney(evm.bac), sub: 'Budget at Completion', tone: 'ink' },
    { key: 'pv', label: 'PV', name: '计划价值', value: fmtMoney(evm.pv), sub: 'Planned Value', tone: 'ink' },
    { key: 'ev', label: 'EV', name: '挣得价值', value: fmtMoney(evm.ev), sub: 'Earned Value', tone: 'gold' },
    { key: 'ac', label: 'AC', name: '实际成本', value: fmtMoney(evm.ac), sub: 'Actual Cost', tone: 'cinnabar' },
    { key: 'sv', label: 'SV', name: '进度偏差', value: fmtSignedMoney(evm.sv), sub: 'EV − PV', tone: Number(evm.sv) < 0 ? 'cinnabar' : 'dai' },
    { key: 'cv', label: 'CV', name: '成本偏差', value: fmtSignedMoney(evm.cv), sub: 'EV − AC', tone: Number(evm.cv) < 0 ? 'cinnabar' : 'dai' },
    { key: 'eac', label: 'EAC', name: '完工估算', value: fmtMoney(evm.eac), sub: 'BAC ÷ CPI', tone: Number(evm.eac) > Number(evm.bac) ? 'cinnabar' : 'dai' },
    { key: 'etc', label: 'ETC', name: '完工尚需', value: fmtMoney(evm.etc), sub: 'EAC − AC', tone: 'ink' },
    { key: 'vac', label: 'VAC', name: '完工偏差', value: fmtSignedMoney(evm.vac), sub: 'BAC − EAC', tone: Number(evm.vac) < 0 ? 'cinnabar' : 'dai' },
    { key: 'tcpi', label: 'TCPI', name: '完工绩效指数', value: fmtRatio(evm.tcpi, 3), sub: '剩余工作 / 剩余预算', tone: Number(evm.tcpi) > 1 ? 'gold' : 'dai' },
  ];

  const planPct = Number(evm.percent_planned);
  const donePct = Number(evm.percent_complete);
  const pctW = (v) => `${Math.max(0, Math.min(100, Number.isFinite(Number(v)) ? Number(v) : 0))}%`;

  if (!valid) {
    return `<div class="view-evm">
      <header class="view-head">
        <div>
          <div class="view-head__kicker"><span class="kicker">EARNED VALUE CLINIC</span><span class="rule rule--short"></span><span class="kicker kicker--muted">挣值体检</span></div>
          <h1 class="view-head__title">挣值体检</h1>
          <p class="view-head__desc">用 PV / EV / AC 三条线给项目做一次「体检」：进度有没有落后、成本有没有超支、照现在的效率做完还要花多少钱。</p>
        </div>
        <div class="view-head__actions">
          <button type="button" class="btn btn--primary" data-action="go" data-view="profile">${icon('file', 15)}<span>去档案补全计划数据</span></button>
        </div>
      </header>
      <div class="panel evm-invalid">
        <div class="evm-invalid__icon">${icon('chart', 30)}</div>
        <div>
          <span class="kicker kicker--cinnabar">DATA INCOMPLETE</span>
          <h2>计划数据还不完整，暂时无法体检</h2>
          <p>${esc(evm.status_label || '请先在项目档案中补齐预算、计划周期、已消耗周期、计划完成比例与实际成本。')}</p>
          ${warnings.length ? `<ul class="evm-warnings">${warnings.map((w) => `<li>${icon('alert-circle', 13)} ${esc(typeof w === 'string' ? w : w.message || '')}</li>`).join('')}</ul>` : ''}
          <button type="button" class="btn btn--primary" data-action="go" data-view="profile">${icon('arrow-right', 15)}<span>前往项目档案</span></button>
        </div>
      </div>
    </div>`;
  }

  return `<div class="view-evm">
    <header class="view-head">
      <div>
        <div class="view-head__kicker"><span class="kicker">EARNED VALUE CLINIC</span><span class="rule rule--short"></span><span class="kicker kicker--muted">挣值体检</span></div>
        <h1 class="view-head__title">挣值体检</h1>
        <p class="view-head__desc">把项目管理课本里的 PV、EV、AC 变成一张能看懂的体检单：先看健康结论，再看三条价值线，最后落到可执行的纠偏动作。</p>
        <div class="view-head__meta">
          <span class="meta-line">${icon('clock', 13)} 数据截至 ${esc(fmtDateTime(evm.as_of, { withYear: true }))}</span>
          <span class="meta-line">${icon('calendar', 13)} 第 <b>${esc(String(inputs.elapsed_weeks ?? '—'))}</b> / ${esc(String(inputs.planned_weeks ?? '—'))} 周</span>
          <span class="meta-line">${icon('layers', 13)} 计划完成 <b>${esc(String(evm.percent_planned ?? '—'))}%</b> · 实际完成 <b>${esc(String(evm.percent_complete ?? '—'))}%</b></span>
        </div>
      </div>
      <div class="view-head__actions">
        <button type="button" class="btn btn--ghost" data-action="go-agent" data-agent-key="evm">${icon('spark', 15)}<span>查看 A03 挣值提示词</span></button>
        <button type="button" class="btn btn--ghost" data-action="go" data-view="profile">${icon('file', 15)}<span>修改计划数据</span></button>
      </div>
    </header>

    <section class="evm-hero evm-hero--${esc(evm.health || 'unknown')} reveal">
      <div class="evm-hero__seal">
        <span class="evm-hero__seal-kicker">HEALTH</span>
        <span class="evm-hero__seal-word">${esc(hm.label)}</span>
        <span class="evm-hero__seal-sub">${esc(evm.health_label || hm.note)}</span>
      </div>
      <div class="evm-hero__body">
        <span class="kicker kicker--muted">体检结论 · DIAGNOSIS</span>
        <h2 class="evm-hero__title">${esc(evm.status_label || '项目状态待确认')}</h2>
        <p class="evm-hero__lead">${esc(insights[0] || hm.note)}</p>
        <div class="evm-hero__chips">
          <span class="pill pill--${spiTone}">${icon('timer', 12)} SPI ${fmtRatio(evm.spi, 3)} · ${esc(evm.schedule_status || statusWord('spi', evm.spi))}</span>
          <span class="pill pill--${cpiTone}">${icon('coin', 12)} CPI ${fmtRatio(evm.cpi, 3)} · ${esc(evm.cost_status || statusWord('cpi', evm.cpi))}</span>
          <span class="pill pill--${Number(evm.vac) < 0 ? 'cinnabar' : 'dai'}">${icon('wallet', 12)} VAC ${fmtSignedMoney(evm.vac)}</span>
          <span class="pill pill--${Number(evm.tcpi) > 1 ? 'gold' : 'dai'}">${icon('target', 12)} TCPI ${fmtRatio(evm.tcpi, 3)}</span>
        </div>
      </div>
      <div class="evm-hero__stamp">${icon('chart', 26)}<span>ZC-EVM</span></div>
    </section>

    ${alerts.length ? `<section class="evm-alerts reveal" aria-label="预警">
      ${alerts.map((al) => `<div class="evm-alert evm-alert--${esc(al.level || 'info')}">
        <span class="evm-alert__icon">${icon(al.level === 'danger' || al.level === 'risk' ? 'alert' : al.level === 'warn' || al.level === 'warning' ? 'alert-circle' : 'info', 17)}</span>
        <div><b>${esc(al.title || '提示')}</b><p>${esc(al.text || al.message || '')}</p></div>
      </div>`).join('')}
    </section>` : ''}
    ${warnings.length ? `<div class="inline-note inline-note--warn reveal">${icon('alert-circle', 14)}<span>${warnings.map((w) => esc(typeof w === 'string' ? w : w.message || '')).join('；')}</div>` : ''}

    <section class="evm-gauges reveal" aria-label="SPI 与 CPI 仪表">
      ${renderGauge({ label: 'SPI · 进度绩效指数', value: evm.spi, kind: 'spi', status: evm.schedule_status || statusWord('spi', evm.spi), note: 'SPI = EV ÷ PV；低于 1 表示实际进度落后于计划。' })}
      ${renderGauge({ label: 'CPI · 成本绩效指数', value: evm.cpi, kind: 'cpi', status: evm.cost_status || statusWord('cpi', evm.cpi), note: 'CPI = EV ÷ AC；低于 1 表示每花 1 元只挣回不到 1 元的价值。' })}
    </section>

    <div class="evm-layout">
      <div class="evm-main">
        <section class="panel evm-panel reveal">
          <div class="panel__head">
            <div><span class="kicker">VALUE LINES</span><h3 class="panel__title">三条价值线：PV / EV / AC</h3><p class="panel__desc">同一把尺子量三件事：计划该做到哪、实际挣到多少、为此花了多少钱。</p></div>
            <span class="pill pill--${spiTone}">${icon('scale', 12)} 偏差一目了然</span>
          </div>
          ${renderBars(evm)}
          <div class="evm-readout">
            <div><span>计划进度</span><b>${esc(String(evm.percent_planned ?? '—'))}%</b><div class="thin-bar"><span style="width:${pctW(planPct)}%;background:#2f6b5a"></span></div></div>
            <div><span>实际完成</span><b>${esc(String(evm.percent_complete ?? '—'))}%</b><div class="thin-bar"><span style="width:${pctW(donePct)}%;background:#b78a3c"></span></div></div>
            <div><span>完工估算 EAC</span><b>${fmtMoney(evm.eac)}</b><div class="thin-bar"><span style="width:${pctW((Number(evm.eac) / Math.max(1, Number(evm.bac) || 1)) * 100)}%;background:#c0532b"></span></div></div>
          </div>
        </section>

        <section class="panel evm-panel reveal">
          <div class="panel__head">
            <div><span class="kicker">VARIANCE</span><h3 class="panel__title">偏差与完工推演</h3><p class="panel__desc">左：SV / CV 相对零线偏了多少；右：照现在的效率做完，要花多少钱。</p></div>
          </div>
          <div class="evm-two">
            <div class="evm-two__col">
              <h4 class="evm-subtitle">${icon('scale', 15)} 偏差（负值 = 不利）</h4>
              ${renderDeltaChart(evm)}
            </div>
            <div class="evm-two__col">
              <h4 class="evm-subtitle">${icon('wallet', 15)} EAC 对比 BAC</h4>
              ${renderEacChart(evm)}
            </div>
          </div>
        </section>

        <section class="panel evm-panel reveal">
          <div class="panel__head">
            <div><span class="kicker">READOUT</span><h3 class="panel__title">十二项体检指标</h3><p class="panel__desc">编辑式数据栏：每个数字都带口径与一眼可辨的状态色。</p></div>
            <button type="button" class="btn btn--quiet btn--sm" data-action="copy-evm-summary">${icon('copy', 14)}<span>复制体检摘要</span></button>
          </div>
          <div class="evm-metrics">
            ${metrics.map((m) => `<div class="evm-metric evm-metric--${m.tone}" data-evm-metric="${m.key}">
              <div class="evm-metric__top"><span class="evm-metric__code">${esc(m.label)}</span><span class="evm-metric__name">${esc(m.name)}</span></div>
              <div class="evm-metric__value">${esc(m.value)}</div>
              <div class="evm-metric__sub">${esc(m.sub)}</div>
            </div>`).join('')}
          </div>
          <details class="evm-formulas">
            <summary>${icon('function', 14)}<span>查看计算口径与公式</span>${icon('chevron-down', 13)}</summary>
            <div class="evm-formulas__body">
              ${formulas.length ? `<ul class="formula-list">${formulas.map((f) => `<li><b>${esc(f.name || '')}</b><span class="formula-list__expr">${esc(f.formula || '')}</span><span class="formula-list__val">${esc(typeof f.value === 'number' ? fmtRatio(f.value, 3) : String(f.value ?? ''))}</span></li>`).join('')}</ul>` : `<p class="muted">公式：PV = BAC × 已消耗周 / 计划周；EV = BAC × 完成比例；SV = EV − PV；CV = EV − AC；SPI = EV / PV；CPI = EV / AC；EAC = BAC / CPI；ETC = EAC − AC；VAC = BAC − EAC；TCPI = (BAC − EV) / (BAC − AC)。</p>`}
              <p class="evm-formula-note">${icon('info', 12)} 百分数口径：计划完成比例按「已消耗周 / 计划周」计算，实际完成比例来自档案中的「计划完成比例」字段，所有数值在保存档案后由后端重新推算。</p>
            </div>
          </details>
        </section>

        <section class="panel evm-panel reveal">
          <div class="panel__head">
            <div><span class="kicker">ACTIONS</span><h3 class="panel__title">纠偏行动清单</h3><p class="panel__desc">把体检结论翻译成这周就能做的事；可勾选，勾选状态只保留在当前页面。</p></div>
            <button type="button" class="btn btn--quiet btn--sm" data-action="copy-evm-actions">${icon('copy', 14)}<span>复制行动清单</span></button>
          </div>
          ${actions.length ? `<ul class="evm-actions">${actions.map((a, i) => `<li class="evm-action">
            <label class="evm-action__check"><input type="checkbox" data-evm-action="${i}" aria-label="标记行动 ${i + 1} 已完成"><span class="evm-action__box">${icon('check', 12)}</span></label>
            <span class="evm-action__no">${String(i + 1).padStart(2, '0')}</span>
            <span class="evm-action__text">${esc(typeof a === 'string' ? a : a.text || a.title || '')}</span>
          </li>`).join('')}</ul>` : '<p class="muted">当前没有额外行动建议。</p>'}
        </section>
      </div>

      <aside class="evm-side">
        <section class="panel evm-side-card reveal">
          <div class="panel__head"><div><span class="kicker">INSIGHTS</span><h3 class="panel__title">人话解读</h3></div></div>
          <ul class="evm-insights">
            ${(insights.length ? insights : [hm.note]).map((t, i) => `<li><span class="evm-insights__no">${String(i + 1).padStart(2, '0')}</span><p>${esc(t)}</p></li>`).join('')}
          </ul>
        </section>

        <section class="panel evm-side-card reveal">
          <div class="panel__head"><div><span class="kicker">INPUTS</span><h3 class="panel__title">体检数据来源</h3></div></div>
          <dl class="evm-inputs">
            <div><dt>团队规模</dt><dd>${esc(String((detail.project.data || {}).team_size ?? '—'))} 人</dd></div>
            <div><dt>计划周期</dt><dd>${esc(String(inputs.planned_weeks ?? '—'))} 周</dd></div>
            <div><dt>已消耗周期</dt><dd>${esc(String(inputs.elapsed_weeks ?? '—'))} 周</dd></div>
            <div><dt>实际完成比例</dt><dd>${esc(String(inputs.percent_complete ?? '—'))}%</dd></div>
            <div><dt>预算 BAC</dt><dd>${fmtMoney(inputs.bac)}</dd></div>
            <div><dt>实际成本 AC</dt><dd>${fmtMoney(inputs.actual_cost)}</dd></div>
          </dl>
          <button type="button" class="btn btn--ghost btn--sm btn--block" data-action="go" data-view="profile">${icon('edit', 14)}<span>去档案修改这些数字</span></button>
        </section>

        <section class="panel evm-side-card evm-link-card reveal">
          <div class="panel__head"><div><span class="kicker">PROMPT LINKAGE</span><h3 class="panel__title">和提示词联动</h3></div></div>
          <p class="evm-link-card__text">这组 EVM 数字会写入 <b>A03 挣值分析 Agent</b> 与 <b>A11 文档对齐 Agent</b> 的上下文：改完计划数据后，它们会被标记为「待重算」，重生成后提示词里的基线、偏差与纠偏建议会同步刷新。</p>
          <div class="evm-link-card__agents">
            <div class="evm-link-agent">
              <span class="seal seal--sm seal--ink">${esc(a03?.glyph || '挣')}</span>
              <div><b>A03 挣值分析 Agent</b><span>${a03?.prompt ? `v${a03.prompt.version} · ${esc(a03.prompt.stale ? '待重算' : '最新')}` : '尚未生成'}</span></div>
              ${a03?.prompt?.quality ? `<span class="pill pill--${a03q.tone} pill--xs">${icon(a03q.icon, 10)} ${esc(a03q.label)}</span>` : ''}
            </div>
            <div class="evm-link-agent">
              <span class="seal seal--sm seal--ink">${esc(a11?.glyph || '档')}</span>
              <div><b>A11 文档对齐 Agent</b><span>${a11?.prompt ? `v${a11.prompt.version} · ${esc(a11.prompt.stale ? '待重算' : '最新')}` : '尚未生成'}</span></div>
            </div>
          </div>
          ${(a03?.status === 'stale' || a11?.status === 'stale') ? `<div class="inline-note inline-note--warn">${icon('alert-circle', 13)}<span>EVM 数据已变化，A03 / A11 提示词需要重生成以同步数字。</span></div>` : ''}
          <div class="evm-link-card__actions">
            <button type="button" class="btn btn--primary btn--sm" data-action="go-agent" data-agent-key="evm">${icon('file-text', 14)}<span>查看 A03 提示词</span></button>
            <button type="button" class="btn btn--ghost btn--sm" data-action="go" data-view="pipeline">${icon('layers', 14)}<span>去流水线</span></button>
          </div>
        </section>
      </aside>
    </div>
  </div>`;
}

function buildSummary(evm) {
  const lines = [
    `【挣值体检】${evm.status_label || ''}（${evm.health_label || ''}）`,
    `BAC ${fmtMoney(evm.bac)}｜PV ${fmtMoney(evm.pv)}｜EV ${fmtMoney(evm.ev)}｜AC ${fmtMoney(evm.ac)}`,
    `SV ${fmtSignedMoney(evm.sv)}｜CV ${fmtSignedMoney(evm.cv)}｜SPI ${fmtRatio(evm.spi, 3)}｜CPI ${fmtRatio(evm.cpi, 3)}`,
    `EAC ${fmtMoney(evm.eac)}｜ETC ${fmtMoney(evm.etc)}｜VAC ${fmtSignedMoney(evm.vac)}｜TCPI ${fmtRatio(evm.tcpi, 3)}`,
    `进度：计划 ${evm.percent_planned ?? '—'}% / 实际 ${evm.percent_complete ?? '—'}%；周期：${evm.inputs?.elapsed_weeks ?? '—'} / ${evm.inputs?.planned_weeks ?? '—'} 周`,
  ];
  if (evm.insights?.length) lines.push(`解读：${evm.insights[0]}`);
  return lines.join('\n');
}

export function mount(ctx, root, data) {
  const view = root.querySelector('.view-evm');
  if (!view) return;
  view.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-action]');
    if (!btn || !view.contains(btn)) return;
    const action = btn.dataset.action;
    if (action === 'copy-evm-summary') {
      ev.preventDefault();
      const { copyWithButton } = await import('../ui.js');
      const evm = store.detail?.evm || {};
      await copyWithButton(btn, buildSummary(evm), '体检摘要已复制');
    } else if (action === 'copy-evm-actions') {
      ev.preventDefault();
      const { copyWithButton } = await import('../ui.js');
      const evm = store.detail?.evm || {};
      const list = (evm.actions || []).map((a, i) => `${i + 1}. ${typeof a === 'string' ? a : a.text || a.title || ''}`).join('\n');
      await copyWithButton(btn, list || '当前没有行动建议。', '行动清单已复制');
    }
  });
  // 勾选行动：轻量视觉反馈 + 保存到模块级状态
  view.querySelectorAll('[data-evm-action]').forEach((cb) => {
    cb.addEventListener('change', () => {
      cb.closest('.evm-action')?.classList.toggle('is-done', cb.checked);
      const key = `zc.evm.actions.${store.currentId}.${store.detail?.project?.metadata_version || 1}`;
      try {
        const arr = JSON.parse(localStorage.getItem(key) || '[]');
        const idx = Number(cb.dataset.evmAction);
        if (cb.checked) { if (!arr.includes(idx)) arr.push(idx); } else { const p = arr.indexOf(idx); if (p >= 0) arr.splice(p, 1); }
        localStorage.setItem(key, JSON.stringify(arr));
      } catch { /* ignore */ }
    });
  });
  // 恢复勾选状态（同一档案版本内）
  try {
    const key = `zc.evm.actions.${store.currentId}.${store.detail?.project?.metadata_version || 1}`;
    const arr = JSON.parse(localStorage.getItem(key) || '[]');
    for (const idx of arr) {
      const cb = view.querySelector(`[data-evm-action="${idx}"]`);
      if (cb) { cb.checked = true; cb.closest('.evm-action')?.classList.add('is-done'); }
    }
  } catch { /* ignore */ }
}
