// 검증 룰: 사람의 눈이 아니라 스크립트로 PASS / REDO 를 판정한다.
const fs = require('fs');
const { SAFE, W, H } = require('./render');

const RULES = [
  { id: 'zoom', label: '줌인·줌아웃(공감각 요소) 1개 이상' },
  { id: 'still', label: '1.5초 이상 멈춤 없음' },
  { id: 'number', label: '화면에 장면 번호 없음' },
  { id: 'safe', label: '세이프 존(6%) 안' },
  { id: 'font', label: '키워드 글자 크기 ≥ 28px' },
  { id: 'length', label: '장면 길이 2.5~14초' },
];

function readMeta(html) {
  const m = html.match(/<script type="application\/json" id="scene-meta">([\s\S]*?)<\/script>/);
  if (!m) return null;
  try { return JSON.parse(m[1]); } catch { return null; }
}

function verifyHtml(html) {
  const meta = readMeta(html);
  const fails = [];
  if (!meta) return { pass: false, fails: ['장면 메타데이터 없음'], checks: [] };
  const checks = [];
  const add = (id, ok, detail) => { checks.push({ id, label: RULES.find(r => r.id === id).label, ok, detail }); if (!ok) fails.push(`${RULES.find(r => r.id === id).label} — ${detail}`); };

  add('zoom', /@keyframes (zoomIn|zoomOut|pan)/.test(html) && ['in', 'out', 'pan'].includes(meta.zoom), `zoom=${meta.zoom}`);

  const starts = [0, ...(meta.starts || [])].sort((a, b) => a - b);
  let maxGap = 0;
  for (let i = 1; i < starts.length; i++) maxGap = Math.max(maxGap, starts[i] - starts[i - 1]);
  maxGap = Math.max(maxGap, meta.duration - starts[starts.length - 1] - 0.7); // 마지막 애니메이션 종료 후
  add('still', maxGap <= 1.5 + 1e-6, `최대 공백 ${maxGap.toFixed(2)}초`);

  const visibleText = html.replace(/<script[\s\S]*?<\/script>/g, '').replace(/<style[\s\S]*?<\/style>/g, '').replace(/<[^>]+>/g, ' ');
  const sceneNum = /(장면|scene|씬)\s*\d+|^\s*#?\d{1,2}\s*$/im.test(visibleText) || meta.sceneNumberShown;
  add('number', !sceneNum, sceneNum ? '장면 번호 텍스트 발견' : '없음');

  const bad = (meta.boxes || []).filter(b => b.x < SAFE.x - 1 || b.y < SAFE.y - 1 || b.x + b.w > W - SAFE.x + 1 || b.y + b.h > H - SAFE.y + 1);
  add('safe', bad.length === 0, bad.length ? `${bad.length}개 요소가 가장자리 침범` : '모두 안쪽');

  add('font', !meta.keyword || (meta.keywordSize || 0) >= 28, meta.keyword ? `${meta.keywordSize}px` : '키워드 없음');
  add('length', meta.duration >= 2.5 && meta.duration <= 14, `${meta.duration}초`);

  return { pass: fails.length === 0, fails, checks, meta };
}

function verifyFile(file) { return verifyHtml(fs.readFileSync(file, 'utf8')); }

module.exports = { verifyHtml, verifyFile, RULES, readMeta };

if (require.main === module) {
  const r = verifyFile(process.argv[2]);
  console.log(r.pass ? 'PASS' : 'REDO', JSON.stringify(r.checks, null, 1));
  process.exit(r.pass ? 0 : 1);
}
