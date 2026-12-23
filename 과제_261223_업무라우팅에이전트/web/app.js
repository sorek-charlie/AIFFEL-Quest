// 업무 메시지 라우터 — 데모 화면 스크립트
// 1) 서버(app.py)에 연결되면 /api/route 결과(OpenAI + LangGraph)를 쓴다. 서버 오류는 숨기지 않고 화면에 보여 준다.
// 2) 파일로 열었을 때처럼 서버가 없으면, 화면 안의 간단한 규칙으로 흉내 낸 '견본 모드' 결과를 보여 준다.
// 서버 응답 모양(RouteResult): {category, confidence, source, votes[], handoff, reason, extra,
//   masked, result{...}, evidence{file, lines[], mark}, trace[{step, note, ms, state, votes?}]}
{
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const TAU = 0.6;
  const CATS = ['일정', '지출', '지원사업', '설비 기술', '범위 밖'];
  const PRIORITY = ['설비 기술', '지출', '일정', '지원사업'];
  const DAYS = ['일', '월', '화', '수', '목', '금', '토'];

  // ── 날짜 도우미 (로컬 날짜 기준)
  const today = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return d; };
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const toD = (x) => (x instanceof Date ? x : typeof x === 'string' && /^\d{4}-\d{2}-\d{2}/.test(x) ? new Date(+x.slice(0, 4), +x.slice(5, 7) - 1, +x.slice(8, 10)) : null);
  const fmtDate = (x) => { const d = toD(x); return d ? `${d.getMonth() + 1}월 ${d.getDate()}일 (${DAYS[d.getDay()]})` : '날짜 없음'; };
  const hash = (s) => { let h = 7; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; };

  function parseDate(t) {
    const base = today();
    if (/모레/.test(t)) return addDays(base, 2);
    if (/내일/.test(t)) return addDays(base, 1);
    if (/그제|그저께/.test(t)) return addDays(base, -2);
    if (/어제/.test(t)) return addDays(base, -1);
    if (/오늘/.test(t)) return base;
    const md = t.match(/(\d{1,2})월\s*(\d{1,2})일/);
    if (md) { const d = new Date(base.getFullYear(), +md[1] - 1, +md[2]); return d; }
    const wd = t.match(/(다음\s*주\s*)?([월화수목금토일])요일/);
    if (wd) { const target = DAYS.indexOf(wd[2]); let diff = (target - base.getDay() + 7) % 7 || 7; if (wd[1]) diff += 7; return addDays(base, diff); }
    return null;
  }
  function parseTime(t) {
    const m = t.match(/(오전|오후)?\s*(\d{1,2})\s*시(\s*(\d{1,2})\s*분|\s*반)?/);
    if (!m) return null;
    let h = +m[2]; const min = m[4] ? +m[4] : (m[3] && /반/.test(m[3]) ? 30 : 0);
    if (m[1] === '오후' && h < 12) h += 12;
    if (!m[1] && h >= 1 && h <= 7) h += 12; // 업무 시간 가정: '3시'는 15시
    return `${String(h).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
  }

  // ── 전처리: 개인정보 가리기
  function mask(t) {
    let n = 0;
    const out = t
      .replace(/[가-힣]{1,3}(?=\s?(부장|과장|대리|차장|팀장|사장|대표|이사|실장|주임)(님)?)/g, () => { n++; return '[이름]'; })
      .replace(/01[0-9]-?\d{3,4}-?\d{4}/g, () => { n++; return '[전화]'; })
      .replace(/\b\d{3,6}-\d{2,6}-\d{2,7}\b/g, () => { n++; return '[계좌]'; });
    return { text: out, count: n };
  }

  // ── 규칙 필터
  const RX = {
    money: /(\d[\d,]*)\s*원|(\d+(?:\.\d+)?)\s*만\s*원/,
    expense: /결제|법카|법인카드|카드|영수증|지출|구입|샀|점심|저녁|식대|주유|택시|비용/,
    sched: /잡아|일정|미팅|회의|약속|방문|예약|만나/,
    equip: /\bRO\b|\bUV\b|전기분해|차압|유량|유속|펌프|전극|역삼투|램프|침출수|전압|전류|막\s?오염/i,
    grant: /지원\s?사업|공고|마감|보조금|바우처|자부담|신청\s?자격|스마트\s?공장/,
    risk: /감전|누수|누출|화재|약품\s?유출|폭발|연기/,
    out: /영화|날씨|노래|게임|맛집|주식\s?추천|운세|여행/,
    vague: /^(그거|이거|저거|그것|이것)|알아서|처리해\s?줘$/,
  };
  function amountOf(t) {
    const m = t.match(RX.money); if (!m) return null;
    return m[1] ? +m[1].replace(/,/g, '') : Math.round(+m[2] * 10000);
  }
  function ruleHits(t) {
    const hits = [];
    if (RX.equip.test(t)) hits.push('설비 기술');
    if (RX.money.test(t) && RX.expense.test(t)) hits.push('지출');
    if ((parseDate(t) || parseTime(t)) && RX.sched.test(t)) hits.push('일정');
    if (RX.grant.test(t)) hits.push('지원사업');
    return PRIORITY.filter((c) => hits.includes(c));
  }
  // LLM 다섯 번 투표 흉내 (견본): 같은 문장은 늘 같은 결과
  function fakeVotes(t) {
    if (RX.out.test(t)) return Array(5).fill('범위 밖');
    if (RX.vague.test(t.trim())) return ['범위 밖', '일정', '범위 밖', '지출', '일정'];
    const pool = ['범위 밖', '범위 밖', '범위 밖', CATS[hash(t) % 4], CATS[(hash(t) >> 3) % 4]];
    return pool;
  }

  // ── 범주별 처리 (견본 근거)
  function handleSchedule(t) {
    const date = parseDate(t), time = parseTime(t);
    const place = (t.match(/(\S+)에서/) || [])[1] || (t.match(/(\S+\s?(현장|공장|사무실|본사))/) || [])[1] || '';
    const kw = (t.match(/(\S+\s)?(미팅|회의|방문|약속|예약)/) || []);
    const before = (kw[1] || '').trim().replace(/에서$/, '');
    const title = !kw[0] ? '일정' : before && !place.includes(before) ? `${before} ${kw[2]}` : place ? `${place} ${kw[2]}` : kw[2];
    const who = (t.match(/([가-힣]{1,3})\s?(부장|과장|대리|차장|팀장|사장|대표|이사|실장)님?/) || [])[2];
    const need = [];
    if (!date) need.push('날짜'); if (!time) need.push('시간');
    return {
      kind: 'schedule', need, date, time, title,
      place: place || '—', who: who ? `[이름] ${who}님` : '—', tool: 'create_event', model: '소형',
      evidence: { file: '입력 문장 + 오늘 날짜', lines: [`오늘: ${fmtDate(today())}`, `찾은 값: ${date ? fmtDate(date) : '날짜 없음'} · ${time || '시간 없음'}`], mark: 1 },
    };
  }
  function handleExpense(t) {
    const amt = amountOf(t); const date = parseDate(t) || today();
    const vendor = (t.match(/(\S+)에서/) || [])[1] || (/거래처/.test(t) ? '거래처 · 이름 확인 필요' : '—');
    const acct = /(점심|저녁|식대|회식)/.test(t) ? (/거래처|손님|고객/.test(t) ? '접대비' : '복리후생비') : /공구|부품|자재|소모/.test(t) ? '소모품비' : /주유|택시|교통|주차/.test(t) ? '여비교통비' : '기타';
    const pay = /법카|법인\s?카드/.test(t) ? '법인카드' : /카드/.test(t) ? '카드' : /현금/.test(t) ? '현금' : /이체|계좌/.test(t) ? '계좌이체' : '—';
    return {
      kind: 'expense', amt, date, vendor, acct, pay, tool: 'append_expense', model: '소형',
      evidence: { file: 'docs/expense_codes.md · 계정과목 표 · 견본', lines: ['복리후생비: 직원 식대 · 간식', '접대비: 거래처 · 고객과의 식사', '소모품비: 공구 · 부품 · 사무용품'], mark: acct === '접대비' ? 1 : acct === '소모품비' ? 2 : 0 },
    };
  }
  function handleGrant(t) {
    const due = addDays(today(), 12);
    const isShare = /자부담|비율|부담금/.test(t);
    return {
      kind: 'grant', due, tool: 'search_docs', model: '중형',
      answer: isShare
        ? ['자부담은 총사업비의 50%입니다.', '나머지 50%는 정부 지원금으로 충당합니다.']
        : [`신청 마감은 ${fmtDate(due)} 18시입니다.`, '온라인 접수만 받고, 마감 뒤 제출은 받지 않습니다.'],
      cite: isShare ? '§5 지원 내용' : '§3 신청 기간',
      evidence: {
        file: `docs/grants/smart-factory.md · ${isShare ? '§5 지원 내용' : '§3 신청 기간'} · 견본`,
        lines: isShare ? ['5.1 지원 한도는 기업당 1억 원 이내로 한다.', '5.2 총사업비의 50%는 기업이 부담한다.', '5.3 부가세는 지원 대상이 아니다.'] : ['3.1 접수는 공고일부터 시작한다.', `3.2 마감은 ${fmtDate(due)} 18:00로 한다.`, '3.3 온라인 접수만 받는다.'],
        mark: 1,
      },
    };
  }
  const MANUAL = {
    RO: { ch: 'RO.md · 4장 막 오염', steps: ['전처리 카트리지 필터의 차압부터 확인합니다.', '유량 · 수온으로 보정한 차압을 시운전 기준값과 비교합니다.', '기준보다 15% 이상 높으면 막 세정을 검토합니다.'], caution: '약품 세정은 설비 담당자 승인 후 진행합니다.', lines: ['4.1 막 차압은 유량과 수온으로 보정한 값으로 비교한다.', '4.2 보정 차압이 시운전 기준값보다 15% 이상 높으면 세정을 검토한다.', '4.3 약품 세정은 설비 담당자 승인 후 진행한다.'] },
    UV: { ch: 'UV.md · 3장 출력 저하', steps: ['램프 사용 시간을 교체 주기와 비교합니다.', '석영 슬리브의 물때를 확인하고 닦습니다.', 'UV 강도 센서 값을 기준값과 비교합니다.'], caution: '점검 전 전원을 끄고, 켜진 램프를 맨눈으로 보지 않습니다.', lines: ['3.1 램프는 정해진 사용 시간이 지나면 교체한다.', '3.2 슬리브 오염은 출력 저하의 흔한 원인이다.', '3.3 강도 센서 값이 기준 아래면 원인을 순서대로 찾는다.'] },
    전기분해: { ch: '전기분해.md · 5장 효율 저하', steps: ['전극 표면의 스케일과 부식을 확인합니다.', '전압 · 전류를 운전 기록과 비교합니다.', '효율이 떨어지면 극성 전환 · 세척 주기를 확인합니다.'], caution: '전극 점검은 전원을 차단한 뒤 진행합니다.', lines: ['5.1 전극 스케일은 전류 효율을 떨어뜨린다.', '5.2 전압 상승 · 전류 하락이 함께 보이면 전극을 점검한다.', '5.3 세척 주기는 운전 기록으로 정한다.'] },
    유량: { ch: '유량.md · 2장 유량 이상', steps: ['유량계 표시값과 실제 배출량을 비교합니다.', '펌프 흡입 쪽 스트레이너 막힘을 확인합니다.', '밸브 개도와 운전 압력을 기록과 비교합니다.'], caution: '펌프 분해 점검은 정지 · 잠금 후 진행합니다.', lines: ['2.1 표시 유량과 실측 유량의 차이를 먼저 본다.', '2.2 흡입 쪽 막힘은 유량 저하의 흔한 원인이다.', '2.3 밸브 개도 변경은 기록으로 남긴다.'] },
  };
  function handleEquip(t) {
    const key = /\bUV\b|램프/i.test(t) ? 'UV' : /전기분해|전극|전압|전류/.test(t) ? '전기분해' : /유량|유속|펌프/.test(t) ? '유량' : 'RO';
    const m = MANUAL[key];
    return { kind: 'equip', key, steps: m.steps, caution: m.caution, tool: `search_docs("${key}")`, model: '대형', evidence: { file: `docs/manual/${m.ch} · 견본`, lines: m.lines, mark: 1 } };
  }

  // ── 견본 라우터 (서버가 없을 때)
  function mockRoute(text) {
    const t = text.trim();
    const mk = mask(t);
    const hits = ruleHits(t);
    let category, confidence, votes = null, source;
    if (hits.length) { category = hits[0]; confidence = 1; source = 'rule'; }
    else {
      votes = fakeVotes(t);
      const tally = {}; votes.forEach((v) => (tally[v] = (tally[v] || 0) + 1));
      category = Object.entries(tally).sort((a, b) => b[1] - a[1])[0][0];
      confidence = tally[category] / 5; source = 'llm';
    }
    let handoff = false, reason = '';
    if (category === '범위 밖') { handoff = true; reason = confidence < TAU ? `확신도 ${Math.round(confidence * 100)}%가 기준 ${TAU * 100}%보다 낮음` : '업무 범위 밖 요청'; }
    else if (confidence < TAU) { handoff = true; reason = `확신도 ${Math.round(confidence * 100)}%가 기준 ${TAU * 100}%보다 낮음`; }
    if (RX.risk.test(t)) { handoff = true; reason = '위험 단어가 있어 사람이 먼저 확인'; }
    let result = null;
    if (!handoff) {
      result = category === '일정' ? handleSchedule(t) : category === '지출' ? handleExpense(t) : category === '지원사업' ? handleGrant(t) : handleEquip(t);
      if (result.kind === 'expense' && result.amt > 1000000) { handoff = true; reason = '지출 100만 원 초과'; }
      if (result.kind === 'schedule' && result.need.length) { handoff = true; reason = `${result.need.join(' · ')}를 찾지 못함 — 짐작하지 않음`; }
    }
    const h = hash(t);
    const trace = [
      { step: '전처리', note: mk.count ? `개인정보 ${mk.count}개 가림` : '가릴 개인정보 없음', ms: 2 + (h % 3) },
      { step: '규칙 필터', note: hits.length ? `${hits.join(' · ')} 패턴` : '확실한 패턴 없음', ms: 1 + (h % 2) },
      source === 'rule'
        ? { step: 'LLM 투표', note: '규칙이 확실해서 건너뜀', ms: 0, state: 'skipped' }
        : { step: 'LLM 투표 · 소형', note: `${votes.filter((v) => v === category).length} / 5 같은 답`, ms: 820 + (h % 400), votes: votes.map((v) => v === category) },
      { step: '넘기기 판단', note: handoff ? reason : `통과 (기준 τ ${TAU})`, ms: 1, state: handoff ? 'hold' : '' },
    ];
    if (!handoff) {
      trace.push({ step: `범주 처리 · ${result.model}`, note: `도구 ${result.tool}`, ms: (result.model === '대형' ? 2600 : result.model === '중형' ? 1500 : 700) + (h % 300) });
      trace.push({ step: '결과 검증', note: result.kind === 'expense' || result.kind === 'schedule' ? '금액 · 날짜가 입력과 일치' : '답의 숫자가 근거에 있음', ms: 3 });
    } else {
      trace.push({ step: '확인 필요 목록', note: '처리하지 않고 담당자에게', ms: 1, state: 'hold' });
    }
    const extra = hits.length > 1 ? `추가 요청 있음: ${hits.slice(1).join(' · ')} (우선순위가 높은 하나만 처리)` : '';
    return { category, confidence, source, votes, handoff, reason, extra, masked: mk.text, result, trace, demo: true };
  }

  // ── 서버 연결
  let LIVE = null, HEALTH = null;
  async function probe() {
    if (location.protocol === 'file:') return false;
    const ctl = new AbortController(); const t = setTimeout(() => ctl.abort(), 1500);
    try { const r = await fetch('/api/health', { signal: ctl.signal }); if (!r.ok) return false; HEALTH = await r.json(); return true; }
    catch { return false; } finally { clearTimeout(t); }
  }
  async function post(url, body, ms = 120000) {
    const ctl = new AbortController(); const timer = setTimeout(() => ctl.abort(), ms);
    try {
      const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal: ctl.signal });
      let j = null; try { j = await r.json(); } catch { /* 본문 없음 */ }
      if (!r.ok) throw new Error((j && j.detail) || `서버 오류 ${r.status}`);
      return j;
    } catch (e) {
      if (e.name === 'AbortError') throw new Error('2분 안에 답이 오지 않았습니다. 잠시 뒤 다시 눌러 주세요.');
      if (e instanceof TypeError) throw new Error('서버에 연결하지 못했습니다. start.bat 창이 켜져 있는지 확인해 주세요.');
      throw e;
    } finally { clearTimeout(timer); }
  }
  const callApi = (text) => post('/api/route', { message: text });

  // ── 그리기
  const SOURCE = { rule: '규칙', llm: 'LLM 투표', memory: '비슷한 기록', guide: '안내 답' };
  function ring(conf, hold) {
    const C = 2 * Math.PI * 44, off = C * (1 - conf);
    return `<div class="ring${hold ? ' hold' : ''}" role="img" aria-label="확신도 ${Math.round(conf * 100)}퍼센트"><svg viewBox="0 0 108 108"><circle class="bg" cx="54" cy="54" r="44"/><circle class="fg" cx="54" cy="54" r="44" stroke-dasharray="${C.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"/></svg><div><b>${Math.round(conf * 100)}%</b><small>확신도</small></div></div>`;
  }
  function outHTML(d) {
    if (d.handoff) {
      return `<div class="out" data-run="${esc(d.run_id ?? '')}"><h4>결과</h4><div class="card held"><p><b>처리하지 않았습니다.</b></p><p>${esc(d.reason)}. 담당자 확인 목록에 넣었습니다.</p>
        <div class="actions" role="group" aria-label="정답 범주 고르기">${CATS.map((c) => `<button type="button" class="btn line pick" data-c="${esc(c)}">${esc(c)}</button>`).join('')}</div>
        <p class="toast" id="pickMsg">담당자는 여기서 정답 범주를 고릅니다. 고른 결과는 평가셋 후보로 쌓입니다.</p></div></div>`;
    }
    const r = d.result;
    if (r.kind === 'schedule') {
      return `<div class="out" data-run="${esc(d.run_id ?? '')}"><h4>일정 카드 · 미리보기</h4><div class="card ev-card"><div class="big-date"><b>${esc(r.time)}</b><small>${esc(fmtDate(r.date))}</small></div>
        <dl class="kv"><dt>제목</dt><dd>${esc(r.title)}</dd><dt>장소</dt><dd>${esc(r.place)}</dd><dt>참석</dt><dd>${esc(r.who)}</dd></dl></div>
        <div class="actions"><button type="button" class="btn fill act" data-confirm="1" data-msg="미리보기만 했습니다. 서버에 연결되면 이 버튼을 누를 때만 캘린더에 등록합니다.">캘린더에 등록</button><button type="button" class="btn line act" data-msg="고칠 내용을 메시지에 넣어 다시 보내 주세요.">고치기</button></div><p class="toast" role="status"></p></div>`;
    }
    if (r.kind === 'expense') {
      return `<div class="out" data-run="${esc(d.run_id ?? '')}"><h4>지출 한 줄 · 미리보기</h4><div class="card"><div class="amount">${esc((r.amt ?? 0).toLocaleString('ko-KR'))}원</div>
        <dl class="kv" style="margin-top:12px"><dt>날짜</dt><dd>${esc(fmtDate(r.date))}</dd><dt>거래처</dt><dd>${esc(r.vendor)}</dd><dt>계정</dt><dd>${esc(r.acct)}</dd><dt>결제</dt><dd>${esc(r.pay)}</dd></dl></div>
        <div class="actions"><button type="button" class="btn fill act" data-confirm="1" data-msg="미리보기만 했습니다. 서버에 연결되면 이 버튼을 누를 때만 지출 기록에 추가합니다.">지출 기록에 추가</button></div><p class="toast" role="status"></p></div>`;
    }
    if (r.kind === 'guide') {
      return `<div class="out"><h4>안내 답변</h4><div class="card answer">${r.answer.map((a) => `<p>${esc(a)}</p>`).join('')}</div></div>`;
    }
    if (r.kind === 'grant') {
      return `<div class="out"><h4>답변 · 근거와 함께</h4><div class="card answer">${r.answer.map((a, i) => `<p>${esc(a)}${i === 0 ? `<span class="cite">${esc(r.cite)}</span>` : ''}</p>`).join('')}<p style="color:var(--sub);font-size:14px;margin:6px 0 0">견본 공고문 기준입니다. 실제 공고의 원문으로 바꿔 씁니다.</p></div></div>`;
    }
    return `<div class="out"><h4>점검 순서 · ${esc(r.key)}</h4><div class="card"><ol class="steps">${r.steps.map((s) => `<li>${esc(s)}</li>`).join('')}</ol><div class="caution">안전: ${esc(r.caution)}</div></div></div>`;
  }
  function sideHTML(d) {
    const trace = d.trace.map((s) => `<li class="${s.state || ''}"><span class="ms">${s.ms ? esc(s.ms) + ' ms' : ''}</span><b>${esc(s.step)}</b><span>${esc(s.note)}</span>${s.votes ? `<span class="vote" aria-label="다섯 표 중 ${s.votes.filter(Boolean).length}표 일치">${s.votes.map((v) => `<i class="${v ? 'on' : 'off'}"></i>`).join('')}</span>` : ''}</li>`).join('');
    let ev = '';
    const e = d.result && d.result.evidence;
    const searchedOnly = d.handoff && /찾지 못함/.test(d.reason || '');
    if (e && searchedOnly) ev = `<h4>찾아본 부분</h4><div class="evid"><small>${esc(e.file)} · 답이 될 줄이 없어 쓰지 않음</small>${e.lines.map((l) => `<div>${esc(l)}</div>`).join('')}</div>`;
    else if (e) ev = `<h4>근거</h4><div class="evid"><small>${esc(e.file)}</small>${e.lines.map((l, i) => (i === e.mark ? `<div><mark>${esc(l)}</mark></div>` : `<div>${esc(l)}</div>`)).join('')}</div>`;
    else if (d.result && d.result.kind === 'guide') ev = `<h4>근거</h4><div class="evid"><small>읽은 문서 없음</small>사람이 미리 써 둔 안내 답입니다.</div>`;
    else ev = `<h4>근거</h4><div class="evid"><small>읽은 문서 없음</small>범주를 정하지 못해 어떤 문서도 읽지 않았습니다.</div>`;
    const checks = (d.checks || []).length ? `<h4>결과 검증</h4><ul class="checks">${d.checks.map((c) => `<li class="${c.ok ? 'ok' : 'no'}"><b>${c.ok ? '통과' : '걸림'}</b>${esc(c.name)}<span>${esc(c.note)}</span></li>`).join('')}</ul>` : '';
    const c = d.cost;
    const cost = c ? `<p class="cost">LLM 호출 ${c.calls}번 · 토큰 ${(c.prompt_tokens + c.completion_tokens).toLocaleString('ko-KR')} · ${c.usd != null ? '약 $' + c.usd.toFixed(4) : '단가 미설정'} · 전체 ${((d.total_ms || 0) / 1000).toFixed(1)}초</p>` : '';
    return `<h4>어떻게 골랐나</h4><ol class="trace">${trace}</ol>${ev}${checks}<p class="masked">LLM에 보낸 문장: <code>${esc(d.masked)}</code></p>${cost}`;
  }
  function replayLine(d) {
    if (!d.replay) return '';
    const p = d.replay, miss = p.expected && p.expected !== d.category;
    return `<p class="r-replay">지난 기록 다시 보기 · ${esc(fmtTs(p.ts))} · ${esc(p.origin)}${miss ? ` · <b>기대 항목은 ${esc(p.expected)} (고른 범주와 다름)</b>` : ''}</p>`;
  }
  function render(d) {
    const hold = d.handoff;
    $('#result').innerHTML = `<div class="r-main">${replayLine(d)}<div class="r-head"><div><span class="r-kicker">고른 범주 · ${SOURCE[d.source] || 'LLM 투표'}</span><div class="r-cat">${esc(hold && d.category === '범위 밖' ? '범위 밖' : d.category)}</div>
      <span class="r-state ${hold ? 'hold' : 'ok'}">${hold ? '확인 필요 · 넘김' : '처리 완료'}</span>${d.extra ? `<div class="r-extra">${esc(d.extra)}</div>` : ''}</div>${ring(d.confidence, hold)}</div>${outHTML(d)}</div>
      <aside class="r-side" aria-label="판단 과정과 근거">${sideHTML(d)}</aside>`;
  }

  async function run(text) {
    const t = (text ?? $('#msg').value).trim();
    if (!t) { $('#msg').focus(); return; }
    const box = $('#result'), btn = $('#runBtn');
    box.classList.add('loading'); box.setAttribute('aria-busy', 'true'); btn.disabled = true; btn.textContent = '처리하는 중';
    if (LIVE === null) { LIVE = await probe(); setMode(LIVE); if (LIVE) loadScores(); else renderHist(); }
    let d;
    if (LIVE) {
      try { d = await callApi(t); }
      catch (e) { renderError(e.message); box.classList.remove('loading'); box.setAttribute('aria-busy', 'false'); btn.disabled = false; btn.textContent = '분류하고 처리'; return; }
    } else d = mockRoute(t);
    render(d);
    if (LIVE) loadHistory(d.category);
    box.classList.remove('loading'); box.setAttribute('aria-busy', 'false'); btn.disabled = false; btn.textContent = '분류하고 처리';
  }
  function renderError(msg) {
    $('#result').innerHTML = `<div class="r-main"><div class="out"><h4>처리하지 못했습니다</h4><div class="card held"><p><b>${esc(msg)}</b></p><p>서버 창(start.bat)에 같은 오류가 찍혀 있습니다. 고친 뒤 다시 눌러 주세요.</p></div></div></div>`;
  }
  async function loadScores() {
    try {
      const r = await fetch('/api/eval/latest'); const j = await r.json(); if (!j.ready) return;
      const pct = (x) => (x == null ? '—' : Math.round(x * 100) + '%');
      const f2 = (x) => (x == null ? '—' : x.toFixed(2));
      const T = j.tune || {}, H = j.holdout;
      const parts = [['조정용 정확도', pct(T.accuracy)], ['조정용 macro F1', f2(T.macro_f1)], ['holdout 정확도', H ? pct(H.accuracy) : '채점 전'], ['holdout macro F1', H ? f2(H.macro_f1) : '채점 전'], ['처리 채점 통과', pct(T.processing_pass)], ['넘긴 비율', pct(T.handoff_rate)]];
      const box = $('.score-empty'); box.classList.add('scored');
      box.innerHTML = parts.map(([k, v]) => `<span>${esc(k)} <b>${esc(v)}</b></span>`).join('');
      $('#numbers .lede').textContent = `${j.when} 채점 결과 (${j.config || ''}). 자세한 내용은 reports 폴더의 보고서에 있습니다.`;
    } catch { /* 점수 없음 */ }
  }
  function setMode(live) {
    const m = $('#mode');
    m.textContent = !live ? '견본 모드' : HEALTH && HEALTH.provider === 'fake' ? '서버 연결됨 · 가짜 모델' : HEALTH && !HEALTH.key_set ? '서버 연결됨 · 키 없음' : '서버 연결됨 · OpenAI';
    m.classList.toggle('live', live);
    $('#modeNote').hidden = live;
  }

  // ── 지난 기록 (항목별 최근 100개)
  let HIST = null, histCat = '일정', histOn = null;
  const fmtTs = (ts) => { const m = String(ts || '').match(/^\d{4}-(\d{2})-(\d{2})T(\d{2}):(\d{2})/); return m ? `${+m[1]}.${+m[2]} ${m[3]}:${m[4]}` : ''; };
  async function loadHistory(focus) {
    try {
      const r = await fetch('/api/history?limit=100'); if (!r.ok) return;
      HIST = await r.json();
      if (focus && HIST[focus]) histCat = focus;
      renderHist();
    } catch { /* 서버 없음 */ }
  }
  function renderHist() {
    document.querySelectorAll('.tab').forEach((b) => {
      const c = b.dataset.cat; b.setAttribute('aria-pressed', String(c === histCat));
      b.querySelector('.n').textContent = HIST && HIST[c] ? HIST[c].total : '';
    });
    const box = $('#histList');
    if (!HIST) { box.innerHTML = `<p class="h-empty">서버에 연결하면 실행한 결과가 항목별로 여기에 쌓입니다. 지금은 견본 모드라 저장하지 않습니다.</p>`; return; }
    const g = HIST[histCat] || { total: 0, items: [] };
    $('#histNote').textContent = g.total > g.items.length ? `${histCat} 전체 ${g.total}개 중 최근 ${g.items.length}개입니다. 줄을 누르면 위 결과 칸에 다시 보여 줍니다.` : '항목마다 최근 100개까지 보입니다. 줄을 누르면 위 결과 칸에 그때 결과를 다시 보여 줍니다.';
    if (!g.items.length) { box.innerHTML = `<p class="h-empty">${esc(histCat)} 기록이 아직 없습니다. 위에서 메시지를 넣거나 cases.bat 으로 케이스를 돌리면 쌓입니다.</p>`; return; }
    box.innerHTML = g.items.map((it) => {
      const st = it.handoff ? ['hold', '넘김'] : it.confirmed ? ['done', '기록함'] : ['ok', '처리'];
      const miss = it.expected && it.expected !== it.category ? `<span class="h-miss">기대 ${esc(it.expected)}</span>` : '';
      return `<button type="button" class="h-row${histOn === it.id ? ' on' : ''}" data-id="${it.id}">
        <span class="h-time">${esc(fmtTs(it.ts))}</span>
        <span class="h-main"><span class="h-text">${esc(it.masked)}</span><span class="h-sum">${esc(it.summary)}</span></span>
        <span class="h-meta">${miss}${it.origin === '케이스' ? '<span class="h-tag">케이스</span>' : ''}<span class="h-conf">${Math.round((it.confidence || 0) * 100)}% · ${{ rule: '규칙', memory: '기록', guide: '안내' }[it.source] || 'LLM'}</span><span class="h-state ${st[0]}">${st[1]}</span></span>
      </button>`;
    }).join('');
  }
  document.querySelectorAll('.tab').forEach((b) => b.addEventListener('click', () => { histCat = b.dataset.cat; renderHist(); $('#histList').scrollTop = 0; }));
  $('#histList').addEventListener('click', async (e) => {
    const row = e.target.closest('.h-row'); if (!row) return;
    histOn = +row.dataset.id; renderHist();
    try {
      const r = await fetch(`/api/runs/${histOn}`); if (!r.ok) throw new Error();
      const d = await r.json(); $('#msg').value = ''; render(d);
      $('#demo .stage').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
    } catch { renderError('기록을 불러오지 못했습니다.'); }
  });

  // ── 이벤트
  $('#form').addEventListener('submit', (e) => { e.preventDefault(); run(); });
  $('#msg').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); run(); } });
  document.querySelectorAll('[data-ex]').forEach((b) => b.addEventListener('click', () => {
    $('#msg').value = b.dataset.ex;
    if (!b.classList.contains('pill')) $('#demo .stage').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
    run(b.dataset.ex);
  }));
  $('#tryBtn').addEventListener('click', (e) => { e.preventDefault(); $('#msg').focus(); $('#msg').scrollIntoView({ block: 'center' }); });
  $('#result').addEventListener('click', (e) => {
    const a = e.target.closest('.act');
    const runId = (e.target.closest('.out') || {}).dataset?.run;
    if (a) {
      const p = a.closest('.out').querySelector('.toast');
      if (LIVE && runId && a.dataset.confirm) {
        a.disabled = true;
        post('/api/confirm', { run_id: +runId }, 15000).then((j) => { if (p) p.textContent = j.message; loadHistory(); }).catch((err) => { if (p) p.textContent = err.message; a.disabled = false; });
      } else if (p) p.textContent = a.dataset.msg;
    }
    const pk = e.target.closest('.pick');
    if (pk) {
      if (LIVE && runId) post(`/api/handoffs/${runId}/label`, { label: pk.dataset.c }, 15000).then((j) => { $('#pickMsg').textContent = j.message; }).catch((err) => { $('#pickMsg').textContent = err.message; });
      else $('#pickMsg').textContent = `정답을 '${pk.dataset.c}'(으)로 표시했습니다. 평가셋 후보에 추가합니다 (견본 모드라 저장하지 않음).`;
    }
  });

  // 첫 화면: 서버에 연결되면 가장 최근 기록을 다시 보여 준다(새로 고칠 때마다 LLM을 부르지 않음).
  // 서버가 없으면 견본 예시 하나를 화면 안에서 흉내 내어 보여 준다.
  (async () => {
    LIVE = await probe(); setMode(LIVE);
    if (LIVE) {
      loadScores(); await loadHistory();
      const last = HIST ? Object.values(HIST).flatMap((g) => g.items).sort((a, b) => b.id - a.id)[0] : null;
      if (last) {
        histCat = last.category; histOn = last.id; renderHist();
        try { const r = await fetch(`/api/runs/${last.id}`); if (r.ok) render(await r.json()); } catch { /* 무시 */ }
      } else {
        $('#result').innerHTML = '<div class="r-main"><p class="r-replay">메시지를 넣거나 예시 버튼을 누르면 여기에 결과가 나옵니다.</p></div>';
      }
    } else {
      renderHist();
      $('#msg').value = '내일 오후 3시 김포 현장 미팅 잡아 줘. 김부장님 참석';
      run();
    }
  })();
}
