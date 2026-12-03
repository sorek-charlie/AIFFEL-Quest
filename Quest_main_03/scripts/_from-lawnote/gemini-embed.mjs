// Gemini 임베딩 공통 함수 (키는 환경변수 GEMINI_API_KEY에서만 읽고, 출력하지 않는다)
export const EMBED_MODEL = "gemini-embedding-001";
export const EMBED_DIM = 768;

function normalize(v) {
  let s = 0;
  for (const x of v) s += x * x;
  const n = Math.sqrt(s) || 1;
  return v.map((x) => x / n);
}

// texts: string[], taskType: RETRIEVAL_DOCUMENT | RETRIEVAL_QUERY
export async function embed(texts, taskType, apiKey = process.env.GEMINI_API_KEY) {
  if (!apiKey) throw new Error("GEMINI_API_KEY가 없습니다 (.env 확인)");
  const out = [];
  const BATCH = 20;
  for (let i = 0; i < texts.length; i += BATCH) {
    const batch = texts.slice(i, i + BATCH);
    let res;
    for (let attempt = 0; attempt < 6; attempt++) {
    res = await fetch(
      `https://generativelanguage.googleapis.com/v1beta/models/${EMBED_MODEL}:batchEmbedContents`,
      {
        method: "POST",
        headers: { "content-type": "application/json", "x-goog-api-key": apiKey },
        body: JSON.stringify({
          requests: batch.map((t) => ({
            model: `models/${EMBED_MODEL}`,
            content: { parts: [{ text: t }] },
            taskType,
            outputDimensionality: EMBED_DIM,
          })),
        }),
      },
    );
      if (res.status !== 429) break;
      const body = await res.text();
      const wait = Math.max(5, +(body.match(/retry in ([\d.]+)s/i)?.[1] || 20)) + 1;
      if (texts.length > 1) console.log(`  429 분당 한도 — ${wait.toFixed(0)}초 대기 후 재시도 (${i}/${texts.length})`);
      await new Promise((r) => setTimeout(r, wait * 1000));
    }
    if (!res.ok) throw new Error(`임베딩 실패 ${res.status}: ${(await res.text()).slice(0, 300)}`);
    const json = await res.json();
    for (const e of json.embeddings) out.push(normalize(e.values));
  }
  return out;
}

export function encodeVectors(vectors) {
  const f = new Float32Array(vectors.length * EMBED_DIM);
  vectors.forEach((v, i) => f.set(v, i * EMBED_DIM));
  return Buffer.from(f.buffer).toString("base64");
}

export function decodeVectors(b64, count) {
  const buf = Buffer.from(b64, "base64");
  const f = new Float32Array(buf.buffer, buf.byteOffset, buf.byteLength / 4);
  return Array.from({ length: count }, (_, i) => f.subarray(i * EMBED_DIM, (i + 1) * EMBED_DIM));
}
