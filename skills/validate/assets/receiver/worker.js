// 紹介ページを見た人と、登録を受け取るプログラム。Cloudflare Workers と D1 の形で書いてある。
// 環境変数：EVENTS（数える行動の名前をコンマで区切ったもの）、SITE（紹介ページの https://… ）、CONSENT（紹介ページの同意の文。data-consent の部品の文と同じにする）
// 鍵：ADMIN_TOKEN（記録を取り出すとき）、HASH_KEY（同じ場所からの大量の送信を数えるとき）
// 置き場所：env.DB（schema.sql で作ったデータベース）

const LIMIT_EVENTS = 300; // 同じ場所から1日に受け取る記録の数
const LIMIT_SIGNUPS = 30; // 同じ場所から1日に受け取る登録の数。携帯電話の回線では、別の人が同じ接続元になることがある

const reply = (status, body) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
const flat = (v) => v.replace(/\s+/g, ""); // 改行や空白の違いで、正しい登録を断らないため
const short = (v, max) => typeof v === "string" && v.length > 0 && v.length <= max;
const VISITOR = /^[A-Za-z0-9][A-Za-z0-9-]{0,39}$/;
const SOURCE = /^[\p{L}\p{N}][\p{L}\p{N}_-]{0,39}$/u; // 日本語の名前も受け取る。式や命令の始まりになる記号は受け取らない
// 表計算のソフトで開いたときに、式として動く始まりの文字を、ただの文字にする
const cell = (v) => {
  const t = /^[=+\-@\t\r]/.test(v) ? `'${v}` : v;
  return /[",\n\r]/.test(t) ? `"${t.replaceAll('"', '""')}"` : t;
};
const csv = (head, rows) => new Response([head.join(","), ...rows.map((r) => head.map((k) => cell(r[k] ?? "")).join(","))].join("\n") + "\n", { headers: { "Content-Type": "text/csv; charset=utf-8", "Cache-Control": "no-store" } });

async function mark(env, text) {
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(env.HASH_KEY), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const out = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(text));
  return [...new Uint8Array(out)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// 接続元のアドレスは保存しない。日付と混ぜて元に戻せない形にし、1日分の回数だけを数える
async function tooMany(env, request, kind, limit, now) {
  const day = now.slice(0, 10);
  const key = await mark(env, `${kind}|${day}|${request.headers.get("CF-Connecting-IP") ?? ""}`);
  const row = await env.DB.prepare("INSERT INTO hits (key, day, count) VALUES (?, ?, 1) ON CONFLICT (key) DO UPDATE SET count = count + 1 RETURNING count").bind(key, day).first();
  if (row.count === 1) await env.DB.prepare("DELETE FROM hits WHERE day < ?").bind(day).run();
  return row.count > limit;
}

async function same(env, a, b) {
  return (await mark(env, a)) === (await mark(env, b)); // 途中まで合った長さが、かかる時間から分からないようにする
}

async function save(env, request, body, event, now) {
  await env.DB.prepare("INSERT INTO events (time, visitor, event, source, user_agent) VALUES (?, ?, ?, ?, ?)")
    .bind(now, body.visitor, event, typeof body.source === "string" && SOURCE.test(body.source) ? body.source : "不明", (request.headers.get("User-Agent") ?? "").slice(0, 300)).run();
}

export default {
  async fetch(request, env) {
    const r = await handle(request, env);
    r.headers.set("Access-Control-Allow-Origin", env.SITE); // 紹介ページのプログラムが、応答を読めるようにする
    return r;
  },
};

async function handle(request, env) {
  const url = new URL(request.url);
  const now = new Date().toISOString();
  const names = env.EVENTS.split(",").map((x) => x.trim());

  // 鍵を持つ担当だけが使う入口
  const inside = { "GET /v1/events": "events", "GET /v1/signups": "signups", "POST /v1/signups/invited": "invited" }[`${request.method} ${url.pathname}`];
  if (inside) {
    const token = (request.headers.get("Authorization") ?? "").replace(/^Bearer /, "");
    if (!env.ADMIN_TOKEN || !(await same(env, token, env.ADMIN_TOKEN))) return reply(401, { code: "UNAUTHENTICATED", message: "鍵が違います" });
    if (inside === "events") {
      const { results } = await env.DB.prepare("SELECT time, visitor, event, source, user_agent FROM events ORDER BY time").all();
      return csv(["time", "visitor", "event", "source", "user_agent"], results);
    }
    if (inside === "signups") {
      const { results } = await env.DB.prepare("SELECT email, choice, time, stopped_at, invited_at, stop_key, visitor FROM signups ORDER BY time").all();
      return csv(["email", "choice", "time", "stopped_at", "invited_at", "stop_key", "visitor"], results);
    }
    const sent = await request.json().catch(() => null);
    if (!Array.isArray(sent?.emails) || !sent.emails.length || !sent.emails.every((x) => short(x, 254))) return reply(400, { code: "INVALID_ARGUMENT", message: "emails に、案内を送り終えたアドレスを並べてください" });
    let count = 0; // 登録にないアドレスが混ざっていれば、数が合わないことで分かる
    for (const x of sent.emails) {
      const row = await env.DB.prepare("UPDATE signups SET invited_at = COALESCE(invited_at, ?) WHERE email = ? RETURNING email").bind(now, x.trim().toLowerCase()).first();
      count += row ? 1 : 0;
    }
    return reply(200, { count });
  }

  if (request.method !== "POST") return reply(404, { code: "NOT_FOUND", message: "このアドレスはありません" });
  if (request.headers.get("Origin") !== env.SITE) return reply(403, { code: "PERMISSION_DENIED", message: "このページからは送れません" });
  const text = await request.text();
  let body;
  try {
    body = text.length <= 2000 ? JSON.parse(text) : null;
  } catch {
    body = null;
  }
  if (!body || typeof body !== "object") return reply(400, { code: "INVALID_ARGUMENT", message: "送られた内容を読めません" });

  if (url.pathname === "/v1/events") {
    if (!short(body.visitor, 40) || !VISITOR.test(body.visitor) || !["visit"].includes(body.event)) return reply(400, { code: "INVALID_ARGUMENT", message: "項目が正しくありません" });
    if (await tooMany(env, request, "event", LIMIT_EVENTS, now)) return reply(429, { code: "RESOURCE_EXHAUSTED", message: "時間をおいてください" });
    await save(env, request, body, body.event, now);
    return reply(200, {});
  }

  if (url.pathname === "/v1/signups") {
    const email = short(body.email, 254) ? body.email.trim().toLowerCase() : "";
    if (!/^[^\s@,;<>"]+@[^\s@,;<>"]+\.[^\s@,;<>"]{2,}$/.test(email)) return reply(400, { code: "INVALID_EMAIL", message: "メールアドレスの形を確かめてください" });
    if (!short(body.visitor, 40) || !VISITOR.test(body.visitor) || !names.includes(body.choice) || !short(body.consentText, 500) || flat(body.consentText) !== flat(env.CONSENT ?? "")) return reply(400, { code: "INVALID_ARGUMENT", message: "項目が正しくありません" });
    if (await tooMany(env, request, "signup", LIMIT_SIGNUPS, now)) return reply(429, { code: "RESOURCE_EXHAUSTED", message: "登録が続いています。明日もう一度お試しください" });
    // 同じアドレスの2回目は、選んだものだけを新しくする。登録済みかどうかは、送った人に知らせない。
    // 配信を止めた印は消さない。ほかの人が登録し直して、止めた人へまた送られることを防ぐ。
    // 案内を送った後は、選んだものも変えない。アドレスを知っているだけの人が、案内した人数を減らせないようにする
    const before = await env.DB.prepare("SELECT choice, invited_at, visitor FROM signups WHERE email = ?").bind(email).first();
    await env.DB.prepare("INSERT INTO signups (email, choice, time, stop_key, visitor) VALUES (?, ?, ?, ?, ?) ON CONFLICT (email) DO UPDATE SET choice = excluded.choice WHERE invited_at IS NULL")
      .bind(email, body.choice, now, crypto.randomUUID(), body.visitor).run();
    await env.DB.prepare("INSERT INTO consents (email, consent_text, time) VALUES (?, ?, ?)").bind(email, body.consentText, now).run();
    // 同じ人が別の端末で同じものを選んでも、1件と数える。選び直しは、最初に登録した端末の行動として残す。
    // 送ってきた端末の行動として残すと、前の端末の登録が記録に残ったままになり、1人を2回数えるため
    if (!before || (before.choice !== body.choice && !before.invited_at)) await save(env, request, { ...body, visitor: before?.visitor ?? body.visitor }, body.choice, now);
    return reply(200, {});
  }

  if (url.pathname === "/v1/signups/stop") {
    if (!short(body.stopKey, 40)) return reply(400, { code: "INVALID_ARGUMENT", message: "配信を止める番号がありません" });
    await env.DB.prepare("UPDATE signups SET stopped_at = ? WHERE stop_key = ? AND stopped_at IS NULL").bind(now, body.stopKey).run();
    return reply(200, {}); // 番号が違っても同じ応答にし、登録の有無を知らせない
  }
  return reply(404, { code: "NOT_FOUND", message: "このアドレスはありません" });
}
