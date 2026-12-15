// 소렉스튜디오 로컬 서버 — 의존성 없음 (Node 18+)
// 실행: node server.js  →  http://localhost:4545
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');
const { execFile, spawn } = require('child_process');
const deploy = require('./agent/deploy'); // .env 를 먼저 읽는다
const db = require('./agent/db');
const accounts = require('./agent/accounts');
accounts.seed();
const pipeline = require('./agent/pipeline');
const recovered = pipeline.recover(); // 꺼질 때 실행 중이던 작업을 이어서 한다
const { renderScene, STYLES } = require('./agent/render');
const { RULES } = require('./agent/verify');
const imagedb = require('./agent/imagedb');
const art = require('./agent/art');

const settings = db.load('settings');
const PORT = Number(process.env.PORT) || settings.port || 4545;
const PUBLIC = path.join(__dirname, 'public');
const MIME = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.json': 'application/json; charset=utf-8', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.md': 'text/markdown; charset=utf-8', '.svg': 'image/svg+xml', '.txt': 'text/plain; charset=utf-8', '.mp4': 'video/mp4' };

let claudeInfo = { available: false, version: '' };
let codexInfo = { available: false, version: '' };
function checkClaude() {
  const cmd = db.load('settings').claudeCmd || 'claude';
  execFile(cmd, ['--version'], { timeout: 15000, shell: process.platform === 'win32', windowsHide: true }, (err, out) => {
    claudeInfo = err ? { available: false, version: '' } : { available: true, version: String(out).trim() };
  });
  execFile(db.load('settings').codexCmd || 'codex', ['--version'], { timeout: 15000, shell: process.platform === 'win32', windowsHide: true }, (err, out) => {
    codexInfo = err ? { available: false, version: '' } : { available: true, version: String(out).trim() };
  });
  accounts.check();
}

checkClaude();

// ---------- helpers ----------
function send(res, code, data) {
  res.writeHead(code, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(data));
}
function body(req, limit = 5e6) {
  return new Promise((resolve, reject) => {
    let b = ''; req.on('data', d => { b += d; if (b.length > limit) req.destroy(); });
    req.on('end', () => { try { resolve(b ? JSON.parse(b) : {}); } catch (e) { reject(e); } });
  });
}
function serveFile(res, file, download) {
  fs.stat(file, (err, st) => {
    if (err || !st.isFile()) { res.writeHead(404); return res.end('Not found'); }
    const h = { 'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream', 'Cache-Control': 'no-store' };
    if (download) h['Content-Disposition'] = `attachment; filename*=UTF-8''${encodeURIComponent(path.basename(file))}`;
    res.writeHead(200, h);
    fs.createReadStream(file).pipe(res);
  });
}
function safeJoin(base, rel) {
  const p = path.normalize(path.join(base, rel));
  return p.startsWith(base) ? p : null;
}
function findVideo(id) { return db.load('videos').find(v => v.id === id); }
function openFolder(dir) {
  const cmd = process.platform === 'win32' ? 'explorer' : process.platform === 'darwin' ? 'open' : 'xdg-open';
  spawn(cmd, [dir], { detached: true, stdio: 'ignore' }).unref();
}

// ---------- 새 영상 ----------
function createVideos(input) {
  const styles = (input.styles && input.styles.length ? input.styles : ['mono']).filter(s => STYLES[s]);
  const title = String(input.title || '').trim() || '제목없음';
  input.codex = !!(input.codex && input.confirmCodex); // Codex 이미지 생성(비용 · 파일 쓰기)은 화면에서 확인을 거친 요청만
  const date = db.today();
  const md = date.slice(5).replace('-', '');
  const topic = input.topic && input.topic !== 'auto' ? input.topic : pipeline.classifyTopic(title + ' ' + (input.script || '').slice(0, 300));
  const videos = db.load('videos');
  const made = [];
  for (const s of styles) {
    const base = `${date}_${md}-${pipeline.slug(title, 30)}-${STYLES[s].name.replace(/\s/g, '')}`;
    let folder = base, k = 2;
    while (fs.existsSync(path.join(db.PROJECTS, folder)) || videos.some(v => v.folder === folder)) folder = `${base}-v${k++}`;
    const v = {
      id: db.uid('vid_'), folder, title, style: s, styleName: STYLES[s].name, topic, date, createdAt: Date.now(), updatedAt: Date.now(),
      status: 'working', archived: false, clips: [], model: (input.engine || db.load('settings').engine) === 'local' ? '로컬 엔진' : (input.engine || db.load('settings').engine) === 'codex' ? ('codex' + (input.model || db.load('settings').codexModel ? ' · ' + (input.model || db.load('settings').codexModel) : '')) : (input.model || db.load('settings').model),
      engine: input.engine || db.load('settings').engine, account: accounts.idOf(input.account), purpose: input.purpose, startPct: input.startPct, endPct: input.endPct,
      request: input.extra || '', keyword: input.keyword || '',
    };
    videos.unshift(v);
    const job = pipeline.enqueue({ type: 'create', videoId: v.id, style: s, title: `${title} · ${STYLES[s].name}`, input: { ...input, title, account: accounts.idOf(input.account) } });
    v.jobId = job.id;
    made.push(v);
  }
  db.save('videos');
  return made;
}

// ---------- 라우터 ----------
async function api(req, res, url) {
  const p = url.pathname.replace(/^\/api/, '');
  const m = req.method;
  const seg = p.split('/').filter(Boolean).map(decodeURIComponent);
  const blocked = deploy.guard(seg, m);
  if (blocked) return send(res, 403, { error: blocked });

  if (p === '/state' && m === 'GET') {
    const videos = db.load('videos');
    return send(res, 200, {
      deploy: deploy.view(), settings: deploy.publicSettings(db.load('settings')), topics: db.load('topics'), claude: claudeInfo, codex: codexInfo, accounts: deploy.PUBLIC ? { current: '', list: [] } : accounts.view(), imageFolders: imagedb.folders(), imageCount: imagedb.load().length, today: db.today(),
      counts: { videos: videos.filter(v => !v.archived).length, today: videos.filter(v => v.date === db.today()).length, jobs: db.load('jobs').filter(j => ['queued', 'running'].includes(j.status)).length, memory: db.load('memory').length, art: art.list().length },
      styles: Object.fromEntries(Object.entries(STYLES).map(([k, s]) => [k, { name: s.name, desc: s.desc }])), rules: RULES,
    });
  }

  // videos
  if (seg[0] === 'videos') {
    const videos = db.load('videos');
    if (seg.length === 1 && m === 'GET') return send(res, 200, videos);
    if (seg.length === 1 && m === 'POST') {
      let input = await body(req);
      if (!String(input.script || '').trim()) return send(res, 400, { error: '원고를 붙여 넣어 주세요.' });
      try { input = deploy.normalize(input, db.load('jobs').filter(j => ['queued', 'running'].includes(j.status)).length); }
      catch (e) { return send(res, 429, { error: e.message }); }
      return send(res, 200, createVideos(input));
    }
    const v = findVideo(seg[1]);
    if (!v) return send(res, 404, { error: '영상을 찾을 수 없습니다' });
    if (seg.length === 2 && m === 'GET') return send(res, 200, v);
    if (seg.length === 2 && m === 'PATCH') {
      const b = await body(req);
      for (const k of ['topic', 'archived', 'title', 'cover']) if (k in b) v[k] = b[k];
      v.updatedAt = Date.now(); db.save('videos'); return send(res, 200, v);
    }
    if (seg.length === 2 && m === 'DELETE') {
      videos.splice(videos.indexOf(v), 1); db.load('trash').unshift({ ...v, deletedAt: Date.now() });
      db.save('videos'); db.save('trash'); return send(res, 200, { ok: true });
    }
    if (seg[2] === 'open' && m === 'POST') {
      const dir = path.join(db.PROJECTS, v.folder, seg[3] === 'scenes' ? 'scenes' : '');
      if (fs.existsSync(dir)) openFolder(dir);
      return send(res, 200, { ok: true, path: dir });
    }
    if (seg[2] === 'clips' && seg[3]) {
      const clip = v.clips.find(c => c.id === seg[3]);
      if (!clip) return send(res, 404, { error: '클립 없음' });
      if (seg.length === 4 && m === 'PATCH') {
        const b = await body(req);
        for (const k of ['status', 'memo']) if (k in b) clip[k] = b[k];
        db.save('videos'); return send(res, 200, clip);
      }
      if (seg[4] === 'revise' && m === 'POST') {
        const b = await body(req);
        const request = String(b.request || clip.memo || '').trim();
        if (!request) return send(res, 400, { error: '수정할 내용을 메모 칸에 적어 주세요.' });
        const mem = db.load('memory');
        const entry = { id: db.uid('mem_'), title: `${v.folder} · ${clip.id}`, videoId: v.id, clipId: clip.id, summary: request, request, rules: [request], status: 'incomplete', version: clip.version, date: db.today(), createdAt: Date.now() };
        mem.unshift(entry); db.save('memory');
        clip.status = 'fix'; db.save('videos');
        const job = pipeline.enqueue({ type: 'revise', videoId: v.id, clipId: clip.id, request, memoryId: entry.id, title: `수정 요청 · ${clip.id}` });
        return send(res, 200, { job, entry });
      }
      if (seg[4] === 'revert' && m === 'POST') {
        const h = (clip.history || []).pop();
        if (!h) return send(res, 400, { error: '되돌릴 이전 버전이 없습니다' });
        const dir = path.join(db.PROJECTS, v.folder);
        fs.copyFileSync(path.join(dir, h.file), path.join(dir, clip.file));
        clip.spec = h.spec; clip.version = h.version; db.save('videos');
        return send(res, 200, clip);
      }
      if (seg[4] === 'open' && m === 'POST') { openFolder(path.join(db.PROJECTS, v.folder, 'scenes')); return send(res, 200, { ok: true }); }
    }
  }

  if (seg[0] === 'jobs') {
    const jobs = db.load('jobs');
    if (seg.length === 1) return send(res, 200, jobs.slice(0, 200));
    if (seg[2] === 'cancel' && m === 'POST') return send(res, 200, { ok: pipeline.cancel(seg[1]) });
  }

  if (seg[0] === 'memory') {
    const mem = db.load('memory');
    if (seg.length === 1 && m === 'GET') return send(res, 200, mem);
    if (seg.length === 1 && m === 'POST') {
      const b = await body(req);
      const e = { id: db.uid('mem_'), title: b.title || '영상 편집 공통', summary: b.summary || '', rules: (b.rules || []).filter(Boolean), status: 'complete', version: 1, date: db.today(), createdAt: Date.now(), manual: true };
      mem.unshift(e); db.save('memory'); return send(res, 200, e);
    }
    const e = mem.find(x => x.id === seg[1]);
    if (!e) return send(res, 404, { error: '없음' });
    if (m === 'PATCH') { const b = await body(req); for (const k of ['title', 'summary', 'rules', 'status']) if (k in b) e[k] = b[k]; db.save('memory'); return send(res, 200, e); }
    if (m === 'DELETE') { mem.splice(mem.indexOf(e), 1); db.save('memory'); return send(res, 200, { ok: true }); }
  }

  if (seg[0] === 'ideas') {
    const ideas = db.load('ideas');
    if (m === 'GET') return send(res, 200, ideas);
    if (m === 'POST') { const b = await body(req); const i = { id: db.uid('idea_'), title: b.title || '', note: b.note || '', topic: b.topic || 'temp', createdAt: Date.now(), date: db.today() }; ideas.unshift(i); db.save('ideas'); return send(res, 200, i); }
    if (m === 'DELETE') { const i = ideas.findIndex(x => x.id === seg[1]); if (i >= 0) ideas.splice(i, 1); db.save('ideas'); return send(res, 200, { ok: true }); }
  }

  if (seg[0] === 'topics') {
    const topics = db.load('topics');
    if (m === 'POST') { const b = await body(req); const n = String(b.name || '').trim(); if (n && !topics.includes(n)) topics.splice(Math.max(0, topics.length - 1), 0, n); db.save('topics'); return send(res, 200, topics); }
    if (m === 'PATCH') {
      const b = await body(req); const i = topics.indexOf(b.from); if (i >= 0 && b.to) { topics[i] = b.to; db.load('videos').forEach(v => { if (v.topic === b.from) v.topic = b.to; }); db.save('videos'); }
      db.save('topics'); return send(res, 200, topics);
    }
    if (m === 'DELETE') {
      const i = topics.indexOf(seg[1]); if (i >= 0 && seg[1] !== 'temp') { topics.splice(i, 1); db.load('videos').forEach(v => { if (v.topic === seg[1]) v.topic = 'temp'; }); db.save('videos'); }
      db.save('topics'); return send(res, 200, topics);
    }
  }

  if (seg[0] === 'trash') {
    const trash = db.load('trash');
    if (m === 'GET') return send(res, 200, trash);
    if (seg[2] === 'restore' && m === 'POST') {
      const i = trash.findIndex(x => x.id === seg[1]); if (i < 0) return send(res, 404, {});
      const [v] = trash.splice(i, 1); delete v.deletedAt; db.load('videos').unshift(v); db.save('trash'); db.save('videos'); return send(res, 200, v);
    }
  }

  if (seg[0] === 'accounts') {
    try {
      if (seg[1] === 'refresh' && m === 'POST') { accounts.check(); return send(res, 200, accounts.view()); }
      if (seg[1] === 'current' && m === 'PUT') { const b = await body(req); accounts.select(b.email); return send(res, 200, accounts.view()); }
      if (seg.length === 1 && m === 'POST') { const b = await body(req); accounts.add(b.email, { useDefault: !!b.useDefault }); return send(res, 200, accounts.view()); }
      if (seg.length === 2 && m === 'DELETE') { accounts.remove(decodeURIComponent(seg[1])); return send(res, 200, accounts.view()); }
      return send(res, 200, accounts.view());
    } catch (e) { return send(res, 400, { error: e.message }); }
  }

  if (seg[0] === 'settings') {
    const st = db.load('settings');
    if (m === 'GET') return send(res, 200, deploy.publicSettings(st));
    if (m === 'PUT') {
      const b = await body(req);
      if (b.engine) st.engine = ['local', 'codex'].includes(b.engine) ? b.engine : 'claude';
      if ('codexModel' in b) st.codexModel = String(b.codexModel || '').replace(/[^a-zA-Z0-9.\-_:]/g, '');
      if (b.model) st.model = String(b.model).replace(/[^a-zA-Z0-9.\-\[\]]/g, '');
      if (b.claudeCmd) st.claudeCmd = String(b.claudeCmd).replace(/[;&|<>`$]/g, '');
      if (b.charsPerSec) st.charsPerSec = Math.max(2, Math.min(15, Number(b.charsPerSec)));
      if (b.codexCmd) st.codexCmd = String(b.codexCmd).replace(/[;&|<>`$]/g, '');
      if (b.pythonCmd) st.pythonCmd = String(b.pythonCmd).replace(/[;&|<>`$]/g, '');
      if (b.maxRetry != null) st.maxRetry = Math.max(0, Math.min(5, Number(b.maxRetry)));
      db.save('settings'); checkClaude(); return send(res, 200, st);
    }
  }

  if (seg[0] === 'images') {
    if (seg.length === 1 && m === 'GET') return send(res, 200, imagedb.list({ q: url.searchParams.get('q') || '', folder: url.searchParams.get('folder') || '', offset: +url.searchParams.get('offset') || 0, limit: +url.searchParams.get('limit') || 120 }));
    if (seg[1] === 'folders') return send(res, 200, imagedb.folders());
    if (seg[1] === 'search') return send(res, 200, imagedb.search(url.searchParams.get('q') || '', { n: 12 }));
    if (seg[1] === 'generate' && m === 'POST') {
      const b = await body(req);
      const prompt = String(b.prompt || '').trim();
      if (!prompt) return send(res, 400, { error: '만들 이미지를 설명해 주세요.' });
      // 위험한 도구는 실행 전에 확인: 비용(Codex 사용량)이 들고 파일을 만든다. confirm 없이 오면 무엇을 할지만 알려 준다.
      if (!b.confirm) return send(res, 200, { needsConfirm: true, message: `Codex가 이미지를 1장 만들어 imagedb/${b.folder || imagedb.CODEX_FOLDER}/ 에 저장합니다.\nCodex(ChatGPT 로그인) 사용량이 들고 1분쯤 걸립니다. 실행할까요?` });
      const job = pipeline.enqueue({ type: 'image', title: `Codex 이미지 · ${prompt.slice(0, 30)}`, prompt, tags: b.tags || '', folder: b.folder || imagedb.CODEX_FOLDER });
      return send(res, 200, job);
    }
    if (seg.length === 2 && m === 'DELETE') return send(res, 200, { ok: imagedb.remove(seg[1]) });
  }

  // 사진 → 그림 (스케치 / 스케치+파스텔 / 스케치+유화) — agent/art.js
  if (seg[0] === 'art') {
    if (seg.length === 1 && m === 'GET') return send(res, 200, art.list());
    if (seg.length === 1 && m === 'POST') {
      const b = await body(req, deploy.PUBLIC ? deploy.cfg.maxUpload : 36e6); // 25MB 사진의 base64 (공개 모드는 더 작게)
      if (deploy.PUBLIC) { b.maxSide = Math.min(Number(b.maxSide) || 1600, 1600); if (db.load('jobs').filter(j => ['queued', 'running'].includes(j.status)).length >= deploy.cfg.maxQueue) return send(res, 429, { error: '대기 중인 작업이 많습니다. 잠시 뒤에 다시 해 주세요.' }); }
      const mm = String(b.dataUrl || '').match(/^data:image\/(png|jpe?g|webp|bmp);base64,(.+)$/);
      if (!mm) return send(res, 400, { error: '사진(jpg · png · webp · bmp)을 넣어 주세요.' });
      try {
        const a = art.create({ name: b.name, buffer: Buffer.from(mm[2], 'base64'), ext: '.' + mm[1].replace('jpeg', 'jpg'), styles: b.styles, maxSide: b.maxSide, source: 'web' });
        const job = pipeline.enqueue({ type: 'art', artId: a.id, title: `사진 → 그림 · ${a.name}` });
        return send(res, 200, { art: a, job });
      } catch (e) { return send(res, 400, { error: e.message }); }
    }
    const a = art.get(seg[1]);
    if (!a) return send(res, 404, { error: '결과를 찾을 수 없습니다' });
    if (seg.length === 2 && m === 'GET') return send(res, 200, a);
    if (seg.length === 2 && m === 'DELETE') return send(res, 200, { ok: art.remove(a.id) });
    if (seg[2] === 'open' && m === 'POST') { openFolder(path.join(art.ART_DIR, a.id)); return send(res, 200, { ok: true }); }
    if (seg[2] === 'imagedb' && m === 'POST') {
      const b = await body(req);
      const f = art.filePath(a.id, b.style);
      if (!f) return send(res, 400, { error: '그 스타일의 결과 파일이 없습니다' });
      const label = art.STYLES[b.style].label;
      const rec = imagedb.addLocal({ src: f, folder: '사진변환', title: `${a.name} · ${label}`, tags: [...imagedb.tokens(a.name), ...imagedb.tokens(label), '그림', '사진변환', b.style.includes('oil') ? '유화' : b.style.includes('pastel') ? '파스텔' : '스케치'], sourceId: `${a.id}/${b.style}` });
      return send(res, 200, rec);
    }
  }

  if (p === '/preview' && m === 'GET') {
    const style = url.searchParams.get('style') || 'mono';
    const layout = url.searchParams.get('layout') || 'cards';
    const html = renderScene({ title: 'preview', layout, icons: ['doc', 'mail', 'chart', 'clock', 'github', 'gear'], count: { grid: 8, stack: 6, flow: 3 }[layout] || 4, highlight: 1, keyword: '서브에이전트 활용', zoom: 'in' }, { style, duration: 6 });
    res.writeHead(200, { 'Content-Type': MIME['.html'] }); return res.end(html);
  }

  send(res, 404, { error: 'unknown api' });
}

async function handle(req, res) {
  try {
    const url = new URL(req.url, `http://localhost:${PORT}`);
    if (url.pathname === '/healthz') { res.writeHead(200, { 'Content-Type': 'text/plain' }); return res.end('ok'); }
    // 로컬 모드인데 터널·프록시를 거쳐 들어온 요청은 받지 않는다 (암호 없이 공개되는 사고 방지)
    if (!deploy.PUBLIC && deploy.forwarded(req)) { res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' }); return res.end('이 서버는 로컬 모드입니다. 공개하려면 tunnel 모드로 다시 실행하세요.'); }
    if (deploy.PUBLIC) {
      if (url.pathname === '/login') { if (deploy.authed(req)) { res.writeHead(302, { Location: '/' }); return res.end(); } res.writeHead(200, { 'Content-Type': MIME['.html'], 'Cache-Control': 'no-store' }); return res.end(deploy.LOGIN_HTML); }
      if (url.pathname === '/api/login' && req.method === 'POST') {
        const b = await body(req, 2000).catch(() => ({}));
        const r = deploy.login(req, b.password);
        res.writeHead(r.code, { 'Content-Type': 'application/json; charset=utf-8', ...(r.cookie ? { 'Set-Cookie': r.cookie } : {}) });
        return res.end(JSON.stringify(r.code === 200 ? { ok: true } : { error: r.error }));
      }
      if (url.pathname === '/api/logout') { deploy.logout(req); res.writeHead(302, { Location: '/login', 'Set-Cookie': 'sid=; Path=/; Max-Age=0' }); return res.end(); }
      if (!deploy.authed(req)) {
        if (url.pathname.startsWith('/api/')) return send(res, 401, { error: '접속 암호가 필요합니다.' });
        res.writeHead(302, { Location: '/login' }); return res.end();
      }
    }
    if (url.pathname.startsWith('/api/')) return await api(req, res, url);
    if (url.pathname.startsWith('/imagedb/')) {
      const f = safeJoin(imagedb.DIR, decodeURIComponent(url.pathname.slice('/imagedb/'.length)));
      return f ? serveFile(res, f) : (res.writeHead(403), res.end());
    }
    if (url.pathname.startsWith('/art/')) {
      const f = safeJoin(art.ART_DIR, decodeURIComponent(url.pathname.slice('/art/'.length)));
      return f ? serveFile(res, f, url.searchParams.has('download')) : (res.writeHead(403), res.end());
    }
    if (url.pathname.startsWith('/projects/')) {
      const f = safeJoin(db.PROJECTS, decodeURIComponent(url.pathname.slice('/projects/'.length)));
      return f ? serveFile(res, f, url.searchParams.has('download')) : (res.writeHead(403), res.end());
    }
    const rel = url.pathname === '/' ? 'index.html' : decodeURIComponent(url.pathname.slice(1));
    const f = safeJoin(PUBLIC, rel);
    return f ? serveFile(res, f) : (res.writeHead(403), res.end());
  } catch (e) {
    console.error(e); send(res, 500, { error: e.message });
  }
}

// local · tunnel: 이 컴퓨터 안에서만 접속 가능 (IPv4 127.0.0.1 + IPv6 ::1). 터널 프로그램이 127.0.0.1 로 들어온다.
// api · demo: 호스팅 서버라서 HOST(기본 0.0.0.0)로 연다.
const boot = deploy.startupCheck();
for (const w of boot.warns) console.warn('  ⚠ ' + w);
if (boot.errs.length) { console.error('\n  ✗ 시작하지 않았습니다:\n    ' + boot.errs.join('\n    ') + '\n'); process.exit(1); }
const server = http.createServer(handle);
server.on('error', e => { console.error(e.code === 'EADDRINUSE' ? `\n  ✗ ${PORT}번 포트를 이미 쓰고 있습니다. 켜져 있는 소렉스튜디오 서버를 먼저 끄세요.\n` : e); process.exit(1); });
if (!deploy.cfg.host) {
  const server6 = http.createServer(handle);
  server6.on('error', () => { }); // IPv6가 꺼진 컴퓨터면 조용히 IPv4만 쓴다
  server6.listen(PORT, '::1');
}

server.listen(PORT, deploy.cfg.host || '127.0.0.1', () => {
  if (recovered) console.log(`  중단됐던 작업 ${recovered}개를 다시 대기열에 넣었습니다.`);
  console.log(`\n  소렉스튜디오 실행 중 [${deploy.MODE}] → http://localhost:${PORT}  (또는 http://127.0.0.1:${PORT})\n`);
  if (deploy.PUBLIC) console.log(`  공개 모드: 엔진 ${deploy.ENGINES.join(' · ')} · 접속 암호 ${deploy.cfg.password ? '사용' : '없음'} · 하루 모델 호출 ${deploy.cfg.dailyLimit}회\n`);
  // 처음 실행이면 예시 영상 2개를 로컬 엔진으로 만들어 둔다
  if (!db.load('videos').length && !db.load('jobs').length) {
    const demo = fs.readFileSync(path.join(__dirname, 'data', 'sample-script.txt'), 'utf8');
    createVideos({ title: '클로드코드 에이전트 구조', script: demo, styles: ['iconic', 'puplic'], engine: 'local', topic: 'auto', keyword: '' });
    if (!db.load('memory').length) {
      const mem = db.load('memory');
      mem.push(
        { id: db.uid('mem_'), title: '영상 편집 공통', summary: '반복 제거 · 의미 있는 문서 전달 보존 · 톤 연속성', rules: ['원화면에 없는 이해를 보탤 때만 B-roll을 사용하고 같은 의미를 반복하지 않는다.', '최신 사용자 삭제와 속도·컷 편집을 보존하고 이전 배치로 복구하지 않는다.', '1.5초 안에 반드시 새로운 움직임이 나타나게 한다.'], status: 'complete', version: 1, date: db.today(), createdAt: Date.now(), manual: true },
        { id: db.uid('mem_'), title: '모션 공통 제약', summary: '화면 텍스트·장면 번호 금지, 줌 1개 이상', rules: ['화면에 텍스트나 장면 번호를 넣지 않는다(흑백 인포그래픽 키워드 제외).', '장면마다 줌인·줌아웃 같은 공감각 요소를 하나 이상 넣는다.'], status: 'complete', version: 1, date: db.today(), createdAt: Date.now(), manual: true },
      );
      db.save('memory');
    }
    if (!db.load('ideas').length) {
      db.load('ideas').push({ id: db.uid('idea_'), title: 'MCP 연결 3분 정리', note: '유에스비 C 비유 → 커넥터 화면 → 안 쓰는 서버 끄기', topic: 'MCP', createdAt: Date.now(), date: db.today() });
      db.save('ideas');
    }
  }
});
