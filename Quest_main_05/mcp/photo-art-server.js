#!/usr/bin/env node
// 소렉스튜디오 photo-art MCP 서버 — 사진 → 스케치 / 스케치+파스텔 / 스케치+유화
// 전송: stdio (줄 단위 JSON-RPC 2.0), 의존성 없음 (Node 18+)
// 등록: 프로젝트 루트의 .mcp.json  →  Claude Code에서 /mcp 로 확인
// 권한: 입력 사진은 읽기만 하고(사본을 만듦), 쓰기는 art/ 폴더 안에서만 한다. 외부 전송 없음.
// 주의: 표준 출력은 프로토콜 전용이다. 로그는 표준 오류로만 쓴다.
const path = require('path');
const fs = require('fs');
const readline = require('readline');
const art = require('../agent/art');

const SERVER = { name: 'sorex-photo-art', title: '소렉스튜디오 사진 → 그림', version: '1.0.0' };
const VERSIONS = ['2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05'];
const ROOT = path.join(__dirname, '..');
const WEB = 'http://localhost:4545';
const STYLE_ENUM = Object.keys(art.STYLES);
const logErr = (...a) => process.stderr.write('[photo-art] ' + a.join(' ') + '\n');

const OUTPUT_ITEM = {
  type: 'object',
  properties: {
    style: { type: 'string', enum: STYLE_ENUM }, label: { type: 'string' }, ok: { type: 'boolean' },
    path: { type: 'string', description: '결과 파일 절대 경로' }, url: { type: 'string', description: '웹앱이 켜져 있을 때 볼 수 있는 주소' }, ms: { type: 'number' },
    failedChecks: { type: 'array', items: { type: 'string' } },
  },
  required: ['style', 'ok', 'path'],
};

const TOOLS = [
  {
    name: 'photo_to_art',
    title: '사진 → 스케치 · 파스텔 · 유화',
    description: '사진 한 장을 연필 스케치(sketch), 스케치 위에 파스텔 채색(sketch_pastel), 스케치 위에 유화 채색(sketch_oil)으로 바꾼다. '
      + '사용자가 사진을 주며 "스케치로", "파스텔화로", "유화로", "그림처럼", "손그림 느낌" 등을 요청할 때 쓴다. '
      + '이 컴퓨터에서 결정적으로 처리하며(외부 전송 없음, 사진 1장에 수 초), 결과는 art/<날짜>_<이름>/ 에 저장되고 결과마다 자동 검증(크기·빈 그림·변화량·채도) 결과가 함께 온다. '
      + '원본 파일은 바꾸지 않는다.',
    inputSchema: {
      type: 'object',
      properties: {
        image_path: { type: 'string', description: '변환할 사진 경로 (절대 경로 또는 프로젝트 폴더 기준 상대 경로). jpg · png · webp · bmp, 25MB 이하' },
        styles: { type: 'array', items: { type: 'string', enum: STYLE_ENUM }, minItems: 1, uniqueItems: true, description: '만들 그림 종류. 생략하면 세 가지 모두' },
        name: { type: 'string', maxLength: 60, description: '결과 폴더 이름에 쓸 짧은 제목 (생략하면 파일 이름)' },
        max_side: { type: 'integer', minimum: 512, maximum: 4096, description: '결과 이미지 긴 변 픽셀 (기본 1600)' },
      },
      required: ['image_path'],
      additionalProperties: false,
    },
    outputSchema: {
      type: 'object',
      properties: {
        id: { type: 'string' }, folder: { type: 'string' }, status: { type: 'string', enum: ['done', 'warn', 'failed'] },
        ms: { type: 'number' }, outputs: { type: 'array', items: OUTPUT_ITEM },
      },
      required: ['id', 'folder', 'status', 'outputs'],
    },
    annotations: { readOnlyHint: false, destructiveHint: false, idempotentHint: false, openWorldHint: false },
  },
  {
    name: 'list_art',
    title: '사진 → 그림 결과 목록',
    description: '지금까지 만든 사진 → 그림 결과를 최근 순으로 보여 준다. 이전 결과 파일 경로를 찾을 때 쓴다. 읽기 전용.',
    inputSchema: {
      type: 'object',
      properties: { limit: { type: 'integer', minimum: 1, maximum: 50, description: '최대 개수 (기본 10)' } },
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true, openWorldHint: false },
  },
];

function summarize(m) {
  const dir = path.join(art.ART_DIR, m.id);
  return {
    id: m.id, folder: dir, status: m.status === 'done' || m.status === 'warn' ? m.status : 'failed', ms: m.ms || 0,
    outputs: (m.outputs || []).map(o => ({
      style: o.style, label: o.label, ok: !!o.ok, path: path.join(dir, o.file), url: WEB + o.url, ms: o.ms || 0,
      failedChecks: (o.checks || []).filter(c => !c.ok).map(c => c.label).concat(o.error ? [o.error] : []),
    })),
  };
}

async function callTool(name, a = {}) {
  if (name === 'photo_to_art') {
    if (typeof a.image_path !== 'string' || !a.image_path.trim()) throw new UserError('image_path가 필요합니다.');
    const src = path.resolve(ROOT, a.image_path.trim());
    if (!fs.existsSync(src)) throw new UserError('사진을 찾지 못했습니다: ' + src);
    const ext = path.extname(src).toLowerCase();
    if (!art.EXTS.includes(ext)) throw new UserError('지원하지 않는 형식입니다 (jpg, png, webp, bmp): ' + ext);
    if (a.styles !== undefined && (!Array.isArray(a.styles) || !a.styles.length || a.styles.some(s => !art.STYLES[s]))) throw new UserError('styles는 ' + STYLE_ENUM.join(', ') + ' 중에서 고르세요.');
    const meta = art.create({ name: a.name, sourcePath: src, styles: a.styles, maxSide: a.max_side, source: 'mcp' });
    logErr('변환 시작', meta.id);
    let result;
    try { result = await art.run(meta.id, { onLog: m => logErr(m) }); }
    catch (e) { const m = art.get(meta.id); throw new UserError(`변환 실패: ${e.message}` + (m ? ` (폴더: ${path.join(art.ART_DIR, m.id)})` : '')); }
    const s = summarize(result);
    const lines = s.outputs.map(o => `- ${o.label}: ${o.ok ? '검증 통과' : '검증 경고 (' + o.failedChecks.join(', ') + ')'} · ${o.ms}ms\n  ${o.path}`);
    return {
      content: [{ type: 'text', text: `사진 → 그림 완료 (${s.status === 'done' ? '모두 검증 통과' : '일부 경고'}, ${s.ms}ms)\n폴더: ${s.folder}\n${lines.join('\n')}\n웹앱에서 보기: ${WEB}/#/art` }],
      structuredContent: s,
      isError: false,
    };
  }
  if (name === 'list_art') {
    const n = Math.max(1, Math.min(50, Number(a.limit) || 10));
    const items = art.list(n);
    const text = items.length ? items.map(m => `- ${m.id} · ${m.status} · ${(m.outputs || []).map(o => o.label).join(', ')}\n  ${path.join(art.ART_DIR, m.id)}`).join('\n') : '아직 결과가 없습니다.';
    return { content: [{ type: 'text', text }], isError: false };
  }
  throw new RpcError(-32602, '알 수 없는 도구: ' + name);
}

class UserError extends Error { }
class RpcError extends Error { constructor(code, msg) { super(msg); this.code = code; } }

// ---------- JSON-RPC over stdio ----------
const send = msg => process.stdout.write(JSON.stringify(msg) + '\n');
const reply = (id, result) => send({ jsonrpc: '2.0', id, result });
const fail = (id, code, message) => send({ jsonrpc: '2.0', id, error: { code, message } });

async function handle(msg) {
  const { id, method, params = {} } = msg;
  const isRequest = id !== undefined && id !== null;
  try {
    switch (method) {
      case 'initialize':
        return reply(id, {
          protocolVersion: VERSIONS.includes(params.protocolVersion) ? params.protocolVersion : VERSIONS[1],
          capabilities: { tools: { listChanged: false } },
          serverInfo: SERVER,
          instructions: '사진을 스케치 · 스케치+파스텔 · 스케치+유화로 바꾸는 도구입니다. photo_to_art에 사진 경로를 주면 art/ 폴더에 결과를 저장하고 검증 결과를 돌려줍니다.',
        });
      case 'ping': return isRequest && reply(id, {});
      case 'tools/list': return reply(id, { tools: TOOLS });
      case 'tools/call':
        try { return reply(id, await callTool(params.name, params.arguments || {})); }
        catch (e) {
          if (e instanceof RpcError) throw e;
          return reply(id, { content: [{ type: 'text', text: e.message }], isError: true }); // 도구 실행 오류는 결과로 알린다
        }
      default:
        if (method && method.startsWith('notifications/')) return; // initialized, cancelled 등
        if (isRequest) return fail(id, -32601, '지원하지 않는 메서드: ' + method);
    }
  } catch (e) {
    if (isRequest) fail(id, e.code || -32603, e.message);
    logErr('오류', e.message);
  }
}

const rl = readline.createInterface({ input: process.stdin });
rl.on('line', line => {
  if (!line.trim()) return;
  let msg;
  try { msg = JSON.parse(line); } catch { return fail(null, -32700, 'JSON 파싱 실패'); }
  if (Array.isArray(msg)) msg.forEach(handle); else handle(msg);
});
rl.on('close', () => process.exit(0));
logErr(`${SERVER.name} ${SERVER.version} 시작 (art 폴더: ${art.ART_DIR})`);
