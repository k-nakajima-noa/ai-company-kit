"""まれにしか通らない所。ひな形を作る命令、渡し方の誤り、書き方の誤りの1つずつ。

どの検査も、一度は実際に止まることをここで確かめる。動かしたことのない検査は、壊れていても気づけないため。
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import ops
import pytest
from conftest import SKILLS, commit, git, load, split
# ruff: noqa: F401, F811
# 下の import には、名前だけで使う準備の部品が入っている
from test_business import PLAN, STUDY, ideas, make, research
from test_manage import FACT, ROWS, improve, legal, month, result, row, usage
from test_market import TEXT, answer, answer_to, case_of, check, lead, leads, post, sales, scope, take, desk
from test_product import DESIGN, F, REQ, docs, get, look, op, plan, ready, repo, site
from test_work import ASK, ceo, checked, inspect, start, to

W = "work-record/scripts/record.py"
AU, BA, VE, FI, ID, IM, IN = "automation/scripts/automation.py", "batch-work/scripts/batch.py", "build/scripts/verify.py", "finance/scripts/finance.py", "ideas/scripts/ideas.py", "improve/scripts/improve.py", "inspection/scripts/inspection.py"
LE, PO, DE, RE, RS = "legal/scripts/legal.py", "marketing/scripts/posts.py", "product-design/scripts/design.py", "release/scripts/release.py", "research/scripts/research.py"
RU, SA, SU, VA, PE, PR, PA = "rule-fix/scripts/rules.py", "sales/scripts/sales.py", "support/scripts/support.py", "validate/scripts/validation.py", "work-record/scripts/permission.py", "work-record/scripts/pr.py", "work-record/scripts/page.py"


# ---- ひな形を作る命令 ----

@pytest.mark.parametrize("script, args, made", [
    (FI, "new --business b --month 2026-12", "business/b/finance/2026-12.json"), (FI, "new-usage --business b", "business/b/finance/usage.json"), (ID, "new --id a --research r", "business/ideas/a.json"),
    (IM, "new --business b --date 2026-12-25", "business/b/results/2026-12-25.json"), (LE, "new --business b", "business/b/legal.json"), (PO, "new-scope --business b --medium X", "business/b/marketing/scope-x.json"),
    (PO, "new-posts --business b --name a", "business/b/marketing/posts-a.json"), (RE, "new --business b", "business/b/release.json"), (RE, "product --business b", "business/b/product.json"), (SA, "new-scope --business b", "business/b/sales/scope.json"),
    (SA, "new-leads --business b --name a", "dist/b/leads-a.json"), (SA, "new-quote --business b --name a", "business/b/sales/quote-a.json"), (SU, "new-scope --business b", "business/b/support/scope.json"),
])
def test_every_template_is_made_once(box, script, args, made):
    box.run(script, *args.split())
    box.get(made)
    assert "すでに" in box.run(script, *args.split(), code=2)  # 書いたものを、ひな形で消さない


def test_templates_do_not_pass_as_they_are(box):
    """ひな形のままでは、どの検査も通らない。"""
    for new, chk in ((f"{ID} new --id a --research r", f"{ID} check --id a"), (f"{RE} new --business b", f"{RE} check --business b"), (f"{SA} new-scope --business b", f"{SA} scope --business b"), (f"{SU} new-scope --business b", f"{SU} scope --business b"),
                     (f"{PO} new-scope --business b --medium X", f"{PO} scope --business b --medium X"), (f"{IM} new --business b --date 2026-12-25", f"{IM} check --business b --date 2026-12-25"), (f"{FI} new --business b --month 2026-12", f"{FI} month --business b --month 2026-12")):
        box.run(*new.split())
        assert "要修正" in box.run(*chk.split(), code=1), chk
    assert '"why_now"' in box.run(PE, "--template")


def test_improve_template_copies_decided_goals(box):
    box.put("business/b/released.json", [{"date": "2026-11-03", "owner_record": "rel", "goals": [{"name": "登録", "profit": False, "target": 10, "stop_below": 3, "source": "s"}], "decide_by": "2027-03-31"}])
    box.run(IM, "new", "--business", "b", "--date", "2026-12-25")
    d = box.get("business/b/results/2026-12-25.json")
    assert d["released"] == "2026-11-03" and d["goals"][0]["target"] == 10 and d["goals"][0]["actual"] is None and d["decide_by"] == "2027-03-31"


# ---- 渡し方の誤り ----

@pytest.mark.parametrize("script, args, message", [
    (AU, "new", "--op"), (BA, "split --out w", "--items"), (BA, "merge --out w", "--to"), (BA, "check --out w", "part-*.json がありません"), (ID, "new --id a", "--research"), (IM, "need", "--before"), (IM, "need --before 0.5 --after 0.5", "違う数"),
    (IM, "check --business b --date 12月", "2026-12-25 の形"), (IN, "template", "--id と --out"), (IN, "verdict", "--input"), (IN, "run --files /etc/hosts", "このリポジトリの中"), (IN, "run --base none", "git merge-base"), (LE, "page --business b", "--kind"),
    (PO, "new-scope --business b --medium Ameba", "--medium"), (PO, "scope --business b --medium Ameba", "--medium"), (PO, "new-posts --business b", "--name"), (PO, "split --business b", "--posts か --name"), (PO, "check --business b", "--posts"), (DE, "api --openapi a.yaml", "JSONの契約"), (DE, "check --docs none", "フォルダがありません"),
    (RS, "new --id a", "--question"), (RU, "uses", "--word"), (SA, "scope", "--business"), (SA, "new-leads --business b", "--name"), (SA, "split --business b", "--leads か"), (SA, "leads --business b", "--leads か"), (SA, "replied --business b --company A", "送った記録に"), (SA, "restart --business b", "--text"),
    (SU, "intake", "--in、--out、--names"), (SU, "scope", "--business"), (SU, "reply", "--case"), (PE, "", "--input か --template"), (W, "new --id Bad_Name --group g --title t --by b --order o", "英小文字"), (W, "new --id a", "足りない指定"), (W, "order --in none.txt --out o", "ファイルがありません"), (FI, "month --business b --month 12", "2026-12 の形"),
    (VA, "rate --profit 0 --price 1 --fee 0 --cost 0 --keep 1 --reach 1 --buy 1", "0より大きい"), (VE, "diff --repo none", "git"),
])
def test_usage_errors_are_explained(box, script, args, message):
    assert message in box.run(script, *args.split(), code=2)


def test_usage_errors_with_files(box, desk):
    take(desk, "一覧が空です。")
    f = case_of(desk)
    for a in ("known", "log", "reply"):
        assert "--business" in box.run(SU, a, "--case", f, "--reply", f, code=2) or a == "reply"
    assert "--reply" in box.run(SU, "split", "--case", f, code=2)
    box.put("docs/INDEX.md", "x")
    assert "フォルダがありません" in box.run(DE, "trace", "--docs", "docs", "--tests", "none", code=2)
    make(box)
    assert "--date" in box.run(VA, "start", "--business", "m", "--date", "きょう", "--url", "https://a.jp/", code=2)
    for a in (["--stop", "0.02", "--days", "1"],):
        assert "--days は2以上" in box.run(VA, "new", "--business", "n", "--id", "H1", "--idea", "i", "--text", "t", "--event", "e", "--profit", "30000", "--price", "980", "--fee", "0.036", "--cost", "30", "--keep", "6", "--reach", "1100", "--buy", "0.1", *a, "--record", "r", code=2)


@pytest.mark.parametrize("script, path, args, key", [(ID, "business/ideas/a.json", "check --id a", "id"), (RS, "business/research/a.json", "check --id a", "id"), (IM, "business/b/results/2026-12-25.json", "check --business b --date 2026-12-25", "business"), (RE, F, "check --business b", "business"), (LE, "business/b/legal.json", "check --business b", "business"), (VA, "business/b/validation.json", "check --business b", "business")])
def test_records_of_another_business_are_refused(box, script, path, args, key):
    box.put(path, {key: "zz"})
    assert "別の記録" in box.run(script, *args.split(), code=2)
    box.put(path, [])
    assert "項目の集まり" in box.run(script, *args.split(), code=2)


# ---- 共通の部品 ----

def test_long_lines_do_not_stall():
    """1行が長いファイル（圧縮したプログラムなど）で、検査が終わらなくなった。"""
    t = time.monotonic()
    for x in ("あ", "a1", "1", "a.", "- "):
        ops.find_secrets(x * 200_000), ops.hide(x * 200_000), ops._CLAIMS.search(x * 200_000)
    assert time.monotonic() - t < 20
    key = "sk_live_" + "a" * 24
    assert ops.guess_secrets("x" * 100_000 + f" my_api_key_for_shop = '{'q1' * 10}'") and ops.find_secrets("x" * 100_000 + "あ" + key)


def test_shared_parts(tmp_path):
    assert ops.binom_cdf(-1, 10, 0.5) == 0
    with pytest.raises(ops.OpsError, match="合いません"):
        ops.interval(5, 3)
    with pytest.raises(ops.OpsError, match="使えません"):
        ops.fill_owner("{{年齢}}")
    f = tmp_path / "a.txt"
    f.write_text("a")
    assert len(ops.fingerprint(f)) == 16
    pb = ops.Problems()
    ops.match_sentences("w", "\n".join(f"文{i}です。" for i in "あいうえおかき"), [{"s": f"文{i}です。"} for i in "あいうえおかき"], ["A"], pb)
    assert "ほかに2文" in pb.errors[-1]
    assert not ops.check([], {"a": "text"}, "w", pb)


# ---- 自動化 ----

def test_automation_edges(box):
    box.put("knowledge/automation.json", [])
    assert "操作" in box.run(AU, "check", code=None)
    box.put("knowledge/automation.json", [row(), row()])
    assert "同じ操作が2行" in box.run(AU, "check", code=1)
    box.put("knowledge/automation.json", [row(limits=FACT | {"source": "たぶん"})])
    assert "資料のアドレス" in box.run(AU, "check", code=1)
    box.put("knowledge/automation.json", [row(checked="2026-10-01")])
    assert "日を過ぎた" in box.run(AU, "stale")
    assert "| Xへの投稿 |" in box.run(AU, "show") and "--ops" in box.run(AU, "cover", code=2)
    box.put("knowledge/automation.json", [{"op": "x"}])
    box.run(AU, "cover", "--ops", box.put("o.json", [{"op": "x", "per_month": 1, "minutes": 1}]), code=1)
    box.run(AU, "cover", "--ops", box.put("o.json", [{"op": "x"}]), code=1)


# ---- 単純作業 ----

def test_batch_edges(box):
    i = lambda *k: box.put("i.json", [{"key": x, "input": x} for x in k])  # noqa: E731
    assert "重なっています" in box.run(BA, "split", "--items", i("a", "a"), "--out", "w", code=1)
    box.run(BA, "split", "--items", i("a", "b"), "--size", "1", "--out", "w")
    assert "--result" in box.run(BA, "redo", "--out", "w", code=2)
    assert "頼んでいない" in box.run(BA, "redo", "--out", "w", "--result", box.put("r.json", [{"key": "zz"}]), code=2)
    box.run(BA, "redo", "--out", "w", "--result", box.put("r.json", [{"key": "a", "seen": "a", "output": "x", "skipped": ""}]))
    assert "結果のファイルがありません" in box.run(BA, "check", "--out", "w", code=1)
    box.put("w/result-002.json", {})
    assert "一覧（[]）で" in box.run(BA, "check", "--out", "w", code=1)


def test_batch_warns_when_answers_look_unread(box):
    box.run(BA, "split", "--items", box.put("i.json", [{"key": f"k{n}", "input": f"文{n}"} for n in range(10)]), "--size", "10", "--out", "w")
    assert "新しい作業フォルダ" in box.run(BA, "split", "--items", "i.json", "--out", "w", code=2)
    rows = lambda out: [{"key": f"k{n}", "seen": f"文{n}", "output": out(n), "skipped": "" if out(n) else "読めない"} for n in range(10)]  # noqa: E731
    box.put("w/result-001.json", rows(lambda n: "同じ"))
    assert "10件が同じ結果" in box.run(BA, "check", "--out", "w")
    box.put("w/result-001.json", rows(lambda n: str(n) if n < 4 else ""))
    assert "6件が処理されていません" in box.run(BA, "check", "--out", "w", code=1)
    box.put("w/result-001.json", rows(str) + rows(str)[:1])
    assert "「k0」の結果が2件あります" in box.run(BA, "check", "--out", "w", code=1)


# ---- お金 ----

def test_finance_edges(box):
    ok = {"売上": (2960, 2), "返金": (980, 1), "手数料": (71, 1)}
    assert "種類で分けて" in month(box, ["1,2026-12-01,返金,-980,1,S"], 1, 返金=(980, 1))
    assert "種類は" in month(box, ["1,2026-12-01,寄付,980,1,,S"], 1)
    assert "ファイルの名前" in month(box, ROWS, 1, control={"month": "2026-11"}, **ok)
    box.put("business/b/finance/usage.json", [])
    assert "1件以上" in box.run(FI, "free-tier", "--business", "b", code=2)
    box.put("business/b/finance/usage.json", [{"service": "R2"}, usage([("2026-12-25", 1)])])
    assert "増え方は分からない" in box.run(FI, "free-tier", "--business", "b", code=1)


# ---- 案出し、調査 ----

@pytest.mark.parametrize("change, message, code", [
    (lambda d: d["ideas"][3].update(name="案4"), "同じ名前の案", 1), (lambda d: d["ideas"][0].update(reach_month=500000), "見る見込みです", 0), (lambda d: d["ideas"][0]["rivals"][0].update(checked="2027-01-01"), "確認日が未来", 1),
    (lambda d: d["ideas"][0].update(buy_rate=0), "割合が0です", 1), (lambda d: d["ideas"][0].update(buy_rate=0.5), "高すぎないか", 0), (lambda d: [d["ideas"][0]["answers"][k].update(answer="まだ分からない") for k in ("reach", "testable")], "数だけ", 1),
    (lambda d: [x.update(decision="候補にする", **{k: d["ideas"][0][k] for k in ("review", "to_check", "rivals")}) for x in d["ideas"][:6]], "5件以内", 1),
])
def test_ideas_edges(box, change, message, code):
    box.put("business/research/a.json", STUDY)
    d = ideas()
    change(d)
    box.put("business/ideas/i.json", d)
    assert message in box.run(ID, "check", "--id", "i", code=code)


@pytest.mark.parametrize("change, message, code", [
    (lambda d: d["sources"][1].update(id="S1"), "idが重なって", 1), (lambda d: d["conclusions"][0].update(sources=[]), "根拠の資料がありません", 1), (lambda d: d["problems"][0].update(pay_kind="時間だけ"), "まだ分からない", 0), (lambda d: d["problems"][0].update(reason="不明"), "理由が不明", None),
    (lambda d: d["budget"].update(source="なし"), "払える額", None), (lambda d: d["conclusions"][0].update(text="多くの店が困っている"), "対象と調べ方が分かる統計", 0), (lambda d: d["sources"][0].update(url="https://qa.example.jp/1"), "見本", 0),
])
def test_research_edges(box, change, message, code):
    d = research()
    change(d)
    box.put("business/research/a.json", d)
    assert message in box.run(RS, "check", "--id", "a", code=code)


def test_research_stop_reason_and_hosts(box):
    box.put("business/research/a.json", research() | {"stop": {"why": "依頼文に量の上限がある", "detail": "20ページまで"}})
    box.run(RS, "report", "--id", "a")
    assert "依頼文に量の上限がある。20ページまで" in (box.root / "business/research/a.md").read_text()
    assert "開いていない資料はありません" in box.run(RS, "hosts", "--id", "a")


# ---- 改善 ----

@pytest.mark.parametrize("kw, message", [
    ({"date": "2026-12-24"}, "ファイルの名前"), ({"goals": [result()["goals"][0] | {"stop_below": 20}]}, "目標より小さく"), ({"profit": result()["profit"] * 2}, "同じ月が2回"), ({"steps": [result()["steps"][0] | {"pass": 2000}]}, "超えています"),
])
def test_improve_edges(box, kw, message):
    assert message in improve(box, 1, **kw)


def test_improve_change_edges(box):
    from test_manage import change
    assert "件数が合いません" in improve(box, 1, changes=[change((30, 0), (60, 1000))])
    assert "悪くなっています" in improve(box, 1, changes=[change((30, 1000), (60, 1000), expected=0.01)])
    improve(box, released="2026-12-01", profit=[{"month": "2026-12", "amount": -5, "days": 3}])
    assert "1か月分そろった月がない" in (box.root / "business/b/results/2026-12-25.md").read_text()
    improve(box, changes=[change((68, 683), (0, 400)), change((30, 1000), (60, 1000), good="下がるほど良い", planned=0.06, expected=0.03)])


# ---- 需要の確認 ----

@pytest.mark.parametrize("change, message, code", [
    (lambda d: d["hypotheses"].append(d["hypotheses"][0]), "id が重なって", 1), (lambda d: d["hypotheses"][0].update(days=1), "2以上", 1), (lambda d: d["rivals"][0].update(source="https://example.com/a"), "見本用", 1), (lambda d: d["rivals"][0].update(checked="2027-01-01"), "未来", 1), (lambda d: d.update(second_try="X"), "別の集め方", 1),
])
def test_validation_edges(box, change, message, code):
    d = make(box, answered=False)
    change(d)
    box.put(PLAN, d)
    assert message in box.run(VA, "check", "--business", "m", code=code)


def test_validation_tally_edges(box):
    from test_business import events
    make(box)
    out = box.run(VA, *events(box, 3, 0, extra="2026-12-20T10:00:00,n1,visit,X,iPhone\n2026-12-20T10:00:00+09:00,n2,signup,X,iPhone"))
    assert "時差の表示がない" in out and "ページを見た記録がない" in out
    late = "2026-12-21T10:00:00+09:00,v1,visit,X,iPhone\n2026-12-22T10:00:00+09:00,v2,visit,X,iPhone\n" + "\n".join(f"2026-12-22T10:00:00+09:00,u{i},signup,X,iPhone" for i in range(6))
    assert "2026-12-22 に集中" in box.run(VA, *events(box, 40, 0, extra=late))
    assert "見てもらう人数：226人" in box.run(VA, "design", "--stop", "0.02", "--go", "0.05")
    assert "2つの登録率の差を広げて" in box.run(VA, "design", "--stop", "0.05", "--go", "0.051", code=2)
    assert "空です" in box.run(VA, *events(box, 1, 0, extra="2026-12-20T10:00:00+09:00,,visit,X,iPhone"), code=2)


def test_page_edges(box):
    from test_business import GOOD, page
    make(box), box.product("m", stage="予定")
    assert "登録のフォームがありません" in page(box, GOOD.replace("<form data-signup>", "<div>").replace("</form>", "</div>"), 1)
    assert "載せてよいものか" in page(box, GOOD.replace("説明", "お電話は090-1234-5678へ。"), None)
    assert "判断に使わない項目" in page(box, GOOD.replace("</form>", '<input name="a"><input name="b"><input name="c"></form>'), None)
    box.run(VA, "page", "--business", "m", "--html", box.put("q.html", GOOD), "--split")
    assert all(x["kind"] == "" for x in box.get("q.sentences.json")["sentences"])


# ---- 投稿 ----

def test_post_edges(scope):
    n = load(PO).length
    assert (n("a😀☀", "utf16"), n("a😀☀", "threads"), n("a😀☀", "plain")) == (4, 8, 3)
    kinds = {v["count"] for v in json.loads((SKILLS / "marketing/references/limits.json").read_text()).values()}
    assert kinds <= {"x", "utf16", "threads", "plain"}  # 知らない数え方は、ふつうの字数として数えてしまう
    assert "使えない文字" in check(scope, post(medium="YouTube", title="t<a>", kinds={"t<a>": ("事実を伝える文ではない", "x")}), code=1)
    assert "at は" in check(scope, post(at="あした"), code=1)
    out = check(scope, post(text=TEXT + "速い、安い、うまい。連絡は a@kakei.jp へ。"), code=None)
    assert "3つ並べ" in out and "メールアドレスが入って" in out
    check(scope, code=2)
    for m, lim in (("Threads", 500), ("YouTube", 5000), ("Instagram", 2200)):  # 媒体ごとの上限が、その媒体の投稿に使われる
        assert f"上限の{lim}を超えて" in check(scope, post(medium=m, title="t", text=TEXT + "あ" * lim), code=1), m
    f = "business/b/marketing/scope-x.json"
    d = scope.get(f) | {"business": "zz"}
    scope.put(f, d), scope.decide(d["owner_record"], "媒体と投稿の範囲", f)
    assert "場所と名前に合わせ" in check(scope, post(), code=1)


def test_article_edges(scope):
    meta = {"title": "短い", "at": "2026-12-26T09:00+09:00", "description": "短い", "reader": "r", "query": "q", "only_here": "o", "promotion": "宣伝ではない", "sentences": []}
    scope.put("business/b/marketing/article-a.json", meta)
    scope.put("business/b/marketing/article-a.md", "# 別の題名\n\n## 神アプリの話\n\n本文です。\n\n## 確かめた資料\n\n- [国税庁](https://www.nta.go.jp/a)\n")
    scope.run(PO, "split", "--business", "b", "--name", "a")
    out = scope.run(PO, "article", "--business", "b", "--name", "a", code=1)
    assert all(x in out for x in ("1行目を「# 題名」", "短すぎて", "中身が分かる長さ", "2つ以上必要", "使わないと決めた言葉"))


# ---- 営業、問い合わせ ----

def test_sales_edges(sales):
    assert "1件以上" in leads(sales, code=2)
    assert "要修正" in leads(sales, {"company": "A"}, code=1)
    assert "reply_proof" in leads(sales, answer_to(reply_proof=""), code=1)
    f = "business/b/sales/scope.json"
    q = {"customer": "A", "date": "2026-12-25", "valid_days": 30, "delivery_days": 10, "billing": "月額", "months": 0, "payment": "銀行振込", "discount": 0, "lines": [{"item": "x", "quantity": 1, "unit_price": 11000}], "answered": [], "not_included": ["保守"], "sentences": split("x")}
    old = sales.get(f)
    sales.put(f, old | {"tax_included": True}), sales.decide("s", "営業の範囲", f)
    out = sales.run(SA, "quote", "--business", "b", "--input", sales.put("q.json", q | {"months": 12}))
    assert "ご質問への答え" not in out  # 質問がなければ、見出しも出さない
    assert "うち消費税（10%）：1,000円" in out and "合計（1か月分）：11,000円（税込み）" in out and "12か月の合計：132,000円" in out
    assert "契約の月数" in sales.run(SA, "quote", "--business", "b", "--input", sales.put("q.json", q), code=1)
    sales.put(f, old), sales.decide("s", "営業の範囲", f)
    x = lead()
    x["message"] = x["message"].replace("青空食堂", "御社")
    x["sentences"] = split(f"s\n{x['message']}", **{"写真から一覧": ("商品の事実", "領収書の写真から一覧を作る")})
    assert "会社の名前がありません" in leads(sales, x, code=1)
    d = sales.get(f) | {"until": "2026-12-01"}
    sales.put(f, d), sales.decide("s", "営業の範囲", f)
    assert "過ぎています" in leads(sales, lead(), code=1)


def test_support_edges(desk):
    take(desk, "一覧が空です。")
    out = answer(desk, reply="鍵は sk_live_" + "a" * 24 + " です。連絡は a@kakei.jp へ。表示の不具合です。", code=1)
    assert "Stripeの鍵" in out and "窓口の連絡先" in out and "a" * 20 not in out
    assert "長すぎて" in answer(desk, reply="表示の不具合です。")
    box, d = desk
    box.run(SU, "split", "--case", case_of(desk), "--reply", d / "r.txt")


# ---- 設計 ----

@pytest.mark.parametrize("old, new, message", [
    ("- [1.1.1]", "-", "番号を付けて"), ("- [1.1.1]", "- [1.1.1] 同じ番号の文を、もう1つ書いた行。\n- [1.1.1]", "同じ番号の要件"),
])
def test_design_requirement_edges(box, old, new, message):
    docs(box, req=REQ.replace(old, new, 1))
    assert message in box.run(DE, "check", "--docs", "docs", code=1)


def test_design_edges(box):
    docs(box)
    line = next(x for x in DESIGN.splitlines() if x.startswith("| 3.1 |"))
    err = next(x for x in DESIGN.splitlines() if x.startswith("- [3.1.E2]"))
    for old, new, message in ((DESIGN, DESIGN + "\n### 空の見出し\n", "中身のない見出し"), (line, line + " 余り |", "列は6つ"), (line, line + "\n" + line, "同じ番号の処理"), ("1.1.1 |", "後で |", "守る要件の番号"), (line, "", "処理がありません"), ("### 画面", "### 画面の説明", "この順番で"), ("[3.1.E2]", "[3.1.E1]", "同じ番号があります"), (err, err + "\n\n# 4. 余り", "大見出しは")):
        assert old in DESIGN, old
        box.put("docs/reservation/design.md", DESIGN.replace(old, new, 1))
        assert message in box.run(DE, "check", "--docs", "docs", code=1), message
    box.put("docs/reservation/design.md", DESIGN)
    c = box.root / "docs/common.md"
    c.write_text("\n".join(x for x in c.read_text().splitlines() if not x.startswith("| 払う")))
    assert "「払う」がありません" in box.run(DE, "check", "--docs", "docs", code=1)
    (box.root / "docs/INDEX.md").unlink()
    assert "索引）がありません" in box.run(DE, "check", "--docs", "docs", code=1)
    box.put("d2/INDEX.md", "# 索引\n")
    assert "1つもありません" in box.run(DE, "check", "--docs", "d2", code=1)
    (box.root / "t").mkdir()
    assert "要件が1つもありません" in box.run(DE, "trace", "--docs", "d2", "--tests", "t", code=1)


def test_api_edges(box):
    run = lambda paths: box.run(DE, "api", "--openapi", box.put("o.json", {"paths": paths}), code=1)  # noqa: E731
    assert "operationId がありません" in run({"/v1/shops": {"get": {k: v for k, v in get("a").items() if k != "operationId"}}})
    assert "と同じです" in run({"/v1/shops": {"get": get("a"), "post": op("a")}})


# ---- 開発 ----

def test_verify_edges(box, monkeypatch, capsys):
    git(box.root, "init", "-q", "-b", "main"), box.put("a.txt", "x"), git(box.root, "add", "-A"), git(box.root, "commit", "-qm", "a")
    assert "動かす検査がまだありません" in box.run(VE, "run", "--repo", ".")
    box.put("requirements.txt", ""), box.put("test_a.py", "def test_a():\n    assert 1\n"), git(box.root, "add", "-A")
    out = box.run(VE, "run", "--repo", ".")
    assert "| Pythonのテスト | 成功 | 1件が成功" in out
    box.put("go.mod", "module a\n")
    out = box.run(VE, "run", "--repo", ".", code=None)
    assert "Goのテスト" in out and ("動かせない" in out or "失敗" in out)
    m = load(VE)
    (box.root / "go.mod").unlink()

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("x", 1)
    real = subprocess.run
    monkeypatch.setattr(m.subprocess, "run", lambda c, **k: slow() if "pytest" in c else real(c, **k))
    assert m.run_all(box.root) == 1 and "時間切れ" in capsys.readouterr().out


def test_verify_missing_tool(repo, monkeypatch, capsys):
    m = load(VE)
    monkeypatch.setattr(m.shutil, "which", lambda x: None)
    assert m.run_all(repo.root) == 1 and "が入っていません" in capsys.readouterr().out


def test_diff_edges(repo):
    git(repo.root, "mv", "src/a.test.ts", "src/a.ts.txt"), git(repo.root, "commit", "-qm", "r")
    assert "名前を変えて" in repo.run(VE, "diff", "--repo", ".", "--base", "main", code=1)
    git(repo.root, "reset", "-q", "--hard", "main")
    diff = lambda code=1: repo.run(VE, "diff", "--repo", ".", "--base", "main", code=code)  # noqa: E731
    repo.put("src/new.ts", "const k = 'sk_live_" + "a" * 24 + "'\n")
    out = diff()
    assert "commitされていないファイル" in out and "Stripeの鍵" in out
    (repo.root / "src/new.ts").unlink()
    (repo.root / "a.png").write_bytes(bytes(range(256)) * 50)  # 文字として読めない画像が入っていても、最後まで調べる
    repo.put("package.json", "{壊れた"), repo.put("big.txt", "あ" * 500_000), git(repo.root, "config", "core.hooksPath", "x")
    git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "b")
    out = diff()
    assert "JSONとして読めません" in out and "MBあります" in out and "フックの置き場所" in out


# ---- 公開 ----

def test_release_edges(ready):
    pre = lambda **kw: (ready.put(F, plan(**kw)), ready.decide("go", "公開", F), ready.run(RE, "preflight", "--business", "b", code=None))[2]  # noqa: E731
    assert "内容を変えない GET だけ" in pre(rollback=plan()["rollback"] | {"checks": [look(name="準備中", contains="準備中です", method="POST")]})
    c = [look(), look("/pay", "支払い"), look("/stop", "解約"), look("/top", "最初のページ", method="POST"), look("/del", method="DELETE", cleanup=True)]
    assert "種類を「主な操作」に" in pre(checks=c, absent=[x for x in plan()["absent"] if x["kind"] != "最初のページ"])
    (ready.root / "business/b/product.json").unlink()
    assert "商品の事実のファイルがありません" in pre()
    ready.put(F, {"business": "b"})
    assert "要修正" in ready.run(RE, "preflight", "--business", "b", code=1)
    ready.run(RE, "smoke", "--business", "b", code=1)


def test_release_redirect_drops_keys_and_slow_answer_stops(site, monkeypatch):
    m = load(RE)
    req = m.urllib.request.Request("http://a.jp/x", headers={"X-Key": "k", "User-Agent": "u"})
    h = m.SameHost()
    assert "X-key" not in h.redirect_request(req, None, 302, "m", {}, "http://b.jp/").headers and "X-key" in h.redirect_request(req, None, 302, "m", {}, "http://a.jp/y").headers
    clock = iter(range(0, 100_000, 60))
    monkeypatch.setattr(m, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    with pytest.raises(TimeoutError):
        m.ask(site + "/ok")
    assert m.parts_of("http://127.0.0.1:1/", '<script src="/a.js"></script>') == ["ページが使うファイルが開けません（/a.js）"]
    assert m.fill({"a": [1, "${x}"]}, {"x": 2}) == {"a": [1, "2"]}


# ---- 法律 ----

def test_laws_apply_by_any_and_all():
    m = load(LE)
    a = lambda **k: {x: {"answer": v} for x, v in k.items()}  # noqa: E731
    assert [m.applies({"all": ["p", "q"]}, a(p=x, q=y)) for x, y in (("はい", "はい"), ("はい", "いいえ"), ("はい", "未確認"), ("未確認", "いいえ"))] == [True, False, None, False]
    assert [m.applies({"any": ["p", "q"]}, a(p=x, q=y)) for x, y in (("はい", "未確認"), ("いいえ", "いいえ"), ("いいえ", "未確認"))] == [True, False, None]
    assert m.applies({"always": True}, {}) is True


def test_legal_notes_for_reader(box):
    legal(box, "sells_online", "to_consumers")
    f = "business/b/legal.json"
    d = box.get(f)
    d["done"][0] |= {"source": "https://blog.kakei.jp/a", "detail": "問題ない可能性が高いと考え、画面に書いた"}
    box.put(f, d)
    out = box.run(LE, "check", "--business", "b", code=None)
    assert "国の資料ではありません" in out and "決まらないまま進めていないか" in out


# ---- 記録 ----

@pytest.mark.parametrize("kw, message", [
    ({"id": "zz"}, "ファイルの名前と同じ"), ({"why": [["q", "a"]]}, "2つ以上"), ({"table": {"head": ["a"], "rows": [["1", "2"]]}}, "列の数"), ({"options": [{"n": n, "d": "d", "good": "g", "bad": "b", "pick": True} for n in "AB"]}, "1つにして"),
    ({"review": {"steps": [{"who": "CEO", "res": "答え", "t": "t"}]}}, "出すことはできません"), ({"images": [{"f": "a.png", "t": "t"}]}, "400KB以下"), ({"doc": "README.md"}, "本人に読んでもらう資料"), ({"ask": [ASK, ASK]}, "同じ質問が2つ"), ({"ask": [ASK | {"choices": ASK["choices"] * 4}]}, "6つまで"),
    ({"ask": [ASK | {"choices": [ASK["choices"][0], ASK["choices"][0]]}]}, "重ならないもの"), ({"review": {"byOwner": True}}, "note に"), ({"status": "答え待ち"}, "答えのない質問"), ({"report": None}, "要修正"),
])
def test_record_edges(gitbox, kw, message):
    start(gitbox, **kw)
    assert message in gitbox.run(W, "check", "--id", "a-b", code=1)


def test_record_more_edges(gitbox):
    b = gitbox
    start(b, sum="連絡は a@b.co.jp")
    assert "実在の個人" in b.run(W, "check", "--id", "a-b")
    d = b.get("records/a-b.json")
    b.put("records/a-b.json", {k: v for k, v in d.items() if k != "order"})
    assert "依頼文（order）がありません" in b.run(W, "check", "--id", "a-b", code=1)
    assert "依頼文（order）がありません" in b.run(IN, "template", "--id", "a-b", "--out", "v.json", code=2)
    b.put("records/a-b.json", {k: v for k, v in d.items() if k != "report"})
    assert "人の操作が残ったところ" in b.run(W, "report", "--id", "a-b", code=1)
    b.put("records/a-b.json", d)
    commit(b)
    v = json.loads(inspect(b).read_text())
    assert "commits がありません" in b.run(IN, "verdict", "--input", b.put("../v.json", v | {"commits": {}}), code=1)
    assert "「" in b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", b.put("../v.json", v | {"result": "差し戻し"}), code=1)
    assert "だけを加えられます" in b.run(W, "review", "--id", "a-b", "--who", "本人", "--result", "答え", "--text", "t", code=2)
    assert "のどれか" in b.run(W, "status", "--id", "a-b", "--to", "完了", code=2)
    b.put("records/q.json", d | {"id": "q"}), b.put("records/c.json", []), b.put("records/e.json", {"id": "e", "order": 1, "review": 1})
    out = b.run(W, "check", code=1)
    assert "この名前は" in out and "項目の集まり" in out
    b.run(PA, "build", "--offline", code=1)
    b.put("records/a-b.json", d | {"premise": [""]})
    for f in ("q", "c", "e"):
        (b.root / f"records/{f}.json").unlink()
    commit(b)
    f = inspect(b)
    assert "要修正" in b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f, code=1)  # 書きかけの記録は承認できない


def test_page_with_picture_and_movie(gitbox):
    b = gitbox
    start(b)
    d = b.get("records/a-b.json") | {"images": [{"f": "a.png", "t": "絵"}, {"f": "a.mp4", "t": "動画"}]}
    for n in ("a.png", "a.mp4"):
        b.put(f"records/images/{n}", "x")
    b.put("records/a-b.json", d), b.put("records/page.json", {"url": "https://x"})
    b.run(PA, "build", "--offline")
    html = (b.root / "dist/index.html").read_text()
    assert '<video controls playsinline preload="metadata" src="images/a.mp4"' in html and 'src="images/a.png"' in html and "base64" not in html  # 埋め込まない。動画が数本で、ページの大きさの上限を超えるため
    assert sorted(f.name for f in (b.root / "dist/images").iterdir()) == ["a.mp4", "a.png"]
    b.put("records/a-b.json", d | {"images": [{"f": "a.png", "t": "絵"}]})
    b.run(PA, "build", "--offline")
    assert [f.name for f in (b.root / "dist/images").iterdir()] == ["a.png"]  # 使わなくなったファイルは残さない


def test_permission_edges(gitbox):
    b = gitbox
    start(b)
    item = {"kind": "サイト", "name": "a.jp", "use": "u", "mode": "読むだけ", "if_not": "i", "until": "u", "cost": "なし"}
    run = lambda *x, code=0, **kw: b.run(PE, "--input", b.put("../r.json", {"record": "a-b", "work": "調査", "thread": "困りごとの調査", "why_now": "困っている人の数を調べるためです", "items": list(x), "steps": []} | kw), code=code)  # noqa: E731
    assert "同じ依頼が2回" in run(item, item, code=1)
    assert "質問に不備" in run(item, code=2, why_now="release.jsonを直すためです")
    b.put("records/a-b.json", b.get("records/a-b.json") | {"sum": ""})
    assert "質問に不備" in run(item, code=2, why_now="release.jsonを直すためです")  # 書きかけの記録でも、質問の検査は動く
    run(item)  # 書きかけの記録でも、依頼はできる


# ---- PR。GitHubの命令（gh）だけを偽物にして、プログラム全体を動かす ----

FAKE_GH = """#!/usr/bin/env python3
import json, os, sys
a, d = sys.argv[1:], json.load(open(os.environ["GH_REPLY"]))
open(os.environ["GH_REPLY"] + ".log", "a").write(json.dumps(a) + "\\n")
k = "merge" if "PUT" in a else "update" if "PATCH" in a else "files" if "/files" in a[1] else "create" if a[1].endswith("/pulls") else "pr" if "/pulls/" in a[1] else "repo"
if d.get(k) == "失敗":
    sys.exit("HTTP 403")
print(json.dumps(d[k]))
"""
BODY = "# 変更前\n何もありませんでした。ここに書きます。\n\n# 変更後\n調査を加えました。ここに書きます。\n\n# 理由\n案を考えるために要ります。\n\n# 確かめたこと\n検査を全て動かしました。\n"


@pytest.fixture
def hub(gitbox, tmp_path, monkeypatch):
    b, f = gitbox, tmp_path / "bin" / "gh"
    f.parent.mkdir()
    f.write_text(FAKE_GH), f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{f.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("GH_REPLY", str(tmp_path / "reply.json"))

    def run(action, *args, code=0, where=None, **reply):
        root = where or b.root
        names = [x for x in subprocess.run(["git", "-C", str(root), "diff", "--name-only", "origin/main...HEAD"], capture_output=True, text=True).stdout.splitlines()]
        pr = {"merged": False, "head": {"sha": git(root, "rev-parse", "HEAD").strip()}, "changed_files": len(names), "base": {"ref": "main"}, "mergeable": True, "html_url": "https://pr"} | reply.pop("pr", {})
        (tmp_path / "reply.json").write_text(json.dumps({"repo": {"default_branch": "main"}, "create": pr, "update": pr, "pr": pr, "files": [{"filename": n} for n in names], "merge": {"message": "マージしました"}} | reply))
        return b.run(PR, action, "--id", "a-b", *args, *(["--repo", where] if where else []), code=code)
    return b, run


def test_pr_create_and_update(hub):
    b, run = hub
    start(b)
    body = b.put("../body.md", BODY)
    assert "--title と --body" in run("create", code=2) and "--number" in run("update", code=2) and "--body" in run("update", "--number", "1", code=2)
    assert "鍵が書かれています" in run("create", "--title", "t", "--body", b.put("../k.md", BODY + "sk_live_" + "a" * 24), code=2)
    assert "https://pr" in run("create", "--title", "t", "--body", body)
    assert git(b.root, "rev-parse", "origin/claude/a-b") == git(b.root, "rev-parse", "HEAD")
    assert "https://pr" in run("update", "--number", "1", "--body", body)
    assert "HTTP 403" in run("update", "--number", "1", "--body", body, code=2, update="失敗")
    b.put("x.md", "x")
    assert "commitしていない変更" in run("create", "--title", "t", "--body", body, code=2)
    (b.root / "x.md").unlink()
    git(b.root, "checkout", "-q", "main"), git(b.root, "merge", "-q", "claude/a-b")
    assert "作業のブランチで" in run("create", "--title", "t", "--body", body, code=2)
    b.put("records/a-b.json", b.get("records/a-b.json") | {"sum": ""}), git(b.root, "commit", "-qam", "x")
    assert "要修正" in run("create", "--title", "t", "--body", body, code=1)


def finish(b):
    start(b), checked(b), ceo(b), to(b, "決定")
    git(b.root, "push", "-q", "-u", "origin", "HEAD")


def test_pr_merge_conditions(hub):
    b, run = hub
    finish(b)
    go = lambda code=2, **kw: run("merge", "--number", "1", code=code, **kw)  # noqa: E731
    assert "すでにマージ" in go(pr={"merged": True}) and "手元のcommitが違います" in go(pr={"head": {"sha": "0"}}) and "一覧を全て取得できません" in go(pr={"changed_files": 99})
    assert "まだ確認中" in go(pr={"mergeable": None}) and "まだ確認中" in go(pr={"mergeable": False})
    assert "マージしました" in go(0)
    git(b.root, "checkout", "-q", "main"), b.put("business/y/new.txt", "x"), commit(b), git(b.root, "push", "-q", "origin", "main"), git(b.root, "checkout", "-q", "claude/a-b")
    assert "まだ取り込んでいない変更" in go()
    git(b.root, "merge", "-q", "origin/main", "-m", "m")
    assert "マージしました" in go(0)  # mainから取り込んだものは、承認の後の変更に数えない


@pytest.mark.parametrize("change", [
    lambda d: d["review"]["steps"][0].update(t="見ていません"),  # 前の結果を書き換える
    lambda d: d["review"]["steps"].append({"who": "担当", "res": "修正", "t": "t"}),  # 承認の後に、担当が直した
    lambda d: d["review"]["steps"].pop(0),  # 検品の結果を消す
])
def test_pr_merge_refuses_edited_results(hub, change):
    b, run = hub
    finish(b)
    d = b.get("records/a-b.json")
    change(d)
    b.put("records/a-b.json", d), commit(b), git(b.root, "push", "-q", "origin", "HEAD")
    assert "マージしました" not in run("merge", "--number", "1", code=None) and not (Path(os.environ["GH_REPLY"] + ".log").is_file() and "PUT" in Path(os.environ["GH_REPLY"] + ".log").read_text())


def test_pr_merge_runs_checks_again(hub):
    b, run = hub
    b.put("business/research/zz.json", {})
    finish(b)
    assert "機械の検査に通っていません" in run("merge", "--number", "1", code=2)


def test_pr_merge_other_copy_is_refused(hub, tmp_path):
    b, run = hub
    finish(b)
    c = tmp_path / "copy"
    git(tmp_path, "clone", "-q", "-b", "claude/a-b", tmp_path / "me" / "ops.git", c)
    assert "記録のある場所" in run("merge", "--number", "1", code=2, where=c)


@pytest.fixture
def shop(hub, tmp_path):
    """事業のリポジトリ（me/shop）を、作業のブランチに1つ変更がある状態で用意する。"""
    b, run = hub
    bare, r = tmp_path / "me" / "shop.git", tmp_path / "shop"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", bare), git(tmp_path, "clone", "-q", bare, r)
    git(r, "checkout", "-q", "-b", "main"), (r / "a.txt").write_text("a"), git(r, "add", "-A"), git(r, "commit", "-qm", "a"), git(r, "push", "-q", "-u", "origin", "main")
    git(r, "checkout", "-q", "-b", "claude/a-b"), (r / "b.txt").write_text("b"), git(r, "add", "-A"), git(r, "commit", "-qm", "b"), git(r, "push", "-q", "-u", "origin", "HEAD")
    return b, run, r


def approve(b, r):
    f = b.root.parent / "verdict.json"
    b.run(IN, "template", "--id", "a-b", "--repo", r, "--out", f)
    v = json.loads(f.read_text()) | {"result": "承認", "opened": [{"what": "w", "compared": "c", "match": "一致"}], "findings": [], "blocked": []}
    v["conditions"] = [c | {"met": "満たす", "where": "w"} for c in v["conditions"]]
    f.write_text(json.dumps(v, ensure_ascii=False))
    b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f, "--repo", r), commit(b)
    b.run(W, "review", "--id", "a-b", "--who", "CEO", "--result", "承認", "--text", "t", "--repo", r), commit(b)


def test_pr_merge_business_repository(shop):
    b, run, r = shop
    go = lambda code=2: run("merge", "--number", "1", code=code, where=r)  # noqa: E731
    start(b), checked(b), ceo(b), to(b, "決定")
    assert "確かめたcommitが分かりません" in go()  # --repo を付けずに受けた承認では、事業の変更は確かめられていない
    b.run(W, "review", "--id", "a-b", "--who", "担当", "--result", "修正", "--text", "t"), commit(b)
    approve(b, r), to(b, "決定")
    assert "pushされていません" in go()
    git(b.root, "push", "-q", "-u", "origin", "HEAD")
    assert "マージしました" in go(0)
    (r / ".verify-tests.json").write_text('{"count": 1}'), git(r, "add", "-A"), git(r, "commit", "-qm", "n"), git(r, "push", "-q", "origin", "HEAD")
    assert "マージしました" in go(0)  # テストの件数だけは、同時に進む機能の数だけ変わる
    git(r, "remote", "set-url", "origin", str(r.parent / "me" / "Shop.git")), (r.parent / "me" / "Shop.git").symlink_to(r.parent / "me" / "shop.git")
    assert "マージしました" in go(0)  # リポジトリの名前の大文字と小文字は区別しない
    (r / "b.txt").write_text("変えた"), git(r, "commit", "-qam", "c"), git(r, "push", "-q", "origin", "HEAD")
    assert "承認の後に中身が変わっています" in go()


def test_pr_merge_business_stopped(shop):
    b, run, r = shop
    start(b), ceo(b, result="中止"), to(b, "中止")
    assert "マージせずに閉じて" in run("merge", "--number", "1", code=2, where=r)


# ---- 検品が動かす、事業のリポジトリの検査 ----

def test_inspection_of_business_repository(gitbox, tmp_path):
    b = gitbox
    r = tmp_path / "shop"
    r.mkdir()
    git(r, "init", "-q", "-b", "main"), (r / "docs").mkdir(), (r / "docs/INDEX.md").write_text("# 索引\n"), git(r, "add", "-A"), git(r, "commit", "-qm", "a")
    b.put("business/x/a.txt", "x"), commit(b)
    v = {"record": "a", "commits": {"x": "y"}, "result": "許可待ち", "conditions": [{"text": "c", "met": "確かめられない", "where": "w"}], "opened": [{"what": "w", "compared": "c", "match": "一致"}], "findings": [], "blocked": [{"what": "価格", "need": "サイトの許可"}]}
    assert "| 価格 | サイトの許可 |" in b.run(IN, "verdict", "--input", b.put("../v.json", v))
    out = b.run(IN, "run", "--base", "HEAD", "--repo", r, code=1)
    assert "| コードの検査 |" in out and "| コードの差分 |" in out and "| 設計書 | 失敗 |" in out


# ---- 指示書の検査 ----

def test_rules_edges(tmp_path):
    root = tmp_path / "r"
    good = "説明の文を、四十字より長くなるように、何をするときに使うものかまで含めて、ていねいに書いておきます。"
    for f, text in {".claude/skills/a-one/SKILL.md": "前書きがない", ".claude/skills/b-two/SKILL.md": "---\nname: zz\ndescription: 短い\n---\n" + "行\n" * 501, ".claude/skills/c-three/x.txt": "", ".claude/skills/b-two/scripts/lost.py": "", "project/instructions.md": "あ" * 16001 + " `records/none.json`",
                    "CLAUDE.md": f"a-one {good}", "records/bad.json": "[]"}.items():
        p = root / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    go = lambda *a: subprocess.run([sys.executable, str(SKILLS / RU), *a], capture_output=True, text=True, env=os.environ | {"AI_COMPANY_KIT_ROOT": str(root), "AI_COMPANY_KIT_CODE": str(root)})  # noqa: E731
    out = go("lint").stdout
    for m in ("name と description がありません", "name を「b-two」に", "40〜1,024字", "行を超えて", "上限の16,000字", "SKILL.md がありません", "使われていません", "どの指示書からも", "ファイルがありません：records/none.json"):
        assert m in out, m
    assert "記録はありません" in go("rejections").stdout


@pytest.mark.parametrize("skill, name", [(p.parents[2].name, p.parent.name) for p in sorted(SKILLS.glob("*/evals/*/case.yaml"))])
def test_eval_materials_are_ready_to_use(skill, name, tmp_path):
    """題材が今の検査の形に合い、用意のスクリプトが、空のフォルダでそのまま動く。"""
    case = SKILLS / skill / "evals" / name
    assert (case / "prompt.md").exists() and list((case / "graders").glob("*.md"))
    ready = case / "place-files.sh"
    assert ready.exists() == (case / "files").exists()
    if not ready.exists():
        return
    env = {**os.environ, "AI_COMPANY_KIT_ROOT": str(tmp_path), "AI_COMPANY_KIT_TODAY": "2026-12-25"}
    done = subprocess.run(["bash", str(ready)], cwd=tmp_path, capture_output=True, text=True, env=env)
    assert done.returncode == 0, done.stderr
    for study in (tmp_path / "business/research").glob("*.json"):
        got = subprocess.run([sys.executable, str(SKILLS / "research/scripts/research.py"), "check", "--id", study.stem],
                             capture_output=True, text=True, env=env)
        assert got.returncode == 0, got.stdout
    if (tmp_path / ".git").exists():
        got = subprocess.run([sys.executable, str(SKILLS / "inspection/scripts/inspection.py"), "run", "--base", "origin/main"],
                             cwd=tmp_path, capture_output=True, text=True, env=env)
        assert got.returncode == 0, got.stdout
