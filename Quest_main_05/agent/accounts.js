// 엔진 계정 — 등록한 계정마다 로그인 폴더를 따로 둔다.
//  - home 이 비어 있으면 이 컴퓨터의 기본 로그인(~/.claude, ~/.codex)을 쓴다.
//  - home 이 있으면 Claude는 CLAUDE_CONFIG_DIR=<home>/claude, Codex는 CODEX_HOME=<home>/codex 로 실행한다.
// 이메일·요금제만 읽는다. 로그인 토큰은 읽어서 내보내거나 저장하지 않는다.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { execFile } = require('child_process');
const db = require('./db');

const BASE = path.join(os.homedir(), '.sorex-studio', 'accounts');
const PLAN = { max_5x: 'Max 5x', max_20x: 'Max 20x', max: 'Max', pro: 'Pro', team: 'Team', enterprise: 'Enterprise', free: 'Free', plus: 'Plus', prolite: 'Pro Lite', business: 'Business' };
const ENGINES = ['claude', 'codex'];
let status = {}; // status[email][engine] = { loggedIn, email, plan, method, match, checking }

function cleanEmail(e) { return String(e || '').trim().toLowerCase().replace(/[^a-z0-9._%+\-@]/g, ''); }
// 계정마다 짧은 id(acc_…)를 준다. 영상 · 작업 기록에는 이메일 대신 이 id만 남긴다 (기록 파일은 GitHub에 올라가므로).
function list() {
  const accs = db.load('settings').accounts || [];
  if (accs.some(a => !a.id)) { for (const a of accs) if (!a.id) a.id = db.uid('acc_'); db.save('settings'); }
  return accs;
}
function find(key) { const k = String(key || ''), e = cleanEmail(k); return list().find(a => a.id === k || a.email === e); }
function current() { const st = db.load('settings'); return find(st.account) || list()[0] || null; }
function idOf(key) { const a = (key && find(key)) || current(); return a ? a.id : ''; }
function dirs(acc, engine) {
  if (!acc || !acc.home) return null;
  if (process.platform !== 'win32' && /^[A-Za-z]:\\/.test(acc.home)) return null; // 다른 컴퓨터(Windows)의 로그인 폴더 경로는 쓰지 않는다
  return path.join(acc.home, engine);
}
function envFor(email, engine) {
  const acc = (email && find(email)) || current();
  const d = dirs(acc, engine);
  if (!d) return { ...process.env };
  fs.mkdirSync(d, { recursive: true });
  return engine === 'codex' ? { ...process.env, CODEX_HOME: d } : { ...process.env, CLAUDE_CONFIG_DIR: d };
}
function loginCommand(acc, engine) {
  const d = dirs(acc, engine);
  if (engine === 'codex') return d ? `$env:CODEX_HOME="${d}"; codex login` : 'codex login';
  return d ? `$env:CLAUDE_CONFIG_DIR="${d}"; claude` : 'claude';
}

function add(email, { useDefault = false } = {}) {
  const e = cleanEmail(email);
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e)) throw new Error('이메일 형식이 아닙니다');
  const st = db.load('settings');
  st.accounts = st.accounts || [];
  if (st.accounts.some(a => a.email === e)) return st.accounts;
  const home = useDefault ? '' : path.join(BASE, e);
  if (home) for (const g of ENGINES) fs.mkdirSync(path.join(home, g), { recursive: true });
  st.accounts.push({ id: db.uid('acc_'), email: e, home, addedAt: Date.now() });
  if (!st.account) st.account = e;
  db.save('settings');
  check();
  return st.accounts;
}
function remove(email) {
  const st = db.load('settings'), e = cleanEmail(email);
  st.accounts = (st.accounts || []).filter(a => a.email !== e);
  if (st.account === e) st.account = st.accounts[0] ? st.accounts[0].email : '';
  delete status[e];
  db.save('settings');
  return st.accounts;
}
function select(email) {
  const st = db.load('settings'), a = find(email);
  if (!a) throw new Error('등록되지 않은 계정입니다');
  st.account = a.email; db.save('settings');
}

function checkOne(acc, engine) {
  const st = db.load('settings'), sh = { timeout: 20000, shell: process.platform === 'win32', windowsHide: true, env: envFor(acc.email, engine) };
  const put = v => { status[acc.email] = status[acc.email] || {}; status[acc.email][engine] = { ...v, match: !v.email || v.email === acc.email }; };
  if (engine === 'claude') {
    execFile(st.claudeCmd || 'claude', ['auth', 'status'], sh, (err, out) => {
      try {
        const j = JSON.parse(String(out));
        put({ loggedIn: !!j.loggedIn, email: cleanEmail(j.email), plan: PLAN[j.planTier] || PLAN[j.subscriptionType] || j.subscriptionType || '', method: j.authMethod === 'claude.ai' ? 'Claude 계정 로그인' : (j.authMethod || '') });
      } catch { put({ loggedIn: false }); }
    });
  } else {
    execFile(st.codexCmd || 'codex', ['login', 'status'], sh, (err, out, errOut) => {
      const text = String(out || '') + String(errOut || '');
      const v = { loggedIn: /logged in/i.test(text) && !/not logged in/i.test(text), method: /chatgpt/i.test(text) ? 'ChatGPT 로그인' : /api key/i.test(text) ? 'API 키' : '', email: '', plan: '' };
      try {
        const home = sh.env.CODEX_HOME || path.join(os.homedir(), '.codex');
        const auth = JSON.parse(fs.readFileSync(path.join(home, 'auth.json'), 'utf8'));
        const t = auth.tokens && auth.tokens.id_token;
        if (t) {
          const c = JSON.parse(Buffer.from(t.split('.')[1], 'base64url').toString());
          const au = c['https://api.openai.com/auth'] || {};
          v.email = cleanEmail(c.email); v.plan = PLAN[au.chatgpt_plan_type] || au.chatgpt_plan_type || '';
        }
      } catch {}
      put(v);
    });
  }
}
function check() {
  for (const a of list()) for (const g of ENGINES) {
    status[a.email] = status[a.email] || {};
    if (!status[a.email][g]) status[a.email][g] = { checking: true };
    checkOne(a, g);
  }
}
function view() {
  const st = db.load('settings');
  return {
    current: (current() || {}).email || '',
    list: list().map(a => ({ email: a.email, separate: !!a.home, engines: Object.fromEntries(ENGINES.map(g => [g, { ...(status[a.email] || {})[g], login: loginCommand(a, g) }])) })),
  };
}

// 기본 계정을 코드에 적어 두지 않는다. 계정은 설정 화면에서 추가하고 data/settings.local.json 에 저장된다(업로드 제외).
// 등록된 계정이 없으면 이 컴퓨터의 기본 로그인(~/.claude, ~/.codex)을 그대로 쓴다.
function seed() { list(); }

module.exports = { list, find, current, idOf, envFor, add, remove, select, check, view, seed, BASE };
