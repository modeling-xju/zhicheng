/**
 * icons.js — 细线图标与朱砂印章，全部内联 SVG，不依赖任何外部资源。
 */

const PATHS = {
  compass: '<circle cx="12" cy="12" r="9"/><path d="M15.6 8.4l-2.1 5.1-5.1 2.1 2.1-5.1 5.1-2.1z"/>',
  spine: '<path d="M4 6h5M4 12h5M4 18h5"/><circle cx="12.5" cy="6" r="1.6"/><circle cx="12.5" cy="12" r="1.6"/><circle cx="12.5" cy="18" r="1.6"/><path d="M17 6h3M17 12h3M17 18h3"/>',
  blueprint: '<rect x="3" y="4" width="7" height="5" rx="1"/><rect x="14" y="4" width="7" height="5" rx="1"/><rect x="8.5" y="15" width="7" height="5" rx="1"/><path d="M6.5 9v2.5h11V9M12 11.5V15"/>',
  chart: '<path d="M4 4v16h16"/><path d="M7 16l3.6-4.2 3 2.2L18.5 7"/><path d="M15.5 7h3v3"/>',
  branch: '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/><path d="M6 7v10M18 10c0 4.2-4 5-8 5"/>',
  bubble: '<path d="M4 5.5h16v10.5H9.4L4 20V5.5z"/><path d="M8 9.5h8M8 12.8h5"/>',
  file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  download: '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 20h14"/>',
  check: '<path d="M4.5 12.5l5 5L19.5 6.5"/>',
  close: '<path d="M6 6l12 12M18 6L6 18"/>',
  copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="1.5"/><path d="M15.5 5.5h-10a1.5 1.5 0 00-1.5 1.5v10"/>',
  refresh: '<path d="M19.5 8.5A8 8 0 105.2 9.8"/><path d="M19.5 4v4.5H15"/><path d="M4.5 15.5A8 8 0 0018.8 14.2"/><path d="M4.5 20v-4.5H9"/>',
  history: '<path d="M4 12a8 8 0 108-8 8 8 0 00-6.4 3.2"/><path d="M4 4v4h4"/><path d="M12 8v4.5l3 1.8"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h10"/>',
  'chevron-down': '<path d="M6 9.5l6 6 6-6"/>',
  'chevron-right': '<path d="M9.5 6l6 6-6 6"/>',
  'chevron-left': '<path d="M14.5 6l-6 6 6 6"/>',
  'chevron-up': '<path d="M6 14.5l6-6 6 6"/>',
  'arrow-right': '<path d="M4 12h15M13 6l6 6-6 6"/>',
  'arrow-left': '<path d="M20 12H5M11 6l-6 6 6 6"/>',
  'arrow-up-right': '<path d="M7 17L17 7M8 7h9v9"/>',
  external: '<path d="M13 5h6v6M19 5l-8 8M10 6H6a1 1 0 00-1 1v11a1 1 0 001 1h11a1 1 0 001-1v-4"/>',
  alert: '<path d="M12 4l9 15.5H3L12 4z"/><path d="M12 9.5v4.2M12 16.7v.3"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 7.8v.4"/>',
  shield: '<path d="M12 3l7 2.6v5.6c0 4.4-2.8 7.8-7 9.8-4.2-2-7-5.4-7-9.8V5.6L12 3z"/><path d="M8.6 12l2.3 2.3 4.5-4.6"/>',
  spark: '<path d="M12 3l1.9 5.4L19 10l-5.1 1.6L12 17l-1.9-5.4L5 10l5.1-1.6L12 3z"/><path d="M18.5 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7.7-2z"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>',
  trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7"/><path d="M10 10.5v5.5M14 10.5v5.5"/>',
  reset: '<path d="M4 12a8 8 0 108-8 8 8 0 00-6.4 3.2"/><path d="M4 4v4h4"/><path d="M12 8v4.5l3 1.8"/>',
  'zoom-in': '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M10.5 7.8v5.4M7.8 10.5h5.4"/>',
  'zoom-out': '<circle cx="10.5" cy="10.5" r="6.5"/><path d="M15.5 15.5L21 21M7.8 10.5h5.4"/>',
  expand: '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
  shrink: '<path d="M4 9h5V4M20 9h-5V4M4 15h5v5M20 15h-5v5"/>',
  lock: '<rect x="5" y="10.5" width="14" height="9.5" rx="1.5"/><path d="M8 10.5V8a4 4 0 018 0v2.5M12 14.5v2"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 1.8"/>',
  book: '<path d="M4 5.5A1.5 1.5 0 015.5 4H11v16H5.5A1.5 1.5 0 014 18.5v-13z"/><path d="M20 5.5A1.5 1.5 0 0018.5 4H13v16h5.5a1.5 1.5 0 001.5-1.5v-13z"/>',
  quote: '<path d="M5 6h5v5H7v2.5c0 1.4-.7 2.4-2 3M14 6h5v5h-3v2.5c0 1.4-.7 2.4-2 3"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
  code: '<path d="M8.5 8L4.5 12l4 4M15.5 8l4 4-4 4M13.5 5.5l-3 13"/>',
  list: '<path d="M8 6.5h12M8 12h12M8 17.5h12"/><circle cx="4.2" cy="6.5" r="1"/><circle cx="4.2" cy="12" r="1"/><circle cx="4.2" cy="17.5" r="1"/>',
  grid: '<rect x="4" y="4" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="4" width="6.5" height="6.5" rx="1"/><rect x="4" y="13.5" width="6.5" height="6.5" rx="1"/><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1"/>',
  send: '<path d="M4 11.5L20 4l-6 16-3.2-6.5L4 11.5z"/><path d="M10.8 13.5L20 4"/>',
  'check-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M8.2 12.2l2.6 2.6 5-5.2"/>',
  'x-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M9 9l6 6M15 9l-6 6"/>',
  'alert-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.8v5M12 15.8v.4"/>',
  target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.6"/><path d="M12 2.5v2.8M12 18.7v2.8M2.5 12h2.8M18.7 12h2.8"/>',
  layers: '<path d="M12 3.5l9 4.5-9 4.5L3 8l9-4.5z"/><path d="M3 12l9 4.5 9-4.5M3 16l9 4.5 9-4.5"/>',
  link: '<path d="M10 14a4 4 0 005.7 0l3-3A4 4 0 0013 5.3l-1.5 1.5"/><path d="M14 10a4 4 0 00-5.7 0l-3 3A4 4 0 0011 18.7l1.5-1.5"/>',
  flag: '<path d="M5 21V4M5 4.5h11l-1.8 3.8L16 12H5"/>',
  filter: '<path d="M4 5.5h16l-6 7.2V19l-4 1.5v-7.8L4 5.5z"/>',
  user: '<circle cx="12" cy="8" r="3.6"/><path d="M4.8 20c.6-3.8 3.3-5.8 7.2-5.8s6.6 2 7.2 5.8"/>',
  thumb: '<path d="M7 10.5l3.5-6.5c1.5 0 2.5 1.1 2.3 2.6L12 10.5h5.2a2 2 0 012 2.4l-1.2 5.4a2 2 0 01-2 1.7H7V10.5z"/><path d="M3.5 10.5h3.5v9.5H3.5z"/>',
  sliders: '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
  archive: '<rect x="3.5" y="4.5" width="17" height="4.5" rx="1"/><path d="M5 9v10.5h14V9M9.5 13h5"/>',
  'arrow-down': '<path d="M12 4v15M6 13l6 6 6-6"/>',
  rotate: '<path d="M20 5v5h-5"/><path d="M20 10a8 8 0 10-2.3 6.7"/>',
  'arrow-up': '<path d="M12 20V5M6 11l6-6 6 6"/>',
  calendar: '<rect x="4" y="5.5" width="16" height="14.5" rx="1.5"/><path d="M4 10h16M8 3.5v4M16 3.5v4"/>',
  coin: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v10M9.2 9.3c0-1 1.1-1.8 2.8-1.8s2.8.8 2.8 1.9c0 2.8-5.6 1.4-5.6 4.3 0 1.1 1.2 1.9 2.8 1.9s2.8-.8 2.8-1.9"/>',
  'file-text': '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 11h6M9 14.5h6M9 18h4"/>',
  function: '<path d="M9.5 4.5c-2 0-2.8 1-3 2.6L5 20M4.5 10h7"/><path d="M14 11.5l5 7M19 11.5l-5 7"/>',
  scale: '<path d="M12 4v16M7 20h10M4 7h16M6.5 7L3.5 13h6L6.5 7zM17.5 7l-3 6h6l-3-6z"/>',
  spinner: '<path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3M6 6l2.1 2.1M15.9 15.9L18 18M18 6l-2.1 2.1M8.1 15.9L6 18"/>',
  star: '<path d="M12 3.5l2.6 5.3 5.9.85-4.25 4.15 1 5.85L12 16.9l-5.25 2.75 1-5.85L3.5 9.65l5.9-.85L12 3.5z"/>',
  timer: '<circle cx="12" cy="13" r="7.5"/><path d="M12 9v4l2.6 1.6M9 3h6M12 3v2.5"/>',
  wallet: '<path d="M4 7.5A2.5 2.5 0 016.5 5H18v3"/><path d="M4 7.5V18a1 1 0 001 1h14a1 1 0 001-1V9.5H6.5A2.5 2.5 0 014 7.5z"/><circle cx="16.5" cy="14" r="1"/>',
  wrench: '<path d="M14.5 4.2a5 5 0 00-5.7 7L4 16l3.5 3.5 4.8-4.8a5 5 0 007-5.7l-3 3-2.8-2.8 3-3z"/>',
  /* v3 */
  users: '<circle cx="9" cy="8.5" r="3.2"/><path d="M3 19.5c.5-3.3 2.8-5 6-5s5.5 1.7 6 5"/><path d="M16 5.6a3.2 3.2 0 010 6.1M17.5 14.9c2 .5 3.2 2 3.5 4.6"/>',
  share: '<circle cx="6" cy="12" r="2.4"/><circle cx="17.5" cy="5.5" r="2.4"/><circle cx="17.5" cy="18.5" r="2.4"/><path d="M8.2 11l7.2-4.3M8.2 13l7.2 4.3"/>',
  key: '<circle cx="8" cy="15.5" r="3.8"/><path d="M10.8 12.8L19.5 4M16 7.5l2.6 2.6M13.3 10.2l2 2"/>',
  logout: '<path d="M10 4.5H6a1.5 1.5 0 00-1.5 1.5v12A1.5 1.5 0 006 19.5h4"/><path d="M9.5 12h10M16 8.5l3.5 3.5L16 15.5"/>',
  play: '<path d="M8 5.2l11 6.8-11 6.8V5.2z"/>',
  settings: '<circle cx="12" cy="12" r="3.1"/><path d="M12 3.2l1.2 2.3 2.5-.5 1 2.2 2.3 1-.3 2.5 1.7 1.8-1.4 2 .6 2.4-2.1 1.4-1.2 2.2-2.5-.5-2.3 1.2-2.2-1.3-2.6.2-1-2.3-2.3-1 .3-2.5-1.7-1.8 1.4-2-.6-2.4 2.1-1.4 1.2-2.2 2.5.5L12 3.2z"/>',
  'credit-card': '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M3 10h18M6.5 14.5h4"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.6 2.4 3.9 5.2 3.9 8.5s-1.3 6.1-3.9 8.5c-2.6-2.4-3.9-5.2-3.9-8.5s1.3-6.1 3.9-8.5z"/>',
  upload: '<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 20h14"/>',
  message: '<path d="M4 5.5h16v11H10L4 20V5.5z"/><path d="M8 9.5h8M8 13h5"/>',
  fork: '<circle cx="6" cy="5" r="2"/><circle cx="18" cy="5" r="2"/><circle cx="12" cy="19" r="2"/><path d="M6 7v2.5A3.5 3.5 0 009.5 13h5A3.5 3.5 0 0018 9.5V7M12 13v4"/>',
  gift: '<rect x="4" y="9" width="16" height="11" rx="1.5"/><path d="M3.5 9h17M12 9v11M12 9c-1-3-2.4-4.5-4-4.5a2 2 0 000 4.5M12 9c1-3 2.4-4.5 4-4.5a2 2 0 010 4.5"/>',
  'arrow-up-right-circle': '<circle cx="12" cy="12" r="8.5"/><path d="M9.5 14.5l5-5M10 9.5h4.5V14"/>',
  server: '<rect x="4" y="4.5" width="16" height="6" rx="1.5"/><rect x="4" y="13.5" width="16" height="6" rx="1.5"/><path d="M7.5 7.5h.3M7.5 16.5h.3M11 7.5h6M11 16.5h6"/>',
  qr: '<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><path d="M14 14h2v2h-2zM18 14h2M14 18h2M18 18h2v2h-2z"/>',
  wechat: '<path d="M9.5 4C5.9 4 3 6.5 3 9.6c0 1.8 1 3.4 2.6 4.4L5 17l3-1.5c.5.1 1 .2 1.5.2"/><path d="M21 14.3c0-2.8-2.6-5.1-5.8-5.1s-5.8 2.3-5.8 5.1 2.6 5.1 5.8 5.1c.5 0 1-.1 1.5-.2l2.6 1.3-.5-2.3c1.4-.9 2.2-2.3 2.2-3.9z"/>',
  qq: '<path d="M12 3.5c2.6 0 4.4 2.2 4.4 5.2 0 .6.4 1.2.8 1.9.7 1.2 1.3 2.3 1.3 3.7 0 1.4-.7 2.4-1.8 2.9.4.8.7 1.6.7 2.3 0 .8-.6 1.2-1.5 1.2-.8 0-1.5-.4-2.2-1.1-.5.1-1.1.2-1.7.2s-1.2-.1-1.7-.2c-.7.7-1.4 1.1-2.2 1.1-.9 0-1.5-.4-1.5-1.2 0-.7.3-1.5.7-2.3-1.1-.5-1.8-1.5-1.8-2.9 0-1.4.6-2.5 1.3-3.7.4-.7.8-1.3.8-1.9 0-3 1.8-5.2 4.4-5.2z"/>',
  alipay: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M6.5 8.5h7M10 5.5v6M6.5 13c3 0 7-1.2 9-4M7 16.5c2.6-2 6.5-3 10.5-2.4"/>',
  bank: '<path d="M3.5 9.5L12 4l8.5 5.5M5 10v7M9.5 10v7M14.5 10v7M19 10v7M3.5 20h17"/>',
  search: '<circle cx="10.8" cy="10.8" r="6.3"/><path d="M15.5 15.5L20 20"/>',
  bookmark: '<path d="M6.5 4h11v16l-5.5-3.6L6.5 20V4z"/>',
  tag: '<path d="M4 4.5h7.2L20 13.3 13.3 20 4.5 11.2V4.5z"/><circle cx="8.2" cy="8.2" r="1.3"/>',
  canvas: '<rect x="3" y="4" width="7" height="5" rx="1"/><rect x="14" y="4" width="7" height="5" rx="1"/><rect x="8.5" y="15" width="7" height="5" rx="1"/><path d="M6.5 9v2.5h11V9M12 11.5V15"/>',
};

export function icon(name, size = 18, className = '') {
  const body = PATHS[name] || PATHS.info;
  return `<svg class="icon${className ? ' ' + className : ''}" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

export const STAR_PATH = 'M12 2.6l2.9 5.9 6.5.95-4.7 4.6 1.1 6.5L12 17.5l-5.8 3.05 1.1-6.5-4.7-4.6 6.5-.95L12 2.6z';

/** 单颗星：fraction 为 0–1，用双层裁剪实现半星与平均分。 */
export function starSvg(fraction = 1, size = 16, extraClass = '') {
  const id = 'st' + Math.random().toString(36).slice(2, 8);
  if (fraction >= 0.999) {
    return `<svg class="star-svg ${extraClass}" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR_PATH}" fill="currentColor"/></svg>`;
  }
  if (fraction <= 0.001) {
    return `<svg class="star-svg star-svg--empty ${extraClass}" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true"><path d="${STAR_PATH}" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>`;
  }
  const w = Math.round(fraction * 24 * 100) / 100;
  return `<svg class="star-svg ${extraClass}" width="${size}" height="${size}" viewBox="0 0 24 24" aria-hidden="true">
    <defs><clipPath id="${id}"><rect x="0" y="0" width="${w}" height="24"/></clipPath></defs>
    <path d="${STAR_PATH}" fill="none" stroke="currentColor" stroke-width="1.4"/>
    <path d="${STAR_PATH}" fill="currentColor" clip-path="url(#${id})"/>
  </svg>`;
}

/** 环形朱砂印章：当前阶段 + 五阶段刻度。 */
export function stageStamp({ verb = '炼', no = 5, english = 'REFLECT', size = 172, id = 'stamp-arc' } = {}) {
  return `<svg class="stamp-svg" width="${size}" height="${size}" viewBox="0 0 160 160" role="img" aria-label="当前阶段印章：${verb} · ${english}">
    <defs>
      <path id="${id}" d="M 80 80 m -57 0 a 57 57 0 1 1 114 0 a 57 57 0 1 1 -114 0"/>
    </defs>
    <g transform="rotate(-7 80 80)" fill="none" stroke="currentColor">
      <circle cx="80" cy="80" r="75" stroke-width="2.2"/>
      <circle cx="80" cy="80" r="70.5" stroke-width="0.8" stroke-dasharray="1.5 3.4"/>
      <circle cx="80" cy="80" r="43" stroke-width="0.9"/>
    </g>
    <g transform="rotate(-7 80 80)" fill="currentColor">
      <text font-family="'JetBrains Mono','Cascadia Mono',Consolas,monospace" font-size="8" letter-spacing="2.1">
        <textPath href="#${id}" startOffset="7%">ZHICHENG PROMPT WORKSHOP · 智程提示词工坊 ·</textPath>
      </text>
      <text x="80" y="95" text-anchor="middle" font-family="'Noto Serif SC','Source Han Serif SC','Songti SC','SimSun',serif" font-size="46" font-weight="700">${verb}</text>
      <text x="80" y="116" text-anchor="middle" font-family="'JetBrains Mono','Cascadia Mono',Consolas,monospace" font-size="6.8" letter-spacing="2.2">STAGE 0${no} · ${english}</text>
    </g>
    <g transform="rotate(-7 80 80)" fill="none" stroke="currentColor" stroke-width="1">
      <path d="M23 80h-9M137 80h9M80 23v-9M80 137v9"/>
    </g>
  </svg>`;
}

/** 朱砂方印（品牌标识）。 */
export function brandSeal(size = 40, extraClass = '') {
  return `<span class="brand-seal${extraClass ? ' ' + extraClass : ''}" style="--seal-size:${size}px" aria-hidden="true">
    <span class="brand-seal__inner">智</span>
  </span>`;
}

/** 印章式汉字徽记。tone: ink | cinnabar | dai | gold | outline | muted */
export function glyphSeal(glyph, { tone = 'ink', size = 'md', className = '', title = '' } = {}) {
  return `<span class="glyph-seal glyph-seal--${tone} glyph-seal--${size}${className ? ' ' + className : ''}"${title ? ` title="${title}"` : ''} aria-hidden="true"><span class="glyph-seal__char">${glyph}</span></span>`;
}
