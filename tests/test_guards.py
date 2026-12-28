"""検査を1か所だけ壊しても気づけるように、合格と不合格の境目と、条件の片側だけを満たす場合を動かす。

検査の行が動いただけでは、数字や条件が変わっても気づけない。境目の1つ手前と、ちょうどの両方を試す。
"""
import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import ops
import pytest
from conftest import SKILLS, TEMPLATE, TODAY, commit, git, load, split
# ruff: noqa: F401, F811
# 下の import には、名前だけで使う準備の部品が入っている
from test_business import INFO, GOOD, LETTER, MONEY, PLAN, STUDY, events, ideas, letter, make, page, research, signups
from test_edges import AU, BA, BODY, DE, FI, ID, IM, IN, LE, PA, PE, PO, PR, RE, RS, RU, SA, SU, VA, VE, W, approve, finish, hub, shop
from test_manage import FACT, HEAD, ROWS, T, books, change, improve, legal, month, result, row, usage
from test_market import OK, SIGN, TEXT, WHAT, answer, answer_to, case_of, check, desk, lead, leads, post, sales, scope, take
from test_product import DESIGN, F, REQ, common, docs, get, look, op, plan, ready, repo, site  # noqa: F401
from test_work import ASK, ceo, checked, inspect, land, merge, no_inspection, start, to  # noqa: F401


def day(n: int) -> str:
    """今日（試験の日）から n 日後。"""
    return (date.fromisoformat(TODAY) + timedelta(n)).isoformat()


# ---- 法律 ----

def one_duty(box, code=None, law="consumer-contract", duty="clear", **kw):
    """必要な対応を全て書いた記録の、1つだけを変えて調べる。"""
    d = legal(box, "sells_online", "to_consumers")
    next(x for x in d["done"] if (x["law"], x["duty"]) == (law, duty)).update(kw)
    box.put("business/b/legal.json", d)
    return box.run(LE, "check", "--business", "b", code=code)


@pytest.mark.parametrize("kw, message", [
    ({"checked": day(-91)}, "90日を過ぎて"), ({"checked": day(1)}, "未来です"), ({"detail": "あ" * 14}, "短すぎて"), ({"where": "画面1"}, "短すぎて"), ({"source": "https://www.caa.go.jp/"}, "サイトの入口"),
    ({"result": "当てはまらない", "why": "あ" * 14}, "why に書いてください"), ({"result": "機能を外した", "why": "あ" * 14}, "why に書いてください"), ({"result": "機能を外した"}, "why に書いてください"),
])
def test_legal_limits_stop(box, kw, message):
    assert message in one_duty(box, 1, **kw)


@pytest.mark.parametrize("kw", [{"checked": day(-90)}, {"checked": day(0)}, {"detail": "あ" * 15, "where": "画面12"}])
def test_legal_limits_pass(box, kw):
    one_duty(box, 0, **kw)


def test_legal_what_reviewer_must_see(box):
    assert "資料と合うかを見てください：資料の対象に、この商品が" in one_duty(box, 0, result="当てはまらない", why="資料の対象に、この商品が入っていないため")
    assert "一覧の資料（caa.go.jp）と違うサイト" in one_duty(box, 0, source="https://www.mhlw.go.jp/a")
    assert "違うサイト" not in one_duty(box, 0) and "国の資料ではありません" not in one_duty(box, 0)
    d = legal(box, "sells_online", "to_consumers")
    box.put("business/b/legal.json", d | {"done": [*d["done"], d["done"][0] | {"law": "zz", "detail": "一覧にない対応を、余分に1つ書いたもの"}]})
    assert "list に出る id" in box.run(LE, "check", "--business", "b", code=1)  # 必要な対応が全てあっても、余分なものを見つける
    box.put("business/b/legal.json", d | {"done": [d["done"][0], d["done"][1] | {"detail": d["done"][0]["detail"]}, *d["done"][2:]]})
    assert "同じ文を2件に使って" in box.run(LE, "check", "--business", "b", code=1)


def test_legal_tokusho_page_is_not_needed_only_if_law_does_not_apply(box):
    d = legal(box, "sells_online", "to_consumers")
    (box.root / "business/b/tokusho.json").unlink()
    assert "特定商取引法" in box.run(LE, "check", "--business", "b", code=1)
    next(x for x in d["done"] if (x["law"], x["duty"]) == ("tokusho", "display")).update(result="当てはまらない", why="仕事で使う会社だけに売る契約のため")
    box.put("business/b/legal.json", d)
    box.run(LE, "check", "--business", "b")
    (box.root / "business/b/terms.json").unlink()
    assert "利用規約" in box.run(LE, "check", "--business", "b", code=1)  # ほかのページは要る


@pytest.mark.parametrize("kind, kw, message", [
    ("terms", {"contact": "電話で受けます"}, "フォームのアドレス"), ("terms", {"service": "電話は 090-1234-5678 です"}, "{{電話番号}}"), ("terms", {"proof": {"price": "3", "cancel": "3.1", "renewal": "3.1"}}, "proof に"), ("tokusho", {"price": "無料（税別）"}, "税込みの金額"),
])
def test_legal_page_stops(box, kind, kw, message):
    legal(box, "sells_online", "to_consumers")
    f = f"business/b/{kind}.json"
    box.put(f, box.get(f) | kw)
    assert message in box.run(LE, "page", "--business", "b", "--kind", kind, "--check", code=1)


def test_legal_list_leaves_out_what_is_done(box):
    d = legal(box, "sells_online", "to_consumers")
    box.put("business/b/legal.json", d | {"done": d["done"][1:]})
    out = box.run(LE, "list", "--business", "b")
    left = json.loads(out[out.index("[\n"):out.index("\n]") + 2])
    assert [(x["law"], x["duty"]) for x in left] == [(d["done"][0]["law"], d["done"][0]["duty"])]
    box.run(LE, "check", "--business", "b", code=1)
    assert not (box.root / "business/b/legal.md").exists()
    legal(box, "sells_online", unknown=["to_consumers"])
    assert "未確認です" in box.run(LE, "list", "--business", "b", code=1)


def test_legal_exact_limits_and_failed_report(box):
    one_duty(box, 0, result="当てはまらない", why="あ" * 15)
    one_duty(box, 0, law="trademark", duty="d1", source="https://www.j-platpat.inpit.go.jp/")  # 検索のサイトは、入口のアドレスしかない
    f = "business/b/terms.json"
    good = box.get(f)
    box.put(f, good | {"price": "お手ごろな値段（税別）", "proof": {k: "31" for k in good["proof"]}})
    box.run(LE, "check", "--business", "b")  # 金額の書き方を調べるのは、特定商取引法の表示だけ
    box.put("business/b/tokusho.json", box.get("business/b/tokusho.json") | {"defect": "当社は一切の責任を負いません"})
    assert "条項の全体が無効" not in box.run(LE, "check", "--business", "b")
    box.put(f, good | {"service": ""})
    box.run(LE, "report", "--business", "b", code=1)
    assert not (box.root / "business/b/legal.md").exists()  # 検査に通らない報告書を、本人に見せない
    (box.root / f).unlink()
    assert "- service：" in box.run(LE, "page", "--business", "b", "--kind", "terms", "--check", code=2) or not (box.root / f).exists()
    out = box.run(LE, "page", "--business", "b", "--kind", "terms", code=2)
    made = box.get(f)
    assert "- service：" in out and "renewal" not in made and set(made["proof"]) == {"price", "cancel"}


# ---- お金 ----

def sale(**kw):
    return "{id},{date},{type},{amount},{months},{ref},{source}".format(**{"id": 1, "date": "2026-12-20", "type": "売上", "amount": 980, "months": 1, "ref": "", "source": "S"} | kw)


def test_finance_limits(box):
    one = {"売上": (980, 1)}
    month(box, [sale(months=60, date="2026-12-31")], **one)  # 数えた期間の最後の日の取引は入る
    month(box, [sale(amount=0)], 売上=(0, 1))
    month(box, [sale(source="窓口 03-1234-5678")], **one)
    month(box, [sale(), sale(id=2, type="返金", months=1, ref=1, amount=980)], 売上=(980, 1), 返金=(980, 1))  # 買った日の全額の返金
    assert "残りの月数（1）より多く" in month(box, [sale(), sale(id=2, type="返金", months=60, ref=1, amount=980)], 1, 売上=(980, 1), 返金=(980, 1))
    assert "番号がないか" in month(box, [sale(id="")], 1, **one)
    assert "今日までの日" in month(box, [sale()], 1, control={"until": "2027-01-06"}, **one)
    assert "より前の日付" in month(box, [sale(), sale(id=2, date="2026-12-19", type="返金", months=1, ref=1)], 1, 売上=(980, 1), 返金=(980, 1))
    month(box, [sale()], 1, action="report", 売上=(981, 1))
    assert not (box.root / "business/b/finance/2026-12.md").exists()
    box.run(FI, "new", "--business", "c", "--month", "2026-12")
    assert (box.root / "business/c/finance/2026-12.csv").read_text() == HEAD


def test_finance_today_is_in_the_period(box):
    month(box, [sale()], 売上=(980, 1), control={"until": "2027-01-05", "month": "2026-12"}, code=1)
    box.put("business/b/finance/2027-01.csv", HEAD + sale(date="2027-01-05") + "\n")
    box.put("business/b/finance/2027-01.json", box.get("business/b/finance/2026-12.json") | {"month": "2027-01", "until": "2027-01-05"})
    box.run(FI, "month", "--business", "b", "--month", "2027-01", today="2027-01-05")
    box.run(FI, "month", "--business", "b", "--month", "2027-01", today="2027-01-04", code=1)


@pytest.mark.parametrize("ad, control, want", [
    (980, {"new_payers": 0}, "| 集客費を取り戻すまで | 計算できない |"), (0, {}, "| 集客費を取り戻すまで | 集客費を使っていない |"), (0, {"payers": 0, "new_payers": 0}, "| 1人が1か月に残す金額（集客費を引く前） | 計算できない（払った人が0人） |"),
])
def test_finance_payback_words(box, ad, control, want):
    assert want in month(box, [sale(), sale(id=2, type="集客費", amount=ad)], 売上=(980, 1), 集客費=(ad, 1), control=control)
    if ad:
        assert "取り戻せない" in month(box, [sale(), sale(id=2, type="集客費"), sale(id=3, type="費用")], 売上=(980, 1), 集客費=(980, 1), 費用=(980, 1))
        assert "| 売上 | 980円 |" in month(box, [sale(amount="980.0")], 売上=(980, 1)) and "980.5円" in month(box, [sale(amount="980.5")], 売上=(980.5, 1))


@pytest.mark.parametrize("points, kw, state, detail", [
    ([(day(-7), 1)], {}, "余裕あり", "増え方は分からない"), ([(day(-8), 1)], {}, "記録が古い", ""), ([(day(0), 6.9)], {}, "余裕あり", ""), ([(day(0), 7)], {}, "注意", ""), ([(day(0), 6.9)], {"reset": "毎日"}, "余裕あり", "69.0%"), ([(day(0), 7)], {"reset": "毎日"}, "注意", "70.0%"),
    ([(day(-20), 6.9), (day(0), 7)], {}, "注意", "に届く"), ([(day(-10), 0), (day(0), 2.5)], {}, "注意", day(30)), ([(day(-10), 0), (day(0), 2.43)], {}, "余裕あり", day(31)),
    ([("2026-12-10", 1), ("2026-12-25", 2)], {"reset": "毎月"}, "余裕あり", "月末で25.0%"), ([("2026-11-28", 9), ("2026-12-25", 2)], {"reset": "毎月"}, "余裕あり", "月末で25.0%"),  # 月の初めの0から数え、前の月は使わない
    ([("2026-12-01", 8), ("2026-12-10", 1), ("2026-12-17", 3), ("2026-12-25", 4)], {}, "注意", "2027-01-24"),  # 減らした日からの増え方を見る
    ([(day(-20), 0), (day(-8), 0.9), (day(-7), 1), (day(-6), 1.1), (day(0), 5)], {}, "注意", day(8)), ([("2025-12-24", 1), (day(0), 2)], {"reset": "毎月"}, "余裕あり", ""),
])
def test_free_tier_limits(points, kw, state, detail):
    got = load(FI).forecast(usage(points, **kw), date.fromisoformat(TODAY))
    assert got[0] == state and detail in got[1], got


def test_free_tier_warning_names_the_alternative(box):
    box.put("business/b/finance/usage.json", [usage([(day(0), 7)])])
    assert "確認　R2（GB）：注意。代わりの方法：a" in box.run(FI, "free-tier", "--business", "b")
    box.put("business/b/finance/usage.json", [usage([(day(0), 1)], reset="毎日")])
    out = box.run(FI, "free-tier", "--business", "b")
    assert "確認　" not in out and "1 / 10（毎日、0に戻る）" in out
    for p in ([(day(-8), 1)], [(day(1), 1)]):
        box.put("business/b/finance/usage.json", [usage(p)])
        assert "要修正　R2（GB）" in box.run(FI, "free-tier", "--business", "b", code=1)


# ---- 公開 ----

def pre(ready, code=0, **kw):
    """本人が、この中身のとおりに答えた後の検査。答えた後に変えると、どの場合も「中身が変わっています」で止まり、ほかの検査が壊れても気づけない。"""
    ready.put(F, plan(**kw)), ready.decide("go", "公開", F)
    return ready.run(RE, "preflight", "--business", "b", code=code)


BACK, CLOSE = plan()["rollback"], plan()["close"]
KEEP = {"data_change": "データの形が変わる", "backup": {"how": "h", "restored": day(-30), "result": "r"}}


@pytest.mark.parametrize("kw, message", [
    ({"env": {"試験用": "https://a.jp/", "本番": "https://a.jp"}}, "試験用と本番が同じ"), ({"goals": [plan()["goals"][0] | {"stop_below": 10}]}, "目標より小さく"), ({"decide_by": day(0)}, "公開より後"), ({"checks": [look(contains="あいう"), look("/pay", "支払い"), look("/stop", "解約")]}, "短すぎます"),
    ({"checks": [look("/x/${id}"), look("/pay", "支払い"), look("/stop", "解約")]}, "save していません"), ({"price": "月480円"}, "本人が答えた値段で公開する"), ({"rollback": BACK | {"checks": [look(name="戻", method="POST"), look(name="準備中")]}}, "内容を変えない GET だけ"),
    ({"checks": [{k: v for k, v in look().items() if k != "contains"}, look("/pay", "支払い"), look("/stop", "解約")]}, "省けるのは"), ({"checks": [look(), look("/pay", "支払い")], "absent": [*plan()["absent"], {"kind": "解約", "why": "w"}]}, "「解約」は省けません"),
    ({"rollback": BACK | {"tested": day(-31)}}, "30日以内"), ({"rollback": BACK | {"tested": day(1)}}, "30日以内"), ({"close": CLOSE | {"tested": day(-31)}}, "準備中のページ"), ({"close": CLOSE | {"tested": day(1)}}, "準備中のページ"), (KEEP | {"backup": KEEP["backup"] | {"restored": day(-31)}}, "データの写し"),
])
def test_release_each_stop_alone(ready, kw, message):
    out = pre(ready, 1, **kw)
    assert any(x.startswith("要修正") and message in x for x in out.splitlines()) and "要修正 1件" in out, out


def test_release_limits_pass(ready):
    pre(ready, rollback=BACK | {"tested": day(-30)}, close=CLOSE | {"tested": day(-30)}, decide_by=day(1), **KEEP)
    pre(ready, rollback=BACK | {"tested": day(0)}, close=CLOSE | {"tested": day(0)}, **KEEP | {"backup": KEEP["backup"] | {"restored": day(0)}})
    make_, clean = look("/a", method="POST"), look("/a", method="DELETE", name="消す", cleanup=True, status=204)
    out = pre(ready, checks=[make_, {k: v for k, v in clean.items() if k != "contains"}, look("/pay", "支払い", method="POST"), look("/stop", "解約", method="POST")])
    assert "/a：この操作で作られるデータ" in out and "消す：この操作で" not in out and "種類を「主な操作」に" not in out
    ready.product(next={"price": "月980円", "checked_how": "h"})
    assert "公開中の値段が変わります" not in pre(ready)
    ready.product(price="月480円", next={"price": "月980円", "checked_how": "h"})
    pre(ready, terms_change="値段か規約が変わる", existing="今のお客さんは、今の値段のまま")
    (ready.root / "business/b/product.json").unlink()
    assert "要修正 1件" in pre(ready, 1)


def test_release_free_product_needs_no_payment_check(ready):
    legal(ready, "sells_online", "to_consumers")
    ready.product(price="無料（0円）", tax="無料"), ready.put("business/b/tokusho.json", ready.get("business/b/tokusho.json") | {"price": "0円"})
    pre(ready, price="0円", checks=[look()], absent=[*plan()["absent"], {"kind": "支払い", "why": "無料"}, {"kind": "解約", "why": "契約がない"}])


# ---- 権限 ----

def test_permission_text_for_owner(gitbox):
    b = gitbox
    start(b)
    item = {"kind": "サイト", "name": "www.a.jp", "use": "u", "mode": "読むだけ", "if_not": "i", "until": "u", "cost": "なし"}
    run = lambda *x, code=0, **kw: b.run(PE, "--input", b.put("../r.json", {"record": "a-b", "work": "調査", "thread": "困りごとの調査", "why_now": "困っている人の数を調べるためです", "items": list(x), "steps": []} | kw), code=code)  # noqa: E731
    key = item | {"kind": "鍵", "name": "K", "to": "api.a.jp", "get": ["https://a.jp/keys を開く"]}
    assert "鍵の値" in run(key | {"use": "API_KEY=" + "a1" * 10}, code=1)  # 決まった形のない鍵も止める
    run(item | {"kind": "定期実行", "name": "毎朝の確認"}, steps=["「Scheduled」を開いて「New」を押す"])
    assert "1. 「Scheduled」を開いて" in run(item | {"kind": "定期実行", "name": "毎週の確認"}, steps=["「Scheduled」を開いて「New」を押す"])
    out = run(item | {"name": "*.go.jp", "why_wide": "役所ごとに名前が違う"})
    assert "を広く指定するのは、役所ごとに名前が違うため" in out and "書いた作業を続けます" in out and "いつでも外せます" in out
    out = run(key, item | {"kind": "環境変数", "name": "E"})
    assert out.count("Edit environment") == 1 and "新しいスレッドで続き" in out and "Allowed domains" not in out  # 頼んでいない種類の操作を出さず、同じ操作を2回書かない
    assert "もう使わないで" in run(item | {"kind": "検索と公開ページを読むこと", "name": "検索"})
    assert [q["target"] for q in b.get("records/a-b.json")["ask"]] == [f"権限の追加{n}" for n in range(1, 6)]
    assert "要修正" in run(item | {"mode": "たぶん"}, code=1)


def test_release_price_against_legal_page(ready):
    ready.put("business/b/tokusho.json", ready.get("business/b/tokusho.json") | {"price": "月1,980円（税込み）"})
    out = pre(ready, 1)
    assert "要修正　値段：商品の事実と、特定商取引法の表示で、金額が違います" in out and "要修正 1件" in out
    legal(ready, "sells_online", "to_consumers", "subscription")
    ready.product(stage="予定", price="月480円", next={"price": "月980円", "checked_how": "h"})
    pre(ready)  # まだ公開していない商品なら、値段を変えても、今のお客さんの扱いは要らない


# ---- 共通の部品 ----

@pytest.mark.parametrize("kind, bad, good", [
    ("int", [-1, True, 1.5, "1", None], [0, 3]), ("date", [20261225, "20261225", "2026-12-32", "2026-12-25 "], [TODAY]), ("text", ["", " ", 3, None], ["あ"]), ("num", [True, float("inf"), "1"], [-1, 0.5]), ("money", [-1, True, float("nan")], [0, 0.5]), ("plus", [0, True], [0.1]), ("rate", [-0.1, 1.1, True], [0, 1]),
])
def test_every_kind_of_value(kind, bad, good):
    for v, want in [*((x, False) for x in bad), *((x, True) for x in good)]:
        pb = ops.Problems()
        assert ops.check({"a": v}, {"a": kind}, "w", pb) is want and bool(pb.errors) is not want, (kind, v)


def test_finish_and_empty_file(tmp_path, capsys):
    pb = ops.Problems()
    pb.listed("w", "見てください", [])
    assert pb.notes == [] and pb.finish("よい") == 0
    pb.error("w", "だめ")
    assert pb.finish("よい") == 1 and capsys.readouterr().out.splitlines()[-1] == "結果：要修正 1件、確認 0件"
    (tmp_path / "a.csv").write_text("")
    with pytest.raises(ops.OpsError, match="列の名前がありません：email"):
        ops.rows(tmp_path / "a.csv", {"email"})


def test_restart_leaves_commits_with_keys_behind(gitbox, monkeypatch):
    """鍵をcommitしてしまったら、今の中身だけを、最新のmainの上の1つのcommitにした新しいブランチにする。鍵が残っている間は作らない。"""
    from test_work import start
    b, m, key = gitbox, load("work-record/scripts/pr.py"), "sk_live_" + "a" * 24
    for x in (m.ops, m.record.ops, ops):
        monkeypatch.setattr(x, "ROOT", b.root)
    monkeypatch.setenv("AI_COMPANY_KIT_ROOT", str(b.root))
    monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    monkeypatch.setattr(sys, "argv", ["pr.py", "restart", "--id", "a-b", "--title", "docs: 記録を作り直す"])
    start(b)
    b.put("business/x/memo.txt", f"鍵 {key}"), commit(b)
    with pytest.raises(Exception, match="まだ鍵か本人の値が残っています"):
        m.main()
    assert git(b.root, "branch", "--show-current") == "claude/a-b" and "a-b-2" not in git(b.root, "branch")
    b.put("business/x/memo.txt", "鍵は環境の設定にあります"), commit(b)
    git(b.root, "checkout", "-q", "main"), b.put("other.txt", "o"), commit(b), git(b.root, "push", "-q", "origin", "main"), git(b.root, "checkout", "-q", "claude/a-b")
    assert m.main() == 0
    assert git(b.root, "branch", "--show-current") == "claude/a-b-2" and git(b.root, "rev-list", "--count", "origin/main..HEAD") == "1"
    assert key not in git(b.root, "log", "-p", "origin/main..HEAD") and "claude/a-b\n" not in git(b.root, "branch") + "\n"
    assert (b.root / "business/x/memo.txt").read_text() == "鍵は環境の設定にあります" and (b.root / "other.txt").exists()
    monkeypatch.setattr(sys, "argv", ["pr.py", "restart", "--id", "a-b", "--title", "x"])
    b.put("n.txt", "n"), commit(b)
    assert m.main() == 0 and git(b.root, "branch", "--show-current") == "claude/a-b-3"


def test_receiver_keys_never_show(box, monkeypatch, capsys):
    """受け取り先の鍵は、入れ直して同じ実行の中だけで使い、画面にもファイルにも出さない。"""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    m, seen = load("validate/scripts/receiver.py"), []

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"])).decode()
            seen.append((self.headers["Authorization"], self.headers["Content-Type"], body))
            self.send_response(200), self.end_headers(), self.wfile.write('{"count": 2}'.encode())

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("NO_PROXY", "127.0.0.1"), monkeypatch.setenv("no_proxy", "127.0.0.1")
    assert m.call("POST", f"http://127.0.0.1:{srv.server_port}/v1/x", bearer="abc", body={"emails": ['a"b@x.jp', "い\\ろ"]}) == (200, '{"count": 2}')
    assert seen == [("Bearer abc", "application/json", json.dumps({"emails": ['a"b@x.jp', "い\\ろ"]}, ensure_ascii=False))]
    srv.shutdown()

    monkeypatch.setattr(m.ops, "ROOT", box.root), monkeypatch.setattr(m.time, "sleep", lambda s: None)
    state = {"names": [], "token": None, "early": 2, "calls": []}

    def call(method, url, *, bearer="", body=None):
        state["calls"].append((method, url))
        if url.startswith(m.API):
            assert url == m.API + "/accounts/" + "a" * 32 + "/workers/scripts/w-1/secrets" and not bearer
            if method == "PUT":
                assert body["type"] == "secret_text" and len(body["text"]) == 64
                state["names"].append(body["name"])
                state["token"] = body["text"] if body["name"] == "ADMIN_TOKEN" else state["token"]
            return 200, json.dumps({"success": True, "result": [{"name": n, "type": "secret_text"} for n in state["names"]]})
        if bearer != state["token"]:
            return 401, "{}"
        if state["early"]:  # 入れた鍵が届くまでは、断られる
            state["early"] -= 1
            return 401, '{"message": "鍵が違います ' + bearer + '"}'
        return (200, "email,choice\na@x.jp,signup\n") if url.endswith("/v1/signups") else (200, '{"count": 2}') if method == "POST" else (200, "<html>")
    monkeypatch.setattr(m, "call", call)

    def go(*args):
        monkeypatch.setattr(sys, "argv", ["receiver.py", *args, "--account", "a" * 32, "--script", "w-1"])
        return m.main()
    assert go("key") == 0 and state["names"] == ["HASH_KEY"]
    with pytest.raises(Exception, match="もう入っています"):
        go("key")
    assert go("fetch", "--url", "https://r.example.workers.dev", "--what", "signups", "--business", "kakei") == 0
    assert (box.root / "dist/kakei/signups.csv").read_text() == "email,choice\na@x.jp,signup\n" and state["early"] == 0
    with pytest.raises(Exception, match="CSVではありません"):
        go("fetch", "--url", "https://r.example.workers.dev", "--what", "events", "--business", "kakei")
    (box.root / "dist/kakei/sent.txt").write_text("a@x.jp\nb@x.jp\n")
    assert go("invited", "--url", "https://r.example.workers.dev", "--emails", str(box.root / "dist/kakei/sent.txt")) == 0
    (box.root / "dist/kakei/sent.txt").write_text("a@x.jp\n")
    with pytest.raises(Exception, match="2人で、送り終えた1人と違います"):
        go("invited", "--url", "https://r.example.workers.dev", "--emails", str(box.root / "dist/kakei/sent.txt"))
    (box.root / "sent.txt").write_text("a@x.jp\n")
    with pytest.raises(Exception, match="dist/ の下"):
        go("invited", "--url", "https://r.example.workers.dev", "--emails", str(box.root / "sent.txt"))
    with pytest.raises(Exception, match="https://"):
        go("fetch", "--url", "http://r.example", "--what", "events", "--business", "kakei")
    state["token"] = "x"  # 鍵が合わないまま断られたとき、返ってきた文に鍵があっても出さない
    monkeypatch.setattr(m, "put", lambda a, name: "s3cret-value")
    state["early"] = 99
    monkeypatch.setattr(m, "call", lambda method, url, *, bearer="", body=None: (403, "だめ s3cret-value"))
    with pytest.raises(Exception) as e:
        go("fetch", "--url", "https://r.example.workers.dev", "--what", "events", "--business", "kakei")
    assert "s3cret-value" not in str(e.value) and "［鍵］" in str(e.value)
    assert len(state["token"]) == 1 and all(len(t) != 64 for t in capsys.readouterr().out.split())


# ---- 3回目の調査の後に加えた決まり ----

def test_retry_keeps_the_first_try_and_runs_once(box):
    """見に来た人が足りないときだけ、1回目の記録を残して、1回だけやり直せる。"""
    make(box)
    box.run(VA, *events(box, 100, 1), today="2027-01-13")
    assert "| H1 | 見に来た人が足りない |" in box.run(VA, "judge", "--business", "m", today="2027-01-13")
    out = box.run(VA, "retry", "--business", "m", today="2027-01-14")
    here = box.root / "business/m"
    assert "2027-01-14" in out and all((here / n).is_file() for n in ("started-1.json", "tally-1.json", "verdict-1.json", "validation-1.md"))
    assert box.get("business/m/started.json") == {"date": "2027-01-14", "url": "https://a.jp/"} and not (here / "verdict.json").exists()
    assert "やり直しは1回だけ" in box.run(VA, "retry", "--business", "m", today="2027-01-14", code=2)
    rows = "".join(f"2027-01-20T10:00:00+09:00,v{i},visit,X,iPhone\n" for i in range(226)) + "".join(f"2027-01-20T11:00:00+09:00,v{i},signup,X,iPhone\n" for i in range(12))
    box.put("e.csv", "time,visitor,event,source,user_agent\n2027-01-15T08:00:00+09:00,me,visit,X,iPhone\n" + rows)
    box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "".join(f"p{i}@b.co,signup,2027-01-20T02:00:00Z,,,k{i},v{i}\n" for i in range(12)))
    box.run(VA, "tally", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", "dist/m/people.csv", today="2027-01-25")
    box.run(VA, "judge", "--business", "m", today="2027-01-25")
    text = (here / "validation.md").read_text()
    assert "需要がある" in text and "見に来た人が足りない" in text and "「店主は登録する」は100人が見て" in text  # 1回目の結果も、2回目の文書に出る。番号ではなく、確かめることの文で出す
    box.run(VA, "check", "--business", "m", today="2027-01-25")


def test_retry_is_refused_after_other_results(box):
    make(box)
    box.run(VA, *events(box, 226, 8))
    assert "やり直せるのは" in box.run(VA, "retry", "--business", "m", code=2)
    assert not (box.root / "business/m/started-1.json").exists()


def test_product_moves_to_handmade_only_after_owner_answers(box, monkeypatch):
    """売ってみてよいと本人が答えるまで、商品の事実は「予定」のまま。答えの後の最初の案内で移る。"""
    make(box), box.run(VA, *events(box, 226, 12))
    box.product("m", stage="予定", next={"stage": "手作業で提供中", "can": ["写真から日付と金額を読み取る"], "checked_how": "手作業で渡した記録 sell"})
    letter(box)
    send = ("--signups", signups(box, 1, sent="", more=["b@b.co,signup,t,,,kb,u1"]), "--internal", "me", "--stop-url", "https://a.jp/stop.html")
    letter(box, args=send, code=2)
    assert box.get("business/m/product.json")["stage"] == "予定"
    box.decide("sell", "需要の確認の後", "business/m/invite.txt")
    for k in ("NAME", "ADDRESS", "EMAIL"):
        monkeypatch.setenv(f"OWNER_{k}", f"値{k}")
    assert "「手作業で提供中」に移しました" in letter(box, args=send)
    now = box.get("business/m/product.json")
    assert now["stage"] == "手作業で提供中" and "next" not in now and now["can"] == ["写真から日付と金額を読み取る"]


def test_keys_command_reads_every_commit_before_push(gitbox):
    """pushの前に、途中のcommitの鍵も見つける。値は出さない。"""
    b, key = gitbox, "sk_live_" + "a" * 24
    assert "鍵も、本人の値も見つかりません" in b.run(IN, "keys")
    b.put("memo.txt", f"鍵 {key}"), commit(b)
    b.put("memo.txt", "消しました"), commit(b)
    out = b.run(IN, "keys", code=1)
    assert "途中のcommit" in out and key not in out
    assert "要修正" in b.run(IN, "keys", "--base", "ないブランチ", code=1)  # mainを調べられない場所では、全てのcommitを調べる


def test_owner_values_are_found_without_being_shown(monkeypatch):
    monkeypatch.setenv("OWNER_NAME", "山田 太郎"), monkeypatch.setenv("OWNER_EMAIL", "me@kakei.jp")
    assert ops.find_owner("運営は山田 太郎です。") == ["氏名"] and ops.find_owner("連絡は ME@kakei.jp まで") == ["メールアドレス"]
    assert ops.find_owner("運営は{{氏名}}です。") == []


def test_orders_and_ceo_words_with_keys_are_not_saved(gitbox):
    """依頼文とCEOの文に鍵があれば、保存の前に止める。保存した後では、前の文として残り続けるため。"""
    b, key = gitbox, "sk_live_" + "a" * 24
    out = b.run(W, "order", "--in", b.put("../o.txt", f"調べてください。鍵は {key}\n\n完了の条件\n1. c1\n"), "--out", b.root.parent / "o.json", code=2)
    assert "保存していません" in out and key not in out and not (b.root.parent / "o.json").exists()
    start(b), checked(b)
    before = (b.root / "records/a-b.json").read_text()
    out = b.run(W, "review", "--id", "a-b", "--who", "CEO", "--result", "承認", "--text", f"鍵は {key} です", code=2)
    assert "保存していません" in out and key not in out and (b.root / "records/a-b.json").read_text() == before


def test_answer_needs_the_question_that_was_sent(gitbox):
    """権限のほかの答えは、mainの記録にある質問と同じ質問にだけ加えられる。送った後に質問を書き換えて、答えを付けられないようにする。"""
    b = gitbox
    start(b, ask=[ASK]), checked(b), ceo(b)
    b.run(W, "status", "--id", "a-b", "--to", "答え待ち"), commit(b)
    args = ("answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--choice", "進める", "--text", "いいよ")
    assert "main" in b.run(W, *args, code=2)  # まだmainにない
    git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    b.run(W, *args)


def test_free_only_when_the_whole_cost_says_so(gitbox):
    b = gitbox
    start(b)
    item = {"kind": "サイト", "name": "www.e-stat.go.jp", "use": "人口を調べる", "mode": "読むだけ", "if_not": "人口を調べられません", "until": "調査が終わるまで", "cost": "なし"}
    run = lambda cost: b.run(PE, "--input", b.put("../r.json", {"record": "a-b", "work": "調査", "thread": "困りごとの調査", "why_now": "困っている人の数を調べるためです", "items": [item | {"cost": cost}], "steps": []}), code=None)  # noqa: E731
    assert "費用がかかります" in run("最初の月は無料。次の月から月500円") and "費用がかかります" in run("無料の枠を超えると1件0.1円")
    assert "費用がかかります" not in run("費用はかかりません。")


def test_report_shows_cost(gitbox):
    b = gitbox
    start(b, report={"used": ["なし"], "want": ["なし"], "release": ["なし"], "human": ["なし"], "cost": ["この作業では0円。成果物を使うと、Stripeの手数料が売上の3.6%かかる"]})
    assert "## 費用（この作業でかかったお金と、成果物を使うとかかるお金）\n- この作業では0円。成果物を使うと、Stripeの手数料が売上の3.6%かかる" in b.run(W, "report", "--id", "a-b")
    d = b.get("records/a-b.json")
    del d["report"]["cost"]
    b.put("records/a-b.json", d)
    assert "cost" in b.run(W, "report", "--id", "a-b", code=1)


def test_bulk_price_needs_months(box):
    """年払いなどの値段は、何か月分かを書かないと、1か月にその金額が入る計算になる。"""
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][1] |= {"price": 9800, "price_basis": "競合の年額9,800円と同じにする"}
    box.put("business/ideas/i.json", d)
    assert "何か月分かをまとめて払う書き方" in box.run(ID, "report", "--id", "i", code=1)
    d["ideas"][1] |= {"per": 12, "months": 12}
    box.put("business/ideas/i.json", d)
    box.run(ID, "report", "--id", "i")
    assert "12か月分をまとめて払う" in (box.root / "business/ideas/i.md").read_text()
    plan = make(box, answered=False)
    box.put("business/m/validation.json", plan | {"price": "年額9,800円（税込み）"})
    assert "per" in box.run(VA, "check", "--business", "m", code=1)


def test_fill_follows_the_latest_answer(box, monkeypatch):
    """前に進めると答えていても、公開の質問に進めないと答えた後は、氏名と住所の入ったページを作らない。"""
    page = lambda code=0: box.run(LE, "page", "--business", "b", "--kind", "tokusho", "--fill", code=code)  # noqa: E731
    legal(box, "sells_online", "subscription")
    monkeypatch.setenv("OWNER_NAME", "見本の名前")
    box.put("business/b/validation.json", {"owner_record": "plan"}), box.decide("plan", "需要を確かめる計画", "business/b/validation.json")
    page()
    box.put("business/b/release.json", {"owner_record": "go"}), box.decide("go", "公開", "business/b/release.json", go=False)
    assert "本人が進めると答えた後だけ" in page(2)


def test_sales_full_width_marks_and_addresses(sales):
    """全角の記号がある文面でも、分けた文と照らせる。文面に相手のメールアドレスを書くと止まる。返事用のひな形は、そのまま検査の形に合う。"""
    msg = lead()["message"].replace("作れます。", "作れます（無料で試せます）。ご興味はありますか？")
    x = lead(message=msg)
    x["sentences"] = split(f"{x['subject']}\n{msg}", **{"写真から一覧": WHAT, "英語のメニュー": ("資料", "https://www.aozora.jp/news"), "無料で試せます": ("商品の事実", "月980円")})
    assert "分けた文" not in leads(sales, x, code=None)
    assert "メールアドレス" in leads(sales, answer_to(message="青空食堂様\na@aozora.jp 宛てにお送りします。月980円です。\n{{氏名}}"), code=1)
    sales.run(SA, "new-leads", "--business", "b", "--name", "r", "--reply")
    form = sales.get("dist/b/leads-r.json")
    assert form[0]["channel"] == "相手からの連絡への返信" and set(form[0]) == set(answer_to())
    assert "という項目はありません" not in leads(sales, form[0], code=1)


def test_refund_is_listed_and_shown_when_covered(box):
    """返金は、人の承認が要る操作として一覧にあり、必要な操作に入れると、期限で要る操作と一緒に出る。"""
    real = json.loads((TEMPLATE / "knowledge/automation.json").read_text(encoding="utf-8"))
    refund = next(r for r in real if r["op"] == "お客さんへの返金")
    assert refund["state"] == "人が行う" and refund["human_why"] == "支払いの承認" and "14日以内" in refund["human"]["text"] and refund["use"] == "公式のAPIかCLI"
    box.put("knowledge/automation.json", real)
    out = box.run(AU, "cover", "--ops", box.put("o.json", [{"op": "お客さんへの返金", "per_month": 2, "minutes": 3}, {"op": "商品、価格、支払いリンクの作成", "per_month": 1, "minutes": 5}]), today="2026-12-26")
    assert "毎月決まって残る人の作業は6分" in out and "期限が切れるもの、後で人の操作が要るもの" in out


def test_workflows_and_agent_files_are_shown_for_review(repo):
    """事業のリポジトリで、公開の設定とAIへの指示のファイルが変わったら、検品が開くように「確認」に出す。"""
    repo.put(".github/workflows/deploy.yml", "on:\n  push:\n    branches: [main]\n"), repo.put("CLAUDE.md", "x\n"), repo.put("src/a.ts", "export const a = 2\n"), repo.put("src/a.test.ts", "it('a', () => expect(2).toBe(2))\n")
    git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "b")
    out = repo.run(VE, "diff", "--repo", ".", "--base", "main", code=None)
    assert ".github/workflows/deploy.yml" in out and "CLAUDE.md" in out and out.count("確認") >= 2


def test_other_records_stop_owner_merged_prs_too(merge):
    """本人がマージするPRでも、ほかの作業の記録は変えられない。"""
    b, m, run, done = merge
    start(b), checked(b), ceo(b), to(b, "決定")
    b.put("records/zz.json", {"id": "zz"}), b.put("tests/x.py", "x = 1\n")
    for action, message in (("check", "ほかの作業の記録が変わっています"), ("merge", "本人がマージするファイルを含む")):
        with pytest.raises(Exception, match=message):
            run(action=action)
    assert not done


def test_smoke_tells_what_it_could_not_check(monkeypatch):
    """本人の値が環境にないと、調べていないと出す。省くと決めた氏名や住所は、法律のページに出ていても異常にする。"""
    m = load("release/scripts/release.py")
    c = {"name": "特定商取引法の表示", "kind": "法律で必要な表示", "path": "/tokusho", "method": "GET", "status": 200, "max_ms": 99999}
    monkeypatch.setattr(m, "ask", lambda *a: (200, "販売業者：山田 太郎　所在地：東京都千代田区一番町1-1"))
    r = m.fetch(c, "https://kakei.jp", [], {})
    assert r["ok"] and any("調べていません" in n for n in r["notes"])
    monkeypatch.setenv("OWNER_NAME", "山田太郎"), monkeypatch.setenv("OWNER_ADDRESS", "東京都千代田区一番町1-1")
    r = m.fetch(c, "https://kakei.jp", [], {})
    assert r["ok"] and not any("調べていません" in n for n in r["notes"])
    r = m.fetch(c, "https://kakei.jp", [], {}, omitted=("住所",))
    assert not r["ok"] and r["why"] == ["特定商取引法の表示で省くと決めた住所が、ページに出ています"]
    r = m.fetch(c | {"kind": "最初のページ"}, "https://kakei.jp", [], {})
    assert not r["ok"]  # ほかのページに出ていれば、省いていなくても異常


# ---- 4回目の調査の後に加えた決まり ----

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360606060000000050001a5f645400000000049454e44ae426082")


def shot(b, name="s.png", data=PNG):
    f = b.root / "records/images" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data)


def test_pr_with_image_can_merge(merge):
    """画像を含むPRも、マージの検査を通る。画面の質問は、画像を見せて聞くため。"""
    b, _, run, done = merge
    shot(b), start(b, images=[{"t": "申込みの画面", "f": "s.png"}]), checked(b), ceo(b), to(b, "決定")
    assert run() == 0 and done


def test_released_row_must_match_the_plan(merge, no_inspection):
    """公開の記録に足す行は、本人が答えた公開の計画と同じ目標でなければ、マージできない。改善の判定が、この目標を読むため。"""
    b, m, run, done = merge
    release, log = "business/x/release.json", "business/x/released.json"
    goals = [{"name": "利益", "target": 30000, "stop_below": 10000}]
    b.put(release, {"owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31"})
    start(b, ask=[ASK]), checked(b), ceo(b)
    d = b.get("records/a-b.json")
    d["review"]["steps"] += [{"who": "本人", "res": "答え", "t": "いいよ", "about": "公開", "target": release, "choice": "進める", "go": True, "asked": ops.ask_print(ASK), "print": ops.fingerprint(b.root / release)}, {"who": "CEO", "res": "承認", "t": "t"}]
    b.put("records/a-b.json", d | {"status": "決定"}), commit(b), land(b, "claude/a-b-2")
    row = {"date": "2026-12-25", "owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31", "moved": True}
    for bad in ([row | {"goals": [goals[0] | {"target": 100, "stop_below": 1}]}], [row | {"decide_by": "2030-01-01"}], [row | {"date": "2026-12-26"}]):
        b.put(log, bad)
        with pytest.raises(Exception, match="本人が答えた公開の計画"):
            run()
    b.put(log, [row, row])
    with pytest.raises(Exception, match="1回の答えで公開できるのは、1回だけ"):
        run()
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}, row])  # 公開し、戻し、公開し直した3行は、1つのPRで残せる
    assert run() == 0
    b.put(log, [row])
    assert run() == 0 and done
    commit(b), land(b, "claude/a-b-3")
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}, row | {"goals": [goals[0] | {"target": 100}]}])  # 正しい行が入った後に、戻して、目標を下げた行を足す
    with pytest.raises(Exception, match="本人が答えた公開の計画"):
        run()
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}])
    assert run() == 0  # 元に戻したという事実は、止めない


def test_owner_values_in_old_commits_stop_push(gitbox, monkeypatch):
    """後で消した本人の氏名と、説明の文に書いた値でも、pushの前の検査は止める。鍵らしい値は、止めずに見せる。"""
    b = gitbox
    monkeypatch.setenv("OWNER_NAME", "山田 太郎")
    b.put("a.txt", "運営は山田太郎です"), commit(b), b.put("a.txt", "運営は{{氏名}}です"), commit(b)
    out = b.run(IN, "keys", code=1)
    assert "途中のcommit" in out and "本人の氏名" in out and "山田" not in out
    git(b.root, "reset", "-q", "--hard", "main"), b.put("b.txt", "b"), commit(b, "山田太郎のページを直す")
    assert "本人の氏名" in b.run(IN, "keys", code=1)
    git(b.root, "reset", "-q", "--hard", "main"), b.put("c.txt", 'HASH_KEY = "' + "a1" * 32 + '"'), commit(b)
    out = b.run(IN, "keys")
    assert "鍵かパスワードらしい値" in out and "本物の鍵でないことを確かめてください" in out and "a1a1" not in out


def test_restart_works_while_record_is_half_written(gitbox, monkeypatch):
    b, m = gitbox, load("work-record/scripts/pr.py")
    for x in (m.ops, m.record.ops, ops):
        monkeypatch.setattr(x, "ROOT", b.root)
    monkeypatch.setenv("AI_COMPANY_KIT_ROOT", str(b.root)), monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    b.run(W, "order", "--in", b.put("../o.txt", "調べてください。\n\n完了の条件\n1. c1\n"), "--out", b.root.parent / "o.json")
    b.run(W, "new", "--id", "a-b", "--group", "g", "--title", "t", "--by", "調査", "--order", b.root.parent / "o.json")
    b.put("memo.txt", "sk_live_" + "a" * 24), commit(b), b.put("memo.txt", "消した"), commit(b)
    monkeypatch.setattr(sys, "argv", ["pr.py", "restart", "--id", "a-b", "--title", "docs: 作り直す"])
    assert m.main() == 0 and git(b.root, "branch", "--show-current") == "claude/a-b-2"


def test_pr_words_with_owner_values_are_refused(monkeypatch):
    m = load("work-record/scripts/pr.py")
    monkeypatch.setenv("OWNER_NAME", "山田 太郎")
    with pytest.raises(Exception, match="本人の氏名"):
        m.clean("PRの題名", "山田太郎のページ")
    m.clean("PRの題名", "{{氏名}}のページ")


def test_images_shown_cannot_change_before_answer(gitbox):
    """質問を送った後、答えを加える前に、見せた画像を替えられない。本人は、送ったときの画像を見て答えている。"""
    b = gitbox
    shot(b), start(b, ask=[ASK], images=[{"t": "申込みの画面", "f": "s.png"}]), checked(b), ceo(b), to(b, "答え待ち")
    args = ("answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--text", "いいよ")
    shot(b, data=PNG + b"\0"), commit(b)
    assert "送ったとき（mainの中身）と違います" in b.run(W, *args, "--choice", "進める", code=2)
    b.run(W, *args, "--choice", "やめる")  # 進めない答えは、止めない
    git(b.root, "checkout", "-q", "."), shot(b), commit(b)
    b.run(W, *args, "--choice", "進める")


def test_answer_taken_back_on_main_stops_others(gitbox, monkeypatch):
    """本人が答えを取り消してmainに入ると、前の答えを持ったままの担当の手元でも、進められなくなる。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    b.put(ASK["target"], "{}"), start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち")
    args = ("answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--text", "いいよ")
    b.run(W, *args, "--choice", "進める"), commit(b), ceo(b), to(b, "決定")
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "決まった"
    here = git(b.root, "rev-parse", "HEAD")
    b.run(W, *args, "--choice", "やめる"), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    git(b.root, "reset", "-q", "--hard", here)  # 取り消しを知らない、別の担当の手元
    assert ops.owner_decided("a-b", "公開", ASK["target"], pb := ops.Problems(), "本人の答え") is False and "git merge origin/main" in pb.errors[0]  # 実行の前の検査は、mainに手元にない変更があれば止まる
    assert ops.owner_decided("a-b", "公開", ASK["target"], pb := ops.Problems(), "本人の答え", waiting_ok=True) and not pb.errors  # 書き方だけの検査は、止めない
    git(b.root, "merge", "-q", "origin/main")
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "断られた"


def test_sent_question_cannot_change_while_waiting(merge):
    """答えを待っている間は、ステータスを変えなくても、送った質問を変えたPRをマージできない。"""
    b, m, run, done = merge
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), land(b, "claude/a-b-2")
    d = b.get("records/a-b.json")
    d["ask"] = [ASK | {"choices": [c | {"cost": "月10,000円"} for c in ASK["choices"]]}]
    b.put("records/a-b.json", d), commit(b), checked(b), ceo(b)
    with pytest.raises(Exception, match="答えのないまま消えたか変わっています"):
        run()
    assert not done


def test_same_day_registrations_are_waited_for(box):
    """人数がそろった日のうちは、その日の登録を待つ。待たずに「目標に届かない」「やめる」と固定しない。"""
    make(box)
    assert "H1：まだ判断できない" in box.run(VA, *events(box, 226, 10), today="2026-12-20")
    assert not (box.root / "business/m/verdict.json").exists()
    assert "H1：需要はあるが目標に届かない" in box.run(VA, *events(box, 226, 10), today="2026-12-21")
    (box.root / "business/m/verdict.json").unlink()
    assert "H1：まだ判断できない" in box.run(VA, *events(box, 60, 0), today="2026-12-20")
    assert "H1：やめる" in box.run(VA, *events(box, 60, 0), today="2026-12-21")


def test_profit_uses_the_whole_period_after_an_early_verdict(box):
    """公開した直後に人が集まって早く判定が決まっても、利益は、期間の全体の人数で計算する。"""
    make(box)
    early = [f"2026-12-15T10:00:00+09:00,u{i},visit,X,iPhone" for i in range(130)] + [f"2026-12-15T11:00:00+09:00,u{i},signup,X,iPhone" for i in range(13)]
    late = [f"2026-12-{16 + i % 14}T10:00:00+09:00,w{i},visit,X,iPhone" for i in range(28)] + [f"2026-12-{16 + i % 14}T11:00:00+09:00,w{i},signup,X,iPhone" for i in range(16)]
    head = "time,visitor,event,source,user_agent\n2026-12-15T08:00:00+09:00,me,visit,X,iPhone\n"
    box.put("e.csv", head + "\n".join(early) + "\n")
    people = box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "".join(f"p{i}@b.co,signup,2026-12-15T02:00:00Z,,,k{i},u{i}\n" for i in range(13)))
    assert "H1：需要がある" in box.run(VA, "tally", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", people, today="2026-12-17")
    box.put("e.csv", head + "\n".join(early + late) + "\n")
    paid = box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"a{i}@b.co,2026-12-31,\n" for i in range(3)))
    rows = [f"a{i}@b.co,signup,2026-12-20T02:00:00Z,,2026-12-30T01:00:00Z,k{i},{'u' if i < 13 else 'w'}{i if i < 13 else i - 13}" for i in range(29)]
    listed = box.put("dist/m/s.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "\n".join(rows) + "\n")
    out = box.run(VA, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", listed, "--paid", paid, today="2027-01-14")
    assert "結果：あなたが決める" in out and "28日間の全体（158人が見て、登録は29件）" in out and "実際に見たのは1か月あたり約169人" in out


def test_refund_column_must_be_a_date_or_empty(box):
    make(box), box.run(VA, *events(box, 1030, 55))
    paid = box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"a{i}@b.co,2026-12-31,-\n" for i in range(3)))
    out = box.run(VA, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29, total=55), "--paid", paid, today="2027-01-14", code=2)
    assert "refunded_at" in out and not (box.root / "business/m/sold.json").exists()


def test_two_checks_must_both_pass_and_keep_their_order(box):
    """確かめることが2つあるとき、片方が「やめる」なら、勧めを出さない。作り直しても、順番は変わらない。"""
    run = lambda i, e, *x: box.run(VA, "new", "--business", "m", "--id", i, "--idea", "案", "--text", "店主は試す", "--event", e, *MONEY, "--stop", "0.02", "--days", "28", "--record", "plan", *x)  # noqa: E731
    d = make(box, answered=False)
    run("H2", "trial"), run("H1", "signup", "--replace")
    d2 = box.get(PLAN)
    assert [h["id"] for h in d2["hypotheses"]] == ["H1", "H2"]
    d2["hypotheses"] = [h | {"if_wrong": "w", "method": "m"} for h in d2["hypotheses"]]
    box.put(PLAN, d2 | {k: d[k] for k in d if k not in ("hypotheses", "money", "first_sale")} | {"first_sale": d["first_sale"]}), box.decide("plan", "需要を確かめる計画", PLAN)
    box.run(VA, "start", "--business", "m", "--date", "2026-12-15", "--url", "https://a.jp/")
    out = box.run(VA, *events(box, 1030, 55), today="2026-12-21")
    assert "H1：需要がある" in out and "H2：やめる" in out
    paid = box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"a{i}@b.co,2026-12-31,\n" for i in range(4)))
    out = box.run(VA, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29, total=55), "--paid", paid, today="2027-01-14")
    assert "結果：あなたが決める" in out and "「店主は試す」はやめる" in out and "H1" not in out and "H2" not in out


def test_reopened_plan_is_asked_in_a_new_record(box):
    make(box, started=False)
    box.run(VA, "new", "--business", "m", "--id", "H1", "--idea", "案", "--text", "店主は登録する", "--event", "signup", *MONEY, "--stop", "0.02", "--days", "28", "--record", "plan2", "--replace", "--reopen")
    assert box.get(PLAN)["owner_record"] == "plan2"


def test_subject_is_part_of_what_the_owner_answers(box, monkeypatch):
    """件名は invite.txt の1行目にあり、本人が答えた後に変えると、送る文を作れない。"""
    make(box), box.product("m", stage="手作業で提供中"), box.run(VA, *events(box, 226, 12))
    letter(box)
    box.put("business/m/invite.txt", LETTER)
    assert "件名：" in box.run(VA, "letter", "--business", "m", code=2)
    letter(box)
    box.decide("sell", "需要の確認の後", "business/m/invite.txt")
    for k in ("NAME", "ADDRESS", "EMAIL"):
        monkeypatch.setenv(f"OWNER_{k}", f"値{k}")
    send = ("--signups", signups(box, 1, sent="", more=["b@b.co,signup,t,,,kb,u1"]), "--internal", "me", "--stop-url", "https://a.jp/stop.html")
    box.run(VA, "letter", "--business", "m", *send)
    (one,) = box.get("dist/m/invite.json")
    assert one["subject"] == "公開のご案内" and "件名" not in one["message"]
    text = (box.root / "business/m/invite.txt").read_text().replace("件名：公開のご案内", "件名：登録した人への大切なお願い")
    box.put("business/m/invite.txt", text)
    d = box.get("business/m/invite.json")
    box.put("business/m/invite.json", d | {"sentences": split(text.replace("件名：", "", 1), **{"980円": ("商品の事実", "月980円")})})
    assert "中身が変わっています" in box.run(VA, "letter", "--business", "m", *send, code=2)


@pytest.mark.parametrize("text, found", [("6ヶ月分をまとめて払う", True), ("6カ月分", True), ("3ヶ月ごとに払う", True), ("半年ごとに払う", True), ("12か月プラン", True), ("annual plan", True), ("年額9,800円", True), ("月980円", False), ("3か月で元が取れる", False)])
def test_bulk_wordings(text, found):
    for path in ("validate/scripts/validation.py", "ideas/scripts/ideas.py"):
        assert bool(load(path).BULK.search(text)) == found, (path, text)


def test_bulk_is_asked_only_where_it_changes_the_numbers(box):
    """買い切りの案の「1年間使える」では止めない。月額の案は、per を書けば通る。1回だけ払う案に per を書くと止まる。"""
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][0] |= {"price_basis": "1年間使える権利を売る"}  # 買い切り
    d["ideas"][1] |= {"price_basis": "他社の年額を12で割った", "per": 1}  # 月額
    box.put("business/ideas/i.json", d)
    box.run(ID, "report", "--id", "i")
    d["ideas"][0] |= {"per": 12}
    box.put("business/ideas/i.json", d)
    assert "1回だけ払う案では、書かないでください" in box.run(ID, "report", "--id", "i", code=1)


def test_quote_keeps_the_public_price_with_tax(sales):
    """税込みで公開している値段に、見積もりで消費税をもう一度足さない。"""
    f = "business/b/sales/scope.json"
    sales.put(f, sales.get(f) | {"min_unit_price": 500}), sales.decide("s", "営業の範囲", f)
    q = {"customer": "A", "date": "2026-12-25", "valid_days": 30, "delivery_days": 10, "billing": "月額", "months": 12, "payment": "銀行振込", "discount": 0, "lines": [{"item": "x", "quantity": 1, "unit_price": 980}], "answered": [{"q": "何人まで使えますか", "a": "5人まで使えます。"}], "not_included": ["保守"], "sentences": split("x\n5人まで使えます。", **{"5人": ("商品の事実", "5人まで使える")})}
    out = sales.run(SA, "quote", "--business", "b", "--input", sales.put("q.json", q), code=None)
    assert "公開している値段と違う金額を請求します" in out  # 商品の事実は税込み、営業の範囲は税別
    sales.put(f, sales.get(f) | {"tax_included": True}), sales.decide("s", "営業の範囲", f)
    assert "合計：11,760円（税込み）" in sales.run(SA, "quote", "--business", "b", "--input", "q.json")


def test_goals_of_a_later_release_start_the_next_day(box, monkeypatch):
    """2回目からの公開で決めた目標は、公開した日の次の日から使う。元に戻した公開は、公開していなかったものとして扱う。"""
    m = load("improve/scripts/improve.py")
    monkeypatch.setattr(m.ops, "ROOT", box.root)
    row = lambda day, target: {"date": day, "owner_record": "r", "goals": [{"name": "登録", "target": target, "stop_below": 1}], "decide_by": "2027-03-31"}  # noqa: E731
    box.put("business/b/released.json", [row("2026-11-01", 20), row("2026-12-25", 5)])
    assert m.promised("b", "2026-12-25", ops.Problems())["goals"][0]["target"] == 20 and m.promised("b", "2026-12-26", ops.Problems())["goals"][0]["target"] == 5
    box.put("business/b/released.json", [row("2026-10-31", 20), {"date": "2026-10-31", "rolled_back": True}, row("2026-12-20", 20)])
    assert [x["date"] for x in m.releases("b")] == ["2026-12-20"]


def test_fees_after_the_end_and_long_refunds(box):
    """契約が終わった後に付いた手数料は、付いた月に入れる。"""
    m = load("finance/scripts/finance.py")
    box.put("business/b/finance/2027-01.csv", HEAD + "1,2027-01-10,売上,12000,12,,S\n")
    box.put("business/b/finance/2027-03.csv", HEAD + "2,2027-03-05,返金,10000,0,1,S\n")
    box.put("business/b/finance/2027-04.csv", HEAD + "3,2027-04-02,手数料,1500,1,1,S\n")
    of = lambda month: m.spread(box.root / "business/b/finance", month, ops.Problems())["手数料"]  # noqa: E731
    assert of("2027-03") == 0 and of("2027-04") == 1500


def test_always_manual_operations_must_be_fully_studied(box):
    t = row()["tried"]
    box.put("knowledge/automation.json", [row(op="お客さんへの返金", state="人が行う", human_why="支払いの承認", tried=t | {"無料の別サービス": {"result": "未確認", "detail": "調べていない", "proof": "なし", "source": ""}})])
    assert "まだ調べていない方法があります：無料の別サービス" in box.run(AU, "check", code=1)


def test_sample_record_shows_the_answer_as_answered():
    d = json.loads((TEMPLATE / "records/sample-review.json").read_text(encoding="utf-8"))
    assert all(ops.answer_of(d, q["about"], q["target"]) for q in d["ask"])


# ---- 5回目の調査の後に加えた決まり ----

def test_tally_is_checked_against_the_list_both_ways(box):
    """記録と、登録した人の一覧が合わなければ、判定しない。引いたり、一覧で絞ったりしない。自分たちの試しの登録は、一覧の visitor で見分ける。"""
    make(box)
    args = events(box, 226, 9, extra="2026-12-20T09:00:00+09:00,me,signup,X,iPhone\n")
    head = "email,choice,time,stopped_at,invited_at,stop_key,visitor\n"
    rows = [f"p{i}@b.co,signup,2026-12-20T02:00:00Z,,,k{i},u{i}\n" for i in range(9)]
    own = "me@b.co,signup,2026-12-10T01:00:00Z,,,km,me\n"  # 公開の前の日付の、自分たちの試しの登録。件数を渡さなくても、判定の件数は変わらない
    box.put("dist/m/people.csv", head + "".join(rows[:8]) + own)
    out = box.run(VA, *args, today="2026-12-21")
    assert "一覧にない端末が1台" in out and "まだ判定していません" in out and not (box.root / "business/m/verdict.json").exists()  # 一覧のほうが古い
    box.put("dist/m/people.csv", head + "".join(rows) + own + "lost@b.co,signup,2026-12-20T03:00:00Z,,,kl,u200\n")
    out = box.run(VA, *args, today="2026-12-21")
    assert "記録にない登録が1件" in out and "まだ判定していません" in out and not (box.root / "business/m/verdict.json").exists()  # 記録のほうが古いか、漏れ
    box.put("dist/m/people.csv", head + "".join(rows) + own)
    out = box.run(VA, *args, today="2026-12-21")
    assert "H1：需要はあるが目標に届かない" in out and box.get("business/m/tally.json")["by_id"]["H1"]["acted"] == 9  # 9件のまま。引かない
    box.run(VA, "judge", "--business", "m", today="2026-12-21"), box.run(VA, "check", "--business", "m", today="2026-12-21")


def test_reselected_on_another_device_is_counted_once(box):
    """別の端末で選び直した人の記録は、受け取りのプログラムが、最初の端末の行動として残す。判定に使う人の外で選び直しても、判定の件数は変わらない。"""
    make(box, other_events=["free_only"])
    moved = "2026-12-20T12:00:00+09:00,u300,free_only,X,iPhone\n"  # 301番目に来た人が、登録の後に、別の端末で「無料なら」を選び直した。記録は、最初の端末 u300 に付く
    args = events(box, 400, 9, extra="2026-12-20T11:00:00+09:00,u300,signup,X,iPhone\n" + moved)
    box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "".join(f"p{i}@b.co,signup,2026-12-20T02:00:00Z,,,k{i},u{i}\n" for i in range(9)) + "q@b.co,free_only,2026-12-20T02:00:00Z,,,kq,u300\n")
    out = box.run(VA, *args, today="2026-12-22")
    r = box.get("business/m/tally.json")
    assert "まだ判定していません" not in out and (r["by_id"]["H1"]["acted"], r["by_id"]["H1"]["all_acted"], r["others"]) == (9, 9, {"free_only": 1})


def test_sold_stops_when_the_list_and_the_record_differ(box):
    """売ってみた結果でも、記録と一覧が合わなければ、判定を固定しない。期間の全体を数え直すため、判定の後の漏れは、ここで初めて分かる。"""
    make(box), box.run(VA, *events(box, 1030, 55))
    rows = "time,visitor,event,source,user_agent\n2026-12-15T08:00:00+09:00,me,visit,X,iPhone\n" + "".join(f"2026-12-20T10:00:00+09:00,u{i},visit,X,iPhone\n" for i in range(1030)) + "".join(f"2026-12-20T11:00:00+09:00,u{i},signup,X,iPhone\n" for i in range(40))
    box.put("e.csv", rows)  # 記録には40件しかない。一覧は55人
    paid = box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"a{i}@b.co,2026-12-31,\n" for i in range(3)))
    args = ("sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29, total=55), "--paid", paid)
    out = box.run(VA, *args, today="2027-01-14", code=1)
    assert "記録にない登録が15件" in out and not (box.root / "business/m/sold.json").exists()
    out = box.run(VA, *args, "--explained", "12月21日の2時間、受け取り先が止まっていた", today="2027-01-14")
    assert "受け取り先が止まっていた" in (box.root / "business/m/sold.md").read_text()
    box.run(VA, "check", "--business", "m", today="2027-01-14")


def test_own_signups_are_not_invited(box, monkeypatch):
    """自分たちの試しの登録には、案内を送らない。送ると、案内した人数の枠を使い、払った割合が低く出る。"""
    make(box), box.run(VA, *events(box, 226, 12)), box.product("m", stage="手作業で提供中"), letter(box)
    box.decide("sell", "需要の確認の後", "business/m/invite.txt")
    for k in ("NAME", "ADDRESS", "EMAIL"):
        monkeypatch.setenv(f"OWNER_{k}", f"値{k}")
    people = box.put("dist/m/s.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\nme@b.co,signup,2026-12-15T00:00:00Z,,,km,me\nb@b.co,signup,2026-12-20T00:00:00Z,,,kb,u1\n")
    assert "--internal に" in box.run(VA, "letter", "--business", "m", "--signups", people, "--stop-url", "https://a.jp/stop.html", code=2)
    box.run(VA, "letter", "--business", "m", "--signups", people, "--internal", "me", "--stop-url", "https://a.jp/stop.html")
    assert [x["to"] for x in box.get("dist/m/invite.json")] == ["b@b.co"]


def test_sold_waits_for_the_end_of_the_period(box):
    """需要の確認の期間が終わるまでは、売ってみた結果を判定しない。途中の人数で、利益を計算しないため。"""
    make(box), box.run(VA, *events(box, 1030, 55), today="2026-12-21")
    paid = box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"a{i}@b.co,2026-12-22,\n" for i in range(3)))
    run = lambda today: box.run(VA, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29, sent="2026-12-21T01:00:00Z", total=55), "--paid", paid, today=today)  # noqa: E731
    out = run("2027-01-11")  # 支払いを待つ期限（1月4日）は過ぎたが、期間は1月11日まで
    assert "結果：まだ判断できない" in out and "期間（2027-01-11まで）が終わってから" in out and not (box.root / "business/m/sold.json").exists()
    assert "結果：作ることを勧める" in run("2027-01-12")


def test_second_check_can_be_tallied_after_the_first_is_fixed(box):
    """確かめることが2つあり、片方だけ先に決まっても、次の集計の後の検査は通る。固定した後は、期間が終わってからでも文書を作れる。"""
    run = lambda i, e, *x: box.run(VA, "new", "--business", "m", "--id", i, "--idea", "案", "--text", "店主は試す", "--event", e, *MONEY, "--stop", "0.02", "--days", "28", "--record", "plan", *x)  # noqa: E731
    d = make(box, answered=False)
    run("H2", "trial")
    d2 = box.get(PLAN)
    d2["hypotheses"] = [h | {"if_wrong": "w", "method": "m"} for h in d2["hypotheses"]]
    box.put(PLAN, d2 | {k: d[k] for k in d if k not in ("hypotheses", "money", "first_sale")} | {"first_sale": d["first_sale"]}), box.decide("plan", "需要を確かめる計画", PLAN)
    box.run(VA, "start", "--business", "m", "--date", "2026-12-15", "--url", "https://a.jp/")
    trial = "2026-12-20T11:30:00+09:00,u50,trial,X,iPhone\n"
    people = lambda: box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "".join(f"p{i}@b.co,signup,2026-12-20T02:00:00Z,,,k{i},u{i}\n" for i in range(12)) + "t@b.co,trial,2026-12-20T02:30:00Z,,,kt,u50\n")  # noqa: E731
    args = events(box, 100, 12, extra=trial)
    people()
    out = box.run(VA, *args, today="2026-12-21")
    assert "H1：需要がある" in out and "H2：まだ判断できない" in out
    args = events(box, 150, 12, extra=trial)
    people()
    box.run(VA, *args, today="2026-12-25")  # 2つ目のために、もう一度集計する
    box.run(VA, "judge", "--business", "m", today="2026-12-25"), box.run(VA, "check", "--business", "m", today="2026-12-25")
    v = box.get("business/m/verdict.json")
    box.put("business/m/verdict.json", v | {"H1": v["H1"] | {"acted": 1}})
    assert "判定の後に書き換えられています" in box.run(VA, "check", "--business", "m", today="2026-12-25", code=1)


def test_document_can_be_made_after_the_period_once_fixed(box):
    make(box), box.run(VA, *events(box, 226, 12), today="2026-12-25")
    assert "| H1 | 需要がある |" in box.run(VA, "judge", "--business", "m", today="2027-01-20")


def test_plan_tells_how_often_a_good_product_reads_below_goal(box):
    make(box)
    text = box.run(VA, "plan", "--business", "m") and (box.root / "business/m/plan.md").read_text()
    v = load("validate/scripts/validation.py")
    h = box.get(PLAN)["hypotheses"][0]
    assert "10%を超えません" in text and f"約{v.below_goal(h):.0%}です" in text and 0.2 < v.below_goal(h) < 0.5


def test_refund_across_months_can_be_recorded(box):
    """契約は続けたまま、次の月に一部を返金した記録を書ける。"""
    m = load("finance/scripts/finance.py")
    box.put("business/b/finance/2027-01.csv", HEAD + "1,2027-01-30,売上,980,1,,S\n")
    box.put("business/b/finance/2027-02.csv", HEAD + "2,2027-02-02,返金,490,1,1,S\n")
    pb = ops.Problems()
    assert m.spread(box.root / "business/b/finance", "2027-02", pb)["返金"] == 490 and not pb.errors


def test_facts_cannot_ride_along_with_a_record(merge, no_inspection):
    """記録も入ったPRでも、本人が答えていない「公開した」という事実は足せない。"""
    b, m, run, done = merge
    start(b), checked(b), ceo(b), to(b, "決定")
    b.put("business/x/started.json", {"date": "2026-12-25"})
    with pytest.raises(Exception, match="本人が進めると答えた記録のid"):
        run()
    assert not done


def test_target_cannot_change_while_the_question_waits(merge, no_inspection):
    """答えを待っている質問の対象のファイルを変えたPRは、マージできない。このPRで答えが付いた質問は、止めない。"""
    b, m, run, done = merge
    b.put(ASK["target"], '{"a": 1}'), start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), land(b, "claude/a-b-2")
    b.put(ASK["target"], '{"a": 2}'), commit(b), checked(b), ceo(b)
    with pytest.raises(Exception, match="対象か、質問と一緒に見せた画像か資料が変わっています"):
        run()
    assert not done
    git(b.root, "checkout", "-q", "-B", "claude/a-b-3", "origin/main")
    b.run(W, "answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--choice", "条件付き", "--text", "aを2にするならいいよ"), commit(b)
    b.put(ASK["target"], '{"a": 2}'), commit(b), checked(b), ceo(b), to(b, "決定")
    assert run() == 0 and done  # 条件付きの答えと、条件のとおりに直した対象を、同じPRで出せる


def test_stop_on_main_is_noticed_even_with_other_answers(gitbox, monkeypatch):
    """mainにCEOの中止が入ると、前のままの手元でも、進められなくなる。記録の中身ではなく、mainに手元にないcommitがあるかで調べる。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    b.put(ASK["target"], "{}"), start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち")
    b.run(W, "answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--choice", "進める", "--text", "いいよ"), commit(b), ceo(b), to(b, "決定")
    here = git(b.root, "rev-parse", "HEAD")
    ceo(b, result="中止"), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q"), git(b.root, "reset", "-q", "--hard", here)
    assert ops.owner_decided("a-b", "公開", ASK["target"], pb := ops.Problems(), "本人の答え") is False and "git merge origin/main" in pb.errors[0]
    git(b.root, "merge", "-q", "origin/main")
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "断られた"


def test_keys_in_inspection_words_and_json_and_binary(gitbox, monkeypatch):
    """検品の結果の文の鍵は保存しない。JSONの中の鍵らしい値と、差分を出さない設定のファイルの鍵も、pushの前に見つける。依頼文の本人の値も保存しない。"""
    b, key = gitbox, "sk_live_" + "a" * 24
    start(b)
    f = inspect(b, result="差し戻し", findings=[{"where": "a.txt", "what": "鍵がある", "evidence": f"鍵 {key}", "fix": "消す"}])
    out = b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f, code=2)
    assert "保存していません" in out and key not in out and key not in (b.root / "records/a-b.json").read_text()
    b.put("business/x/note.json", {"memo": 'HASH_KEY = "' + "a1" * 32 + '"'}), commit(b)
    assert "鍵かパスワードらしい値" in b.run(IN, "keys") and "鍵かパスワードらしい値" in b.run(IN, "keys", "--head", "HEAD")
    git(b.root, "reset", "-q", "--hard", "HEAD~1")
    b.put(".gitattributes", "dist.js binary\n"), b.put("dist.js", f"const k = '{key}'\n"), commit(b)
    assert "途中のcommit" in b.run(IN, "keys", "--head", "HEAD", code=1)
    monkeypatch.setenv("OWNER_NAME", "山田 太郎")
    out = b.run(W, "order", "--in", b.put("../o2.txt", "山田太郎さんのページを作ってください。\n\n完了の条件\n1. c1\n"), "--out", b.root.parent / "o2.json", code=2)
    assert "本人の氏名" in out and not (b.root.parent / "o2.json").exists()


def test_rollback_right_after_release_can_be_recorded(merge, no_inspection):
    """公開して、PRを出す前に元に戻した2行は、命令が書いたままでマージできる。元に戻すと、公開を待つ事実（next）は、公開の前に書いてあったとおりに戻る。"""
    b, m, run, done = merge
    release, log = "business/x/release.json", "business/x/released.json"
    goals = [{"name": "利益", "target": 30000, "stop_below": 10000}]
    b.put(release, {"owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31"})
    start(b, ask=[ASK]), checked(b), ceo(b)
    d = b.get("records/a-b.json")
    d["review"]["steps"] += [{"date": "2026-12-25", "who": "本人", "res": "答え", "t": "いいよ", "about": "公開", "target": release, "choice": "進める", "go": True, "asked": ops.ask_print(ASK), "print": ops.fingerprint(b.root / release)}, {"who": "CEO", "res": "承認", "t": "t"}]
    b.put("records/a-b.json", d | {"status": "決定"}), commit(b), land(b, "claude/a-b-2")
    row = {"date": "2026-12-25", "owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31", "moved": True, "answered": "2026-12-25"}
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}])
    assert run() == 0 and done
    first = {"business": "x", "stage": "予定", "price": "月980円", "can": ["a"], "checked": "2026-12-01", "checked_how": "h0", "next": {"stage": "手作業で提供中", "price": "月480円", "checked_how": "h1"}}
    now = ops.released(first, "2026-12-25")
    assert now["stage"] == "手作業で提供中" and ops.unreleased(now) == first  # next に書いた stage も、そのまま戻る
    assert ops.unreleased(now | {"next": {"can": ["まだ本人が決めていない機能"], "checked_how": "h"}}) == first  # 公開の後に書いた next は、戻した公開の中身で置き換わる


def test_one_answer_releases_once(box):
    """1回の「公開してよい」の答えで公開できるのは、1回だけ。"""
    box.product(), box.put(F, plan()), box.decide("go", "公開", F)
    box.put("business/b/released.json", [{"date": "2026-12-20", "owner_record": "go", "goals": plan()["goals"], "decide_by": "2027-03-31", "moved": True}])
    assert "もう公開しています" in box.run(RE, "preflight", "--business", "b", code=None)
    box.put("business/b/released.json", [{"date": "2026-12-20", "owner_record": "go", "goals": plan()["goals"], "decide_by": "2027-03-31", "moved": True}, {"date": "2026-12-20", "rolled_back": True}])
    assert "もう公開しています" not in box.run(RE, "preflight", "--business", "b", code=None)  # 元に戻した後の公開し直しは、止めない


def test_goals_decided_after_the_release_answer_win(box, monkeypatch):
    """公開の質問に答えた後に決め直した目標は、後から行った公開で上書きされない。"""
    m = load("improve/scripts/improve.py")
    monkeypatch.setattr(m.ops, "ROOT", box.root)
    old = [{"name": "登録", "profit": False, "target": 50, "stop_below": 20, "source": "s"}]
    new = [{"name": "登録", "profit": False, "target": 100, "stop_below": 60, "source": "s"}]
    g = "business/b/goals/2026-11-20.json"
    box.put(g, {"business": "b", "date": "2026-11-20", "owner_record": "again", "goals": new, "decide_by": "2027-01-31", "why": "w"}), box.decide("again", "続けるか", g)
    box.put("business/b/released.json", [{"date": "2026-10-01", "owner_record": "r1", "goals": old, "decide_by": "2026-12-31"}, {"date": "2026-12-25", "owner_record": "r2", "goals": old, "decide_by": "2027-03-31", "moved": False, "answered": "2026-11-10"}])
    got = m.promised("b", "2027-01-31", ops.Problems())
    assert got["goals"][0]["target"] == 100 and got["decide_by"] == "2027-01-31"


def test_profit_outlook_uses_what_selling_showed(box, monkeypatch):
    """公開の前の「決める日の利益の見込み」は、売ってみた結果の数字でも計算し、低いほうで調べる。"""
    m = load("release/scripts/release.py")
    monkeypatch.setattr(m.ops, "ROOT", box.root), monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    money = {"profit": 30000, "price": 980, "fee": 0.036, "cost": 30, "keep": 6, "reach": 1100, "buy": 0.1}
    d = {"business": "b", "decide_by": "2027-03-31", "goals": [{"name": "利益", "profit": True, "target": 30000, "stop_below": 8000}]}
    pb = ops.Problems()
    m.expect(d, money, pb)
    assert not pb.errors and pb.notes
    box.put("business/b/sold.json", {"result": "あなたが決める", "visitors": 258, "acted": 13, "days": 28, "invited": 29, "paid": 3})
    pb = ops.Problems()
    m.expect(d, money, pb)
    assert pb.errors and "売ってみた結果の数字" in pb.errors[0] and "やめる数字" in pb.errors[0]


def test_short_inputs_must_match_whole(box):
    items = [{"key": f"k{i}", "input": str(i)} for i in range(1, 13)]
    box.run(BA, "split", "--items", box.put("i.json", items), "--size", "12", "--out", "w")
    rows = [{"key": x["key"], "seen": x["input"], "output": "a", "skipped": ""} for x in items]
    box.put("w/result-001.json", rows)
    box.run(BA, "check", "--out", "w")
    rows[0] = rows[0] | {"seen": "11"}  # 1番の結果に、11番の結果が入った
    box.put("w/result-001.json", rows)
    assert "「k1」の seen が、input と違います" in box.run(BA, "check", "--out", "w", code=1)


# ---- 途中のcommitの鍵、古い手元、質問ごとの答え、公開の記録について加えた決まり ----

def test_keys_after_escapes_and_odd_line_breaks_are_found(gitbox, monkeypatch):
    """JSONやプログラムの中で「\\n」のすぐ後にある鍵、「++」で始まる行の鍵、行の途中の復帰の文字や改ページの後ろの鍵も、pushの前に見つける。ファイルから消した後も見つける。"""
    b, key = gitbox, "sk_live_" + "A1b2" * 6
    monkeypatch.setenv("OWNER_NAME", "山田太郎")
    cases = {"a.json": json.dumps({"memo": "鍵です\n" + key}, ensure_ascii=False), "b.json": json.dumps({"memo": "x\t" + "ghp_" + "a" * 36}), "c.py": 'X = "abc\\n%s"\n' % key, "d.md": "++ " + key + "\n",
             "e.txt": "abc\u2028" + key + "\n", "f.txt": "abc\x0c" + key + "\n", "g.txt": "abc\r" + key + "\n", "h.json": json.dumps({"n": "山田太郎"})}
    for name, text in cases.items():
        (b.root / name).write_bytes(text.encode()), commit(b)
        assert "途中のcommit" in b.run(IN, "keys", "--head", "HEAD", code=1), name
        (b.root / name).unlink(), commit(b)
        assert "途中のcommit" in b.run(IN, "keys", code=1), name
        git(b.root, "reset", "-q", "--hard", "HEAD~2")
    (b.root / "ok.md").write_bytes("--- 前の行\n".encode()), commit(b)
    (b.root / "ok.md").write_bytes(("+++ " + key + "\n").encode()), commit(b)  # 「---」の行を消して「+++」の行を足した差分を、ファイルの見出しと取り違えない
    assert "途中のcommit" in b.run(IN, "keys", "--head", "HEAD", code=1)


def test_stale_branch_cannot_send_to_a_company_that_refused(gitbox, monkeypatch):
    """別の担当が、今後の連絡を断った会社をmainに入れた後は、前のmainから作ったままの手元では、送る前の検査が止まる。取り込むと、断った会社として止まる。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    from test_market import SENDER
    scope_file = "business/b/sales/scope.json"
    b.product(), b.put(scope_file, {"business": "b", "owner_record": "s", "target": "t", "message_pattern": "m", "per_day": 2, "max_discount": 0.1, "min_unit_price": 1000, "tax_rate": 0.1, "tax_included": False, "earliest_delivery_days": 7, "until": "2027-01-31", "sender": SENDER})
    b.decide("s", "営業の範囲", scope_file), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    here = git(b.root, "rev-parse", "HEAD")
    b.run(SA, "refused", "--business", "b", "--company", "青空食堂", "--url", "https://aozora.jp/", "--text", "12月25日に、今後は不要と返信があった")
    commit(b), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q"), git(b.root, "reset", "-q", "--hard", here)
    out = leads(b, lead(), code=1)
    assert "git merge origin/main" in out and "送る前の条件に合っています" not in out
    git(b.root, "merge", "-q", "origin/main")
    assert "どの事業からも送らない" in leads(b, lead(), code=1)


def test_answered_question_can_go_while_another_waits(gitbox, monkeypatch):
    """1つの記録に質問が2つあり、片方にだけ答えがあるとき、答えのあった質問は、CEOの承認の後に進められる。答えのない質問は、待ったまま。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    other = ASK | {"about": "営業の範囲", "target": "business/x/sales/scope.json", "decide": "営業してよいか"}
    b.put(ASK["target"], "{}"), b.put(other["target"], "{}"), start(b, ask=[ASK, other]), checked(b), ceo(b), to(b, "答え待ち")
    b.run(W, "answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--choice", "進める", "--text", "いいよ"), commit(b)
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "待っている"  # 答えの後のCEOの承認が、まだない
    ceo(b), to(b, "答え待ち")
    assert "本人の答えがない質問" in b.run(W, "status", "--id", "a-b", "--to", "決定", code=1)
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "決まった" and ops.owner_state("a-b", "営業の範囲", other["target"])[0] == "待っている"
    b.run(W, "feedback", "--id", "a-b", "--text", "やっぱり違う"), commit(b)
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "待っている"  # 本人の指摘の後は、承認をやり直すまで進めない


def test_target_changed_on_main_after_review_stops_the_question(merge, no_inspection):
    """検品の後に、別のPRで質問の対象が変わってmainに入ったら、取り込んでも、そのままでは質問を送れない。検品が見た中身と違うものを、本人に聞くことになるため。"""
    b, m, run, done = merge
    b.put(ASK["target"], '{"price": "月980円"}'), b.put("business/x/note.md", "a"), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち", code=None)
    mine = git(b.root, "rev-parse", "HEAD")
    git(b.root, "checkout", "-q", "-b", "other", "origin/main"), b.put(ASK["target"], '{"price": "月9,800円"}'), b.put("business/x/note.md", "b"), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main")
    git(b.root, "checkout", "-q", "claude/a-b"), git(b.root, "reset", "-q", "--hard", mine), git(b.root, "fetch", "-q"), git(b.root, "merge", "-q", "origin/main")
    with pytest.raises(Exception, match="承認の後に中身が変わっています.*release.json"):
        run()
    assert not done


def test_facts_can_be_recorded_after_the_next_plan_or_a_stop(merge, no_inspection):
    """公開した事実は、次の公開の計画が先にmainへ入った後でも、実行の後にCEOが中止した後でも、残せる。"""
    b, m, run, done = merge
    release, log = "business/x/release.json", "business/x/released.json"
    goals = [{"name": "利益", "target": 30000, "stop_below": 10000}]
    b.put(release, {"owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31"})
    start(b, ask=[ASK]), checked(b), ceo(b)
    d = b.get("records/a-b.json")
    d["review"]["steps"] += [{"date": "2026-12-20", "who": "本人", "res": "答え", "t": "いいよ", "about": "公開", "target": release, "choice": "進める", "go": True, "asked": ops.ask_print(ASK), "print": ops.fingerprint(b.root / release)}, {"who": "CEO", "res": "承認", "t": "t"}]
    b.put("records/a-b.json", d | {"status": "決定"}), commit(b), land(b, "claude/next")
    b.put(release, {"owner_record": "c-d", "goals": [goals[0] | {"target": 50000}], "decide_by": "2027-06-30"}), commit(b), land(b, "claude/a-b-2")  # 次の公開の計画が、先にmainへ入った
    row = {"date": "2026-12-25", "owner_record": "a-b", "goals": goals, "decide_by": "2027-03-31", "moved": True, "answered": "2026-12-20"}
    b.put(log, [row | {"goals": [goals[0] | {"target": 50000}], "decide_by": "2027-06-30"}])
    with pytest.raises(Exception, match="本人が答えた公開の計画"):
        run()  # 次の計画の目標を、前の答えの公開として残すことはできない
    b.put(log, [row])
    assert run() == 0 and done
    land(b, "claude/a-b-3"), ceo(b, result="中止"), to(b, "中止"), land(b, "claude/a-b-4")  # 公開の後に、CEOが中止した
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}, row | {"date": "2026-12-24"}])
    assert run() == 0  # 中止の前の日に行った公開の事実は、残せる
    b.put(log, [row, {"date": "2026-12-25", "rolled_back": True}, row | {"date": "2026-12-26"}])
    with pytest.raises(Exception):
        run()


def test_stopping_a_work_may_remove_its_target(merge, no_inspection):
    """答えを待っている作業を、CEOの中止で閉じるPRでは、質問の対象のファイルを消せる。ほかの記録が答えを待っている対象は、消せない。"""
    b, m, run, done = merge
    b.put(ASK["target"], '{"a": 1}'), start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), land(b, "claude/a-b-2")
    (b.root / ASK["target"]).unlink(), commit(b)
    with pytest.raises(Exception, match="対象か、質問と一緒に見せた画像か資料が変わっています"):
        run()
    ceo(b, result="中止"), to(b, "中止"), checked(b)  # 中止の後に、残すものと消すものを検品が確かめる
    assert run() == 0 and done


def test_rollback_is_recorded_once_and_for_the_right_release(box, site, monkeypatch, capsys):
    """元に戻した記録の命令を2回動かしても、今も公開中の、1つ前の公開は戻らない。公開の後に書いた next は、全文を出してから、戻した公開の中身で置き換える。"""
    m = load(RE)
    monkeypatch.setattr(m.ops, "ROOT", box.root), monkeypatch.setattr(m, "SPEC", m.SPEC | {"env": {"試験用": "web", "本番": "web"}})
    monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    box.product(stage="予定", next={"stage": "公開中", "can": ["家族と共有する"], "checked_how": "h"})
    first = box.get("business/b/product.json")

    def go(*x, record="r1"):
        box.put(F, plan(look("/ok"), rollback=plan()["rollback"] | {"checks": [look()]}, owner_record=record) | {"env": {"試験用": "http://a", "本番": site}})
        monkeypatch.setattr(sys, "argv", ["release.py", "apply", "--business", "b", *x])
        return m.main()
    assert go() == 0 and go(record="r2") == 0  # 1回目は事実が変わる公開、2回目は事実が変わらない公開
    live = box.get("business/b/product.json")
    assert go("--after-rollback", record="r2") == 0 and box.get("business/b/product.json") == live and [x["owner_record"] for x in m.ops.releases("b")] == ["r1"]
    with pytest.raises(Exception, match="最後の有効な公開は記録「r1」"):
        go("--after-rollback", record="r2")  # 同じ命令をもう一度動かしても、1つ前の公開は戻らない
    assert box.get("business/b/product.json")["stage"] == "公開中" and len(m.ops.releases("b")) == 1
    box.put("business/b/product.json", live | {"next": {"can": ["請求書を自動で送る"], "checked_how": "h2"}})  # 次の公開のために書いた、本人がまだ決めていない中身
    capsys.readouterr()
    assert go("--after-rollback", record="r1") == 0 and "請求書を自動で送る" in capsys.readouterr().out
    assert box.get("business/b/product.json") == first and m.ops.releases("b") == []
    assert go(record="r1") == 0 and box.get("business/b/product.json")["can"] == ["家族と共有する"]  # 公開し直しても、決めていない機能は、今の事実にならない


def test_same_day_goal_change_stops_the_release(box, monkeypatch):
    """公開の質問に答えたのと同じ日に、公開の計画と違う目標を決め直していたら、公開の前の検査が止まる。日付だけでは、どちらが後かが決まらないため。"""
    m = load(RE)
    monkeypatch.setattr(m.ops, "ROOT", box.root), monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    old = [{"name": "登録", "profit": False, "target": 100, "stop_below": 60, "source": "s"}]
    g = "business/b/goals/2026-12-10.json"
    box.put(g, {"business": "b", "date": "2026-12-10", "owner_record": "again", "goals": old, "decide_by": "2027-03-31", "why": "w"})
    box.put("business/b/released.json", [{"date": "2026-10-01", "owner_record": "r1", "goals": old, "decide_by": "2026-12-31", "moved": True}])
    box.product(), box.put(F, plan(decide_by="2027-06-30"))

    def decided(rid, about, target, on):
        box.decide(rid, about, target)
        d = box.get(f"records/{rid}.json")
        d["review"]["steps"][2]["date"] = on
        box.put(f"records/{rid}.json", d)
    for goals_on, release_on, stops in (("2026-12-20", "2026-12-20", True), ("2026-12-21", "2026-12-20", True), ("2026-12-19", "2026-12-20", False)):
        decided("again", "続けるか", g, goals_on), decided("go", "公開", F, release_on)
        pb = m.ops.Problems()
        m.preflight(box.get(F), pb)
        assert any("目標を決め直しています" in e for e in pb.errors) == stops, (goals_on, release_on)


def test_outlook_counts_the_month_of_a_first_day_release(box, monkeypatch):
    """月の1日に公開するなら、その月も1か月分と数える。改善の判定と同じ数え方。"""
    m = load(RE)
    monkeypatch.setattr(m.ops, "ROOT", box.root)
    money = {"profit": 30000, "price": 980, "fee": 0.036, "cost": 30, "keep": 6, "reach": 1100, "buy": 0.1}
    d = {"business": "b", "decide_by": "2027-02-01", "goals": [{"name": "利益", "profit": True, "target": 30000, "stop_below": 1}]}
    for today, stops in (("2027-01-01", False), ("2027-01-02", True)):
        monkeypatch.setenv("AI_COMPANY_KIT_TODAY", today)
        pb = ops.Problems()
        m.expect(d, money, pb)
        assert any("1か月分そろう月がありません" in e for e in pb.errors) == stops, today


def test_discount_refund_ends_with_the_contract(box):
    """値引きの返金をした年払いの契約が終わったら、割った残りも、終わった月にまとめる。終わった月の利益を良く見せず、契約のない月に返金を残さない。"""
    from decimal import Decimal
    m, d = load(FI), box.root / "business/b/finance"
    head = "id,date,type,amount,months,ref,source\n"
    box.put("business/b/finance/2026-01.csv", head + "1,2026-01-05,売上,12000,12,,S\n"), box.put("business/b/finance/2026-02.csv", head + "2,2026-02-10,返金,1100,11,1,S\n"), box.put("business/b/finance/2026-06.csv", head + "3,2026-06-10,返金,6000,0,1,S\n")
    pb = m.ops.Problems()
    left = lambda k: (x := m.spread(d, k, pb))["売上"] - x["返金"]  # noqa: E731
    assert [left(f"2026-{n:02}") for n in (5, 6, 7, 12)] == [Decimal(900), Decimal(300), Decimal(0), Decimal(0)] and not pb.errors
    assert sum(left(f"2026-{n:02}") for n in range(1, 13)) == 12000 - 1100 - 6000


def test_new_stops_when_the_work_was_restarted_on_a_numbered_branch(gitbox):
    """鍵のためにブランチを作り直した後は、作業の続きが claude/<id>-2 にある。同じidで新しく始めようとすると止まる。別の作業（idが <id>-2）のブランチとは取り違えない。"""
    b = gitbox
    o = b.put("../o.json", {"text": "t\n完了の条件\n1. c", "conditions": ["c"]})
    new = lambda rid, code: b.run(W, "new", "--id", rid, "--group", "g", "--title", "t", "--by", "b", "--order", o, code=code)  # noqa: E731
    git(b.root, "checkout", "-q", "-b", "claude/x-y-2", "main"), start(b, "x-y-2"), git(b.root, "push", "-q", "origin", "claude/x-y-2")  # 別の作業 x-y-2
    git(b.root, "checkout", "-q", "-b", "claude/a-b-2", "main"), start(b), git(b.root, "push", "-q", "origin", "claude/a-b-2")  # 作業 a-b を作り直したブランチ
    git(b.root, "checkout", "-q", "-b", "claude/fresh", "main")
    assert "続きが、リモートの claude/a-b-2" in new("a-b", 2)
    new("x-y", 0)


def test_push_guard_is_placed_by_the_first_command(gitbox, tmp_path):
    """pushの前の仕掛けが環境になければ、記録を始める命令が自分で置く。置けないときは、記録を作らず、作業を始めさせない。入っていないと、鍵の入ったcommitも、mainへの直接のpushも止まらない。"""
    b = gitbox
    b.run(W, "order", "--in", b.put("../order-n.txt", "調べてください。\n\n完了の条件\n1. c1\n"), "--out", b.root.parent / "order-n.json")
    new = ("new", "--id", "n", "--group", "g", "--title", "t", "--by", "調査", "--order", b.root.parent / "order-n.json")
    b.env = {"GIT_CONFIG_VALUE_0": str(b.root / "none")}  # フックの置き場所が別に決まっていて、そこに pre-push がない環境
    out = b.run(W, *new, code=2)
    assert "pre-push" in out and "CEOへ報告" in out and not (b.root / "records/n.json").exists()
    home = tmp_path / "home"
    home.mkdir()
    b.env = {"GIT_CONFIG_COUNT": "0", "HOME": str(home), "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"), "GIT_CONFIG_NOSYSTEM": "1"}  # フックの置き場所が、決まっていない環境。全体の設定のファイルも、試し用にする
    b.run(W, *new)
    hook = home / ".config/ai-company-kit/githooks/pre-push"
    assert (b.root / "records/n.json").exists() and hook.is_file() and os.access(hook, os.X_OK)
    assert str(SKILLS / "inspection/scripts/inspection.py") in hook.read_text() and "@INSPECTION@" not in hook.read_text()
    assert subprocess.run(["git", "config", "--global", "core.hooksPath"], capture_output=True, text=True, env=os.environ | b.env).stdout.strip() == str(hook.parent)
    git(b.root, "add", "-A"), git(b.root, "commit", "-qm", "n")
    r = subprocess.run(["git", "-C", str(b.root), "push", "origin", "HEAD:main"], capture_output=True, text=True, env=os.environ | b.env | {"AI_COMPANY_KIT_ROOT": str(b.root)})
    assert r.returncode != 0 and "mainへの直接pushはできません" in r.stderr  # 置いた仕掛けが、実際のpushで働く
    hook.write_text("#!/bin/sh\nexit 0\n")  # プラグインが新しくなって、場所が変わったときと同じ、古い中身
    assert "入っています" in b.run(IN, "guard") and "inspection.py" in hook.read_text()  # 置き直す
    b.env = None
    assert "環境の側で入っています" in b.run(IN, "guard")  # 環境の側で入れた仕掛けは、書き換えない


def test_main_is_fetched_before_running(gitbox, box, monkeypatch):
    """実行の前の検査は、mainの最新を自分で取りに行く。担当が取りに行くのを忘れても、本人の取り消しを見落とさない。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    b.put(ASK["target"], "{}"), start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち")
    args = ("answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--text", "いいよ")
    b.run(W, *args, "--choice", "進める"), commit(b), ceo(b), to(b, "決定")
    here, seen = git(b.root, "rev-parse", "HEAD"), git(b.root, "rev-parse", "origin/main")
    assert ops.owner_decided("a-b", "公開", ASK["target"], ops.Problems(), "本人の答え")
    b.run(W, *args, "--choice", "やめる"), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main")
    git(b.root, "update-ref", "refs/remotes/origin/main", seen), git(b.root, "reset", "-q", "--hard", here)  # 取り消しがGitHubに入った後に、一度も取りに行っていない手元
    assert ops.owner_decided("a-b", "公開", ASK["target"], pb := ops.Problems(), "本人の答え") is False and "git merge origin/main" in pb.errors[0]
    git(b.root, "remote", "set-url", "origin", str(b.root.parent / "gone.git"))  # GitHubにつながらない
    with pytest.raises(ops.OpsError, match="mainの最新を取得できません"):
        ops.owner_decided("a-b", "公開", ASK["target"], ops.Problems(), "本人の答え")
    monkeypatch.setattr(ops, "ROOT", box.root / "plain")  # GitHubにつないでいない置き場所
    (box.root / "plain").mkdir()
    assert ops.behind_main() is False

# ---- 記録を書く場所は、印のファイルで探す


def where(cwd, **env):
    """その場所で部品を読み込んだときの、記録の場所。"""
    lib = Path(SKILLS).parent / "lib"
    base = {k: v for k, v in os.environ.items() if k != "AI_COMPANY_KIT_ROOT"} | env
    return subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(lib)!r}); import ops; print(ops.ROOT)"], capture_output=True, text=True, env=base, cwd=cwd)


def test_data_root_is_found_by_the_mark(tmp_path):
    """記録を書く場所は、今いる場所か上のフォルダ、今いるフォルダの直下、今いるリポジトリの隣の順に、印のファイルで探す。なければ止まる。2つあれば、取り違えないように止まる。"""
    data, shop, other = tmp_path / "data", tmp_path / "shop", tmp_path / "other"
    for d in (data / "records", shop / "src", shop / ".git", other):
        d.mkdir(parents=True)
    r = where(shop)
    assert r.returncode == 2 and "記録のリポジトリが見つかりません" in r.stderr and "最初の設定" in r.stderr
    (data / ops.DATA_MARK).write_text("")
    for cwd in (data, data / "records", tmp_path, shop, shop / "src"):  # 記録のリポジトリの中、リポジトリを並べたフォルダ、事業のリポジトリの中
        assert where(cwd).stdout.strip() == str(data), cwd
    (tmp_path / "data2").mkdir(), (tmp_path / "data2" / ops.DATA_MARK).write_text("")
    r = where(shop)
    assert r.returncode == 2 and "2つ以上" in r.stderr and "AI_COMPANY_KIT_ROOT" in r.stderr
    assert where(data).stdout.strip() == str(data)  # 中にいるときは、迷わない
    assert where(shop, AI_COMPANY_KIT_ROOT=str(other)).stdout.strip() == str(other)


def test_template_of_the_plugin_is_not_taken_for_records(tmp_path):
    """プラグインのリポジトリの中で動かしても、ひな形（template/）を、記録の場所と取り違えない。"""
    kit = tmp_path / "kit"
    for d in (kit / ".claude-plugin", kit / "template", kit / ".git"):
        d.mkdir(parents=True)
    (kit / "template" / ops.DATA_MARK).write_text("")
    r = where(kit)
    assert r.returncode == 2 and "見つかりません" in r.stderr


def test_record_is_not_written_without_a_record_repository(tmp_path):
    """記録のリポジトリがない場所で、作業の記録を作る命令を動かしても、ファイルができない。"""
    code = tmp_path / "code"
    code.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "AI_COMPANY_KIT_ROOT"}
    r = subprocess.run([sys.executable, str(SKILLS / W), "new", "--id", "x", "--group", "g", "--title", "t", "--by", "b", "--order", "o.json"], capture_output=True, text=True, env=env, cwd=code)
    assert r.returncode != 0 and "記録は書いていません" in r.stderr and not list(code.iterdir())


def test_other_repositories_are_checked_as_products(shop):
    """記録のリポジトリのほかのリポジトリは、どれも事業のリポジトリとして、コードの検査を受ける。承認がそろえば、担当がマージできる。"""
    b, run, r = shop
    start(b), approve(b, r), to(b, "決定")
    git(b.root, "push", "-q", "-u", "origin", "HEAD")
    out = b.run(IN, "run", "--base", "origin/main", "--repo", r, code=None)
    assert "鍵と個人情報（事業のリポジトリ）" in out and "コードの検査" in out


def test_commits_to_a_public_repository_must_hide_the_address(gitbox):
    """印のファイルのあるリポジトリでは、名義がGitHubの隠す用のアドレスでないcommitを、pushの前に止める。アドレスは出さない。"""
    b = gitbox
    assert "見つかりません" in b.run(IN, "keys")  # 印がなければ、名義は調べない
    b.put(ops.NOREPLY_MARK, ""), commit(b)
    out = b.run(IN, "keys", code=1)
    assert "名義のメールアドレスが" in out and "t@t.invalid" not in out
    assert "名義のメールアドレスが" in b.run(IN, "keys", "--head", "HEAD", code=1)
    git(b.root, "reset", "-q", "--soft", "main")
    hidden = os.environ | {f"GIT_{k}_EMAIL": "1+me@users.noreply.github.com" for k in ("AUTHOR", "COMMITTER")} | {f"GIT_{k}_NAME": "me" for k in ("AUTHOR", "COMMITTER")}
    subprocess.run(["git", "-C", str(b.root), "commit", "-q", "-m", "a"], check=True, env=hidden)
    assert "見つかりません" in b.run(IN, "keys") and "見つかりません" in b.run(IN, "keys", "--head", "HEAD")


GH = """#!/bin/sh
if [ "$2" = "user" ]; then echo '%s'; else echo '%s'; fi
"""


def test_identity_is_switched_to_the_hidden_address(gitbox, tmp_path):
    """名義は、GitHubにつないでいる本人の番号と名前で作る。リポジトリの持ち主が組織でも、組織のアドレスにしない。"""
    b, gh = gitbox, tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    org = '{"owner": {"id": 9, "login": "team", "type": "Organization"}, "permissions": {"push": true}}'
    gh.write_text(GH % ('{"id": 123, "login": "me"}', org)), gh.chmod(0o755)
    b.env = {"PATH": f"{gh.parent}:{os.environ['PATH']}"}
    assert "隠す用のアドレスにしました" in b.run(IN, "identity", "--repo", b.root)
    assert git(b.root, "config", "--local", "user.email") == "123+me@users.noreply.github.com"
    assert "すでに" in b.run(IN, "identity", "--repo", b.root)
    git(b.root, "config", "--local", "--unset", "user.email")
    gh.write_text(GH % ("{}", org))
    assert "本人の番号と名前を読めませんでした" in b.run(IN, "identity", "--repo", b.root, code=2)  # 本人を読めず、持ち主が組織なら、組織のアドレスにせずに止まる
    gh.write_text(GH % ("{}", '{"owner": {"id": 5, "login": "solo", "type": "User"}, "permissions": {"push": true}}'))
    assert "隠す用のアドレスにしました" in b.run(IN, "identity", "--repo", b.root) and git(b.root, "config", "--local", "user.email") == "5+solo@users.noreply.github.com"
    git(b.root, "config", "--local", "--unset", "user.email")
    gh.write_text("#!/bin/sh\nexit 1\n")
    assert "読めませんでした" in b.run(IN, "identity", "--repo", b.root, code=2) and "--repo に" in b.run(IN, "identity", code=2)


def test_identity_stops_at_a_repository_of_someone_else(gitbox, tmp_path):
    """書き込む権限のないリポジトリでは、名義を切り替える前に止まる。名義がすでに隠す用でも止まる。"""
    b, gh = gitbox, tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text(GH % ('{"id": 123, "login": "me"}', '{"owner": {"id": 1, "login": "author", "type": "User"}, "permissions": {"push": false, "pull": true}}')), gh.chmod(0o755)
    b.env = {"PATH": f"{gh.parent}:{os.environ['PATH']}"}
    for mail in ("", "123+me@users.noreply.github.com"):
        if mail:
            git(b.root, "config", "user.email", mail)
        out = b.run(IN, "identity", "--repo", b.root, code=2)
        assert "書き込む権限がありません" in out and "本人のアカウントのリポジトリか" in out
    gh.write_text(GH % ('{"id": 123, "login": "me"}', '{"owner": {"id": 1, "login": "author", "type": "User"}}'))
    assert "書き込む権限がありません" in b.run(IN, "identity", "--repo", b.root, code=2)  # 権限が読めないときも、進めない


def test_page_link_is_empty_until_the_page_exists(box, monkeypatch):
    m = load(W)
    monkeypatch.setattr(m.ops, "ROOT", box.root)
    box.put("records/page.json", {"url": ""})
    assert m.page_link("a") == ""
    box.put("records/page.json", {"url": "https://x"})
    assert m.page_link("a") == "https://x#a"
