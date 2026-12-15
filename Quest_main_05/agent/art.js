// 사진 → 그림 (스케치 / 스케치 + 파스텔 / 스케치 + 유화)
// 웹앱(server.js · pipeline.js)과 MCP 서버(mcp/photo-art-server.js)가 함께 쓰는 모듈.
// - 실제 변환은 tools/artify.py (로컬·결정적, 외부 전송 없음)
// - 결과는 art/<날짜>_<이름>/ 폴더에 원본 사본 + 결과 3장 + meta.json 으로 남는다.
// - 목록의 기준은 파일(meta.json)이다. 웹 서버와 MCP 서버가 동시에 써도 서로 덮어쓰지 않는다.
// 이 모듈은 표준 출력에 아무것도 쓰지 않는다 (MCP stdio 규약).
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const ROOT = path.join(__dirname, '..');
const ART_DIR = path.join(ROOT, 'art');
const ENGINE = path.join(ROOT, 'tools', 'artify.py');
const STYLES = {
  sketch: { label: '스케치', file: 'sketch.jpg' },
  sketch_pastel: { label: '스케치 + 파스텔', file: 'sketch_pastel.jpg' },
  sketch_oil: { label: '스케치 + 유화', file: 'sketch_oil.jpg' },
};
const EXTS = ['.jpg', '.jpeg', '.png', '.webp', '.bmp'];
const MAX_BYTES = 25 * 1024 * 1024;
const TIMEOUT_MS = 3 * 60 * 1000;

function settings() {
  try { return JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'settings.json'), 'utf8')); } catch { return {}; }
}
function pythonCmd() { return String(settings().pythonCmd || 'python').replace(/[;&|<>`$]/g, ''); }
function today() { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; }
function slug(s) { return String(s || '').trim().replace(/[\\/:*?"<>|#%&{}$!'`@+=.]/g, '').replace(/\s+/g, '-').replace(/-+/g, '-').slice(0, 30).replace(/^-|-$/g, '') || '사진'; }
function cleanStyles(list) {
  const s = (Array.isArray(list) && list.length ? list : Object.keys(STYLES)).filter(x => STYLES[x]);
  return [...new Set(s)];
}
function dirOf(id) {
  if (!id || /[\\/]|^\.\.?$/.test(id)) return null; // art/ 바로 아래 폴더만
  const d = path.join(ART_DIR, id);
  return fs.existsSync(path.join(d, 'meta.json')) ? d : null;
}
function readMeta(dir) { try { return JSON.parse(fs.readFileSync(path.join(dir, 'meta.json'), 'utf8')); } catch { return null; } }
function writeMeta(dir, meta) {
  const f = path.join(dir, 'meta.json');
  fs.writeFileSync(f + '.tmp', JSON.stringify(meta, null, 2), 'utf8');
  fs.renameSync(f + '.tmp', f);
  return meta;
}
function withUrls(m) {
  const u = f => `/art/${encodeURIComponent(m.id)}/${encodeURIComponent(f)}`;
  return { ...m, originalUrl: m.original ? u(m.original) : '', outputs: (m.outputs || []).map(o => ({ ...o, url: u(o.file) })) };
}

// ---------- 만들기 (원본 저장 + meta: queued) ----------
function create({ name, buffer, ext, sourcePath, styles, maxSide, source = 'web' }) {
  ext = String(ext || (sourcePath ? path.extname(sourcePath) : '')).toLowerCase();
  if (ext === '.jpeg') ext = '.jpg';
  if (!EXTS.includes(ext)) throw new Error('지원하지 않는 형식입니다 (jpg, png, webp, bmp)');
  if (sourcePath) {
    const st = fs.statSync(sourcePath);
    if (!st.isFile()) throw new Error('파일이 아닙니다: ' + sourcePath);
    if (st.size > MAX_BYTES) throw new Error('25MB 이하 사진만 넣을 수 있습니다');
  } else if (!buffer || !buffer.length) throw new Error('사진이 비어 있습니다');
  else if (buffer.length > MAX_BYTES) throw new Error('25MB 이하 사진만 넣을 수 있습니다');

  fs.mkdirSync(ART_DIR, { recursive: true });
  const base = `${today()}_${slug(name || (sourcePath && path.basename(sourcePath, path.extname(sourcePath))))}`;
  let id = base, k = 2;
  while (fs.existsSync(path.join(ART_DIR, id))) id = `${base}-${k++}`;
  const dir = path.join(ART_DIR, id);
  fs.mkdirSync(dir);
  const original = 'original' + ext;
  if (sourcePath) fs.copyFileSync(sourcePath, path.join(dir, original)); // 원본은 읽기만 하고 사본을 쓴다
  else fs.writeFileSync(path.join(dir, original), buffer);
  return writeMeta(dir, {
    id, name: String(name || base).slice(0, 60), date: today(), createdAt: Date.now(), source,
    sourcePath: sourcePath || '', original, styles: cleanStyles(styles), maxSide: Math.max(512, Math.min(4096, Number(maxSide) || 1600)),
    status: 'queued', outputs: [],
  });
}

// ---------- 변환 실행 (tools/artify.py) ----------
function run(id, { onLog = () => { }, register } = {}) {
  const dir = dirOf(id);
  if (!dir) return Promise.reject(new Error('결과 폴더를 찾지 못했습니다: ' + id));
  const meta = readMeta(dir);
  meta.status = 'running'; meta.startedAt = Date.now(); writeMeta(dir, meta);
  const args = [ENGINE, '--input', path.join(dir, meta.original), '--out', dir, '--styles', meta.styles.join(','), '--max', String(meta.maxSide)];
  onLog(`엔진: ${pythonCmd()} tools/artify.py · 스타일 ${meta.styles.map(s => STYLES[s].label).join(', ')} · 긴 변 ${meta.maxSide}px`);
  return new Promise((resolve, reject) => {
    let child;
    try { child = spawn(pythonCmd(), args, { cwd: ROOT, windowsHide: true, env: { ...process.env, PYTHONIOENCODING: 'utf-8' } }); }
    catch (e) { return reject(e); }
    if (register) register(child);
    let out = '', err = '';
    const timer = setTimeout(() => { child.kill(); }, TIMEOUT_MS);
    child.stdout.on('data', d => { out += d; });
    child.stderr.on('data', d => { err += d; });
    const finish = (error, result) => {
      clearTimeout(timer);
      const m = readMeta(dir) || meta;
      m.finishedAt = Date.now();
      if (result) {
        m.engine = result.engine; m.input = result.input; m.ms = result.ms;
        m.outputs = (result.outputs || []).map(o => ({ style: o.style, label: o.label, file: o.file, ok: o.ok, ms: o.ms, checks: o.checks || [], error: o.error }));
      }
      m.status = error ? 'failed' : (result && result.ok ? 'done' : 'warn');
      if (error) m.error = error.message;
      writeMeta(dir, m);
      for (const o of m.outputs) onLog(`  ${o.ok ? '✓' : '✗'} ${o.label} — ${o.ms}ms${o.ok ? '' : ' · ' + (o.error || o.checks.filter(c => !c.ok).map(c => c.label).join(', '))}`);
      error ? reject(error) : resolve(withUrls(m));
    };
    child.on('error', e => finish(new Error(`파이썬을 실행하지 못했습니다 (${pythonCmd()}): ${e.message}`)));
    child.on('close', code => {
      let result = null;
      try { result = JSON.parse(out.trim().split('\n').pop()); } catch { }
      if (!result) return finish(new Error(code === null ? '시간 초과 또는 취소로 중단됨' : `엔진 오류 (종료 코드 ${code}): ${(err || out).slice(-300)}`));
      if (result.ok === false && !result.outputs) return finish(new Error(result.error || '변환 실패'));
      onLog(`엔진 완료: ${result.ms}ms · 유화 필터 ${result.engine && result.engine.oil}`);
      finish(null, result);
    });
  });
}

// ---------- 작업 큐에서 실행 (pipeline.js) ----------
async function runJob(job, { log, register }) {
  log(`사진 → 그림: ${job.artId}`);
  const r = await run(job.artId, { onLog: log, register });
  job.result = { id: r.id, status: r.status, outputs: r.outputs.map(o => ({ style: o.style, ok: o.ok, ms: o.ms })) };
  log(`저장 완료: art/${r.id}/ (${r.outputs.length}장, 검증 ${r.status === 'done' ? '모두 통과' : '일부 경고'})`);
}

// ---------- 목록 · 조회 · 삭제 ----------
function list(limit = 200) {
  if (!fs.existsSync(ART_DIR)) return [];
  return fs.readdirSync(ART_DIR, { withFileTypes: true }).filter(d => d.isDirectory())
    .map(d => readMeta(path.join(ART_DIR, d.name))).filter(Boolean)
    .sort((a, b) => b.createdAt - a.createdAt).slice(0, limit).map(withUrls);
}
function get(id) { const d = dirOf(id); return d ? withUrls(readMeta(d)) : null; }
function remove(id) {
  const d = dirOf(id);
  if (!d) return false;
  fs.rmSync(d, { recursive: true, force: true });
  return true;
}
function filePath(id, style) {
  const d = dirOf(id); const s = STYLES[style];
  if (!d || !s) return null;
  const f = path.join(d, s.file);
  return fs.existsSync(f) ? f : null;
}

module.exports = { ART_DIR, STYLES, EXTS, MAX_BYTES, create, run, runJob, list, get, remove, filePath, dirOf };
