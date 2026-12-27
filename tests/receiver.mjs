// 登録を受け取る部品（validate/assets/receiver/worker.js）を、手元のデータベースで動かして確かめる。
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

const dir = new URL("../.claude/skills/validate/assets/receiver/", import.meta.url);
const worker = (await import(`data:text/javascript,${encodeURIComponent(readFileSync(new URL("worker.js", dir), "utf8"))}`)).default;
const db = new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("schema.sql", dir), "utf8"));
const DB = {
  prepare(sql) {
    const s = db.prepare(sql);
    let args = [];
    return { bind(...x) { args = x; return this; }, async run() { s.run(...args); }, async first() { return s.get(...args); }, async all() { return { results: s.all(...args) }; } };
  },
};
const env = { DB, EVENTS: "signup, free_only", SITE: "https://a.jp", CONSENT: "同意\n の文", ADMIN_TOKEN: "t".repeat(32), HASH_KEY: "h".repeat(32) };
const call = async (path, body, { method = "POST", ip = "1.1.1.1", headers = {} } = {}) => {
  const r = await worker.fetch(new Request(`https://r.jp${path}`, { method, headers: { Origin: "https://a.jp", "CF-Connecting-IP": ip, "User-Agent": 'UA,"q"', ...headers }, body: body && (typeof body === "string" ? body : JSON.stringify(body)) }), env);
  assert.equal(r.headers.get("Access-Control-Allow-Origin"), "https://a.jp"); // ないと、紹介ページが結果を読めない
  return [r.status, await r.text()];
};
const admin = { headers: { Authorization: `Bearer ${env.ADMIN_TOKEN}` } };
const good = { visitor: "v1", source: "X", email: "A@b.co", choice: "signup", consentText: "同意の文" };

assert.equal((await call("/v1/events", { visitor: "v1", event: "visit", source: "X" }))[0], 200);
assert.equal((await call("/v1/events", { visitor: "v1", event: "signup" }))[0], 400); // 登録は、登録の受付でしか数えない
assert.equal((await call("/v1/signups", good))[0], 200);
assert.equal((await call("/v1/signups", { ...good, choice: "free_only" }))[0], 200);
assert.deepEqual({ ...db.prepare("SELECT email, choice FROM signups").get() }, { email: "a@b.co", choice: "free_only" });
for (const bad of [{ ...good, email: "x" }, { ...good, visitor: "=cmd" }, { ...good, visitor: "a b" }, { ...good, choice: "zz" }, { ...good, consentText: "" }, "{", "x".repeat(3000)]) assert.equal((await call("/v1/signups", bad))[0], 400);
assert.equal((await call("/v1/signups", good, { headers: { Origin: "https://evil.jp" } }))[0], 403);
for (let i = 0; i < 28; i++) assert.equal((await call("/v1/signups", { ...good, email: `u${i}@b.co` }))[0], 200);
assert.equal((await call("/v1/signups", good))[0], 429); // 同じ場所からの大量の登録を止める
assert.equal((await call("/v1/signups", good, { ip: "2.2.2.2" }))[0], 200);
await call("/v1/events", { visitor: "v2", event: "visit", source: "メルマガ" }, { headers: { "User-Agent": "=1+1" } });
await call("/v1/events", { visitor: "v3", event: "visit", source: '=HYPERLINK("x")' });
assert.equal(JSON.stringify(db.prepare("SELECT * FROM hits").all()).includes("1.1.1.1"), false); // 接続元のアドレスを残さない
assert.equal((await call("/v1/events", undefined, { method: "GET" }))[0], 401);
const [status, csv] = await call("/v1/events", undefined, { method: "GET", headers: { Authorization: `Bearer ${env.ADMIN_TOKEN}` } });
assert.ok(status === 200 && csv.startsWith("time,visitor,event,source,user_agent\n") && csv.includes('v1,visit,X,"UA,""q"""') && !csv.includes("@"));
await call("/v1/signups/stop", { stopKey: db.prepare("SELECT stop_key FROM signups WHERE email = 'a@b.co'").get().stop_key });
assert.ok(db.prepare("SELECT stopped_at FROM signups WHERE email = 'a@b.co'").get().stopped_at);
assert.ok(csv.includes("v2,visit,メルマガ,'=1+1") && csv.includes("v3,visit,不明,")); // 表計算で開いても、式として動かない

// 配信を止めた人は、だれかが登録し直しても、止めたまま
await call("/v1/signups", good, { ip: "3.3.3.3" });
assert.ok(db.prepare("SELECT stopped_at FROM signups WHERE email = 'a@b.co'").get().stopped_at);

// 登録した人の取り出しと、案内を送り終えた印。鍵がなければ使えない
assert.equal((await call("/v1/signups", undefined, { method: "GET" }))[0], 401);
assert.equal((await call("/v1/signups/invited", { emails: ["a@b.co"] }))[0], 401);
assert.equal((await call("/v1/signups/invited", { emails: [] }, admin))[0], 400);
assert.deepEqual(JSON.parse((await call("/v1/signups/invited", { emails: ["U0@b.co", "zz@b.co"] }, admin))[1]), { count: 1 });
const first = db.prepare("SELECT invited_at FROM signups WHERE email = 'u0@b.co'").get().invited_at;
await call("/v1/signups/invited", { emails: ["u0@b.co"] }, admin);
assert.equal(db.prepare("SELECT invited_at FROM signups WHERE email = 'u0@b.co'").get().invited_at, first); // 2回目で日時を動かさない
const list = (await call("/v1/signups", undefined, { method: "GET", ...admin }))[1];
assert.ok(list.startsWith("email,choice,time,stopped_at,invited_at,stop_key,visitor\n") && list.includes("u0@b.co,signup,"));

// 別の端末で選び直した記録は、最初に登録した端末の行動として残る。送ってきた端末の行動にすると、前の端末の登録が残り、1人を2回数える
const rows = (email) => db.prepare("SELECT e.visitor, e.event FROM events e JOIN signups s ON s.visitor = e.visitor WHERE s.email = ? AND e.event != 'visit' ORDER BY e.rowid").all(email).map((x) => `${x.visitor}:${x.event}`);
await call("/v1/signups", { ...good, visitor: "d1", email: "m@b.co" }, { ip: "4.4.4.4" });
await call("/v1/signups", { ...good, visitor: "d2", email: "m@b.co", choice: "free_only" }, { ip: "4.4.4.4" });
await call("/v1/signups", { ...good, visitor: "d3", email: "m@b.co", choice: "free_only" }, { ip: "4.4.4.4" }); // 同じものを選んだだけなら、記録を足さない
assert.deepEqual(rows("m@b.co"), ["d1:signup", "d1:free_only"]);
assert.deepEqual({ ...db.prepare("SELECT choice, visitor FROM signups WHERE email = 'm@b.co'").get() }, { choice: "free_only", visitor: "d1" });
assert.equal(db.prepare("SELECT COUNT(*) AS n FROM events WHERE visitor IN ('d2', 'd3') AND event != 'visit'").get().n, 0);
