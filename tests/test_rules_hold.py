"""決めた基準と答えを後から動かせないこと、赤字と中身の誤りを見逃さないこと、同時に動かしても記録が消えないこと。"""
import json
import os
import re
import subprocess
import sys

import ops
import pytest
from conftest import SKILLS, TODAY, commit, git, load, split
# ruff: noqa: F401, F811
# 下の import には、名前だけで使う準備の部品が入っている
from test_business import LETTER, ME, MONEY, PLAN, STUDY, V, I as IDEAS, events, ideas, letter, make, signups
from test_edges import FI, IM, IN, LE, PE, PO, RE, SA, SU, W
from test_manage import HEAD, books, improve, legal, month, result, usage
from test_market import OK, SIGN, TEXT, WHAT, answer, case_of, check, desk, lead, leads, post, sales, scope, take
from test_product import F, Site, look, plan, ready, site
from test_work import ASK, ceo, checked, inspect, land, merge, start, to


# ---- 保存と同時の実行 ----

def test_save_keeps_the_old_file_when_it_fails(tmp_path):
    f = tmp_path / "a.json"
    f.write_text("前の中身")
    with pytest.raises(ops.OpsError, match="保存できない文字"):
        ops.save(f, "途中で切れた\ud83d")
    assert f.read_text() == "前の中身" and [x.name for x in tmp_path.iterdir()] == ["a.json"]


def test_running_side_by_side_loses_nothing(sales):
    """断られた会社の一覧から1社でも消えると、また連絡してしまう。"""
    env = os.environ | {"AI_COMPANY_KIT_ROOT": str(sales.root), "AI_COMPANY_KIT_TODAY": TODAY}
    go = [subprocess.Popen([sys.executable, str(SKILLS / SA), "refused", "--business", "b", "--company", f"店{i}", "--url", f"https://s{i}.jp/", "--text", "不要と返信があった"], env=env, stdout=subprocess.DEVNULL) for i in range(8)]
    assert [p.wait() for p in go] == [0] * 8
    assert {x["company"] for x in sales.get("business/refused.json")} == {f"店{i}" for i in range(8)}


def test_numbers_with_units():
    assert ops.numbers("月1万2,000円と1.5万人") == {"12000", "15000"} and ops.numbers("3人で980円", "円") == {"980"} and ops.numbers("No.1") == {"1"}


@pytest.mark.parametrize("key", ["cfut_" + "a1" * 12, "xapp-1-" + "A1" * 12, "shpat_" + "a1" * 12, "figd_" + "a1" * 12, "ntn_" + "a1" * 12])
def test_keys_of_more_services_are_found(key):
    assert ops.find_secrets(f"x {key} y")


@pytest.mark.parametrize("text", ["HASH_KEY=" + "a1" * 12, "Authorization: Basic " + "YTpiMTIz" * 3, "auth_key: '" + "a1b2" * 6 + "'"])
def test_keys_without_a_fixed_shape_are_shown(text):
    assert ops.guess_secrets(text)


def test_hide_covers_password_and_accounts():
    text, found = ops.hide("パスワードは hunter2x です。口座番号は 1234567 です。マイナンバーは 123456789012 です。")
    assert {"パスワード", "口座番号", "マイナンバー"} <= set(found) and "hunter2x" not in text and "1234567" not in text


# ---- 需要の確認：基準を動かせない ----

@pytest.mark.parametrize("change, message", [
    (lambda d: d["hypotheses"][0].update(stop_rate=0.009), "5分の1から半分（1%〜2.5%）"), (lambda d: d["hypotheses"][0].update(stop_rate=0.026), "5分の1から半分"), (lambda d: d["hypotheses"][0].update(go_rate=0.08), "必要な人数は減りますが"),
    (lambda d: d["hypotheses"][0].update(days=6), "7日以上にするか"), (lambda d: d["first_sale"].update(collect_days=0), "1以上に"), (lambda d: d["first_sale"].update(invite=290), "invite は29です"),
    (lambda d: d.update(price="年11,760円（月あたり980円）"), "per に"), (lambda d: d["money"].update(per=7), "続く月数"), (lambda d: d.pop("name"), "計画 の name"),
])
def test_plan_cannot_bend_the_line(box, change, message):
    d = make(box, answered=False)
    change(d)
    box.put(PLAN, d)
    assert message in box.run(V, "check", "--business", "m", code=1)


def test_plan_needs_enough_days_to_collect_signups(box):
    d = make(box, answered=False)
    d["money"].update(reach=300), d["first_sale"].update(collect_days=1)
    box.put(PLAN, d)
    assert "人の登録が集まりません" in box.run(V, "check", "--business", "m", code=1)


def test_invites_never_fewer_than_14():
    v = load(V)
    assert [v.invites(b) for b in (0.05, 0.1, 0.2, 0.5, 1)] == [59, 29, 14, 14, 14] and 0.17 < v.wrong_go(0.1, 29) < 0.18


def test_yearly_price_is_counted_by_the_month(box):
    one = lambda *x: re.search(r"1人から1か月に残る金額 \| ([\d.,]+)円", box.run(V, "rate", *x, "--fee", "0", "--cost", "0", "--keep", "12", "--reach", "1000", "--buy", "0.1", "--profit", "10000")).group(1)  # noqa: E731
    assert one("--price", "12000", "--per", "12") == one("--price", "1000") == "1,000.00"


def test_verdict_is_fixed_once(box):
    make(box)
    box.run(V, *events(box, 226, 12))
    box.run(V, "judge", "--business", "m")
    assert box.get("business/m/verdict.json")
    assert "もう判定しています" in box.run(V, *events(box, 1000, 0), code=2)
    d = box.root / "business/m"
    for n in ("started", "tally", "verdict"):
        (d / f"{n}.json").rename(d / f"{n}-1.json")
    box.run(V, "start", "--business", "m", "--date", "2026-12-20", "--url", "https://a.jp/")
    box.run(V, *events(box, 226, 1, day=21))  # 1回だけのやり直しは、名前を変えて残せば始められる


def test_tally_is_compared_with_people(box):
    make(box)
    args = events(box, 100, 5)
    box.run(V, *args, "--signups", signups(box, 5))
    assert "一覧にない端末が1台" in box.run(V, *args, "--signups", signups(box, 4))


def test_shortfall_is_never_recommended(box):
    """置いた割合以上が払っても、登録率が低くて利益が目標に届かなければ、勧めない。"""
    v, d = load(V), make(box)
    result, why = v.sold(d, 0.03, 29, 3, "2027-02-01", "2027-01-14", "2027-03-12")
    assert result == "あなたが決める" and why.startswith("この割合のままでは、利益が目標に月")
    assert v.sold(d, 0.06, 29, 3, "2027-02-01", "2027-01-14", "2027-03-12")[0] == "作ることを勧める"


def test_letters_stop_at_the_planned_number(box, monkeypatch):
    make(box), box.product("m", stage="手作業で提供中"), box.run(V, *events(box, 226, 12))
    letter(box, code=None)
    box.decide("sell", "需要の確認の後", "business/m/invite.txt")
    for k in ("OWNER_NAME", "OWNER_ADDRESS", "OWNER_EMAIL"):
        monkeypatch.setenv(k, "見本" if k != "OWNER_EMAIL" else "me@kakei.jp")
    head = "email,choice,time,stopped_at,invited_at,stop_key,visitor\n"
    rows = [f"'+u{i:02}@b.co,signup,2026-12-{16 + i % 10}T00:00:00Z,,,k{i},u{i}" for i in range(40)]
    send = lambda text, code=0: letter(box, args=("--signups", box.put("dist/m/s.csv", head + text), "--internal", "me", "--stop-url", "https://a.jp/stop"), code=code)  # noqa: E731
    assert "29人" in send("\n".join(rows) + "\n")
    first = box.get("dist/m/invite.json")
    assert len(first) == 29 and first[0]["to"] == "+u00@b.co" and all(x["to"].startswith("+u") for x in first)
    done = [r.replace(",,,", ",,2026-12-30T00:00:00Z,", 1) for r in rows[:29]]
    assert "29人に案内し終えています" in send("\n".join([*done, *rows[29:]]) + "\n", 2)


def test_dates_of_payment_are_read_or_refused(box):
    make(box)
    box.run(V, *events(box, 226, 12))
    assert "paid_at は" in box.run(V, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29), "--paid", box.put("dist/m/p.csv", "email,paid_at,refunded_at\na0@b.co,きのう,\n"), today="2027-01-14", code=2)


# ---- 案：お金の入れ方と、外す理由 ----

def test_ideas_yearly_and_repeating_work(box):
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][1].update(price=12000, per=12, months=12)
    box.put("business/ideas/i.json", d)
    box.run(IDEAS, "report", "--id", "i")
    assert "（1か月分）" in (md := (box.root / "business/ideas/i.md").read_text()) and "（1回分）" in md
    d["ideas"][1]["months"] = 6
    box.put("business/ideas/i.json", d)
    assert "1回の支払いの月数（per）より短く" in box.run(IDEAS, "check", "--id", "i", code=1)


def test_ideas_cannot_drop_a_problem_people_pay_for(box):
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][5]["answers"]["paying"]["answer"] = "いいえ"
    box.put("business/ideas/i.json", d)
    out = box.run(IDEAS, "check", "--id", "i", code=1)
    assert "お金を払っている人がいます" in out and "今ある方法（rivals）" in out


# ---- お金 ----

def test_finance_fee_follows_the_cancelled_sale(box):
    """年払いの契約が終わったら、手数料の残りの月の分も、返金した月にまとめる。"""
    rows = ["1,2026-12-01,売上,12000,12,,S", "2,2026-12-01,手数料,1200,12,1,S", "3,2026-12-20,返金,12000,0,1,S"]
    out = month(box, rows, 売上=(12000, 1), 手数料=(1200, 1), 返金=(12000, 1))
    assert "| 月割りで残る金額 | -1,200円 |" in out


def test_finance_broken_row_in_another_month(box):
    good = "2026-11-30,売上,12000,12,,S\n"
    for row in ("9,2026-11-31,売上,12000,12,,S\n", "9,2026-11-30,売上,だいたい,12,,S\n", "9,2026-11-30,うりあげ,12000,12,,S\n", "9,2026-11-30,売上,12000,年,,S\n"):
        box.put("business/b/finance/2026-11.csv", HEAD + row)
        assert "2026-11.csv の2行目" in month(box, ["1,2026-12-01,売上,980,1,,S"], 1, 売上=(980, 1))
    box.put("business/b/finance/2026-11.csv", HEAD + "9," + good)
    assert "月割りでは1,980円" in month(box, ["1,2026-12-01,売上,980,1,,S"], 売上=(980, 1))


def test_finance_closed_month_is_whole(box):
    args = dict(control={"until": "2026-12-20"}, 売上=(980, 1))
    assert "月末（2026-12-31）まで" in month(box, ["1,2026-12-01,売上,980,1,,S"], 1, **args)
    box.product(stage="終了")
    month(box, ["1,2026-12-01,売上,980,1,,S"], **args)  # 事業を終えた月だけは、途中の日でよい


def test_daily_limit_sees_growth():
    from datetime import date
    f = load(FI).forecast
    day = lambda n, v: (f"2026-12-{n}", v)  # noqa: E731
    got = f(usage([day(11, 1), day(18, 2), day(25, 6)], reset="毎日"), date(2026, 12, 25))
    assert got[0] == "注意" and "2027-01-01" in got[1] + got[0] or "2026-12-3" in got[1], got
    assert f(usage([day(11, 3), day(18, 3), day(25, 3)], reset="毎日"), date(2026, 12, 25))[0] == "余裕あり"


# ---- 改善：利益は集計から、目標は前に決めたものから ----

GAIN = {"name": "利益", "profit": True, "target": 30000, "stop_below": 5000, "source": "お金の集計"}


def test_profit_goal_uses_the_books(box):
    assert "actual を書かないで" in improve(box, 1, goals=[GAIN | {"actual": 99999}])
    assert "actual に、今の数字" in improve(box, 1, goals=[{k: v for k, v in result()["goals"][0].items() if k != "actual"}])
    due = {"goals": [GAIN], "decide_by": "2026-12-25"}
    assert "判定案：やめる" in improve(box, profit=[{"month": "2026-11", "amount": 4000, "days": 30}], **due)
    assert "判定案：続ける" in improve(box, profit=[{"month": "2026-11", "amount": 30000, "days": 30}], **due)
    out = improve(box, profit=[{"month": "2026-11", "amount": -9000, "days": 30}], released="2026-11-16", **due)  # 月の途中に公開した月は、1か月分ではない
    assert "判定案：変える" in out
    assert "公開していた15日分" in (box.root / "business/b/results/2026-12-25.md").read_text() + out


def test_goals_file_is_checked(box):
    f = "business/b/goals/2026-12-25.json"
    box.run(IM, "new-goals", "--business", "b", "--date", "2026-12-25")
    run = lambda code=0: box.run(IM, "check-goals", "--business", "b", "--date", "2026-12-25", code=code)  # noqa: E731
    assert "要修正" in run(1)
    good = {"business": "b", "date": "2026-12-25", "owner_record": "g", "goals": [GAIN], "decide_by": "2027-03-31", "why": "w"}
    box.put(f, good), box.decide("g", "続けるか", f, answered=False)
    assert "待っています" in run()
    for kw, message in (({"goals": [GAIN | {"stop_below": 30000}]}, "目標より小さく"), ({"decide_by": "2026-12-25"}, "より後にして"), ({"date": "2026-12-24"}, "business と date を")):
        box.put(f, good | kw)
        assert message in run(1)
    assert [x[1][-5:] for x in load(IN).plan([f], records=False)] == [["check-goals", "--business", "b", "--date", "2026-12-25"]]


# ---- 公開 ----

def test_release_shows_profit_expected_on_the_day(ready):
    m = {"profit": 30000, "price": 980, "fee": 0.036, "cost": 30, "keep": 6}
    ready.put("business/b/validation.json", {"money": m})
    def see(code=0, **kw):
        ready.put(F, plan(goals=[GAIN], **kw)), ready.decide("go", "公開", F)
        return ready.run(RE, "check", "--business", "b", code=code)
    assert "1か月分そろう月がありません" in see(1, decide_by="2027-01-10")
    assert "約15,000円で、目標（30,000円）に届くのは公開から約6か月後" in see(decide_by="2027-04-01")
    assert "計画どおりに進んでも、やめる数字（5,000円）を下回ります" in see(1, decide_by="2027-02-01")
    assert "届くのは公開から" not in see(decide_by="2027-07-01")


def test_smoke_finds_owner_and_suspicious_values(box, site, monkeypatch):
    monkeypatch.setitem(Site.pages, "/me", (200, "<p>ようこそ 見本 太郎</p>"))
    monkeypatch.setitem(Site.pages, "/api", (200, json.dumps({"note": "ようこそ", "adminToken": "x"}, ensure_ascii=False)))
    monkeypatch.setitem(Site.pages, "/inner", (200, "<p>ようこそ</p><script>const a = 'taro@example.com'</script>"))
    monkeypatch.setitem(Site.pages, "/place", (200, "<p>ようこそ 東京都千代田区丸の内1-1-1</p>"))
    run = lambda *c, code=0: (box.put(F, plan(*c, test=site)), box.run(RE, "smoke", "--business", "b", "--env", "試験用", "--wait", "0", code=code))[1]  # noqa: E731
    monkeypatch.setenv("OWNER_NAME", "見本太郎")
    assert "本人の氏名が、法律の表示と問い合わせのほかのページ" in run(look("/me"), code=1)
    run(look("/me", "法律で必要な表示"))
    assert "「adminToken」という項目" in run(look("/api")) and "プログラムの中のメールアドレス" in run(look("/inner")) and "住所があります" in run(look("/place"))


# ---- 法律 ----

def test_omitted_items_do_not_appear_on_other_pages(box):
    legal(box, "sells_online", "to_consumers", "collects_personal")
    page = lambda code=0: box.run(LE, "page", "--business", "b", "--kind", "privacy", "--check", code=code)  # noqa: E731
    f, t = "business/b/privacy.json", "business/b/tokusho.json"
    d = box.get(f)
    key = next(k for k in d if k not in ("updated", "omit", "proof", "contact", "email"))
    box.put(f, d | {key: "販売者は {{住所}} にあります"}), box.put(t, box.get(t) | {"omit": ["address", "phone"]})
    assert "省いた住所が、このページに出ます" in page(1)
    box.put(t, box.get(t) | {"omit": [], "address": "{{住所}}", "phone": "{{電話番号}}"})
    page()


def test_owner_values_are_safe_in_html(monkeypatch):
    import html
    monkeypatch.setenv("OWNER_NAME", "A&B<店>")
    assert ops.fill_owner("{{氏名}}", html.escape) == "A&amp;B&lt;店&gt;" and ops.fill_owner("{{氏名}}") == "A&B<店>"


# ---- 問い合わせ ----

def test_support_needs_scope_and_has_emergency_words(desk):
    box, _ = desk
    assert "119番" in box.run(SU, "receipt", "--business", "b", "--emergency") and "119番" not in box.run(SU, "receipt", "--business", "b")
    f = "business/b/support/scope.json"
    box.put(f, box.get(f) | {"emergency": "すぐに離れてください。3日以内に返金します。"})
    assert "期限や約束を書かないで" in box.run(SU, "scope", "--business", "b", code=1)
    (box.root / f).unlink()
    take(desk, "一覧が空です。")
    assert "ファイルがありません" in answer(desk, reply=OK, code=2)


def test_support_points_out_possible_names(desk):
    assert "名前かもしれない言葉が残っています" in take(desk, "山田さんの予約が見えません。")
    assert "名前かもしれない" not in take(desk, "予約が見えません。")


# ---- 記録、権限、PR ----

def test_answer_needs_the_file_that_was_shown(merge):
    b, *_ = merge
    b.put(ASK["target"], {"price": "月980円"})
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), land(b, "claude/a-b-2")
    say = lambda code=0: b.run(W, "answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--choice", "進める", "--text", "いいよ", code=code)  # noqa: E731
    b.put(ASK["target"], {"price": "月9,800円"})
    assert "本人に質問を送った後に" in say(2)
    b.put(ASK["target"], {"price": "月980円"})
    say()


def test_new_stops_when_the_work_is_on_github(gitbox):
    b = gitbox
    start(b), git(b.root, "push", "-q", "origin", "claude/a-b"), git(b.root, "checkout", "-q", "main"), git(b.root, "checkout", "-q", "-b", "claude/a-b-x")
    o = b.put("../o.json", {"text": "t\n完了の条件\n1. c", "conditions": ["c"]})
    assert "続きが、リモートの claude/a-b" in b.run(W, "new", "--id", "a-b", "--group", "g", "--title", "t", "--by", "b", "--order", o, code=2)


@pytest.mark.parametrize("text, message", [("カードは 4242 4242 4242 4242 です", "カード番号"), ("パスワードは hunter2x です", "鍵かパスワード"), ("a@example.org に送って", "メールアドレス")])
def test_owner_words_keep_no_private_values(gitbox, text, message):
    start(gitbox)
    assert message in gitbox.run(W, "feedback", "--id", "a-b", "--text", text, code=2)


def test_merge_leaves_other_records_alone(merge):
    b, _, run, done = merge
    b.put("records/z.json", {"id": "z"}), commit(b), land(b, "claude/a-b-2")
    b.put("records/z.json", {"id": "z", "sum": "変えた"})
    start(b), checked(b), ceo(b), to(b, "決定")
    with pytest.raises(Exception, match="ほかの作業の記録が変わっています：records/z.json"):
        run()
    assert not done


@pytest.mark.parametrize("kw, message", [
    ({"get": []}, "get に"), ({"to": "*"}, "1つだけ"), ({"to": "https://evil.jp/ api.a.jp"}, "1つだけ"), ({"to": "api.a.jp\nAllowed websites: *"}, "1つだけ"), ({"header": "X Key よけい"}, "header は"),
])
def test_permission_key_is_narrow(gitbox, kw, message):
    b = gitbox
    start(b)
    item = {"kind": "鍵", "name": "K", "use": "u", "mode": "読むだけ", "if_not": "i", "until": "u", "cost": "なし", "to": "api.a.jp", "get": ["https://a.jp/keys を開きます", "「Create key」を押します"]}
    ask = lambda x, code=0: b.run(PE, "--input", b.put("../r.json", {"record": "a-b", "work": "w", "thread": "t", "why_now": "w", "items": [x], "steps": []}), code=code)  # noqa: E731
    assert message in ask({k: v for k, v in (item | kw).items() if v != []}, 1)
    out = ask(item)
    assert out.index("「Create key」を押します") < out.index("Allowed websites: api.a.jp")  # 鍵を手に入れてから、入れる


# ---- 検品 ----

def test_inspection_reads_every_commit_and_odd_names(gitbox):
    b = gitbox
    key = "sk_live_" + "a1" * 12
    b.put("a.md", key), commit(b), b.put("a.md", "消した"), commit(b, f"鍵は {'ghp_' + 'a1' * 18}")
    b.put('b"c.md', key)
    out = b.run(IN, "run", "--base", "origin/main", code=1)
    assert "Stripeの鍵" in out and "GitHubのトークン" in out and 'b"c.md' in out and "途中のcommit" in out


def test_inspection_runs_tests_side_by_side(box):
    box.env = {"AI_COMPANY_KIT_CODE": str(box.root)}  # テストは、指示書とプログラムのある場所のものを動かす
    box.put("tests/test_a.py", "def test_a():\n    assert True\n")
    assert "test_a.py 1 passed" in box.run(IN, "tests")
    box.put("tests/test_b.py", "def test_b():\n    assert False\n")
    out = box.run(IN, "tests", code=1)
    assert "### test_b.py" in out and "### test_a.py" not in out


def test_inspection_names_changed_records(gitbox):
    b = gitbox
    b.put("records/zz.json", {"id": "zz"})
    assert "変わった記録：records/zz.json" in b.run(IN, "run", "--base", "origin/main", code=None)
