// public/구성도_완성.html → A4 가로 PDF 한 파일 (제목·목차 1쪽 + 장마다 새 쪽)
// 실행: node tools/build_diagram_pdf.js [--copy-to <폴더>]   (Chrome 또는 Edge 필요, Node 22+ 의 내장 WebSocket 사용)
// 출력: docs/소렉스튜디오_완성구성도.pdf + docs/소렉스튜디오_완성구성도.html (--copy-to 를 주면 그 폴더에도 같은 두 파일을 저장)
const fs = require('fs');
const path = require('path');
const os = require('os');
const { spawn } = require('child_process');

const ROOT = path.join(__dirname, '..');
const SRC = path.join(ROOT, 'public', '구성도_완성.html');
const OUT = path.join(ROOT, 'docs');
const OUT_FILE = path.join(OUT, '소렉스튜디오_완성구성도.pdf');
const OUT_HTML = path.join(OUT, '소렉스튜디오_완성구성도.html');
const ci = process.argv.indexOf('--copy-to');
const COPY_TO = ci > 0 && process.argv[ci + 1] ? path.resolve(process.argv[ci + 1]) : null;
const TMP = fs.mkdtempSync(path.join(os.tmpdir(), 'sorex_pdf_'));
const TITLE = '소렉스튜디오 — 완성 구성도';
// 장마다 CSS zoom으로 A4 가로 한 쪽에 맞춘다 (인쇄 폭 약 1036px ÷ zoom = 레이아웃 폭)
const COVER_ZOOM = 0.8;

const CHAPTERS = [
  { id: 't0', zoom: 0.68, no: '0', file: '00_핵심용어구분', name: '핵심 용어 구분', desc: '정의를 나누는 이유 · 누가 누구를 부르나 · 용어표 · 물리적 실체 4분류 (실제로 있음 / 파일만 / 개념 / 없음)' },
  { id: 's1', zoom: 0.7, no: '1', file: '01_하네스·에이전트구조', name: '하네스 · 에이전트 구조', desc: '계획 → 도구 호출 → 관찰 → 다음 행동 루프, 대체 경로, trace, 사람 개입 지점 H1~H4, 에이전트 5부품' },
  { id: 's2', zoom: 0.635, no: '2', file: '02_풀스택구조', name: '풀스택 구조', desc: '프런트엔드 · 백엔드 · 에이전트 계층 · 데이터 · 외부의 5계층과 요청 하나의 흐름' },
  { id: 's3', zoom: 0.68, no: '3', file: '03_사진→그림', name: '사진 → 그림 (photo-art)', desc: '웹 · MCP · 명령줄 세 입구 → art.js → artify.py 엔진 → 검증 5종 → art/ · 이미지 DB (12-15 추가)' },
  { id: 'm1', zoom: 0.92, no: '4', file: '03_매트릭스A_하네스5축×단계', name: '매트릭스 A — 하네스 5축 × 파이프라인 단계', desc: '권한 · 도구 · 검증 · 상태 · 관측 · 사람 개입을 7단계마다 무엇으로 지키는지' },
  { id: 'm2', zoom: 0.92, no: '5', file: '04_매트릭스B_풀스택계층×관심사', name: '매트릭스 B — 풀스택 계층 × 관심사', desc: '계층마다 기술 · 책임 · 관찰 가능성 · 보안/권한 · 실패 처리' },
  { id: 'm3', zoom: 0.86, no: '6', file: '05_매트릭스C_평가항목×근거', name: '매트릭스 C — 평가 항목 × 구현 근거', desc: 'Main Quest 5 평가표 항목마다 근거 파일·화면과 현재 상태' },
  { id: 'm4', zoom: 0.84, no: '7', file: '06_매트릭스D_도구계약', name: '매트릭스 D — 도구 입력 · 출력 · 권한 · 실패 처리', desc: '도구 10개의 호출 시점 · 입출력 스키마 · 권한 · 실패 시 처리 · 기록 항목' },
];

// ---------- 원본 HTML 분해 ----------
const src = fs.readFileSync(SRC, 'utf8');
const style = src.match(/<style>([\s\S]*?)<\/style>/)[1]
  .replace(/@media \(max-width:1100px\)\{[\s\S]*?\}\}\s*/, '') // 인쇄 폭(약 1300px)에서 1단으로 무너지지 않게
  .replace(/@media print\{[\s\S]*?\}\}\s*/, '');
const legend = src.match(/<div class="legend">[\s\S]*?<\/div>/)[0];
const hlLegend = src.match(/<div class="legend hlleg">[\s\S]*?<\/div>/)[0];
const hlScript = src.match(/<script id="hl">[\s\S]*?<\/script>/)[0];
const parts = src.split(/<!-- =+ [^>]*? =+ -->/);
const sections = {};
for (const p of parts.slice(1)) {
  const m = p.match(/<div class="sheet" id="(\w+)">/);
  if (m) sections[m[1]] = p.replace(/<\/body>[\s\S]*$/, '').trim();
}
for (const c of CHAPTERS) if (!sections[c.id]) throw new Error('원본에서 장을 찾지 못함: ' + c.id);

const PRINT_CSS = `
@page{size:A4 landscape}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{background:#fff;padding:0}
.sheet{max-width:none;margin:0;padding:0;border-radius:0;box-shadow:none;break-before:page}
.sheet.first{break-before:auto}
nav.toc{display:none}
.box,.flow,.loopbar,.under,.hitl,.two,.reqflow,.note,.stack .cells,.stack .tier,tr{break-inside:avoid}
h2{break-after:avoid}.sub{break-after:avoid}
.pgbreak{break-before:page}
thead{display:table-header-group}
.mx thead th{position:static}
/* 표지 · 목차 */
.cover{display:grid;grid-template-columns:1fr 1.25fr;gap:44px;height:880px;align-items:stretch}
.cover .left{background:#111;color:#fff;border-radius:22px;padding:48px 44px;display:flex;flex-direction:column}
.cover .kicker{font-size:15px;color:#bbb;letter-spacing:.5px}
.cover h1{font-size:46px;line-height:1.2;letter-spacing:-1px;margin:18px 0 16px}
.cover .lead{font-size:16px;color:#ddd;line-height:1.7}
.cover .meta{margin-top:auto;font-size:14px;color:#aaa;line-height:1.8}
.cover .meta b{color:#fff}
.cover .right{display:flex;flex-direction:column;padding-top:6px}
.cover .right h2{font-size:26px;margin-bottom:14px}
.toclist{list-style:none;border-top:2px solid #111}
.toclist li{display:grid;grid-template-columns:44px 1fr 60px;gap:12px;align-items:center;padding:9px 4px;border-bottom:1px solid #e2e2e2}
.toclist .n{font-size:24px;font-weight:800}
.toclist .t{font-size:16px;font-weight:700}
.toclist .d{font-size:13px;color:#666;margin-top:2px}
.toclist .pg{text-align:right;font-size:15px;color:#444;font-variant-numeric:tabular-nums}
.cover .legend{margin-top:18px}
.cover .marks{margin-top:14px;font-size:13px;color:#555;line-height:1.7}
.chap-head{font-size:12px;color:#999;margin-bottom:6px;letter-spacing:.3px}
.cover .phy{font-size:10px}
`;

function doc(body) {
  return `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>${TITLE}</title><style>${style}${PRINT_CSS}</style></head><body>${body}${hlScript}</body></html>`;
}
function chapterHtml(c, first) {
  return sections[c.id]
    .replace(`<div class="sheet" id="${c.id}">`, `<div class="sheet${first ? ' first' : ''}" id="${c.id}" style="zoom:${c.zoom}"><div class="chap-head">${c.no}장 · ${c.name}</div>`);
}
function coverHtml(pages) {
  const today = new Date();
  const d = `${today.getFullYear()}. ${today.getMonth() + 1}. ${today.getDate()}.`;
  return `<div class="sheet first" style="zoom:${COVER_ZOOM}"><div class="cover">
  <div class="left">
    <div class="kicker">Main Quest 5 · 에이전틱 워크플로 서비스</div>
    <h1>소렉스튜디오<br>완성 구성도</h1>
    <div class="lead">원고를 붙여 넣으면 장면 기획 → 생성 → 렌더 → 검증 → 저장까지 끝내 주는 유튜브 B-roll 모션 에이전트.<br><br>
    용어 구분 1장 · 구성도 3장 · 매트릭스 4장. 형광색으로 에이전트 · 하네스 · 스킬 · MCP · API · hook · 루프를 구분했습니다.<br><br>
    <span class="added">12-15 추가</span> 사진 → 그림 · MCP 서버는 구현을 마친 부분, <span class="new">NEW</span>는 개선 1~5를 적용하면 생기는 <b style="color:#fff">목표 상태</b>입니다.</div>
    <div class="meta"><b>원본</b> public/구성도_완성.html<br><b>코드</b> server.js · agent/* · public/app.js<br><b>작성일</b> ${d}</div>
  </div>
  <div class="right">
    <h2>목차</h2>
    <ol class="toclist">
      ${CHAPTERS.map(c => `<li><span class="n">${c.no}</span><div><div class="t">${c.name}</div><div class="d">${c.desc}</div></div><span class="pg">${pages ? pages[c.id] + '쪽' : ''}</span></li>`).join('')}
    </ol>
    ${hlLegend}
    ${legend}
    <div class="marks"><span class="added">12-15 추가</span> 구현 완료 · <span class="new">NEW</span> 개선 1~5를 적용해야 생기는 부분 · 표시 없음 = 원래 코드에 있음 · <span class="tbd">결정 필요</span> 배포처럼 방식이 아직 정해지지 않은 부분</div>
  </div>
</div></div>`;
}

// ---------- Chrome (DevTools 프로토콜) ----------
function findBrowser() {
  const c = [
    process.env.CHROME_PATH,
    'C:/Program Files/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
    'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/usr/bin/google-chrome', '/usr/bin/chromium',
  ].filter(Boolean);
  const f = c.find(p => fs.existsSync(p));
  if (!f) throw new Error('Chrome/Edge를 찾지 못했습니다. CHROME_PATH 환경변수로 지정하세요.');
  return f;
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function startBrowser() {
  const port = 9300 + Math.floor(Math.random() * 500);
  const child = spawn(findBrowser(), ['--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check', `--remote-debugging-port=${port}`, `--user-data-dir=${path.join(TMP, 'profile')}`, 'about:blank'], { stdio: 'ignore' });
  for (let i = 0; i < 50; i++) {
    try { await (await fetch(`http://127.0.0.1:${port}/json/version`)).json(); break; } catch { await sleep(200); }
  }
  const t = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json();
  const ws = new WebSocket(t.webSocketDebuggerUrl);
  await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
  let id = 0; const wait = new Map(), events = [];
  ws.onmessage = e => {
    const m = JSON.parse(e.data);
    if (m.id && wait.has(m.id)) { const w = wait.get(m.id); wait.delete(m.id); m.error ? w.rej(new Error(m.error.message)) : w.res(m.result); }
    else if (m.method) events.push(m.method);
  };
  const send = (method, params = {}) => new Promise((res, rej) => { const i = ++id; wait.set(i, { res, rej }); ws.send(JSON.stringify({ id: i, method, params })); });
  await send('Page.enable');
  return {
    async pdf(html, footerLabel) {
      const file = path.join(TMP, `p${Date.now()}${Math.random().toString(36).slice(2, 6)}.html`);
      fs.writeFileSync(file, html, 'utf8');
      events.length = 0;
      await send('Page.navigate', { url: 'file:///' + file.replace(/\\/g, '/') });
      for (let i = 0; i < 100 && !events.includes('Page.loadEventFired'); i++) await sleep(100);
      await sleep(300);
      const foot = `<div style="font-family:'Malgun Gothic',sans-serif;font-size:8px;color:#999;width:100%;padding:0 12mm;display:flex;justify-content:space-between"><span>${TITLE} · ${footerLabel}</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>`;
      const r = await send('Page.printToPDF', {
        landscape: true, paperWidth: 11.69, paperHeight: 8.27, printBackground: true, scale: 1,
        marginTop: 0.4, marginBottom: 0.45, marginLeft: 0.45, marginRight: 0.45,
        displayHeaderFooter: true, headerTemplate: '<span></span>', footerTemplate: foot,
      });
      return Buffer.from(r.data, 'base64');
    },
    close() { try { ws.close(); } catch {} child.kill(); },
  };
}
function pageCount(buf) { return (buf.toString('latin1').match(/\/Type\s*\/Page(?![s\w])/g) || []).length; }

// ---------- 실행 ----------
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const b = await startBrowser();
  try {
    // 1) 장마다 따로 렌더해 쪽수만 센다 (파일로 저장하지 않음)
    const counts = {};
    for (const c of CHAPTERS) {
      counts[c.id] = pageCount(await b.pdf(doc(chapterHtml(c, true)), c.name));
      console.log(`  ${c.no}장 ${c.name}: ${counts[c.id]}쪽`);
    }
    // 2) 목차 쪽 번호 (표지·목차 = 1쪽)
    const pages = {}; let p = 2;
    for (const c of CHAPTERS) { pages[c.id] = p; p += counts[c.id]; }
    // 3) 한 파일로 출력
    const all = await b.pdf(doc(coverHtml(pages) + CHAPTERS.map(c => chapterHtml(c, false)).join('\n')), '전체');
    fs.writeFileSync(OUT_FILE, all);
    fs.writeFileSync(OUT_HTML, src, 'utf8'); // 브라우저로 여는 원본 (외부 파일 없이 혼자 열림)
    const n = pageCount(all);
    console.log(`  ${path.basename(OUT_FILE)}  ${n}쪽 (목차 기준 ${p - 1}쪽)${n !== p - 1 ? '  ⚠ 쪽수가 목차와 다름' : ''}`);
  } finally {
    b.close();
    await sleep(500);
    try { fs.rmSync(TMP, { recursive: true, force: true }); } catch {}
  }
  console.log('출력: ' + OUT_FILE);
  console.log('출력: ' + OUT_HTML);
  if (COPY_TO) {
    fs.mkdirSync(COPY_TO, { recursive: true });
    for (const f of [OUT_FILE, OUT_HTML]) { const d = path.join(COPY_TO, path.basename(f)); fs.copyFileSync(f, d); console.log('복사: ' + d); }
  }
})().catch(e => { console.error(e); process.exit(1); });
