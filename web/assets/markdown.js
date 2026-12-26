/**
 * markdown.js — 面向提示词阅读的轻量 Markdown 渲染器。
 * 特性：安全转义、隐藏 HTML 注释（含 ZC-BIND 绑定注释）、标题 / 列表（含嵌套）/
 * 表格 / 引用 / 代码块 / 分隔线 / 行内强调与链接。不渲染外部图片，避免任何外部请求。
 */

export function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

const RE_FENCE = /^\s*(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/;
const RE_HEADING = /^(#{1,6})\s+(.+?)\s*#*\s*$/;
const RE_HR = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;
const RE_LIST = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const RE_QUOTE = /^\s*>\s?/;
const RE_DELIM = /^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$/;

function stripComments(text) {
  return text
    .replace(/<!--[\s\S]*?-->/g, '')
    .replace(/<!--[\s\S]*$/g, '');
}

function emphasis(text) {
  return text
    .replace(/\*\*\*([^*\n]+?)\*\*\*/g, '<strong><em>$1</em></strong>')
    .replace(/\*\*([^*\n]+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[\s（(【「])__([^_\n]+?)__(?=[\s，。；：、）)】」]|$)/g, '$1<strong>$2</strong>')
    .replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, '$1<em>$2</em>')
    .replace(/~~([^~\n]+?)~~/g, '<del>$1</del>');
}

function inline(raw) {
  let text = String(raw ?? '');
  const tokens = [];
  const put = (html) => {
    tokens.push(html);
    return `\u0000T${tokens.length - 1}\u0000`;
  };
  // 行内代码先抽离，避免内部的 * _ < 等被处理
  text = text.replace(/`([^`\n]+)`/g, (_m, code) => put(`<code>${escapeHtml(code)}</code>`));
  text = escapeHtml(text);
  // 图片不加载外链，只留文字索引
  text = text.replace(/!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)/g, (_m, alt) => put(`<span class="md-figure-ref">〔图：${alt || '未命名'}〕</span>`));
  // 链接（仅 http/https/mailto）
  text = text.replace(/\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)/g, (_m, label, url) => {
    const rawUrl = url.replace(/&amp;/g, '&');
    if (!/^(https?:|mailto:)/i.test(rawUrl)) return label;
    return put(`<a href="${url}" target="_blank" rel="noopener noreferrer">${emphasis(label)}</a>`);
  });
  text = emphasis(text);
  for (let k = 0; k < 5 && text.includes('\u0000T'); k++) {
    text = text.replace(/\u0000T(\d+)\u0000/g, (_m, i) => tokens[Number(i)] ?? '');
  }
  return text;
}

function isTableStart(lines, i) {
  const line = lines[i];
  if (!line || !line.includes('|')) return false;
  const next = lines[i + 1];
  return !!next && RE_DELIM.test(next);
}

function isBlockStart(lines, i) {
  const line = lines[i];
  if (!line) return false;
  return (
    RE_FENCE.test(line) ||
    RE_HEADING.test(line) ||
    RE_HR.test(line) ||
    RE_QUOTE.test(line) ||
    RE_LIST.test(line) ||
    isTableStart(lines, i)
  );
}

function splitRow(line) {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|')) s = s.slice(0, -1);
  return s.split('|').map((c) => c.trim());
}

function alignOf(cell) {
  const left = cell.startsWith(':');
  const right = cell.endsWith(':');
  if (left && right) return 'center';
  if (right) return 'right';
  if (left) return 'left';
  return '';
}

function renderTable(lines, i) {
  const header = splitRow(lines[i]);
  const aligns = splitRow(lines[i + 1]).map(alignOf);
  let j = i + 2;
  const rows = [];
  while (j < lines.length && lines[j].trim() && lines[j].includes('|') && !RE_FENCE.test(lines[j]) && !RE_HEADING.test(lines[j])) {
    rows.push(splitRow(lines[j]));
    j++;
  }
  const al = (idx) => (aligns[idx] ? ` style="text-align:${aligns[idx]}"` : '');
  let html = '<div class="md-table-wrap"><table><thead><tr>';
  header.forEach((cell, idx) => {
    html += `<th${al(idx)}>${inline(cell)}</th>`;
  });
  html += '</tr></thead><tbody>';
  for (const row of rows) {
    html += '<tr>';
    header.forEach((_h, idx) => {
      html += `<td${al(idx)}>${inline(row[idx] ?? '')}</td>`;
    });
    html += '</tr>';
  }
  html += '</tbody></table></div>';
  return [html, j];
}

function indentWidth(str) {
  return str.replace(/\t/g, '  ').length;
}

function parseList(lines, start) {
  const first = lines[start];
  const baseIndent = indentWidth(first.match(/^(\s*)/)[1]);
  const type = /^\s*\d+[.)]\s+/.test(first) ? 'ol' : 'ul';
  const items = [];
  let i = start;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      let j = i + 1;
      while (j < lines.length && !lines[j].trim()) j++;
      if (j < lines.length) {
        const nextIndent = indentWidth(lines[j].match(/^(\s*)/)[1]);
        if (nextIndent > baseIndent || (RE_LIST.test(lines[j]) && nextIndent >= baseIndent)) {
          i = j;
          continue;
        }
      }
      break;
    }
    const ind = indentWidth(line.match(/^(\s*)/)[1]);
    if (RE_LIST.test(line)) {
      if (ind === baseIndent) {
        const itemType = /^\s*\d+[.)]\s+/.test(line) ? 'ol' : 'ul';
        if (itemType !== type) break;
        const m = line.match(/^\s*(?:[-*+]|\d+[.)])\s+(.*)$/);
        items.push({ text: m[1], blocks: [], children: [] });
        i++;
        continue;
      }
      if (ind > baseIndent) {
        if (!items.length) break;
        const [childHtml, next] = parseList(lines, i);
        items[items.length - 1].children.push(childHtml);
        i = next;
        continue;
      }
      break;
    }
    if (ind > baseIndent && items.length) {
      // 列表项的缩进续行：收成段落或简单行
      const cont = [];
      let j = i;
      while (j < lines.length && lines[j].trim() && !RE_LIST.test(lines[j]) && indentWidth(lines[j].match(/^(\s*)/)[1]) > baseIndent) {
        cont.push(lines[j].trim());
        j++;
      }
      if (cont.length) {
        items[items.length - 1].blocks.push(`<p>${cont.map(inline).join('<br>')}</p>`);
        i = j;
        continue;
      }
    }
    break;
  }
  let html = `<${type}>`;
  for (const item of items) {
    let text = item.text;
    let prefix = '';
    const task = text.match(/^\[([ xX])\]\s+(.*)$/);
    if (task) {
      const done = task[1].toLowerCase() === 'x';
      prefix = `<span class="md-task${done ? ' md-task--done' : ''}" aria-hidden="true">${done ? '✓' : '□'}</span>`;
      text = task[2];
    }
    html += `<li>${prefix}${inline(text)}${item.blocks.join('')}${item.children.join('')}</li>`;
  }
  html += `</${type}>`;
  return [html, i];
}

function renderBlocks(lines) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }

    // 代码块
    let fm = line.match(RE_FENCE);
    if (fm) {
      const fenceChar = fm[1][0];
      const fenceLen = fm[1].length;
      const lang = fm[2] || '';
      const closeRe = new RegExp(`^\\s*${fenceChar === '`' ? '`' : '~'}{${fenceLen},}\\s*$`);
      const buf = [];
      i++;
      while (i < lines.length && !closeRe.test(lines[i])) {
        buf.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      out.push(
        `<div class="md-code"><div class="md-code__bar"><span class="md-code__lang">${escapeHtml(lang || 'text')}</span><span class="md-code__hint">源码块</span></div><pre><code>${escapeHtml(buf.join('\n'))}</code></pre></div>`
      );
      continue;
    }

    // 标题
    const hm = line.match(RE_HEADING);
    if (hm) {
      const level = Math.min(hm[1].length, 4);
      out.push(`<h${level}>${inline(hm[2])}</h${level}>`);
      i++;
      continue;
    }

    // 分隔线
    if (RE_HR.test(line)) {
      out.push('<hr>');
      i++;
      continue;
    }

    // 引用
    if (RE_QUOTE.test(line)) {
      const buf = [];
      while (i < lines.length && (RE_QUOTE.test(lines[i]) || (lines[i].trim() && !isBlockStart(lines, i) && buf.length))) {
        if (RE_QUOTE.test(lines[i])) {
          buf.push(lines[i].replace(RE_QUOTE, ''));
          i++;
        } else {
          break;
        }
      }
      out.push(`<blockquote>${renderBlocks(buf)}</blockquote>`);
      continue;
    }

    // 表格
    if (isTableStart(lines, i)) {
      const [html, next] = renderTable(lines, i);
      out.push(html);
      i = next;
      continue;
    }

    // 列表
    if (RE_LIST.test(line)) {
      const [html, next] = parseList(lines, i);
      out.push(html);
      i = next;
      continue;
    }

    // 段落
    const buf = [];
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines, i)) {
      buf.push(lines[i]);
      i++;
    }
    if (buf.length) out.push(`<p>${buf.map(inline).join('<br>')}</p>`);
    else i++;
  }
  return out.join('\n');
}

/** 阅读视图：隐藏全部 HTML 注释（含 ZC-BIND 绑定注释），渲染为安全 HTML。 */
export function renderMarkdown(source) {
  const text = stripComments(String(source ?? '').replace(/\r\n?/g, '\n'));
  return renderBlocks(text.split('\n'));
}

/** 纯文本摘要（用于列表预览，剥离 markdown 符号与注释）。 */
export function plainSummary(source, max = 90) {
  const text = stripComments(String(source ?? ''))
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/^#{1,6}\s+/gm, '')
    .replace(/[*_`>#|]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
  return text.length > max ? text.slice(0, max) + '…' : text;
}
