const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
// 값에 단위가 이미 붙어 있거나 숫자가 없는 값(예: "기재 없음")이면 단위를 또 붙이지 않는다
const vu = c => { const v = String(c.value ?? ""), u = String(c.unit ?? "").trim(); return (!u || v.includes(u) || !/\d/.test(v)) ? v : v + u; };
// 최종 답의 마크다운(제목·표·목록·굵게)을 화면용으로 바꾼다. 먼저 이스케이프하므로 HTML은 들어가지 않는다
const inl = s => esc(s).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
function md(src) {
  const L = String(src ?? "").split(/\r?\n/), out = [];
  const isRow = l => /^\s*\|.*\|\s*$/.test(l), isSep = l => /^\s*\|[\s:|-]+\|\s*$/.test(l);
  const cells = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => inl(c.trim()));
  for (let i = 0; i < L.length;) {
    if (isRow(L[i])) {
      const rows = []; while (i < L.length && isRow(L[i])) rows.push(L[i++]);
      const [h, ...rest] = rows.filter(r => !isSep(r));
      out.push(`<table class="md"><thead><tr>${cells(h).map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${rest.map(r => `<tr>${cells(r).map(c => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    const l = L[i++]; let m;
    if ((m = l.match(/^#{1,4}\s+(.*)$/))) out.push(`<b class="h">${inl(m[1])}</b>`);
    else if ((m = l.match(/^\s*[-*]\s+(.*)$/))) out.push(`<div class="li">${inl(m[1])}</div>`);
    else if (!l.trim()) out.push('<div class="sp"></div>');
    else out.push(`<div>${inl(l)}</div>`);
  }
  return out.join("");
}
const num = n => (n ?? 0).toLocaleString("ko-KR");
const pct = x => x == null ? "—" : Math.round(x * 100) + "%";
let INPUTS = [], polling = null;

async function j(url, opt) { const r = await fetch(url, opt); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText); return r.json(); }

async function init() {
  const info = await j("/api/info");
  const c = info.corpus || {};
  $("#corpus").textContent = c.patents ? `특허 ${num(c.patents)}건 · ${num(c.pages)}쪽 · ${num(Math.round(c.chars_no_space / 1e4))}만 자` : "";
  $("#models").textContent = `코디네이터 ${info.models.coordinator} · 워커 ${info.models.worker} · 단일 ${info.models.single}${info.mock ? " · MOCK" : ""}${info.mock ? "" : info.key ? " · 키: " + info.key_source : " · API 키 없음"}`;
  INPUTS = await j("/api/inputs");
  $("#presets").innerHTML = INPUTS.map((x, i) => `<button data-i="${i}" title="${esc(x.question)}">${esc(x.label)}<small>${esc(x.size)}</small></button>`).join("");
  $("#presets").onclick = e => { const b = e.target.closest("[data-i]"); if (b) $("#q").value = INPUTS[+b.dataset.i].question; };
  await loadSaved();
  $("#saved").onchange = async e => { if (e.target.value) show(await j("/api/runs/" + e.target.value)); };
  $("#go").onclick = start;
  $("#tabRun").onclick = () => tab(1); $("#tabCmp").onclick = () => tab(2);
  const first = $("#saved").querySelector("option[value]:not([value=''])");
  if (first) { $("#saved").value = first.value; show(await j("/api/runs/" + first.value)); }
}

async function loadSaved() {
  const runs = await j("/api/runs");
  $("#saved").innerHTML = `<option value="">불러올 기록 고르기 (${runs.length}개)</option>` + runs.map(r =>
    `<option value="${esc(r.name)}">${esc(r.name)} · ${r.system === "team" ? "팀" : "단일"} · ${r.seconds}초 · ${num(r.tokens)}토큰${r.mock ? " · MOCK" : ""}</option>`).join("");
}

function tab(n) {
  $("#tabRun").setAttribute("aria-selected", n === 1); $("#tabCmp").setAttribute("aria-selected", n === 2);
  $("#runView").hidden = n !== 1; $("#cmpView").hidden = n !== 2;
  if (n === 2) renderCompare();
}

async function start() {
  const question = $("#q").value.trim();
  if (!question) { $("#q").focus(); return; }
  const system = document.querySelector("input[name=sys]:checked").value;
  $("#go").disabled = true; status("실행 중… 기획부터 시작합니다");
  try {
    const {job} = await j("/api/run", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({question, system})});
    $("#empty").hidden = true; $("#result").hidden = false;
    $("#summary").textContent = "실행 중입니다. 아래 시간 막대와 워커 기록이 실시간으로 채워집니다.";
    ["#ranges", "#matrix"].forEach(s => $(s).innerHTML = ""); $("#plan").innerHTML = ""; $("#workers").innerHTML = "";
    polling = setInterval(() => poll(job), 700);
  } catch (e) { status(e.message, true); $("#go").disabled = false; }
}

async function poll(job) {
  let p; try { p = await j("/api/progress/" + job); } catch (e) { return; }
  timeline(p.events, true);
  const tools = p.events.filter(e => e.kind === "tool");
  $("#workers").innerHTML = `<article class="card"><h3>실시간 기록</h3><div class="log">${tools.slice(-60).map(e => `${esc(e.who)} · ${esc(e.tool)} ${esc(e.section || "")} ${esc((e.ids || []).join(", ") || e.query || "")}`).join("<br>")}</div></article>`;
  status(`실행 중… 도구 호출 ${tools.length}번`);
  if (p.status !== "running") {
    clearInterval(polling); $("#go").disabled = false;
    if (p.status === "error") return status("오류: " + p.error, true);
    status("끝났습니다"); await loadSaved();
    const name = p.files[0]; $("#saved").value = name; show(await j("/api/runs/" + name));
  }
}

function status(t, err) { $("#status").textContent = t; $("#status").classList.toggle("err", !!err); }

function show(run) {
  $("#empty").hidden = true; $("#result").hidden = false;
  const f = run.final || {};
  const sc = f.summary_check || {};
  $("#sumCheck").className = "badge " + (sc.ok_ratio === 1 ? "ok" : sc.ok_ratio >= .9 ? "warn" : "bad");
  $("#sumCheck").textContent = `요약 숫자 대조 ${sc.numbers - (sc.unmatched || []).length}/${sc.numbers}`;
  $("#sumCheck").title = (sc.unmatched || []).length ? "표에 없는 숫자: " + sc.unmatched.join(", ") : "요약의 숫자가 모두 표나 범위에 있습니다";
  $("#runMeta").textContent = `${run.system === "team" ? "에이전트 팀" : "단일 에이전트"} · ${run.seconds}초 · 토큰 ${num(run.tokens.in + run.tokens.out)} · 약 $${run.cost} · 검색 ${run.tool_calls.search} · 읽기 ${run.tool_calls.read}${run.mock ? " · MOCK" : ""}`;
  $("#summary").innerHTML = md(f.summary || "(요약 없음)");
  $("#ranges").innerHTML = "<thead><tr><th>항목</th><th>단위</th><th>최소</th><th>최대</th><th>특허 수</th><th>예</th></tr></thead><tbody>" +
    ((f.ranges || []).map(g => `<tr><td>${esc(g.param)}</td><td>${esc(g.unit)}</td><td>${g.min}</td><td>${g.max}</td><td>${g.n_patents}</td><td class="ev">${esc(g.patents.slice(0, 3).join(", "))}</td></tr>`).join("") || `<tr><td colspan="6">원문 숫자와 대조된 조건이 없습니다</td></tr>`) + "</tbody>";
  const rows = (f.matrix || []);
  const rel = rows.filter(r => r.relevant);
  $("#matrixNote").textContent = `관련 ${rel.length}건 / 전체 ${rows.length}행 · 근거 문장 원문 대조 ${rel.filter(r => r.quote_ok).length}/${rel.length}`;
  $("#matrix").innerHTML = "<thead><tr><th>특허</th><th>처리 방식 · 공정</th><th>운전 조건 (원문 대조)</th><th>대상 · 결과</th><th>근거 문장</th><th>워커</th></tr></thead><tbody>" +
    rows.map(r => `<tr${r.relevant ? "" : ' style="opacity:.5"'}><td class="id">${esc(r.patent_id)}<small>${esc(r.title)}</small></td>
      <td>${esc(r.method)}${r.process ? `<div class="ev">${esc(r.process)}</div>` : ""}</td>
      <td>${r.conditions.map(c => `${esc(c.name)} ${esc(vu(c))} ${c.ok === true ? '<span class="ck ok">✓</span>' : c.ok === false ? '<span class="ck bad">✗</span>' : ""}`).join("<br>") || '<span class="ev">—</span>'}</td>
      <td>${(r.targets || []).map(t => `${esc(t.substance)} ${esc(t.result)}`).join("<br>")}</td>
      <td class="ev"><span class="ck ${r.quote_ok ? "ok" : "bad"}">${r.quote_ok ? "✓" : "✗"}</span> ${esc(r.evidence)}</td>
      <td class="ev">${esc(r.source)}</td></tr>`).join("") + "</tbody>";
  if (run.system === "team") { plan(run); workers(run); } else { single(run); }
  timeline(run.events || [], false);
}

function plan(run) {
  const p = run.plan;
  $("#planTitle").textContent = "코디네이터가 나눈 과제";
  $("#plan").innerHTML = `<p class="kv">검색어 ${p.queries.length}개 → 후보 ${p.candidates.length}건 → 과제 ${run.tasks.length}개 · 뺀 후보 ${p.skipped.length}건 · ${p.seconds}초</p>
    <div class="chips">${p.queries.map(q => `<span class="chip">${esc(q)}</span>`).join("")}</div>
    <p class="kv">나눈 기준: ${esc(p.reason)}</p>` +
    run.tasks.map(t => `<div class="task"><b>${esc(t.tid)} · ${esc(t.title)}</b> <span class="ids">특허 ${t.patent_ids.length}건</span><p>${esc(t.instruction)}</p><div class="ids">${esc(t.patent_ids.join(", "))}</div></div>`).join("");
}

function workers(run) {
  const rv = {}; (run.reviews || []).forEach(v => rv[v.tid + "#" + v.attempt] = v);
  $("#workers").innerHTML = run.workers.map(w => {
    const v = rv[w.tid + "#" + w.attempt] || {};
    const cls = w.error ? "fail" : w.attempt > 1 ? "redo" : "";
    const dur = (w.end - w.start).toFixed(1);
    return `<article class="card wk ${cls}">
      <h3>${esc(w.tid)}${w.attempt > 1 ? " · 다시 맡김" : ""} — ${esc(w.title)}</h3>
      <div class="stats"><span class="badge">특허 ${w.patent_ids.length}건</span><span class="badge">읽기 ${w.read_calls}번</span><span class="badge">토큰 ${num(w.usage.in + w.usage.out)}</span><span class="badge">${dur}초 (${w.start}→${w.end})</span><span class="badge">행 ${w.rows.length}</span>
      ${v.tid ? `<span class="badge ${v.quote_fail > 0 ? "warn" : "ok"}">근거 불일치 ${pct(v.quote_fail)}</span><span class="badge ${v.coverage < 1 ? "warn" : "ok"}">맡은 특허 커버 ${pct(v.coverage)}</span>${v.redo ? '<span class="badge bad">점검: 다시 맡김</span>' : '<span class="badge ok">점검 통과</span>'}` : ""}</div>
      <div class="instr"><b>받은 지시</b> ${esc(w.instruction)}</div>
      ${w.feedback ? `<div class="fb"><b>다시 맡긴 이유</b>\n${esc(w.feedback)}</div>` : ""}
      ${w.error ? `<div class="err">${esc(w.error)}</div>` : ""}
      <div class="scroll"><table><thead><tr><th>특허</th><th>돌려준 결과</th><th>근거</th></tr></thead><tbody>
      ${w.rows.map(r => `<tr><td class="id">${esc(r.patent_id)}</td><td>${esc(r.method)}<div class="ev">${r.conditions.map(c => esc(c.name + " " + vu(c))).join(" · ")}</div></td><td class="ev">${esc(r.evidence)}</td></tr>`).join("")}
      </tbody></table></div>
      ${w.note ? `<p class="kv" style="margin-top:8px">워커 메모: ${esc(w.note)}</p>` : ""}
    </article>`;
  }).join("");
}

function single(run) {
  const s = run.single;
  $("#planTitle").textContent = "단일 에이전트 조건";
  $("#plan").innerHTML = `<p class="kv">같은 도구(search_patents, read_patents)와 팀이 쓴 만큼의 호출 예산: 검색 ${run.budget.search}번, 읽기 ${run.budget.read}번. 실제 사용: 검색 ${s.search_calls}번, 읽기 ${s.read_calls}번. 모델 ${esc(run.models.single)}.</p>`;
  $("#workers").innerHTML = `<article class="card wk single"><h3>단일 에이전트 — 혼자 검색·읽기·종합</h3>
    <div class="stats"><span class="badge">읽은 특허 ${s.read_ids.length}건</span><span class="badge">토큰 ${num(s.usage.in + s.usage.out)}</span><span class="badge">${run.seconds}초</span></div>
    ${s.error ? `<div class="err">${esc(s.error)}</div>` : ""}</article>`;
}

function timeline(events, live) {
  const t0 = events.length ? events[0].t : 0;
  const spans = {};
  for (const e of events) {
    if (e.kind === "start") spans[e.who] = {s: e.t - t0, e: null, title: e.title};
    if (e.kind === "end" && spans[e.who]) { spans[e.who].e = e.t - t0; spans[e.who].err = e.error; }
  }
  const now = events.length ? events[events.length - 1].t - t0 : 0;
  const total = Math.max(1, ...Object.values(spans).map(x => x.e ?? now));
  const order = Object.entries(spans).sort((a, b) => a[1].s - b[1].s);
  $("#timeline").innerHTML = order.map(([who, x]) => {
    const end = x.e ?? now, cls = ["plan", "review", "synthesize", "single"].includes(who) ? who : who.endsWith("#2") ? "redo" : "";
    const name = {plan: "기획", review: "점검", synthesize: "종합", single: "단일 에이전트"}[who] || who;
    return `<div class="tl ${cls} ${x.err ? "fail" : ""} ${x.e == null && live ? "run" : ""}" title="${esc(x.title || "")}"><span>${esc(name)}</span><div class="bar"><i style="left:${x.s / total * 100}%;width:${Math.max(.6, (end - x.s) / total * 100)}%"></i></div><span>${(end - x.s).toFixed(1)}초</span></div>`;
  }).join("") || '<p class="kv">기록 없음</p>';
}

async function renderCompare() {
  const c = await j("/api/compare");
  if (!c.mean) { $("#cmp").innerHTML = '<p class="empty">아직 비교 기록이 없습니다. 실행_비교.bat 으로 compare.py 를 돌리면 여기에 나옵니다.</p>'; return; }
  $("#cmpHead").textContent = `${c.made} · 코디네이터 ${c.models.coordinator}, 워커 ${c.models.worker}, 단일 ${c.models.single} · 단일 에이전트에는 같은 도구와 팀이 실제로 쓴 만큼의 검색·읽기 호출 예산을 줬습니다.`;
  const higher = new Set(["relevant", "ref_found", "ref_precision", "evidence_ok", "number_ok", "filled", "summary_num_ok"]);
  const lower = new Set(["tokens", "cost", "seconds"]);
  $("#cmp").innerHTML = `<div class="cmpgrid">` + INPUTS.filter(i => c.mean[i.id]).map(i => {
    const a = c.mean[i.id], t = a.team || {}, s = a.single || {};
    return `<article class="card cmp"><h2>${esc(i.label)} <small>입력 크기 ${esc(i.size)} · ${t.runs || 0}회씩</small></h2><div class="q">${esc(i.question)}</div>
      <table><thead><tr><th>지표</th><th>팀</th><th>단일</th></tr></thead><tbody>${c.metrics.map(m => {
        const tv = t[m.key], sv = s[m.key];
        const better = (tv != null && sv != null && tv !== sv) ? ((higher.has(m.key) ? tv > sv : lower.has(m.key) ? tv < sv : null)) : null;
        return `<tr title="${esc(m.why)}"><td>${esc(m.label)}</td><td class="num ${better === true ? "better" : ""}">${tv ?? "—"}</td><td class="num ${better === false ? "better" : ""}">${sv ?? "—"}</td></tr>`;
      }).join("")}</tbody></table></article>`;
  }).join("") + `</div>`;
}

init().catch(e => status(e.message, true));
