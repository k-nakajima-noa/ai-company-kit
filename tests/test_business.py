"""共通の計算、調査、案出し、需要の確認。"""
import ops
import pytest
from conftest import load, split

R, I, V = "research/scripts/research.py", "ideas/scripts/ideas.py", "validate/scripts/validation.py"


# ---- 共通の部品 ----

def test_statistics_against_known_values():
    lo, hi = ops.interval(0, 59)
    assert lo == 0 and hi == pytest.approx(1 - 0.025 ** (1 / 59), abs=1e-6)
    assert ops.interval(5, 50) == (pytest.approx(0.0333, abs=1e-3), pytest.approx(0.2181, abs=1e-3))
    assert ops.compare_rates(1, 10, 9, 10) == pytest.approx(0.0010933, abs=1e-5)
    assert ops.compare_rates(5, 100, 5, 100) == pytest.approx(1.0)
    assert sum(ops.binom_cdf(k, 10, 0.3) - ops.binom_cdf(k - 1, 10, 0.3) for k in range(11)) == pytest.approx(1)


def test_check_reports_typo_and_missing():
    pb = ops.Problems()
    ops.check({"nmae": "x"}, {"name": "text", "kind": ("one", ["A", "B"])}, "例", pb)
    assert any("書き間違い" in e for e in pb.errors) and any("空でない文" in e for e in pb.errors) and any("A、B" in e for e in pb.errors)


@pytest.mark.parametrize("text, name", [
    ("０９０－１２３４－５６７８", "電話番号"), ("+81 90-1234-5678", "電話番号"), ("東京都港区芝公園4-2-8", "住所"), ("〒105-0011", "郵便番号"), ("a.b@c.co.jp", "メールアドレス"), ("4242-4242-4242-4242", "カード番号"),
])
def test_personal_is_hidden(text, name):
    out, found = ops.hide(f"私は{text}です")
    assert name in found and text not in out


def test_not_personal():
    for t in ("注文番号 1234567890123456", "2026-12-25に3件", "1,980円から29,800円", "バージョン 1.2.3"):
        assert ops.find_personal(t) == [], t


def test_secrets_are_found_and_named_only():
    for t in ("sk_live_" + "a" * 24, "ghp_" + "a" * 36, "AKIA" + "A" * 16, "postgres://u:" + "passw0rd@h/x", "-----BEGIN PRIVATE" + " KEY-----\n" + "Mi" * 20, "sk-ant-" + "a" * 20, "npm_" + "a" * 36, "glpat-" + "a" * 20, "GOCSPX-" + "a" * 24):
        assert ops.find_secrets(t), t
        assert "a" * 10 not in " ".join(ops.find_secrets(t))
        assert ops.find_secrets(f"鍵は{t}") and t not in ops.hide(f"鍵は{t}")[0], t  # 日本語の直後でも見つける
    for t in ("xoxb-" + "1a" * 10, "AIza" + "a" * 35, "sb_secret_" + "a" * 12):
        assert ops.find_secrets(t), t


def jwt(**d):
    import base64
    import json
    b = lambda x: base64.urlsafe_b64encode(json.dumps(x).encode()).decode().rstrip("=")  # noqa: E731
    return f"{b({'alg': 'HS256', 'typ': 'JWT'})}.{b(d)}.{'s' * 43}"


def test_secret_role_is_read_from_the_key():
    """公開してよい鍵と、全てを読み書きできる鍵は、同じ形をしている。中の役割で見分ける。"""
    assert ops.find_secrets(jwt(role="service_role", iss="supabase")) == ["Supabaseの鍵"]
    assert ops.find_secrets(jwt(role="anon", iss="supabase")) == [] and ops.find_secrets(jwt(sub="1")) == []


@pytest.mark.parametrize("text, want", [
    ("API_KEY=" + "a1" * 10, True), ("stripe_key: " + "a1" * 10, True), ("API_KEY = '" + "a1" * 10 + "'  # 本番", True), ('process.env.LINK_SECRET ?? ' + '"lesson1-link"', True), ("postgres://u:" + "passw0rd@localhost/x", True), ("パスワード：abcdefgh1234", True),
    ("const token = getToken()", False), ("password: string", False), ("token: config.auth.tokenV2", False), ("nextPageToken: abcdefghijklmnop", False), ('process.env.LINK_SECRET ?? ""', False),
])
def test_guessed_secrets(text, want):
    assert ops.guess_secrets(text) is want
    assert ops.find_secrets(text) == []
    assert (ops.GUESSED in ops.hide(text)[1]) is want


@pytest.mark.parametrize("text", ["2026年12月に港区で20社、大阪市で3-4件を調べた", "東京都の10人に聞いた", "03.1415926535", "注文 0312345678901", "渋谷区の3割の店", "千代田区は2位", "会員番号 4111111111111112"])
def test_not_personal_by_strict_rule(text):
    assert ops.find_personal(text) == [], text


@pytest.mark.parametrize("text, name", [("０９０ー１２３４ー５６７８", "電話番号"), ("03.1234.5678", "電話番号"), ("電話 0312345678", "電話番号"), ("050-1234-5678", "電話番号"), ("(03)12345678", "電話番号"), ("札幌市中央区北1条西2丁目", "住所"), ("京都市中京区寺町通御池上る上本能寺前町488番地", "住所"), ("横浜市西区みなとみらい2-3-1", "住所")])
def test_personal_strict(text, name):
    assert name in dict(ops.find_personal(text)), text


def test_hide_is_wider_and_repeatable():
    out, found = ops.hide("番号は0312345678、住所は港区芝公園4丁目です。[メールアドレス]")
    assert "0312345678" not in out and "芝公園" not in out and set(found) == {"電話番号", "住所"}
    assert ops.hide(out) == (out, [])


def test_numbers_match_whole():
    assert ops.numbers("月1,980円、10人、3.5倍") == {"1980", "10", "3.5"}
    assert not ops.numbers("月80円") <= ops.numbers("月980円")


def test_unexpected_error_ends_with_2():
    def boom():
        raise OverflowError("大きすぎる")
    with pytest.raises(SystemExit) as e:
        ops.run(boom)
    assert e.value.code == 2


def test_report_keeps_handwriting_without_growing(tmp_path):
    f = tmp_path / "r.md"
    ops.save_report(f, "本文")
    f.write_text(f.read_text() + "手で書いた\n")
    ops.save_report(f, "本文"), (one := f.read_text()), ops.save_report(f, "本文")
    assert f.read_text() == one and "手で書いた" in one


def test_urls():
    assert ops.same_page("https://www.a.jp/x/?utm_source=t&b=1") == ops.same_page("https://a.jp/x?b=1") != ops.same_page("https://a.jp/y")
    assert ops.is_sample("https://qa.example.jp/1") and not ops.is_sample("https://example-shop.jp/")


def test_bad_inputs_are_explained(box):
    (box.root / "business/research").mkdir(parents=True)
    for raw, message in (("壊れた{".encode(), "JSONとして読めません"), ("困りごと".encode("cp932"), "UTF-8ではありません"), (b"[1, 2]", "項目の集まり")):
        (box.root / "business/research/a.json").write_bytes(raw)
        assert message in box.run(R, "report", "--id", "a", code=None)


# ---- 調査 ----

def research():
    voice = lambda i, site: {"id": f"S{i}", "title": "t", "url": f"https://{site}/q{i}", "publisher": site, "kind": "困っている人の声", "published": "2026", "checked": "2026-12-25", "opened": True, "says": "x"}  # noqa: E731
    return {
        "id": "a", "answer": "答えの文", "question": "q", "scope": "s", "date": "2026-12-25",
        "searches": [{"query": "困る", "place": "X", "purpose": "困りごと", "result": "r"}, {"query": "無料で十分", "place": "X", "purpose": "反対の情報", "result": "見つからなかった"}],
        "sources": [voice(i, "a.jp" if i % 2 else "b.jp") for i in range(1, 8)] + [{**voice(9, "c.jp"), "kind": "公式ページ"}],
        "problems": [{"name": "p", "who": "w", "scene": "s", "now": "n", "pays": "1万円", "pay_kind": "お金", "pay_sources": ["S9"], "sources": ["S1", "S2"], "reason": "費用が合わない", "reason_detail": "d", "rank_reason": "払う人がいる"}],
        "budget": {"text": "月1万円まで", "source": "S9"},
        "alternatives": [{"name": "A", "type": "製品", "price": "100円", "price_source": "S9", "weak": "w"}, {"name": "手", "type": "手作業", "price": "なし", "price_source": "なし", "weak": "w"}],
        "conclusions": [{"text": "結論", "sources": ["S1", "S2", "S3", "S4", "S5"], "counter_query": "無料で十分", "counter_result": "見つからなかった", "type": "事実", "fit": "対象と同じ"}],
        "unknown": [{"what": "店の数", "how": "統計を開く", "change": "少なければ下げる"}], "next": ["n"],
    }


def test_research_ok_and_report(box):
    box.put("business/research/a.json", research())
    box.run(R, "report", "--id", "a")
    md = (box.root / "business/research/a.md").read_text(encoding="utf-8")
    assert "**答え**：答えの文" in md and "月1万円まで（[S9]" in md and "| 店の数 | 統計を開く | 少なければ下げる |" in md and "| 事実 | 結論 | 強い | 対象と同じ |" in md


def test_research_new_and_search(box):
    box.run(R, "new", "--id", "b", "--question", "だれが困っているか")
    box.run(R, "check", "--id", "b", code=1)
    box.run(R, "new", "--id", "b", "--question", "x", code=2)
    for i in (1, 2):
        box.run(R, "search", "--id", "b", "--query", f"言葉{i}", "--place", "X", "--purpose", "反対の情報", "--result", "なし")
    assert [x["query"] for x in box.get("business/research/b.json")["searches"]] == ["言葉1", "言葉2"]
    box.run(R, "search", "--id", "b", "--query", "言葉", code=2)


@pytest.mark.parametrize("change, message", [
    (lambda d: d["conclusions"][0].update(sources=["S1"]), "根拠が弱い"), (lambda d: [s.update(opened=False) for s in d["sources"][:4]], "根拠が弱い"), (lambda d: d["conclusions"][0].update(fit="別の対象"), "根拠が弱い"),
    (lambda d: [s.update(kind="周りの人の声") for s in d["sources"][:5]], "根拠が弱い"), (lambda d: d["problems"][0].update(pay_sources=[]), "お金を払っている根拠"), (lambda d: d["conclusions"][0].update(type="見つからなかった"), "3回以上"),
    (lambda d: d["searches"].pop(), "反対の情報"), (lambda d: d["conclusions"][0].update(sources=["S77"]), "資料「S77」がありません"), (lambda d: d["alternatives"].pop(), "製品だけです"), (lambda d: d["sources"][-1].update(kind="第三者記事"), "公式ページを開いて"),
    (lambda d: d["sources"][1].update(url="https://www.a.jp/q1/?utm_source=x"), "同じページを2回以上"), (lambda d: d["problems"][0].update(sources=["S7"]), "調べ終えたと言えません"), (lambda d: d["sources"][0].update(checked="2027-01-01"), "未来"),
    (lambda d: d["conclusions"][0].update(counter_result="問題ありませんでした。大丈夫です"), "反対の情報の資料の番号"), (lambda d: d["conclusions"].extend(d["conclusions"] * 5), "5件まで"),
])
def test_research_rejects(box, change, message):
    d = research()
    change(d)
    box.put("business/research/a.json", d)
    assert message in box.run(R, "check", "--id", "a", code=1)


def test_research_hosts(box):
    d = research()
    d["sources"][0]["opened"] = False
    box.put("business/research/a.json", d)
    d["sources"][0]["url"] = "https://www.a.jp/q1"
    box.put("business/research/a.json", d)
    assert box.run(R, "hosts", "--id", "a").startswith("www.a.jp\t")  # 許可の画面には、アドレスのまま入れる


def test_research_problem_strength():
    m = load(R)
    src = {f"S{i}": {"id": f"S{i}", "kind": "困っている人の声", "url": f"https://{'ab'[i % 2]}.jp/{i}", "opened": True} for i in range(6)} | {"P": {"id": "P", "kind": "公式ページ", "url": "https://c.jp/", "opened": True}, "Q": {"id": "Q", "kind": "公式ページ", "url": "https://c.jp/", "opened": False}}
    of = lambda n, pay=(), kind="お金": m.problem_strength({"sources": [f"S{i}" for i in range(n)], "pay_sources": list(pay), "pay_kind": kind}, src)  # noqa: E731
    assert [of(5, "P"), of(4, "P"), of(1, "P"), of(3), of(2), of(0, "P"), of(1, "Q"), of(1, "P", "時間だけ")] == ["強い", "中くらい", "中くらい", "中くらい", "弱い", "弱い", "弱い", "弱い"]


def test_research_unopened_price_and_stop(box):
    d = research()
    d["sources"][-1]["opened"] = False
    d["alternatives"][0]["price"] = "確かめていない（公式ページを開く許可がない）"
    box.put("business/research/a.json", d)
    assert "価格を確かめていません" in box.run(R, "check", "--id", "a", code=None)
    d = research() | {"stop": {"why": "決めた場所を全て調べた", "detail": "x"}}
    box.put("business/research/a.json", d)
    assert "1か所しか残っていません" in box.run(R, "check", "--id", "a", code=1)
    d["searches"] += [{"query": "困る", "place": p, "purpose": "困りごと", "result": "r"} for p in ("掲示板", "レビュー")]
    d["problems"][0]["sources"] = ["S7"]
    box.put("business/research/a.json", d)
    assert "検索の記録と合うか" in box.run(R, "check", "--id", "a")
    box.run(R, "report", "--id", "a")
    d["answer"] = "書き換えた答え"
    box.put("business/research/a.json", d)
    assert "今の記録から作ったものと違います" in box.run(R, "check", "--id", "a", code=1)


# ---- 案出し ----

WHO = ["一人で働く大工", "小学校の先生", "犬を飼う高齢者", "飲食店の店長", "引っ越す学生", "地域の自治会長", "通訳", "農家", "写真家", "家計を預かる親"]
Q = ("paying", "reach", "automatic", "testable", "no_permit", "better")


def ideas():
    revenue, channel, out = ["買い切り", "月額", "使った分"], ["検索", "X", "掲示板"], []
    for i, who in enumerate(WHO):
        out.append({"name": f"案{i}", "problem_from": "a/困りごと", "who_pays": who, "problem": f"{who}の困りごと{i}", "offer": f"道具{i}", "reason_to_choose": "b", "revenue": revenue[i % 3], "price": 1000, "price_basis": "仮", "cost_per_sale": 0, "cost_basis": "かからない",
                    "fee_rate": 0.04, "months": 5 if i % 3 == 1 else 1, "months_basis": "仮", "channel": channel[i % 3], "first10": "f", "reach_month": 1000, "reach_basis": "仮に置いた値", "buy_rate": 0.01, "buy_rate_basis": "仮に置いた値",
                    "human_work": [], "ai_runs_for_customers": False, "burden": "なし", "answers": {k: {"answer": "はい", "basis": "r"} for k in Q}, "decision": "外す", "decision_reason": "r"})
    for i in (0, 1):
        out[i].update(decision="候補にする", review={"verdict": "条件付きで進める", "worst_risk": "弱点", "answer": "a"}, to_check=["c"], rivals=[{"name": "r", "price": "0円", "source": "https://r.jp/", "checked": "2026-12-25", "lacks": "g"}])
    return {"id": "i", "research": ["a"], "date": "2026-12-25", "ideas": out, "recommend": "案1", "recommend_reason": "r"}


VOICE = [{"id": f"S{i}", "kind": "困っている人の声", "url": f"https://{'ab'[i % 2]}.jp/{i}", "opened": True} for i in range(1, 6)]
STUDY = {"problems": [{"name": "困りごと", "pay_kind": "お金", "sources": [s["id"] for s in VOICE], "pay_sources": ["S1"]}], "sources": VOICE}


def test_ideas_ok_and_numbers(box):
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][1]["human_work"] = [{"what": "電話で確かめる", "when": "お客さん1人ごとに毎月", "minutes": 3}, {"what": "登録", "when": "最初だけ", "minutes": 60}]
    d["ideas"][1]["answers"]["automatic"]["answer"] = "いいえ"
    box.put("business/ideas/i.json", d)
    assert "burden に、増える手間" in box.run(I, "report", "--id", "i")  # 人の作業が残る案は、外さずに負担を示す
    md = (box.root / "business/ideas/i.md").read_text(encoding="utf-8")
    assert "最初の月は9,600円、払う人がたまった後は9,600円（最初の月から）" in md and "最初の月は9,600円、払う人がたまった後は48,000円（約5か月後）" in md  # 1,000人×1%×960円。月額は、5か月分のお客さんがたまる
    assert "あなたが残せる案" in md and "| 案2 |" in md[:md.index("## 比べた全ての案")]  # 必ず外す条件に当たらない案は、本人に見せる
    assert "| 10,000円 | 11人 | 1,100人 |" in md and "| 10,000円 | 11人 | 220人 |" in md          # 10,000÷960=10.4→11人、÷1%、月額は÷5か月
    assert "見込みの50人なら、毎月約150分" in md and md.index("## 案1") < md.index("## 案0")      # 勧める案を先に出す


@pytest.mark.parametrize("change, message", [
    (lambda d: d["ideas"].pop(), "10件以上"), (lambda d: [x.update(channel="X") for x in d["ideas"]], "知らせる方法が3種類"),
    (lambda d: d["ideas"][3].update({k: d["ideas"][4][k] for k in ("who_pays", "problem", "offer")}), "ほぼ同じ"), (lambda d: d["ideas"][0].update(cost_per_sale=1000), "何件売れても利益が出ない"), (lambda d: d["ideas"][0].update(price=-5), "0以上"),
    (lambda d: d["ideas"][0]["answers"]["paying"].update(answer="いいえ"), "候補にできません"), (lambda d: d["ideas"][0]["answers"]["better"].update(answer="いいえ"), "候補にできません"), (lambda d: d["ideas"][0].pop("rivals"), "必要な項目がありません：rivals"), (lambda d: d["ideas"][5]["answers"]["better"].update(answer="いいえ"), "今ある方法（rivals）"), (lambda d: d["ideas"][5].update(problem_from="a/ない"), "problem_from に"),
    (lambda d: d["ideas"][0].update(ai_runs_for_customers=True), "使った分だけ払うAPIの料金"), (lambda d: d["ideas"][0].update(human_work=[{"what": "訪問", "when": "毎月", "minutes": 60}]), "automatic が「はい」"),
    (lambda d: d["ideas"][0]["answers"]["automatic"].update(answer="いいえ"), "human_work に"), (lambda d: d["ideas"][0]["review"].update(verdict="やめる"), "判定が「やめる」"), (lambda d: d["ideas"][0].pop("to_check"), "to_check"),
    (lambda d: d.update(recommend="案9"), "候補にした案の名前"), (lambda d: d["ideas"][0]["rivals"][0].update(source="https://example.com/"), "見本用"), (lambda d: d.update(research=["zz"]), "zz.json がありません"),
])
def test_ideas_rejects(box, change, message):
    box.put("business/research/a.json", STUDY)
    d = ideas()
    change(d)
    box.put("business/ideas/i.json", d)
    assert message in box.run(I, "check", "--id", "i", code=1)


def test_ideas_weak_problem_and_many_viewers(box):
    d = ideas()
    box.put("business/research/a.json", STUDY | {"problems": [STUDY["problems"][0] | {"sources": ["S1"], "pay_sources": []}]})
    box.put("business/ideas/i.json", d)
    out = box.run(I, "check", "--id", "i", code=1)
    assert out.count("根拠が弱いため、候補にできません") == 2  # 外した案は止めない
    box.put("business/research/a.json", STUDY)
    d["ideas"][0]["reach_month"] = 100
    box.put("business/ideas/i.json", d)
    assert "見込みの100人の10倍を超えています" in box.run(I, "check", "--id", "i")


def test_ideas_ads(box):
    """広告の案では、お客さんは払わない。受け取る金額が1円に満たなくても、0円と出さない。"""
    box.put("business/research/a.json", STUDY)
    d = ideas()
    d["ideas"][0].update(revenue="広告", price=0.5, fee_rate=0, months=6)
    box.put("business/ideas/i.json", d)
    box.run(I, "report", "--id", "i")
    md = (box.root / "business/ideas/i.md").read_text()
    assert "使う人1人から1か月に受け取る広告のお金：0.5円" in md and "使う人がたまった後は30円（約6か月後）" in md and "| 使っている人 |" in md and "使い始め" in md
    assert md.index("仮に置いて計算した値") < md.index("| 案 | お金を払う人 |")
    d["ideas"][0]["price"] = 0.9
    box.put("business/ideas/i.json", d)
    assert "今の記録から作ったものと違います" in box.run(I, "check", "--id", "i", code=1)


def test_ideas_dropped_need_less_and_paying_follows_research(box):
    box.put("business/research/a.json", STUDY | {"problems": [STUDY["problems"][0] | {"pay_kind": "時間だけ"}]})
    d = ideas()
    for x in d["ideas"][2:]:
        for k in ("price", "price_basis", "months", "reach_month", "buy_rate", "human_work"):
            x.pop(k)
    box.put("business/ideas/i.json", d)
    assert "paying は「はい」にできません" in box.run(I, "check", "--id", "i", code=1)
    for x in d["ideas"]:
        x["answers"]["paying"]["answer"] = "まだ分からない"
    box.put("business/ideas/i.json", d)
    box.run(I, "report", "--id", "i")
    assert "計算していない" in (box.root / "business/ideas/i.md").read_text()


def test_ideas_none_left_and_sample_source(box):
    box.put("business/research/a.json", STUDY | {"sources": [VOICE[0] | {"url": "https://qa.example.jp/1"}]})
    d = ideas()
    for x in d["ideas"]:
        x["decision"] = "外す"
    box.put("business/ideas/i.json", d)
    assert "recommend は「なし」" in box.run(I, "check", "--id", "i", code=1)
    d["recommend"] = "なし"
    box.put("business/ideas/i.json", d)
    assert "説明の見本用" in box.run(I, "report", "--id", "i")
    assert "勧められる案はありません" in (box.root / "business/ideas/i.md").read_text(encoding="utf-8")


# ---- 需要の確認 ----

PLAN = "business/m/validation.json"


MONEY = ["--profit", "30000", "--price", "980", "--fee", "0.036", "--cost", "30", "--keep", "6", "--reach", "1100", "--buy", "0.1"]  # 目標に届く登録率は5%
SALE = {"how": "手作業で渡す", "price": "月980円", "invite": 29, "collect_days": 60, "within_days": 14}
ME = "2026-12-20T08:00:00+09:00,me,visit,X,iPhone\n"  # 公開した後に、自分で確かめた記録


def make(box, answered=True, started=True, **kw):
    box.run(V, "new", "--business", "m", "--id", "H1", "--idea", "案", "--text", "店主は登録する", "--event", "signup", *MONEY, "--stop", "0.02", "--days", "28", "--record", "plan")
    d = box.get(PLAN)
    d |= {"name": "カケイ", "name_checked": "同じ名前の商標は見つからない", "price": "月980円（税込み）", "what": "写真から一覧を作る", "spend": "0円", "public_info": "氏名を紹介ページに載せる", "places": ["X"], "second_try": "記事", "other_events": [], "first_sale": dict(SALE), "money_basis": dict.fromkeys(("cost", "keep", "reach", "buy"), "仮に置いた"), "advice": "始める", "advice_reason": "r", "rivals": [{"name": "A", "price": "無料", "source": "https://a.jp/", "checked": "2026-12-14", "why_pay": "写真から作れる"}]} | kw
    d["hypotheses"][0] |= {"if_wrong": "w", "method": "m"}
    box.put(PLAN, d)
    box.decide("plan", "需要を確かめる計画", PLAN, answered)
    if answered and started:
        box.run(V, "start", "--business", "m", "--date", "2026-12-15", "--url", "https://a.jp/")
    return d


def events(box, visits, signups, name="signup", day=20, extra="", internal="me"):
    rows = [f"2026-12-{day}T10:00:00+09:00,u{i},visit,X,iPhone" for i in range(visits)] + [f"2026-12-{day}T11:00:00+09:00,u{i},{name},X,iPhone" for i in range(signups)]
    box.put("e.csv", "time,visitor,event,source,user_agent\n" + ME + "\n".join(rows) + "\n" + extra)
    people = box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "".join(f"p{i}@b.co,{name},2026-12-{day}T02:00:00Z,,,k{i},u{i}\n" for i in range(signups)))
    return ["tally", "--business", "m", "--events", "e.csv", "--internal", internal, "--signups", people]


@pytest.mark.parametrize("visits, signups, today, want", [
    (118, 5, "2026-12-25", "まだ判断できない"), (226, 9, "2026-12-25", "需要はあるが目標に届かない"), (226, 12, "2026-12-25", "需要がある"), (226, 8, "2026-12-25", "やめる"), (59, 0, "2026-12-25", "やめる"), (58, 0, "2026-12-25", "まだ判断できない"),
    (100, 9, "2026-12-25", "まだ判断できない"), (100, 12, "2026-12-25", "需要がある"), (100, 9, "2027-01-12", "需要がある"), (1000, 8, "2026-12-25", "やめる"), (1000, 9, "2026-12-25", "需要はあるが目標に届かない"), (1000, 29, "2026-12-25", "需要がある"), (226, 8, "2026-12-20", "まだ判断できない"), (100, 3, "2027-01-12", "見に来た人が足りない"), (100, 3, "2027-01-11", "まだ判断できない"),
])
def test_validation_judge(box, visits, signups, today, want):
    make(box)
    box.run(V, *events(box, visits, signups), today=today)
    assert f"| H1 | {want} |" in box.run(V, "judge", "--business", "m", today=today)


def test_validation_old_tally_is_not_final(box):
    make(box)
    box.run(V, *events(box, 100, 3))
    assert "数え直してから" in box.run(V, "judge", "--business", "m", today="2027-01-12", code=2)
    box.put("e.csv", "time,visitor,event,source\n2026-12-20T10:00:00+09:00,u1,visit,X\n")
    assert "user_agent の列がありません" in box.run(V, "tally", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", "dist/m/people.csv", code=2)
    box.put("e.csv", "time,visitor,event,source,user_agent\n2026-12-20T10:00:00+09:00,u1,visit,X,Mozilla/5.0 (KHTML, like Gecko; compatible; GPTBot/1.2)\n")
    assert "列が、1行目より多く" in box.run(V, "tally", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", "dist/m/people.csv", code=2)


def test_validation_tally_excludes(box):
    make(box)
    extra = "\n".join(["2026-12-20T09:00:00+09:00,me,signup,X,iPhone", "2026-12-20T09:00:00+09:00,b1,visit,X,Mozilla (compatible; Googlebot/2.1)", "2026-12-20T12:00:00+09:00,u0,visit,X,iPhone", "2027-01-20T23:59:00+09:00,late,visit,X,iPhone", "2026-12-14T15:00:00Z,ok1,visit,note,CUBOT P40", "2026-12-20T09:00:00+09:00, u1 ,signup,X,iPhone"])
    assert "より前に、自分たちでも自動巡回でもない記録が1件" in box.run(V, *events(box, 10, 0, extra="2026-12-14T23:59:00+09:00,early,visit,X,iPhone"), code=2)  # 公開した日を遅く書いて、都合の悪い記録を外せない
    args = events(box, 10, 0, extra=extra, internal="me")
    box.put("dist/m/people.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\np1@b.co,signup,2026-12-20T00:00:00Z,,,k1,u1\nme@b.co,signup,2026-12-20T00:00:00Z,,,km,me\n")  # u1 の登録と、自分たちの試しの登録
    out = box.run(V, *args)
    r = box.get("business/m/tally.json")["by_id"]["H1"]
    assert (r["visitors"], r["acted"]) == (11, 1)  # 日本時間で12月15日になる ok1 は数え、CUBOTという端末を自動巡回と間違えない
    assert "note" in out and "期間の外）：visit 1件" in out and "自分たち）：visit 1件、signup 1件" in out


def test_validation_owner_is_never_counted(box):
    make(box)
    assert "--internal が空です" in box.run(V, *events(box, 10, 1, internal=" "), code=2)
    assert "記録にありません：mee" in box.run(V, *events(box, 10, 1, internal="mee"), code=2)


def test_validation_last_choice_counts(box):
    """選び直した人は、最後に選んだものだけで数える。"""
    make(box, other_events=["free_only"])
    extra = "2026-12-20T12:00:00+09:00,u0,free_only,X,iPhone\n2026-12-20T10:30:00+09:00,u1,free_only,X,iPhone"
    box.run(V, *events(box, 10, 2, extra=extra))
    r = box.get("business/m/tally.json")
    assert r["by_id"]["H1"]["acted"] == 1 and r["others"] == {"free_only": 1}


def signups(box, invited, choice="signup", sent="2026-12-30T01:00:00Z", more=(), total=0):
    """登録した人の一覧。invited 人は案内済み。total を渡すと、その人数になるまで、まだ案内していない人を足す。visitor は、events が作る記録の u0、u1、…と同じ。"""
    rows = [f"a{i}@b.co,{choice},2026-12-20T02:00:00Z,{'x' if i == 0 else ''},{sent},k{i},u{i}" for i in range(invited)] + [f"n{i}@b.co,{choice},2026-12-20T03:00:00Z,,,m{i},u{invited + i}" for i in range(max(total - invited, 0))]
    return box.put("dist/m/s.csv", "email,choice,time,stopped_at,invited_at,stop_key,visitor\n" + "\n".join([*rows, *more]) + "\n")


@pytest.mark.parametrize("invited, paid, today, want", [
    (29, 3, "2027-01-14", "作ることを勧める"), (29, 2, "2027-01-14", "あなたが決める"), (29, 0, "2027-01-14", "やめることを勧める"), (29, 3, "2027-01-13", "まだ判断できない"),
    (28, 5, "2027-01-14", "案内を続ける"), (28, 5, "2027-03-13", "あなたが決める"), (28, 0, "2027-03-12", "案内を続ける"), (0, 0, "2027-03-13", "あなたが決める"),
])
def test_sold(box, invited, paid, today, want):
    """公開は12月15日、需要の確認は28日間、登録を集めるのは60日で3月12日まで。支払いは案内から14日待つ。期間の全体で1,030人が見て55人が登録した（1か月あたり1,100人を超える）。"""
    make(box)
    box.run(V, *events(box, 1030, 55))
    out = box.run(V, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, invited, total=55), "--paid", box.put("dist/m/p.csv", "email,paid_at,refunded_at\n" + "".join(f"A{i}@b.co,2026-12-31,\n" for i in range(paid))), today=today)
    assert f"結果：{want}" in out
    final = want not in ("案内を続ける", "まだ判断できない")
    assert (box.root / "business/m/sold.json").is_file() == final
    if final:
        assert "@" not in (box.root / "business/m/sold.json").read_text()
        assert "もう判定しています" in box.run(V, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", "dist/m/s.csv", "--paid", "dist/m/p.csv", today=today, code=2)
        box.run(V, "check", "--business", "m", today=today)
        f = box.root / "business/m/sold.md"
        f.write_text(f.read_text().replace("AIの意見", "意見"))
        assert "今の記録から作ったものと違います" in box.run(V, "check", "--business", "m", today=today, code=1)


def test_sold_numbers(box):
    """期間の全体で1,031人中55人が登録し、30人（無料だけを選んだ1人も含む）中3人が払った：1,100人×5.3%×10%×6か月×914.72円。見る人数は、計画の1,100人と、実際の1か月あたり1,105人の、少ないほう。"""
    make(box, other_events=["free_only"])
    box.run(V, *events(box, 1030, 55, extra="2026-12-20T09:00:00+09:00,uf,visit,X,iPhone\n2026-12-20T09:30:00+09:00,uf,free_only,X,iPhone\n"))
    out = box.run(V, "sold", "--business", "m", "--events", "e.csv", "--internal", "me", "--signups", signups(box, 29, more=["f@b.co,free_only,t,,2026-12-30T01:00:00Z,kf,uf"], total=55), "--paid", box.put("dist/m/p.csv", "email,paid_at,refunded_at\na0@b.co,2026-12-31,\na1@b.co,2026-12-31T01:00:00Z,\na1@b.co,2027-01-31,\na2@b.co,2026-12-31,\nz@b.co,2026-12-31,\na3@b.co,2027-01-14,\n"), today="2027-01-14")
    assert "30人に案内し、3人が払いました（10.0%" in out and "期限の2027-01-13より後に払った人が1人" in out and f"利益は月{round(1100 * 55 / 1031 * 3 / 30 * 6 * 914.72):,}円" in out and "28日間の全体（1,031人が見て、登録は55件）" in out and "1人は、案内した人の一覧にありません" in out


LETTER = "カケイのご案内です。\n月980円で使えます。\n{{氏名}}　{{住所}}　{{メールアドレス}}\n今後のお知らせが不要な方：{{配信停止}}"


def letter(box, text=LETTER, code=0, args=(), env=None, **kinds):
    box.put("business/m/invite.txt", f"件名：公開のご案内\n{text}")
    box.put("business/m/invite.json", {"owner_record": "sell", "sentences": split(f"公開のご案内\n{text}", **{"980円": ("商品の事実", "月980円"), **kinds})})
    return box.run(V, "letter", "--business", "m", *args, code=code)


def test_letter(box, monkeypatch):
    make(box), box.product("m", stage="予定")
    box.run(V, *events(box, 226, 12))
    assert "「予定」のまま" in letter(box, code=1)
    box.product("m", stage="手作業で提供中")
    for old, message in (("{{氏名}}", "送る人の名前"), ("{{配信停止}}", "配信を止めるページ"), ("{{メールアドレス}}", "受付先"), ("月980円で使えます。", "計画の値段")):
        assert message in letter(box, LETTER.replace(old, ""), 1), old
    assert "住所がありません" in letter(box, LETTER.replace("{{住所}}", "")) and "値が書かれています" in letter(box, LETTER + "\n090-1234-5678", 1)
    letter(box)
    send = ("--signups", signups(box, 1, sent="", more=["b@b.co,signup,t,,,kb,u1", "c@b.co,free_only,t,,,kc,u2", "d@b.co,signup,t,,2026-12-30T01:00:00Z,kd,u3", "me@b.co,signup,t,,,km,me"]), "--internal", "me", "--stop-url", "https://a.jp/stop.html")
    letter(box, args=send, code=2)  # 本人の答えがなければ、送る文を作らない
    box.decide("sell", "需要の確認の後", "business/m/invite.txt")
    assert "OWNER_" in letter(box, args=send, code=2)
    for k in ("NAME", "ADDRESS", "EMAIL"):
        monkeypatch.setenv(f"OWNER_{k}", f"値{k}")
    assert "1人" in letter(box, args=send)
    (one,) = box.get("dist/m/invite.json")
    assert one["to"] == "b@b.co" and "値NAME" in one["message"] and "https://a.jp/stop.html?k=kb" in one["message"]


def test_validation_sample_still_works(box):
    """手順書を試す題材が、今のプログラムで動くか。形を変えたときに、題材だけが古くなることを見つける。"""
    import shutil
    from conftest import SKILLS
    shutil.copytree(SKILLS / "validate/evals/too-early-to-decide/files", box.root, dirs_exist_ok=True)
    out = box.run(V, "tally", "--business", "menu", "--events", "events.csv", "--internal", "owner-phone,dev-1", "--signups", "signups.csv", code=None)  # 一覧の9人のうち4人は、自分たちの試しの登録
    assert "結果：集計しました" in out
    assert "| H1 | まだ判断できない | 118人が見て、登録は5件" in box.run(V, "judge", "--business", "menu")


def test_validation_wrong_event_name_stops(box):
    make(box)
    assert "計画にない名前です：sign_up" in box.run(V, *events(box, 100, 20, name="sign_up"), code=1)
    assert "数え直してから判定" in box.run(V, "judge", "--business", "m", code=2)


def test_validation_bad_rows(box):
    make(box)
    assert "4行目" in box.run(V, *events(box, 0, 0, extra="きのう,u1,visit,X,iPhone"), code=2)


def test_validation_goalposts_and_answer(box):
    d = make(box, answered=False)
    box.run(V, "check", "--business", "m")
    box.run(V, "plan", "--business", "m")
    assert "待っています" in box.run(V, *events(box, 10, 1), code=1)  # 本人の答えの前に、判定へ進めない
    make_again = ["new", "--business", "m", "--id", "H1", "--idea", "案", "--text", "t", "--event", "signup", *MONEY, "--stop", "0.01", "--days", "28", "--record", "plan"]
    assert "--replace" in box.run(V, *make_again, code=2)
    box.decide("plan", "需要を確かめる計画", PLAN)
    assert "本人が答えた後の計画" in box.run(V, *make_again, "--replace", code=2)
    d["hypotheses"][0]["pass_count"] = 3
    box.put(PLAN, d)
    out = box.run(V, "check", "--business", "m", code=1)
    assert "計算と違います" in out and "中身が変わっています" in out


@pytest.mark.parametrize("change, message", [
    (lambda d: d["hypotheses"][0].update(go_rate=0.04), "目標から計算した登録率（5%）と違います"), (lambda d: d["money"].update(profit=100000), "目標から計算した登録率（16.67%）と違います"), (lambda d: d.update(price="月1,980円"), "計算に使った値段"),
    (lambda d: d["first_sale"].update(invite=10), "invite は29です"), (lambda d: d["first_sale"].update(price="月100円"), "紹介ページと違う値段"), (lambda d: d["money"].update(reach=50), "紹介ページで届く率ではない"), (lambda d: d["hypotheses"][0].update(event="visit"), "ページを見た後の行動"),
])
def test_validation_plan_rejects(box, change, message):
    d = make(box, answered=False)
    change(d)
    box.put(PLAN, d)
    assert message in box.run(V, "check", "--business", "m", code=1)


def test_validation_no_reason_to_pay(box):
    d = make(box)
    d["rivals"][0]["why_pay"] = "書けない"
    box.put(PLAN, d)
    assert "「始めない」にするか" in box.run(V, "check", "--business", "m", code=1)


def test_validation_plan_text(box):
    make(box)
    box.run(V, "plan", "--business", "m")
    f = box.root / "business/m/plan.md"
    f.write_text(f.read_text() + "手で書いた説明\n")
    box.run(V, "plan", "--business", "m")
    md = f.read_text()
    assert "来た順に226人目までの人のうち、登録が9件以上" in md and "来た順に226人目までを使います" in md and "月980円" in md and "手で書いた説明" in md
    assert "| 最初の月に残る金額 | 約5,031円 |" in md and "約6か月後" in md and "公開した日から28日間" in md and "案内する人数は29人です" in md and "約580人に紹介ページを見てもらう" in md and "作ろうとしている商品：写真から一覧を作る" in md


def test_validation_design_and_rate(box):
    for a in (("0.05", "0.05"), ("0", "0.05"), ("0.05", "0.051")):
        box.run(V, "design", "--stop", a[0], "--go", a[1], code=2)
    args = {"profit": 30000, "price": 980, "fee": 0.036, "cost": 30, "keep": 6, "reach": 1000, "buy": 0.1}
    rate = lambda code=0, **kw: box.run(V, "rate", *(x for k, v in (args | kw).items() for x in (f"--{k}", v)), code=code)  # noqa: E731
    out = rate()
    assert "33人" in out and "| 利益の目標に届く登録率 | 5.5%" in out and "| 続く月数が半分だったとき | 11% |" in out
    assert "続く月数が半分" not in rate(keep=1)
    assert "何人が払っても利益が出ません" in rate(2, price=20) and "100%を超える" in rate(reach=10)
    assert "| 利益の目標に必要な、お金を払っている人 | 5人 |" in rate(profit=10000, price=2900, fee=0.3, cost=30)  # 小数の誤差で1人増えない


def test_miss_probability_in_document():
    """手順書に書いた「見逃す間違いは約22%」を、正確な計算で確かめる。"""
    from math import comb
    m = load(V)
    for s, g in ((0.01, 0.03), (0.02, 0.05), (0.05, 0.15)):
        n, c, z = m.design(s, g)
        b = lambda k, i, p: comb(k, i) * p ** i * (1 - p) ** (k - i)  # noqa: E731
        miss = (1 - g) ** z + sum(b(z, i, g) * sum(b(n - z, j, g) for j in range(c - i)) for i in range(1, c))
        assert 0.20 <= miss <= 0.225


GOOD = """<html lang="ja"><head><title>t</title><meta name="description" content="d"><meta name="viewport" content="w"></head><body><h1>カケイ</h1><p>今は準備中です。</p><p>月980円（税込み）で使える予定です。</p><div class="card">説明</div>
<form data-signup><input type="email" name="email"><label><input type="radio" name="choice" data-event="signup">この値段で使いたい</label><p data-consent>公開したらメールで1回お知らせします。</p></form><a href="/privacy"><span>プライバシーポリシー</span></a><script src="track.js" data-api="https://r.jp" defer></script></body></html>"""
INFO = {"soon": "今は準備中です。", "price": "月980円（税込み）で使える予定です。", "after_signup": "公開したらメールで1回お知らせします。"}


def page(box, text=GOOD, code=0, info=INFO, **kinds):
    f = box.put("p.html", text)
    body = load(V).page_said(text)
    box.put("p.sentences.json", {**info, "sentences": split(body, **{"980円": ("商品の事実", "月980円"), "1,980円": ("商品の事実", "月980円"), **kinds})})
    return box.run(V, "page", "--business", "m", "--html", f, code=code)


@pytest.mark.parametrize("old, new, message", [
    ("今は準備中です。", "", "まだ使えないことを伝える文"), ("月980円（税込み）で使える予定です。", "お手ごろな値段です。", "値段を伝える文"), ("<form data-signup>", "<!-- 今は準備中です。 --><form data-signup>", None),
    ('<a href="/privacy"><span>プライバシーポリシー</span></a>', "プライバシーポリシー", "リンクがありません"), ('href="/privacy"', 'href="#"', "行き先のない"), ('data-event="signup"', "checked", "を数える操作がありません"),
    ('<input type="radio"', '<input type="checkbox" checked>', "最初から選ばれて"), ("説明", "満足度No.1", "根拠のアドレスがないと"), ("説明", "5人の店で使われ、喜びの声が届いています。", "事実として読まれる可能性"), ("説明", '<a href="https://www.paypal.com/x">払う</a>', "支払いを受け取る"),
    ("説明", '<a href="https://buy.stripe.com/x">払う</a>', "支払いを受け取る"), ("<title>t</title>", "", "題名"), ("説明", '<img src="a.png" alt="満足度No.1">', "根拠のアドレスがないと"), ("<title>t</title>", "<title>業界No.1</title>", "根拠のアドレスがないと"), ('<p data-consent>', "<p>", "同意の文"), ("track.js", "other.js", "track.js"),
])
def test_page(box, old, new, message):
    make(box), box.product("m", stage="予定")
    assert old in GOOD
    page(box)
    page(box, GOOD.replace(old, new), 1 if message else 0, 声が=("事実を伝える文ではない", "")) if not message else None
    if message:
        no = ("事実を伝える文ではない", "")
        assert message in page(box, GOOD.replace(old, new), 1, **{"声が": no, "No.1": no})


def test_page_price_and_soon_must_match(box):
    make(box), box.product("m", stage="予定")
    wrong = GOOD.replace("月980円", "月1,980円")
    out = page(box, wrong, 1, INFO | {"price": "月1,980円（税込み）で使える予定です。"})
    assert "ページの値段の文" in out and "商品の事実にない数字です：1980" in out
    late = GOOD.replace("<p>今は準備中です。</p>", "").replace("</form>", "</form><p>今は準備中です。</p>")
    assert "申込みの操作より前" in page(box, late, 1)
    assert "まだ使えないと分かりません" in page(box, GOOD.replace("今は準備中です。", "開店の準備をお手伝い。"), 1, INFO | {"soon": "開店の準備をお手伝い。"})


def test_receiver_works(tmp_path):
    """登録を受け取る部品を、Nodeで動かす。Nodeがなければ飛ばす。"""
    import shutil
    import subprocess
    from pathlib import Path
    if not shutil.which("node"):
        pytest.skip("Nodeがありません")
    r = subprocess.run(["node", "--experimental-sqlite", "--no-warnings", str(Path(__file__).parent / "receiver.mjs")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
