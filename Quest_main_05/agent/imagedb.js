// 이미지 DB: imagedb/<주제폴더>/*.jpg + imagedb/index.json (출처·라이선스 포함)
// - search(): 원고 문장/키워드 → 이미지 고르기 (말을 이미지로)
// - generateWithCodex(): DB에 맞는 이미지가 없을 때 Codex CLI의 이미지 생성으로 새로 만들고 DB에 추가
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const db = require('./db');

const DIR = path.join(db.ROOT, 'imagedb');
const INDEX = path.join(DIR, 'index.json');
const CODEX_FOLDER = 'Codex생성';
let cache = { mtime: 0, items: [] };

function load() {
  try {
    const m = fs.statSync(INDEX).mtimeMs;
    if (m !== cache.mtime) cache = { mtime: m, items: JSON.parse(fs.readFileSync(INDEX, 'utf8')) };
  } catch { cache = { mtime: 0, items: [] }; }
  return cache.items;
}
function save(items) {
  fs.mkdirSync(DIR, { recursive: true });
  fs.writeFileSync(INDEX + '.tmp', JSON.stringify(items, null, 1), 'utf8');
  fs.renameSync(INDEX + '.tmp', INDEX);
  cache = { mtime: fs.statSync(INDEX).mtimeMs, items };
}
function url(item) { return '/imagedb/' + item.file.split('/').map(encodeURIComponent).join('/'); }

function folders() {
  const out = {};
  for (const x of load()) out[x.folder] = (out[x.folder] || 0) + 1;
  return out;
}

const STOP = new Set(['그리고', '그래서', '하지만', '것을', '것이', '수', '있습니다', '합니다', '입니다', '에서', '으로', '에게', '하는', '있는', '없는', '이런', '저런', '그런', '모두', '먼저', '다시', '때문', 'the', 'and', 'of']);
function tokens(text) {
  return String(text || '').toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, ' ').split(/\s+/).filter(w => w.length >= 2 && !STOP.has(w));
}

// 점수: 태그 완전 일치 3, 태그 부분 일치 2, 폴더명 2, 제목 1
function score(item, toks) {
  let s = 0;
  const tags = (item.tags || []).map(t => String(t).toLowerCase());
  const folder = item.folder.toLowerCase(), title = (item.title || '').toLowerCase();
  for (const t of toks) {
    if (tags.includes(t)) s += 3;
    else if (tags.some(g => g.length >= 2 && (t.includes(g) || g.includes(t)))) s += 2;
    if (folder.includes(t) || folder.split('·').some(f => t.includes(f))) s += 2;
    if (title.includes(t)) s += 1;
  }
  return s;
}

function search(text, { n = 4, exclude = new Set(), folder } = {}) {
  const toks = tokens(text);
  let items = load();
  if (folder) items = items.filter(x => x.folder === folder);
  if (!toks.length) return [];
  return items.filter(x => !exclude.has(x.id)).map(x => ({ x, s: score(x, toks) + (x.kind === 'codex' ? 0.5 : 0) }))
    .filter(r => r.s > 0).sort((a, b) => b.s - a.s || (a.x.id < b.x.id ? -1 : 1)).slice(0, n).map(r => ({ ...r.x, score: r.s, url: url(r.x) }));
}

function list({ q = '', folder = '', offset = 0, limit = 120 } = {}) {
  let items = load();
  if (folder) items = items.filter(x => x.folder === folder);
  if (q) {
    const toks = tokens(q);
    items = items.map(x => ({ x, s: score(x, toks) })).filter(r => r.s > 0).sort((a, b) => b.s - a.s).map(r => r.x);
  } else items = [...items].reverse();
  return { total: items.length, items: items.slice(offset, offset + limit).map(x => ({ ...x, url: url(x) })) };
}

function remove(id) {
  const items = load();
  const i = items.findIndex(x => x.id === id);
  if (i < 0) return false;
  const [x] = items.splice(i, 1);
  try { fs.unlinkSync(path.join(DIR, x.file)); } catch { /* 없음 */ }
  save(items);
  return true;
}

// ---------- Codex 이미지 생성 ----------
function codexCmd() { return db.load('settings').codexCmd || 'codex'; }

function generateWithCodex({ prompt, tags = [], folder = CODEX_FOLDER, onLog = () => { }, register, env }) {
  const outDir = path.join(DIR, folder);
  fs.mkdirSync(outDir, { recursive: true });
  const name = `cx_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}.png`;
  const instr = `이미지 생성 도구로 아래 설명의 이미지를 정확히 1장 만들어라.
- 화면에 글자·숫자·로고·워터마크를 넣지 않는다.
- 16:9 가로 구도, 유튜브 B-roll에 쓸 깔끔한 일러스트(플랫 3D 또는 사진풍).
- 결과 PNG를 현재 폴더에 "${name}" 이라는 이름으로 저장하고, 다른 파일은 만들지 마라.
- 마지막 줄에 저장한 파일 이름만 출력해라.

설명: ${prompt}`;
  return new Promise((resolve, reject) => {
    const child = spawn(codexCmd(), ['exec', '--skip-git-repo-check', '-s', 'workspace-write', '-'], { cwd: outDir, shell: process.platform === 'win32', windowsHide: true, env: env || process.env });
    if (register) register(child);
    let out = '';
    const timer = setTimeout(() => { child.kill(); reject(new Error('Codex 응답 시간 초과(5분)')); }, 5 * 60 * 1000);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { out += d; });
    child.on('error', e => { clearTimeout(timer); reject(e); });
    child.on('close', code => {
      clearTimeout(timer);
      const file = path.join(outDir, name);
      if (!fs.existsSync(file)) return reject(new Error(`Codex가 이미지를 저장하지 않았습니다 (종료 코드 ${code}): ${out.slice(-300)}`));
      const items = load();
      const rec = {
        id: 'codex_' + name.slice(3, -4), kind: 'codex', folder, file: `${folder}/${name}`, title: prompt.slice(0, 120),
        tags: [...new Set([...tags, ...tokens(prompt)].slice(0, 20))], license: 'codex-generated', creator: 'Codex (OpenAI 이미지 생성)',
        provider: 'codex', prompt, addedAt: Date.now(), size: fs.statSync(file).size,
      };
      items.push(rec); save(items);
      onLog(`Codex 이미지 저장: imagedb/${rec.file}`);
      resolve({ ...rec, url: url(rec) });
    });
    child.stdin.write(instr); child.stdin.end();
  });
}

// 로컬 파일(예: 사진 → 그림 결과)을 DB에 등록한다. 같은 sourceId는 한 번만 등록.
function addLocal({ src, folder, title, tags = [], sourceId }) {
  const items = load();
  const dup = sourceId && items.find(x => x.sourceId === sourceId);
  if (dup) return { ...dup, url: url(dup), duplicate: true };
  const outDir = path.join(DIR, folder);
  fs.mkdirSync(outDir, { recursive: true });
  const id = 'art_' + Date.now().toString(36) + Math.random().toString(36).slice(2, 5);
  const name = id + path.extname(src).toLowerCase();
  fs.copyFileSync(src, path.join(outDir, name));
  const rec = {
    id, kind: 'art', folder, file: `${folder}/${name}`, title: String(title || '').slice(0, 120),
    tags: [...new Set(tags.map(t => String(t).toLowerCase()).filter(Boolean))].slice(0, 20), license: 'user-owned', creator: '사용자 사진 변환 (photo-art)',
    provider: 'local', sourceId, addedAt: Date.now(), size: fs.statSync(path.join(outDir, name)).size,
  };
  items.push(rec); save(items);
  return { ...rec, url: url(rec) };
}

function credit(x) {
  if (x.kind === 'art') return `${x.file} — 사용자 사진을 그림으로 변환 (${x.title})`;
  if (x.kind === 'codex') return `${x.file} — Codex 생성 이미지 (프롬프트: ${x.prompt || x.title})`;
  return `"${x.title}" by ${x.creator || 'unknown'} (${x.provider}), ${String(x.license).toUpperCase()} ${x.licenseVersion || ''} — ${x.landingUrl}`;
}

module.exports = { load, search, list, folders, remove, save, generateWithCodex, addLocal, credit, url, DIR, CODEX_FOLDER, tokens };
