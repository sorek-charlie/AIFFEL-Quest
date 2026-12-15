// 실행 모드 — 같은 코드를 네 가지로 돌린다. (STUDIO_MODE 환경변수 또는 node server.js --mode <모드>)
//   local  (기본) 이 컴퓨터 안에서만. 모든 기능.
//   tunnel (가)   이 PC를 터널(cloudflared 등)로 공개. 접속 암호 필수. Claude·Codex 로그인 사용.
//   api    (나)   서버에 올림. 접속 암호 + ANTHROPIC_API_KEY 필수. Claude만.
//   demo   (다)   서버에 올림. 모델 호출 없음(로컬 엔진 + 사진 → 그림). 암호는 선택.
// 공개 모드(tunnel · api · demo)에서는 하네스가 다음을 코드로 막는다:
//   설정 변경(명령 경로) · 계정 화면 · 폴더 열기 · Codex 이미지 생성 · 삭제 · 하루 모델 호출 한도 초과
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = path.join(__dirname, '..');

// .env 읽기 (의존성 없음). 이미 있는 환경변수는 덮어쓰지 않는다. .env 는 .gitignore 에 있다.
try {
  for (const line of fs.readFileSync(path.join(ROOT, '.env'), 'utf8').split(/\r?\n/)) {
    const m = line.match(/^\s*([A-Z0-9_]+)\s*=\s*(.*?)\s*$/);
    if (m && !line.trim().startsWith('#') && process.env[m[1]] === undefined) process.env[m[1]] = m[2].replace(/^(['"])(.*)\1$/, '$2');
  }
} catch { /* .env 없음 */ }

const argMode = (() => { const i = process.argv.indexOf('--mode'); return i > 0 ? process.argv[i + 1] : ''; })();
const MODE = ['tunnel', 'api', 'demo'].includes(String(argMode || process.env.STUDIO_MODE || '').toLowerCase()) ? String(argMode || process.env.STUDIO_MODE).toLowerCase() : 'local';
const PUBLIC = MODE !== 'local';
const num = (v, d) => (Number.isFinite(Number(v)) && String(v || '').trim() !== '' ? Number(v) : d);

const cfg = {
  password: process.env.STUDIO_PASSWORD || '',
  account: process.env.STUDIO_ACCOUNT || '',          // 공개 모드에서 모든 작업이 쓸 엔진 계정 (이메일 또는 acc_ id)
  model: process.env.STUDIO_MODEL || (MODE === 'api' ? 'sonnet' : ''),
  dailyLimit: num(process.env.STUDIO_DAILY_LIMIT, 30), // 하루 모델 호출 상한 (공개 모드)
  maxScript: num(process.env.STUDIO_MAX_SCRIPT, 4000), // 원고 글자 수 상한
  maxStyles: num(process.env.STUDIO_MAX_STYLES, 2),
  maxQueue: num(process.env.STUDIO_MAX_QUEUE, 5),
  maxUpload: num(process.env.STUDIO_MAX_UPLOAD_MB, 8) * 1.4e6, // base64 로 늘어난 크기
  host: process.env.HOST || (MODE === 'api' || MODE === 'demo' ? '0.0.0.0' : ''),
};
const ENGINES = { local: ['claude', 'codex', 'local'], tunnel: ['claude', 'codex', 'local'], api: ['claude', 'local'], demo: ['local'] }[MODE];
const LABEL = { local: '유튜브영상 · 로컬', tunnel: '공개 · 이 PC 터널', api: '공개 · Claude API', demo: '공개 데모 · 로컬 엔진' }[MODE];

// 시작 전 점검: 위험한 조합이면 서버를 띄우지 않는다.
function startupCheck() {
  const errs = [], warns = [];
  if ((MODE === 'tunnel' || MODE === 'api') && cfg.password.length < 8) errs.push(`${MODE} 모드는 접속 암호가 필요합니다. .env 에 STUDIO_PASSWORD=8자 이상 을 적어 주세요.`);
  if (MODE === 'demo' && cfg.password && cfg.password.length < 8) errs.push('STUDIO_PASSWORD 는 8자 이상이어야 합니다.');
  if (MODE === 'api' && !process.env.ANTHROPIC_API_KEY) warns.push('ANTHROPIC_API_KEY 가 없습니다. Claude 호출은 실패하고 로컬 엔진으로 넘어갑니다.');
  if (MODE === 'tunnel' && !cfg.account) warns.push('STUDIO_ACCOUNT 가 없습니다. 설정 화면의 기본 계정으로 실행합니다.');
  return { errs, warns };
}

// ---------- 요청 제한 ----------
function engine(e) { return ENGINES.includes(e) ? e : (e === 'codex' && ENGINES.includes('claude') ? 'claude' : 'local'); }
function guard(seg, m) {
  if (!PUBLIC) return '';
  const no = '공개 모드에서는 쓸 수 없는 기능입니다.';
  if (seg[0] === 'accounts') return no;
  if (seg[0] === 'settings' && m !== 'GET') return no;
  if (seg[0] === 'topics' && m !== 'GET') return no;
  if (seg[0] === 'videos' && (seg[2] === 'open' || seg[4] === 'open')) return no;
  if (seg[0] === 'art' && (seg[2] === 'open' || seg[2] === 'imagedb')) return no;
  if (seg[0] === 'images' && (seg[1] === 'generate' || m === 'DELETE')) return no;
  if (m === 'DELETE' && seg[0] !== 'art') return no;
  return '';
}
function normalize(input, queued) {
  if (!PUBLIC) return input;
  if (queued >= cfg.maxQueue) throw new Error(`대기 중인 작업이 많습니다(${queued}개). 잠시 뒤에 다시 해 주세요.`);
  if (String(input.script || '').length > cfg.maxScript) throw new Error(`공개 모드에서는 원고를 ${cfg.maxScript}자까지만 받습니다.`);
  const out = { ...input, codex: false, account: cfg.account };
  out.engine = engine(input.engine || 'claude');
  if (Array.isArray(out.styles)) out.styles = out.styles.slice(0, cfg.maxStyles);
  return out;
}
function publicSettings(st) { return PUBLIC ? { engine: engine(st.engine), model: cfg.model || st.model, charsPerSec: st.charsPerSec, maxRetry: st.maxRetry } : st; }
// 공개 모드의 Claude 호출: 도구를 모두 떼고 한 번만 답하게 한다(원고에 섞인 지시가 파일을 읽게 하지 못하도록).
function claudeArgs() { return PUBLIC ? ['--disallowedTools', 'Bash,Read,Edit,Write,Glob,Grep,WebFetch,WebSearch,Task,NotebookEdit', '--strict-mcp-config', '--max-turns', '1'] : []; }

// ---------- 하루 모델 호출 한도 (data/usage.json) ----------
const USAGE = path.join(ROOT, 'data', 'usage.json');
function today() { return new Date().toISOString().slice(0, 10); }
function usage() { try { const u = JSON.parse(fs.readFileSync(USAGE, 'utf8')); return u.date === today() ? u : { date: today(), calls: 0 }; } catch { return { date: today(), calls: 0 }; } }
function takeCall() {
  if (!PUBLIC) return true;
  const u = usage();
  if (u.calls >= cfg.dailyLimit) return false;
  u.calls += 1;
  try { fs.writeFileSync(USAGE, JSON.stringify(u), 'utf8'); } catch { /* 기록 실패는 호출을 막지 않는다 */ }
  return true;
}

// ---------- 접속 암호 (쿠키 세션) ----------
const sessions = new Map(); // token -> 만료 시각
const fails = new Map();    // ip -> { n, until }
const same = (a, b) => crypto.timingSafeEqual(crypto.createHash('sha256').update(String(a)).digest(), crypto.createHash('sha256').update(String(b)).digest());
function clientIp(req) { return String(req.headers['cf-connecting-ip'] || String(req.headers['x-forwarded-for'] || '').split(',')[0].trim() || req.socket.remoteAddress || ''); }
function forwarded(req) { return !!(req.headers['cf-connecting-ip'] || req.headers['cf-ray'] || req.headers['x-forwarded-for'] || req.headers['x-forwarded-host']); }
function cookie(req, name) { const m = String(req.headers.cookie || '').match(new RegExp('(?:^|;\\s*)' + name + '=([^;]+)')); return m ? m[1] : ''; }
function authed(req) {
  if (!PUBLIC || !cfg.password) return true;
  const exp = sessions.get(cookie(req, 'sid'));
  return !!exp && exp > Date.now();
}
function login(req, password) {
  const ip = clientIp(req), f = fails.get(ip) || { n: 0, until: 0 };
  if (f.until > Date.now()) return { code: 429, error: '여러 번 틀렸습니다. 10분 뒤에 다시 해 주세요.' };
  if (!same(password || '', cfg.password)) {
    f.n += 1; if (f.n >= 5) { f.until = Date.now() + 10 * 60 * 1000; f.n = 0; }
    fails.set(ip, f);
    return { code: 401, error: '암호가 맞지 않습니다.' };
  }
  fails.delete(ip);
  for (const [k, v] of sessions) if (v < Date.now()) sessions.delete(k);
  const token = crypto.randomBytes(24).toString('hex');
  sessions.set(token, Date.now() + 12 * 3600 * 1000);
  const secure = req.headers['x-forwarded-proto'] === 'https' ? '; Secure' : '';
  return { code: 200, cookie: `sid=${token}; HttpOnly; SameSite=Lax; Path=/; Max-Age=43200${secure}` };
}
function logout(req) { sessions.delete(cookie(req, 'sid')); }
const LOGIN_HTML = `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>소렉스튜디오 · 접속</title>
<style>body{font-family:system-ui,'Malgun Gothic',sans-serif;background:#f5f5f4;display:grid;place-items:center;height:100vh;margin:0}form{background:#fff;padding:32px;border-radius:16px;box-shadow:0 4px 24px #0001;width:300px}h1{font-size:18px;margin:0 0 4px}p{color:#666;font-size:13px;margin:0 0 18px}input,button{width:100%;box-sizing:border-box;padding:11px;border-radius:9px;font-size:15px}input{border:1px solid #ccc;margin-bottom:10px}button{border:0;background:#111;color:#fff;cursor:pointer}#e{color:#c00;font-size:13px;min-height:18px;margin-top:8px}</style></head>
<body><form id="f"><h1>소렉스튜디오</h1><p>${LABEL} — 접속 암호를 넣어 주세요.</p><input type="password" id="p" autofocus autocomplete="current-password" placeholder="접속 암호"><button>들어가기</button><div id="e"></div></form>
<script>document.getElementById('f').onsubmit=async e=>{e.preventDefault();const r=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password:document.getElementById('p').value})});if(r.ok)location.href='/';else document.getElementById('e').textContent=(await r.json().catch(()=>({}))).error||'접속하지 못했습니다'}</script></body></html>`;

function view() { const u = usage(); return { mode: MODE, public: PUBLIC, label: LABEL, engines: ENGINES, dailyLimit: PUBLIC ? cfg.dailyLimit : null, usedToday: PUBLIC ? u.calls : null, maxScript: PUBLIC ? cfg.maxScript : null, maxStyles: PUBLIC ? cfg.maxStyles : null }; }

module.exports = { MODE, PUBLIC, cfg, ENGINES, startupCheck, engine, guard, normalize, publicSettings, claudeArgs, takeCall, authed, login, logout, forwarded, LOGIN_HTML, view };
