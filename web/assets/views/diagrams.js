/**
 * views/diagrams.js — 图纸工坊：五张图（用例 / 模块 / 架构 / 顺序 / ER）的 Mermaid 预览、校验与 DrawIO 下载。
 */
import { api } from '../api.js';
import { store } from '../store.js';
import { icon } from '../icons.js';
import {
  esc, toast, errorToast, copyWithButton, downloadBlob, runBusy, fmtDateTime,
} from '../ui.js';
import { noProjectState } from '../view-utils.js';

export async function load(ctx) {
  const id = store.currentId;
  if (!id) return { data: null, error: null };
  try {
    const data = await api.getDiagrams(id);
    return { data, error: null };
  } catch (e) {
    return { data: null, error: e?.message || '图纸读取失败' };
  }
}

/* ----------------------------- Mermaid 加载与配色 ---------------------------- */

let mermaidPromise = null;
let mermaidReady = false;

const MERMAID_THEME = {
  darkMode: false,
  background: '#fbf7ec',
  primaryColor: '#f4eddc',
  primaryBorderColor: '#2f4a3c',
  primaryTextColor: '#262b22',
  secondaryColor: '#e7efe8',
  secondaryBorderColor: '#5c7d67',
  secondaryTextColor: '#262b22',
  tertiaryColor: '#f3e7d2',
  tertiaryBorderColor: '#b98a4a',
  tertiaryTextColor: '#262b22',
  mainBkg: '#f7f1e3',
  nodeBorder: '#3d5a49',
  nodeTextColor: '#262b22',
  lineColor: '#6b6557',
  textColor: '#262b22',
  titleColor: '#2f4a3c',
  clusterBkg: '#f1ead8',
  clusterBorder: '#b8ad93',
  edgeLabelBackground: '#fbf7ec',
  actorBkg: '#f4eddc',
  actorBorder: '#2f4a3c',
  actorTextColor: '#262b22',
  actorLineColor: '#8b8472',
  signalColor: '#4b4a40',
  signalTextColor: '#262b22',
  labelBoxBkgColor: '#f4eddc',
  labelBoxBorderColor: '#b8ad93',
  labelTextColor: '#262b22',
  loopTextColor: '#262b22',
  noteBkgColor: '#f3e7d2',
  noteBorderColor: '#b98a4a',
  noteTextColor: '#5a4a30',
  activationBkgColor: '#e7efe8',
  activationBorderColor: '#5c7d67',
  sequenceNumberColor: '#fbf7ec',
  fontFamily: "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei',sans-serif",
  fontSize: '14px',
};

function loadMermaid() {
  if (window.mermaid) return Promise.resolve(window.mermaid);
  if (mermaidPromise) return mermaidPromise;
  mermaidPromise = new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = '/vendor/mermaid.min.js';
    s.async = true;
    s.onload = () => {
      if (window.mermaid) resolve(window.mermaid);
      else reject(new Error('mermaid 全局对象不可用'));
    };
    s.onerror = () => reject(new Error('无法加载本地 /vendor/mermaid.min.js'));
    document.head.appendChild(s);
  });
  return mermaidPromise;
}

async function ensureMermaid() {
  const m = await loadMermaid();
  if (!mermaidReady) {
    m.initialize({
      startOnLoad: false,
      theme: 'base',
      securityLevel: 'strict',
      themeVariables: MERMAID_THEME,
      fontFamily: MERMAID_THEME.fontFamily,
      flowchart: { useMaxWidth: true, htmlLabels: true, curve: 'basis', padding: 16, nodeSpacing: 42, rankSpacing: 48 },
      sequence: { useMaxWidth: true, diagramMarginX: 20, diagramMarginY: 16, actorMargin: 46, messageMargin: 34, mirrorActors: false, wrap: true, width: 150, height: 48, boxMargin: 10, noteMargin: 10, bottomMarginAdj: 8 },
      er: { useMaxWidth: true, diagramPadding: 20, layoutDirection: 'TB', minEntityWidth: 110, minEntityHeight: 42, entityPadding: 16, stroke: 'normal', fontSize: 13 },
      themeCSS: '.edgeLabel .label rect { fill: #fbf7ec; opacity: .92; } .cluster-label .nodeLabel { font-weight: 600; } .actor { font-weight: 600; }',
    });
    mermaidReady = true;
  }
  return m;
}

/* --------------------------------- 渲染 HTML -------------------------------- */

function renderIndex(diagrams) {
  return `<aside class="dg-index" aria-label="图纸索引">
    <div class="dg-index__head">
      <span class="kicker">DRAWING SET</span>
      <h2 class="dg-index__title">图纸目录</h2>
      <p class="dg-index__sub">五张图对应五类交付视角，全部由当前脱敏档案确定性生成。</p>
    </div>
    <ol class="dg-index__list">
      ${diagrams.map((d) => {
        const ok = d.validation?.ok !== false;
        return `<li>
          <button type="button" class="dg-index__item" data-action="goto-diagram" data-diagram-key="${esc(d.key)}">
            <span class="dg-index__no">${esc(d.id || `D${d.no}`)}</span>
            <span class="dg-index__body">
              <span class="dg-index__name">${esc(d.title)}</span>
              <span class="dg-index__cap">${esc(d.caption || '')}</span>
              <span class="dg-index__meta">
                <span class="pill pill--${ok ? 'dai' : 'gold'} pill--xs">${icon(ok ? 'check-circle' : 'alert-circle', 10)} ${ok ? '校验通过' : '有待核查'}</span>
                <span class="dg-index__render" data-render-state="${esc(d.key)}">${icon('spinner', 11)} 待渲染</span>
              </span>
            </span>
            ${icon('chevron-right', 15)}
          </button>
        </li>`;
      }).join('')}
    </ol>
    <div class="dg-index__foot">
      <span class="kicker kicker--muted">CONSISTENCY</span>
      <ul class="dg-trace">
        <li><b>实体 → 表结构</b><span>D5 ER 图 ↔ A05 数据模型</span></li>
        <li><b>流程 → 日志埋点</b><span>D4 顺序图 ↔ A09 测试验收</span></li>
        <li><b>模块 → 分支计划</b><span>D2 功能模块图 ↔ A08 版本分支</span></li>
        <li><b>接口 → 前后端对齐</b><span>D3 架构图 ↔ A06 / A07 开发提示词</span></li>
        <li><b>用例 → 需求范围</b><span>D1 用例图 ↔ A02 需求立项</span></li>
      </ul>
      <p class="dg-index__note">${icon('info', 12)} 图纸与提示词共用同一份上下文指纹；档案更新后需重生成图纸与受影响提示词。</p>
    </div>
  </aside>`;
}

function renderCard(d, project) {
  const ok = d.validation?.ok !== false;
  const issues = d.validation?.issues || [];
  const notes = d.notes || [];
  const features = d.features || [];
  const entities = d.entities || [];
  const mmdName = `${d.id || 'D' + d.no}-${d.key}.mmd`;
  return `<article class="dg-card reveal" id="dg-${esc(d.key)}" data-diagram-card="${esc(d.key)}">
    <header class="dg-card__head">
      <div class="dg-card__heading">
        <span class="dg-card__no">${esc(d.id || `D${d.no}`)}</span>
        <div>
          <div class="dg-card__kicker"><span class="kicker">${esc((d.kind || d.key || '').toUpperCase().replace(/_/g, ' '))}</span><span class="rule rule--short"></span><span class="kicker kicker--muted">图 ${String(d.no || 1).padStart(2, '0')} / 05</span></div>
          <h2 class="dg-card__title">${esc(d.title)}</h2>
          <p class="dg-card__caption">${esc(d.caption || '')}</p>
        </div>
      </div>
      <div class="dg-card__status">
        <span class="pill pill--${ok ? 'dai' : 'gold'}">${icon(ok ? 'check-circle' : 'alert-circle', 12)} ${ok ? 'Mermaid / DrawIO 校验通过' : `校验提示 ${issues.length} 条`}</span>
        <span class="dg-card__render-state" data-render-badge="${esc(d.key)}">${icon('spinner', 12)} 正在铺开图纸…</span>
      </div>
    </header>
    <div class="dg-card__canvas-wrap">
      <div class="dg-card__canvas-bar">
        <span class="dg-card__canvas-label">${icon('eye', 13)} 预览 · Mermaid 实时渲染</span>
        <div class="dg-card__zoom">
          <button type="button" class="icon-btn icon-btn--sm" data-action="zoom-diagram" data-diagram-key="${esc(d.key)}" data-zoom="out" title="缩小" aria-label="缩小">${icon('zoom-out', 15)}</button>
          <button type="button" class="icon-btn icon-btn--sm" data-action="zoom-diagram" data-diagram-key="${esc(d.key)}" data-zoom="fit" title="适应纸面" aria-label="适应纸面">${icon('shrink', 15)}</button>
          <button type="button" class="icon-btn icon-btn--sm" data-action="zoom-diagram" data-diagram-key="${esc(d.key)}" data-zoom="in" title="放大" aria-label="放大">${icon('zoom-in', 15)}</button>
        </div>
      </div>
      <div class="dg-canvas" data-diagram-canvas="${esc(d.key)}" data-zoom-level="1" aria-label="${esc(d.title)} 预览">
        <div class="dg-canvas__loading">${icon('spinner', 16)}<span>正在铺开图纸…</span></div>
      </div>
      <div class="dg-canvas__hint">${icon('info', 12)} 图形由本地 Mermaid 渲染；若个别节点过密，可放大后横向滚动查看。</div>
    </div>
    <div class="dg-card__body">
      <div class="dg-card__info">
        ${features.length ? `<div class="dg-block"><span class="context-label">覆盖点</span><div class="tag-row">${features.map((f) => `<span class="tag tag--soft">${esc(f)}</span>`).join('')}</div></div>` : ''}
        ${entities.length ? `<div class="dg-block"><span class="context-label">涉及实体</span><div class="tag-row">${entities.map((f) => `<span class="tag tag--outline">${esc(f)}</span>`).join('')}</div></div>` : ''}
        ${notes.length ? `<div class="dg-block"><span class="context-label">制图说明与一致性</span><ul class="dg-notes">${notes.map((n) => `<li>${esc(n)}</li>`).join('')}</ul></div>` : ''}
        ${issues.length ? `<div class="dg-block"><span class="context-label">校验提示</span><ul class="dg-issues">${issues.map((it) => `<li>${icon('alert-circle', 13)} ${esc(typeof it === 'string' ? it : it.message || JSON.stringify(it))}</li>`).join('')}</ul></div>` : ''}
        <div class="dg-block dg-block--drawio">
          <span class="context-label">DrawIO 草稿说明</span>
          <p>随图附带一份已做本地 XML 校验的 <code>.drawio</code> 草稿；可在 draw.io / diagrams.net 中继续编辑布局与配色，适合作为答辩或评审材料继续加工。</p>
        </div>
      </div>
      <div class="dg-card__actions">
        <button type="button" class="btn btn--primary btn--sm" data-action="copy-mermaid" data-diagram-key="${esc(d.key)}">${icon('copy', 14)}<span>复制 Mermaid</span></button>
        <button type="button" class="btn btn--ghost btn--sm" data-action="download-mmd" data-diagram-key="${esc(d.key)}">${icon('download', 14)}<span>下载 .mmd</span></button>
        <button type="button" class="btn btn--ghost btn--sm" data-action="download-drawio" data-diagram-key="${esc(d.key)}">${icon('download', 14)}<span>下载 .drawio</span></button>
        <details class="dg-source">
          <summary>${icon('code', 14)}<span>查看 Mermaid 源码</span>${icon('chevron-down', 13)}</summary>
          <pre class="raw-view raw-view--sm" tabindex="0"><code>${esc(d.mermaid || '')}</code></pre>
        </details>
      </div>
    </div>
  </article>`;
}

export function render(ctx, data) {
  const detail = store.detail;
  if (!detail?.project) return noProjectState({ meta: store.meta });
  const project = detail.project;
  const dg = data?.data;
  if (data?.error && !dg) {
    return `<div class="view-diagrams">
      <header class="view-head"><div><div class="view-head__kicker"><span class="kicker">DRAWING STUDIO</span><span class="rule rule--short"></span><span class="kicker kicker--muted">图纸工坊</span></div><h1 class="view-head__title">图纸工坊</h1></div></header>
      <div class="panel error-panel">${icon('alert', 20)}<div><b>图纸读取失败</b><p>${esc(data.error)}</p><button type="button" class="btn btn--ghost btn--sm" data-action="retry-view">${icon('refresh', 14)}<span>重新加载</span></button></div></div>
    </div>`;
  }
  if (!dg) {
    return `<div class="view-diagrams"><div class="view-loading">${icon('spinner', 18)} 正在铺开图纸…</div></div>`;
  }
  const diagrams = dg.diagrams || [];
  const okCount = diagrams.filter((d) => d.validation?.ok !== false).length;
  const stacks = dg.stacks || {};
  return `<div class="view-diagrams">
    <header class="view-head">
      <div>
        <div class="view-head__kicker"><span class="kicker">DRAWING STUDIO</span><span class="rule rule--short"></span><span class="kicker kicker--muted">图纸工坊</span></div>
        <h1 class="view-head__title">图纸工坊</h1>
        <p class="view-head__desc">五张图把项目「画」出来：谁在用、系统有哪些模块、技术如何分层、关键流程如何交互、数据如何落表。全部基于当前脱敏档案与技术栈确定性生成，Mermaid 实时渲染，DrawIO 可继续编辑。</p>
        <div class="view-head__meta">
          <span class="meta-line">${icon('blueprint', 13)} <b>${diagrams.length}</b> 张图纸</span>
          <span class="meta-line">${icon('shield', 13)} 校验通过 <b>${okCount}</b> / ${diagrams.length}</span>
          <span class="meta-line">${icon('clock', 13)} 生成于 ${esc(fmtDateTime(dg.generated_at))}</span>
          <span class="meta-line">${icon('lock', 13)} 仅使用脱敏后的档案数据</span>
        </div>
      </div>
      <div class="view-head__actions">
        <button type="button" class="btn btn--ghost" data-action="copy-all-mermaid">${icon('copy', 15)}<span>复制全部 Mermaid</span></button>
        <button type="button" class="btn btn--primary" data-action="export-zip">${icon('download', 15)}<span>导出项目包</span></button>
        <button type="button" class="btn btn--quiet btn--icon" data-action="retry-view" title="刷新图纸" aria-label="刷新图纸">${icon('refresh', 15)}</button>
      </div>
    </header>
    <div class="dg-stacks">
      <span class="kicker kicker--muted">STACK</span>
      ${stacks.frontend ? `<span class="tag tag--soft"><b>前端</b> ${esc(stacks.frontend)}</span>` : ''}
      ${stacks.backend ? `<span class="tag tag--soft"><b>后端</b> ${esc(stacks.backend)}</span>` : ''}
      ${stacks.database ? `<span class="tag tag--soft"><b>数据库</b> ${esc(stacks.database)}</span>` : ''}
      <span class="tag tag--outline">${icon('spark', 11)} 规则引擎确定性生成 · 源：${esc(dg.source || 'deterministic')}</span>
    </div>
    <div class="dg-layout">
      ${renderIndex(diagrams)}
      <div class="dg-cards">
        ${diagrams.map((d) => renderCard(d, project)).join('')}
        <section class="panel dg-foot">
          <div class="panel__head"><div><span class="kicker">HANDOFF</span><h3 class="panel__title">图纸如何进入提示词与交付包？</h3></div></div>
          <div class="dg-foot__grid">
            <div><b>D1 用例图</b><p>告诉 A02 需求立项与 A06 前端开发「谁在用、有哪些主流程」，作为功能范围与验收场景的底稿。</p></div>
            <div><b>D2 功能模块图</b><p>拆解模块边界，直接对应 A08 版本分支计划中的功能分支与迭代顺序。</p></div>
            <div><b>D3 架构图</b><p>对齐 A06 前端、A07 后端的接口分层与部署拓扑；部署方式来自档案字段。</p></div>
            <div><b>D4 顺序图</b><p>给出关键链路的分步交互，供 A09 测试验收设计用例与日志埋点。</p></div>
            <div><b>D5 ER 图</b><p>把实体关系落成表结构，供 A05 数据模型与 A07 后端建模使用。</p></div>
            <div><b>导出与追溯</b><p>导出包内同时包含 .mmd 与 .drawio 以及 DIAGRAMS.md；图纸与提示词共用同一份档案与指纹。</p></div>
          </div>
        </section>
      </div>
    </div>
  </div>`;
}

/* --------------------------------- 渲染行为 -------------------------------- */

async function renderAllMermaid(root, diagrams) {
  const badges = root.querySelectorAll('[data-render-badge]');
  const setBadge = (key, ok, text) => {
    const el = root.querySelector(`[data-render-badge="${key}"]`);
    if (el) {
      el.innerHTML = `${icon(ok ? 'check-circle' : 'alert-circle', 12)} ${esc(text)}`;
      el.classList.toggle('is-ok', ok);
      el.classList.toggle('is-fail', !ok);
    }
    const idx = root.querySelector(`[data-render-state="${key}"]`);
    if (idx) {
      idx.innerHTML = `${icon(ok ? 'check-circle' : 'alert-circle', 11)} ${esc(ok ? '已渲染' : '渲染失败')}`;
      idx.classList.toggle('is-ok', ok);
      idx.classList.toggle('is-fail', !ok);
    }
  };
  let mermaid;
  try {
    mermaid = await ensureMermaid();
  } catch (e) {
    for (const d of diagrams) {
      const canvas = root.querySelector(`[data-diagram-canvas="${d.key}"]`);
      if (canvas) {
        canvas.innerHTML = `<div class="dg-error">${icon('alert', 20)}<div><b>Mermaid 渲染引擎加载失败</b><p>${esc(e.message || '')}；可复制下方源码到本地 Mermaid 环境渲染。</p><pre class="raw-view raw-view--sm"><code>${esc(d.mermaid || '')}</code></pre></div></div>`;
      }
      setBadge(d.key, false, '渲染引擎未加载');
    }
    return;
  }
  for (let i = 0; i < diagrams.length; i += 1) {
    const d = diagrams[i];
    const canvas = root.querySelector(`[data-diagram-canvas="${d.key}"]`);
    if (!canvas) continue;
    if (!canvas.isConnected) continue;
    try {
      const id = `mmd-${d.key}-${Date.now()}-${i}`;
      const out = await mermaid.render(id, d.mermaid || '');
      const svg = typeof out === 'string' ? out : out?.svg || '';
      if (!svg) throw new Error('渲染结果为空');
      canvas.innerHTML = `<div class="dg-canvas__inner">${svg}</div>`;
      canvas.dataset.zoomLevel = '1';
      setBadge(d.key, true, '已渲染');
      const idx = root.querySelector(`[data-render-state="${d.key}"]`);
      if (idx) idx.closest('.dg-index__item')?.classList.add('is-rendered');
    } catch (e) {
      canvas.innerHTML = `<div class="dg-error">${icon('alert', 20)}<div><b>这张图未能渲染</b><p>${esc(e?.message || 'Mermaid 语法错误')}</p><p class="dg-error__hint">其余图纸不受影响；可复制下方源码修正后重试，或下载 .mmd 到本地排查。</p><pre class="raw-view raw-view--sm" tabindex="0"><code>${esc(d.mermaid || '')}</code></pre></div></div>`;
      setBadge(d.key, false, '渲染失败');
    }
  }
  // 清理 mermaid 渲染可能残留的临时节点
  document.querySelectorAll('body > [id^="dmmd-"], body > [id^="mmd-"]').forEach((n) => {
    if (n.tagName === 'DIV' && !n.closest('.dg-canvas')) n.remove();
  });
}

export function mount(ctx, root, data) {
  const view = root.querySelector('.view-diagrams');
  if (!view || !data?.data) return;
  const dg = data.data;
  const diagrams = dg.diagrams || [];
  const diagramMap = new Map(diagrams.map((d) => [d.key, d]));

  // 5 张 Mermaid 渲染（不阻塞首屏绘制）
  requestAnimationFrame(() => {
    renderAllMermaid(view, diagrams).catch((e) => console.error('[diagrams] render failed', e));
  });

  // 索引点击 → 平滑滚动定位
  view.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('[data-action]');
    if (!btn || !view.contains(btn)) return;
    const action = btn.dataset.action;
    if (['go', 'export-zip', 'retry-view'].includes(action)) return; // 全局处理
    if (action === 'goto-diagram') {
      ev.preventDefault();
      const card = view.querySelector(`[data-diagram-card="${btn.dataset.diagramKey}"]`);
      if (card) {
        card.scrollIntoView({ behavior: 'smooth', block: 'start' });
        view.querySelectorAll('.dg-index__item').forEach((x) => x.classList.toggle('is-active', x === btn));
      }
      return;
    }
    if (action === 'copy-all-mermaid') {
      ev.preventDefault();
      const all = diagrams.map((x) => `%% ${x.id || 'D'} ${x.title}\n${x.mermaid || ''}`).join('\n\n');
      await copyWithButton(btn, all, `全部 ${diagrams.length} 张图的 Mermaid 源码已复制`);
      return;
    }
    const d = diagramMap.get(btn.dataset.diagramKey);
    if (!d) return;
    if (action === 'copy-mermaid') {
      ev.preventDefault();
      await copyWithButton(btn, d.mermaid || '', `${d.id || d.title} Mermaid 源码已复制`);
    } else if (action === 'download-mmd') {
      ev.preventDefault();
      const name = `${d.id || 'D' + d.no}-${d.key}.mmd`;
      downloadBlob(name, new Blob([d.mermaid || ''], { type: 'text/plain;charset=utf-8' }));
      toast(`已下载 ${name}`, { type: 'success', title: '下载完成', duration: 2400 });
    } else if (action === 'download-drawio') {
      ev.preventDefault();
      await runBusy(btn, async () => {
        try {
          const res = await downloadFromApiSafe(api.drawioUrl(store.currentId, d.key), d.drawio_filename || `${d.id || 'D'}-${d.key}.drawio`);
          toast(`已下载 ${res.filename}`, { type: 'success', title: '下载完成', duration: 2400 });
        } catch (e) {
          errorToast(e, 'DrawIO 文件下载失败');
        }
      }, { busyText: '准备文件…' });
    } else if (action === 'zoom-diagram') {
      ev.preventDefault();
      const canvas = view.querySelector(`[data-diagram-canvas="${d.key}"]`);
      if (!canvas) return;
      const cur = Number(canvas.dataset.zoomLevel || 1);
      const mode = btn.dataset.zoom;
      let next = cur;
      if (mode === 'fit') next = 1;
      else if (mode === 'in') next = Math.min(2.4, Math.round((cur + 0.25) * 100) / 100);
      else next = Math.max(0.6, Math.round((cur - 0.25) * 100) / 100);
      canvas.dataset.zoomLevel = String(next);
      canvas.classList.toggle('is-zoomed', next > 1.001);
      const inner = canvas.querySelector('.dg-canvas__inner');
      if (inner) {
        inner.style.width = next > 1.001 ? `${Math.round(next * 100)}%` : '';
        inner.style.transform = '';
      }
      canvas.scrollLeft = Math.max(0, (canvas.scrollWidth - canvas.clientWidth) / 2);
    }
  });

  // 索引高亮随滚动更新（轻量）
  const cards = Array.from(view.querySelectorAll('[data-diagram-card]'));
  if ('IntersectionObserver' in window && cards.length) {
    const idxBtns = Array.from(view.querySelectorAll('.dg-index__item'));
    const io = new IntersectionObserver((entries) => {
      for (const en of entries) {
        if (en.isIntersecting) {
          const key = en.target.dataset.diagramCard;
          idxBtns.forEach((b) => b.classList.toggle('is-active', b.dataset.diagramKey === key));
        }
      }
    }, { rootMargin: '-20% 0px -65% 0px', threshold: 0 });
    cards.forEach((c) => io.observe(c));
  }
}

async function downloadFromApiSafe(url, fallbackName) {
  const { downloadFromApi } = await import('../ui.js');
  return downloadFromApi(url, fallbackName);
}
