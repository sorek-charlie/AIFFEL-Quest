// 스튜디오웹앱 → GitHub 저장소(AIFFEL-Quest)의 Quest_main_05/ 로 옮겨 담고 검사한다.
// 업로드(push)는 하지 않는다. 사람이 결과를 확인한 뒤 따로 push 한다.
//
//   node tools/github_sync.js                 복사 + git add(로컬) + 검사 보고
//   node tools/github_sync.js --commit "메시지"  검사를 모두 통과했을 때만 로컬 commit
//   node tools/github_sync.js --images 50      이미지 DB는 샘플 50장만 올린다(기본). 전부 올리려면 --images all
//
// 이미지 DB 샘플: 올라가는 영상(projects/)이 실제로 쓰는 사진을 먼저 넣고, 남는 자리는 주제 폴더마다 고르게 채운다.
// index.json · CREDITS.md 도 샘플에 맞게 줄여서 올린다. 이 PC의 imagedb/ 원본은 건드리지 않는다.
//
// 저장소 위치(기본): ../_github/AIFFEL-Quest  (Quest_main_05만 받는 sparse clone)
// 검사: 개인정보(이메일 · 사용자 폴더 경로) · 비밀값(토큰 · 키) · 파일 크기(50MB 경고, 100MB 차단)
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');

const SRC = path.join(__dirname, '..');
const REPO = path.resolve(argAfter('--repo') || path.join(SRC, '..', '_github', 'AIFFEL-Quest'));
const SUB = 'Quest_main_05';
const DEST = path.join(REPO, SUB);
const SKIP_DIRS = new Set(['.git', 'node_modules', '__pycache__', '_github']);
const LOCAL_ONLY = new Set(['settings.local.json', 'usage.json', '.env']);
const IMAGES = (argAfter('--images') || '50').toLowerCase();
const ALLOW_EMAILS = [/noreply@anthropic\.com$/i, /@example\.(com|org)$/i, /^git@github\.com$/i];
// 검사 예외: 이미지 출처 표기(사진 작가가 공개한 이름) · 화면 안내에 쓰는 예시 경로(사용자 이름이 me 인 것)
const ATTRIBUTION_FILES = new Set([`${SUB}/imagedb/index.json`, `${SUB}/imagedb/CREDITS.md`]);
const EXAMPLE_PATH = /Users\\+me\b/;
const SECRET = [
  [/\bgh[pousr]_[A-Za-z0-9]{30,}/, 'GitHub 토큰'],
  [/\bsk-ant-[A-Za-z0-9_\-]{20,}/, 'Anthropic API 키'],
  [/\bsk-(proj-)?[A-Za-z0-9]{32,}/, 'OpenAI API 키'],
  [/\bAKIA[0-9A-Z]{16}\b/, 'AWS 키'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, '개인 키'],
];
const USER_PATH = /[A-Za-z]:\\\\?Users\\\\?[^\\\s"']+/;
const EMAIL = /[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}/g;
const TEXT_EXT = new Set(['.js', '.json', '.md', '.html', '.css', '.py', '.txt', '.yml', '.yaml', '.toml', '.cmd', '.ps1', '.sh', '.example', '']);

function argAfter(k) { const i = process.argv.indexOf(k); return i > 0 ? process.argv[i + 1] : null; }
function git(...a) { return execFileSync('git', ['-C', REPO, '-c', 'core.quotepath=false', ...a], { encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 }); }
function copyTree(from, to, top = true) {
  fs.mkdirSync(to, { recursive: true });
  for (const e of fs.readdirSync(from, { withFileTypes: true })) {
    if (SKIP_DIRS.has(e.name)) continue;
    if (top && e.name === 'imagedb' && IMAGES !== 'all') continue; // 샘플만 따로 복사한다
    if (top && e.name === 'build') continue;
    if (LOCAL_ONLY.has(e.name) || /\.exe$/i.test(e.name)) continue; // 개인 설정 · 비밀 · 실행 파일은 복사하지도 않는다
    const a = path.join(from, e.name), b = path.join(to, e.name);
    if (top && e.name === 'art') { fs.mkdirSync(b, { recursive: true }); if (fs.existsSync(path.join(a, '.gitkeep'))) fs.copyFileSync(path.join(a, '.gitkeep'), path.join(b, '.gitkeep')); continue; } // 사진 사본은 두고 간다
    if (e.isDirectory()) copyTree(a, b, false);
    else if (e.isFile()) fs.copyFileSync(a, b);
  }
}
const mb = n => (n / 1048576).toFixed(1) + 'MB';

// 이미지 DB 샘플 복사: 영상이 쓰는 사진 + 폴더별로 고르게, 합쳐서 limit 장
function walkText(dir, out = []) {
  if (!fs.existsSync(dir)) return out;
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walkText(p, out); else if (/\.(html|json|txt|md)$/i.test(e.name)) out.push(p);
  }
  return out;
}
function copyImageSample(limit) {
  const db = path.join(SRC, 'imagedb'), out = path.join(DEST, 'imagedb');
  let items = [];
  try { items = JSON.parse(fs.readFileSync(path.join(db, 'index.json'), 'utf8')); } catch { return null; }
  const used = new Set();
  for (const f of [...walkText(path.join(SRC, 'projects')), path.join(SRC, 'data', 'videos.json')]) {
    let text = ''; try { text = fs.readFileSync(f, 'utf8'); } catch { continue; }
    for (const m of text.matchAll(/\/imagedb\/([^"'()<>\s\\]+)/g)) { try { used.add(decodeURIComponent(m[1])); } catch { /* 깨진 주소 */ } }
  }
  const exists = x => fs.existsSync(path.join(db, x.file));
  const pick = items.filter(x => used.has(x.file) && exists(x));
  const picked = new Set(pick.map(x => x.id));
  const count = {}; for (const x of pick) count[x.folder] = (count[x.folder] || 0) + 1;
  const pool = {}; for (const x of items) if (x.kind === 'web' && !picked.has(x.id) && exists(x)) (pool[x.folder] = pool[x.folder] || []).push(x);
  while (pick.length < limit) { // 가장 적게 뽑힌 폴더부터 한 장씩
    const f = Object.keys(pool).filter(k => pool[k].length).sort((a, b) => (count[a] || 0) - (count[b] || 0) || (a < b ? -1 : 1))[0];
    if (!f) break;
    pick.push(pool[f].shift()); count[f] = (count[f] || 0) + 1;
  }
  const keep = new Set(pick.map(x => x.id)), files = new Set(pick.map(x => x.file));
  fs.mkdirSync(out, { recursive: true });
  for (const x of pick) { const b = path.join(out, x.file); fs.mkdirSync(path.dirname(b), { recursive: true }); fs.copyFileSync(path.join(db, x.file), b); }
  fs.writeFileSync(path.join(out, 'index.json'), JSON.stringify(items.filter(x => keep.has(x.id)), null, 1), 'utf8');
  try {
    const lines = fs.readFileSync(path.join(db, 'CREDITS.md'), 'utf8').split(/\r?\n/);
    const head = lines.filter(l => !l.startsWith('- '));
    const body = lines.filter(l => l.startsWith('- ') && files.has(l.slice(2).split(' — ')[0]));
    while (head.length && !head[head.length - 1].trim()) head.pop();
    fs.writeFileSync(path.join(out, 'CREDITS.md'), [...head, '', `> 이 저장소에는 전체 ${items.length}장 중 샘플 ${pick.length}장만 들어 있습니다. 전체는 \`python tools/collect_images.py\` 로 다시 받습니다.`, '', ...body, ''].join('\n'), 'utf8');
  } catch { /* CREDITS 없음 */ }
  return { total: items.length, sample: pick.length, used: pick.filter(x => used.has(x.file)).length, folders: Object.keys(count).length };
}

// ---------- 1) 저장소 확인 ----------
if (!fs.existsSync(path.join(REPO, '.git'))) {
  console.error(`저장소가 없습니다: ${REPO}\n먼저: git clone --filter=blob:none --sparse https://github.com/sorek-charlie/AIFFEL-Quest.git 후 git sparse-checkout set ${SUB}`);
  process.exit(2);
}
const remote = git('remote', 'get-url', 'origin').trim();
console.log(`저장소: ${REPO}\n원격: ${remote}\n대상 폴더: ${SUB}/\n`);

// ---------- 2) 복사 (Quest_main_05 를 원본과 똑같이 다시 만든다) ----------
fs.rmSync(DEST, { recursive: true, force: true });
copyTree(SRC, DEST);
if (IMAGES !== 'all') {
  const r = copyImageSample(Math.max(0, parseInt(IMAGES, 10) || 50));
  if (r) console.log(`이미지 DB: 전체 ${r.total}장 중 샘플 ${r.sample}장 (영상이 쓰는 사진 ${r.used}장 포함, ${r.folders}개 폴더)\n`);
}
git('add', '-A', '--', SUB); // .gitignore 가 걸러 준다 (로컬 staging 만)

// ---------- 3) 검사 ----------
const files = git('diff', '--cached', '--name-only', '--', SUB).split('\n').filter(Boolean);
const tracked = git('ls-files', '--', SUB).split('\n').filter(Boolean);
let total = 0; const big = [], block = [], findings = [];
for (const rel of tracked) {
  const abs = path.join(REPO, rel);
  if (!fs.existsSync(abs)) continue;
  const size = fs.statSync(abs).size; total += size;
  if (size > 100 * 1048576) block.push(`${rel} (${mb(size)})`); else if (size > 50 * 1048576) big.push(`${rel} (${mb(size)})`);
  const ext = path.extname(rel).toLowerCase();
  if (!TEXT_EXT.has(ext) || size > 3 * 1048576) continue;
  const lines = fs.readFileSync(abs, 'utf8').split('\n');
  lines.forEach((line, i) => {
    if (!ATTRIBUTION_FILES.has(rel)) for (const m of line.match(EMAIL) || []) if (!ALLOW_EMAILS.some(r => r.test(m))) findings.push(`${rel}:${i + 1}  이메일 ${m}`);
    for (const [re, what] of SECRET) if (re.test(line)) findings.push(`${rel}:${i + 1}  ${what}`);
    const u = line.match(USER_PATH); if (u && !EXAMPLE_PATH.test(u[0])) findings.push(`${rel}:${i + 1}  사용자 폴더 경로 ${u[0].slice(0, 40)}`);
  });
}
const byDir = {};
for (const rel of tracked) { const top = rel.split('/')[1] || ''; const s = fs.existsSync(path.join(REPO, rel)) ? fs.statSync(path.join(REPO, rel)).size : 0; byDir[top] = (byDir[top] || 0) + s; }

console.log(`올라갈 파일 ${tracked.length}개 · 합계 ${mb(total)} · 이번 변경 ${files.length}개`);
console.log('폴더별 크기: ' + Object.entries(byDir).sort((a, b) => b[1] - a[1]).slice(0, 8).map(([k, v]) => `${k} ${mb(v)}`).join(' · '));
if (big.length) console.log('\n⚠ 50MB 넘는 파일:\n  ' + big.join('\n  '));
if (block.length) console.log('\n✗ 100MB 넘는 파일 (GitHub가 거부):\n  ' + block.join('\n  '));
const uniq = [...new Set(findings)];
if (uniq.length) console.log(`\n✗ 개인정보 · 비밀값 ${uniq.length}건 — 올리기 전에 지워야 합니다:\n  ` + uniq.slice(0, 60).join('\n  ') + (uniq.length > 60 ? `\n  … 외 ${uniq.length - 60}건` : ''));
const clean = !uniq.length && !block.length;
console.log(clean ? '\n✓ 검사 통과 — 업로드해도 됩니다.' : '\n✗ 검사 실패 — 업로드하지 마세요.');

// ---------- 4) (선택) 로컬 commit — push 는 하지 않는다 ----------
const msg = argAfter('--commit');
if (msg) {
  if (!clean) { console.log('검사 실패라 commit 하지 않았습니다.'); process.exit(1); }
  git('commit', '-m', msg, '--', SUB);
  console.log('\n로컬 commit 완료: ' + git('log', '--oneline', '-1').trim() + '\n업로드: git -C "' + REPO + '" push');
}
process.exit(clean ? 0 : 1);
