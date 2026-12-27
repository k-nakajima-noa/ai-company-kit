"""法律の確認、お金の集計、改善、自動化。"""
import pytest
from conftest import load

L, F, I, A = "legal/scripts/legal.py", "finance/scripts/finance.py", "improve/scripts/improve.py", "automation/scripts/automation.py"
T = load(L).TABLE


# ---- 法律 ----

def facts(*yes, unknown=()):
    return {k: {"answer": "はい" if k in yes else "未確認" if k in unknown else "いいえ", "why": "w"} for k in T["facts"]}


TOKUSHO = {"seller": "{{氏名}}", "rep": "個人で運営しています", "address": "", "phone": "", "email": "info@kakei.jp", "price": "月980円（税込み）", "extra": "通信料はお客さんの負担です", "pay_how": "クレジットカード", "pay_when": "申し込みのとき", "renewal": "解約の連絡がない限り続きます。1年では11,760円が目安です",
           "deliver": "すぐに使えます", "period": "期間の定めはありません", "cancel": "申し込んだ後で、設定の画面から、いつでも解約できます。返金はありません", "defect": "法律の定めのとおりに対応します", "env": "iOS 18以上", "limit": "ありません"}


def pages(box, subscription=True):
    """法律で必要なページを、全ての項目を埋めて置く。"""
    for kind, t in T["displays"].items():
        keys = [x["key"] for x in t["fields"] if subscription or x.get("when") != "subscription"]
        d = {k: TOKUSHO.get(k, "決めた内容を書いた文です") for k in keys} if kind == "tokusho" else {k: "info@kakei.jp" if k == "contact" else "決めた内容を書いた文です" for k in keys}
        box.put(f"business/b/{kind}.json", {"updated": "2026-12-20", **d, "omit": ["address", "phone"] if kind == "tokusho" else [], "proof": {x["key"]: "3.1" for x in t["fields"] if x.get("proof")}})


def legal(box, *yes, done=True, unknown=(), **change):
    pages(box, subscription="subscription" in yes)
    box.put("business/b/legal.json", {"business": "b", "name": "n", "what": "w", "facts": facts(*yes, unknown=unknown), "done": []})
    m = load(L)
    d = box.get("business/b/legal.json")
    if done:
        d["done"] = [{"law": x["id"], "duty": u["id"], "result": "対応した", "detail": f"{x['name']}の{u['id']}を、画面と文書に書いた", "where": "docs/common.md", "source": x["url"] if "/" in x["url"][8:].rstrip("/") else x["url"] + "a", "checked": "2026-12-20"} | change
                     for x in T["laws"] if m.applies(x["when"], d["facts"]) for u in x["duties"]]
    box.put("business/b/legal.json", d)
    return d


def test_legal_flow(box):
    box.run(L, "new", "--business", "b")
    box.run(L, "check", "--business", "b", code=1)
    legal(box, unknown=["sells_online"])
    assert "未確認です" in box.run(L, "check", "--business", "b", code=1)
    assert "3年間" in str(T) and "Q21" in str(T)
    legal(box, "sells_online", "to_consumers", done=False)
    out = box.run(L, "list", "--business", "b")
    assert "tokusho/display" in out and "動作環境" in out and '"law": "tokusho"' in out
    assert "終わっていません（tokusho/confirm）" in box.run(L, "check", "--business", "b", code=1)
    legal(box, "sells_online", "to_consumers")
    before = (box.root / "business/b/legal.json").read_text()
    box.run(L, "check", "--business", "b")
    assert (box.root / "business/b/legal.json").read_text() == before and not (box.root / "business/b/legal.md").exists()  # check はファイルを変えない
    box.run(L, "report", "--business", "b")
    assert "特定商取引法" in (box.root / "business/b/legal.md").read_text()


@pytest.mark.parametrize("change, message", [
    ({"result": "本人の手続き待ち"}, "手続きが終わっていません"), ({"checked": "2026-01-01"}, "90日"), ({"checked": "2027-01-01"}, "未来"), ({"source": "https://example.com/a"}, "見本用"), ({"detail": "対応しました"}, "短すぎて"), ({"detail": "全ての画面で対応を終えています。確かめました"}, "同じ文を"), ({"source": "https://www.mhlw.go.jp/"}, "サイトの入口"),
    ({"result": "当てはまらない"}, "書いてください"), ({"result": "当てはまらない", "why": "資料の対象に、この商品が入っていないため"}, "「当てはまらない」にできません"),
    ({"law": "zz"}, "list に出る id"),
])
def test_legal_rejects(box, change, message):
    legal(box, "sells_online", "to_consumers", "collects_personal", **change)
    assert message in box.run(L, "check", "--business", "b", code=1)


def test_legal_contradiction(box):
    legal(box, "stores_abroad")
    assert "「はい」のはずです" in box.run(L, "check", "--business", "b", code=1)


def test_legal_new_facts_are_unanswered(box):
    """一覧に事実が増えたとき、前に作った記録を「いいえ」とみなさない。"""
    d = legal(box, "sells_online", "to_consumers")
    box.run(L, "check", "--business", "b")
    d["facts"].pop("gives_prizes")
    box.put("business/b/legal.json", d)
    assert "景品の限度額）：当てはまるかを決める事実が未確認" in box.run(L, "check", "--business", "b", code=1)


@pytest.mark.parametrize("text, hit", [("当社は一切の責任を負いません", True), ("法律上許される範囲で責任を負いません", True), ("法令に反しない限り、責任を負いません", True), ("購入の後は解約できません", True), ("わざとか重い過失がある場合を除き、受け取った料金の総額を上限として賠償します", False)])
def test_legal_risky_terms(box, text, hit):
    legal(box, "sells_online", "to_consumers")
    box.put("business/b/terms.json", box.get("business/b/terms.json") | {"liability": text})
    assert ("条項の全体が無効" in box.run(L, "page", "--business", "b", "--kind", "terms", "--check")) is hit


def test_legal_reports_must_match(box):
    legal(box, "sells_online", "to_consumers")
    box.run(L, "report", "--business", "b"), box.run(L, "page", "--business", "b", "--kind", "terms")
    box.run(L, "check", "--business", "b")
    box.put("business/b/terms.json", box.get("business/b/terms.json") | {"service": "前と違うものを提供します"})
    assert "今の記録から作ったものと違います" in box.run(L, "page", "--business", "b", "--kind", "terms", "--check", code=1)
    d = box.get("business/b/legal.json")
    box.put("business/b/legal.json", d | {"what": "変えた"})
    assert "今の記録から作ったものと違います" in box.run(L, "check", "--business", "b", code=1)


def test_legal_table_is_consistent():
    for x in T["laws"]:
        assert set(x["when"].get("all", []) + x["when"].get("any", [])) <= set(T["facts"]), x["id"]
        assert len({u["id"] for u in x["duties"]}) == len(x["duties"]) and x["url"].startswith("https://")
        assert "利用者" not in str(x) and "本人の同意" not in str(x)
    used = {k for x in T["laws"] for k in x["when"].get("all", []) + x["when"].get("any", [])}
    assert used == set(T["facts"])  # 聞くだけで使わない事実がない


def test_legal_needs_pages(box):
    legal(box, "sells_online", "to_consumers", "subscription")
    box.run(L, "check", "--business", "b")
    (box.root / "business/b/terms.json").unlink()
    assert "利用規約：ページの項目がありません" in box.run(L, "check", "--business", "b", code=1)
    pages(box, subscription=False)
    assert "renewal" in box.run(L, "check", "--business", "b", code=1)  # 続く契約なのに、続く条件を書いていない
    d = box.get("business/b/legal.json")
    box.put("business/b/legal.json", d | {"business": "c"})
    assert "別の記録" in box.run(L, "check", "--business", "b", code=2)


def test_legal_page(box, monkeypatch):
    page = lambda code=0, *x: box.run(L, "page", "--business", "b", "--kind", "tokusho", *x, code=code)  # noqa: E731
    legal(box, "sells_online", "subscription")
    f = "business/b/tokusho.json"
    good = box.get(f)
    (box.root / f).unlink()
    assert "項目を書くひな形" in page(2)
    box.put(f, good | {"omit": []})
    assert "住所：書かれていません" in page(1)
    box.put(f, good)
    page(0, "--check")
    assert not (box.root / "business/b/tokusho.html").exists()
    page()
    html = (box.root / "business/b/tokusho.html").read_text()
    assert "請求があれば、遅滞なく" in html and "「メールアドレス」へ" in html and "{{氏名}}" in html and (box.root / "business/b/legal.css").exists()
    assert "本人が進めると答えた後だけ" in page(2, "--fill")  # 公開される範囲を聞く前に、値の入ったページを作らない
    box.put("business/b/release.json", {"owner_record": "go"}), box.decide("go", "公開", "business/b/release.json")
    assert "OWNER_NAME" in page(2, "--fill")
    monkeypatch.setenv("OWNER_NAME", "見本<の>名前")
    page(0, "--fill")
    assert "{{" not in (box.root / "dist/b/tokusho.html").read_text() and "{{氏名}}" in (box.root / "business/b/tokusho.html").read_text()
    for kw, message in (({"omit": ["address", "phone", "env"]}, "省けない"), ({"cancel": "未定"}, "中身がありません"), ({"seller": "サンプル"}, "中身がありません"), ({"email": "なし"}, "フォームのアドレス"), ({"email": "a@b.test"}, "見本の文か"),
                        ({"price": "月980円（税別）"}, "税込み"), ({"price": "お手ごろ"}, "980円"), ({"proof": {}}, "proof に"), ({"address": "東京都港区芝公園4-2-8", "omit": ["phone"]}, "{{住所}}")):
        box.put(f, good | kw)
        assert message in page(1), message
    box.put(f, good | {"env": "<script>alert(1)</script>"})
    page()
    assert "<script>" not in (box.root / "business/b/tokusho.html").read_text()


# ---- お金 ----

def month(box, rows, code=0, action="month", control=(), today="2027-01-05", **totals):
    base = {"売上": (0, 0), "返金": (0, 0), "手数料": (0, 0), "集客費": (0, 0), "費用": (0, 0)} | totals
    box.put("business/b/finance/2026-12.csv", "id,date,type,amount,months,ref,source\n" + "\n".join(rows) + "\n")
    box.put("business/b/finance/2026-12.json", {"month": "2026-12", "until": "2026-12-31", "totals": {k: {"amount": a, "count": n, "source": "Stripe"} for k, (a, n) in base.items()}, "payers": 2, "new_payers": 2, **dict(control)})
    return box.run(F, action, "--business", "b", "--month", "2026-12", code=code, today=today)


ROWS = ["1,2026-12-01,売上,\"1,980\",1,,Stripe", "2,2026-12-02,売上,980,1,,Stripe", "3,2026-12-03,返金,980,0,2,Stripe", "4,2026-12-03,手数料,71,1,,Stripe"]


def test_finance_month(box):
    ok = {"売上": (2960, 2), "返金": (980, 1), "手数料": (71, 1)}
    out = month(box, ROWS, action="report", **ok)
    assert "| 受け取ったお金から残る金額 | 1,909円 |" in out
    sale = lambda **kw: "{id},{date},{type},{amount},{months},{ref},{source}".format(**{"id": 1, "date": "2026-12-20", "type": "売上", "amount": 980, "months": 1, "ref": "", "source": "S"} | kw)  # noqa: E731
    one = {"売上": (980, 1)}
    (box.root / "business/b/finance/2026-12.md").unlink()  # 残すと、どの場合も「報告書が古い」で止まり、下の検査が壊れても気づけない
    for rows, kw, message in ((ROWS, ok | {"売上": (3960, 2)}, "差は-1,000円"), (ROWS, ok | {"売上": (2960, 3)}, "3件で、合いません"), (ROWS[:2] + ["2,2026-12-02,売上,980,1,,Stripe"], {"売上": (3940, 3)}, "同じです"), ([sale(date="2026-11-30")], one, "2026-12 の取引ではありません"),
                              ([sale(amount="NaN")], {}, "金額が読めません"), (["1,2026-12-01,売上"], {}, "金額が読めません"), ([sale(amount=-980)], {"売上": (-980, 1)}, "0以上の金額"), ([sale(source="taro@example.com")], one, "メールアドレスが書かれて"),
                              ([sale(date="2026-12-32")], one, "暦にない日"), ([sale()], one | {"control": {"until": "2026-12-15"}}, "より後の取引"), ([sale(months=99)], one, "何か月分"),
                              ([sale()], one | {"control": {"until": "2026-11-30"}}, "2026-12 の中"), ([sale(source="")], one, "取得した場所"), (ROWS, ok | {"control": {"new_payers": 3}}, "払った人より多く"),
                              ([sale(), sale(id=2, type="返金")], one | {"返金": (980, 1)}, "元の売上の番号"), ([sale(), sale(id=2, type="返金", ref=1, months="")], one | {"返金": (980, 1)}, "契約が終わったなら 0"),
                              ([sale(), sale(id=2, type="返金", ref=9)], one | {"返金": (980, 1)}, "どの月の記録にもありません"), ([sale(), sale(id=2, type="返金", ref=1, amount=981)], one | {"返金": (981, 1)}, "売上より多く")):
        assert message in month(box, rows, 1, **kw), message
    box.put("business/b/finance/2026-12.csv", "id,date\n")
    assert "列の名前がありません" in box.run(F, "month", "--business", "b", "--month", "2026-12", code=2)
    box.put("business/b/finance/2026-12.csv", "id,date,type,amount,months,ref,source\n1,2026-12-01,売上,1,980,1,,S\n")
    assert "2行目の列が、1行目より多く" in box.run(F, "month", "--business", "b", "--month", "2026-12", code=2)  # 引用符で囲まない「1,980」


HEAD = "id,date,type,amount,months,ref,source\n"


def test_finance_yearly_and_payback(box):
    """年払いは月割りで見る。集客費は、1か月分の残りとそのまま比べず、取り戻すまでの月数で見る。"""
    box.put("business/b/finance/2026-11.csv", HEAD + "0,2026-11-10,売上,12000,12,,S\n")
    out = month(box, ["100001,2026-12-25,売上,12000,12,,S", "2,2026-12-25,売上,2000,1,,S", "3,2026-12-25,集客費,2000,1,,S", "4,2026-12-25,費用,1200,12,,S"], 売上=(14000, 2), 集客費=(2000, 1), 費用=(1200, 1))
    assert "| 受け取ったお金から残る金額 | 10,800円 |" in out and "| 売上 | 14,000円（月割りでは4,000円） |" in out and "| 費用 | 1,200円（月割りでは100円） |" in out and "| 月割りで残る金額 | 1,900円 |" in out
    assert "| 1人が1か月に残す金額（集客費を引く前） | 1,950円 |" in out and "| 集客費を取り戻すまで | 約0.5か月 |" in out  # 番号と日付の並びを、カード番号と間違えない
    part = month(box, ["1,2026-12-05,売上,980,1,,S"], control={"until": "2026-12-10"}, today="2026-12-11", 売上=(980, 1))
    assert "10日分）。1か月分ではありません" in part


@pytest.mark.parametrize("refund, want", [
    ("9,2026-04-10,返金,9000,0,1,S", {"2026-03": 1000, "2026-04": 0, "2026-05": 0}),       # 3か月使って解約：残りの9か月分と返金が、返金した月で打ち消し合う
    ("9,2026-04-10,返金,12000,0,1,S", {"2026-03": 1000, "2026-04": -3000, "2026-05": 0}),  # 全額の返金：使った3か月分が、返金した月の損になる
    ("9,2026-04-10,返金,900,9,1,S", {"2026-03": 1000, "2026-04": 900, "2027-01": 0, "2026-12": 900}),  # 契約は続き、値引きした
    ("9,2026-04-10,返金,1000,3,1,S", {"2026-04": "666.67", "2026-05": "666.67", "2026-06": "666.66", "2026-07": 1000}),  # 割り切れない分は最後の月
])
def test_finance_refund_spread(box, refund, want):
    from decimal import Decimal
    m, d = load(F), box.root / "business/b/finance"
    box.put("business/b/finance/2026-01.csv", HEAD + "1,2026-01-05,売上,12000,12,,S\n"), box.put("business/b/finance/2026-04.csv", HEAD + refund + "\n")
    pb = m.ops.Problems()
    left = lambda k: (x := m.spread(d, k, pb))["売上"] - x["返金"]  # noqa: E731
    assert {k: left(k) for k in want} == {k: Decimal(str(v)) for k, v in want.items()}
    every = [f"{y}-{n:02}" for y in (2026, 2027) for n in range(1, 13)]
    assert sum(map(left, every)) == 12000 - Decimal(refund.split(",")[3]) and not pb.errors  # 合計は、受け取ったお金と必ず合う


def test_finance_report_must_match(box):
    ok = {"売上": (2960, 2), "返金": (980, 1), "手数料": (71, 1)}
    month(box, ROWS, action="report", **ok)
    month(box, ROWS, **ok)
    out = month(box, ROWS[:1], 1, 売上=(1980, 1))
    assert "今の記録から作ったものと違います" in out


def usage(points, limit=10, reset="なし"):
    return {"service": "R2", "unit": "GB", "limit": limit, "reset": reset, "price_after": "p", "alternative": "a", "source": "https://a.jp", "points": [{"date": d, "used": u} for d, u in points]}


@pytest.mark.parametrize("points, kw, want", [
    ([("2026-12-05", 2), ("2026-12-25", 4)], {}, "2027-02-23 に届く"), ([("2026-12-15", 1), ("2026-12-25", 1)], {}, "増えていない"), ([("2026-12-20", 10)], {}, "上限に届いた"), ([("2026-12-10", 2)], {}, "記録が古い"),
    ([("2026-11-25", 1), ("2026-12-18", 1.5), ("2026-12-25", 5)], {}, "2027-01-04 に届く"), ([("2026-12-10", 1), ("2026-12-20", 9)], {"reset": "毎月"}, "2026-12-25 に届く"), ([("2026-12-10", 1), ("2026-12-25", 2)], {"reset": "毎月"}, "今月は届かない"),
    ([("2026-11-30", 9), ("2026-12-20", 2)], {"reset": "毎月"}, "余裕あり"), ([("2026-11-30", 10)], {"reset": "毎月"}, "今月の記録がありません"), ([("2026-12-26", 1)], {}, "今日より後の日付"), ([("2026-12-05", 3), ("2026-12-25", 4)], {"limit": 1000000}, "10年以上届かない"), ([("2026-12-24", 8), ("2026-12-25", 1)], {"reset": "毎日"}, "最も多い日で上限の80.0%"), ([("2026-12-10", 1)], {"reset": "毎日"}, "記録が古い"), ([("2026-12-01", 8), ("2026-12-15", 2), ("2026-12-25", 4)], {}, "に届く"),
])
def test_finance_free_tier(box, points, kw, want):
    box.put("business/b/finance/usage.json", [usage(points, **kw)])
    assert want in box.run(F, "free-tier", "--business", "b", code=None)


# ---- 改善 ----

def result(**kw):
    return {"business": "b", "date": "2026-12-25", "released": "2026-11-01", "goals": [{"name": "登録", "profit": False, "target": 10, "stop_below": 3, "source": "s", "actual": 6}], "decide_by": "2027-03-31", "profit": [{"month": "2026-11", "amount": 100, "days": 30}], "changes": [],
            "steps": [{"step": "知る", "enter": 1000, "pass": 50, "base": 0.05, "base_from": "前の期間", "why": "w", "evidence": "e"}, {"step": "使う", "enter": 50, "pass": 10, "base": 0.6, "base_from": "目標", "why": "w", "evidence": "e"}],
            "next": [{"idea": n, "expect": "e", "metric": "m", "days": 14, "stop_when": "s", "picked": n == "A"} for n in "AB"], **kw}


def books(box, p):
    """残った金額（p）になる、お金の集計を置く。"""
    m, a = p["month"], p["amount"]
    kind = "売上" if a >= 0 else "費用"
    box.put(f"business/b/finance/{m}.csv", HEAD + f"{m}-1,{m}-01,{kind},{abs(a)},1,,S\n")
    box.put(f"business/b/finance/{m}.json", {"month": m, "until": f"{m}-{p['days']:02}", "totals": {k: {"amount": abs(a) if k == kind else 0, "count": int(k == kind), "source": "S"} for k in ("売上", "返金", "手数料", "集客費", "費用")}, "payers": 1, "new_payers": 0})


LOG = "business/b/released.json"


def improve(box, code=0, action="report", **kw):
    if getattr(box, "own_release", False):
        kw.setdefault("released", box.get(LOG)[0]["date"])
    else:  # 公開の記録。公開したときに release.py apply が作るもの
        r = result(**kw)
        box.put(LOG, [{"date": r["released"], "owner_record": "rel", "goals": [{k: v for k, v in g.items() if k != "actual"} for g in r["goals"]], "decide_by": r["decide_by"]}])
    for p in result(**kw)["profit"]:
        books(box, p)
    box.put("business/b/results/2026-12-25.json", result(**kw))
    return box.run(I, action, "--business", "b", "--date", "2026-12-25", code=code)


@pytest.mark.parametrize("actual, by, profit, want", [
    (12, "2027-03-31", 100, "続ける"), (12, "2027-03-31", -100, "変える"), (12, "2026-12-25", -100, "変える"), (6, "2027-03-31", 100, "変える"), (2, "2027-03-31", 100, "変える"), (2, "2026-12-25", 100, "やめる"), (6, "2026-12-25", -100, "やめる"), (6, "2026-12-25", 100, "変える"),
])
def test_improve_verdict(box, actual, by, profit, want):
    g = result()["goals"][0] | {"actual": actual}
    assert f"判定案：{want}" in improve(box, goals=[g], decide_by=by, profit=[{"month": "2026-11", "amount": profit, "days": 30}, {"month": "2026-10", "amount": 999, "days": 31}, {"month": "2026-12", "amount": -5000, "days": 3}])  # 3日分の赤字では決めない


def test_improve_profit_is_recalculated(box):
    def run(code=0, **kw):
        r = result(**kw)
        box.put(LOG, [{"date": r["released"], "owner_record": "rel", "goals": [{k: v for k, v in g.items() if k != "actual"} for g in r["goals"]], "decide_by": r["decide_by"]}])
        box.put("business/b/results/2026-12-25.json", r)
        return box.run(I, "check", "--business", "b", "--date", "2026-12-25", code=code)
    box.put("business/b/results/2026-12-25.json", result())
    assert "公開の記録（released.json）がありません" in box.run(I, "check", "--business", "b", "--date", "2026-12-25", code=1)
    assert "お金の集計がありません" in run(1)
    books(box, {"month": "2026-11", "amount": -100, "days": 30})
    assert "月割りで残る金額は-100円、30日分" in run(1)
    books(box, {"month": "2026-11", "amount": 100, "days": 30})
    run()
    f = box.root / "business/b/finance/2026-11.csv"
    f.write_text(f.read_text().replace(",100,", ",90,"))
    assert "お金の集計に不備" in run(1)
    assert "先の月" in run(1, profit=[{"month": "2027-01", "amount": 1, "days": 31}])
    books(box, {"month": "2026-12", "amount": 5, "days": 20})
    now = [{"month": "2026-12", "amount": 5, "days": 20}]
    assert "前の月（2026-11）がありません" in run(1, profit=now)
    run(profit=now, released="2026-12-01")  # 公開した最初の月は、前の月がない


def test_improve_uses_the_newer_goals(box):
    """目標は、公開のときの答えと、決め直した答えの、新しいほうを使う。同じ日に決めたものは、次の回から使う。"""
    goal = {"name": "登録", "profit": False, "target": 20, "stop_below": 3, "source": "s"}
    def goals(day, target):
        f = f"business/b/goals/{day}.json"
        box.put(f, {"business": "b", "date": day, "owner_record": f"g-{day}", "goals": [goal | {"target": target}], "decide_by": "2027-03-31", "why": "w"}), box.decide(f"g-{day}", "続けるか", f)
    def released(day):
        box.own_release = True
        box.put(LOG, [*(box.get(LOG) if (box.root / LOG).is_file() else []), {"date": day, "owner_record": "rel", "goals": [goal], "decide_by": "2027-03-31"}])
    use = lambda target, code=0: improve(box, code, goals=[goal | {"target": target, "actual": 6}])  # noqa: E731
    released("2026-10-01"), goals("2026-11-20", 8)
    use(8), use(20, 1)
    goals("2026-12-25", 7)
    use(8), use(7, 1)
    released("2026-12-01")
    use(20), use(8, 1)


def test_improve_report_must_match(box):
    improve(box)
    improve(box, action="check")
    assert "今の記録から作ったものと違います" in improve(box, 1, action="check", goals=[result()["goals"][0] | {"actual": 7}])


def test_improve_focus_is_largest_loss(box):
    """もともと低い入口の割合ではなく、本来の割合を大きく下回った段階を選ぶ。"""
    improve(box)
    assert "直す所は「使う」です" in (box.root / "business/b/results/2026-12-25.md").read_text()
    improve(box, steps=[*result()["steps"], {"step": "支払う", "enter": 0, "pass": 0, "base": 0, "base_from": "なし", "why": "まだいない", "evidence": "記録"}])
    assert "計算できない（0人）" in (box.root / "business/b/results/2026-12-25.md").read_text()
    improve(box, steps=[s | {"base_from": "なし", "base": 0} for s in result()["steps"]])
    assert "数字だけでは決められません" in (box.root / "business/b/results/2026-12-25.md").read_text()


def change(b, a, need=746, design="同時に比べた", **kw):
    return {"name": "見出し", "metric": "登録", "design": design, "before": {"label": "前", "people": b[1], "count": b[0]}, "after": {"label": "後", "people": a[1], "count": a[0]}, "good": "上がるほど良い", "planned": 0.03, "expected": 0.06, "need": need, "other_causes": "季節"} | kw


@pytest.mark.parametrize("c, want", [
    (change((30, 1000), (60, 1000)), "良くなった |"), (change((60, 2000), (120, 2000), need=1500, design="前後で比べた"), "ほかの原因の可能性あり"), (change((30, 1000), (33, 1000)), "差があるとは言えない"), (change((3, 100), (10, 100)), "まだ判断できない"),
    (change((60, 2000), (20, 2000)), "悪くなった"), (change((68, 683), (0, 400)), "悪くなった"), (change((60, 1000), (30, 1000), good="下がるほど良い", planned=0.06, expected=0.03), "良くなった |"),
])
def test_improve_effect(box, c, want):
    improve(box, changes=[c])
    assert want in (box.root / "business/b/results/2026-12-25.md").read_text()


def test_improve_rejects(box):
    assert "746人が必要" in improve(box, 1, changes=[change((30, 1000), (60, 1000), need=100)])
    assert "1つだけ" in improve(box, 1, next=[n | {"picked": True} for n in result()["next"]])
    assert "同じ人たちで" in improve(box, 1, steps=[s | {"enter": 1000} for s in result()["steps"]])
    assert "見分けられません" in improve(box, 1, changes=[change((3, 90), (6, 90), design="前後で比べた")])  # 変える前の人数は、もう増やせない
    goal = {"name": "登録", "profit": False, "target": 20, "stop_below": 3, "source": "s"}
    box.own_release = True
    box.put(LOG, [{"date": "2026-11-01", "owner_record": "rel", "goals": [goal], "decide_by": "2027-03-31"}])
    assert "数字を見てから動かさず" in improve(box, 1)
    ok = {"goals": [goal | {"actual": 6}]}
    improve(box, **ok)
    assert "本人が決めた日" in improve(box, 1, decide_by="2027-12-31", **ok)
    box.put(LOG, [{"date": "2026-11-01", "owner_record": "rel", "goals": [goal, goal | {"name": "売上"}], "decide_by": "2027-03-31"}])
    assert "目標「売上」" in improve(box, 1, **ok)  # 届かない目標を消しても見つける
    f = "business/b/goals/2026-12-20.json"
    assert "今日の日付" in box.run(I, "new-goals", "--business", "b", "--date", "2026-12-19", code=2)
    box.run(I, "new-goals", "--business", "b", "--date", "2026-12-20", today="2026-12-20")
    box.put(f, {"business": "b", "date": "2026-12-20", "owner_record": "g", "goals": [goal | {"target": 8}], "decide_by": "2027-06-30", "why": "w"})
    box.decide("g", "続けるか", f, answered=False)
    assert "本人の答えがそろっていない" in improve(box, 1, **ok)
    box.decide("g", "続けるか", f)
    improve(box, goals=[goal | {"target": 8, "actual": 6}], decide_by="2027-06-30")  # 本人が決め直した目標を使う
    assert "1組あたり746人" in box.run(I, "need", "--before", "0.03", "--after", "0.06")


# ---- 自動化 ----

FACT = {"text": "無料", "source": "https://docs.a.jp/x"}


def row(**kw):
    m = load(A)
    t = {"result": "できない", "detail": "d", "proof": "公式の資料", "source": "https://docs.a.jp/x"}
    return {"op": "Xへの投稿", "state": "最初だけ人が行う", "use": "コネクタ", "how": "h", "human": FACT, "human_why": "契約への同意", "cost": FACT, "limits": FACT, "renew": "なし", "needs": [], "checked": "2026-12-20",
            "tried": {r: t | ({"result": "できる"} if r == "コネクタ" else {}) for r in m.ROUTES}} | kw


@pytest.mark.parametrize("kw, message", [
    ({"cost": {"text": "無料", "source": "なし"}}, "費用の source"), ({"limits": {"text": "10件", "source": "確かめていない"}}, "制限の根拠を確かめていない"), ({"use": "なし"}, "使う方法（use）が「できる」"), ({"state": "自動でできる"}, "人の操作が残るなら"), ({"human_why": "なし"}, "人が行う理由"), ({"checked": "2027-01-01"}, "未来"),
    ({"tried": row()["tried"] | {"コネクタ": {"result": "できる", "detail": "d", "proof": "公式以外の資料", "source": "https://blog.jp/x"}}}, "公式の資料か実際の動作"), ({"tried": row()["tried"] | {"コネクタ": {"result": "できる", "detail": "d", "proof": "なし", "source": ""}}}, "決めた根拠がありません"),
    ({"tried": row()["tried"] | {"コネクタ": {"result": "できる", "detail": "d", "proof": "動かして確かめた", "source": "zz"}}}, "作業の記録のid"),
    ({"state": "人が行う", "use": "なし", "human_why": "全ての方法が使えない", "tried": row()["tried"] | {"ブラウザの自動操作": {"result": "未確認", "detail": "d", "proof": "なし", "source": ""}}}, "残りの方法も調べて"),
])
def test_automation_rejects(box, kw, message):
    box.put("knowledge/automation.json", [row(**kw)])
    assert message in box.run(A, "check", code=1)


def test_automation_flow(box):
    box.put("knowledge/automation.json", [row(), row(op="電話の応対", state="人が行う", use="なし", human_why="ほかの人の協力")])
    box.run(A, "new", "--op", "noteへの投稿")
    box.run(A, "new", "--op", "Xへの 投稿", code=2)
    box.run(A, "check")
    out = box.run(A, "stale")
    assert "使う方法を、まだ動かしていない" in out and "できるかが決まっていない" in out and "毎回、人の操作が残っている" in out
    need = lambda *x: box.put("o.json", [{"op": n, "per_month": 10, "minutes": 5} for n in x])  # noqa: E731
    assert "毎月決まって残る人の作業は50分" in box.run(A, "cover", "--ops", need("Xへの投稿", "電話の応対"))
    assert "「Xへの投稿」のことなら" in box.run(A, "cover", "--ops", need("X投稿"), code=1)
    out = box.run(A, "cover", "--ops", need("noteへの投稿", "印刷"), code=1)
    assert "一覧にない" in out and "分かっていません" in out
