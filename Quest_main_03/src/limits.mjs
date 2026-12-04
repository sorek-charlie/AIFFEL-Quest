// 무료 한도 보호 (D1 ask_usage). DB가 없으면(로컬 등) 제한하지 않는다.
//   질문(ask): IP당 시간 20회 · 전체 하루 100회
//   판정(judge): IP당 시간 30회 · 전체 하루 150회 — 답변 하나에 판정 1회 + 재시도 여유
//   회신 초안(reply): IP당 시간 20회 · 전체 하루 100회 — 답변 하나에 1회
export const LIMITS = {
  ask: { perIpHour: 20, perDay: 100, prefix: "" },
  judge: { perIpHour: 30, perDay: 150, prefix: "j" },
  reply: { perIpHour: 20, perDay: 100, prefix: "r" },
};
export const PER_IP_HOUR = LIMITS.ask.perIpHour;
export const PER_DAY = LIMITS.ask.perDay;
export const json = (body, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" } });

async function bump(db, key, ttl, now) {
  const row = await db
    .prepare(
      "INSERT INTO ask_usage (key,count,expires) VALUES (?,1,?) ON CONFLICT(key) DO UPDATE SET count=CASE WHEN expires<? THEN 1 ELSE count+1 END, expires=CASE WHEN expires<? THEN excluded.expires ELSE expires END RETURNING count",
    )
    .bind(key, now + ttl, now, now)
    .first();
  return row.count;
}

export async function limit(request, env, kind = "ask") {
  if (!env.DB) return null;
  const L = LIMITS[kind];
  const now = Date.now();
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  const day = new Date(now).toISOString().slice(0, 10);
  if ((await bump(env.DB, L.prefix + "day:" + day, 86400000, now)) > L.perDay)
    return json({ ok: false, error: `오늘 공개 사용 한도(${L.perDay}회)에 도달했습니다. 내일 다시 이용해 주세요.` }, 429);
  if ((await bump(env.DB, L.prefix + "ip:" + ip, 3600000, now)) > L.perIpHour)
    return json({ ok: false, error: "요청이 많아 잠시 쉬어 갑니다. 1시간 뒤 다시 이용해 주세요." }, 429);
  return null;
}
