// 장면 명세(JSON) → 1920x1080 HTML 모션 클립
// 화면에는 장면 번호·문장을 넣지 않는다(키워드는 흑백 인포그래픽에서만).

const W = 1920, H = 1080;
const SAFE = { x: Math.round(W * 0.06), y: Math.round(H * 0.06) };

const STYLES = {
  mono: {
    name: '흑백 인포그래픽', desc: '흰 배경 · 맥 브라우저 창 · 스터닝 산스 · 아이콘 중심',
    bg: '#ffffff', fg: '#111111', sub: '#d9d9d9', card: '#ffffff', cardBorder: '#e2e2e2',
    accent: '#111111', accent2: '#6b6b6b', line: '#cfcfcf', shadow: '0 18px 40px rgba(0,0,0,.08)', radius: 22,
  },
  pastel: {
    name: '파스텔', desc: '파스텔 wash · 여백 있는 UI · 정보의 공간 이동',
    bg: 'linear-gradient(135deg,#fbf6ff 0%,#f1f7ff 50%,#f3fbf6 100%)', fg: '#3b3355', sub: '#e7e0f5', card: '#ffffff',
    cardBorder: '#efe8fb', accent: '#8b6cf0', accent2: '#ffb38a', line: '#d9cff3', shadow: '0 20px 50px rgba(139,108,240,.14)', radius: 28,
    palette: ['#efe6ff', '#e3f4ec', '#ffeede', '#e2eeff', '#fde7f1'],
  },
  dark: {
    name: '다크', desc: '남색 무대 · 밝은 핵심 · 초점과 깊이',
    bg: 'radial-gradient(ellipse at 50% 40%,#1d2850 0%,#0e1430 70%)', fg: '#e9edff', sub: '#2a3566', card: '#18214a',
    cardBorder: '#2b3770', accent: '#ffd166', accent2: '#7aa2ff', line: '#33407a', shadow: '0 24px 60px rgba(0,0,0,.45)', radius: 20,
  },
  iconic: {
    name: '아이코닉', desc: '#090909 무대 · 공전 링 · 스켈레톤 카드 · 스터닝 산스',
    bg: '#090909', fg: '#f2f2f2', sub: '#262626', card: '#121212', cardBorder: '#2b2b2b',
    accent: '#3ddc84', accent2: '#e8833a', line: '#2c2c2c', shadow: '0 0 0 rgba(0,0,0,0)', radius: 16,
  },
  puplic: {
    name: '퍼플릭', desc: '중성 배경 · 문서 도식 · 보라 도형 · 중성 연결선',
    bg: '#f3f3f6', fg: '#2a2a35', sub: '#dcdce6', card: '#ffffff', cardBorder: '#e4e4ee',
    accent: '#7c5cff', accent2: '#b9a8ff', line: '#c9c9d6', shadow: '0 14px 34px rgba(40,40,80,.08)', radius: 18,
  },
};

const ICONS = {
  doc: '<path d="M14 6h22l10 10v36a4 4 0 0 1-4 4H14a4 4 0 0 1-4-4V10a4 4 0 0 1 4-4z"/><path d="M36 6v10h10M18 30h20M18 38h20M18 46h12"/>',
  mail: '<rect x="6" y="12" width="48" height="36" rx="5"/><path d="M8 16l22 17 22-17"/>',
  chart: '<path d="M8 50h46"/><rect x="14" y="30" width="8" height="18"/><rect x="28" y="20" width="8" height="28"/><rect x="42" y="10" width="8" height="38"/>',
  clock: '<circle cx="30" cy="30" r="22"/><path d="M30 16v15l10 6"/>',
  server: '<rect x="10" y="8" width="40" height="16" rx="3"/><rect x="10" y="30" width="40" height="16" rx="3"/><path d="M18 16h2M18 38h2"/>',
  user: '<circle cx="30" cy="20" r="10"/><path d="M10 52c2-12 10-18 20-18s18 6 20 18"/>',
  folder: '<path d="M6 16a4 4 0 0 1 4-4h14l6 6h20a4 4 0 0 1 4 4v24a4 4 0 0 1-4 4H10a4 4 0 0 1-4-4z"/>',
  terminal: '<rect x="6" y="10" width="48" height="40" rx="5"/><path d="M16 24l8 6-8 6M28 38h14"/>',
  github: '<path d="M30 6a24 24 0 0 0-7.6 46.8c1.2.2 1.6-.5 1.6-1.2v-4.2c-6.7 1.4-8.1-3.2-8.1-3.2-1.1-2.8-2.7-3.5-2.7-3.5-2.2-1.5.2-1.5.2-1.5 2.4.2 3.7 2.5 3.7 2.5 2.1 3.7 5.6 2.6 7 2 .2-1.6.8-2.6 1.5-3.2-5.3-.6-11-2.7-11-11.9 0-2.6.9-4.8 2.5-6.5-.3-.6-1.1-3.1.2-6.4 0 0 2-.6 6.6 2.5a23 23 0 0 1 12 0c4.6-3.1 6.6-2.5 6.6-2.5 1.3 3.3.5 5.8.2 6.4 1.6 1.7 2.5 3.9 2.5 6.5 0 9.2-5.6 11.3-11 11.9.9.8 1.6 2.2 1.6 4.5v6.7c0 .7.4 1.4 1.7 1.2A24 24 0 0 0 30 6z"/>',
  gear: '<circle cx="30" cy="30" r="8"/><path d="M30 6v8M30 46v8M6 30h8M46 30h8M13 13l6 6M41 41l6 6M13 47l6-6M41 19l6-6"/>',
  image: '<rect x="6" y="10" width="48" height="40" rx="5"/><circle cx="20" cy="24" r="5"/><path d="M6 44l14-12 10 8 8-6 16 12"/>',
  check: '<circle cx="30" cy="30" r="22"/><path d="M19 31l8 8 15-16"/>',
  cloud: '<path d="M18 46h26a10 10 0 0 0 0-20 14 14 0 0 0-27-2A11 11 0 0 0 18 46z"/>',
  db: '<ellipse cx="30" cy="14" rx="20" ry="7"/><path d="M10 14v32c0 4 9 7 20 7s20-3 20-7V14M10 30c0 4 9 7 20 7s20-3 20-7"/>',
  bolt: '<path d="M34 6L14 34h14l-4 20 22-30H32z"/>',
  search: '<circle cx="26" cy="26" r="16"/><path d="M38 38l14 14"/>',
};
const ICON_NAMES = Object.keys(ICONS);

function icon(name, size, color, sw = 3.2) {
  const p = ICONS[name] || ICONS.doc;
  return `<svg width="${size}" height="${size}" viewBox="0 0 60 60" fill="none" stroke="${color}" stroke-width="${sw}" stroke-linecap="round" stroke-linejoin="round">${p}</svg>`;
}

function pic(imgs, i, w, h, r = 14, extra = '') {
  const u = imgs[i % imgs.length];
  return `<div style="width:${Math.round(w)}px;height:${Math.round(h)}px;border-radius:${r}px;overflow:hidden;background:#ddd;${extra}"><img src="${esc(u)}" style="width:100%;height:100%;object-fit:cover;display:block" alt=""></div>`;
}

function esc(s) { return String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }

// ---------------- 레이아웃 ----------------
function skeleton(st, w, lines = 3, dark = false) {
  let h = '';
  for (let i = 0; i < lines; i++) {
    const lw = i === 0 ? w * 0.55 : w * (0.9 - i * 0.12);
    h += `<div style="height:${i === 0 ? 14 : 10}px;width:${Math.max(30, lw)}px;border-radius:8px;background:${i === 0 ? (dark ? st.accent : st.fg) : st.sub};opacity:${i === 0 ? .85 : 1};margin-top:${i ? 12 : 0}px"></div>`;
  }
  return h;
}

function cardBg(st, i) { return st.palette ? st.palette[i % st.palette.length] : st.card; }

function layoutCards(spec, st, T, imgs = []) {
  const n = clamp(spec.count || 4, 2, 8);
  const cols = n <= 4 ? n : Math.ceil(n / 2), rows = n <= 4 ? 1 : 2;
  const gap = 40, areaW = W - SAFE.x * 2 - 160, areaH = rows === 1 ? 420 : 640;
  const cw = Math.min(360, (areaW - gap * (cols - 1)) / cols), ch = rows === 1 ? 420 : 300;
  const totalW = cols * cw + (cols - 1) * gap, x0 = (W - totalW) / 2, y0 = (H - (rows * ch + (rows - 1) * gap)) / 2;
  const els = [];
  for (let i = 0; i < n; i++) {
    const c = i % cols, r = Math.floor(i / cols);
    const hi = i === spec.highlight;
    const ic = (spec.icons && spec.icons[i % spec.icons.length]) || ICON_NAMES[i % ICON_NAMES.length];
    els.push({ x: x0 + c * (cw + gap), y: y0 + r * (ch + gap), w: cw, h: ch, anim: 'pop', hi,
      html: `<div class="card" style="background:${cardBg(st, i)};border-color:${hi ? st.accent : st.cardBorder}">${imgs.length ? pic(imgs, i, cw - 76, ch * (rows === 1 ? 0.55 : 0.5)) : icon(ic, 72, hi ? st.accent : st.fg)}<div style="margin-top:${imgs.length ? 22 : 28}px">${skeleton(st, cw - 80, imgs.length ? 2 : 3, st === STYLES.iconic)}</div></div>` });
  }
  return els;
}

function layoutFlow(spec, st, T, imgs = []) {
  const n = clamp(spec.count || 3, 2, 5);
  const box = 220, gap = (W - SAFE.x * 2 - 200 - n * box) / Math.max(1, n - 1);
  const x0 = SAFE.x + 100, y = H / 2 - box / 2 - 30;
  const els = [];
  for (let i = 0; i < n; i++) {
    const ic = (spec.icons && spec.icons[i % spec.icons.length]) || ['folder', 'gear', 'doc', 'check', 'cloud'][i];
    const hi = i === spec.highlight || (spec.highlight == null && i === n - 1);
    els.push({ x: x0 + i * (box + gap), y, w: box, h: box, anim: 'pop', hi,
      html: imgs.length ? `<div class="card" style="padding:10px;background:${st.card};border-color:${hi ? st.accent : st.cardBorder}">${pic(imgs, i, box - 24, box - 24, 12)}</div>` : `<div class="card center" style="background:${cardBg(st, i)};border-color:${hi ? st.accent : st.cardBorder}">${icon(ic, 96, hi ? st.accent : st.fg)}</div>` });
    els.push({ x: x0 + i * (box + gap) + 30, y: y + box + 34, w: box - 60, h: 14, anim: 'rise',
      html: `<div style="height:14px;border-radius:7px;background:${st.sub}"></div>` });
    if (i < n - 1) {
      els.push({ x: x0 + i * (box + gap) + box + 20, y: y + box / 2 - 3, w: gap - 40, h: 6, anim: 'draw',
        html: `<div class="arrow" style="background:${st.line}"><i style="border-left-color:${st.line}"></i></div>` });
    }
  }
  return els;
}

function layoutGrid(spec, st, T, imgs = []) {
  const n = clamp(spec.count || 8, 4, 12);
  const cols = n <= 6 ? 3 : 4, rows = Math.ceil(n / cols);
  const cw = 300, ch = 150, gx = 46, gy = 40;
  const x0 = (W - (cols * cw + (cols - 1) * gx)) / 2, y0 = (H - (rows * ch + (rows - 1) * gy)) / 2;
  const els = [];
  for (let i = 0; i < n; i++) {
    const hi = i === (spec.highlight ?? 1) || i === ((spec.highlight ?? 1) + cols + 1) % n;
    const ic = (spec.icons && spec.icons[i % spec.icons.length]) || 'github';
    els.push({ x: x0 + (i % cols) * (cw + gx), y: y0 + Math.floor(i / cols) * (ch + gy), w: cw, h: ch, anim: 'rise', hi,
      html: `<div class="card row" style="background:${cardBg(st, i)};border-color:${hi ? st.accent : st.cardBorder}">${imgs.length ? pic(imgs, i, 84, 84, 12) : icon(ic, 54, hi ? st.accent : st.fg)}<div style="margin-left:22px;flex:1">${skeleton(st, 150, 2)}<div class="dots">${'<b style="background:' + (hi ? st.accent : st.sub) + '"></b>'.repeat(6)}</div></div></div>` });
  }
  return els;
}

function layoutCompare(spec, st, T, imgs = []) {
  const pw = 640, ph = 560, gap = 120, x0 = (W - (pw * 2 + gap)) / 2, y = (H - ph) / 2;
  const icL = (spec.icons && spec.icons[0]) || 'terminal', icR = (spec.icons && spec.icons[1]) || 'bolt';
  const panel = (ic, good, i) => `<div class="card" style="background:${cardBg(st, i)};border-color:${good ? st.accent : st.cardBorder}">
    <div class="row" style="gap:20px">${icon(ic, 80, good ? st.accent : st.accent2)}<div style="flex:1">${skeleton(st, 360, 2)}</div></div>
    <div style="margin-top:${imgs.length ? 30 : 46}px">${imgs.length ? pic(imgs, i, 578, 300, 14) : skeleton(st, 520, 4)}</div>
    <div class="badge" style="background:${good ? st.accent : st.sub}">${icon(good ? 'check' : 'clock', 44, good ? (st === STYLES.dark ? '#111' : '#fff') : st.fg)}</div></div>`;
  return [
    { x: x0, y, w: pw, h: ph, anim: 'slideL', html: panel(icL, false, 0) },
    { x: x0 + pw + gap, y, w: pw, h: ph, anim: 'slideR', hi: true, html: panel(icR, true, 1) },
    { x: x0 + pw + 20, y: H / 2 - 40, w: gap - 40, h: 80, anim: 'pop', html: `<div class="center" style="height:80px;font:800 44px/1 sans-serif;color:${st.accent2}">↔</div>` },
  ];
}

function layoutStack(spec, st, T, imgs = []) {
  const n = clamp(spec.count || 6, 3, 10), cw = 420, ch = 280;
  const cx = W / 2 + 140, cy = H / 2 - 60;
  const els = [{ x: SAFE.x + 120, y: H / 2 - 220, w: 460, h: 440, anim: 'rise',
    html: `<div class="card" style="background:${cardBg(st, 9)};border-color:${st.cardBorder}"><div style="height:16px;width:180px;border-radius:8px;background:${st.accent2}"></div><div style="margin-top:30px">${skeleton(st, 380, 7)}</div></div>` }];
  for (let i = 0; i < n; i++) {
    const dx = ((i * 97) % 300) - 150, dy = ((i * 61) % 240) - 120;
    els.push({ x: cx + dx - cw / 2 + 120, y: cy + dy - ch / 2 + 60, w: cw, h: ch, anim: 'drop', rot: ((i * 37) % 14) - 7,
      html: imgs.length ? `<div class="card" style="padding:10px;background:${st.card};border-color:${i === n - 1 ? st.accent : st.cardBorder}">${pic(imgs, i, cw - 24, ch - 24, 10)}</div>` : `<div class="card center" style="background:${cardBg(st, i)};border-color:${i === n - 1 ? st.accent : st.cardBorder}">${icon((spec.icons && spec.icons[i % spec.icons.length]) || 'image', 110, i === n - 1 ? st.accent : st.fg, 2.6)}</div>` });
  }
  return els;
}

function layoutBrowser(spec, st, styleKey, imgs = []) {
  const bw = 1300, bh = 720, x = (W - bw) / 2, y = (H - bh) / 2 + 20;
  const kw = styleKey === 'mono' && spec.keyword ? esc(spec.keyword).slice(0, 24) : '';
  const n = clamp(spec.count || 4, 2, 6);
  let tiles = '';
  for (let i = 0; i < n; i++) {
    tiles += `<div class="tile" style="background:${cardBg(st, i)};border-color:${i === spec.highlight ? st.accent : st.cardBorder};animation-delay:var(--d${i})">${imgs.length ? pic(imgs, i, 166, 100, 10) : icon((spec.icons && spec.icons[i % spec.icons.length]) || ICON_NAMES[i], 56, i === spec.highlight ? st.accent : st.fg)}<div style="margin-top:18px">${skeleton(st, 150, 2)}</div></div>`;
  }
  const els = [{ x, y, w: bw, h: bh, anim: 'pop', browser: true,
    html: `<div class="browser" style="background:${st.card};border-color:${st.cardBorder}">
      <div class="bar" style="border-color:${st.cardBorder}"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i><i style="background:#28c840"></i><div class="url" style="background:${st.sub}"></div></div>
      <div class="bbody">${kw ? `<div class="kw" style="color:${st.fg}"><span class="type">${kw}</span><b class="caret" style="background:${st.fg}"></b></div>` : `<div style="height:22px;width:420px;border-radius:11px;background:${st.fg};opacity:.85"></div>`}
      <div class="tiles">${tiles}</div></div></div>` }];
  return els;
}

function layoutPhoto(spec, st, T, imgs = []) {
  const els = [];
  const fw = 1240, fh = 700, x = SAFE.x + 70, y = (H - fh) / 2;
  els.push({ x, y, w: fw, h: fh, anim: 'pop', html: imgs.length
    ? `<div class="card" style="padding:0;overflow:hidden;border-color:${st.cardBorder}"><div class="kb">${pic(imgs, 0, fw, fh, 0)}</div></div>`
    : `<div class="card center" style="background:${cardBg(st, 0)};border-color:${st.cardBorder}">${icon('image', 200, st.fg, 2)}</div>` });
  const n = clamp(spec.count || 3, 2, 3);
  for (let i = 0; i < n; i++) {
    const sw = 400, sh = 190;
    els.push({ x: W - SAFE.x - sw - 20, y: y + 30 + i * (sh + 50), w: sw, h: sh, anim: 'slideR', hi: i === (spec.highlight ?? 0),
      html: `<div class="card row" style="padding:22px;background:${cardBg(st, i + 1)};border-color:${i === (spec.highlight ?? 0) ? st.accent : st.cardBorder}">${imgs.length > 1 ? pic(imgs, i + 1, 130, 130, 12) : icon((spec.icons && spec.icons[i % spec.icons.length]) || ICON_NAMES[i], 64, st.fg)}<div style="margin-left:22px;flex:1">${skeleton(st, 190, 3)}</div></div>` });
  }
  return els;
}

const LAYOUTS = { photo: layoutPhoto, cards: layoutCards, flow: layoutFlow, grid: layoutGrid, compare: layoutCompare, stack: layoutStack, browser: layoutBrowser };

function clamp(v, a, b) { return Math.max(a, Math.min(b, Math.round(Number(v) || a))); }

// ---------------- 타임라인 배치 ----------------
function schedule(els, duration, spec) {
  const starts = [];
  const span = Math.max(0.6, duration - 1.2);
  const step = Math.min(1.2, span / Math.max(1, els.length));
  els.forEach((e, i) => { e.delay = +(0.25 + i * step).toFixed(2); starts.push(e.delay); });
  // 하이라이트 펄스로 1.5초 공백 채우기
  const pulses = [];
  let last = starts[starts.length - 1] || 0;
  const hiEls = els.filter(e => e.hi);
  let k = 0;
  while (duration - last > 1.4) {
    last = +(last + 1.2).toFixed(2);
    if (last > duration - 0.2) break;
    const target = hiEls.length ? hiEls[k % hiEls.length] : els[k % els.length];
    pulses.push({ target, at: last });
    starts.push(last); k++;
  }
  return { starts, pulses };
}

function renderScene(spec, opts) {
  const styleKey = STYLES[opts.style] ? opts.style : 'mono';
  const st = STYLES[styleKey];
  const duration = Math.max(2.5, Math.min(14, Number(opts.duration) || 5));
  const layout = LAYOUTS[spec.layout] ? spec.layout : 'cards';
  // 장면 파일은 projects/<폴더>/scenes/ 에 저장되므로 상대 경로로 바꿔 서버 없이 파일만 열어도 보이게 한다
  const imgs = (opts.images || []).filter(Boolean).map(u => String(u).replace(/^\/imagedb\//, '../../../imagedb/'));
  const els = LAYOUTS[layout](spec, st, styleKey, imgs);
  const { starts, pulses } = schedule(els, duration, spec);
  const zoom = ['in', 'out', 'pan'].includes(spec.zoom) ? spec.zoom : 'in';
  const pulseMap = new Map();
  pulses.forEach(p => { const a = pulseMap.get(p.target) || []; a.push(p.at); pulseMap.set(p.target, a); });

  const body = els.map((e, i) => {
    const ps = pulseMap.get(e) || [];
    const anims = [`${e.anim} .7s cubic-bezier(.2,.8,.2,1) ${e.delay}s both`].concat(ps.map(t => `pulse .8s ease ${t}s 1`));
    const tileVars = e.browser ? Array.from({ length: 6 }, (_, j) => `--d${j}:${(e.delay + 0.6 + j * 0.45).toFixed(2)}s`).join(';') + ';' : '';
    return `<div class="el" data-i="${i}" style="${tileVars}left:${Math.round(e.x)}px;top:${Math.round(e.y)}px;width:${Math.round(e.w)}px;height:${Math.round(e.h)}px;--rot:${e.rot || 0}deg;animation:${anims.join(',')}">${e.html}</div>`;
  }).join('\n');
  // 브라우저 타일 등장도 움직임으로 기록
  if (els.some(e => e.browser)) { const b = els.find(e => e.browser); for (let j = 0; j < 6; j++) starts.push(+(b.delay + 0.6 + j * 0.45).toFixed(2)); }
  starts.sort((a, b) => a - b);

  const boxes = els.map(e => ({ x: Math.round(e.x), y: Math.round(e.y), w: Math.round(e.w), h: Math.round(e.h) }));
  const meta = {
    engine: 'rain-studio-render/1', style: styleKey, layout, duration, zoom, starts: starts.filter(s => s < duration),
    images: imgs, boxes, keyword: styleKey === 'mono' ? (spec.keyword || '') : '', keywordSize: 46, sceneNumberShown: false,
    title: spec.title || '', spec,
  };
  const camAnim = zoom === 'in' ? `zoomIn ${duration}s ease-in-out both` : zoom === 'out' ? `zoomOut ${duration}s ease-in-out both` : `pan ${duration}s ease-in-out both`;

  return `<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>${esc(spec.title || 'scene')}</title>
<script type="application/json" id="scene-meta">${JSON.stringify(meta).replace(/</g, '\\u003c')}</script>
<style>
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:100%;height:100%;overflow:hidden;background:${styleKey === 'iconic' ? '#090909' : '#000'}}
.wrap{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}
.stage{position:relative;width:${W}px;height:${H}px;background:${st.bg};overflow:hidden;transform-origin:center;flex:none;font-family:"Pretendard","Apple SD Gothic Neo","Malgun Gothic",sans-serif}
.cam{position:absolute;inset:0;animation:${camAnim}}
.el{position:absolute;transform:rotate(var(--rot))}
.card{width:100%;height:100%;border:2px solid;border-radius:${st.radius}px;padding:36px;box-shadow:${st.shadow};position:relative}
.center{display:flex;align-items:center;justify-content:center;padding:0}
.row{display:flex;align-items:center}
.dots{display:flex;gap:8px;margin-top:16px}.dots b{width:16px;height:16px;border-radius:4px;display:block}
.badge{position:absolute;right:30px;bottom:30px;width:84px;height:84px;border-radius:50%;display:flex;align-items:center;justify-content:center}
.arrow{position:relative;height:6px;border-radius:3px;transform-origin:left center}
.arrow i{position:absolute;right:-14px;top:-9px;border:12px solid transparent;border-left-width:16px}
.browser{width:100%;height:100%;border:2px solid;border-radius:20px;overflow:hidden;box-shadow:${st.shadow}}
.bar{height:62px;border-bottom:2px solid;display:flex;align-items:center;gap:12px;padding:0 24px}
.bar i{width:18px;height:18px;border-radius:50%;display:block}
.url{margin-left:30px;height:26px;width:520px;border-radius:13px}
.bbody{padding:50px 60px}
.kw{font-size:46px;font-weight:800;letter-spacing:-0.5px;display:flex;align-items:center;gap:6px;height:56px}
.type{display:inline-block;overflow:hidden;white-space:nowrap;animation:type 1.2s steps(14) .9s both}
.caret{width:4px;height:48px;display:block;animation:blink .8s step-end infinite}
.tiles{display:flex;gap:28px;margin-top:56px;flex-wrap:wrap}
.kb{width:100%;height:100%;animation:kb ${duration}s ease-in-out both}
@keyframes kb{from{transform:scale(1.02) translate(0,0)}to{transform:scale(1.14) translate(-2%,-1%)}}
.tile{width:220px;height:220px;border:2px solid;border-radius:18px;padding:26px;animation:rise .6s cubic-bezier(.2,.8,.2,1) both}
@keyframes pop{from{opacity:0;transform:rotate(var(--rot)) scale(.6)}to{opacity:1;transform:rotate(var(--rot)) scale(1)}}
@keyframes rise{from{opacity:0;transform:rotate(var(--rot)) translateY(50px)}to{opacity:1;transform:rotate(var(--rot)) translateY(0)}}
@keyframes drop{from{opacity:0;transform:rotate(calc(var(--rot) - 14deg)) translateY(-120px) scale(1.1)}to{opacity:1;transform:rotate(var(--rot)) translateY(0) scale(1)}}
@keyframes slideL{from{opacity:0;transform:translateX(-140px)}to{opacity:1;transform:none}}
@keyframes slideR{from{opacity:0;transform:translateX(140px)}to{opacity:1;transform:none}}
@keyframes draw{from{opacity:0;clip-path:inset(0 100% 0 0)}to{opacity:1;clip-path:inset(0 0 0 0)}}
@keyframes pulse{0%{filter:none}40%{filter:drop-shadow(0 0 24px ${st.accent})}100%{filter:none}}
@keyframes zoomIn{from{transform:scale(1)}to{transform:scale(1.09)}}
@keyframes zoomOut{from{transform:scale(1.12)}to{transform:scale(1)}}
@keyframes pan{from{transform:scale(1.08) translateX(-40px)}to{transform:scale(1.08) translateX(40px)}}
@keyframes type{from{max-width:0}to{max-width:1200px}}
@keyframes blink{50%{opacity:0}}
</style></head>
<body><div class="wrap"><div class="stage" id="stage"><div class="cam">
${body}
</div></div></div>
<script>
(function(){var s=document.getElementById('stage');function fit(){var k=Math.min(innerWidth/${W},innerHeight/${H});s.style.transform='scale('+k+')';}fit();addEventListener('resize',fit);
window.SCENE_DURATION=${duration};
if(location.hash==='#still'){var t=${duration}*1000*0.8;document.getAnimations().forEach(function(a){a.pause();a.currentTime=t;});}})();
</script></body></html>`;
}

module.exports = { renderScene, STYLES, ICON_NAMES, SAFE, W, H };
