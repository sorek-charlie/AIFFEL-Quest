// 오케스트레이터: 기획(장면 분할) → 생성(담당) → 검증(검증자, 재시도 상한) → 저장
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const db = require('./db');
const { renderScene, STYLES, ICON_NAMES } = require('./render');
const { verifyHtml } = require('./verify');
const imagedb = require('./imagedb');
const accounts = require('./accounts');
const deploy = require('./deploy');

const running = new Map(); // jobId -> child process
let busy = false;

// ---------- 유틸 ----------
function slug(s, n = 24) {
  return String(s || '').trim().replace(/[\\/:*?"<>|#%&{}$!'`@+=]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').slice(0, n).replace(/^-|-$/g, '') || '장면';
}
function tc(sec) { const m = Math.floor(sec / 60), s = Math.floor(sec % 60); return `${String(m).padStart(2, '0')}-${String(s).padStart(2, '0')}`; }
function splitParagraphs(script) {
  let parts = String(script || '').split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);
  if (parts.length <= 1) parts = String(script || '').split(/\n/).map(s => s.trim()).filter(Boolean);
  return parts;
}
function classifyTopic(text) {
  const t = String(text || '').toLowerCase();
  const rules = [['MCP', /mcp|커넥터|connector/], ['GIT', /\bgit\b|깃|github|커밋/], ['SUB_AGENT', /sub.?agent|서브\s?에이전트/], ['SKILLS', /skill|스킬/], ['토큰사용량', /토큰|token|사용량/]];
  const topics = db.load('topics');
  for (const [name, re] of rules) if (re.test(t) && topics.includes(name)) return name;
  for (const name of topics) if (name !== 'temp' && t.includes(name.toLowerCase())) return name;
  return 'temp';
}
function memoryRules() {
  const mem = db.load('memory');
  return mem.flatMap(m => (m.rules || []).map(r => `- ${r}`)).slice(-60).join('\n');
}
function log(job, msg) {
  const line = `[${new Date().toLocaleTimeString('ko-KR', { hour12: false })}] ${msg}`;
  job.logs.push(line);
  job.updatedAt = Date.now();
  db.save('jobs');
}

// ---------- 관찰: 단계별 시간 · 도구 호출 · 토큰/비용 (job.metrics) ----------
// 기록하지 못한 값은 0이 아니라 null(화면에는 '알 수 없음')로 둔다.
function M(job) { return job.metrics || (job.metrics = { steps: [], tools: [], llmCalls: 0, llmMs: 0, retries: 0, fallback: '', inputTokens: null, outputTokens: null, costUsd: null }); }
function toolRec(job, tool, ms, ok, note) { M(job).tools.push({ tool, ms: Math.round(ms), ok: !!ok, ...(note ? { note: String(note).slice(0, 160) } : {}) }); }
async function timed(job, tool, fn) {
  const t = Date.now();
  try { const r = await fn(); toolRec(job, tool, Date.now() - t, true); return r; }
  catch (e) { toolRec(job, tool, Date.now() - t, false, e.message); throw e; }
}
function step(job, name, t0) { M(job).steps.push({ name, ms: Date.now() - t0 }); }
function addUsage(job, u) {
  const m = M(job);
  for (const k of ['inputTokens', 'outputTokens', 'costUsd']) if (Number.isFinite(u[k])) m[k] = (m[k] || 0) + u[k];
}
const sec = ms => (ms / 1000).toFixed(1) + '초';
function summaryLine(job) {
  const m = M(job);
  const tok = !m.llmCalls ? '0 (모델 호출 없음)' : m.inputTokens == null ? '알 수 없음' : `입력 ${m.inputTokens.toLocaleString('en-US')} / 출력 ${(m.outputTokens || 0).toLocaleString('en-US')}`;
  const cost = !m.llmCalls ? '$0' : m.costUsd == null ? '알 수 없음' : `약 $${m.costUsd.toFixed(4)}`;
  return `요약: 총 ${sec(m.totalMs || 0)} · 모델 호출 ${m.llmCalls}회${m.llmCalls ? ` (${sec(m.llmMs)})` : ''} · 도구 호출 ${m.tools.length}회 · 검증 재시도 ${m.retries}회 · 토큰 ${tok} · 비용 ${cost}${m.fallback ? ' · 로컬 엔진으로 대체됨' : ''}`;
}
// claude -p --output-format json → 답 글 + 사용량. 형식이 다르면 받은 글을 그대로 쓰고 사용량은 '알 수 없음'으로 남긴다.
function readClaude(job, out) {
  try {
    const j = JSON.parse(out);
    const r = Array.isArray(j) ? [...j].reverse().find(x => x && x.type === 'result') : j;
    if (r && typeof r.result === 'string') {
      const u = r.usage || {};
      const inTok = [u.input_tokens, u.cache_creation_input_tokens, u.cache_read_input_tokens].filter(Number.isFinite);
      addUsage(job, { inputTokens: inTok.length ? inTok.reduce((a, b) => a + b, 0) : NaN, outputTokens: u.output_tokens, costUsd: r.total_cost_usd });
      return r.result;
    }
  } catch { /* JSON 아님 */ }
  return out;
}

// ---------- 로컬 엔진 (Claude 없이도 동작) ----------
const KW = [
  [/비교|차이|vs|전후|있음|없음|대신/, 'compare'], [/순서|단계|흐름|과정|다음|→|그래서|처리/, 'flow'],
  [/고르|선택|중에|많은|수십|수백|목록|리스트/, 'grid'], [/쌓|모으|누적|이미지|사진|그림/, 'stack'],
  [/화면|브라우저|대시보드|사이트|웹|앱|클릭|터미널/, 'browser'],
];
const ICONK = [[/메일|mail/, 'mail'], [/차트|매출|데이터|숫자|통계/, 'chart'], [/시간|매일|아침|예약/, 'clock'], [/서버|mcp|연결/, 'server'],
  [/사람|사용자|구독자|팀|직원/, 'user'], [/폴더|파일|저장/, 'folder'], [/터미널|명령|cli|코드/, 'terminal'], [/깃|git|오픈소스/, 'github'],
  [/설정|자동|규칙|스킬/, 'gear'], [/이미지|그림|사진|썸네일/, 'image'], [/검증|확인|검수|통과/, 'check'], [/클라우드|웹|인터넷/, 'cloud'],
  [/db|데이터베이스|기록|기억/, 'db'], [/빠르|속도|자동화/, 'bolt'], [/검색|찾|리서치/, 'search'], [/문서|보고서|원고|기획|ppt/, 'doc']];

function localSpec(par, i, prevLayouts, keyword) {
  const t = par.toLowerCase();
  let layout = (KW.find(([re]) => re.test(t)) || [])[1] || ['cards', 'flow', 'grid', 'stack', 'browser', 'compare'][i % 6];
  if (prevLayouts.slice(-2).every(l => l === layout) && prevLayouts.length >= 2) layout = layout === 'cards' ? 'flow' : 'cards';
  const icons = [...new Set(ICONK.filter(([re]) => re.test(t)).map(x => x[1]))];
  while (icons.length < 3) icons.push(ICON_NAMES[(i * 3 + icons.length) % ICON_NAMES.length]);
  const nums = par.match(/(\d+)\s*(개|가지|단계|곳)/);
  const count = nums ? Math.min(+nums[1], 10) : (layout === 'grid' ? 8 : layout === 'stack' ? 6 : layout === 'flow' ? 3 : 4);
  const words = par.replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(w => w.length >= 2);
  return { title: slug(words.slice(0, 5).join(' '), 20), layout, icons, count, highlight: Math.min(count - 1, 1 + (i % 2)), keyword: keyword || '', zoom: ['in', 'out', 'pan'][i % 3], note: '로컬 엔진 자동 연출' };
}

function localRevise(spec, request) {
  const s = { ...spec }; const r = request;
  if (/줌|확대|축소|zoom/.test(r)) s.zoom = s.zoom === 'in' ? 'out' : 'in';
  if (/많|늘려|추가/.test(r)) s.count = Math.min((s.count || 4) + 2, 10);
  if (/줄여|적게|단순|빼/.test(r)) s.count = Math.max((s.count || 4) - 2, 2);
  for (const [re, l] of KW) if (re.test(r)) { s.layout = l; break; }
  if (/강조|하이라이트/.test(r)) s.highlight = 0;
  s.note = `수정 요청 반영: ${r.slice(0, 40)}`;
  return s;
}

// 작업이 쓸 계정: 새 영상은 입력값, 수정·이미지 작업은 영상에 저장된 계정, 없으면 현재 계정
function jobAccount(job) {
  if (deploy.PUBLIC && deploy.cfg.account) return deploy.cfg.account; // 공개 모드: 정해 둔 계정만 쓴다
  if (job.input && job.input.account) return job.input.account;
  if (job.account) return job.account;
  const v = job.videoId && db.load('videos').find(x => x.id === job.videoId);
  return (v && v.account) || '';
}

// ---------- Claude Code 엔진 ----------
function runClaude(job, prompt) {
  const st = db.load('settings');
  return new Promise((resolve, reject) => {
    const args = ['-p', '--model', deploy.cfg.model || st.model || 'opus', '--output-format', 'json', ...deploy.claudeArgs()];
    let child;
    try { child = spawn(st.claudeCmd || 'claude', args, { cwd: db.ROOT, windowsHide: true, shell: process.platform === 'win32', env: accounts.envFor(jobAccount(job), 'claude') }); }
    catch (e) { return reject(e); }
    running.set(job.id, child);
    let out = '', err = '';
    const timer = setTimeout(() => { child.kill(); reject(new Error('Claude 응답 시간 초과(6분)')); }, 6 * 60 * 1000);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { err += d; });
    child.on('error', e => { clearTimeout(timer); running.delete(job.id); reject(e); });
    child.on('close', code => {
      clearTimeout(timer); running.delete(job.id);
      if (job.status === 'cancelled') return reject(new Error('취소됨'));
      if (code !== 0) { // --output-format json 이면 오류 내용(사용량 한도 등)이 stderr 가 아니라 stdout 의 result 에 온다
        let why = err.trim();
        if (!why) { try { const j = JSON.parse(out); const r = Array.isArray(j) ? [...j].reverse().find(x => x && x.type === 'result') : j; why = [r.api_error, r.result].filter(Boolean).join(' · '); } catch { why = out.trim(); } }
        return reject(new Error(`claude 종료 코드 ${code}: ${String(why).slice(0, 300)}`));
      }
      resolve(readClaude(job, out));
    });
    child.stdin.write(prompt);
    child.stdin.end();
  });
}
// ---------- Codex 엔진 (codex exec, 텍스트만) ----------
function runCodex(job, prompt, model) {
  const st = db.load('settings');
  const os = require('os');
  const outFile = path.join(os.tmpdir(), `sorex_codex_${job.id}_${Date.now()}.txt`);
  return new Promise((resolve, reject) => {
    const args = ['exec', '--skip-git-repo-check', '--ephemeral', '-s', 'read-only', '-o', process.platform === 'win32' ? `"${outFile}"` : outFile];
    const m = String(model || st.codexModel || '').replace(/[^a-zA-Z0-9.\-_:]/g, '');
    if (m) args.push('-m', m);
    args.push('-');
    let child;
    try { child = spawn(st.codexCmd || 'codex', args, { cwd: db.ROOT, windowsHide: true, shell: process.platform === 'win32', env: accounts.envFor(jobAccount(job), 'codex') }); }
    catch (e) { return reject(e); }
    running.set(job.id, child);
    let out = '', err = '';
    const timer = setTimeout(() => { child.kill(); reject(new Error('Codex 응답 시간 초과(6분)')); }, 6 * 60 * 1000);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { err += d; });
    child.on('error', e => { clearTimeout(timer); running.delete(job.id); reject(e); });
    child.on('close', code => {
      clearTimeout(timer); running.delete(job.id);
      if (job.status === 'cancelled') return reject(new Error('취소됨'));
      let last = '';
      try { last = fs.readFileSync(outFile, 'utf8'); fs.unlinkSync(outFile); } catch {}
      if (code !== 0 && !last) return reject(new Error(`codex 종료 코드 ${code}: ${(err || out).slice(-300)}`));
      resolve(last || out);
    });
    child.stdin.write('파일을 읽거나 명령을 실행하지 말고, 아래 지시에 대한 최종 답만 출력해라.\n\n' + prompt);
    child.stdin.end();
  });
}
const ENGINE_NAME = { claude: 'Claude Code', codex: 'Codex', local: '로컬 엔진' };
function runLLM(job, prompt, engine, model) {
  if (!deploy.takeCall()) return Promise.reject(new Error(`오늘 모델 호출 한도(${deploy.cfg.dailyLimit}회)를 넘었습니다`)); // 호출한 쪽이 로컬 엔진으로 넘긴다
  const m = M(job), t = Date.now(); m.llmCalls += 1;
  return timed(job, 'llm:' + engine, () => (engine === 'codex' ? runCodex(job, prompt, model) : runClaude(job, prompt))).finally(() => { m.llmMs += Date.now() - t; });
}

function extractJson(text) {
  const a = text.indexOf('['), b = text.lastIndexOf(']');
  const c = text.indexOf('{'), d = text.lastIndexOf('}');
  const tryParse = s => { try { return JSON.parse(s); } catch { return undefined; } };
  if (a >= 0 && b > a && (c < 0 || a < c)) { const v = tryParse(text.slice(a, b + 1)); if (v !== undefined) return v; }
  if (c >= 0 && d > c) { const v = tryParse(text.slice(c, d + 1)); if (v !== undefined) return v; }
  throw new Error('모델 응답에서 JSON을 찾지 못했습니다');
}
function skillText() {
  if (process.env.STUDIO_NO_SKILL) return ''; // 평가용: 스킬 없이 돌렸을 때와 비교한다 (tools/eval.js --no-skill)
  try { return fs.readFileSync(path.join(db.ROOT, '.claude/skills/motion-scene/SKILL.md'), 'utf8'); } catch { return ''; }
}
function claudeSpecsPrompt(paragraphs, input, styleKey) {
  return `너는 '소렉스튜디오' 모션 장면 작성 담당(scene-writer)이다. 도구를 쓰지 말고 JSON만 출력해라.

## 장면 명세 매뉴얼
${skillText()}

## 편집 기억 (반드시 지킬 규칙)
${memoryRules() || '- (아직 없음)'}

## 이번 작업
- 제목: ${input.title}
- 스타일: ${STYLES[styleKey].name} (${STYLES[styleKey].desc})
- 용도: ${input.purpose || '유튜브 B-roll 클립 세트'}
- 맥북 UI 표시 키워드: ${input.keyword || '(없음)'}
- 강조: ${(input.emphasis || []).join(', ') || '(없음)'}
- 모션그래픽 가이드: ${input.guide || '(없음)'}
- 추가 지시: ${input.extra || '(없음)'}

## 이미지 DB (말을 이미지로)
로컬 이미지 DB 폴더: ${Object.entries(imagedb.folders()).map(([k, n]) => `${k}(${n})`).join(', ') || '(비어 있음)'}
장면마다 다음 필드를 추가해라:
- "useImages": 사용자가 이미지 넣기를 켰다. 사물·장소·사람·상품·도구(메일, 캘린더, 서버, 노트북 등)가 하나라도 나오면 true, 순수한 추상 개념만 있을 때만 false
- "imageQuery": 이미지 DB 검색용 한국어 키워드 2~4개(공백 구분). 위 폴더 이름의 낱말을 쓰면 잘 찾는다
- "imagePrompt": DB에 맞는 이미지가 없을 때 Codex로 생성할 영어 이미지 설명(글자 없는 장면, 한 문장)
- 이미지를 크게 보여 줄 장면은 layout "photo"(사진 + 보조 카드)를 써도 된다

## 원고 문단 (${paragraphs.length}개, 문단 하나 = 장면 하나)
${paragraphs.map((p, i) => `[${i + 1}] ${p}`).join('\n')}

출력: 길이 ${paragraphs.length}인 JSON 배열. 각 원소는 매뉴얼의 장면 명세 객체. 다른 글은 쓰지 마라.`;
}

// ---------- 공통: 렌더 + 검증 + 재시도 ----------
async function produceScene(job, spec, opts, regenerate) {
  const max = db.load('settings').maxRetry ?? 2;
  let cur = spec, html, res;
  for (let attempt = 0; attempt <= max; attempt++) {
    let t0 = Date.now(); html = renderScene(cur, opts); toolRec(job, 'render', Date.now() - t0, true);
    t0 = Date.now(); res = verifyHtml(html); toolRec(job, 'verify', Date.now() - t0, res.pass, res.pass ? '' : res.fails.join(' / '));
    if (res.pass) { log(job, `  ✓ 검증 통과 (${attempt ? attempt + '회 재시도 후' : '1회'}) — ${cur.title}`); return { html, spec: cur, verdict: 'PASS', checks: res.checks }; }
    log(job, `  ✗ 검증 REDO ${attempt + 1}/${max + 1}: ${res.fails.join(' / ')}`);
    if (attempt < max) { M(job).retries += 1; cur = await regenerate(cur, res.fails); }
  }
  log(job, `  ⚠ 재시도 상한(${max}회) 도달 — 경고와 함께 저장`);
  return { html, spec: cur, verdict: 'WARN', checks: res.checks };
}
function autoFix(spec, fails) {
  const s = { ...spec };
  if (fails.some(f => f.includes('세이프'))) s.count = Math.max(2, (s.count || 4) - 2);
  if (fails.some(f => f.includes('줌'))) s.zoom = 'in';
  if (fails.some(f => f.includes('장면 번호'))) s.keyword = '';
  return s;
}

// ---------- 말을 이미지로: 이미지 DB 검색 → 없으면 Codex 생성 ----------
const IMG_LAYOUTS = { cards: 4, stack: 6, grid: 8, browser: 4, photo: 4, flow: 5, compare: 2 };
async function pickImages(job, spec, paragraph, input, used) {
  if (input.useImages === false) return [];
  const want = IMG_LAYOUTS[spec.layout];
  if (!want) return [];
  // 모델이 true로 고른 장면은 느슨하게(점수 ≥3), 아니면(false·로컬 엔진) 확실히 맞는 것만(점수 ≥5) 넣는다.
  // 사용자가 '이미지 넣기'를 켰으므로 모델이 false라도 DB에 딱 맞는 사진이 있으면 쓴다.
  const local = spec.useImages !== true;
  const q = [spec.imageQuery, spec.keyword, paragraph].filter(Boolean).join(' ');
  let found = imagedb.search(q, { n: want, exclude: used });
  found = found.filter(x => x.score >= (local ? 5 : 3));
  toolRec(job, 'image-search', 0, true, `${found.length}장`);
  if (found.length < Math.min(2, want) && input.codex && !deploy.PUBLIC && spec.useImages !== false) {
    const prompt = spec.imagePrompt || `clean illustration for: ${spec.imageQuery || paragraph.slice(0, 120)}`;
    log(job, `  이미지 DB에 맞는 것이 부족 → Codex로 생성 중… (약 1분)`);
    try {
      const g = await timed(job, 'codex-image', () => imagedb.generateWithCodex({ prompt, tags: imagedb.tokens(spec.imageQuery || ''), onLog: m => log(job, '  ' + m), register: ch => running.set(job.id, ch), env: accounts.envFor(jobAccount(job), 'codex') }));
      found = [g, ...found];
    } catch (e) { log(job, `  Codex 생성 실패: ${e.message}`); }
  }
  found.forEach(x => used.add(x.id));
  if (found.length) log(job, `  이미지 ${found.length}장: ${found.map(x => x.folder).filter((f, k, a) => a.indexOf(f) === k).join(', ')}`);
  return found;
}

// ---------- 작업: Codex 이미지 생성 (이미지 DB 화면) ----------
async function runImage(job) {
  log(job, `Codex 이미지 생성: ${job.prompt}`);
  const g = await timed(job, 'codex-image', () => imagedb.generateWithCodex({ prompt: job.prompt, tags: imagedb.tokens(job.tags || ''), folder: job.folder || imagedb.CODEX_FOLDER, onLog: m => log(job, m), register: ch => running.set(job.id, ch), env: accounts.envFor(jobAccount(job), 'codex') }));
  job.result = g;
}

// ---------- 작업: 새 영상 ----------
async function runCreate(job) {
  const st = db.load('settings');
  const videos = db.load('videos');
  const v = videos.find(x => x.id === job.videoId);
  const input = job.input;
  const cps = Number(st.charsPerSec) || 6.5;
  const paragraphs = splitParagraphs(input.script);
  if (!paragraphs.length) throw new Error('원고가 비어 있습니다');
  log(job, `기획: 원고 ${input.script.length}자 → 장면 ${paragraphs.length}개 (${cps}자/초 기준)`);
  let t0 = Date.now();

  // 1) 생성 담당: 장면 명세
  let specs = null;
  const engine = deploy.engine(input.engine || st.engine);
  if (engine === 'claude' || engine === 'codex') {
    const mdl = engine === 'codex' ? (input.model || st.codexModel || 'codex 기본 모델') : (input.model || st.model);
    log(job, `생성: ${ENGINE_NAME[engine]} (${mdl}) 호출 중… (scene-writer)`);
    try {
      const out = await runLLM(job, claudeSpecsPrompt(paragraphs, input, job.style), engine, engine === 'codex' ? input.model : null);
      specs = extractJson(out);
      if (!Array.isArray(specs)) specs = specs.scenes || [specs];
      log(job, `생성: 명세 ${specs.length}개 수신`);
    } catch (e) {
      if (job.status === 'cancelled') throw e;
      log(job, `${ENGINE_NAME[engine]} 호출 실패 → 로컬 엔진으로 전환: ${e.message}`);
      M(job).fallback = String(e.message).slice(0, 160);
    }
  }
  const prev = [];
  specs = paragraphs.map((p, i) => {
    const s = (specs && specs[i]) || localSpec(p, i, prev, input.keyword);
    prev.push(s.layout);
    return s;
  });
  if (engine === 'local') log(job, '생성: 로컬 엔진 (규칙 기반 연출)');
  step(job, '생성', t0); t0 = Date.now();

  // 2) 렌더 + 검증
  const dir = path.join(db.PROJECTS, v.folder);
  fs.mkdirSync(path.join(dir, 'scenes'), { recursive: true });
  fs.mkdirSync(path.join(dir, 'versions'), { recursive: true });
  fs.writeFileSync(path.join(dir, '원고.txt'), input.script, 'utf8');
  let t = 0;
  const used = new Set(), credits = [];
  const startOffset = Number(input.startSec) || 0;
  v.clips = [];
  for (let i = 0; i < specs.length; i++) {
    if (job.status === 'cancelled') throw new Error('취소됨');
    const chars = paragraphs[i].replace(/\s/g, '').length;
    const speak = chars / cps;
    let dur = input.sceneLen && input.sceneLen !== 'auto' ? Number(input.sceneLen) : Math.min(12, Math.max(3.5, +(speak * 0.6).toFixed(1)));
    log(job, `장면 ${i + 1}/${specs.length}: ${specs[i].layout} · ${dur}초`);
    const pics = await pickImages(job, specs[i], paragraphs[i], input, used);
    const r = await produceScene(job, specs[i], { style: job.style, duration: dur, images: pics.map(x => x.url) }, async (cur, fails) => autoFix(cur, fails));
    const at = startOffset + t;
    const name = `${String(i + 1).padStart(2, '0')}_${tc(at)}_${slug(r.spec.title, 20)}`;
    fs.writeFileSync(path.join(dir, 'scenes', name + '.html'), r.html, 'utf8');
    credits.push(...pics.map(x => `${name}: ${imagedb.credit(x)}`));
    v.clips.push({ images: pics.map(x => ({ id: x.id, url: x.url, kind: x.kind, license: x.license, creator: x.creator, landingUrl: x.landingUrl, title: x.title })), id: name, file: `scenes/${name}.html`, title: r.spec.title, at: +at.toFixed(1), duration: dur, size: Buffer.byteLength(r.html), spec: r.spec, verdict: r.verdict, checks: r.checks, status: 'review', memo: '', version: 1, paragraph: paragraphs[i] });
    t += speak;
  }
  step(job, '렌더·검증', t0); t0 = Date.now();
  v.engineUsed = M(job).fallback ? 'local' : engine; // 실제로 장면을 만든 엔진
  v.fallback = M(job).fallback ? `${ENGINE_NAME[engine]} 실패 → 로컬 엔진` : '';
  if (credits.length) fs.writeFileSync(path.join(dir, 'credits.txt'), '# 사용한 이미지 출처 · 라이선스 (CC BY는 영상 설명란에 표기)\n' + credits.join('\n') + '\n', 'utf8');
  v.totalSec = +(startOffset + t).toFixed(1);
  v.duration = +v.clips.reduce((a, c) => a + c.duration, 0).toFixed(1);
  v.status = 'done';
  v.updatedAt = Date.now();
  fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify(v, null, 2), 'utf8');
  db.save('videos');
  step(job, '저장', t0);
  log(job, `저장 완료: projects/${v.folder} (클립 ${v.clips.length}개)`);
}

// ---------- 작업: 클립 수정 요청 ----------
async function runRevise(job) {
  const st = db.load('settings');
  const v = db.load('videos').find(x => x.id === job.videoId);
  const clip = v.clips.find(c => c.id === job.clipId);
  const dir = path.join(db.PROJECTS, v.folder);
  const mem = db.load('memory');
  const entry = mem.find(m => m.id === job.memoryId);
  entry.status = 'in-progress'; db.save('memory');

  // 이전 버전 보관 (코드 되돌리기용)
  fs.mkdirSync(path.join(dir, 'versions'), { recursive: true });
  const verFile = `versions/${clip.id}_v${clip.version}.html`;
  fs.copyFileSync(path.join(dir, clip.file), path.join(dir, verFile));
  clip.history = clip.history || [];
  if (!(clip.history.length && clip.history[clip.history.length - 1].version === clip.version)) clip.history.push({ version: clip.version, file: verFile, spec: clip.spec, at: Date.now() }); // 재개 때 중복 방지
  log(job, `이전 버전 보관: ${verFile}`);

  let spec = null, rule = job.request;
  const reng = deploy.engine(['claude', 'codex'].includes(v.engine) ? v.engine : st.engine);
  if (reng === 'claude' || reng === 'codex') {
    log(job, `${ENGINE_NAME[reng]}에 수정 요청 전달… (${reng === 'codex' ? (st.codexModel || 'codex 기본 모델') : st.model})`);
    const prompt = `너는 '소렉스튜디오' 장면 작성 담당이다. 도구를 쓰지 말고 JSON만 출력해라.
## 매뉴얼
${skillText()}
## 편집 기억
${memoryRules() || '- (없음)'}
## 현재 장면 명세
${JSON.stringify(clip.spec)}
## 원고 문단
${clip.paragraph || ''}
## 사용자 수정 요청
${job.request}

출력: {"spec": 수정된 장면 명세, "rule": "다음 영상에도 적용할 일반 규칙 한 문장(~한다/~하지 않는다)"}`;
    try {
      const o = extractJson(await runLLM(job, prompt, reng));
      spec = o.spec || o; if (o.rule) rule = o.rule;
      log(job, `수정 명세 수신. 학습 규칙: ${rule}`);
    } catch (e) {
      if (job.status === 'cancelled') throw e;
      log(job, `${ENGINE_NAME[reng]} 실패 → 로컬 수정 규칙 적용: ${e.message}`);
      M(job).fallback = String(e.message).slice(0, 160);
    }
  }
  if (!spec) spec = localRevise(clip.spec, job.request);
  let imgs = (clip.images || []).map(x => x.url);
  if (/이미지|사진|그림/.test(job.request) || (!imgs.length && IMG_LAYOUTS[spec.layout])) {
    const pics = await pickImages(job, spec, clip.paragraph || '', { codex: /생성|새로|codex|코덱스/i.test(job.request) }, new Set((clip.images || []).map(x => x.id)));
    if (pics.length) { clip.images = pics.map(x => ({ id: x.id, url: x.url, kind: x.kind, license: x.license, creator: x.creator, landingUrl: x.landingUrl, title: x.title })); imgs = pics.map(x => x.url); }
  }
  const r = await produceScene(job, spec, { style: v.style, duration: clip.duration, images: imgs }, async (cur, fails) => autoFix(cur, fails));
  fs.writeFileSync(path.join(dir, clip.file), r.html, 'utf8');
  clip.spec = r.spec; clip.verdict = r.verdict; clip.checks = r.checks; clip.version += 1; clip.size = Buffer.byteLength(r.html); clip.status = 'review';
  v.updatedAt = Date.now();
  db.save('videos');
  fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify(v, null, 2), 'utf8');
  entry.rules = [rule];
  entry.status = 'complete';
  entry.version = clip.version;
  entry.result = `${clip.id} v${clip.version} 렌더 · 검증 ${r.verdict}`;
  db.save('memory');
  log(job, `완료: ${clip.id} → v${clip.version}`);
}

// ---------- 큐 ----------
async function tick() {
  if (busy) return;
  const jobs = db.load('jobs');
  const job = jobs.find(j => j.status === 'queued');
  if (!job) return;
  busy = true;
  job.status = 'running'; job.startedAt = Date.now(); db.save('jobs');
  try {
    if (job.type === 'create') await runCreate(job);
    else if (job.type === 'revise') await runRevise(job);
    else if (job.type === 'image') await runImage(job);
    else if (job.type === 'art') await timed(job, 'artify', () => require('./art').runJob(job, { log: m => log(job, m), register: ch => running.set(job.id, ch) }));
    job.status = 'done';
  } catch (e) {
    if (job.status !== 'cancelled') job.status = 'failed';
    log(job, `중단: ${e.message}`);
    const v = db.load('videos').find(x => x.id === job.videoId);
    if (v && job.type === 'create') { v.status = job.status === 'cancelled' ? 'cancelled' : 'failed'; db.save('videos'); }
    if (job.memoryId) { const m = db.load('memory').find(x => x.id === job.memoryId); if (m) { m.status = 'incomplete'; db.save('memory'); } }
  }
  M(job).totalMs = Date.now() - job.startedAt;
  log(job, summaryLine(job));
  job.finishedAt = Date.now(); db.save('jobs');
  busy = false;
  setImmediate(tick);
}
setInterval(tick, 1000);

// 중단 후 재개: 서버가 꺼질 때 '실행 중'이던 작업을 다시 대기열에 넣는다 (server.js 가 시작할 때 한 번 부른다).
// 비용이 드는 Codex 이미지 작업은 자동으로 다시 돌리지 않는다. 같은 작업은 2번까지만 재개한다.
function recover() {
  const jobs = db.load('jobs');
  let n = 0;
  for (const job of jobs) {
    if (job.status !== 'running') continue;
    job.resumes = (job.resumes || 0) + 1; n += 1;
    const stamp = `[${new Date().toLocaleTimeString('ko-KR', { hour12: false })}] `;
    if (job.type === 'image' || job.resumes > 2) {
      job.status = 'failed'; job.finishedAt = Date.now();
      job.logs.push(stamp + (job.type === 'image' ? '서버가 꺼져 중단됐습니다. 비용이 드는 작업이라 자동으로 다시 실행하지 않습니다. 다시 요청해 주세요.' : '재개 상한(2회)을 넘어 실패로 처리했습니다.'));
    } else {
      job.status = 'queued'; delete job.metrics;
      job.logs.push(stamp + `서버가 꺼져 중단됐던 작업입니다. 처음부터 다시 실행합니다 (재개 ${job.resumes}/2)`);
    }
  }
  if (n) { db.save('jobs'); setImmediate(tick); }
  return n;
}

function enqueue(job) {
  const jobs = db.load('jobs');
  job.id = job.id || db.uid('job_');
  job.status = 'queued'; job.logs = []; job.createdAt = Date.now();
  jobs.unshift(job);
  db.save('jobs');
  setImmediate(tick);
  return job;
}
function cancel(jobId) {
  const job = db.load('jobs').find(j => j.id === jobId);
  if (!job || !['queued', 'running'].includes(job.status)) return false;
  job.status = 'cancelled'; job.logs.push('사용자가 취소했습니다'); db.save('jobs');
  const ch = running.get(jobId); if (ch) ch.kill();
  return true;
}

module.exports = { enqueue, cancel, recover, classifyTopic, splitParagraphs, slug, localSpec, tc };
