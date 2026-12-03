// 로컬 개발 전용 Workers AI 프록시 (wrangler dev가 인증 처리). 배포하지 않는다.
// POST /run  {model, input} → env.AI.run(model, input)
export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== 'POST' || url.pathname !== '/run') return new Response('not found', { status: 404 });
    const { model, input } = await request.json();
    try {
      const t = Date.now();
      const result = await env.AI.run(model, input);
      return Response.json({ ok: true, ms: Date.now() - t, result });
    } catch (e) {
      return Response.json({ ok: false, error: String(e?.message || e).slice(0, 500) }, { status: 502 });
    }
  },
};
