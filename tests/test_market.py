"""集客、営業、問い合わせ。"""
import json
import os

import pytest
from conftest import load, split

M, S, H = "marketing/scripts/posts.py", "sales/scripts/sales.py", "support/scripts/support.py"
TEXT = "領収書の写真から一覧を作るアプリを作っています。"


# ---- 集客 ----

WHAT = ("商品の事実", "領収書の写真から一覧を作る")


def post(kinds=(), **kw):
    p = {"id": "1", "medium": "X", "type": "失敗から", "at": "2026-12-26T19:00+09:00", "text": TEXT, "tags": [], "media": [], "promotion": "自分の商品だと分かる", **kw}
    return {"sentences": split("\n".join(x for x in (p.get("title", ""), p["text"], *p["tags"], *p["media"]) if x), **{TEXT: WHAT, **dict(kinds)}), **p}


@pytest.fixture
def scope(box):
    box.product()
    for m in ("X", "Threads", "YouTube", "Instagram", "記事"):
        f = f"business/b/marketing/scope-{m.lower()}.json"
        box.put(f, {"business": "b", "medium": m, "owner_record": f"sns-{ord(m[0])}{len(m)}", "style": "s", "per_day": 2, "until": "2027-01-31", "own_links": ["kakei.jp"], "other_links": ["nta.go.jp"], "never": ["神アプリ"]})
        box.decide(f"sns-{ord(m[0])}{len(m)}", "媒体と投稿の範囲", f)
    return box


def check(box, *posts, code=0, action="check", **kw):
    return box.run(M, action, "--business", "b", "--posts", box.put("p.json", list(posts)), code=code, **kw)


@pytest.mark.parametrize("kw, message", [
    ({"text": TEXT + "あ" * 141}, "上限の280を超えて"), ({"medium": "Bluesky"}, "本人が決めた範囲"), ({"promotion": "広告か提携"}, "広告だと分かる表示"), ({"link": "https://evil.jp/x"}, "決めていないリンク先"),
    ({"text": TEXT + "https://evil.jp/x"}, "決めていないリンク先"), ({"at": "2027-02-01T10:00+09:00"}, "期限"), ({"at": "2026-12-24T10:00+09:00"}, "過ぎています"), ({"text": TEXT + "神アプリです"}, "使わないと決めた"),
    ({"medium": "YouTube"}, "題名がありません"), ({"medium": "Instagram", "tags": list("abcdef")}, "上限の5個"), ({"text": TEXT + "業界No.1です。", "kinds": {"No.1": ("事実を伝える文ではない", "")}}, "根拠のアドレスがないと"), ({"text": TEXT + "業界Ｎｏ．１です。", "kinds": {"Ｎｏ．１": ("事実を伝える文ではない", "")}}, "根拠のアドレスがないと"),
    ({"text": TEXT + "月500円です。", "kinds": {"月500円": ("商品の事実", "月980円")}}, "商品の事実にない数字"), ({"text": TEXT + "10人まで使えます。", "kinds": {"10人": ("商品の事実", "5人まで使える")}}, "商品の事実にない数字"),
    ({"text": TEXT + "無料です。", "kinds": {"無料": ("商品の事実", "無料")}}, "文をそのまま写して"), ({"text": TEXT + "多くの方に選ばれています。", "kinds": {"多くの": ("事実を伝える文ではない", "")}}, "根拠のアドレスがないと"),
    ({"text": TEXT + "お客さんの声が届いています。", "kinds": {"声が": ("事実を伝える文ではない", "")}}, "事実として読まれる可能性"), ({"text": TEXT + "六割の人が失敗します。", "kinds": {"六割": ("事実を伝える文ではない", "")}}, "事実として読まれる可能性"),
    ({"text": TEXT + "申告が半分の時間になります。", "kinds": {"半分": ("資料", "ない")}}, "資料のアドレス"), ({"text": TEXT + "申告が半分の時間になります。", "kinds": {"半分": ("資料", "https://example.com/a")}}, "資料のアドレス"),
    ({"text": TEXT + "3分で終わりました。", "kinds": {"3分": ("自分で確かめた", "zz：測った")}}, "作業の記録のid"), ({"text": TEXT + "かんたんです。", "sentences": []}, "1件以上"), ({"text": TEXT + "かんたんです。", "sentences": split(TEXT)}, "今の文と合いません"),
    ({"text": "カケイ、便利だった。もう手で書けない。", "promotion": "宣伝ではない"}, "作っている側だと分かる文"), ({"text": "カケイ、便利だった。もう手で書けない。"}, "作っている側だと分かる言葉"),
    ({"text": "領収書の整理のしかたを書きました。https://kakei.jp/how", "promotion": "宣伝ではない"}, "商品かサイト"), ({"text": "領収書の整理のしかたは kakei.jp で読めます。", "promotion": "宣伝ではない", "kinds": {"読めます": ("事実を伝える文ではない", "案内")}}, "商品かサイト"),
    ({"tags": ["満足度No1"], "kinds": {"満足度": ("事実を伝える文ではない", "")}}, "根拠のアドレスがないと"),
])
def test_post_rejects(scope, kw, message):
    assert message in check(scope, post(**kw), code=1)


def test_post_ok(scope):
    check(scope, post())
    check(scope, post(text=TEXT + "月980円です。", kinds={"980": ("商品の事実", "月980円")}))
    assert "★「業界No.1を目指しません。」（理由：呼びかけ）" in check(scope, post(text=TEXT + "業界No.1を目指しません。"))  # 理由を書けば止めず、検品に目立たせる
    assert "「画面の文」" in check(scope, post(media=["画面の文"]))  # 画像と動画の中の文も、同じように調べる
    assert "事実として読まれる可能性" in check(scope, post(media=["使うと3分で終わります。"], kinds={"3分": ("事実を伝える文ではない", "")}), code=1)
    check(scope, post(text="［PR］友人に紹介を頼みました。", promotion="広告か提携"))
    scope.put("records/measure.json", {})
    check(scope, post(text=TEXT + "3分で終わりました。", kinds={"3分": ("自分で確かめた", "measure：10枚を時計で測った")}))
    out = check(scope, post(text="国税庁の説明が分かりやすいです。https://www.nta.go.jp/a?b=1 を読んでください。", promotion="宣伝ではない"))
    assert "・「国税庁の説明が分かりやすいです。」" in out  # 手がかりの言葉がない文も、判断を全て見せる
    check(scope, post(text=TEXT + "領収書は、かんたんに言うと「お金の記録」です。必要なのはカメラだけです。"))


def test_post_split_keeps_choices(scope):
    f = scope.put("p.json", [post(sentences=[])])
    scope.run(M, "split", "--business", "b", "--posts", f)
    d = scope.get("p.json")
    assert [x["kind"] for x in d[0]["sentences"]] == [""]
    d[0]["sentences"][0] |= {"kind": WHAT[0], "basis": WHAT[1]}
    scope.put("p.json", [d[0] | {"text": TEXT + "加えた文です。"}])
    scope.run(M, "split", "--business", "b", "--posts", f)
    assert [x["kind"] for x in scope.get("p.json")[0]["sentences"]] == [WHAT[0], ""]


def test_planned_product_must_say_so(scope):
    scope.product(stage="予定")
    text = "領収書の写真から一覧を作るアプリです。私たちが作りました。"
    assert "まだ使えません" in check(scope, post(text=text, kinds={"領収書": WHAT}), code=1)
    check(scope, post(text=text + "今は準備中です。", kinds={"領収書": WHAT}))


def test_post_counts():
    n = load(M).length
    assert n("👨‍👩‍👧‍👦" * 26, "x") == 52 and n("❤️" * 100, "x") == 200 and n("か\u3099" * 140, "x") == 280 and n("あ" * 128 + " https://a.jp/" + "x" * 99, "x") == 280


def test_post_repeat_limit_and_record(scope):
    check(scope, post(), action="record")
    assert "ほとんど同じ文" in check(scope, post(id="2"), code=1)
    a, b = post(id="2", text="朝の家計簿づけを助けるアプリを開発しています。"), post(id="3", text="税理士に渡す前の確認画面を、私たちは今週作り直しました。")
    assert "1日2件" in check(scope, a, b, code=1)
    old = scope.get("business/b/marketing/posted.json")
    old[0]["at"] = "2026-12-26T19:00"  # 時差がない古い記録は、日本時間とみなす
    scope.put("business/b/marketing/posted.json", old)
    assert "1日2件" in check(scope, a, b, code=1)
    assert "90日" in check(scope, post(id="4", text="別の話です。私たちの話です。", at="2027-04-02T10:00+09:00"), code=1, today="2027-04-01")


def test_post_results_by_type(scope):
    ask = lambda *x, code=0: scope.run(M, *x, "--business", "b", "--medium", "X", code=code)  # noqa: E731
    num = lambda i, days=7, v=100, s=5, u=1: ("result", "--id", i, "--days", days, "--views", v, "--saves", s, "--signups", u)  # noqa: E731
    assert "まだありません" in ask("types", code=2)
    assert "先に record" in ask(*num("1"), code=2)
    scope.put("business/b/marketing/posted.json", [post(id=str(i), at=f"2026-12-{i + 1:02}T19:00+09:00", type="失敗から" if i < 6 else "手順") for i in range(1, 8)])
    for i in range(1, 8):
        ask(*num(i))
    ask(*num(1, days=30, v=900))
    assert "すでにあります" in ask(*num(1), code=2) and "多くなって" in ask(*num(2, days=9, v=1), code=2)
    out = ask("types")
    assert "| X | 7日後 | 失敗から | 5件 | 500 | 5.0% | 1.0% | 比べてよい |" in out and "| 手順 | 2件 |" in out and "まだ決めない" in out and "| 30日後 | 失敗から | 1件 | 900 |" in out


def test_ended_business_does_not_post(scope):
    scope.product(stage="終了")
    assert "終了しています" in check(scope, post(), code=1)


def test_scope_must_be_decided_as_is(scope):
    f = "business/b/marketing/scope-x.json"
    d = scope.get(f)
    scope.put(f, d | {"per_day": 50})
    assert "中身が変わっています" in check(scope, post(), code=1)
    scope.put(f, d)
    scope.decide(d["owner_record"], "媒体と投稿の範囲", f, answered=False)
    assert "待っています" in check(scope, post(), code=1)
    scope.run(M, "scope", "--business", "b", "--medium", "X")  # 本人に聞く前の検品は通る


def test_article(scope):
    scope.run(M, "new-article", "--business", "b", "--name", "a")
    assert scope.run(M, "article", "--business", "b", "--name", "a", code=1)
    scope.put("business/b/marketing/article-a.json", {"title": "領収書の整理のしかた", "at": "2026-12-26T09:00+09:00", "description": "個人で働く人が、領収書を月末にまとめて整理する手順です。写真の撮り方から、税理士に渡す形までを説明します。", "reader": "r", "query": "q", "only_here": "o", "promotion": "宣伝ではない", "sentences": []})
    good = "# 領収書の整理のしかた\n\n## 撮る\n\n明るい所で撮ります。\n\n## 分ける\n\n店ごとに分けます。\n\n## 確かめた資料\n\n- [国税庁](https://www.nta.go.jp/a)\n"
    f = "business/b/marketing/article-a.md"
    scope.put(f, good)
    names = ("--business", "b", "--name", "a")
    scope.run(M, "split", *names)
    meta = "business/b/marketing/article-a.json"
    label = lambda: scope.put(meta, (d := scope.get(meta)) | {"sentences": [x | {"kind": "事実を伝える文ではない"} for x in d["sentences"]]})  # noqa: E731
    label()
    assert not any("国税庁" in x["s"] for x in scope.get(meta)["sentences"])
    scope.run(M, "article", *names)
    assert "期限" in scope.run(M, "article", *names, code=1, today="2027-02-01")
    for old, new, message in (("店ごとに分けます。", "〇〇に分けます。", "仮の文"), ("店ごとに分けます。", "7割の人が失敗します。", "事実として読まれる可能性"), ("https://www.nta.go.jp/a", "なし", "資料のアドレス"), ("明るい所で撮ります。\n\n", "", "中身のない見出し"), ("店ごとに", "[ここ](https://evil.jp)で", "リンク先")):
        scope.put(f, good.replace(old, new))
        scope.run(M, "split", *names), label()
        assert message in scope.run(M, "article", "--business", "b", "--name", "a", code=1), message
    scope.put(meta, scope.get(meta) | {"description": "7割の人が失敗する、領収書の整理。個人で働く人が、月末にまとめて整理する手順です。"})
    scope.put(f, good.replace("店ごとに分けます。", "```text\n8割の人が失敗します。\nls -l 90\n```\n![9割の人が失敗](a.png)"))
    scope.run(M, "split", *names), label()
    out = scope.run(M, "article", *names, code=1)
    assert all(f"{n}割の人が失敗" in out for n in (7, 8, 9)) and "ls -l" not in out  # 説明文、囲みの中の日本語、画像の説明も調べる


def test_article_record_and_limit(scope):
    scope.run(M, "new-article", "--business", "b", "--name", "a")
    body = "# 領収書の整理のしかた\n\n## 撮る\n\n明るい所で撮ります。\n\n## 分ける\n\n店ごとに分けます。\n\n## 確かめた資料\n\n- [国税庁](https://www.nta.go.jp/a)\n"
    def make(name, text, at="2026-12-26T09:00+09:00"):
        meta = f"business/b/marketing/article-{name}.json"
        scope.put(f"business/b/marketing/article-{name}.md", text)
        scope.put(meta, {"title": "領収書の整理のしかた", "at": at, "description": "d", "reader": "r", "query": "q", "only_here": "o", "promotion": "宣伝ではない", "sentences": []})
        scope.run(M, "split", "--business", "b", "--name", name)
        scope.put(meta, (d := scope.get(meta)) | {"sentences": [x | {"kind": "事実を伝える文ではない"} for x in d["sentences"]]})
    make("a", body)
    scope.run(M, "record", "--business", "b", "--name", "a")
    scope.run(M, "article", "--business", "b", "--name", "a")  # 公開した記事を、もう一度検査しても通る
    assert "ほとんど同じ文" in scope.run(M, "record", "--business", "b", "--name", "a", code=1)
    make("c", body)
    assert "ほとんど同じ文" in scope.run(M, "article", "--business", "b", "--name", "c", code=1)
    posted = scope.get("business/b/marketing/posted.json")
    scope.put("business/b/marketing/posted.json", posted + [{**posted[0], "id": "z", "text": "別の話"}])
    make("d", body.replace("明るい所で撮ります。", "朝の窓の近くが向いています。影が入ったら撮り直します。").replace("店ごとに分けます。", "封筒を月ごとに用意して、日付の順に入れます。足りないものは付せんに書きます。"))
    assert "1日2件" in scope.run(M, "article", "--business", "b", "--name", "d", code=1)
    make("d", body, at="あした")
    assert "at は" in scope.run(M, "article", "--business", "b", "--name", "d", code=1)


# ---- 営業 ----

SENDER = {"name": "{{氏名}}", "address": "{{住所}}", "contact": "info@kakei.jp"}
SIGN = "{{氏名}} {{住所}} info@kakei.jp"
STOP = "今後の連絡が不要でしたら、その旨をご返信ください。"


@pytest.fixture
def sales(box):
    box.product()
    f = "business/b/sales/scope.json"
    box.put(f, {"business": "b", "owner_record": "s", "target": "t", "message_pattern": "m", "per_day": 2, "max_discount": 0.1, "min_unit_price": 1000, "tax_rate": 0.1, "tax_included": False, "earliest_delivery_days": 7, "until": "2027-01-31", "sender": SENDER})
    box.decide("s", "営業の範囲", f)
    return box


USE = "お問い合わせは下のフォームからお送りください。"
PAGE = USE + "担当者が確認し、3営業日以内にお返事いたします。"


def lead(name="青空食堂", url="https://www.aozora.jp/", quote="英語のメニューを準備中です", refuses=(), kinds=(), **kw):
    msg = f"{name} 御中\n{url} のお知らせに「{quote}」とあるのを拝見しました。写真から一覧を作れます。{STOP}\n{SIGN}"
    x = {"company": name, "url": url, "why": "w", "why_url": url + "news", "why_quote": quote, "channel": "問い合わせフォーム", "contact_url": url + "c", "contact_page": PAGE, "read_on": "2026-12-24", "contact_use": USE, "stop_how": STOP,
         "to": url + "c", "subject": "s", "message": msg, **kw}
    if not x["to"].startswith("sha-") and not kw.get("raw"):
        x["to"] = load(S).sealed(x["to"])
    x.pop("raw", None)
    judged = [{"sentence": t, "refuses": t in refuses} for t in split_page(x["contact_page"])]
    return {"judged": judged, "sentences": split(f"{x['subject']}\n{x['message']}", **{"写真から一覧": WHAT, quote: ("資料", url + "news"), **dict(kinds)}), **x}


def split_page(text):
    return [x["s"] for x in split(text)]


def leads(sales, *x, code=0, action="leads"):
    return sales.run(S, action, "--business", "b", "--leads", sales.put("l.json", list(x)), code=code)


REFUSE = ["営業目的のご連絡はお断りしております。", "このフォームからの営業・セールスは固くお断りします。", "広告宣伝メールの受信は拒否いたします。", "営業のご案内はご遠慮ください。", "当フォームでの売り込みは受け付けておりません。", "セールスのご連絡にはお返事いたしかねます。", "No sales or marketing inquiries, please.", "業者の方からのご提案は、対応しておりません。",
          "こちらはお客様専用の窓口です。", "ご予約以外のご連絡にはお返事できません。", "業者の方はお控えください。"]


@pytest.mark.parametrize("text", REFUSE)
def test_leads_every_suspicious_sentence_must_be_judged(sales, text):
    page = PAGE + text
    assert "judged が、contact_page の文と合いません" in leads(sales, lead(contact_page=page, judged=[{"sentence": USE, "refuses": False}]), code=1)
    assert f"「{split_page(text)[0]}" in leads(sales, lead(contact_page=page))  # 断っていないとした文は、検品に見せる
    assert "断っています" in leads(sales, lead(contact_page=page, refuses=split_page(text)), code=1)


def test_leads_not_refusing(sales):
    t = "新メニューのご案内は、このページに載せます。"
    leads(sales, lead(contact_page=PAGE + "営業時間は10時から18時です。"))
    leads(sales, lead(contact_page=PAGE + t))
    sales.run(S, "page", "--business", "b", "--leads", sales.put("p.json", [lead(contact_page=PAGE + t, judged=[])]))
    assert sales.get("p.json")[0]["judged"][-1] == {"sentence": t, "refuses": None}
    sales.run(S, "split", "--business", "b", "--leads", sales.put("p.json", [lead(sentences=[])]))
    assert any("写真から一覧" in x["s"] for x in sales.get("p.json")[0]["sentences"])


def test_leads_facts_and_owner_info(sales):
    assert "そのまま写して" in leads(sales, lead(kinds={"写真から一覧": ("商品の事実", "写真から10か国語に訳す")}), code=1)
    assert "contact_use には" in leads(sales, lead(contact_use="なんでも"), code=1)
    assert "宛先の値が dist/ にありません：青空食堂" in leads(sales, lead(), action="fill", code=2)
    sales.run(S, "split", "--business", "b", "--leads", sales.put("l.json", [lead(raw=True)]))
    assert "aozora.jp/c" not in sales.get("l.json")[0]["to"]
    assert "OWNER_NAME" in leads(sales, lead(), action="fill", code=2)
    os.environ |= {"OWNER_NAME": "見本の名前", "OWNER_ADDRESS": "見本の住所"}
    try:
        leads(sales, lead(), action="fill")
    finally:
        del os.environ["OWNER_NAME"], os.environ["OWNER_ADDRESS"]
    one = sales.get("dist/b/l.json")[0]
    assert "見本の名前 見本の住所" in one["message"] and one["to"] == "https://www.aozora.jp/c"
    f = "business/b/sales/scope.json"
    sales.put(f, sales.get(f) | {"sender": SENDER | {"address": "東京都港区芝公園4-2-8"}})
    assert "{{住所}}" in sales.run(S, "scope", "--business", "b", code=1)


def test_leads_no_reply_and_restart(sales):
    old = [{"company": f"店{i}", "url": f"https://s{i}.jp/", "to": f"https://s{i}.jp/c", "message": f"{i}", "reply": False, "sent_on": "2026-12-01"} for i in range(20)]
    sales.put("business/b/sales/sent.json", old)
    assert "返信が1件もありません" in leads(sales, lead(), code=1)
    sales.run(S, "restart", "--business", "b", "--text", "相手を、予約の受付をしている店に変えた")
    leads(sales, lead())
    assert sales.get("business/b/sales/sent.json")[:20] == old  # 前の行は書き換えない


@pytest.mark.parametrize("kw, message", [
    ({"message": "青空食堂様 英語のメニューを準備中です とのこと。" + STOP + "{{氏名}} info@kakei.jp"}, "住所"), ({"message": "青空食堂様 英語のメニューを準備中です とのこと。{{氏名}} {{住所}} info@kakei.jp"}, "断る方法"), ({"stop_how": "返信"}, "断る方法"),
    ({"message": "青空食堂様 便利です。" + STOP + "{{氏名}} {{住所}} info@kakei.jp"}, "どの会社にも送れる文"), ({"contact_page": "要約：問題なし"}, "要約せずに"), ({"read_on": "2026-12-01"}, "7日以内"),
])
def test_leads_message(sales, kw, message):
    assert message in leads(sales, lead(**kw), code=1)


def test_leads_duplicates_and_log(sales):
    a, b = lead(), lead("海風亭", "https://umikaze.jp/", "冬の宿泊の予約を受け付けています")
    assert "同じ相手" in leads(sales, a, lead("別名", "https://aozora.jp/other"), code=1)
    blogs = [lead("店A", "https://ameblo.jp/a", "犬の写真を毎日のせています"), lead("店B", "https://ameblo.jp/b", "陶芸の体験を始めました")]
    for x in blogs:  # 同じブログのサービスを使う、別の店
        x["message"] = f"{x['company']} 御中 {x['why_quote']} を読みました。" + ("写真の整理に困っていませんか。" if "A" in x["company"] else "予約の受付を手伝えます。申込書を読み取ります。") + STOP + SIGN
        x["sentences"] = split(f"s\n{x['message']}")
    assert "同じ相手" not in leads(sales, *blogs, code=None)
    leads(sales, a, action="record")
    leads(sales, a)  # 送った一覧を、もう一度検査しても通る
    assert "全て送った" in leads(sales, a, action="record", code=2)
    assert "2026-12-25に連絡済み" in leads(sales, lead(message=a["message"].replace("拝見しました", "読みました")), code=1)
    assert "3件で、本人が決めた1日2件" in leads(sales, b, lead("山猫軒", "https://yamaneko.jp/", "注文の多い店になりました"), code=1)
    sales.run(S, "replied", "--business", "b", "--company", "青空食堂")
    log = sales.get("business/b/sales/sent.json")
    assert "replied" not in log[0] and log[-1] == {"company": "青空食堂", "replied": "2026-12-25"}


def answer_to(**kw):
    x = {"company": "青空食堂", "url": "https://www.aozora.jp/", "channel": "相手からの連絡への返信", "reply_proof": "12月20日に、料金を聞く連絡が来た", "to": load(S).sealed("a@aozora.jp"), "subject": "料金について", "message": "青空食堂様\n月980円です。\n{{氏名}}", **kw}
    return {"sentences": split(f"{x['subject']}\n{x['message']}", **{"980円": ("商品の事実", "月980円")}), **x}


def test_reply_is_checked_and_recorded(sales):
    leads(sales, lead(), action="record")
    leads(sales, answer_to())
    assert "そのまま写して" in leads(sales, answer_to(message="月500円です。", sentences=split("料金について\n月500円です。", 月500円=("商品の事実", "月500円"))), code=1)
    leads(sales, answer_to(), action="record")
    log = sales.get("business/b/sales/sent.json")
    assert [p["reply"] for p in log] == [False, True] and "aozora.jp/c" not in json.dumps(log)
    b, c = lead("海風亭", "https://umikaze.jp/", "冬の宿泊の予約を受け付けています"), lead("山猫軒", "https://yamaneko.jp/", "注文の多い店になりました")
    leads(sales, b)  # 返信は、1日の件数に数えない
    assert "3件で" in leads(sales, b, c, code=1)


def test_refused_company_is_never_contacted_again(sales):
    run = lambda *x, code=0: sales.run(S, "refused", "--business", "b", *x, code=code)  # noqa: E731
    assert "渡してください" in run("--company", "青空食堂", code=2)
    assert "連絡先が入って" in run("--company", "青空食堂", "--url", "https://aozora.jp/", "--text", "a@b.co から断られた", code=2)
    run("--company", "青空食堂", "--url", "https://aozora.jp/", "--text", "12月25日に、今後は不要と返信があった")
    assert "どの事業からも送らない" in leads(sales, lead(), code=1)
    assert "どの事業からも送らない" in leads(sales, lead("別の名前"), code=1)  # 同じサイトなら、名前を変えても止まる
    assert "新しく来た連絡への返事だけ" in leads(sales, answer_to())
    leads(sales, lead("海風亭", "https://umikaze.jp/", "冬の宿泊の予約を受け付けています"))


def test_leads_keep_no_contact_in_repository(sales):
    page = PAGE + "担当の連絡先は a@aozora.jp です。"
    assert "dist/ に移して" in leads(sales, lead(contact_page=page), code=1) and "dist/ に移して" in leads(sales, lead(raw=True), code=1)
    f = sales.put("l.json", [lead(contact_page=page, to="a@aozora.jp", raw=True)])
    sales.run(S, "page", "--business", "b", "--leads", f)
    assert "a@aozora.jp" not in f.read_text() and "a@aozora.jp" in (sales.root / "dist/b/to-l.json").read_text()
    leads(sales, *sales.get("l.json"))


def test_quote(sales):
    q = {"customer": "A", "date": "2026-12-25", "valid_days": 30, "delivery_days": 10, "billing": "1回払い", "months": 1, "payment": "銀行振込", "discount": 0.1, "lines": [{"item": "x", "quantity": 3, "unit_price": 3333}], "answered": [{"q": "何人まで使えますか", "a": "5人まで使えます。"}], "not_included": ["保守"], "sentences": split("x\n5人まで使えます。", **{"5人": ("商品の事実", "5人まで使える")})}
    run = lambda kw={}, code=0: sales.run(S, "quote", "--business", "b", "--input", sales.put("q.json", q | kw), code=code)  # noqa: E731
    out = run()
    assert all(x in out for x in ("小計：9,999円", "値引き：-999円", "消費税（10%）：900円", "合計：9,900円（税込み）", "2027-01-24", "5人まで使えます。"))
    assert "12か月の合計：118,800円" in run({"billing": "月額", "months": 12})
    for kw, message in (({"discount": 0.2}, "上限"), ({"date": "2026-10-01"}, "もう過ぎて"), ({"answered": [{"q": "何人まで", "a": "10人まで使えます。"}]}, "今の文と合いません"), ({"delivery_days": 3}, "最短"), ({"lines": [{"item": "x", "quantity": 1, "unit_price": 500}]}, "下限"), ({"lines": [{"item": "x", "quantity": 1, "unit_price": 1050}]}, "下限"), ({"lines": [{"item": "x", "quantity": -1, "unit_price": 5000}]}, "0より大きい")):
        assert message in run(kw, 1), message
    assert "単価3,333円が、商品の事実の値段（月980円）と違います" in out
    sales.put("q.json", q)
    assert "OWNER_NAME" in sales.run(S, "fill", "--business", "b", "--input", "q.json", code=2)


# ---- 問い合わせ ----

@pytest.fixture
def desk(box, tmp_path_factory):
    box.product()
    f = "business/b/support/scope.json"
    box.run(H, "new-scope", "--business", "b")
    box.put(f, box.get(f) | {"owner_record": "reply-ok", "channel": "問い合わせに届いたメールへ、同じ宛先から返信する"})
    box.decide("reply-ok", "問い合わせの範囲", f)
    return box, tmp_path_factory.mktemp("desk")


def take(desk, body, names="なし"):
    box, d = desk
    (d / "m.txt").write_text(body)
    return box.run(H, "intake", "--in", d / "m.txt", "--out", d / "w", "--names", names)


ASKS = ["お金", "契約", "個人情報", "法律と苦情", "安全", "取材と提携"]


def case_of(desk):
    return next((desk[1] / "w").glob("case-*.json"))


KIND = {"なるのは": ("確かめた事実", "再現した"), "消えて": ("確かめた事実", "記録を見た"), "更新": ("確かめた事実", "動かした")}


def answer(desk, yes=(), reply="", code=0, kinds=(), **kw):
    box, d = desk
    f = case_of(desk)
    table = {**KIND, **dict(kinds)}
    c = json.loads(f.read_text()) | {"feature": "一覧", "kind": "不具合", "ask": {k: {"answer": "はい" if k in yes else "いいえ", "why": "w"} for k in ASKS}, "asked": [{"q": "なぜ空か", "a": "表示の不具合です"}], "cause": "表示の誤り", "evidence": "再現した", "now": "更新を押す",
                                       "sentences": [{"s": x["s"], "kind": k, "basis": b} for x in split(reply) for k, b in [next((v for p, v in table.items() if p in x["s"]), ("あいさつかおわび", ""))]]} | kw
    f.write_text(json.dumps(c, ensure_ascii=False))
    (d / "r.txt").write_text(reply)
    return box.run(H, "reply", "--business", "b", "--case", f, "--reply", d / "r.txt", code=code)


OK = "一覧が空になるのは、表示の不具合です。データは消えていません。画面の右上の「更新」を押すと、表示されます。"


def test_support_hides(desk):
    out = take(desk, "山田 太郎です。息子の健太の件です。０９０－１２３４－５６７８ / taro@example.com 東京都港区芝公園4-2-8。カードは4242 4242 4242 4242、予約番号は1234567890123456です。", "山田太郎,健太")
    text = case_of(desk).read_text()
    for secret in ("山田", "太郎", "健太", "1234-5678", "１２３４", "taro@", "芝公園", "4242"):
        assert secret not in text, secret
    assert "1234567890123456" in text and "カード番号" in out  # 予約番号はカード番号ではない
    assert "見つかりません" in desk[0].run(H, "intake", "--in", desk[1] / "m.txt", "--out", desk[1] / "w", "--names", "鈴木", code=2)
    assert "リポジトリの外" in desk[0].run(H, "intake", "--in", desk[1] / "m.txt", "--out", desk[0].root / "w", "--names", "なし", code=2)


@pytest.mark.parametrize("body, topic", [("二重に引き落とされていました。", "お金"), ("お金を返してほしいです。", "お金"), ("別の先生の生徒の名前が見えています。", "個人情報"), ("充電中に煙が出ました。", "安全"), ("消費生活センターに相談します。", "法律と苦情"), ("もうやめたいです。", "契約")])
def test_support_hint_and_owner(desk, body, topic):
    take(desk, body)
    assert f"・{topic}：いいえ（理由：w）　★文に" in answer(desk, reply=OK)  # 「いいえ」でも、見落としを知らせる
    assert "本人の答え" in answer(desk, yes=[topic], reply=OK, code=1)
    desk[0].decide("ans", "問い合わせ", case_of(desk).stem)
    answer(desk, yes=[topic], reply=OK, owner_record="ans")


@pytest.mark.parametrize("reply, kinds, message", [
    (OK + "返金いたしました。", {"返金": ("済んだこと", "")}, "実行した後に確かめた"), (OK + "明日には修正します。", {"明日": ("これからすること", "")}, "必ずできる"), (OK + "10人まで使えます。", {"10人": ("商品の事実", "10人まで使える")}, "そのまま写して"),
    (OK + "検品で確かめました。", {}, "見せない言葉"), (OK + "SQLSTATEが出ました。", {}, "見せない言葉"), (OK.replace("表示の不具合", "通信の問題"), {}, "への答えの文"), (OK + "よろしくお願いします。", {"よろしく": ("ひみつ", "")}, "から選んでください"),
])
def test_support_reply_rejects(desk, reply, kinds, message):
    take(desk, "一覧が空です。")
    assert message in answer(desk, reply=reply, kinds=kinds, code=1)


def test_support_wrong_kind_is_shown(desk):
    take(desk, "一覧が空です。")
    for text in ("お支払い分はお返し済みです。", "すぐにお戻しします。", "お名前は消し終えました。"):
        assert f"・★「{text}" in answer(desk, reply=OK + text), text


def test_support_reply_ok_and_log(desk):
    box, d = desk
    take(desk, "一覧が空です。山田です。", "山田")
    answer(desk, reply=OK + "直ったら、このメールでお知らせします。", kinds={"直ったら": ("これからすること", "作業の記録の next に書いた")})
    out = answer(desk, reply=OK)
    assert "　　一覧が空です。［名前］です。" in out and "・安全：いいえ（理由：w）" in out and "・「データは消えていません。」：確かめた事実←記録を見た" in out
    assert "商品の事実にない数字" in answer(desk, reply=OK + "10人まで使えます。", kinds={"10人": ("商品の事実", "5人まで使える")}, code=1)
    assert "問い合わせに書かれた人の名前" in answer(desk, reply=OK + "山田様、返金しました。", kinds={"返金": ("済んだこと", "決済の画面")})
    assert "cause" in answer(desk, reply=OK, cause="", code=1)
    f = case_of(desk)
    answer(desk, reply=OK)
    for _ in range(2):
        box.run(H, "log", "--business", "b", "--case", f)
    assert "一覧が空です" not in (box.root / "business/b/support/log.json").read_text()
    assert "3件以上" in box.run(H, "known", "--business", "b", "--case", f)
    for q in ("taro@example.com に返してほしい", "山田さんの一覧が空"):
        answer(desk, reply=OK, asked=[{"q": q, "a": "表示の不具合です"}])
        assert "個人が分からない書き方" in box.run(H, "log", "--business", "b", "--case", f, code=2)
    assert "同じ文の問い合わせ" in box.run(H, "intake", "--in", d / "m.txt", "--out", d / "w", "--names", "山田", code=2)
    f.unlink()
    take(desk, "一覧が空です。山田です。", "山田")
    assert case_of(desk) == f  # 作業フォルダが失われても、同じ文なら同じ番号になる


def test_support_receipt_only_after_decision(box):
    box.run(H, "new-scope", "--business", "b")
    f = "business/b/support/scope.json"
    box.put(f, box.get(f) | {"owner_record": "s", "channel": "メールで受けて返信する"})
    box.decide("s", "問い合わせの範囲", f, answered=False)
    box.run(H, "scope", "--business", "b")
    assert "お問い合わせを受け取りました" not in box.run(H, "receipt", "--business", "b", code=1)
    box.decide("s", "問い合わせの範囲", f)
    assert "お問い合わせを受け取りました" in box.run(H, "receipt", "--business", "b")
    box.put(f, box.get(f) | {"receipt": "受け取りました。3日以内に直します。"})
    assert "期限や約束" in box.run(H, "scope", "--business", "b", code=1)
