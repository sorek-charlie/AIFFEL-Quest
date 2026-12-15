// 아주 단순한 JSON 파일 저장소 (data/*.json)
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
// 평가 실행(tools/eval.js)은 실제 기록을 건드리지 않도록 STUDIO_DATA · STUDIO_PROJECTS 로 임시 폴더를 쓴다.
const DATA = process.env.STUDIO_DATA || path.join(ROOT, 'data');
const PROJECTS = process.env.STUDIO_PROJECTS || path.join(ROOT, 'projects');
fs.mkdirSync(DATA, { recursive: true });
fs.mkdirSync(PROJECTS, { recursive: true });

const DEFAULTS = {
  videos: [],
  jobs: [],
  memory: [],
  ideas: [],
  trash: [],
  topics: ['MCP', 'GIT', 'SUB_AGENT', 'SKILLS', '토큰사용량', 'temp'],
  settings: { engine: 'claude', model: 'opus', claudeCmd: 'claude', codexCmd: 'codex', charsPerSec: 6.5, port: 4545, maxRetry: 2 },
};

// 개인 설정(엔진 계정 이메일 · 로그인 폴더)은 settings.local.json 에 따로 둔다.
// 이 파일은 .gitignore 에 있어 GitHub에 올라가지 않는다. settings.json 에는 공개해도 되는 값만 남는다.
const LOCAL_KEYS = ['accounts', 'account', 'accountsSeeded'];
function readJson(f) { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } }
function writeJson(f, v) { fs.writeFileSync(f + '.tmp', JSON.stringify(v, null, 2), 'utf8'); fs.renameSync(f + '.tmp', f); }

const cache = {};
function load(name) {
  if (cache[name]) return cache[name];
  const f = path.join(DATA, name + '.json');
  try { cache[name] = JSON.parse(fs.readFileSync(f, 'utf8')); }
  catch { cache[name] = JSON.parse(JSON.stringify(DEFAULTS[name] ?? [])); }
  if (name === 'settings') cache[name] = { ...DEFAULTS.settings, ...cache[name], ...(readJson(path.join(DATA, 'settings.local.json')) || {}) };
  return cache[name];
}
function save(name) {
  const f = path.join(DATA, name + '.json');
  if (name === 'settings') {
    const pub = {}, loc = {};
    for (const [k, v] of Object.entries(cache[name])) (LOCAL_KEYS.includes(k) ? loc : pub)[k] = v;
    writeJson(f, pub);
    writeJson(path.join(DATA, 'settings.local.json'), loc);
    return;
  }
  writeJson(f, cache[name]);
}
function uid(p = '') { return p + Date.now().toString(36) + Math.random().toString(36).slice(2, 6); }
function today() { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }

module.exports = { load, save, uid, today, ROOT, DATA, PROJECTS };
