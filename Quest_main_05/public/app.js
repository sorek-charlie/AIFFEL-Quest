/* 소렉스튜디오 — 프런트엔드 (해시 라우팅 SPA, 프레임워크 없음) */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const api = async (url, opt = {}) => {
  const r = await fetch('/api' + url, { headers: { 'Content-Type': 'application/json' }, ...opt, body: opt.body ? JSON.stringify(opt.body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (r.status === 401) { location.href = '/login'; throw new Error('접속 암호가 필요합니다'); }
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
};
const toast = (msg) => { const t = $('#toast'); t.textContent = msg; t.hidden = false; clearTimeout(toast.t); toast.t = setTimeout(() => t.hidden = true, 2600); };
const sceneUrl = (v, c) => `/projects/${encodeURIComponent(v.folder)}/${c.file.split('/').map(encodeURIComponent).join('/')}`;
const fmt = s => { s = Math.max(0, s || 0); const m = Math.floor(s / 60); return `${String(m).padStart(2, '0')}:${(s % 60).toFixed(2).padStart(5, '0')}`; };
const mmss = s => { s = Math.round(s || 0); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
const ago = ts => { const d = (Date.now() - ts) / 1000; if (d < 60) return '방금'; if (d < 3600) return Math.floor(d / 60) + '분 전'; if (d < 86400) return Math.floor(d / 3600) + '시간 전'; return Math.floor(d / 86400) + '일 전'; };

const I = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
  play: '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M10 9l5 3-5 3z"/>',
  cal: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 16l-5-5-9 9"/>',
  pulse: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  layers: '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  book: '<path d="M6 3h12v18l-6-4-6 4z"/>',
  sliders: '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  brush: '<path d="M18.4 2.6a2 2 0 0 1 2.9 2.9L11 15.8 8.2 13z"/><path d="M7 14.5c-2 0-3.5 1.6-3.5 3.6 0 1.2-.6 2.1-1.5 2.4 1 .8 2.4 1 3.7 1 2.6 0 4.6-2 4.6-4.4z"/>',
};
const ic = (n, s = 18) => `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${I[n]}</svg>`;

const S = { state: null, videos: [], jobs: [], poll: null };

// ---------------- 테마 ----------------
function applyTheme() {
  const t = localStorage.theme || 'system';
  const dark = t === 'dark' || (t === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $$('#theme button').forEach(b => b.classList.toggle('on', b.dataset.t === t));
}
$$('#theme button').forEach(b => b.onclick = () => { localStorage.theme = b.dataset.t; applyTheme(); });
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', applyTheme);
applyTheme();

// ---------------- 내비게이션 ----------------
const NAV = [
  [null, [['#/', 'grid', '대시보드'], ['#/plan', 'bulb', '기획']]],
  ['영상', [['#/videos', 'play', '영상', 'videos'], ['#/today', 'cal', '오늘 만든 영상'], ['#/new', 'plus', '새 영상 만들기'], ['#/thumbs', 'image', '썸네일'], ['#/jobs', 'pulse', '작업', 'jobs']]],
  ['라이브러리', [['#/styles', 'layers', '스타일 · 기법'], ['#/images', 'image', '이미지 DB', 'images'], ['#/art', 'brush', '사진 → 그림', 'art'], ['#/history', 'clock', '이력'], ['#/memory', 'book', '편집 기억'], ['#/settings', 'sliders', '설정']]],
];
function renderNav() {
  const route = '#/' + (location.hash.slice(2).split('/')[0] || '');
  const active = route === '#/video' ? '#/videos' : route;
  $('#nav').innerHTML = NAV.map(([sec, items]) => (sec ? `<div class="nav-sec">${sec}</div>` : '') + items.map(([h, i, t, k]) => {
    let extra = '';
    if (k === 'videos' && S.state) extra = `<span class="cnt">${S.state.counts.videos}</span>`;
    if (k === 'jobs' && S.state && S.state.counts.jobs) extra = `<span class="live"></span>`;
    if (k === 'images' && S.state) extra = `<span class="cnt">${S.state.imageCount}</span>`;
    if (k === 'art' && S.state && S.state.counts.art) extra = `<span class="cnt">${S.state.counts.art}</span>`;
    return `<a class="nav-i ${active === h ? 'on' : ''}" href="${h}">${ic(i)}<span>${t}</span>${extra}</a>`;
  }).join('')).join('');
}

async function refreshState() {
  S.state = await api('/state'); renderNav();
  const d = S.state.deploy; // 공개 모드면 사이드바에 모드와 오늘 호출 수를 보여 준다
  if (d && d.public) $('.brand-t span').innerHTML = '<i class="dot"></i>' + esc(d.label) + (d.engines.length > 1 ? ` · 오늘 ${d.usedToday}/${d.dailyLimit}` : '');
}

// ---------------- 공통 조각 ----------------
function counts(v) {
  const c = { ok: 0, review: 0, fix: 0 };
  (v.clips || []).forEach(x => { c[x.status === 'ok' ? 'ok' : x.status === 'fix' ? 'fix' : 'review']++; });
  return c;
}
function coverClip(v) { return (v.clips || []).find(c => c.id === v.cover) || (v.clips || [])[Math.min(1, (v.clips || []).length - 1)]; }
function thumbHtml(v, opts = {}) {
  const c = coverClip(v);
  const inner = c ? `<iframe loading="lazy" src="${sceneUrl(v, c)}#still" tabindex="-1"></iframe>` : `<div class="empty">${v.status === 'working' ? '<div class="spin"></div>&nbsp; 만드는 중…' : v.status === 'failed' ? '실패' : '클립 없음'}</div>`;
  return `<div class="thumb">${inner}${c ? `<span class="badge">${v.clips.length} 클립</span>` : ''}${opts.state ? `<span class="state">${opts.state}</span>` : ''}</div>`;
}
function vcard(v) {
  const c = counts(v), n = (v.clips || []).length || 1;
  const pct = Math.round(((c.ok + c.review * 0.6) / n) * 100);
  const state = v.status === 'working' ? '작업 중' : v.status === 'failed' ? '실패' : (v.clips || []).some(x => x.verdict === 'WARN') ? '검증 경고' : v.fallback ? '로컬 엔진 대체' : '';
  return `<div class="vcard" onclick="location.hash='#/video/${v.id}'">${thumbHtml(v, { state })}
    <div class="date">${esc(v.date)} · ${esc(v.styleName)}</div><div class="title">${esc(v.title)}</div>
    <div class="prog"><i style="width:${v.status === 'working' ? 15 : pct}%"></i></div>
    <div class="stat">확정 ${c.ok} · 검토 ${c.review} · 수정 ${c.fix}</div></div>`;
}
function emptyBox(msg, btn = '') { return `<div class="empty-box">${msg}${btn ? `<div class="mt">${btn}</div>` : ''}</div>`; }

// ---------------- 페이지: 대시보드 ----------------
async function pageDashboard(el) {
  const [videos, jobs] = await Promise.all([api('/videos'), api('/jobs')]);
  const active = jobs.filter(j => ['queued', 'running'].includes(j.status));
  el.innerHTML = `
  <div class="head"><div><h1>오늘의 작업대</h1><p>보낸 요청이 지금 어디까지 왔는지 먼저 확인하세요.</p></div>
    <div class="actions"><a class="btn" href="#/jobs">작업 기록</a><a class="btn dark" href="#/new">${ic('plus', 16)} 새 영상 만들기</a></div></div>
  <div class="panel"><div class="now ${active.length ? 'live' : ''}"><span class="sdot"></span>지금 진행 중 ${active.length ? `<span class="chip or">${active.length}</span>` : ''}</div>
    ${active.length ? active.map(jobRow).join('') : `<div class="job"><span style="color:var(--green)">${ic('check', 20)}</span><div><b>진행 중인 요청이 없습니다</b><div class="mute small" style="margin-top:6px">영상 화면의 「AI에게 수정 요청」이나 새 영상 만들기를 보내면 여기에 실시간으로 나타납니다.</div></div></div>`}
  </div>
  <div class="between mt2 mb"><h2 style="margin:0">최근 영상</h2><div class="row"><a class="link" href="#/today">오늘 만든 영상</a>&nbsp;&nbsp;<a class="link" href="#/videos">전체 영상 →</a></div></div>
  ${videos.length ? `<div class="vgrid">${videos.filter(v => !v.archived).slice(0, 12).map(vcard).join('')}</div>` : emptyBox('아직 만든 영상이 없습니다.', '<a class="btn dark" href="#/new">새 영상 만들기</a>')}`;
  $$('[data-cancel]', el).forEach(b => b.onclick = async e => { e.stopPropagation(); await api(`/jobs/${b.dataset.cancel}/cancel`, { method: 'POST' }); toast('취소했습니다'); route(); });
  if (active.length) schedulePoll(2000);
}
function jobRow(j) {
  const last = (j.logs || []).slice(-3).join('\n');
  return `<div class="job">${j.status === 'running' ? '<div class="spin"></div>' : `<span class="sdot" style="background:var(--amber);margin-top:6px"></span>`}
    <div class="grow"><div class="between"><b>${esc(j.title)}</b><span class="row"><span class="chip ${j.status === 'running' ? 'or' : ''}">${j.status === 'running' ? '진행 중' : '대기'}</span><button class="btn sm" data-cancel="${j.id}">취소</button></span></div>
    <div class="log">${esc(last || '대기열에서 기다리는 중…')}</div></div></div>`;
}

// ---------------- 페이지: 영상 (주제 폴더) ----------------
async function pageVideos(el, opts = {}) {
  const [videos, st] = [await api('/videos'), S.state];
  const q = S.vq || (S.vq = { text: '', date: 'all', sort: 'new', keep: 'active', topic: null });
  const today = st.today;
  let list = videos.filter(v => q.keep === 'all' ? true : q.keep === 'archived' ? v.archived : !v.archived);
  if (opts.today) list = videos.filter(v => v.date === today);
  if (q.text) { const t = q.text.toLowerCase(); list = list.filter(v => (v.title + v.folder + (v.request || '') + (v.keyword || '') + (v.clips || []).map(c => c.paragraph + c.title).join(' ')).toLowerCase().includes(t)); }
  if (q.date === 'today') list = list.filter(v => v.date === today);
  if (q.date === 'week') list = list.filter(v => Date.now() - v.createdAt < 7 * 864e5);
  if (q.sort === 'old') list = [...list].reverse();
  if (q.sort === 'title') list = [...list].sort((a, b) => a.title.localeCompare(b.title));

  if (opts.today) {
    el.innerHTML = `<div class="head"><div><h1>오늘 만든 영상</h1><p>${today} · ${list.length}편</p></div><div class="actions"><a class="btn dark" href="#/new">${ic('plus', 16)} 새 영상 만들기</a></div></div>
      ${list.length ? `<div class="vgrid">${list.map(vcard).join('')}</div>` : emptyBox('오늘 만든 영상이 없습니다.', '<a class="btn dark" href="#/new">새 영상 만들기</a>')}`;
    return;
  }
  // 같은 제목끼리 묶음 (스타일 변형)
  const groups = {};
  list.forEach(v => { const k = v.date + '|' + v.title; (groups[k] = groups[k] || []).push(v); });
  const gArr = Object.entries(groups).slice(0, 8);
  const topics = st.topics;
  const tStat = t => { const vs = list.filter(v => v.topic === t); return { n: vs.length, g: new Set(vs.map(v => v.title)).size }; };
  const shown = q.topic ? list.filter(v => v.topic === q.topic) : list;

  el.innerHTML = `
  <div class="head"><div><h1>영상</h1><p>만든 모션은 모두 이곳에 백업됩니다. 주제 폴더로 묶고, 검색하고, 다시 엽니다.</p></div><div class="actions"><a class="btn dark" href="#/new">${ic('plus', 16)} 새 영상 만들기</a></div></div>
  <h2>최근 묶음</h2>
  ${gArr.length ? `<div class="vgrid" style="grid-template-columns:repeat(auto-fill,minmax(330px,1fr))">${gArr.map(([k, vs]) => `<div class="group"><div class="mute small">${esc(vs[0].date)}</div><div class="gt">${esc(vs[0].date.slice(5).replace('-', ''))}-${esc(vs[0].title)}</div>
    ${vs.map(v => { const c = coverClip(v); return `<div class="var" onclick="location.hash='#/video/${v.id}'"><div class="mini">${c ? `<iframe loading="lazy" src="${sceneUrl(v, c)}#still"></iframe>` : ''}</div><div><b>${esc(v.styleName)}</b><div class="mute small" style="margin-top:6px">${esc(v.model || '모델 기록 없음')} · ${(v.clips || []).length}클립</div></div></div>`; }).join('')}</div>`).join('')}</div>` : emptyBox('영상이 없습니다.')}
  <div class="row mt2" style="align-items:flex-end;gap:14px">
    <div class="grow"><label class="lb" style="margin-top:0">제목·원고·요청 검색</label><input class="inp" id="q" placeholder="제목, 원고 내용, 추가 지시, 키워드…" value="${esc(q.text)}"></div>
    <div style="width:240px"><label class="lb" style="margin-top:0">생성 날짜</label><select class="inp" id="qd"><option value="all">전체 날짜</option><option value="today">오늘</option><option value="week">최근 7일</option></select></div>
    <div style="width:220px"><label class="lb" style="margin-top:0">정렬</label><select class="inp" id="qs"><option value="new">최신순</option><option value="old">오래된순</option><option value="title">제목순</option></select></div>
    <div style="width:240px"><label class="lb" style="margin-top:0">보관 상태</label><select class="inp" id="qk"><option value="active">작업 중인 영상</option><option value="archived">보관한 영상</option><option value="all">전체</option></select></div>
    <button class="btn" id="qr">초기화</button></div>
  <div class="between mt mb"><span class="mute small">주제 ${topics.length}개 · ${list.length}편 / 전체 ${videos.length}편</span><span class="mute small">폴더 이름·실제 생성 날짜로 검색 · 스타일과 모델 표시 · 주제는 목록에서 바로 변경</span></div>
  <div class="tgrid">${topics.map(t => { const s = tStat(t); return `<div class="tcard ${q.topic === t ? 'on' : ''}"><div class="nm" data-topic="${esc(t)}"><span>${esc(t)}</span><span class="mute">›</span></div>
    <div class="ct">${s.g}묶음 · 영상 ${s.n}편</div>${t === 'temp' ? '<div class="mute small">분류 안 된 영상이 모이는 칸</div>' : `<div class="row"><button class="btn sm" data-ren="${esc(t)}">이름 바꾸기</button><button class="btn sm danger" data-del="${esc(t)}">삭제</button></div>`}</div>`; }).join('')}
    <div class="tcard" style="border-style:dashed"><div class="mute small mb">새 주제 폴더</div><div class="row"><input class="inp" id="nt" placeholder="예: 클로드코드" style="padding:9px 12px"><button class="btn dark sm" id="nta">${ic('plus', 14)} 추가</button></div></div></div>
  <div class="between mt2 mb"><h2 style="margin:0">${q.topic ? esc(q.topic) + ' 영상' : '전체 영상'} <span class="chip">${shown.length}</span></h2>${q.topic ? '<button class="link" id="tclear">주제 필터 해제</button>' : ''}</div>
  ${shown.length ? `<div class="vgrid">${shown.map(v => `<div>${vcard(v)}<div class="row mt" style="margin-top:8px"><select class="inp" data-vt="${v.id}" style="padding:8px 10px;font-size:13.5px">${topics.map(t => `<option ${t === v.topic ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select><button class="btn sm" data-arch="${v.id}">${v.archived ? '꺼내기' : '보관'}</button><button class="btn sm danger" data-vdel="${v.id}">삭제</button></div></div>`).join('')}</div>` : emptyBox('조건에 맞는 영상이 없습니다.')}`;

  $('#qd').value = q.date; $('#qs').value = q.sort; $('#qk').value = q.keep;
  let tmr; $('#q').oninput = e => { clearTimeout(tmr); tmr = setTimeout(() => { q.text = e.target.value; pageVideos(el).then(() => { const i = $('#q'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }); }, 350); };
  $('#qd').onchange = e => { q.date = e.target.value; pageVideos(el); };
  $('#qs').onchange = e => { q.sort = e.target.value; pageVideos(el); };
  $('#qk').onchange = e => { q.keep = e.target.value; pageVideos(el); };
  $('#qr').onclick = () => { S.vq = null; pageVideos(el); };
  $$('[data-topic]', el).forEach(b => b.onclick = () => { q.topic = q.topic === b.dataset.topic ? null : b.dataset.topic; pageVideos(el); });
  if ($('#tclear')) $('#tclear').onclick = () => { q.topic = null; pageVideos(el); };
  $('#nta').onclick = async () => { const n = $('#nt').value.trim(); if (!n) return; await api('/topics', { method: 'POST', body: { name: n } }); await refreshState(); pageVideos(el); };
  $$('[data-ren]', el).forEach(b => b.onclick = async () => { const to = prompt('새 이름', b.dataset.ren); if (!to) return; await api('/topics', { method: 'PATCH', body: { from: b.dataset.ren, to } }); await refreshState(); pageVideos(el); });
  $$('[data-del]', el).forEach(b => b.onclick = async () => { if (!confirm(`'${b.dataset.del}' 주제를 삭제할까요? 영상은 temp로 옮겨집니다.`)) return; await api('/topics/' + encodeURIComponent(b.dataset.del), { method: 'DELETE' }); await refreshState(); pageVideos(el); });
  $$('[data-vt]', el).forEach(s => s.onchange = async () => { await api('/videos/' + s.dataset.vt, { method: 'PATCH', body: { topic: s.value } }); toast('주제를 바꿨습니다'); pageVideos(el); });
  $$('[data-arch]', el).forEach(b => b.onclick = async () => { const v = videos.find(x => x.id === b.dataset.arch); await api('/videos/' + v.id, { method: 'PATCH', body: { archived: !v.archived } }); await refreshState(); pageVideos(el); });
  $$('[data-vdel]', el).forEach(b => b.onclick = async () => { if (!confirm('목록에서 삭제할까요? 파일은 남고, 이력 > 삭제한 항목에서 되살릴 수 있습니다.')) return; await api('/videos/' + b.dataset.vdel, { method: 'DELETE' }); await refreshState(); pageVideos(el); });
}

// ---------------- 페이지: 새 영상 만들기 ----------------
async function pageNew(el) {
  const st = S.state, set = st.settings;
  const pre = JSON.parse(sessionStorage.prefill || '{}'); delete sessionStorage.prefill;
  const f = S.newForm || (S.newForm = { mode: 'script', title: '', styles: ['mono', 'pastel', 'puplic'], topic: 'auto', startPct: '', endPct: '', script: '', guide: '', extra: '', engine: set.engine, model: set.model, timing: 'est', keyword: '', purpose: 'broll', emphasis: ['hook'], shorts: false, icon3d: false, useImages: true, codex: false, sceneLen: 'auto' });
  Object.assign(f, pre);
  const STY = st.styles;
  el.innerHTML = `
  <div class="head"><div><h1>새 영상 만들기</h1><p>원고로 모션을 만들거나, 원본 영상을 전달하고 설명이 필요한 구간에 B-roll을 보완합니다. 진행 상황과 렌더 검수 결과는 '작업' 페이지에서 확인할 수 있습니다.</p></div></div>
  <div class="newgrid"><div>
    <label class="lb" style="margin-top:0">작업 방식</label>
    <select class="inp" id="f-mode"><option value="script">원고로 모션 만들기</option><option value="broll">원본 영상 설명 구간에 B-roll 보완 (원고 기준)</option></select>
    <label class="lb">제목</label><input class="inp" id="f-title" placeholder="예: 클로드코드 스킬 추천" value="${esc(f.title)}">
    <div class="hint">폴더 이름은 오늘 날짜 + 제목(공백→하이픈)으로 만들어집니다.</div>
    <label class="lb">스타일 — 여러 개 고르면 각 스타일의 표현으로 영상을 따로 만듭니다</label>
    <div class="styles">${Object.entries(STY).map(([k, s]) => `<div class="scard ${f.styles.includes(k) ? 'on' : ''}" data-sty="${k}"><b>${esc(s.name)}</b><p>${esc(s.desc)}</p><span class="box"></span></div>`).join('')}</div>
    <div class="hint" id="f-stylehint"></div>
    <label class="lb">주제</label><select class="inp" id="f-topic"><option value="auto">제목에서 자동 분류</option>${st.topics.map(t => `<option>${esc(t)}</option>`).join('')}</select>
    <label class="lb">전체 영상에서 이 원고의 위치 (%)</label>
    <div class="row"><input class="inp" id="f-sp" placeholder="시작 %" value="${esc(f.startPct)}"><span class="mute">~</span><input class="inp" id="f-ep" placeholder="끝 %" value="${esc(f.endPct)}"></div>
    <div class="hint">예: 35~50 → 목록 제목 앞에 [35~50%] 표시. 전체 원고는 0~100. 영상 화면에는 표시하지 않습니다.</div>
    <label class="lb">원고</label><textarea class="inp" id="f-script" rows="12" placeholder="대본을 그대로 붙여넣으세요. 문단이 씬 경계가 됩니다.">${esc(f.script)}</textarea>
    <label class="lb">모션그래픽 가이드 (선택)</label><textarea class="inp" id="f-guide" rows="4" placeholder="장면별 연출 아이디어를 붙여넣으세요. 예:\n- 도입: 서버 아이콘 5개가 하나씩 쌓이며 토큰 숫자가 올라감\n- P 파트: 좌우 비교 (MCP 있음/없음)">${esc(f.guide)}</textarea>
    <div class="hint">참고용입니다 — 에이전트가 원고와 대조해 더 적합한 연출이 있다고 판단하면 바꿀 수 있습니다(자율). 원고 칸에는 대본만 넣으세요.</div>
    <label class="lb">추가 지시 (선택)</label><textarea class="inp" id="f-extra" rows="3" placeholder="예: 3분 안에, 쇼츠 위주로, 두 번째 문단은 매치컷으로">${esc(f.extra)}</textarea>
  </div>
  <div class="sidebox">
    <label class="lb">실행 엔진</label><select class="inp" id="f-engine"><option value="claude">Claude Code</option><option value="codex">Codex</option><option value="local">로컬 엔진 (규칙 기반 · 오프라인)</option></select>
    <label class="lb">계정</label><select class="inp" id="f-account"></select><div id="f-acct" style="margin-top:8px"></div>
    <label class="lb">모델</label><select class="inp" id="f-model"></select>
    <div class="hint">${st.claude.available ? `설치된 Claude Code 로그인 사용 · ${esc(st.claude.version)}` : '⚠ claude 명령을 찾지 못했습니다. 로컬 엔진으로 자동 전환됩니다. (설정에서 경로 지정)'} · 현재 대시보드는 도구 권한 없이 텍스트 생성 모드로 실행합니다.</div>
    <div class="est"><div class="mute small">원고 길이 예상</div><div class="big" id="f-est">0:00</div><div class="mute small" id="f-est2">0자 · ${set.charsPerSec}자/초 기준 · 씬 0개</div></div>
    <label class="lb">타이밍</label><select class="inp" id="f-timing"><option value="est">원고에서 추정 (${set.charsPerSec}자/초)</option></select>
    <label class="lb">맥북 UI 표시 키워드</label><input class="inp" id="f-kw" placeholder="예: 서브에이전트 활용" value="${esc(f.keyword)}">
    <div class="hint">흑백 인포그래픽 전용. 입력한 문구를 그대로 표시합니다. 비우면 표시하지 않으며 제목에서 자동 생성하지 않습니다.</div>
    <label class="lb">연출 자동 설계</label><div class="hint" style="margin-top:0">원고만 넣으면 Claude가 구독자가 이해해야 할 핵심, 시선의 순서, 읽기 시간을 판단해 장면과 모션을 구성합니다.</div>
    <label class="lb">용도</label><select class="inp" id="f-purpose"><option value="broll">유튜브 B-roll 클립 세트 (기본) — 발화 타임코드에 맞춘 클립</option><option value="full">한 편짜리 설명 영상</option><option value="ppt">강의 슬라이드용 모션</option></select>
    <label class="lb">강조</label>
    <label class="cb"><input type="checkbox" id="f-hook" ${f.emphasis.includes('hook') ? 'checked' : ''}>도입부 후킹 강화 (첫 60~75초 밀도·인터랙션 최고)</label>
    <label class="cb"><input type="checkbox" id="f-brand" ${f.emphasis.includes('brand') ? 'checked' : ''}>브랜드 UI 자산 사용 (클로드 모델 타일·가격표·GPT 카드·칩)</label>
    <label class="lb">출력</label><label class="cb"><input type="checkbox" id="f-shorts" ${f.shorts ? 'checked' : ''}>쇼츠 9:16 함께 <span class="mute small">(요청으로 기록)</span></label>
    <label class="lb">이미지 (말을 이미지로)</label>
    <label class="cb"><input type="checkbox" id="f-img" ${f.useImages ? 'checked' : ''}>이미지 DB에서 원고에 맞는 이미지 찾아 넣기 <span class="mute small">(${st.imageCount}장)</span></label>
    <label class="cb"><input type="checkbox" id="f-3d" ${f.codex ? 'checked' : ''} ${st.codex.available ? '' : 'disabled'}>맞는 이미지가 없으면 Codex로 새 이미지 생성 <span class="mute small">(장면당 약 1분${st.codex.available ? '' : ' · codex 없음'})</span></label>
    <div class="hint">에이전트가 장면마다 사진이 필요한지 판단하고, 이미지 DB(주제별 폴더)에서 고릅니다. 같은 이미지는 한 영상에서 반복하지 않으며, 출처는 결과 폴더의 credits.txt에 남습니다.</div>
    <label class="lb">씬 길이</label><select class="inp" id="f-len"><option value="auto">자동 (설명량·발화·읽기 시간)</option><option value="3">3초</option><option value="5">5초</option><option value="8">8초</option><option value="12">12초</option></select>
    <button class="btn dark submit" id="f-go"></button>
    <div class="hint">선택한 엔진과 모델로 파일을 만들고 렌더합니다. 중간에 멈추려면 작업 페이지에서 '취소'.</div>
  </div></div>`;
  const allowed = (S.state.deploy || {}).engines; // 공개 모드: 쓸 수 있는 엔진만 남긴다
  if (allowed) { $$('#f-engine option').forEach(o => { if (!allowed.includes(o.value)) o.remove(); }); if (!allowed.includes(f.engine)) f.engine = allowed[0]; }
  $('#f-mode').value = f.mode; $('#f-topic').value = f.topic; $('#f-engine').value = f.engine;
  const fillModels = () => {
    const eng = $('#f-engine').value, cm = (S.state.settings?.codexModel || '');
    const opts = eng === 'codex' ? [['', cm ? `codex 설정 모델 (${cm})` : 'codex 기본 모델']] : eng === 'local' ? [['', '— (모델 없음)']] : [['opus', 'OPUS'], ['sonnet', 'SONNET'], ['haiku', 'HAIKU']];
    $('#f-model').innerHTML = opts.map(([v, t]) => `<option value="${v}">${t}</option>`).join('');
    $('#f-model').value = opts.some(o => o[0] === f.model) ? f.model : opts[0][0];
    $('#f-model').disabled = eng !== 'claude';
  };
  const accs = (S.state.accounts || {}).list || [];
  $('#f-account').innerHTML = accs.map(a => `<option value="${esc(a.email)}">${esc(a.email)}${a.email === S.state.accounts.current ? ' (기본)' : ''}</option>`).join('') || '<option value="">등록된 계정 없음</option>';
  if (!f.account || !accs.some(a => a.email === f.account)) f.account = (S.state.accounts || {}).current || '';
  $('#f-account').value = f.account;
  const showAcct = () => {
    f.account = $('#f-account').value; $('#f-account').disabled = $('#f-engine').value === 'local';
    $('#f-acct').innerHTML = acctLine(f.account, $('#f-engine').value);
    const b = $('#f-acct .acct-re'); if (b) b.onclick = () => { b.textContent = '확인 중…'; refreshAccounts(showAcct); };
  };
  $('#f-account').addEventListener('change', showAcct);
  fillModels(); showAcct();
  $('#f-engine').addEventListener('change', showAcct);
  $('#f-engine').addEventListener('change', () => { if ($('#f-engine').value === 'claude' && !f.model) f.model = S.state.settings?.model || 'opus'; fillModels(); }); $('#f-purpose').value = f.purpose; $('#f-len').value = String(f.sceneLen);
  const sync = () => {
    f.mode = $('#f-mode').value; f.title = $('#f-title').value; f.topic = $('#f-topic').value; f.startPct = $('#f-sp').value; f.endPct = $('#f-ep').value;
    f.script = $('#f-script').value; f.guide = $('#f-guide').value; f.extra = $('#f-extra').value; f.engine = $('#f-engine').value; f.model = $('#f-model').value;
    f.keyword = $('#f-kw').value; f.purpose = $('#f-purpose').value; f.shorts = $('#f-shorts').checked; f.codex = $('#f-3d').checked; f.useImages = $('#f-img').checked; f.sceneLen = $('#f-len').value;
    f.emphasis = [$('#f-hook').checked && 'hook', $('#f-brand').checked && 'brand'].filter(Boolean);
    const chars = f.script.replace(/\s/g, '').length;
    let paras = f.script.split(/\n\s*\n/).map(s => s.trim()).filter(Boolean);
    if (paras.length <= 1) paras = f.script.split(/\n/).map(s => s.trim()).filter(Boolean);
    $('#f-est').textContent = mmss(chars / set.charsPerSec);
    $('#f-est2').textContent = `${chars}자 · ${set.charsPerSec}자/초 기준 · 씬 ${paras.length}개`;
    const names = f.styles.map(k => STY[k].name);
    $('#f-go').innerHTML = `▶&nbsp; ${f.styles.length > 1 ? `${f.styles.length}개 스타일 동시에 만들기 (${names.join(' · ')})` : f.styles.length ? `${names[0]} 스타일로 만들기` : '스타일을 하나 이상 고르세요'}`;
    $('#f-go').disabled = !f.styles.length;
    const slug = (f.title.trim() || '제목').replace(/\s+/g, '-');
    $('#f-stylehint').textContent = f.styles.length > 1 ? `${f.styles.length}개 동시 제작 — 폴더는 "${f.styles.map(k => slug + '-' + STY[k].name.replace(/\s/g, '')).join(' / ')}"로 나뉩니다. 단순화한 문서·작은 화면을 순차 공개하고 묶음·분기·추출로 관계를 설명합니다.` : '';
  };
  $$('input,select,textarea', el).forEach(i => i.addEventListener('input', sync));
  $$('[data-sty]', el).forEach(c => c.onclick = () => { const k = c.dataset.sty; f.styles = f.styles.includes(k) ? f.styles.filter(x => x !== k) : [...f.styles, k]; c.classList.toggle('on'); sync(); });
  sync();
  $('#f-go').onclick = async () => {
    sync();
    if (!f.script.trim()) return toast('원고를 붙여 넣어 주세요.');
    if (f.codex && !confirm('맞는 이미지가 없으면 Codex가 새 이미지를 만들어 imagedb/Codex생성/ 에 저장합니다.\nCodex(ChatGPT 로그인) 사용량이 들고 장면마다 1분쯤 걸립니다. 이 옵션을 켠 채로 만들까요?')) return;
    $('#f-go').disabled = true;
    try {
      const sp = parseFloat(f.startPct);
      const made = await api('/videos', { method: 'POST', body: { ...f, confirmCodex: !!f.codex, startSec: 0, startPct: isNaN(sp) ? '' : sp, extra: [f.extra, f.shorts && '쇼츠 9:16도 함께 필요'].filter(Boolean).join(' / ') } });
      S.newForm = null;
      toast(`${made.length}개 영상 작업을 시작했습니다`);
      await refreshState();
      location.hash = '#/';
    } catch (e) { toast(e.message); $('#f-go').disabled = false; }
  };
}

// ---------------- 페이지: 영상 상세 + 플레이어 ----------------
async function pageVideo(el, id, clipId) {
  let v = await api('/videos/' + id);
  const sel = clipId || S.clipSel?.[id] || 'all';
  const clips = v.clips || [];
  const cur = sel === 'all' ? null : clips.find(c => c.id === sel);
  const tab = S.vtab || 'board';
  const c = counts(v);
  const total = Math.max(v.totalSec || 0, ...clips.map(x => x.at + x.duration), 1);
  const span = Math.max(60, Math.ceil(total / 60) * 60);
  const pct = v.startPct !== '' && v.startPct != null ? `[${v.startPct}~${v.endPct || ''}%] ` : '';
  el.innerHTML = `
  <div class="vhead"><a class="link" href="#/videos">← 영상</a><h1 style="margin:14px 0 8px">${pct}${esc(v.title)}</h1>
    <div class="row wrap"><span class="chip">${esc(v.styleName)}</span><span class="chip ${v.status === 'done' ? 'gr' : v.status === 'working' ? 'or' : 'rd'}">${{ done: '렌더 완료', working: '작업 중', failed: '실패', cancelled: '취소됨' }[v.status] || v.status}</span><span class="chip">${esc(v.topic)}</span><span class="mute small">${esc(v.date)} · ${esc(v.model || '')} · ${ago(v.updatedAt)} 렌더</span></div>
    <div class="mute small" style="margin-top:10px">편집 폴더: projects/${esc(v.folder)}</div>
    <div class="toolbar"><button class="btn sm" data-act="open">Finder에서 열기</button><button class="btn sm" data-act="scenes">장면 폴더 열기</button><button class="btn sm" data-act="copy">편집 폴더 경로 복사</button><button class="btn sm" data-act="rerender">렌더 다시</button><button class="btn sm" data-act="archive">${v.archived ? '보관 해제' : '보관'}</button><button class="btn sm dark" data-act="reviseAll">AI에게 수정 요청</button></div></div>
  <div class="panel mt"><h3>요청 내용</h3><div class="mute small">${esc(v.request || '요청 기록 없음')}${v.keyword ? ` · 키워드 "${esc(v.keyword)}"` : ''}</div>
    <details class="mt"><summary class="mute small" style="cursor:pointer">▸ 전체 영상 기준 원고 위치 이력</summary><div class="small mt">${clips.map(x => `${mmss(x.at)} — ${esc(x.paragraph?.slice(0, 80) || '')}`).join('<br>') || '없음'}</div></details></div>
  <div class="pills mt">${[['board', '클립 보드', clips.length], ['script', '원고', 1], ['ref', '레퍼런스', clips.length], ['meta', '메타·검증', clips.length], ['readme', 'README', '']].map(([k, t, n]) => `<button class="pill ${tab === k ? 'on' : ''}" data-tab="${k}">${t}<span class="n">${n}</span></button>`).join('')}</div>
  <div id="tabbody"></div>`;

  const body = $('#tabbody');
  if (tab === 'script') {
    const txt = await fetch(`/projects/${encodeURIComponent(v.folder)}/${encodeURIComponent('원고.txt')}`).then(r => r.ok ? r.text() : '');
    body.innerHTML = `<pre class="code mt" style="max-height:none;font-size:15px;line-height:1.8;font-family:var(--font)">${esc(txt)}</pre>`;
  } else if (tab === 'ref') {
    body.innerHTML = `<div class="mt">${clips.map(x => `<div class="panel mb"><b>${esc(x.id)}</b><div class="mute small mt">${esc(x.paragraph)}</div><div class="small mt">연출: ${esc(x.spec.layout)} · 아이콘 ${esc((x.spec.icons || []).join(', '))} · 줌 ${esc(x.spec.zoom)} ${x.spec.imageQuery ? '· 이미지 검색어 "' + esc(x.spec.imageQuery) + '"' : ''} ${x.spec.note ? '· ' + esc(x.spec.note) : ''}</div>
      ${(x.images || []).length ? `<div class="row wrap mt">${x.images.map(im => `<a href="${esc(im.landingUrl || im.url)}" target="_blank" title="${esc(im.title)} · ${esc(im.creator)} · ${esc(im.license)}" style="display:block;width:150px"><img src="${esc(im.url)}" style="width:150px;height:96px;object-fit:cover;border-radius:8px;display:block"><div class="tiny mute" style="margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${im.kind === 'codex' ? 'Codex 생성' : esc(String(im.license).toUpperCase()) + ' · ' + esc(im.creator)}</div></a>`).join('')}</div>` : ''}</div>`).join('')}</div>`;
  } else if (tab === 'meta') {
    body.innerHTML = `<div class="mt">${clips.map(x => `<div class="panel mb"><div class="between"><b>${esc(x.id)}</b><span class="chip ${x.verdict === 'PASS' ? 'gr' : 'or'}">${x.verdict}</span></div><div class="checks">${(x.checks || []).map(k => `<span class="chip ${k.ok ? 'gr' : 'rd'}">${k.ok ? '✓' : '✗'} ${esc(k.label)} · ${esc(k.detail)}</span>`).join('')}</div></div>`).join('')}</div>`;
  } else if (tab === 'readme') {
    body.innerHTML = `<div class="panel mt small" style="line-height:1.8">이 폴더 구조<br><code>projects/${esc(v.folder)}/</code><br>├ <code>원고.txt</code> — 붙여 넣은 원고<br>├ <code>meta.json</code> — 장면 명세·검증 결과·상태<br>├ <code>scenes/NN_분-초_제목.html</code> — 장면별 모션 클립 (브라우저에서 바로 재생)<br>└ <code>versions/</code> — 수정 전 버전 (코드 되돌리기용)<br><br>클립을 영상으로 쓰려면 화면 녹화(예: OBS)로 1920×1080 녹화하거나, 클립 HTML을 편집 프로그램의 브라우저 소스로 불러오세요.</div>`;
  } else {
    body.innerHTML = `
    <div class="tl mt"><div class="between mute small"><span>영상 안 위치 · 클릭하면 이동</span><span>${fmt(0).slice(0, 5)} – ${mmss(total)}</span></div>
      <div class="track"><div class="ticks">${Array.from({ length: Math.min(8, span / 60 + 1) }, (_, i) => { const t = i * span / Math.min(7, span / 60); return t <= span ? `<span style="left:${t / span * 100}%">${mmss(t)}</span>` : ''; }).join('')}</div><div class="rail"></div>
      ${clips.map((x, i) => `<span class="mk ${x.id === sel ? 'on' : ''}" data-clip="${x.id}" style="left:${x.at / span * 100}%" title="${esc(x.id)}">${i % Math.ceil(clips.length / 12) === 0 ? `<em>${String(i + 1).padStart(2, '0')}</em>` : ''}</span>`).join('')}</div></div>
    <div class="detail">
      <div class="clist"><div class="lbl"><span>전체</span><span>1</span></div>
        <div class="citem ${sel === 'all' ? 'on' : ''}" data-clip="all"><span class="sdot" style="background:var(--orange)"></span><div class="mini">${clips[0] ? `<iframe loading="lazy" src="${sceneUrl(v, coverClip(v))}#still"></iframe>` : ''}</div><div><div class="nm">${esc(v.folder.split('_').slice(1).join('_'))}</div><div class="sz">${(v.duration || 0).toFixed(1)}s · ${(clips.reduce((a, x) => a + x.size, 0) / 1024).toFixed(0)} KB</div></div></div>
        <div class="lbl"><span>장면별</span><span>${clips.length}</span></div>
        ${clips.map(x => `<div class="citem ${x.id === sel ? 'on' : ''}" data-clip="${x.id}"><span class="sdot" style="background:${x.status === 'ok' ? 'var(--green)' : x.status === 'fix' ? 'var(--red)' : 'var(--orange)'}"></span><div class="mini"><iframe loading="lazy" src="${sceneUrl(v, x)}#still"></iframe></div><div style="min-width:0"><div class="nm">${esc(x.id)}</div><div class="sz">${x.duration}s · ${(x.size / 1024).toFixed(0)} KB ${x.version > 1 ? `· v${x.version}` : ''} ${x.verdict === 'WARN' ? '· ⚠' : ''}</div></div><span class="at">${mmss(x.at).padStart(5, '0')}</span></div>`).join('')}
        ${v.status === 'working' ? '<div class="job"><div class="spin"></div><div class="small">장면을 만드는 중입니다…</div></div>' : ''}
      </div>
      <div>${clips.length ? `
        <div class="player" id="player"><iframe id="pf"></iframe><div class="pbar"><button id="pp">❚❚</button><span class="small" id="pt">0:00 / 0:00</span><input type="range" id="ps" min="0" max="1000" value="0"></div></div>
        <div class="ctrl">${[0.5, 0.75, 1, 1.25, 1.5, 2].map(r => `<button data-rate="${r}" class="${r === (S.rate || 1) ? 'on' : ''}">${r}×</button>`).join('')}<span class="sep"></span><button data-step="-1">◁ 1f</button><button data-step="1">1f ▷</button><span class="sep"></span><button data-loop class="${S.loop ? 'on' : ''}">⟲ 반복</button><button data-first>⏮ 처음</button><span class="time" id="ptime">00:00.00 / 00:00.00</span></div>
        <div class="cinfo"><div><h2 style="font-size:24px;margin-bottom:8px">${esc(cur ? cur.id : v.folder.split('_').slice(1).join('_'))}</h2>
          <div class="mute small">${cur ? `${cur.duration}s · 장면 · ${esc(v.folder)}/${esc(cur.file)}` : `${(v.duration || 0).toFixed(1)}s · 전체 · 장면 ${clips.length}개 연속 재생`}</div>
          <div class="row wrap mt" style="margin-top:12px"><span class="chip">${cur ? '장면' : '전체'}</span><span class="chip">${ago(v.updatedAt)} 렌더</span>${cur ? `<span class="chip ${cur.verdict === 'PASS' ? 'gr' : 'or'}">검증 ${cur.verdict}</span><span class="chip">v${cur.version}</span>` : ''}</div>
          ${cur ? `<div class="toolbar"><button class="btn sm" data-c="revise">AI에게 이 클립 수정 요청</button><button class="btn sm" data-c="open">Finder에서 보기</button><a class="btn sm" href="${sceneUrl(v, cur)}?download">원본 다운로드</a><button class="btn sm" data-c="revert" ${(cur.history || []).length ? '' : 'disabled'}>↶ 코드 되돌리기</button><a class="btn sm" target="_blank" href="${sceneUrl(v, cur)}">새 창</a></div>
          <div class="mute small mt">원고: ${esc(cur.paragraph)}</div>` : '<div class="mute small mt">왼쪽에서 장면을 고르면 상태·메모·수정 요청을 남길 수 있습니다.</div>'}
        </div>
        <div>${cur ? `<div class="seg">${[['ok', '확정', 'var(--green)'], ['review', '검토중', 'var(--orange)'], ['fix', '수정', 'var(--red)']].map(([k, t, col]) => `<button data-st="${k}" class="${cur.status === k ? 'on' : ''}"><span class="sdot" style="background:${col}"></span>${t}</button>`).join('')}</div>
          <textarea class="inp mt" id="memo" rows="5" placeholder="고칠 점, 느낌, 타이밍 메모...">${esc(cur.memo)}</textarea>
          <div class="between mt"><button class="btn sm" data-nav="-1">← 이전</button><span class="mute tiny">메모는 자동 저장 · 수정 요청 시 편집 기억에 남습니다</span><button class="btn sm" data-nav="1">다음 →</button></div>` : `<div class="soft"><div class="small">확정 ${c.ok} · 검토 ${c.review} · 수정 ${c.fix}</div><div class="prog"><i style="width:${Math.round(c.ok / Math.max(1, clips.length) * 100)}%;background:var(--green)"></i></div></div>`}</div></div>` : emptyBox(v.status === 'working' ? '<div class="row" style="justify-content:center"><div class="spin"></div>&nbsp; 장면을 만드는 중입니다. 잠시 후 자동으로 나타납니다.</div>' : '클립이 없습니다.')}
      </div></div>`;
  }

  // 이벤트
  $$('[data-tab]', el).forEach(b => b.onclick = () => { S.vtab = b.dataset.tab; pageVideo(el, id, sel === 'all' ? null : sel); });
  $$('[data-clip]', el).forEach(b => b.onclick = () => { (S.clipSel = S.clipSel || {})[id] = b.dataset.clip; pageVideo(el, id, b.dataset.clip); });
  $$('[data-act]', el).forEach(b => b.onclick = async () => {
    const a = b.dataset.act;
    if (a === 'open' || a === 'scenes') { await api(`/videos/${id}/open${a === 'scenes' ? '/scenes' : ''}`, { method: 'POST' }); toast('폴더를 열었습니다'); }
    if (a === 'copy') { const r = await api(`/videos/${id}/open`, { method: 'POST' }).catch(() => null); navigator.clipboard?.writeText(r?.path || v.folder); toast('경로를 복사했습니다'); }
    if (a === 'archive') { await api('/videos/' + id, { method: 'PATCH', body: { archived: !v.archived } }); await refreshState(); pageVideo(el, id, clipId); }
    if (a === 'rerender') {
      const script = await fetch(`/projects/${encodeURIComponent(v.folder)}/${encodeURIComponent('원고.txt')}`).then(r => r.text());
      sessionStorage.prefill = JSON.stringify({ title: v.title, script, styles: [v.style], keyword: v.keyword || '', extra: v.request || '' });
      location.hash = '#/new';
    }
    if (a === 'reviseAll') {
      const req = prompt('전체 클립에 적용할 수정 요청을 적어 주세요.\n(예: 줌을 더 부드럽게, 아이콘을 줄여서 단순하게)');
      if (!req) return;
      for (const x of clips) await api(`/videos/${id}/clips/${encodeURIComponent(x.id)}/revise`, { method: 'POST', body: { request: req } });
      toast(`${clips.length}개 클립 수정 요청을 보냈습니다`); await refreshState(); location.hash = '#/';
    }
  });
  if (tab !== 'board' || !clips.length) { if (v.status === 'working') schedulePoll(2500); return; }

  if (cur) {
    const save = async (patch) => { Object.assign(cur, await api(`/videos/${id}/clips/${encodeURIComponent(cur.id)}`, { method: 'PATCH', body: patch })); };
    $$('[data-st]', el).forEach(b => b.onclick = async () => { await save({ status: b.dataset.st }); $$('[data-st]', el).forEach(x => x.classList.toggle('on', x === b)); toast('상태를 저장했습니다'); });
    let mt; $('#memo').oninput = e => { clearTimeout(mt); mt = setTimeout(() => save({ memo: e.target.value }), 500); };
    $$('[data-c]', el).forEach(b => b.onclick = async () => {
      const a = b.dataset.c;
      if (a === 'open') { await api(`/videos/${id}/clips/${encodeURIComponent(cur.id)}/open`, { method: 'POST' }); toast('폴더를 열었습니다'); }
      if (a === 'revert') { if (!confirm('이전 버전으로 되돌릴까요?')) return; await api(`/videos/${id}/clips/${encodeURIComponent(cur.id)}/revert`, { method: 'POST' }); toast('되돌렸습니다'); pageVideo(el, id, cur.id); }
      if (a === 'revise') {
        const req = $('#memo').value.trim() || prompt('이 클립에서 고칠 점을 적어 주세요.');
        if (!req) return;
        try { await api(`/videos/${id}/clips/${encodeURIComponent(cur.id)}/revise`, { method: 'POST', body: { request: req } }); toast('수정 요청을 보냈습니다. 편집 기억에도 남습니다.'); await refreshState(); location.hash = '#/'; }
        catch (e) { toast(e.message); }
      }
    });
    $$('[data-nav]', el).forEach(b => b.onclick = () => { const i = clips.indexOf(cur) + Number(b.dataset.nav); if (clips[i]) { S.clipSel[id] = clips[i].id; pageVideo(el, id, clips[i].id); } });
  }
  setupPlayer(v, cur ? [cur] : clips);
}

function setupPlayer(v, list) {
  const pf = $('#pf'); if (!pf) return;
  let idx = 0, paused = false, raf;
  const total = list.reduce((a, c) => a + c.duration, 0);
  const offset = i => list.slice(0, i).reduce((a, c) => a + c.duration, 0);
  const anims = () => { try { return pf.contentDocument.getAnimations(); } catch { return []; } };
  const now = () => { const a = anims().find(x => x.effect && x.effect.target && x.effect.target.classList && x.effect.target.classList.contains('cam')); return a ? (a.currentTime || 0) / 1000 : 0; };
  const load = (i, at = 0) => { idx = i; pf.src = sceneUrl(v, list[i]); pf.onload = () => { anims().forEach(a => { a.playbackRate = S.rate || 1; if (at) a.currentTime = at * 1000; if (paused) a.pause(); }); }; };
  const seek = t => anims().forEach(a => { a.currentTime = t * 1000; });
  const setPaused = p => { paused = p; anims().forEach(a => p ? a.pause() : a.play()); $('#pp').textContent = p ? '▶' : '❚❚'; };
  const tick = () => {
    if (!document.body.contains(pf)) return cancelAnimationFrame(raf);
    const t = Math.min(now(), list[idx].duration), g = offset(idx) + t;
    $('#ptime').textContent = `${fmt(g)} / ${fmt(total)}`;
    $('#pt').textContent = `${mmss(g)} / ${mmss(total)}`;
    if (!$('#ps').matches(':active')) $('#ps').value = Math.round(g / total * 1000);
    if (!paused && t >= list[idx].duration - 0.02) {
      if (idx < list.length - 1) load(idx + 1);
      else if (S.loop) load(0);
      else setPaused(true);
    }
    raf = requestAnimationFrame(tick);
  };
  load(0); raf = requestAnimationFrame(tick);
  $('#pp').onclick = () => { if (paused && idx === list.length - 1 && now() >= list[idx].duration - 0.05) { load(0); setPaused(false); } else setPaused(!paused); };
  $('#ps').oninput = e => { const g = e.target.value / 1000 * total; let i = 0; while (i < list.length - 1 && offset(i + 1) <= g) i++; if (i !== idx) load(i, g - offset(i)); else seek(g - offset(i)); };
  $$('[data-rate]').forEach(b => b.onclick = () => { S.rate = Number(b.dataset.rate); anims().forEach(a => a.playbackRate = S.rate); $$('[data-rate]').forEach(x => x.classList.toggle('on', x === b)); });
  $$('[data-step]').forEach(b => b.onclick = () => { setPaused(true); seek(Math.max(0, Math.min(list[idx].duration, now() + Number(b.dataset.step) / 30))); });
  $('[data-loop]').onclick = e => { S.loop = !S.loop; e.currentTarget.classList.toggle('on', S.loop); };
  $('[data-first]').onclick = () => { load(0); setPaused(false); };
}

// ---------------- 페이지: 썸네일 ----------------
async function pageThumbs(el) {
  const videos = (await api('/videos')).filter(v => (v.clips || []).length);
  el.innerHTML = `<div class="head"><div><h1>썸네일</h1><p>영상마다 대표 장면을 고르면 대시보드·목록의 표지로 쓰입니다.</p></div></div>
  ${videos.length ? videos.map(v => `<div class="mb mt2"><div class="between mb"><h2 style="margin:0">${esc(v.title)} <span class="chip">${esc(v.styleName)}</span></h2><a class="link" href="#/video/${v.id}">영상 열기 →</a></div>
    <div class="vgrid" style="grid-template-columns:repeat(auto-fill,minmax(240px,1fr))">${v.clips.map(c => `<div class="vcard" style="padding:10px" data-cover="${v.id}|${esc(c.id)}"><div class="thumb"><iframe loading="lazy" src="${sceneUrl(v, c)}#still"></iframe>${coverClip(v) === c ? '<span class="state" style="background:#111">대표</span>' : ''}</div><div class="small mt" style="margin-top:8px">${esc(c.id)}</div></div>`).join('')}</div></div>`).join('') : emptyBox('클립이 있는 영상이 없습니다.')}`;
  $$('[data-cover]', el).forEach(b => b.onclick = async () => { const [vid, cid] = b.dataset.cover.split('|'); await api('/videos/' + vid, { method: 'PATCH', body: { cover: cid } }).catch(() => { }); await setCover(vid, cid); toast('대표 장면을 바꿨습니다'); pageThumbs(el); });
}
async function setCover(vid, cid) { await fetch('/api/videos/' + vid, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cover: cid }) }); }

// ---------------- 페이지: 작업 ----------------
// 작업 하나의 관찰 기록: 단계별 시간 · 모델/도구 호출 · 토큰 · 비용. 기록이 없는 값은 '알 수 없음'.
function metricChips(j) {
  const m = j.metrics; if (!m) return '';
  const s = ms => (ms / 1000).toFixed(1) + '초';
  const tok = !m.llmCalls ? '0' : m.inputTokens == null ? '알 수 없음' : `${m.inputTokens.toLocaleString()} / ${(m.outputTokens || 0).toLocaleString()}`;
  const cost = !m.llmCalls ? '$0' : m.costUsd == null ? '알 수 없음' : '약 $' + m.costUsd.toFixed(4);
  const by = {}; for (const t of m.tools || []) { by[t.tool] = by[t.tool] || { n: 0, ms: 0, fail: 0 }; by[t.tool].n++; by[t.tool].ms += t.ms; if (!t.ok) by[t.tool].fail++; }
  return `<div class="row wrap mt" style="gap:6px">${m.fallback ? '<span class="chip or" title="' + esc(m.fallback) + '">로컬 엔진 대체</span>' : ''}
    ${(m.steps || []).map(x => `<span class="chip">${esc(x.name)} ${s(x.ms)}</span>`).join('')}
    <span class="chip">모델 호출 ${m.llmCalls}회${m.llmCalls ? ' · ' + s(m.llmMs) : ''}</span><span class="chip">토큰(입력/출력) ${tok}</span><span class="chip">비용 ${cost}</span><span class="chip">검증 재시도 ${m.retries}회</span>${j.resumes ? `<span class="chip or">재개 ${j.resumes}회</span>` : ''}</div>
    <div class="mute small" style="margin-top:6px">도구 호출: ${Object.entries(by).map(([k, v]) => `${esc(k)} ${v.n}회(${s(v.ms)}${v.fail ? ', 실패 ' + v.fail : ''})`).join(' · ') || '없음'}</div>`;
}
async function pageJobs(el) {
  const jobs = await api('/jobs');
  const label = { queued: ['대기', ''], running: ['진행 중', 'or'], done: ['완료', 'gr'], failed: ['실패', 'rd'], cancelled: ['취소', ''] };
  el.innerHTML = `<div class="head"><div><h1>작업</h1><p>새 영상 만들기와 수정 요청의 진행 상황, 생성 → 검증 → 저장 로그를 봅니다.</p></div></div>
  ${jobs.length ? jobs.map(j => `<div class="panel mb"><div class="between"><div><b>${esc(j.title)}</b><div class="mute small" style="margin-top:4px">${({ create: '새 영상', revise: '수정 요청', image: 'Codex 이미지', art: '사진 → 그림' })[j.type] || j.type} · ${new Date(j.createdAt).toLocaleString('ko-KR')}${j.finishedAt ? ` · ${Math.round((j.finishedAt - j.startedAt) / 1000)}초` : ''}</div></div>
    <div class="row"><span class="chip ${label[j.status][1]}">${label[j.status][0]}</span>${['queued', 'running'].includes(j.status) ? `<button class="btn sm" data-cancel="${j.id}">취소</button>` : ''}${j.videoId ? `<a class="btn sm" href="#/video/${j.videoId}">영상</a>` : ''}${j.type === 'art' ? '<a class="btn sm" href="#/art">결과</a>' : ''}</div></div>
    ${metricChips(j)}
    <details ${j.status === 'running' ? 'open' : ''} class="mt"><summary class="mute small" style="cursor:pointer">로그 ${j.logs.length}줄</summary><pre class="code mt">${esc(j.logs.join('\n'))}</pre></details></div>`).join('') : emptyBox('작업 기록이 없습니다.')}`;
  $$('[data-cancel]', el).forEach(b => b.onclick = async () => { await api(`/jobs/${b.dataset.cancel}/cancel`, { method: 'POST' }); toast('취소했습니다'); pageJobs(el); });
  if (jobs.some(j => ['queued', 'running'].includes(j.status))) schedulePoll(2000);
}

// ---------------- 페이지: 기획 ----------------
async function pagePlan(el) {
  const ideas = await api('/ideas');
  el.innerHTML = `<div class="head"><div><h1>기획</h1><p>떠오른 영상 아이디어를 기획 바구니에 모아 두고, 준비되면 바로 새 영상으로 보냅니다.</p></div></div>
  <div class="panel"><h3>기획서 4요소로 적기</h3><div class="mute small">의도(누가·언제·왜) · 입력(원고·자료) · 출력(완성 모습) · 제약(해야 할 것·하지 말 것)</div>
    <div class="row mt" style="align-items:flex-start"><div class="grow"><input class="inp" id="it" placeholder="아이디어 제목"><textarea class="inp mt" id="in" rows="4" placeholder="의도 / 입력 / 출력 / 제약, 또는 원고 초안"></textarea></div>
    <div style="width:220px"><select class="inp" id="itp">${S.state.topics.map(t => `<option>${esc(t)}</option>`).join('')}</select><button class="btn dark mt" style="width:100%;justify-content:center" id="ia">${ic('plus', 16)} 바구니에 담기</button></div></div></div>
  <h2 class="mt2">기획 바구니 <span class="chip">${ideas.length}</span></h2>
  ${ideas.length ? `<div class="vgrid">${ideas.map(i => `<div class="vcard" style="cursor:default"><div class="row"><span class="chip pu">${esc(i.topic)}</span><span class="mute tiny">${esc(i.date)}</span></div><div class="title mt">${esc(i.title)}</div><div class="mute small mt" style="white-space:pre-wrap">${esc(i.note)}</div>
    <div class="row mt"><button class="btn sm dark" data-go="${i.id}">이걸로 새 영상 만들기</button><button class="btn sm danger" data-rm="${i.id}">삭제</button></div></div>`).join('')}</div>` : emptyBox('바구니가 비어 있습니다.')}`;
  $('#ia').onclick = async () => { const t = $('#it').value.trim(); if (!t) return toast('제목을 적어 주세요'); await api('/ideas', { method: 'POST', body: { title: t, note: $('#in').value, topic: $('#itp').value } }); pagePlan(el); };
  $$('[data-rm]', el).forEach(b => b.onclick = async () => { await api('/ideas/' + b.dataset.rm, { method: 'DELETE' }); pagePlan(el); });
  $$('[data-go]', el).forEach(b => b.onclick = () => { const i = ideas.find(x => x.id === b.dataset.go); sessionStorage.prefill = JSON.stringify({ title: i.title, guide: i.note, topic: i.topic }); location.hash = '#/new'; });
}

// ---------------- 페이지: 스타일 · 기법 ----------------
function pageStyles(el) {
  const st = S.state; const lay = S.layout || 'cards';
  const LAY = { cards: '카드 나열', flow: '흐름 · 단계', grid: '그리드 선택', compare: '좌우 비교', stack: '쌓이는 소재', browser: '브라우저 시연' };
  el.innerHTML = `<div class="head"><div><h1>스타일 · 기법</h1><p>스타일 5종 × 연출 기법 6종. 에이전트는 원고를 읽고 문단마다 기법을 고릅니다.</p></div></div>
  <div class="pills mb">${Object.entries(LAY).map(([k, t]) => `<button class="pill ${k === lay ? 'on' : ''}" data-lay="${k}">${t}</button>`).join('')}</div>
  <div class="hgrid">${Object.entries(st.styles).map(([k, s]) => `<div class="hcard"><div class="thumb"><iframe src="/api/preview?style=${k}&layout=${lay}"></iframe></div><div class="bd"><b>${esc(s.name)}</b><div class="mute small mt" style="margin-top:6px">${esc(s.desc)}</div></div></div>`).join('')}</div>
  <h2 class="mt2">검증 룰 — 결과를 내기 전에 스크립트가 검사합니다</h2>
  <div class="panel"><div class="checks">${st.rules.map(r => `<span class="chip gr">✓ ${esc(r.label)}</span>`).join('')}</div><div class="mute small mt">하나라도 걸리면 생성 단계로 되돌립니다(REDO). 재시도 상한 ${st.settings.maxRetry}회 — 넘으면 경고(WARN)와 함께 저장합니다.</div></div>`;
  $$('[data-lay]', el).forEach(b => b.onclick = () => { S.layout = b.dataset.lay; pageStyles(el); });
}

// ---------------- 페이지: 이미지 DB ----------------
async function pageImages(el) {
  const q = S.iq || (S.iq = { text: '', folder: '', limit: 120 });
  const [folders, res, jobs] = await Promise.all([api('/images/folders'), api(`/images?q=${encodeURIComponent(q.text)}&folder=${encodeURIComponent(q.folder)}&limit=${q.limit}`), api('/jobs')]);
  const total = Object.values(folders).reduce((a, b) => a + b, 0);
  const gen = jobs.filter(j => j.type === 'image' && ['queued', 'running'].includes(j.status));
  const lic = l => ({ cc0: 'CC0', pdm: '퍼블릭 도메인', by: 'CC BY', 'codex-generated': 'Codex 생성', 'user-owned': '내 사진 변환' }[l] || l);
  el.innerHTML = `<div class="head"><div><h1>이미지 DB</h1><p>말을 이미지로 — 원고 문장에 맞는 사진을 주제별 폴더에서 찾아 장면에 넣습니다. 인터넷 수집분은 상업 이용 가능한 라이선스(CC0 · 퍼블릭 도메인 · CC BY)만 모았습니다.</p></div>
    <div class="actions"><span class="chip">${total}장 · ${Object.keys(folders).length}폴더</span></div></div>
  <div class="panel"><h3>Codex로 이미지 생성</h3><div class="mute small">DB에 없는 그림은 Codex의 이미지 생성으로 만들어 'Codex생성' 폴더에 추가합니다. 한 장에 약 1분.${S.state.codex.available ? '' : ' (codex 명령을 찾지 못했습니다)'}</div>
    <div class="row mt"><input class="inp grow" id="gp" placeholder="예: 서버 랙 앞에서 일하는 로봇 일러스트, 플랫 3D, 흰 배경"><input class="inp" id="gt" style="width:240px" placeholder="검색 태그 (예: 서버 로봇)"><button class="btn dark" id="gg" ${S.state.codex.available ? '' : 'disabled'}>생성</button></div>
    ${gen.map(j => `<div class="job"><div class="spin"></div><div class="grow"><b>${esc(j.title)}</b><div class="log">${esc((j.logs || []).slice(-2).join('\n') || '대기 중…')}</div></div></div>`).join('')}</div>
  <div class="row mt2" style="gap:14px"><input class="inp grow" id="iq" placeholder="원고 문장이나 키워드로 검색 (예: 매일 아침 메일 확인)" value="${esc(q.text)}"><button class="btn" id="ir">초기화</button></div>
  <div class="pills mt"><button class="pill ${!q.folder ? 'on' : ''}" data-f="">전체<span class="n">${total}</span></button>${Object.entries(folders).map(([f, n]) => `<button class="pill ${q.folder === f ? 'on' : ''}" data-f="${esc(f)}">${esc(f)}<span class="n">${n}</span></button>`).join('')}</div>
  <div class="mute small mt mb">${res.total}장 ${q.text ? `· "${esc(q.text)}" 검색 결과 (관련도순)` : ''}</div>
  ${res.items.length ? `<div class="vgrid" style="grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:14px">${res.items.map(x => `<div class="vcard" style="padding:8px" data-img="${esc(x.id)}"><div class="thumb" style="background:var(--soft2)"><img loading="lazy" src="${esc(x.url)}" style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover"></div><div class="tiny mt" style="margin-top:6px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(x.title || x.file)}</div><div class="row" style="margin-top:4px"><span class="chip ${x.kind === 'codex' ? 'pu' : x.license === 'by' ? 'or' : 'gr'}" style="font-size:11px;padding:2px 7px">${esc(lic(x.license))}</span><span class="tiny mute" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(x.folder)}</span></div></div>`).join('')}</div>
    ${res.total > res.items.length ? '<div class="mt" style="text-align:center"><button class="btn" id="more">더 보기</button></div>' : ''}` : emptyBox(total ? '검색 결과가 없습니다.' : '이미지 DB가 비어 있습니다. 터미널에서 <code>python tools/collect_images.py</code>로 모으세요.')}`;
  let t; $('#iq').oninput = e => { clearTimeout(t); t = setTimeout(() => { q.text = e.target.value; q.limit = 120; pageImages(el).then(() => { const i = $('#iq'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }); }, 350); };
  $('#ir').onclick = () => { S.iq = null; pageImages(el); };
  $$('[data-f]', el).forEach(b => b.onclick = () => { q.folder = b.dataset.f; q.limit = 120; pageImages(el); });
  if ($('#more')) $('#more').onclick = () => { q.limit += 120; pageImages(el); };
  $('#gg').onclick = async () => { const p = $('#gp').value.trim(); if (!p) return toast('만들 이미지를 설명해 주세요'); const ask = await api('/images/generate', { method: 'POST', body: { prompt: p, tags: $('#gt').value } }); if (ask.needsConfirm) { if (!confirm(ask.message)) return; await api('/images/generate', { method: 'POST', body: { prompt: p, tags: $('#gt').value, confirm: true } }); } toast('Codex에 이미지 생성을 요청했습니다'); await refreshState(); pageImages(el); };
  $$('[data-img]', el).forEach(b => b.onclick = () => {
    const x = res.items.find(i => i.id === b.dataset.img); const m = $('#modal');
    m.innerHTML = `<div class="mbox" style="width:min(1100px,100%)"><div class="between"><h2 style="margin:0">${esc(x.title || x.file)}</h2><button class="btn sm" id="mx">닫기 ✕</button></div>
      <img src="${esc(x.url)}" style="width:100%;max-height:600px;object-fit:contain;margin-top:16px;border-radius:12px;background:var(--soft)">
      <div class="small mt" style="line-height:1.8">폴더: ${esc(x.folder)} · 파일: imagedb/${esc(x.file)}<br>${x.kind === 'codex' ? `Codex 생성 · 프롬프트: ${esc(x.prompt || '')}` : `작성자: ${esc(x.creator || 'unknown')} · 출처: ${esc(x.provider)} · 라이선스: <b>${esc(lic(x.license))} ${esc(x.licenseVersion || '')}</b> ${x.license === 'by' ? '(영상에 쓰면 출처 표기 필요)' : ''}<br>원본: <a href="${esc(x.landingUrl)}" target="_blank" style="text-decoration:underline">${esc(x.landingUrl)}</a>`}<br>태그: ${esc((x.tags || []).slice(0, 14).join(', '))}</div>
      <div class="row mt"><button class="btn sm danger" id="mrm">DB에서 빼기</button></div></div>`;
    m.hidden = false; const close = () => { m.hidden = true; m.innerHTML = ''; };
    $('#mx').onclick = close; m.onclick = e => { if (e.target === m) close(); };
    $('#mrm').onclick = async () => { if (!confirm('이 이미지를 DB와 폴더에서 지울까요?')) return; await api('/images/' + encodeURIComponent(x.id), { method: 'DELETE' }); close(); await refreshState(); pageImages(el); };
  });
  if (gen.length) schedulePoll(3000);
}

// ---------------- 페이지: 사진 → 그림 ----------------
const ART_STYLES = [['sketch', '스케치', '흰 종이 위 연필 선'], ['sketch_pastel', '스케치 + 파스텔', '연필 선 + 부드러운 분필 채색'], ['sketch_oil', '스케치 + 유화', '붓 자국 유화 + 연한 스케치 선']];
async function pageArt(el) {
  const f = S.artForm || (S.artForm = { name: '', styles: ART_STYLES.map(x => x[0]), maxSide: 1600, dataUrl: '', fileName: '' });
  const [list, jobs] = await Promise.all([api('/art'), api('/jobs')]);
  const run = jobs.filter(j => j.type === 'art' && ['queued', 'running'].includes(j.status));
  const st = { queued: ['대기', ''], running: ['변환 중', 'or'], done: ['검증 통과', 'gr'], warn: ['검증 경고', 'or'], failed: ['실패', 'rd'] };
  const tile = (title, url, sub, extra = '') => `<div class="art-tile"><div class="art-img" data-zoom="${esc(url)}" data-cap="${esc(title)}"><img loading="lazy" src="${esc(url)}"></div><div class="row" style="margin-top:8px;justify-content:space-between"><b class="small">${esc(title)}</b><span class="tiny mute">${sub}</span></div>${extra}</div>`;
  el.innerHTML = `<div class="head"><div><h1>사진 → 그림</h1><p>사진 한 장을 넣으면 스케치 · 스케치 + 파스텔 · 스케치 + 유화로 바꿉니다. 이 컴퓨터에서만 처리하고(외부 전송 없음), 결과는 <code>art/</code> 폴더에 저장됩니다.</p></div><div class="actions"><span class="chip" style="white-space:nowrap">${list.length}건</span></div></div>
  <div class="panel"><div class="row" style="align-items:stretch;gap:22px;flex-wrap:wrap">
    <label class="art-drop" id="adrop">${f.dataUrl ? `<img src="${f.dataUrl}">` : `<span>사진을 끌어다 놓거나 클릭해서 고르세요<br><span class="tiny mute">JPG · PNG · WEBP · BMP, 25MB 이하</span></span>`}<input type="file" id="afile" accept="image/png,image/jpeg,image/webp,image/bmp" hidden></label>
    <div style="flex:1;min-width:280px">
      <div class="small mute">이름 (결과 폴더 이름)</div><input class="inp mt" id="aname" placeholder="예: 창가 고양이" value="${esc(f.name)}">
      <div class="small mute mt2">만들 그림</div>
      ${ART_STYLES.map(([k, t, d]) => `<label class="row mt" style="cursor:pointer"><input type="checkbox" data-ast="${k}" ${f.styles.includes(k) ? 'checked' : ''}><b class="small">${t}</b><span class="tiny mute">${d}</span></label>`).join('')}
      <div class="small mute mt2">크기 (긴 변)</div>
      <select class="inp mt" id="amax">${[1200, 1600, 2400, 3200].map(n => `<option value="${n}" ${+f.maxSide === n ? 'selected' : ''}>${n}px${n === 1600 ? ' (영상용 권장)' : n >= 2400 ? ' (인쇄용)' : ''}</option>`).join('')}</select>
      <button class="btn dark mt2" id="ago" style="width:100%;justify-content:center" ${f.dataUrl ? '' : 'disabled'}>그림으로 바꾸기</button>
    </div></div>
    ${run.map(j => `<div class="job mt"><div class="spin"></div><div class="grow"><b>${esc(j.title)}</b><div class="log">${esc((j.logs || []).slice(-2).join('\n') || '대기 중…')}</div></div></div>`).join('')}
  </div>
  <h2 class="mt2">결과</h2>
  ${list.length ? list.map(a => `<div class="panel mb"><div class="between"><div><b>${esc(a.name)}</b> <span class="chip ${(st[a.status] || st.failed)[1]}">${(st[a.status] || [a.status])[0]}</span>
      <div class="mute small" style="margin-top:4px">${esc(a.id)} · ${new Date(a.createdAt).toLocaleString('ko-KR')}${a.ms ? ` · ${(a.ms / 1000).toFixed(1)}초` : ''}${a.input ? ` · ${a.input.width}×${a.input.height}` : ''} · ${a.source === 'mcp' ? 'MCP에서 실행' : '웹에서 실행'}${a.engine ? ` · 유화 필터 ${esc(a.engine.oil)}` : ''}</div>${a.error ? `<div class="small mt" style="color:var(--red)">${esc(a.error)}</div>` : ''}</div>
      <div class="row"><button class="btn sm" data-aopen="${esc(a.id)}">폴더 열기</button><button class="btn sm danger" data-adel="${esc(a.id)}">삭제</button></div></div>
    <div class="art-grid mt">${tile('원본', a.originalUrl, '사본')}${(a.outputs || []).map(o => tile(o.label, o.url, `${o.ms}ms`, `<div class="row wrap" style="gap:6px;margin-top:6px"><span class="chip ${o.ok ? 'gr' : 'or'}" title="${esc((o.checks || []).map(c => (c.ok ? '✓ ' : '✗ ') + c.label + ' = ' + c.value).join('\n'))}">${o.ok ? '✓ 검증 ' + (o.checks || []).length + '개 통과' : '⚠ ' + esc((o.checks || []).filter(c => !c.ok).map(c => c.label).join(', ') || o.error || '실패')}</span><a class="btn sm" href="${esc(o.url)}?download" download>내려받기</a><button class="btn sm" data-adb="${esc(a.id)}|${o.style}">이미지 DB에 넣기</button></div>`)).join('')}</div></div>`).join('') : emptyBox('아직 변환한 사진이 없습니다. 위에 사진을 넣어 보세요.')}`;

  const pick = file => {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp|bmp)$/.test(file.type)) return toast('JPG · PNG · WEBP · BMP 사진만 넣을 수 있습니다');
    if (file.size > 25 * 1024 * 1024) return toast('25MB 이하 사진만 넣을 수 있습니다');
    const r = new FileReader();
    r.onload = () => { f.dataUrl = r.result; f.fileName = file.name; if (!f.name) f.name = file.name.replace(/\.[^.]+$/, ''); pageArt(el); };
    r.readAsDataURL(file);
  };
  const drop = $('#adrop');
  $('#afile').onchange = e => pick(e.target.files[0]);
  drop.ondragover = e => { e.preventDefault(); drop.classList.add('on'); };
  drop.ondragleave = () => drop.classList.remove('on');
  drop.ondrop = e => { e.preventDefault(); drop.classList.remove('on'); pick(e.dataTransfer.files[0]); };
  $('#aname').oninput = e => { f.name = e.target.value; };
  $('#amax').onchange = e => { f.maxSide = +e.target.value; };
  $$('[data-ast]', el).forEach(c => c.onchange = () => { f.styles = $$('[data-ast]', el).filter(x => x.checked).map(x => x.dataset.ast); });
  $('#ago').onclick = async () => {
    if (!f.styles.length) return toast('만들 그림을 하나 이상 고르세요');
    $('#ago').disabled = true;
    try { await api('/art', { method: 'POST', body: { name: f.name, dataUrl: f.dataUrl, styles: f.styles, maxSide: f.maxSide } }); S.artForm = null; toast('변환을 시작했습니다'); await refreshState(); pageArt(el); }
    catch (e) { toast(e.message); $('#ago').disabled = false; }
  };
  $$('[data-aopen]', el).forEach(b => b.onclick = () => api(`/art/${encodeURIComponent(b.dataset.aopen)}/open`, { method: 'POST' }));
  $$('[data-adel]', el).forEach(b => b.onclick = async () => { if (!confirm('이 결과 폴더(원본 사본 포함)를 지울까요? 되살릴 수 없습니다.')) return; await api('/art/' + encodeURIComponent(b.dataset.adel), { method: 'DELETE' }); await refreshState(); pageArt(el); });
  $$('[data-adb]', el).forEach(b => b.onclick = async () => { const [id, style] = b.dataset.adb.split('|'); try { const r = await api(`/art/${encodeURIComponent(id)}/imagedb`, { method: 'POST', body: { style } }); toast(r.duplicate ? '이미 이미지 DB에 있습니다' : "이미지 DB '사진변환' 폴더에 넣었습니다"); await refreshState(); } catch (e) { toast(e.message); } });
  $$('[data-zoom]', el).forEach(b => b.onclick = () => {
    const m = $('#modal');
    m.innerHTML = `<div class="mbox" style="width:min(1400px,100%)"><div class="between"><h2 style="margin:0">${esc(b.dataset.cap)}</h2><button class="btn sm" id="mx">닫기 ✕</button></div><img src="${esc(b.dataset.zoom)}" style="width:100%;max-height:78vh;object-fit:contain;margin-top:14px;border-radius:12px;background:var(--soft)"></div>`;
    m.hidden = false; const close = () => { m.hidden = true; m.innerHTML = ''; };
    $('#mx').onclick = close; m.onclick = e => { if (e.target === m) close(); };
  });
  if (run.length || list.some(a => ['queued', 'running'].includes(a.status))) schedulePoll(1500);
}

// ---------------- 페이지: 이력 ----------------
async function pageHistory(el) {
  const [videos, jobs, ideas, memory, trash] = await Promise.all([api('/videos'), api('/jobs'), api('/ideas'), api('/memory'), api('/trash')]);
  const tab = S.htab || 'motion', sub = S.hsub || 'file';
  const h = S.hq || (S.hq = { text: '', topic: '전체', video: '전체' });
  const TABS = [['motion', '모션 · PPT'], ['flow', '흐름과 분포'], ['brand', '브랜드 · 소재'], ['log', '제작 기록'], ['basket', '기획 바구니'], ['context', '맥락 학습']];
  let html = `<div class="head"><div><h1>이력</h1><p>만든 모션을 파일별·장면별로 다시 보고, 흐름과 소재, 제작 기록을 확인합니다.</p></div></div>
  <div class="tabs">${TABS.map(([k, t]) => `<button class="tab ${tab === k ? 'on' : ''}" data-htab="${k}">${t}</button>`).join('')}</div>`;
  let vs = videos.filter(v => (v.clips || []).length);
  if (h.topic !== '전체') vs = vs.filter(v => v.topic === h.topic);
  if (h.video !== '전체') vs = vs.filter(v => v.id === h.video);
  const allClips = vs.flatMap(v => v.clips.map(c => ({ v, c })));
  const match = x => !h.text || (x.c.id + x.c.paragraph + x.c.spec.layout + x.v.title).toLowerCase().includes(h.text.toLowerCase());

  if (tab === 'motion') {
    html += `<div class="row" style="align-items:flex-end;gap:14px"><div class="grow"><label class="lb" style="margin-top:0">장면 · 문구 검색</label><input class="inp" id="hq" placeholder="예: 비교, 기억, 서버, Claude" value="${esc(h.text)}"></div>
      <div style="width:200px"><label class="lb" style="margin-top:0">프로젝트군</label><select class="inp" id="ht"><option>전체</option>${S.state.topics.map(t => `<option ${t === h.topic ? 'selected' : ''}>${esc(t)}</option>`).join('')}</select></div>
      <div style="width:320px"><label class="lb" style="margin-top:0">프로젝트</label><select class="inp" id="hv"><option value="전체">전체</option>${videos.map(v => `<option value="${v.id}" ${v.id === h.video ? 'selected' : ''}>${esc(v.folder)}</option>`).join('')}</select></div></div>
    <div class="between mt2"><div class="pills">${[['format', '유사 포맷별', new Set(allClips.map(x => x.c.spec.layout)).size], ['file', '파일별', vs.length], ['all', '전체 장면', allClips.length]].map(([k, t, n]) => `<button class="pill ${sub === k ? 'on' : ''}" data-hsub="${k}">${t}<span class="n">${n}</span></button>`).join('')}</div>
      <div class="row"><button class="btn" data-hsub="trash">정리하기 · 삭제</button><button class="btn" data-hsub="trash">삭제한 항목 <span class="mute">&nbsp;${trash.length}</span></button></div></div>
    <div class="mute small mt mb">${sub === 'file' ? '파일을 누르면 모든 장면이 이 화면에서 바로 열립니다.' : sub === 'format' ? '같은 연출 기법끼리 모아 봅니다.' : sub === 'trash' ? '목록에서 삭제한 영상입니다. 파일은 그대로 남아 있습니다.' : '모든 장면'}</div>`;
    if (sub === 'file') html += `<div class="hgrid">${vs.filter(v => v.clips.some(c => match({ v, c }))).map(v => `<div class="hcard"><div class="thumb">${coverClip(v) ? `<iframe loading="lazy" src="${sceneUrl(v, coverClip(v))}#still"></iframe>` : ''}</div><div class="bd"><div class="mute small">${v.clips.length}장 · 가로 · ${esc(v.styleName)}</div><div class="title" style="font-weight:700;margin:8px 0 12px">${esc(v.folder)}</div><button class="link" data-view="${v.id}" style="color:var(--fg);font-weight:600">PPT 전체 보기 →</button></div></div>`).join('')}</div>`;
    if (sub === 'all') html += `<div class="hgrid">${allClips.filter(match).map(({ v, c }) => `<div class="hcard"><div class="thumb"><iframe loading="lazy" src="${sceneUrl(v, c)}#still"></iframe></div><div class="bd"><div class="mute small">${esc(v.folder)}</div><b>${esc(c.id)}</b><div class="mt"><button class="link" data-view="${v.id}|${esc(c.id)}" style="color:var(--fg);font-weight:600">크게 보기 →</button></div></div></div>`).join('')}</div>`;
    if (sub === 'format') {
      const by = {}; allClips.filter(match).forEach(x => (by[x.c.spec.layout] = by[x.c.spec.layout] || []).push(x));
      html += Object.entries(by).map(([k, arr]) => `<h3 class="mt2">${esc(k)} <span class="chip">${arr.length}</span></h3><div class="hgrid">${arr.slice(0, 8).map(({ v, c }) => `<div class="hcard"><div class="thumb"><iframe loading="lazy" src="${sceneUrl(v, c)}#still"></iframe></div><div class="bd small"><b>${esc(c.id)}</b><div class="mute">${esc(v.styleName)}</div></div></div>`).join('')}</div>`).join('');
    }
    if (sub === 'trash') html += trash.length ? trash.map(t => `<div class="panel mb between"><div><b>${esc(t.folder)}</b><div class="mute small">${new Date(t.deletedAt).toLocaleString('ko-KR')} 삭제</div></div><button class="btn sm" data-restore="${t.id}">되살리기</button></div>`).join('') : emptyBox('삭제한 항목이 없습니다.');
  }
  if (tab === 'flow') {
    const bar = (obj) => { const max = Math.max(1, ...Object.values(obj)); return `<div class="bars">${Object.entries(obj).map(([k, n]) => `<div class="b"><span>${esc(k)}</span><i style="width:${n / max * 100}%"></i><span class="mute">${n}</span></div>`).join('')}</div>`; };
    const cnt = (arr, f) => arr.reduce((o, x) => { const k = f(x); o[k] = (o[k] || 0) + 1; return o; }, {});
    const allc = videos.flatMap(v => v.clips || []);
    html += `<div class="hgrid" style="grid-template-columns:repeat(auto-fill,minmax(460px,1fr))">
      <div class="panel"><h3>주제별 영상</h3>${bar(cnt(videos, v => v.topic))}</div>
      <div class="panel"><h3>스타일별 영상</h3>${bar(cnt(videos, v => v.styleName))}</div>
      <div class="panel"><h3>날짜별 제작</h3>${bar(cnt(videos, v => v.date))}</div>
      <div class="panel"><h3>연출 기법 분포 (장면)</h3>${bar(cnt(allc, c => c.spec.layout))}</div>
      <div class="panel"><h3>클립 상태</h3>${bar(cnt(allc, c => ({ ok: '확정', fix: '수정', review: '검토중' }[c.status] || '검토중')))}</div>
      <div class="panel"><h3>검증 결과</h3>${bar(cnt(allc, c => c.verdict))}</div></div>`;
  }
  if (tab === 'brand') {
    html += `<div class="mute mb">스타일별 무대와 소재(아이콘·카드·연결선)를 확인합니다. 아이콘 16종을 장면 명세의 icons로 고릅니다.</div>
    <div class="hgrid">${Object.entries(S.state.styles).map(([k, s]) => `<div class="hcard"><div class="thumb"><iframe loading="lazy" src="/api/preview?style=${k}&layout=grid#still"></iframe></div><div class="bd"><b>${esc(s.name)}</b><div class="mute small">${esc(s.desc)}</div></div></div>`).join('')}</div>
    <div class="panel mt2"><h3>아이콘 이름</h3><div class="checks">${'doc mail chart clock server user folder terminal github gear image check cloud db bolt search'.split(' ').map(n => `<span class="chip">${n}</span>`).join('')}</div></div>`;
  }
  if (tab === 'log') html += jobs.length ? jobs.map(j => `<div class="panel mb between"><div><b>${esc(j.title)}</b><div class="mute small">${new Date(j.createdAt).toLocaleString('ko-KR')} · ${j.logs.length}단계</div></div><span class="chip ${j.status === 'done' ? 'gr' : j.status === 'failed' ? 'rd' : ''}">${j.status}</span></div>`).join('') : emptyBox('기록 없음');
  if (tab === 'basket') html += ideas.length ? `<div class="vgrid">${ideas.map(i => `<div class="vcard"><span class="chip pu">${esc(i.topic)}</span><div class="title mt">${esc(i.title)}</div><div class="mute small mt">${esc(i.note)}</div></div>`).join('')}</div>` : emptyBox('기획 바구니가 비어 있습니다.', '<a class="btn" href="#/plan">기획으로 가기</a>');
  if (tab === 'context') {
    const rules = memory.flatMap(m => m.rules || []);
    html += `<div class="panel"><h3>에이전트가 매번 읽는 맥락</h3><div class="mute small">편집 기억 ${memory.length}건 · 규칙 ${rules.length}줄이 생성·수정 프롬프트에 자동으로 들어갑니다. (최근 60줄)</div>
      <pre class="code mt">${esc(rules.slice(-60).map(r => '- ' + r).join('\n') || '(아직 없음)')}</pre></div>`;
  }
  el.innerHTML = html;
  $$('[data-htab]', el).forEach(b => b.onclick = () => { S.htab = b.dataset.htab; pageHistory(el); });
  $$('[data-hsub]', el).forEach(b => b.onclick = () => { S.hsub = b.dataset.hsub; pageHistory(el); });
  if ($('#hq')) { let t; $('#hq').oninput = e => { clearTimeout(t); t = setTimeout(() => { h.text = e.target.value; pageHistory(el).then(() => { const i = $('#hq'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }); }, 350); }; }
  if ($('#ht')) $('#ht').onchange = e => { h.topic = e.target.value; pageHistory(el); };
  if ($('#hv')) $('#hv').onchange = e => { h.video = e.target.value; pageHistory(el); };
  $$('[data-view]', el).forEach(b => b.onclick = () => { const [vid, cid] = b.dataset.view.split('|'); openViewer(videos.find(v => v.id === vid), cid); });
  $$('[data-restore]', el).forEach(b => b.onclick = async () => { await api(`/trash/${b.dataset.restore}/restore`, { method: 'POST' }); await refreshState(); toast('되살렸습니다'); pageHistory(el); });
}

function openViewer(v, cid) {
  const m = $('#modal'); let i = Math.max(0, v.clips.findIndex(c => c.id === cid));
  const draw = () => {
    const c = v.clips[i];
    m.innerHTML = `<div class="mbox"><div class="between"><div><div class="mute small">모션 이력 · ${esc(v.styleName)}</div><h2 style="margin:6px 0 0">${esc(v.title)} <span class="mute" style="font-weight:400;font-size:15px">${v.clips.length}장</span></h2></div><div class="row"><a class="btn sm" href="#/video/${v.id}" id="mgo">영상 열기</a><button class="btn sm" id="mx">닫기 ✕</button></div></div>
      <div class="mviewer"><div><div class="player"><iframe src="${sceneUrl(v, c)}"></iframe></div><div class="between mt"><div><b>${esc(c.id)}</b><div class="mute small">${esc(c.paragraph)}</div></div><div class="row"><button class="btn sm" id="mp">← 이전</button><span class="mute small">${i + 1} / ${v.clips.length}</span><button class="btn sm" id="mn">다음 →</button></div></div></div>
      <div class="side-list">${v.clips.map((x, k) => `<div class="var ${k === i ? 'on' : ''}" data-k="${k}"><div class="mini" style="width:100%"><iframe loading="lazy" src="${sceneUrl(v, x)}#still"></iframe></div><div class="small">${esc(x.id)}</div></div>`).join('')}</div></div></div>`;
    $('#mx').onclick = close; $('#mgo').onclick = close;
    $('#mp').onclick = () => { i = (i - 1 + v.clips.length) % v.clips.length; draw(); };
    $('#mn').onclick = () => { i = (i + 1) % v.clips.length; draw(); };
    $$('[data-k]', m).forEach(b => b.onclick = () => { i = +b.dataset.k; draw(); });
  };
  const close = () => { m.hidden = true; m.innerHTML = ''; };
  m.onclick = e => { if (e.target === m) close(); };
  m.hidden = false; draw();
}

// ---------------- 페이지: 편집 기억 ----------------
async function pageMemory(el) {
  const mem = await api('/memory');
  el.innerHTML = `<div class="head"><div><h1>편집 기억</h1><p>그동안 요청한 수정이 규칙으로 남습니다. 에이전트는 다음 영상을 만들 때 이 기억을 모두 읽습니다.</p></div><div class="actions"><button class="btn dark" id="madd">${ic('plus', 16)} 규칙 직접 추가</button></div></div>
  <div id="mform"></div>
  ${mem.length ? mem.map(m => `<div class="mem"><div class="between"><h3>${esc(m.title)}</h3><div class="row"><button class="btn sm" data-medit="${m.id}">편집</button><button class="btn sm danger" data-mdel="${m.id}">삭제</button></div></div>
    <div class="st">${m.manual ? '공통 규칙' : '전체 수정 요청'} · <b style="color:${m.status === 'complete' ? 'var(--green)' : m.status === 'in-progress' ? 'var(--orange)' : 'var(--red)'}">${esc(m.status)}</b> · 버전 ${m.version || 1} · ${esc(m.date)}</div>
    <div>${esc(m.summary)}</div><ul>${(m.rules || []).map(r => `<li>${esc(r)}</li>`).join('')}</ul>
    ${m.manual ? '' : `<details><summary>▸ 작업 결과 기록</summary><div class="small mt">${esc(m.result || '메모가 비워졌습니다. 이전 내용은 변경 이력에 남아 있습니다.')}</div></details><details><summary>▸ 변경 이력의 근거</summary><div class="small mt">요청: ${esc(m.request || m.summary)}${m.videoId ? ` · <a href="#/video/${m.videoId}" style="text-decoration:underline">영상 열기</a>` : ''}</div></details>`}</div>`).join('') : emptyBox('아직 편집 기억이 없습니다. 영상 화면에서 「AI에게 이 클립 수정 요청」을 보내면 쌓입니다.')}`;
  const form = (m) => {
    $('#mform').innerHTML = `<div class="mem" style="background:var(--bg)"><input class="inp" id="mt" placeholder="제목 (예: 영상 편집 공통)" value="${esc(m?.title || '')}"><input class="inp mt" id="ms" placeholder="한 줄 요약" value="${esc(m?.summary || '')}"><textarea class="inp mt" id="mr" rows="5" placeholder="규칙을 한 줄에 하나씩 (예: 같은 의미를 반복하지 않는다.)">${esc((m?.rules || []).join('\n'))}</textarea><div class="row mt"><button class="btn dark" id="msave">저장</button><button class="btn" id="mcancel">취소</button></div></div>`;
    $('#mcancel').onclick = () => $('#mform').innerHTML = '';
    $('#msave').onclick = async () => {
      const body = { title: $('#mt').value, summary: $('#ms').value, rules: $('#mr').value.split('\n').map(s => s.trim()).filter(Boolean) };
      if (m) await api('/memory/' + m.id, { method: 'PATCH', body }); else await api('/memory', { method: 'POST', body });
      toast('편집 기억을 저장했습니다'); pageMemory(el);
    };
  };
  $('#madd').onclick = () => form(null);
  $$('[data-medit]', el).forEach(b => b.onclick = () => { form(mem.find(x => x.id === b.dataset.medit)); $('.main').scrollTo({ top: 0, behavior: 'smooth' }); });
  $$('[data-mdel]', el).forEach(b => b.onclick = async () => { if (!confirm('이 기억을 삭제할까요?')) return; await api('/memory/' + b.dataset.mdel, { method: 'DELETE' }); pageMemory(el); });
  if (mem.some(m => m.status === 'in-progress')) schedulePoll(3000);
}

// ---------------- 페이지: 설정 ----------------
// 엔진별 로그인 계정 표시 (계정마다 로그인 폴더가 따로 있다)
const ENG_NAME = { claude: 'Claude Code', codex: 'Codex' };
function acctInfo(email) { return ((S.state.accounts || {}).list || []).find(a => a.email === email); }
function acctLine(email, eng) {
  if (eng === 'local') return `<div class="acct"><span class="sdot" style="background:var(--green)"></span><span>로컬 엔진은 계정 없이 이 컴퓨터에서 규칙으로 바로 만듭니다</span></div>`;
  const acc = acctInfo(email); if (!acc) return `<div class="acct"><span class="sdot" style="background:var(--red)"></span><span>등록된 계정이 없습니다 · 설정에서 추가하세요</span></div>`;
  const a = acc.engines[eng] || {}, name = ENG_NAME[eng];
  const re = `<button class="btn sm acct-re" type="button">다시 확인</button>`;
  if (a.checking) return `<div class="acct"><span class="sdot" style="background:var(--mute)"></span><span>${name} 로그인 확인 중…</span></div>`;
  if (!a.loggedIn) return `<div class="acct col"><div class="row" style="gap:10px;width:100%"><span class="sdot" style="background:var(--red)"></span><span style="flex:1"><b>${name}</b>에 이 계정으로 아직 로그인하지 않았습니다</span>${re}</div><div class="small mute">PowerShell에서 아래 줄을 한 번 실행하고 <b>${esc(acc.email)}</b>로 로그인하세요${eng === 'claude' ? ' (Claude가 열리면 /login 입력)' : ''}:</div><code class="cmd">${esc(a.login)}</code></div>`;
  if (!a.match) return `<div class="acct col"><div class="row" style="gap:10px;width:100%"><span class="sdot" style="background:var(--red)"></span><span style="flex:1">${name}에는 <b>${esc(a.email)}</b>로 로그인되어 있습니다 (선택한 계정과 다름)</span>${re}</div><div class="small mute">이 계정으로 다시 로그인하세요:</div><code class="cmd">${esc(a.login)}</code></div>`;
  return `<div class="acct"><span class="sdot" style="background:var(--green)"></span><span><b>${name}</b> 로그인됨${a.plan ? ` <span class="chip" style="font-size:11px;padding:2px 8px">${esc(a.plan)}</span>` : ''} <span class="mute small">${esc(a.method || '')}</span></span>${re}</div>`;
}
async function refreshAccounts(after) {
  await api('/accounts/refresh', { method: 'POST' });
  setTimeout(async () => { S.state.accounts = await api('/accounts'); after && after(); }, 3000);
}

async function pageSettings(el) {
  const s = await api('/settings'); const st = S.state;
  el.innerHTML = `<div class="head"><div><h1>설정</h1><p>실행 엔진과 모델, 타이밍 기준, 검증 재시도 상한을 정합니다.</p></div></div>
  <div class="panel" style="max-width:820px">
    <div class="row"><span class="sdot" style="background:${st.claude.available ? 'var(--green)' : 'var(--red)'}"></span><b>Claude Code ${st.claude.available ? '연결됨' : '찾지 못함'}</b><span class="mute small">${esc(st.claude.version)}</span></div>
    <label class="lb">기본 실행 엔진</label><select class="inp" id="s-engine"><option value="claude">Claude Code (claude -p)</option><option value="codex">Codex (codex exec)</option><option value="local">로컬 엔진 (규칙 기반 · 오프라인)</option></select>
    <label class="lb">기본 모델</label><select class="inp" id="s-model"><option value="opus">opus</option><option value="sonnet">sonnet</option><option value="haiku">haiku</option></select>
    <label class="lb">claude 명령 경로</label><input class="inp" id="s-cmd" value="${esc(s.claudeCmd)}"><div class="hint">PATH에 claude가 없으면 전체 경로를 적으세요. 예: C:\\Users\\me\\.local\\bin\\claude.exe</div>
    <div class="row mt2"><span class="sdot" style="background:${st.codex.available ? 'var(--green)' : 'var(--red)'}"></span><b>Codex ${st.codex.available ? '연결됨' : '찾지 못함'}</b><span class="mute small">${esc(st.codex.version)} · 실행 엔진 · 이미지 생성 담당</span></div>
    <label class="lb">codex 명령 경로</label><input class="inp" id="s-codex" value="${esc(s.codexCmd || 'codex')}"><div class="hint">Codex CLI(로그인 필요). 실행 엔진으로 고르면 장면 명세를 쓰고, 이미지 생성도 맡습니다.</div>
    <label class="lb">Codex 모델</label><input class="inp" id="s-cxm" value="${esc(s.codexModel || '')}" placeholder="비워 두면 codex 기본 모델"><div class="hint">codex exec -m 에 넘길 모델 이름. 비워 두면 Codex 설정(~/.codex/config.toml)의 기본값을 씁니다.</div>
    <label class="lb">발화 속도 (자/초)</label><input class="inp" id="s-cps" type="number" step="0.5" value="${s.charsPerSec}">
    <label class="lb">검증 재시도 상한</label><input class="inp" id="s-retry" type="number" min="0" max="5" value="${s.maxRetry}"><div class="hint">상한이 없으면 생성과 검증이 끝없이 핑퐁을 칠 수 있습니다. 기본 2회.</div>
    <button class="btn dark mt2" id="s-save">저장</button></div>
  <div class="panel mt" style="max-width:820px"><h3>저장 위치</h3><div class="small mute" style="line-height:1.9">장면 클립: <code>스튜디오웹앱/projects/</code><br>데이터(JSON): <code>스튜디오웹앱/data/</code><br>에이전트 지침: <code>CLAUDE.md</code> · <code>.claude/agents/</code> · <code>.claude/skills/motion-scene/</code></div></div>`;
  $('#s-engine').value = s.engine; $('#s-model').value = s.model;
  const acc = S.state.accounts || { list: [] };
  const box = document.createElement('div'); box.className = 'panel mt'; box.style.maxWidth = '820px';
  box.innerHTML = `<h3>계정</h3><div class="small mute">새 영상을 만들 때 고른 계정으로 Claude Code·Codex를 실행합니다. 계정마다 로그인 폴더가 따로 있어서, 한 번씩만 로그인해 두면 됩니다.</div>
    ${acc.list.map(a => `<div class="acct-card"><div class="row" style="gap:10px"><b style="flex:1">${esc(a.email)}</b>${a.email === acc.current ? '<span class="chip gr">기본</span>' : `<button class="btn sm" data-def="${esc(a.email)}">기본으로</button>`}<button class="btn sm" data-del="${esc(a.email)}">삭제</button></div>
      <div class="tiny mute" style="margin:4px 0 8px">${a.separate ? '로그인 폴더: 소렉스튜디오 전용 (~/.sorex-studio/accounts)' : '로그인 폴더: 이 컴퓨터의 기본 로그인 (~/.claude, ~/.codex)'}</div>
      ${acctLine(a.email, 'claude')}<div style="height:6px"></div>${acctLine(a.email, 'codex')}</div>`).join('')}
    <div class="row mt"><input class="inp grow" id="s-newacct" placeholder="추가할 계정 이메일"><button class="btn dark" id="s-addacct">계정 추가</button></div>`;
  el.appendChild(box);
  box.querySelectorAll('.acct-re').forEach(b => b.onclick = () => { b.textContent = '확인 중…'; refreshAccounts(() => pageSettings(el)); });
  box.querySelectorAll('[data-def]').forEach(b => b.onclick = async () => { S.state.accounts = await api('/accounts/current', { method: 'PUT', body: { email: b.dataset.def } }); pageSettings(el); });
  box.querySelectorAll('[data-del]').forEach(b => b.onclick = async () => { if (!confirm(b.dataset.del + ' 계정을 목록에서 뺄까요? (로그인 폴더는 지우지 않습니다)')) return; S.state.accounts = await api('/accounts/' + encodeURIComponent(b.dataset.del), { method: 'DELETE' }); pageSettings(el); });
  $('#s-addacct').onclick = async () => { try { await api('/accounts', { method: 'POST', body: { email: $('#s-newacct').value } }); toast('추가했습니다. 로그인 상태를 확인합니다'); refreshAccounts(() => pageSettings(el)); } catch (e) { toast(e.message); } };
  $('#s-save').onclick = async () => {
    await api('/settings', { method: 'PUT', body: { engine: $('#s-engine').value, model: $('#s-model').value, claudeCmd: $('#s-cmd').value, codexCmd: $('#s-codex').value, codexModel: $('#s-cxm').value, charsPerSec: $('#s-cps').value, maxRetry: $('#s-retry').value } });
    toast('저장했습니다'); setTimeout(async () => { await refreshState(); pageSettings(el); }, 1200);
  };
}

// ---------------- 라우터 ----------------
function schedulePoll(ms) {
  clearTimeout(S.poll);
  const h = location.hash;
  S.poll = setTimeout(async () => { if (location.hash !== h || document.querySelector('textarea:focus,input:focus')) return schedulePoll(ms); await refreshState(); route(true); }, ms);
}
async function route(silent) {
  clearTimeout(S.poll);
  const parts = location.hash.slice(2).split('/');
  const el = $('#page');
  const scroll = $('.main').scrollTop;
  renderNav();
  try {
    if (!S.state) await refreshState();
    switch (parts[0]) {
      case '': await pageDashboard(el); break;
      case 'plan': await pagePlan(el); break;
      case 'videos': await pageVideos(el); break;
      case 'today': await pageVideos(el, { today: true }); break;
      case 'new': if (!silent) await pageNew(el); break;
      case 'thumbs': await pageThumbs(el); break;
      case 'jobs': await pageJobs(el); break;
      case 'styles': pageStyles(el); break;
      case 'history': await pageHistory(el); break;
      case 'images': await pageImages(el); break;
      case 'art': await pageArt(el); break;
      case 'memory': await pageMemory(el); break;
      case 'settings': await pageSettings(el); break;
      case 'video': await pageVideo(el, decodeURIComponent(parts[1]), parts[2] ? decodeURIComponent(parts[2]) : null); break;
      default: el.innerHTML = emptyBox('페이지를 찾을 수 없습니다.', '<a class="btn" href="#/">대시보드</a>');
    }
  } catch (e) { el.innerHTML = emptyBox('불러오지 못했습니다: ' + esc(e.message)); }
  if (silent) $('.main').scrollTop = scroll; else $('.main').scrollTop = 0;
}
addEventListener('hashchange', () => route());
route();
