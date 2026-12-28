"""商品の事実、公開前の条件、公開後の動き、続けて見る監視を確かめる。

  product   --business 事業 [--check]        お客さんに伝えてよい商品の事実（product.json）のひな形を作る。--check は中身を調べる
  new       --business 事業                  公開の計画（release.json）のひな形を作る
  check     --business 事業                  本人の答えのほかに、公開の条件がそろっているかを調べる（本人に聞く前と、検品で使う）
  preflight --business 事業                  本人の答えも含めて、公開してよいかを調べる（公開の直前に使う）
  smoke     --business 事業 --env 本番 [--after-rollback]   実際のページと主な操作を順番に動かし、応答、表示、漏れを調べる
                                             --after-rollback は、元に戻した後に、戻ったことを確かめる
  apply     --business 事業 [--after-rollback]   本番の smoke に通ったら、公開を待っていた事実（product.json の next）を今の事実に移し、公開の記録（released.json）に行を足す。
                                             --after-rollback は、戻ったことを確かめてから、事実を公開の前に戻し、公開の記録に、元に戻したことを足す
  watch     --business 事業 --env 本番       失敗したら1分後に全体をもう一度確かめ、続けて失敗したら元に戻す判断を出す
"""

import argparse
import datetime as dt
import html
import http.client
import http.cookiejar
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

KINDS = ["最初のページ", "主な操作", "支払い", "解約", "問い合わせ", "法律で必要な表示"]
CHECK = {"name": "text", "kind": ("one", KINDS), "path": "text", "method": ("one", ["GET", "POST", "PATCH", "DELETE"]), "headers?": "any", "body?": "any",
         "status": "int", "contains?": "text", "not_contains?": ("texts", 0), "max_ms": "int", "save?": "any", "cleanup?": "bool"}
SPEC = {
    "business": "text", "version": "text", "changes": ("texts", 1), "price": "text", "owner_record": "text",
    "env": {"試験用": "web", "本番": "url"}, "publish": ("texts", 1), "browser_checked": "text",
    "rollback": {"to": ("one", ["前に公開した状態", "準備中のページ（最初の公開）"]), "steps": ("texts", 1), "tested": "date", "worked": "bool", "result": "text", "minutes": "num", "checks": ("list", CHECK, 1)},
    "close": {"steps": ("texts", 1), "tested": "date", "worked": "bool"},
    "data_change": ("one", ["データの形は変わらない", "データの形が変わる"]), "backup?": {"how": "text", "restored": "date", "result": "text"},
    "terms_change": ("one", ["最初の公開", "値段も規約も変わらない", "値段か規約が変わる"]), "existing?": "text",
    "checks": ("list", CHECK, 1), "absent": ("list", {"kind": ("one", KINDS), "why": "text"}, 0),
    "test_data": "text", "public_keys": ("texts", 0), "free_tier": ("texts", 1),
    "goals": ("list", ops.GOAL, 1), "decide_by": "date",
}


def path(b: str, name: str = "release.json") -> Path:
    return ops.ROOT / "business" / ops.slug(b, "business") / name


def preflight(d: dict, pb: ops.Problems, waiting_ok: bool = False) -> None:
    if not ops.check(d, SPEC, "公開の計画", pb):
        return
    b = d["business"]
    ops.owner_decided(d["owner_record"], "公開", f"business/{b}/release.json", pb, "本人の公開の答え", waiting_ok=waiting_ok)
    if not waiting_ok and (ops.releases(b) or [{}])[-1].get("owner_record") == d["owner_record"]:
        pb.error("本人の公開の答え", f"記録「{d['owner_record']}」の答えでは、もう公開しています。1回の答えで公開できるのは、1回だけです。新しい記録で、今回変わることを本人に聞き、release.json の owner_record を、その記録のidにしてください")
    r = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "legal/scripts/legal.py"), "check", "--business", b], capture_output=True, text=True, env=os.environ | {"AI_COMPANY_KIT_ROOT": str(ops.ROOT)})
    if r.returncode:
        pb.error("法律の確認", "終わっていない対応があります：" + ops.line(r.stdout + r.stderr)[-300:])
    laws = path(b, "legal.json")
    facts = {k: v.get("answer") for k, v in (ops.load(laws).get("facts") or {}).items()} if laws.is_file() else {}
    must = {"主な操作": "ページが開いても、操作が失敗していることがあるためです"}
    try:
        prod = ops.product(b)
    except ops.OpsError as e:
        pb.error("商品の事実", str(e))
    else:
        if prod["stage"] == "終了":
            pb.error("商品の事実", "この事業は終了しています")
        elif "next" in prod:
            was, prod = prod, ops.released(prod, ops.today().isoformat())
            if was["stage"] == "公開中" and was["price"] != prod["price"] and d["terms_change"] != "値段か規約が変わる":
                pb.error("値段", "公開中の値段が変わります。terms_change を「値段か規約が変わる」にし、existing に、今のお客さんの扱いを書いてください")
        elif prod["stage"] != "公開中":
            pb.error("商品の事実", f"stage が「{prod['stage']}」のままで、公開を待っている事実（next）がありません。試験用の環境で全ての機能を動かして確かめ、product.json の next に、公開した後の事実を書いてください")
        if amounts(prod["price"]) != amounts(d["price"]):
            pb.error("値段", f"公開の計画の値段（{d['price']}）と、公開した後の商品の事実の値段（{prod['price']}）が違います。本人が答えた値段で公開するためです")
        if prod["tax"] != "無料":
            must["支払い"] = "有料の商品なのに、払えないことに気づけないためです"
        table = path(b, "tokusho.json")
        if table.is_file():
            lack = amounts(prod["price"]) ^ amounts(str(ops.load(table).get("price")))
            if lack:
                pb.error("値段", f"商品の事実と、特定商取引法の表示で、金額が違います：{'、'.join(sorted(lack))}円")
    if facts.get("subscription") == "はい":
        must["解約"] = "続く契約なのに、やめられないことに気づけないためです"
    if d["env"]["試験用"].rstrip("/") == d["env"]["本番"].rstrip("/"):
        pb.error("アドレス", "試験用と本番が同じです")
    if ops.is_sample(d["env"]["本番"]):
        pb.error("アドレス", "本番のアドレスが、見本用のものです")
    age = (ops.today() - dt.date.fromisoformat(d["rollback"]["tested"])).days
    if age < 0 or age > 30 or not d["rollback"]["worked"]:
        pb.error("元に戻す手順", "30日以内に試験用の環境で試し、戻せたこと（worked が true）が必要です")
    closed = (ops.today() - dt.date.fromisoformat(d["close"]["tested"])).days
    if closed < 0 or closed > 30 or not d["close"]["worked"]:
        pb.error("準備中のページ", "情報が漏れたときに、すぐ全ての画面を止めるためのものです。30日以内に試験用の環境で切り替え、切り替わったこと（close の worked が true）を確かめてください")
    if d["data_change"] == "データの形が変わる":
        kept = (ops.today() - dt.date.fromisoformat(d["backup"]["restored"])).days if "backup" in d else -1
        if not 0 <= kept <= 30:
            pb.error("データの写し", "データの形を変える公開では、元に戻してもデータは戻りません。写しの取り方（how）と、30日以内に写しから戻す練習をした日（restored）と結果を、backup に書いてください")
    if d["terms_change"] == "値段か規約が変わる":
        if "existing" not in d:
            pb.error("今のお客さん", "existing に、今のお客さんに新しい値段と規約をいつから当てはめ、いつ、どう知らせるかを書いてください")
        else:
            pb.note("今のお客さん", f"公開の質問に、今のお客さんの扱いが書かれているかを見てください：{d['existing'][:80]}")
    have = {c["kind"] for c in d["checks"]} | {x["kind"] for x in d["absent"]}
    for k in KINDS:
        if k not in have:
            pb.error("公開後に確かめるもの", f"「{k}」がありません。checks に加えるか、ない理由を absent に書いてください")
    for x in d["absent"]:
        if x["kind"] in must:
            pb.error("公開後に確かめるもの", f"「{x['kind']}」は省けません。{must[x['kind']]}")
        else:
            pb.note("公開後に確かめるもの", f"「{x['kind']}」がなくてよいかを確かめてください：{x['why']}")
    for c in [*d["checks"], *d["rollback"]["checks"]]:
        if "contains" not in c:
            if c["status"] != 204:
                pb.error(c["name"], "contains（正しく動いたときだけ出る文）がありません。省けるのは、応答に本文がない204のときだけです")
        elif len(c["contains"].strip()) < 4:
            pb.error(c["name"], "contains が短すぎます。正しく動いたときだけ出る文を書いてください")
    order_of(d["checks"], pb)
    if any(c["method"] != "GET" for c in d["rollback"]["checks"]):
        pb.error("元に戻す手順", "戻ったことの確かめは、内容を変えない GET だけにしてください")
    for c in d["checks"]:
        if c["method"] != "GET" and not c.get("cleanup"):
            pb.note(c["name"], "この操作で作られるデータが、どの確かめ（cleanup）で消えるかを見てください。消えないと、監視のたびに増えます")
        if c["method"] != "GET" and c["kind"] not in ("主な操作", "支払い", "解約", "問い合わせ") and not c.get("cleanup"):
            pb.note(c["name"], "内容を変える操作です。種類を「主な操作」にしなくてよいかを確かめてください")
    for g in d["goals"]:
        if g["stop_below"] >= g["target"]:
            pb.error(f"目標「{g['name']}」", "stop_below（下回ったらやめる数字）は、目標より小さくしてください")
    if d["decide_by"] <= ops.today().isoformat():
        pb.error("続けるかを決める日", "公開より後の日にしてください")
    elif past := ops.releases(b):  # 2回目からの公開。お客さんが0人から始まる計算は当てはまらない
        now = improve().promised(b, ops.today().isoformat(), ops.Problems()) or past[-1]  # 今使っている目標。前の公開の後に、本人が決め直していれば、決め直したもの
        if (now["goals"], now["decide_by"]) != (d["goals"], d["decide_by"]):
            asked_on = ops.decided_on(d["owner_record"], "公開", f"business/{b}/release.json")
            again_on = ops.decided_on(now["owner_record"], "続けるか", f"business/{b}/goals/{now['date']}.json") if "why" in now else ""  # 本人が、目標を決め直した日
            if asked_on and again_on >= asked_on:  # 同じ日も止める。記録には日付しかなく、同じ日の2つの答えは、どちらが後かが決まらない
                pb.error("目標", f"本人が公開の質問に答えた日（{asked_on}）か、その後に、目標を決め直しています（{again_on}）。このまま公開すると、決め直した目標が、公開の計画の前の目標に戻ることがあります。release.json の目標と決める日を、決め直したものに合わせ、公開の質問を聞き直してください。公開で違う目標にするなら、目標を決め直した日の次の日より後に、公開の質問に答えてもらいます")
            else:
                pb.note("目標", f"今使っている目標か、続けるかを決める日（{now['date']}に決めたもの）と違います。変えることと、今の数字が、公開の質問に書かれているかを見てください")
    elif path(b, "validation.json").is_file():
        expect(d, ops.load(path(b, "validation.json"))["money"], pb)


def expect(d: dict, m: dict, pb: ops.Problems) -> None:
    """需要の確認の計算から、続けるかを決める日の利益の見込みを出す。計画どおりに育っている商品を、早すぎる日の数字でやめないため。"""
    day, now = dt.date.fromisoformat(d["decide_by"]), ops.today()
    months = (day.year - now.year) * 12 + day.month - now.month - 1 + (now.day == 1)  # 決める日の前に、1か月分そろう月の数。今日が1日なら、今月も1か月分になる（改善の判定と同じ数え方）
    left = m["price"] * (1 - m["fee"]) / m.get("per", 1) - m["cost"]
    full = m["profit"] / left  # 目標に届くときの、お金を払っている人の数
    s = path(d["business"], "sold.json")
    s = ops.load(s) if s.is_file() else {}
    real, tried = None, ""  # 売ってみて分かった、1か月に新しく払い始める人数。計画より新しい数字があれば、それでも計算する
    if s.get("visitors") and s.get("invited") and s.get("days"):
        reach = min(m["reach"], round(s["visitors"] / s["days"] * 30))
        real = reach * s["acted"] / s["visitors"] * s["paid"] / s["invited"]
        tried = f"1か月に{reach:,}人が見て、{ops.pct(s['acted'] / s['visitors'])}が登録し、{ops.pct(s['paid'] / s['invited'])}が払う"
    for g in d["goals"]:
        if g["profit"] and months < 1:
            pb.error("続けるかを決める日", f"{d['decide_by']}までに、1か月分そろう月がありません。利益の目標を判定できないため、早くても次の次の月の初めにしてください")
        elif g["profit"] and (will := min([round(full * min(1, months / m["keep"]) * left, 2), *([round(real * min(m["keep"], months) * left, 2)] if real is not None else [])])) < g["target"]:
            text = f"需要の確認で置いた計算では、{d['decide_by']}までの最後の月の利益は約{ops.yen(round(full * min(1, months / m['keep']) * left, 2))}で、目標（{ops.yen(g['target'])}）に届くのは公開から約{math.ceil(m['keep'])}か月後です" + (f"。売ってみた結果の数字（{tried}）で計算すると、約{ops.yen(round(real * min(m['keep'], months) * left, 2))}です。低いほうの約{ops.yen(will)}で調べています" if real is not None else "")
            if will <= g["stop_below"]:
                pb.error(f"目標「{g['name']}」", f"{text}。計画どおりに進んでも、やめる数字（{ops.yen(g['stop_below'])}）を下回ります。決める日を遅くするか、数字を見込みに合わせてください")
            else:
                pb.note(f"目標「{g['name']}」", f"{text}。公開の質問に、このことが書かれているかを見てください")


def amounts(text: str) -> set[str]:
    return ops.numbers(text, "円")


def order_of(checks: list[dict], pb: ops.Problems) -> None:
    """確かめる順番の誤りを見つける。使う値が前の応答から取られているか、作ったデータを消す所まであるか。"""
    have = {"uuid", "now"}
    names = [c["name"] for c in checks]
    if len(set(names)) != len(names):
        pb.error("公開後に確かめるもの", "同じ名前の確かめが2つあります。どれが失敗したか分かる名前にしてください")
    for c in checks:
        text = json.dumps([c["path"], c.get("body"), c.get("headers")], ensure_ascii=False)
        for name in re.findall(r"\$\{([a-z]\w*)[^}]*\}", text):
            if name not in have:
                pb.error(c["name"], f"${{{name}}} を、これより前の確かめで save していません")
        have |= set(c.get("save") or {})
    if any(c["method"] != "GET" and not c.get("cleanup") for c in checks) and not any(c.get("cleanup") for c in checks):
        pb.error("公開後に確かめるもの", "データを作る操作があるのに、消す操作（cleanup が true）がありません。続けて監視すると、データが増え続けます")


def visible(body: str) -> str:
    """見る人の目に入る文。HTMLの記号の書き方の違いで「表示されていない」と間違えないため。"""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<!--.*?-->|<(script|style|title|noscript|template)\b.*?</\1>", " ", body))).split())


def fill(v, got: dict):
    """${uuid} は毎回変わる番号、${now+3d} は3日後の時刻、${名前} は前の応答で save した値、${大文字} は環境変数。"""
    if isinstance(v, dict):
        return {k: fill(x, got) for k, x in v.items()}
    if isinstance(v, list):
        return [fill(x, got) for x in v]
    if not isinstance(v, str):
        return v

    def swap(m):
        k = m.group(1)
        if k == "uuid":
            return str(uuid.uuid4())
        if t := re.fullmatch(r"now([+-]\d+)([dhm])", k):
            step = dt.timedelta(**{{"d": "days", "h": "hours", "m": "minutes"}[t.group(2)]: int(t.group(1))})
            return (dt.datetime.now(dt.timezone.utc).replace(microsecond=0) + step).isoformat().replace("+00:00", "Z")
        value = (os.environ.get(k) or "").strip() or None if k.isupper() else got.get(k)
        if value is None:
            raise ValueError(f"{m.group(0)} の値がありません")
        return str(value)
    return re.sub(r"\$\{([^}]+)\}", swap, v)


class SameHost(urllib.request.HTTPRedirectHandler):
    """別のサイトへ転送されるときは、鍵の入ったヘッダーを送らない。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and ops.host(newurl) != ops.host(req.full_url):
            new.headers = {k: v for k, v in new.headers.items() if k.lower() in ("user-agent", "content-type")}
        return new


def opener():
    """1回の確かめの間だけCookieを持つ。ログインの後の画面を、お客さんと同じように続けて確かめるため。"""
    return urllib.request.build_opener(SameHost, urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def ask(url: str, method: str = "GET", data: bytes | None = None, head: dict | None = None, web=None) -> tuple[int, str]:
    end = time.monotonic() + 30

    def body(r) -> str:
        out = b""
        while len(out) < 3_000_000 and (part := r.read1(65_536)):
            out += part
            if time.monotonic() > end:  # 少しずつ送り続ける応答で、監視が止まらないようにする
                raise TimeoutError("30秒たっても応答が終わりません")
        text = out.decode("utf-8", "replace")
        try:
            return json.dumps(json.loads(text), ensure_ascii=False)  # \\u3088 の形で返す応答も、読める文にして比べる
        except ValueError:
            return text

    try:
        with (web or opener()).open(urllib.request.Request(url, data=data, headers=head or {}, method=method), timeout=20) as r:
            return r.status, body(r)
    except urllib.error.HTTPError as e:
        return e.code, body(e)


def parts_of(url: str, body: str) -> list[str]:
    """ページが読み込む見た目とプログラムのファイルが、開けるかを調べる。なければ、ページは真っ白か崩れて見える。"""
    out, here = [], ops.host(url)
    found = re.findall(r"""(?i)<script[^>]+src=["']([^"']+)""", body)
    for tag in re.findall(r"(?i)<link\b[^>]*>", body):  # rel と href は、どちらが先でもよい
        if re.search(r"""(?i)\brel=["']?stylesheet\b""", tag) and (m := re.search(r"""(?i)\bhref=["']([^"']+)""", tag)):
            found.append(m.group(1))
    for u in found:
        full = urllib.parse.urljoin(url, html.unescape(u))
        if ops.host(full) == here:
            try:
                code, text = ask(full, head={"User-Agent": "ai-company-kit-monitor"})
            except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
                code, text = 0, ""
            if code != 200 or not text.strip() or text.lstrip().lower().startswith("<!doctype html"):
                out.append(f"ページが使うファイルが開けません（{urllib.parse.urlparse(full).path}）")
    return out


PRIVATE = re.compile(r"(?i)password|passwd|token|secret|birth|address|(^|_)phone|(^|_)tel$|full_?name|real_?name")


def keys_of(v) -> set[str]:
    """応答の項目の名前。"""
    if isinstance(v, dict):
        return {k for k, x in v.items() if x not in (None, "", [], {})} | {k for x in v.values() for k in keys_of(x)}
    return {k for x in v for k in keys_of(x)} if isinstance(v, list) else set()


def suspects(body: str, public: str) -> list[str]:
    """異常とは決められないが、人が見るべきもの。画面には出ず、プログラムや応答の中だけにあるものも調べる。"""
    out = []
    try:
        data = json.loads(body)
    except ValueError:
        inner = " ".join([*re.findall(r"(?is)<script\b[^>]*>(.*?)</script>", body), *re.findall(r"""(?is)\bdata-[\w-]+=(?:"[^"]*"|'[^']*')""", body)])
        out += ["プログラムの中のメールアドレス"] if any(n == "メールアドレス" and v not in public for n, v in ops.find_personal(html.unescape(inner))) else []
        text = visible(body)
    else:
        out += [f"「{k}」という項目" for k in sorted(keys_of(data)) if PRIVATE.search(k)]
        text = "\n".join(ops.texts(data))
    out += ["住所"] if any(n == "住所" for n, _ in ops.find_personal(text)) else []
    return out + ([ops.GUESSED] if ops.guess_secrets(body) else [])


def readable(body: str) -> str:
    """個人情報を探す文。画面に出る文と、メールや電話のリンク、応答の値だけにする。プログラムの中の数字を、電話番号と取り違えないため。"""
    try:
        return "\n".join(ops.texts(json.loads(body)))
    except ValueError:
        return visible(body) + " " + " ".join(re.findall(r"""(?i)href=["'](?:mailto|tel):([^"'?]+)""", body))


def fetch(c: dict, base: str, public: list[str], got: dict, env: str = "本番", web=None, omitted: tuple = ()) -> dict:
    t, notes = time.monotonic(), []
    try:
        c = c | {k: fill(c[k], got) for k in ("path", "body", "headers") if c.get(k) is not None}
        data = None if c.get("body") is None else json.dumps(c["body"], ensure_ascii=False).encode()
        head = {"User-Agent": "ai-company-kit-monitor", **({"Content-Type": "application/json"} if data else {}), **(c.get("headers") or {})}
        url = base.rstrip("/") + c["path"]
        status, body = ask(url, c["method"], data, head, web)
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as e:
        return {"name": c["name"], "ok": False, "ms": None, "notes": [], "why": [f"確かめられません（{type(e).__name__}：{ops.hide(str(getattr(e, 'reason', e)))[0]}）"]}
    ms, why = round((time.monotonic() - t) * 1000), []
    if status != c["status"]:
        why.append(f"応答が{status}です（正しくは{c['status']}）")
    if "contains" in c and " ".join(c["contains"].split()) not in visible(body):
        why.append(f"「{c['contains']}」が、応答の文にありません（プログラムの中だけにある文は数えません）")
    if ms > c["max_ms"]:
        why.append(f"{ms}ミリ秒かかりました（上限{c['max_ms']}）")
    why += [f"出てはいけない「{x}」が出ています" for x in c.get("not_contains") or [] if x in body]
    if c.get("save"):
        try:
            answer = json.loads(body)
            for name, where in c["save"].items():
                v = answer
                for k in where.split("."):
                    v = v[int(k)] if isinstance(v, list) else v[k]
                got[name] = v
        except (ValueError, KeyError, IndexError, TypeError):
            why.append("次の確かめで使う値（save）が、応答にありません")
    if re.search(r"(?i)<html", body):
        why += parts_of(url, body)
    safe = body
    for k in public:
        safe = safe.replace(k, "")
    why += [f"{n}がページに出ています" for n in ops.find_secrets(safe)]
    sent = json.dumps(c.get("body"), ensure_ascii=False)
    if left := sorted(set(re.findall(r"\{\{(?:%s)\}\}" % "|".join(ops.OWNER_INFO), body))):
        (why if env == "本番" else notes).append(f"{'、'.join(left)} に、値が入っていません")
    if not any((os.environ.get(k) or "").strip() for k in ops.OWNER_INFO.values()):
        notes.append(f"環境変数 {'、'.join(ops.OWNER_INFO.values())} がどれもないため、本人の氏名や住所が出ていないかは調べていません")
    if c["kind"] in ("法律で必要な表示", "問い合わせ"):  # 本人が載せると決めた連絡先。ほかのページに出ていれば異常
        why += [f"特定商取引法の表示で省くと決めた{label}が、ページに出ています" for label in ops.find_owner(html.unescape(body)) if label in omitted]
        for k in ops.OWNER_INFO.values():
            if v := (os.environ.get(k) or "").strip():
                safe = safe.replace(v, "")
    else:
        flat = re.sub(r"\s+", "", html.unescape(body))
        why += [f"本人の{label}が、法律の表示と問い合わせのほかのページに出ています" for label, k in ops.OWNER_INFO.items() if len(v := re.sub(r"\s+", "", os.environ.get(k) or "")) > 1 and v in flat]
    notes += [f"{x}があります。ほかの人の情報か、見せてはいけない値ではないかを確かめてください" for x in suspects(safe, sent)]
    why += [f"{n}が応答に出ています。本人が載せると決めた連絡先なら、法律の表示か問い合わせのページだけに置き、環境変数 {'、'.join(ops.OWNER_INFO.values())} のある環境で確かめてください。ほかの公開してよいものなら public_keys に書いてください" for n in sorted({n for n, v in ops.find_personal(readable(safe)) if n in ("メールアドレス", "電話番号", "カード番号") and v not in sent})]
    if re.search(r"Traceback \(most recent call last\)|\bat \S+ \(.+:\d+:\d+\)|SQLSTATE|localhost:\d+", body):
        why.append("内部のエラーか、手元の環境のアドレスが出ています")
    return {"name": c["name"], "ok": not why, "ms": ms, "why": why, "notes": notes}


def improve():
    """改善のスクリプト。今使っている目標を、同じ決まりで読むために使う。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("improve", Path(__file__).resolve().parents[2] / "improve/scripts/improve.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["product", "new", "check", "preflight", "smoke", "watch", "apply"])
    ap.add_argument("--business", required=True)
    ap.add_argument("--env", choices=["試験用", "本番"], default="本番")
    ap.add_argument("--wait", type=int, default=60, help="watch で、もう一度確かめるまでの秒数")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--after-rollback", action="store_true")
    a = ap.parse_args()
    if a.action == "product":
        if a.check:
            d, pb = ops.product(a.business), ops.Problems()
            if (ops.today() - dt.date.fromisoformat(d["checked"])).days > 30:
                pb.note("商品の事実", "実際の動きと照らしてから30日を過ぎています。もう一度確かめてください")
            return pb.finish("商品の事実の書き方に問題はありません。実際の動きと合うかは、動かして確かめてください")
        print(f"作りました：{ops.save(path(a.business, 'product.json'), ops.blank(ops.PRODUCT) | {'business': a.business}, new=True)}")
        return 0
    f = path(a.business)
    if a.action == "new":
        print(f"作りました：{ops.save(f, ops.blank(SPEC) | {'business': a.business}, new=True)}")
        return 0
    d, pb = ops.load(f), ops.Problems()
    ops.mine(d, "business", a.business)
    if a.action == "check":
        preflight(d, pb, waiting_ok=True)
        return pb.finish("本人の答えのほかは、公開の条件がそろっています")
    if a.action == "preflight":
        preflight(d, pb)
        return pb.finish("公開してよい条件がそろっています")
    if not ops.check(d, SPEC, "公開の計画", pb):
        return pb.finish("")
    checks = d["rollback"]["checks"] if a.after_rollback else d["checks"]
    env = "本番" if a.action == "apply" else a.env
    if a.action == "apply":
        now = ops.product(a.business)
        last = (ops.releases(a.business) or [{}])[-1]
        moved = last.get("moved", True) if a.after_rollback else "next" in now  # 商品の事実を移す公開か。事実が変わらない2回目からの公開では、公開の記録だけを足す
        if a.after_rollback and last and last.get("owner_record") != d["owner_record"]:
            raise ops.OpsError(f"公開の計画（release.json）は記録「{d['owner_record']}」のもので、公開の記録（released.json）の最後の有効な公開は記録「{last.get('owner_record')}」のものです。この計画の公開は、もう元に戻したと残っているか、まだ公開の記録にありません。別の公開も元に戻したのなら、release.json をその公開のときの中身に戻してから、もう一度動かしてください。戻ったことの確かめ（rollback の checks）は、公開ごとに違うためです")
        if a.after_rollback and moved and "next" not in (now.get("before") or {}):
            raise ops.OpsError("元に戻す前の事実（before と、その中の next）がありません。release.py apply で公開した商品の事実だけを、元に戻せます")
        if not a.after_rollback and not moved and now["stage"] != "公開中":
            raise ops.OpsError("公開を待っている事実（next）がありません")
        if not a.after_rollback and not moved and last.get("owner_record") == d["owner_record"]:
            raise ops.OpsError("この公開は、もう公開の記録（released.json）に残してあります。公開を待っている事実（next）もありません")
    if a.action == "watch":
        order_of(checks, pb)
        if pb.errors:
            return pb.finish("")

    law = ops.ROOT / "business" / ops.slug(a.business, "business") / "tokusho.json"
    omitted = tuple({"seller": "氏名", "address": "住所", "phone": "電話番号"}[k] for k in (ops.load(law).get("omit") or []) if k in ("seller", "address", "phone")) if law.is_file() else ()

    def look() -> list[dict]:
        got: dict = {}  # 前の応答で受け取った値。確かめるたびに空から始める
        web = opener()
        return [fetch(c, d["env"][env], d["public_keys"], got, env, web, omitted) for c in checks]

    rs = look()
    bad = [r["name"] for r in rs if not r["ok"]]
    if a.action == "watch" and bad:
        time.sleep(a.wait)  # 1回だけの失敗は、通信の揺れと区別できない。操作は順番につながっているため、全体をもう一度確かめる
        rs = look()
    print(ops.table(["確かめたもの", "結果", "時間", "問題"], [[r["name"], "正常" if r["ok"] else "異常", f"{r['ms']}ミリ秒" if r["ms"] is not None else "-", "、".join(r["why"]) or "なし"] for r in rs]))
    for r in rs:
        for n in r["notes"]:
            print(f"確認　{r['name']}：{n}")
    still = [r["name"] for r in rs if not r["ok"]]
    if leaked := [r["name"] for r in rs if any("に出ています" in w for w in r["why"])]:
        print(f"判断：鍵か個人情報が出ています（{'、'.join(leaked)}）。元に戻しても消えないことがあるため、本人が公開の答えで許しているなら、すぐに準備中のページ（close）へ切り替え、CEOへ報告してください")
    if a.action == "apply" and not still:
        if moved:
            if a.after_rollback and "next" in now:
                print("確認　次の公開のために書いてあった next を、元に戻した公開の中身で置き換えます。置き換える前の中身は、次のとおりです。戻した公開をやり直した後に、書き直してください：\n" + json.dumps(now["next"], ensure_ascii=False, indent=2))
            new = ops.unreleased(now) if a.after_rollback else ops.released(now, ops.today().isoformat())
            print(f"書き込みました：{ops.save(path(a.business, 'product.json'), new)}")
        log = path(a.business, "released.json")
        # 公開した日と、そのとき本人が決めていた目標を残す。改善の判定は、ここから読む。元に戻したときは、その事実を足す。行は消さない
        row = {"date": ops.today().isoformat(), "rolled_back": True} if a.after_rollback else {"date": ops.today().isoformat(), "owner_record": d["owner_record"], "goals": d["goals"], "decide_by": d["decide_by"], "moved": moved, "answered": ops.decided_on(d["owner_record"], "公開", f"business/{a.business}/release.json")}
        if not a.after_rollback or last:
            ops.save(log, [*(ops.load(log) if log.is_file() else []), row])
            print(f"書き込みました：{log}" + ("（この公開を、元に戻したと残しました。改善の判定では、公開していなかったものとして扱います）" if a.after_rollback else ""))
    if a.action == "watch":
        if still:
            print(f"判断：{a.wait}秒空けた2回とも異常です（{'、'.join(still)}）。{d['rollback']['to']}へ戻し、原因は戻した後に調べてください")
        elif bad:
            print(f"確認　1回目だけ異常でした：{'、'.join(bad)}")
    print(f"結果：{len(rs) - len(still)}件が正常、{len(still)}件が異常")
    return int(bool(still))


if __name__ == "__main__":
    ops.run(main)
