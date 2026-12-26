/**
 * views/community.js — V3 社区：列表（搜索 / 标签 / 排序 / 分页）、详情（提示词 ↔ 成果两栏对照）、
 * 我的分享 / 我的 Fork。公开可匿名浏览；star / fork / 发布需登录。
 */
import { api } from '../api.js';
import { auth, isAdmin } from '../auth.js';
import { selectProject } from '../store.js';
import { icon, glyphSeal } from '../icons.js';
import {
  esc, toast, errorToast, confirmDialog, copyWithButton, openModal, spinner, emptyState, errorBlock,
} from '../ui.js';
import { renderMarkdown } from '../markdown.js';
import {
  avatar, userInline, visibilityBadge, statusBadge, safeAssetSrc, isImageMime, isSafeHttpUrl,
  loginWithNext, gotoLogin, clip, timeAgo, fullTime, toneForSeed, parseTagString, fileToBase64,
} from '../v3ui.js';
import { openPublishModal } from '../publish.js';
import { COMMUNITY_SORTS } from '../constants.js';

const PAGE_SIZE = 9;
const SORT_KEYS = COMMUNITY_SORTS.map((s) => s.key);

/* --------------------------------- 小工具 --------------------------------- */

function sortKey(raw) {
  return SORT_KEYS.includes(raw) ? raw : 'stars';
}
function num(n) {
  return Number(n || 0).toLocaleString('zh-CN');
}
function authorOf(x) {
  return x?.author || x?.owner || { name: '匿名创作者', avatar_color: '#7a8f7a' };
}
function sourceOf(x) {
  return x?.source_showcase || x?.forked_from || null;
}
function tagsOf(x) {
  return Array.isArray(x?.tags) ? x.tags.map((t) => String(t)).filter(Boolean) : [];
}
function showcaseHref(id) {
  return `#/community/${encodeURIComponent(id)}`;
}
function kindLabel(kind) {
  return { execution: 'AI 执行成果', text: '文字成果', link: '链接', asset: '附件' }[kind] || '成果';
}
function kindIcon(kind) {
  return { execution: 'play', text: 'book', link: 'link', asset: 'file' }[kind] || 'file';
}
function stackText(snapshot) {
  const raw = snapshot?.tech_stack;
  if (Array.isArray(raw)) return raw.filter(Boolean).join(' · ');
  return String(raw || '').trim();
}
function stageLabelOf(snapshot) {
  const raw = snapshot?.stage;
  if (!raw) return '';
  if (typeof raw === 'string') {
    const map = { initiate: '立 · 立项与规划', design: '绘 · 规划设计', build: '造 · 开发实现', assure: '守 · 测试运维', reflect: '炼 · 复盘迭代' };
    return map[raw] || raw;
  }
  return raw.label || raw.verb || raw.key || '';
}

/* ---------------------------------- load ---------------------------------- */

export async function load(ctx) {
  const route = ctx.route || {};
  const sub = route.sub ? String(route.sub) : '';
  if (sub === 'mine') {
    const [mineRes, projRes] = await Promise.all([
      api.listShowcases({ mine: 1, limit: 50 }),
      api.listProjects().catch(() => ({ items: [] })),
    ]);
    const projects = Array.isArray(projRes?.items) ? projRes.items : [];
    const forks = projects.filter((p) => p && p.forked_from);
    return {
      mode: 'mine',
      showcases: Array.isArray(mineRes?.items) ? mineRes.items : [],
      forks,
      tab: route.query?.tab === 'forks' ? 'forks' : 'shares',
    };
  }
  if (sub) {
    try {
      const showcase = await api.getShowcase(sub);
      return { mode: 'detail', showcase };
    } catch (err) {
      if (err?.status === 404 || err?.status === 403) return { mode: 'detail', missing: true, id: sub };
      throw err;
    }
  }
  const q = route.query || {};
  const query = {
    q: String(q.q || '').trim(),
    tag: String(q.tag || '').trim(),
    sort: sortKey(q.sort || 'stars'),
    page: Math.max(1, parseInt(q.page || '1', 10) || 1),
  };
  const params = { sort: query.sort, page: query.page, limit: PAGE_SIZE };
  if (query.q) params.q = query.q;
  if (query.tag) params.tag = query.tag;
  const res = await api.listShowcases(params);
  return {
    mode: 'list',
    items: Array.isArray(res?.items) ? res.items : [],
    total: Number(res?.total || 0),
    page: Number(res?.page || query.page),
    limit: Number(res?.limit || PAGE_SIZE),
    tags: Array.isArray(res?.tags) ? res.tags : [],
    query,
  };
}

/* --------------------------------- 封面缩略 --------------------------------- */

function coverHtml(card) {
  const tone = toneForSeed(card?.cover_seed || card?.id || 'seed');
  const prompts = Math.max(0, Number(card?.prompt_count || 0));
  const arts = Math.max(0, Number(card?.artifact_count || 0));
  const lines = [0, 1, 2, 3, 4, 5].map((i) => `<i style="width:${[92, 76, 88, 64, 82, 58][i]}%"></i>`).join('');
  return `<div class="sc-cover sc-cover--${esc(tone)}" aria-hidden="true">
    <div class="sc-cover__sheet">
      <span class="sc-cover__label">PROMPTS</span>
      <span class="sc-cover__seal">${esc(glyphSeal('炼', 22) ? '' : '')}<b>悟</b></span>
      <div class="sc-cover__lines">${lines}</div>
      <span class="sc-cover__count">${prompts ? `${prompts} 条提示词` : '提示词待生成'}</span>
    </div>
    <div class="sc-cover__board">
      <span class="sc-cover__label">RESULT</span>
      <svg class="sc-cover__graph" viewBox="0 0 128 82" fill="none" aria-hidden="true">
        <rect x="4" y="15" width="34" height="15" rx="3" class="g-node g-node--a"/>
        <rect x="4" y="50" width="34" height="15" rx="3" class="g-node g-node--b"/>
        <rect x="86" y="32" width="38" height="17" rx="3" class="g-node g-node--c"/>
        <rect x="48" y="11" width="26" height="12" rx="3" class="g-node g-node--b"/>
        <rect x="48" y="58" width="26" height="12" rx="3" class="g-node g-node--a"/>
        <path d="M38 23 C52 23 54 38 64 39 C72 40 76 40 86 40" class="g-edge g-edge--cinnabar"/>
        <path d="M38 57 C52 57 56 46 64 44 C72 42 78 42 86 42" class="g-edge"/>
        <path d="M61 23 C72 23 74 34 80 38" class="g-edge g-edge--dash"/>
        <path d="M61 64 C72 64 74 50 80 46" class="g-edge g-edge--dash"/>
      </svg>
      <span class="sc-cover__count">${arts ? `${arts} 项成果` : '成果待产出'}</span>
    </div>
  </div>`;
}

function authorLine(card, { size = 26, showTime = true } = {}) {
  const au = authorOf(card);
  return `<div class="sc-author">
    ${avatar(au, { size })}
    <div class="sc-author__text">
      <span class="sc-author__name">${esc(au.name || '匿名创作者')}</span>
      ${showTime ? `<span class="sc-author__time">${esc(timeAgo(card.published_at || card.updated_at || card.created_at))}</span>` : ''}
    </div>
  </div>`;
}

function sourceLine(card, { showLabel = true } = {}) {
  const src = sourceOf(card);
  if (!src) return '';
  const title = src.title || '一份分享';
  const author = src.author_name || '';
  return `<a class="sc-source" href="${showcaseHref(src.showcase_id || src.id || '')}" title="查看来源分享">${icon('fork', 12)}<span>${showLabel ? 'Fork 自 ' : ''}${esc(clip(title, 34))}${author ? ` · ${esc(author)}` : ''}</span></a>`;
}

/* --------------------------------- 列表渲染 --------------------------------- */

function renderCard(card) {
  const id = String(card.id || '');
  const tags = tagsOf(card);
  const starred = !!card.starred;
  const forked = !!card.forked;
  const isMine = !!card.is_mine;
  const forkPid = card.forked_from_project_id || '';
  return `<article class="sc-card reveal" data-showcase-card="${esc(id)}">
    <a class="sc-card__cover-link" href="${showcaseHref(id)}" aria-label="查看 ${esc(card.title || '分享')}">
      ${coverHtml(card)}
    </a>
    <div class="sc-card__body">
      <div class="sc-card__top">
        ${authorLine(card)}
        <div class="sc-card__badges">
          ${isMine ? visibilityBadge(card.visibility, true) : ''}
          ${card.status === 'hidden' ? statusBadge('hidden') : ''}
        </div>
      </div>
      <h2 class="sc-card__title"><a href="${showcaseHref(id)}">${esc(card.title || '未命名分享')}</a></h2>
      <p class="sc-card__tagline">${esc(card.tagline || '这位创作者还没有写简介。')}</p>
      ${tags.length ? `<div class="sc-card__tags">${tags.slice(0, 4).map((t) => `<a class="tag tag--soft" href="#/community?tag=${encodeURIComponent(t)}">${esc(t)}</a>`).join('')}</div>` : ''}
      ${sourceLine(card)}
      <div class="sc-card__meta">
        <span class="sc-meta">${icon('spine', 12)} ${num(card.prompt_count)} 条提示词</span>
        <span class="sc-meta">${icon('layers', 12)} ${num(card.artifact_count)} 项成果</span>
        ${card.project_code ? `<span class="sc-meta sc-meta--code">${esc(card.project_code)}</span>` : ''}
      </div>
      <footer class="sc-card__foot">
        <div class="sc-card__social">
          <button type="button" class="sc-stat-btn sc-star ${starred ? 'is-on' : ''}" data-action="comm-star" data-id="${esc(id)}" aria-pressed="${starred}" aria-label="Star 这份分享" title="${starred ? '取消 Star' : 'Star'}">
            ${icon('star', 14)}<b data-star-count="${esc(id)}" data-value="${Number(card.stars || 0)}">${num(card.stars)}</b>
          </button>
          <button type="button" class="sc-stat-btn sc-fork ${forked ? 'is-on' : ''}" data-action="comm-fork" data-id="${esc(id)}" data-forked="${forked ? '1' : '0'}" data-project-id="${esc(forkPid)}" data-own="${isMine ? '1' : '0'}" aria-label="${forked ? '打开我的副本' : 'Fork 这份分享'}" title="${isMine ? '自己的分享无需 Fork' : (forked ? '打开我的副本' : 'Fork 到我的项目')}">
            ${icon('fork', 14)}<b data-fork-count="${esc(id)}" data-value="${Number(card.forks || 0)}">${num(card.forks)}</b>
          </button>
        </div>
        <a class="sc-card__open" href="${showcaseHref(id)}">提示词 ↔ 成果对照 ${icon('arrow-right', 14)}</a>
      </footer>
    </div>
  </article>`;
}

function renderListHead(ctx, data) {
  const q = data.query || {};
  return `<header class="view-head comm-head">
    <div>
      <div class="view-head__kicker"><span class="kicker">COMMUNITY SHOWCASE</span><span class="rule rule--short"></span><span class="kicker kicker--muted">社区</span></div>
      <h1 class="view-head__title">社区<em class="comm-title-mark">·</em>作品集</h1>
      <p class="view-head__desc">这里陈列着工坊里被分享出来的项目：左边是 13 条可追溯的提示词，右边是它们跑出来的图纸、文档与交付物。可以 Star 收藏、Fork 一份副本继续改，也可以把你的项目发布出来。</p>
      <div class="view-head__meta">
        <span class="meta-line">${icon('globe', 13)} 共 <b>${num(data.total)}</b> 份分享</span>
        <span class="meta-line">${icon('layers', 13)} 每份含提示词清单与项目成果对照</span>
        <span class="meta-line">${icon('shield', 13)} 仅展示脱敏后的项目快照</span>
      </div>
    </div>
    <div class="view-head__actions">
      <a class="btn btn--ghost" href="#/community/mine">${icon('user', 15)}<span>我的分享 / Fork</span></a>
      <button type="button" class="btn btn--primary" data-action="comm-publish-pick">${icon('upload', 15)}<span>发布我的项目</span></button>
    </div>
  </header>`;
}

function renderList(ctx, data) {
  const q = data.query || { q: '', tag: '', sort: 'stars', page: 1 };
  const tags = (data.tags || []).filter((t) => t && t.tag);
  const totalPages = Math.max(1, Math.ceil((data.total || 0) / (data.limit || PAGE_SIZE)));
  const page = Math.min(Math.max(1, data.page || q.page || 1), totalPages);
  const hasFilter = !!(q.q || q.tag);
  const pages = [];
  for (let p = 1; p <= totalPages; p += 1) {
    if (p === 1 || p === totalPages || Math.abs(p - page) <= 1) pages.push(p);
    else if (pages[pages.length - 1] !== '…') pages.push('…');
  }
  return `<div class="view-community" data-community-view data-comm-mode="list">
    ${renderListHead(ctx, data)}
    <section class="comm-toolbar reveal" aria-label="搜索与排序">
      <form class="comm-search" data-comm-search role="search">
        <span class="comm-search__icon">${icon('search', 16)}</span>
        <input type="search" name="q" class="comm-search__input" value="${esc(q.q)}" placeholder="搜索标题、简介、标签、作者或 README…" aria-label="搜索社区作品" autocomplete="off">
        ${q.q ? `<a class="comm-search__clear" href="${esc(listHref({ ...q, q: '', page: 1 }))}" aria-label="清空搜索">${icon('close', 14)}</a>` : ''}
        <button type="submit" class="btn btn--primary btn--sm comm-search__submit">${icon('search', 14)}<span>搜索</span></button>
      </form>
      <div class="comm-sort" role="group" aria-label="排序方式">
        <span class="comm-sort__label">${icon('filter', 13)} 排序</span>
        ${COMMUNITY_SORTS.map((s) => `<button type="button" class="comm-sort__btn ${q.sort === s.key ? 'is-active' : ''}" data-action="comm-sort" data-sort="${esc(s.key)}" aria-pressed="${q.sort === s.key}">${s.icon ? icon(s.icon, 13) : ''}<span>${esc(s.label)}</span></button>`).join('')}
      </div>
    </section>
    ${tags.length || q.tag ? `<div class="comm-tags reveal" role="group" aria-label="按标签筛选">
      <span class="comm-tags__label">${icon('bookmark', 13)} 标签</span>
      <a class="comm-tag ${!q.tag ? 'is-active' : ''}" href="${esc(listHref({ ...q, tag: '', page: 1 }))}">全部</a>
      ${q.tag && !tags.some((t) => t.tag === q.tag) ? `<a class="comm-tag is-active" href="${esc(listHref({ ...q, tag: '', page: 1 }))}">${esc(q.tag)} ${icon('close', 11)}</a>` : ''}
      ${tags.map((t) => `<a class="comm-tag ${q.tag === t.tag ? 'is-active' : ''}" href="${esc(listHref({ ...q, tag: q.tag === t.tag ? '' : t.tag, page: 1 }))}">${esc(t.tag)} <small>${num(t.count)}</small></a>`).join('')}
    </div>` : ''}
    <div class="comm-results reveal">
      <span>${hasFilter ? `${icon('search', 13)} 筛选结果` : `${icon('compass', 13)} 全部作品`} <b>${num(data.total)}</b> 份${q.q ? ` · 关键词「${esc(q.q)}」` : ''}${q.tag ? ` · 标签「${esc(q.tag)}」` : ''}</span>
      <span class="comm-results__sort">按 ${esc(COMMUNITY_SORTS.find((s) => s.key === q.sort)?.label || '最多 Star')} 排列</span>
    </div>
    ${data.items.length
    ? `<div class="comm-grid">${data.items.map(renderCard).join('')}</div>`
    : `<div class="panel comm-empty reveal">${emptyState({
      iconName: 'globe',
      title: hasFilter ? '没有找到匹配的作品' : '社区还没有分享',
      desc: hasFilter ? '换个关键词或清空筛选再看看；也可以把你的项目发布成第一份分享。' : '把你的项目发布出来，让提示词与成果被更多人看见。',
      action: hasFilter
        ? `<a class="btn btn--ghost btn--sm" href="#/community">${icon('refresh', 14)}<span>清空筛选</span></a>`
        : `<button type="button" class="btn btn--primary btn--sm" data-action="comm-publish-pick">${icon('upload', 14)}<span>发布我的项目</span></button>`,
    })}</div>`}
    ${totalPages > 1 ? `<nav class="comm-pager reveal" aria-label="分页">
      ${page > 1 ? `<a class="comm-pager__btn" href="${esc(listHref({ ...q, page: page - 1 }))}" aria-label="上一页">${icon('chevron-left', 15)}</a>` : `<span class="comm-pager__btn is-disabled">${icon('chevron-left', 15)}</span>`}
      ${pages.map((p) => (p === '…'
    ? '<span class="comm-pager__gap">…</span>'
    : `<a class="comm-pager__btn ${p === page ? 'is-active' : ''}" href="${esc(listHref({ ...q, page: p }))}" aria-current="${p === page ? 'page' : 'false'}">${p}</a>`)).join('')}
      ${page < totalPages ? `<a class="comm-pager__btn" href="${esc(listHref({ ...q, page: page + 1 }))}" aria-label="下一页">${icon('chevron-right', 15)}</a>` : `<span class="comm-pager__btn is-disabled">${icon('chevron-right', 15)}</span>`}
      <span class="comm-pager__info">第 ${page} / ${totalPages} 页 · 共 ${num(data.total)} 份</span>
    </nav>` : ''}
  </div>`;
}

function listHref(query) {
  const params = new URLSearchParams();
  if (query.q) params.set('q', query.q);
  if (query.tag) params.set('tag', query.tag);
  if (query.sort && query.sort !== 'stars') params.set('sort', query.sort);
  if (query.page && Number(query.page) > 1) params.set('page', String(query.page));
  const qs = params.toString();
  return `#/community${qs ? `?${qs}` : ''}`;
}

/* --------------------------------- 详情渲染 --------------------------------- */

function renderPromptItem(p, execByAgent) {
  const key = String(p?.agent_key || '');
  const aid = execByAgent.get(key) || '';
  return `<details class="sc-prompt" data-prompt-key="${esc(key)}" data-agent-key="${esc(key)}">
    <summary class="sc-prompt__summary">
      <span class="sc-prompt__glyph" aria-hidden="true">${esc(p.glyph || '文')}</span>
      <span class="sc-prompt__head">
        <span class="sc-prompt__kicker">${esc(p.agent_name || key.toUpperCase())}${p.stage_label ? ` · ${esc(p.stage_label)}` : ''}</span>
        <span class="sc-prompt__title">${esc(p.title || p.agent_name || '提示词')}</span>
      </span>
      <span class="sc-prompt__side">
        ${aid ? `<button type="button" class="sc-prompt__out" data-action="sc-jump-artifact" data-agent-key="${esc(key)}" data-artifact-id="${esc(aid)}">${icon('play', 11)} 已产出成果 →</button>` : ''}
        ${p.version ? `<span class="pill pill--soft">v${esc(p.version)}</span>` : ''}
        <span class="sc-prompt__chev" aria-hidden="true">${icon('chevron-down', 15)}</span>
      </span>
    </summary>
    <div class="sc-prompt__body">
      <div class="sc-prompt__meta">
        ${p.tokens ? `<span class="meta-line">${icon('scale', 12)} ${esc(p.tokens)} tokens</span>` : ''}
        ${p.quality ? `<span class="meta-line">${icon('shield', 12)} 质检 ${esc(p.quality)}</span>` : ''}
        ${p.detail ? `<span class="meta-line">${icon('sliders', 12)} 档位 ${esc(p.detail)}</span>` : ''}
        ${p.source ? `<span class="meta-line">${icon('spark', 12)} ${esc(p.source)}</span>` : ''}
        ${p.created_at ? `<span class="meta-line">${icon('clock', 12)} ${esc(fullTime(p.created_at))}</span>` : ''}
      </div>
      <div class="sc-prompt__text md-body">${renderMarkdown(p.text || '（该提示词未附正文）')}</div>
    </div>
  </details>`;
}

function renderArtifact(a) {
  const id = String(a?.id || '');
  const kind = String(a?.kind || 'text');
  const key = String(a?.agent_key || '');
  const agentName = a?.agent_name || '';
  const title = a?.title || kindLabel(kind);
  const content = String(a?.content || '');
  let body = '';
  let actions = '';

  if (kind === 'link') {
    const url = isSafeHttpUrl(a?.url) ? String(a.url).trim() : '';
    body = url
      ? `<div class="sc-artifact__link">
          <span class="sc-artifact__link-icon">${icon('link', 18)}</span>
          <div class="sc-artifact__link-text">
            <b>${esc(title)}</b>
            <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(clip(url, 78))} ${icon('external', 12)}</a>
          </div>
          <a class="btn btn--ghost btn--sm" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${icon('external', 14)}<span>打开链接</span></a>
        </div>`
      : `<p class="sc-artifact__muted">${icon('alert-circle', 13)} 该链接未通过安全校验，已隐藏。</p>`;
  } else if (kind === 'asset') {
    const rawUrl = a?.url || (a?.id ? `/api/community/assets/${a.id}` : '');
    const src = safeAssetSrc(rawUrl);
    const mime = String(a?.mime || '');
    const filename = a?.filename || title || '附件';
    const sizeKb = a?.size ? `${Math.max(1, Math.round(Number(a.size) / 1024))} KB` : '';
    if (src && isImageMime(mime)) {
      body = `<figure class="sc-artifact__figure">
        <a href="${esc(src)}" target="_blank" rel="noopener noreferrer" title="查看原图"><img src="${esc(src)}" alt="${esc(title)}" loading="lazy"></a>
        <figcaption>${icon('file', 12)} ${esc(filename)}${sizeKb ? ` · ${sizeKb}` : ''} · 点击查看原图</figcaption>
      </figure>`;
    } else {
      body = `<div class="sc-artifact__file">
        <span class="sc-artifact__file-icon">${icon('file', 20)}</span>
        <div class="sc-artifact__file-text"><b>${esc(filename)}</b><span>${esc(mime || '附件')}${sizeKb ? ` · ${sizeKb}` : ''}</span></div>
      </div>`;
    }
    actions = src ? `<a class="btn btn--ghost btn--sm" href="${esc(src)}" target="_blank" rel="noopener noreferrer">${icon('external', 14)}<span>打开</span></a><a class="btn btn--ghost btn--sm" href="${esc(src)}" download="${esc(filename)}">${icon('download', 14)}<span>下载</span></a>` : '';
  } else {
    // execution / text
    const html = renderMarkdown(content || '（无正文）');
    const long = content.length > 520;
    const open = content.length <= 900;
    body = `<div class="sc-artifact__mdwrap ${long ? 'is-long' : ''} ${open ? 'is-open' : ''}" data-artifact-mdwrap>
        <div class="sc-artifact__md md-body" data-artifact-md>${html}</div>
        ${long ? `<button type="button" class="sc-artifact__more" data-action="sc-artifact-toggle" data-artifact-id="${esc(id)}" aria-expanded="${open}">${open ? '收起全文' : '展开全文'} ${icon('chevron-down', 13)}</button>` : ''}
      </div>`;
  }

  const delBtn = a?.can_delete === false ? '' : `<button type="button" class="sc-artifact__del" data-action="sc-artifact-del" data-artifact-id="${esc(id)}" data-artifact-title="${esc(title)}" title="移除这项成果" aria-label="移除成果 ${esc(title)}">${icon('trash', 14)}</button>`;

  return `<article class="sc-artifact sc-artifact--${esc(kind)}" data-artifact-id="${esc(id)}" data-artifact-kind="${esc(kind)}" data-agent-key="${esc(key)}" tabindex="-1">
    <header class="sc-artifact__head">
      <div class="sc-artifact__heading">
        <span class="sc-artifact__kind">${icon(kindIcon(kind), 12)} ${esc(kindLabel(kind))}</span>
        <h3 class="sc-artifact__title">${esc(title)}</h3>
      </div>
      <div class="sc-artifact__tools">
        ${key && agentName ? `<button type="button" class="sc-agent-chip" data-action="sc-jump-prompt" data-agent-key="${esc(key)}" title="跳到左栏对应提示词">${icon('spine', 11)} ${esc(agentName)}</button>` : ''}
        ${a?.provider || a?.model ? `<span class="pill pill--soft">${esc(a?.provider || '')}${a?.model ? ` · ${esc(a.model)}` : ''}</span>` : ''}
        ${a?.created_at ? `<span class="sc-artifact__time">${esc(timeAgo(a.created_at))}</span>` : ''}
      </div>
    </header>
    <div class="sc-artifact__body">${body}</div>
    ${(actions || delBtn) ? `<footer class="sc-artifact__foot"><div class="sc-artifact__foot-actions">${actions}</div>${delBtn}</footer>` : ''}
  </article>`;
}

function renderDetail(ctx, data) {
  const s = data.showcase || {};
  const id = String(s.id || '');
  const isMine = !!s.is_mine;
  const canEdit = !!s.can_edit || isMine;
  const admin = isAdmin();
  const starred = !!s.starred;
  const forked = !!s.forked || !!s.forked_from_project_id;
  const forkPid = s.forked_from_project_id || '';
  const tags = tagsOf(s);
  const prompts = Array.isArray(s.prompts) ? s.prompts : [];
  const artifacts = Array.isArray(s.artifacts) ? s.artifacts : [];
  const readme = String(s.readme || '').trim();
  const snap = s.project_snapshot || {};
  const src = sourceOf(s);
  const execByAgent = new Map();
  for (const a of artifacts) {
    if (a && a.kind === 'execution' && a.agent_key && !execByAgent.has(a.agent_key)) execByAgent.set(a.agent_key, a.id);
  }
  const execCount = artifacts.filter((a) => a.kind === 'execution').length;
  const otherCount = artifacts.length - execCount;
  const stack = stackText(snap);
  const stageLabel = stageLabelOf(snap);
  const hidden = s.status === 'hidden';

  return `<div class="view-community view-community--detail" data-community-view data-comm-mode="detail" data-showcase-id="${esc(id)}">
    <nav class="comm-crumb" aria-label="面包屑">
      <a href="#/community">${icon('chevron-left', 14)} 社区</a>
      <span>/</span>
      <span>${esc(clip(s.title || '分享详情', 42))}</span>
    </nav>
    ${hidden ? `<div class="sc-notice sc-notice--warn reveal">${icon('alert-circle', 15)}<div><b>这份分享已被管理员下架</b><span>仅发布者本人与管理员可见；下架期间不可被 Star、Fork 或公开展示。</span></div></div>` : ''}
    ${(s.visibility === 'private' && isMine) ? `<div class="sc-notice reveal">${icon('lock', 15)}<div><b>这是一份私密分享</b><span>仅你与管理员可见。把可见性改为「公开」后才会出现在社区列表里。</span></div></div>` : ''}
    <header class="sc-detail-head reveal">
      <div class="sc-detail-head__main">
        <div class="view-head__kicker"><span class="kicker">SHOWCASE · ${esc(s.project_code || 'PROJECT')}</span><span class="rule rule--short"></span><span class="kicker kicker--muted">提示词 ↔ 成果对照</span></div>
        <h1 class="sc-detail-title">${esc(s.title || '未命名分享')}</h1>
        ${s.tagline ? `<p class="sc-detail-tagline">${esc(s.tagline)}</p>` : ''}
        <div class="sc-detail-byline">
          ${avatar(authorOf(s), { size: 34, ring: true })}
          <div class="sc-detail-byline__text">
            <span class="sc-detail-byline__name">${esc(authorOf(s).name || '匿名创作者')}</span>
            <span class="sc-detail-byline__meta">${icon('clock', 12)} 发布于 ${esc(fullTime(s.published_at || s.created_at))}${s.updated_at && s.updated_at !== s.published_at ? ` · 更新于 ${esc(timeAgo(s.updated_at))}` : ''}</span>
          </div>
          <div class="sc-detail-badges">
            ${isMine ? visibilityBadge(s.visibility, true) : ''}
            ${s.status === 'hidden' ? statusBadge('hidden') : ''}
            ${src ? sourceLine(s, { showLabel: true }) : ''}
          </div>
        </div>
        ${tags.length ? `<div class="sc-detail-tags">${tags.map((t) => `<a class="tag tag--soft" href="#/community?tag=${encodeURIComponent(t)}">${icon('bookmark', 11)} ${esc(t)}</a>`).join('')}</div>` : ''}
      </div>
      <div class="sc-detail-head__actions">
        <button type="button" class="btn btn--ghost sc-star-btn ${starred ? 'is-on' : ''}" data-action="comm-star" data-id="${esc(id)}" aria-pressed="${starred}">${icon('star', 15)}<span>${starred ? '已 Star' : 'Star'}</span><b data-star-count="${esc(id)}" data-value="${Number(s.stars || 0)}">${num(s.stars)}</b></button>
        ${isMine ? '' : `<button type="button" class="btn ${forked ? 'btn--ghost' : 'btn--primary'} sc-fork-btn ${forked ? 'is-on' : ''}" data-action="comm-fork" data-id="${esc(id)}" data-forked="${forked ? '1' : '0'}" data-project-id="${esc(forkPid)}" data-own="0">${icon('fork', 15)}<span>${forked ? '打开我的副本' : 'Fork 一份副本'}</span></button>`}
        <button type="button" class="btn btn--quiet" data-action="comm-copy-link">${icon('copy', 15)}<span>复制链接</span></button>
        ${canEdit ? `<button type="button" class="btn btn--ghost" data-action="comm-edit">${icon('edit', 15)}<span>编辑分享</span></button>
          <button type="button" class="btn btn--quiet" data-action="comm-refresh" title="按当前项目重新快照提示词与自动 README">${icon('refresh', 15)}<span>刷新快照</span></button>
          <button type="button" class="btn btn--quiet sc-danger-quiet" data-action="comm-delete">${icon('trash', 15)}<span>撤回分享</span></button>` : ''}
        ${admin && !canEdit ? (hidden
    ? `<button type="button" class="btn btn--ghost" data-action="comm-admin-restore">${icon('refresh', 15)}<span>恢复上架</span></button>`
    : `<button type="button" class="btn btn--quiet sc-danger-quiet" data-action="comm-admin-hide">${icon('eye', 15)}<span>下架（管理员）</span></button>`) : ''}
      </div>
    </header>

    <section class="sc-stats reveal" aria-label="分享数据">
      <div class="sc-stat"><span class="sc-stat__label">${icon('star', 13)} Stars</span><b class="sc-stat__value" data-star-stat="${esc(id)}">${num(s.stars)}</b></div>
      <div class="sc-stat"><span class="sc-stat__label">${icon('fork', 13)} Forks</span><b class="sc-stat__value" data-fork-stat="${esc(id)}">${num(s.forks)}</b></div>
      <div class="sc-stat"><span class="sc-stat__label">${icon('spine', 13)} 提示词</span><b class="sc-stat__value">${num(prompts.length || s.prompt_count)}</b></div>
      <div class="sc-stat"><span class="sc-stat__label">${icon('layers', 13)} 成果产物</span><b class="sc-stat__value">${num(artifacts.length || s.artifact_count)}</b></div>
      <div class="sc-stat sc-stat--wide"><span class="sc-stat__label">${icon('globe', 13)} 项目快照</span><span class="sc-stat__code">${esc(snap.code || s.project_code || '—')} · ${esc(snap.project_type || '—')}${stack ? ` · ${esc(clip(stack, 46))}` : ''}</span></div>
    </section>

    <div class="sc-compare">
      <section class="sc-col sc-col--prompts" aria-label="提示词清单">
        <header class="sc-col__head">
          <div>
            <span class="kicker">PROMPT STACK</span>
            <h2 class="sc-col__title">提示词清单 <span class="sc-col__count">${num(prompts.length)}</span></h2>
            <p class="sc-col__desc">左栏按「立 · 绘 · 造 · 守 · 炼」排列全部提示词；点开可读全文。已产出成果的工序会标出 <b>已产出成果 →</b>，点一下即可跳到右栏对应产物。</p>
          </div>
        </header>
        ${prompts.length
    ? `<div class="sc-prompt-list">${prompts.map((p) => renderPromptItem(p, execByAgent)).join('')}</div>`
    : `<div class="panel sc-empty-inline">${emptyState({ iconName: 'spine', title: '这份分享没有提示词快照', desc: '发布时项目里还没有生成提示词。' })}</div>`}
      </section>

      <section class="sc-col sc-col--result" aria-label="项目成果">
        <header class="sc-col__head">
          <div>
            <span class="kicker">PROJECT RESULT</span>
            <h2 class="sc-col__title">项目成果 <span class="sc-col__count">${num(artifacts.length)}</span></h2>
            <p class="sc-col__desc">右栏是这份分享「跑出来」的东西：README 说明、项目档案快照，以及 AI 执行成果、文字、链接与附件。左栏选中的提示词，会在这里找到它的产出。</p>
          </div>
        </header>

        <article class="panel sc-readme">
          <header class="sc-readme__head">
            <div><span class="kicker kicker--muted">README</span><h3 class="sc-readme__title">${esc(snap.name || s.title || '项目说明')}</h3></div>
            <span class="sc-readme__badge">${icon('book', 13)} 发布者文档</span>
          </header>
          ${readme ? `<div class="sc-readme__body md-body">${renderMarkdown(readme)}</div>` : `<p class="sc-artifact__muted">${icon('info', 13)} 发布者未填写 README；以下为项目档案快照与成果产物。</p>`}
        </article>

        <article class="panel sc-snapshot">
          <header class="sc-snapshot__head">
            <div><span class="kicker kicker--muted">PROJECT SNAPSHOT</span><h3 class="sc-snapshot__title">项目档案快照</h3></div>
            <span class="sc-snapshot__note">${icon('lock', 12)} 已脱敏 · 发布时固化</span>
          </header>
          <dl class="sc-snapshot__grid">
            <div><dt>项目编号</dt><dd>${esc(snap.code || s.project_code || '—')}</dd></div>
            <div><dt>项目类型</dt><dd>${esc(snap.project_type || '—')}</dd></div>
            <div class="is-wide"><dt>项目名称</dt><dd>${esc(snap.name || s.title || '—')}</dd></div>
            <div class="is-wide"><dt>一句话简介</dt><dd>${esc(snap.tagline || s.tagline || '—')}</dd></div>
            <div class="is-wide"><dt>技术栈</dt><dd>${stack ? esc(stack) : '—'}</dd></div>
            <div><dt>周期</dt><dd>${snap.duration_weeks ? `${esc(snap.duration_weeks)} 周` : '—'}</dd></div>
            <div><dt>当前阶段</dt><dd>${stageLabel ? esc(stageLabel) : '—'}</dd></div>
          </dl>
        </article>

        <section class="sc-artifacts" aria-label="成果产物">
          <header class="sc-artifacts__head">
            <div>
              <span class="kicker">ARTIFACTS</span>
              <h3 class="sc-artifacts__title">成果产物 <span class="sc-col__count">${num(artifacts.length)}</span></h3>
            </div>
            <div class="sc-artifacts__tools">
              ${artifacts.length ? `<div class="sc-filter" role="group" aria-label="筛选成果">
                <button type="button" class="sc-filter__btn is-active" data-action="sc-filter" data-filter="all">全部 <small>${artifacts.length}</small></button>
                ${execCount ? `<button type="button" class="sc-filter__btn" data-action="sc-filter" data-filter="execution">执行成果 <small>${execCount}</small></button>` : ''}
                ${otherCount ? `<button type="button" class="sc-filter__btn" data-action="sc-filter" data-filter="other">文字 / 链接 / 附件 <small>${otherCount}</small></button>` : ''}
              </div>` : ''}
              ${canEdit ? `<button type="button" class="btn btn--ghost btn--sm" data-action="sc-upload">${icon('upload', 14)}<span>上传附件</span></button>` : ''}
            </div>
          </header>
          ${artifacts.length
    ? `<div class="sc-artifact-list" data-artifact-list>${artifacts.map(renderArtifact).join('')}</div>
             <p class="sc-artifacts__empty-note" data-artifact-empty-note hidden>${icon('info', 13)} 该分类下暂无成果产物。</p>`
    : `<div class="panel sc-empty-inline">${emptyState({
      iconName: 'layers',
      title: '还没有成果产物',
      desc: '发布者还没有把 AI 执行结果、文档或附件放进这份分享。你可以 Fork 一份副本，用自己的 Key 跑出成果。',
      action: `<a class="btn btn--ghost btn--sm" href="#/community">${icon('globe', 14)}<span>回社区看看</span></a>`,
    })}</div>`}
          ${canEdit ? `<p class="sc-artifacts__hint">${icon('info', 12)} 想追加 AI 执行成果？到「运行记录 / 钱包与密钥 → 执行记录」里选择已完成的结果，点「添加到已发布分享」；若项目尚未发布，会先打开发布弹窗并预选该执行记录。</p>` : ''}
        </section>
      </section>
    </div>
  </div>`;
}

function renderMissing(ctx, data) {
  const logged = !!auth.user;
  return `<div class="view-community view-community--missing" data-community-view data-comm-mode="missing">
    <nav class="comm-crumb" aria-label="面包屑"><a href="#/community">${icon('chevron-left', 14)} 社区</a><span>/</span><span>分享详情</span></nav>
    <section class="panel sc-missing reveal">
      <span class="sc-missing__seal" aria-hidden="true">${icon('lock', 34)}</span>
      <span class="kicker kicker--cinnabar">NOT AVAILABLE</span>
      <h1 class="sc-missing__title">这份分享暂不可见</h1>
      <p class="sc-missing__desc">它可能不存在、被发布者设为私有、被管理员下架，或已被撤回。<br>为了不泄露私有内容，系统对无权访问的分享统一显示这一页。</p>
      <div class="sc-missing__actions">
        <a class="btn btn--primary" href="#/community">${icon('globe', 15)}<span>回社区列表</span></a>
        ${!logged ? `<a class="btn btn--ghost" href="${esc(`#/login?next=${encodeURIComponent(currentHashSafe())}`)}">${icon('lock', 15)}<span>登录后查看</span></a>` : `<a class="btn btn--ghost" href="#/community/mine">${icon('user', 15)}<span>去我的分享看看</span></a>`}
      </div>
    </section>
  </div>`;
}

function currentHashSafe() {
  return window.location.hash || '#/community';
}

/* ------------------------------- 我的分享 / Fork ------------------------------- */

function renderMineShare(card) {
  const id = String(card.id || '');
  return `<article class="sc-mine-card reveal" data-showcase-card="${esc(id)}">
    <div class="sc-mine-card__cover">${coverHtml(card)}</div>
    <div class="sc-mine-card__body">
      <div class="sc-mine-card__badges">
        ${visibilityBadge(card.visibility, true)}
        ${card.status === 'hidden' ? statusBadge('hidden') : ''}
        <span class="sc-mine-card__time">${icon('clock', 12)} ${esc(timeAgo(card.updated_at || card.created_at))}</span>
      </div>
      <h2 class="sc-mine-card__title"><a href="${showcaseHref(id)}">${esc(card.title || '未命名分享')}</a></h2>
      <p class="sc-mine-card__tagline">${esc(card.tagline || '还没有写简介。')}</p>
      <div class="sc-mine-card__meta">
        <span>${icon('star', 12)} ${num(card.stars)}</span>
        <span>${icon('fork', 12)} ${num(card.forks)}</span>
        <span>${icon('spine', 12)} ${num(card.prompt_count)} 条提示词</span>
        <span>${icon('layers', 12)} ${num(card.artifact_count)} 项成果</span>
      </div>
      <footer class="sc-mine-card__foot">
        <a class="btn btn--ghost btn--sm" href="${showcaseHref(id)}">${icon('eye', 14)}<span>查看对照</span></a>
        <button type="button" class="btn btn--ghost btn--sm" data-action="comm-edit" data-id="${esc(id)}">${icon('edit', 14)}<span>编辑</span></button>
        <button type="button" class="btn btn--quiet btn--sm sc-danger-quiet" data-action="comm-delete" data-id="${esc(id)}" data-title="${esc(card.title || '')}">${icon('trash', 14)}<span>撤回</span></button>
      </footer>
    </div>
  </article>`;
}

function renderMineFork(project) {
  const pid = String(project.id || '');
  const src = project.forked_from || null;
  const published = project.published || null;
  const parts = String(project.name || project.data?.name || '未命名副本').split('·');
  const main = (parts[0] || '').trim() || '未命名副本';
  const sub = parts.slice(1).join('·').trim();
  return `<article class="sc-fork-card reveal" data-fork-project="${esc(pid)}">
    <div class="sc-fork-card__icon" aria-hidden="true">${icon('fork', 20)}</div>
    <div class="sc-fork-card__body">
      <div class="sc-fork-card__badges">
        <span class="pill pill--soft">${icon('fork', 11)} Fork 副本</span>
        ${published ? `<a class="pill pill--green" href="${showcaseHref(published.showcase_id)}">${icon('globe', 11)} 已发布</a>` : ''}
        ${project.code ? `<span class="sc-meta sc-meta--code">${esc(project.code)}</span>` : ''}
      </div>
      <h2 class="sc-fork-card__title"><a href="#/overview" data-action="comm-open-project" data-project-id="${esc(pid)}">${esc(main)}</a>${sub ? `<small> · ${esc(sub)}</small>` : ''}</h2>
      <div class="sc-fork-card__source">
        ${src ? `${icon('fork', 12)} 来源：${src.showcase_id ? `<a href="${showcaseHref(src.showcase_id)}">${esc(src.title || '来源分享')}</a>` : esc(src.title || '来源分享')}${src.author_name ? ` · ${esc(src.author_name)}` : ''}` : ''}
      </div>
      <div class="sc-fork-card__meta">
        <span>${icon('clock', 12)} 更新于 ${esc(timeAgo(project.updated_at))}</span>
        ${project.role ? `<span>${icon('user', 12)} ${esc(project.role === 'owner' ? '所有者' : project.role === 'editor' ? '可编辑' : '只读')}</span>` : ''}
        <span>${icon('layers', 12)} ${esc(project.generated_count ?? project.progress?.generated ?? 0)} 条提示词快照</span>
      </div>
    </div>
    <div class="sc-fork-card__actions">
      <button type="button" class="btn btn--primary btn--sm" data-action="comm-open-project" data-project-id="${esc(pid)}">${icon('arrow-right', 14)}<span>打开副本</span></button>
      ${src?.showcase_id ? `<a class="btn btn--ghost btn--sm" href="${showcaseHref(src.showcase_id)}">${icon('eye', 14)}<span>查看来源</span></a>` : ''}
    </div>
  </article>`;
}

function renderMine(ctx, data) {
  const tab = data.tab === 'forks' ? 'forks' : 'shares';
  return `<div class="view-community view-community--mine" data-community-view data-comm-mode="mine">
    <header class="view-head comm-head">
      <div>
        <div class="view-head__kicker"><span class="kicker">MY ATELIER</span><span class="rule rule--short"></span><span class="kicker kicker--muted">我的分享 / Fork</span></div>
        <h1 class="view-head__title">我的分享<em class="comm-title-mark">·</em>与副本</h1>
        <p class="view-head__desc">管理你发布到社区的分享（公开、私密、被下架），以及从别人作品 Fork 出来的项目副本。撤回分享不会影响原项目；Fork 副本是独立项目，可继续改档案、重算与再发布。</p>
        <div class="view-head__meta">
          <span class="meta-line">${icon('globe', 13)} 分享 <b>${num(data.showcases.length)}</b> 份</span>
          <span class="meta-line">${icon('fork', 13)} Fork 副本 <b>${num(data.forks.length)}</b> 个</span>
          <span class="meta-line">${icon('lock', 13)} 私密与被下架的分享仅你可见</span>
        </div>
      </div>
      <div class="view-head__actions">
        <a class="btn btn--ghost" href="#/community">${icon('globe', 15)}<span>回社区</span></a>
        <button type="button" class="btn btn--primary" data-action="comm-publish-pick">${icon('upload', 15)}<span>发布项目</span></button>
      </div>
    </header>
    <div class="sc-mine-tabs reveal" role="tablist" aria-label="我的分享与 Fork">
      <a class="sc-mine-tab ${tab === 'shares' ? 'is-active' : ''}" role="tab" aria-selected="${tab === 'shares'}" href="#/community/mine">${icon('globe', 15)}<span>我的分享</span><small>${num(data.showcases.length)}</small></a>
      <a class="sc-mine-tab ${tab === 'forks' ? 'is-active' : ''}" role="tab" aria-selected="${tab === 'forks'}" href="#/community/mine?tab=forks">${icon('fork', 15)}<span>我的 Fork</span><small>${num(data.forks.length)}</small></a>
    </div>
    ${tab === 'shares'
    ? (data.showcases.length
      ? `<div class="sc-mine-list">${data.showcases.map(renderMineShare).join('')}</div>`
      : `<div class="panel comm-empty reveal">${emptyState({
        iconName: 'globe',
        title: '你还没有发布过分享',
        desc: '在项目顶栏点「发布到社区」，选择可见性、写一句简介与 README，再勾选要展示的 AI 执行成果，就能把提示词与成果一起陈列出来。',
        action: `<button type="button" class="btn btn--primary btn--sm" data-action="comm-publish-pick">${icon('upload', 14)}<span>发布我的项目</span></button>`,
      })}</div>`)
    : (data.forks.length
      ? `<div class="sc-mine-list">${data.forks.map(renderMineFork).join('')}</div>
         <p class="sc-mine-note">${icon('info', 12)} Fork 副本只复制已发布的提示词快照与脱敏档案，不含原项目的变更历史、反馈与运行记录；副本里可以重新生成、重算与再发布。</p>`
      : `<div class="panel comm-empty reveal">${emptyState({
        iconName: 'fork',
        title: '还没有 Fork 过别人的作品',
        desc: '在社区里看到喜欢的项目，点「Fork 一份副本」，就会在「我的项目」里得到一份可继续改写的独立项目。',
        action: `<a class="btn btn--ghost btn--sm" href="#/community">${icon('globe', 14)}<span>去社区逛逛</span></a>`,
      })}</div>`)}
  </div>`;
}

/* ---------------------------------- render ---------------------------------- */

export function render(ctx, data) {
  if (data.mode === 'detail') return data.missing ? renderMissing(ctx, data) : renderDetail(ctx, data);
  if (data.mode === 'mine') return renderMine(ctx, data);
  return renderList(ctx, data);
}

/* ---------------------------------- mount ---------------------------------- */

export function mount(ctx, root, data) {
  const mode = data.mode;
  const state = {
    data,
    showcaseId: data.mode === 'detail' ? String(data.showcase?.id || data.id || '') : '',
    publishing: false,
  };

  const currentHash = () => window.location.hash || '#/community';
  const needLogin = () => {
    if (auth.user) return false;
    loginWithNext(currentHash());
    return true;
  };
  const reload = () => ctx.rerender();

  async function openProject(pid) {
    if (!pid) return;
    try {
      await selectProject(pid);
      await ctx.refresh({ rerender: false });
      await ctx.go('overview');
    } catch (err) {
      errorToast(err, '打开项目失败');
    }
  }

  function patchStar(id, starred, stars) {
    root.querySelectorAll(`[data-action="comm-star"][data-id="${cssEsc(id)}"]`).forEach((b) => {
      b.classList.toggle('is-on', !!starred);
      b.setAttribute('aria-pressed', String(!!starred));
      const label = b.querySelector('span');
      if (label && b.classList.contains('sc-star-btn')) label.textContent = starred ? '已 Star' : 'Star';
      b.setAttribute('title', starred ? '取消 Star' : 'Star');
    });
    root.querySelectorAll(`[data-star-count="${cssEsc(id)}"]`).forEach((el) => {
      el.textContent = num(stars);
      el.dataset.value = String(Number(stars) || 0);
    });
    root.querySelectorAll(`[data-star-stat="${cssEsc(id)}"]`).forEach((el) => { el.textContent = num(stars); });
    if (data.mode === 'list') {
      const item = (data.items || []).find((x) => String(x.id) === String(id));
      if (item) { item.starred = !!starred; item.stars = Number(stars) || 0; }
    } else if (data.mode === 'detail' && data.showcase && String(data.showcase.id) === String(id)) {
      data.showcase.starred = !!starred;
      data.showcase.stars = Number(stars) || 0;
    }
  }

  function patchFork(id, project, already) {
    root.querySelectorAll(`[data-action="comm-fork"][data-id="${cssEsc(id)}"]`).forEach((b) => {
      b.dataset.forked = '1';
      if (project?.id) b.dataset.projectId = project.id;
      b.classList.add('is-on');
      const label = b.querySelector('span');
      if (label) label.textContent = '打开我的副本';
      if (b.classList.contains('sc-fork-btn')) {
        b.classList.remove('btn--primary');
        b.classList.add('btn--ghost');
      }
      b.setAttribute('title', '打开我的副本');
      b.setAttribute('aria-label', '打开我的副本');
    });
    if (!already) {
      root.querySelectorAll(`[data-fork-count="${cssEsc(id)}"]`).forEach((el) => {
        const next = Number(el.dataset.value || 0) + 1;
        el.dataset.value = String(next);
        el.textContent = num(next);
      });
      root.querySelectorAll(`[data-fork-stat="${cssEsc(id)}"]`).forEach((el) => {
        el.textContent = num(Number(el.textContent.replace(/[^\d]/g, '')) + 1);
      });
    }
    if (data.mode === 'list') {
      const item = (data.items || []).find((x) => String(x.id) === String(id));
      if (item) { item.forked = true; item.forked_from_project_id = project?.id || item.forked_from_project_id; if (!already) item.forks = Number(item.forks || 0) + 1; }
    } else if (data.mode === 'detail' && data.showcase && String(data.showcase.id) === String(id)) {
      data.showcase.forked = true;
      data.showcase.forked_from_project_id = project?.id || data.showcase.forked_from_project_id;
      if (!already) data.showcase.forks = Number(data.showcase.forks || 0) + 1;
    }
  }

  async function toggleStar(btn) {
    const id = btn?.dataset?.id || state.showcaseId;
    if (!id) return;
    if (needLogin()) return;
    if (btn.disabled) return;
    const on = btn.classList.contains('is-on') || btn.getAttribute('aria-pressed') === 'true';
    btn.disabled = true;
    try {
      const res = on ? await api.unstarShowcase(id) : await api.starShowcase(id);
      const starred = res && typeof res.starred === 'boolean' ? res.starred : !on;
      const current = Number((root.querySelector(`[data-star-count="${cssEsc(id)}"]`)?.dataset?.value) || 0);
      const stars = res && res.stars != null ? Number(res.stars) : Math.max(0, current + (starred ? 1 : -1));
      patchStar(id, starred, stars);
      toast(starred ? '已 Star，感谢你的喜欢' : '已取消 Star', { type: 'success', duration: 1800 });
    } catch (err) {
      errorToast(err, 'Star 操作失败');
    } finally {
      btn.disabled = false;
    }
  }

  async function forkFlow(btn) {
    const id = btn?.dataset?.id || state.showcaseId;
    if (!id) return;
    if (needLogin()) return;
    if (btn.dataset.own === '1') {
      toast('这是你自己的分享，无需 Fork；想折腾可以直接改原项目。', { type: 'info', duration: 2800 });
      return;
    }
    const forked = btn.dataset.forked === '1';
    const forkPid = btn.dataset.projectId || '';
    if (forked && forkPid) {
      await openProject(forkPid);
      return;
    }
    if (forked && !forkPid) {
      toast('你已经 Fork 过这份分享，可在「我的分享 / Fork」或侧栏项目列表里打开副本。', { type: 'info', duration: 3200 });
      return;
    }
    if (btn.disabled) return;
    const old = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `${spinner(14)}<span>Fork 中…</span>`;
    try {
      const res = await api.forkShowcase(id);
      const project = res?.project || null;
      const already = !!res?.already;
      patchFork(id, project, already);
      if (project?.id) {
        toast(already ? '副本已存在，正在为你刷新项目列表' : `Fork 成功：已创建副本「${project.name || project.code || ''}」`, { type: 'success', duration: 3000 });
        await ctx.refresh({ rerender: false }).catch(() => {});
      } else {
        toast('Fork 成功', { type: 'success' });
      }
    } catch (err) {
      btn.disabled = false;
      btn.innerHTML = old;
      errorToast(err, 'Fork 失败');
    }
  }

  async function copyLink(btn) {
    const url = `${window.location.origin}${window.location.pathname}${currentHash()}`;
    await copyWithButton(btn, url, '分享链接已复制');
  }

  /* ------------------------------ 项目选择 / 发布 ------------------------------ */

  async function openProjectPicker() {
    if (needLogin()) return;
    let projects = [];
    try {
      const res = await api.listProjects();
      projects = Array.isArray(res?.items) ? res.items : [];
    } catch (err) {
      errorToast(err, '读取项目列表失败');
      return;
    }
    projects = projects.slice().sort((a, b) => String(b.updated_at || '').localeCompare(String(a.updated_at || '')));
    const body = projects.length
      ? `<p class="pub-pick__hint">${icon('info', 13)} 发布时会把项目当前的提示词、脱敏档案与 README 固化成快照；之后继续改项目不影响已发布内容，需要时可在详情页点「刷新快照」。</p>
         <div class="pub-pick">${projects.map((p) => {
    const title = String(p.name || p.data?.name || '未命名项目');
    const parts = title.split('·');
    const published = p.published || null;
    const canWrite = p.role === 'owner' || p.role === 'editor' || p.role === 'admin';
    return `<button type="button" class="pub-pick__item" data-pick-project="${esc(p.id || '')}" ${canWrite ? '' : 'disabled title="只读成员无法发布"'}>
          <span class="pub-pick__seal" aria-hidden="true">${esc((parts[0] || '项').trim().slice(0, 2) || '项')}</span>
          <span class="pub-pick__body">
            <b>${esc((parts[0] || title).trim())}</b>
            <small>${esc(p.code || '')} · ${esc(p.role === 'viewer' ? '只读成员' : p.role === 'editor' ? '可编辑' : p.role === 'admin' ? '管理员' : '所有者')}${parts[1] ? ` · ${esc(parts.slice(1).join('·').trim())}` : ''}</small>
          </span>
          <span class="pub-pick__state">${published ? `<span class="pill pill--green">${icon('globe', 11)} 已发布 · ${published.visibility === 'private' ? '私密' : '公开'}</span><small>点击编辑分享</small>` : `<span class="pill pill--soft">${icon('upload', 11)} 未发布</span><small>点击发布</small>`}</span>
        </button>`;
  }).join('')}</div>`
      : `<div class="pub-pick__empty">${emptyState({ iconName: 'folder', title: '还没有可发布的项目', desc: '先在工坊里新建一个项目并生成提示词，再回来发布到社区。', action: `<a class="btn btn--primary btn--sm" href="#/overview">${icon('plus', 14)}<span>去工作台</span></a>` })}</div>`;
    await openModal({
      title: '发布到社区',
      kicker: 'PUBLISH TO COMMUNITY',
      subtitle: '选择一个项目，把提示词与成果固化成一份可对照的分享。',
      size: 'md',
      className: 'modal--publish-pick',
      body,
      onMount: ({ layer, close }) => {
        layer.addEventListener('click', (ev) => {
          const b = ev.target instanceof Element ? ev.target.closest('[data-pick-project]') : null;
          if (!b || b.disabled) return;
          const pid = b.dataset.pickProject;
          close(null);
          openPublishFlow(pid);
        });
      },
    });
  }

  async function openPublishFlow(projectId, { showcase = null, preselectExecution = null } = {}) {
    if (state.publishing) return;
    state.publishing = true;
    try {
      await openPublishModal({
        ctx,
        projectId: projectId || null,
        showcase: showcase || null,
        preselectExecution: preselectExecution || null,
        onDone: async (result) => {
          state.publishing = false;
          if (result?.showcase?.id && data.mode === 'detail') {
            await reload();
          } else {
            await reload();
          }
        },
        onCancel: () => { state.publishing = false; },
      });
    } catch (err) {
      state.publishing = false;
      errorToast(err, '打开发布弹窗失败');
    }
  }

  async function editCurrentShowcase(id) {
    if (!id) return;
    const s = data.mode === 'detail' ? data.showcase : (data.mode === 'mine' ? (data.showcases || []).find((x) => String(x.id) === String(id)) : null);
    if (!s) { toast('找不到这份分享，请刷新页面后重试', { type: 'error' }); return; }
    let pid = s.project_id || s.project?.id || '';
    if (!pid && data.mode === 'mine') {
      // 我的分享列表里可能带 project_id；若没有则尝试从项目列表反查
      try {
        const res = await api.listProjects();
        const match = (res?.items || []).find((p) => p.published?.showcase_id === id);
        if (match) pid = match.id;
      } catch { /* ignore */ }
    }
    await openPublishFlow(pid, { showcase: s });
  }

  async function deleteShowcase(id, title) {
    if (!id) return;
    const ok = await confirmDialog({
      title: '撤回这份分享？',
      kicker: 'WITHDRAW SHOWCASE',
      message: `「${title || '这份分享'}」将从社区撤回，原项目与提示词不受影响；已有的 Star 与 Fork 副本会保留。撤回后无法恢复，需要时可重新发布。`,
      confirmLabel: '撤回分享',
      cancelLabel: '先留着',
      danger: true,
      iconName: 'trash',
    });
    if (!ok) return;
    try {
      await api.deleteShowcase(id);
      toast('分享已撤回，原项目不受影响', { type: 'success' });
      if (data.mode === 'detail') {
        await ctx.go('community', 'mine');
      } else {
        await reload();
      }
    } catch (err) {
      errorToast(err, '撤回分享失败');
    }
  }

  async function refreshShowcase(id) {
    if (!id) return;
    try {
      await api.refreshShowcase(id);
      toast('已按当前项目重新快照提示词与 README', { type: 'success' });
      await reload();
    } catch (err) {
      errorToast(err, '刷新快照失败');
    }
  }

  async function adminSetStatus(id, status) {
    if (!id) return;
    const restore = status === 'published';
    if (!restore) {
      const ok = await confirmDialog({
        title: '下架这份分享？',
        kicker: 'ADMIN · HIDE SHOWCASE',
        message: '下架后该分享不再出现在社区列表，也不能被 Star / Fork；发布者本人与管理员仍可在「我的分享」中看到。可随时恢复上架。',
        confirmLabel: '下架',
        cancelLabel: '取消',
        danger: true,
        iconName: 'eye',
      });
      if (!ok) return;
    }
    try {
      await api.adminUpdateShowcase(id, { status });
      toast(restore ? '已恢复上架' : '已下架该分享', { type: 'success' });
      await reload();
    } catch (err) {
      errorToast(err, restore ? '恢复失败' : '下架失败');
    }
  }

  /* -------------------------------- 成果交互 -------------------------------- */

  function focusArtifact(artifactId, agentKey = '') {
    const list = root.querySelector('[data-artifact-list]');
    if (!list) return;
    let card = artifactId ? list.querySelector(`[data-artifact-id="${cssEsc(artifactId)}"]`) : null;
    if (!card && agentKey) card = list.querySelector(`[data-artifact-kind="execution"][data-agent-key="${cssEsc(agentKey)}"]`);
    if (!card && agentKey) card = list.querySelector(`[data-agent-key="${cssEsc(agentKey)}"]:not([data-prompt-key])`);
    if (!card) {
      toast('这项提示词还没有对应的成果产物，可以 Fork 后用 AI 执行产出。', { type: 'info', duration: 3000 });
      return;
    }
    // 若被筛选隐藏，先切回全部
    if (card.hidden) {
      root.querySelectorAll('[data-action="sc-filter"]').forEach((b) => b.classList.toggle('is-active', b.dataset.filter === 'all'));
      list.querySelectorAll('.sc-artifact').forEach((a) => { a.hidden = false; });
      const note = root.querySelector('[data-artifact-empty-note]');
      if (note) note.hidden = true;
    }
    const wrap = card.querySelector('[data-artifact-mdwrap]');
    if (wrap && !wrap.classList.contains('is-open')) {
      wrap.classList.add('is-open');
      const btn = card.querySelector('[data-action="sc-artifact-toggle"]');
      if (btn) { btn.innerHTML = `收起全文 ${icon('chevron-down', 13)}`; btn.setAttribute('aria-expanded', 'true'); }
    }
    card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    root.querySelectorAll('.sc-artifact.is-focused').forEach((a) => a.classList.remove('is-focused'));
    card.classList.add('is-focused');
    root.querySelectorAll('.sc-prompt.is-linked').forEach((d) => d.classList.remove('is-linked'));
    const prompt = agentKey ? root.querySelector(`.sc-prompt[data-prompt-key="${cssEsc(agentKey)}"]`) : null;
    if (prompt) prompt.classList.add('is-linked');
    setTimeout(() => card.classList.remove('is-focused'), 2400);
  }

  function focusPrompt(agentKey) {
    if (!agentKey) return;
    const p = root.querySelector(`.sc-prompt[data-prompt-key="${cssEsc(agentKey)}"]`);
    if (!p) { toast('左栏没有找到对应的提示词。', { type: 'info' }); return; }
    p.open = true;
    p.scrollIntoView({ behavior: 'smooth', block: 'start' });
    p.classList.add('is-flash');
    setTimeout(() => p.classList.remove('is-flash'), 1600);
  }

  function toggleArtifact(btn) {
    const card = btn.closest('.sc-artifact');
    const wrap = card?.querySelector('[data-artifact-mdwrap]');
    if (!wrap) return;
    const open = wrap.classList.toggle('is-open');
    btn.setAttribute('aria-expanded', String(open));
    btn.innerHTML = `${open ? '收起全文' : '展开全文'} ${icon('chevron-down', 13)}`;
  }

  function applyFilter(filter) {
    const list = root.querySelector('[data-artifact-list]');
    if (!list) return;
    let shown = 0;
    list.querySelectorAll('.sc-artifact').forEach((a) => {
      const kind = a.dataset.artifactKind || '';
      const match = filter === 'all' || (filter === 'execution' ? kind === 'execution' : kind !== 'execution');
      a.hidden = !match;
      if (match) shown += 1;
    });
    root.querySelectorAll('[data-action="sc-filter"]').forEach((b) => {
      const on = b.dataset.filter === filter;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', String(on));
    });
    const note = root.querySelector('[data-artifact-empty-note]');
    if (note) note.hidden = shown > 0;
  }

  async function deleteArtifact(btn) {
    const aid = btn?.dataset?.artifactId || '';
    const title = btn?.dataset?.artifactTitle || '这项成果';
    const sid = state.showcaseId;
    if (!aid || !sid) return;
    const ok = await confirmDialog({
      title: '移除这项成果？',
      kicker: 'REMOVE ARTIFACT',
      message: `「${title}」将从这份分享中移除，原项目的执行记录与提示词不受影响。`,
      confirmLabel: '移除',
      cancelLabel: '取消',
      danger: true,
      iconName: 'trash',
    });
    if (!ok) return;
    try {
      await api.deleteShowcaseArtifact(sid, aid);
      toast('成果已移除', { type: 'success' });
      await reload();
    } catch (err) {
      errorToast(err, '移除成果失败');
    }
  }

  function openUploadAsset() {
    const sid = state.showcaseId;
    if (!sid) return;
    const body = `<form class="sc-upload" data-sc-upload novalidate>
      <div class="field">
        <label class="field__label" for="sc-up-title">成果标题 <span class="field__req" aria-hidden="true">必填</span></label>
        <input class="input" id="sc-up-title" name="title" type="text" maxlength="60" placeholder="例如：系统架构图（答辩版）">
      </div>
      <div class="field">
        <label class="field__label" for="sc-up-file">选择文件 <span class="field__req" aria-hidden="true">必填</span></label>
        <input class="input input--file" id="sc-up-file" name="file" type="file" accept=".png,.jpg,.jpeg,.webp,.gif,.pdf,.zip,.md,.txt,.mmd,.drawio,image/png,image/jpeg,image/webp,image/gif,application/pdf,application/zip,text/markdown,text/plain">
        <p class="field__hint">${icon('info', 12)} 支持图片（png/jpg/webp/gif）、PDF、zip、md、txt、mmd、drawio；单个 ≤ 6 MB，每份分享最多 8 个附件。</p>
      </div>
      <p class="sc-upload__error" data-sc-upload-error hidden></p>
      <div class="sc-upload__actions">
        <button type="button" class="btn btn--ghost" data-sc-upload-cancel>取消</button>
        <button type="submit" class="btn btn--primary" data-sc-upload-submit>${icon('upload', 15)}<span>上传并添加</span></button>
      </div>
    </form>`;
    openModal({
      title: '上传附件到分享',
      kicker: 'ATTACH TO SHOWCASE',
      subtitle: '图片或文档会作为「附件」成果展示在右栏，可用于补充图纸、答辩材料或演示视频链接说明。',
      size: 'sm',
      body,
      onMount: ({ layer, close }) => {
        const form = layer.querySelector('[data-sc-upload]');
        const errEl = layer.querySelector('[data-sc-upload-error]');
        const setErr = (m) => { if (errEl) { errEl.hidden = !m; errEl.textContent = m || ''; } };
        layer.querySelector('[data-sc-upload-cancel]')?.addEventListener('click', () => close(null));
        form?.addEventListener('submit', async (ev) => {
          ev.preventDefault();
          setErr('');
          const fd = new FormData(form);
          const file = fd.get('file');
          const title = String(fd.get('title') || '').trim();
          if (!(file instanceof File) || !file.size) { setErr('请先选择要上传的文件'); return; }
          if (!title) { setErr('请填写成果标题'); return; }
          if (file.size > 6 * 1024 * 1024) { setErr('文件超过 6 MB，请压缩后再上传'); return; }
          const submit = layer.querySelector('[data-sc-upload-submit]');
          if (submit) { submit.disabled = true; submit.innerHTML = `${spinner(14)}<span>上传中…</span>`; }
          try {
            const b64 = await fileToBase64(file);
            const up = await api.uploadShowcaseAsset(sid, { filename: file.name, mime: file.type || 'application/octet-stream', data_b64: b64 });
            const asset = up?.asset || up;
            await api.addShowcaseArtifact(sid, { kind: 'asset', title, asset_id: asset?.id });
            toast('附件已上传并添加到分享', { type: 'success' });
            close(true);
            await reload();
          } catch (err) {
            if (submit) { submit.disabled = false; submit.innerHTML = `${icon('upload', 15)}<span>上传并添加</span>`; }
            setErr(err?.message || '上传失败，请重试');
          }
        });
      },
    });
  }

  /* --------------------------------- 事件委托 --------------------------------- */

  const onClick = async (ev) => {
    const target = ev.target instanceof Element ? ev.target : null;
    if (!target) return;
    const el = target.closest('[data-action]');
    if (!el || !root.contains(el)) return;
    const action = el.dataset.action;
    switch (action) {
      case 'comm-sort': {
        ev.preventDefault();
        const prevQ = data.mode === 'list' ? (data.query || {}) : {};
        ctx.go('community', null, {
          q: prevQ.q || '',
          tag: prevQ.tag || '',
          sort: el.dataset.sort || 'stars',
          page: 1,
        });
        break;
      }
      case 'comm-star':
        ev.preventDefault();
        await toggleStar(el);
        break;
      case 'comm-fork':
        ev.preventDefault();
        await forkFlow(el);
        break;
      case 'comm-open-fork':
        ev.preventDefault();
        await openProject(el.dataset.projectId || el.dataset.id);
        break;
      case 'comm-open-project':
        ev.preventDefault();
        await openProject(el.dataset.projectId);
        break;
      case 'comm-copy-link':
        ev.preventDefault();
        await copyLink(el);
        break;
      case 'comm-publish-pick':
        ev.preventDefault();
        await openProjectPicker();
        break;
      case 'comm-edit':
        ev.preventDefault();
        await editCurrentShowcase(el.dataset.id || state.showcaseId);
        break;
      case 'comm-refresh':
        ev.preventDefault();
        await refreshShowcase(el.dataset.id || state.showcaseId);
        break;
      case 'comm-delete':
        ev.preventDefault();
        await deleteShowcase(el.dataset.id || state.showcaseId, el.dataset.title || data.showcase?.title || '');
        break;
      case 'comm-admin-hide':
        ev.preventDefault();
        await adminSetStatus(el.dataset.id || state.showcaseId, 'hidden');
        break;
      case 'comm-admin-restore':
        ev.preventDefault();
        await adminSetStatus(el.dataset.id || state.showcaseId, 'published');
        break;
      case 'sc-jump-artifact':
        ev.preventDefault();
        ev.stopPropagation();
        focusArtifact(el.dataset.artifactId || '', el.dataset.agentKey || '');
        break;
      case 'sc-jump-prompt':
        ev.preventDefault();
        focusPrompt(el.dataset.agentKey || '');
        break;
      case 'sc-artifact-toggle':
        ev.preventDefault();
        toggleArtifact(el);
        break;
      case 'sc-filter':
        ev.preventDefault();
        applyFilter(el.dataset.filter || 'all');
        break;
      case 'sc-artifact-del':
        ev.preventDefault();
        await deleteArtifact(el);
        break;
      case 'sc-upload':
        ev.preventDefault();
        openUploadAsset();
        break;
      case 'comm-retry':
        ev.preventDefault();
        await reload();
        break;
      default:
        break;
    }
  };

  const onSubmit = (ev) => {
    const form = ev.target instanceof Element ? ev.target.closest('[data-comm-search]') : null;
    if (!form) return;
    ev.preventDefault();
    const q = String(new FormData(form).get('q') || '').trim();
    const prev = data.query || {};
    const base = data.mode === 'list' ? prev : {};
    ctx.go('community', null, { q, tag: base.tag || '', sort: base.sort || 'stars', page: 1 });
  };

  // 搜索框回车/清空后保持焦点体验：仅在列表页绑定
  root.addEventListener('click', onClick);
  root.addEventListener('submit', onSubmit);

  return () => {
    root.removeEventListener('click', onClick);
    root.removeEventListener('submit', onSubmit);
  };
}

function cssEsc(value) {
  const s = String(value ?? '');
  if (typeof CSS !== 'undefined' && typeof CSS.escape === 'function') return CSS.escape(s);
  return s.replace(/["\\]/g, '\\$&');
}
