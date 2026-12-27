"""商品の案を同じ条件で比べる。計算、案の広がり、外す条件を調べ、本人が選ぶための文を作る。

  new     --id ID --research 調査のID   business/ideas/ID.json のひな形を作る
  check   --id ID                       合格の基準を満たすかを調べる
  report  --id ID                       business/ideas/ID.md を作る（検査に通ったときだけ）
"""

import argparse
import importlib.util
import itertools
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

# 答えは「はい」「いいえ」「まだ分からない」。(表に出す問い, 「いいえ」なら必ず外すか)
QUESTIONS = {
    "paying": ("この困りごとに、今お金を払っている人がいるか", True),
    "reach": ("お金をかけずに、最初のお客さん10人に知らせる方法があるか", False),
    "automatic": ("作る、公開する、集客する、売る、問い合わせに答える、の全てを自動で回せるか", False),
    "testable": ("お金をかけずに、作る前に需要を確かめられるか", False),
    "no_permit": ("許可、届出、資格がなくても始められるか", False),
    "better": ("今ある方法ではなく、これにお金を払う理由があるか", True),
}
WORK = {"what": "text", "when": ("one", ["最初だけ", "毎月", "新しいお客さん1人ごと", "お客さん1人ごとに毎月"]), "minutes": "money"}
CORE = {  # 外す案も含めて、全ての案に書くもの
    "name": "text", "who_pays": "text", "problem": "text", "problem_from": "text", "offer": "text",
    "revenue": ("one", ["買い切り", "月額", "使った分", "手数料", "広告", "受託"]), "channel": "text",
    "answers": {k: {"answer": ("one", ["はい", "いいえ", "まだ分からない"]), "basis": "text"} for k in QUESTIONS},
    "decision": ("one", ["候補にする", "外す"]), "decision_reason": "text", "burden": "text",
}
FULL = {  # 候補にする案だけに書くもの。外す案に書いてもよい
    "reason_to_choose": "text", "price": "money", "price_basis": "text", "per?": "plus", "cost_per_sale": "money", "cost_basis": "text", "fee_rate": "rate",
    "months": "plus", "months_basis": "text", "first10": "text", "reach_month": "int", "reach_basis": "text", "buy_rate": "rate", "buy_rate_basis": "text",
    "human_work": ("list", WORK, 0), "ai_runs_for_customers": "bool",
    "rivals": ("list", {"name": "text", "price": "text", "source": "url", "checked": "date", "lacks": "text"}, 1),
    "review": {"verdict": ("one", ["進める", "条件付きで進める", "やめる"]), "worst_risk": "text", "answer": "text"}, "to_check": ("texts", 1),
}
SPEC = {
    "id": "text", "research": ("texts", 1), "date": "date", "ideas": ("list", CORE | {k.rstrip("?") + "?": v for k, v in FULL.items()}, 10),
    "recommend": "text", "recommend_reason": "text",
}
NEED = {k for k in FULL if not k.endswith("?")}
BULK = re.compile(r"年額|年払い|円\s*[/／]\s*年|1年|年間|半年|一括|(?<!\d)(?:[2-9]|1[0-2])\s*(?:か|ヶ|ケ|カ|ヵ|ヶ|箇|個)月\s*(?:分|ごと|毎|おき|プラン|払い)|年\s*[\d,]+\s*円|(?i:annual|yearly)")  # まとめて払う値段の書き方


def paid_as(x: dict) -> str:
    return f"{x['revenue']}。{x['per']:g}か月分をまとめて払う" if x.get("per", 1) != 1 else x["revenue"]


GOALS = (10_000, 100_000, 300_000)  # 月の利益。どの規模で成り立つかを見るための目盛りで、目標ではない


def path(i: str, ext: str) -> Path:
    return ops.ROOT / "business" / "ideas" / f"{ops.slug(i)}.{ext}"


def numbers(x: dict) -> dict:
    """1件売れたときに残る金額、必要な件数と人数、今の見込みでの月の利益。

    月額、使った分、手数料、広告は、1人が続ける月数の分だけ、お客さんがたまる。
    毎月の新しい人×払い続ける月数が、落ち着いたときに払っている人の数になる。
    """
    left = round(x["price"] * (1 - x["fee_rate"]) / x.get("per", 1) - x["cost_per_sale"], 6)  # 年払いなどは、1か月分に直す
    months = x["months"] if x["revenue"] in ("月額", "使った分", "手数料", "広告") else 1
    new = x["reach_month"] * x["buy_rate"]
    need = {}
    for g in GOALS:
        payers = math.ceil(round(g / left, 6)) if left > 0 else None
        visitors = math.ceil(round(payers / months / x["buy_rate"], 6)) if payers and x["buy_rate"] > 0 else None
        need[g] = (payers, visitors)
    return {"left": left, "first": new * left, "profit": new * months * left, "new": new, "months": months, "need": need}


def hours(x: dict) -> float:
    """お客さんがたまった後に、毎月残る人の作業（分）。最初だけの作業は含めない。"""
    n = numbers(x)
    times = {"最初だけ": 0, "毎月": 1, "新しいお客さん1人ごと": n["new"], "お客さん1人ごとに毎月": n["new"] * n["months"]}
    return sum(w["minutes"] * times[w["when"]] for w in x["human_work"])


def unit(x: dict) -> str:
    """1件で残る金額が、1か月分か1回分か。"""
    return "1か月分" if x["revenue"] in ("月額", "使った分", "手数料", "広告") else "1回分"


def research_of():
    spec = importlib.util.spec_from_file_location("research", Path(__file__).resolve().parents[2] / "research/scripts/research.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def examine(d: dict, pb: ops.Problems) -> None:
    if not ops.check(d, SPEC, "案", pb):
        return
    ideas, found = d["ideas"], {}
    for r in d["research"]:
        f = ops.ROOT / "business" / "research" / f"{ops.slug(r, '調査のid')}.json"
        if not f.is_file():
            pb.error("調査", f"business/research/{r}.json がありません。調査を先に終えてください")
            continue
        src = {s["id"]: s for s in ops.load(f).get("sources", [])}
        found |= {f"{r}/{p.get('name')}": p | {"strength": research_of().problem_strength(p, src)} for p in ops.load(f).get("problems", [])}
        if bad := [s["id"] for s in ops.load(f).get("sources", []) if ops.is_sample(s.get("url", ""))]:
            pb.note("調査", f"{r} の資料{len(bad)}件が、説明の見本用のアドレスです。確かめられないため、これだけに頼る案の paying は「まだ分からない」にしてください")
    names = [ops.normalize(x["name"]) for x in ideas]
    if len(set(names)) != len(names):
        pb.error("案", "同じ名前の案があります")
    for key, label in (("who_pays", "お金を払う人"), ("revenue", "お金の受け取り方"), ("channel", "知らせる方法")):
        if len({ops.normalize(x[key]) for x in ideas}) < 3:
            pb.error("案の広がり", f"{label}が3種類に届きません。{label}を変えた案を加えてください")
    for x, y in itertools.combinations(ideas, 2):
        if ops.similarity(x["who_pays"] + x["problem"] + x["offer"], y["who_pays"] + y["problem"] + y["offer"]) >= 0.6:
            pb.error("案の広がり", f"「{x['name']}」と「{y['name']}」がほぼ同じです。片方を別の案に替えてください")
    kept = [x for x in ideas if x["decision"] == "候補にする"]
    for x in ideas:
        w, ans = f"案「{x['name']}」", {k: t["answer"] for k, t in x["answers"].items()}
        p = found.get(x["problem_from"])
        if found and not p:
            pb.error(w, f"problem_from に、もとにした困りごとを「調査のid/困りごとの名前」の形で書いてください：{'、'.join(list(found)[:5])}")
        elif p and p.get("pay_kind") != "お金" and ans["paying"] == "はい":
            pb.error(w, f"調査では、払っているものが「{p.get('pay_kind')}」です。paying は「はい」にできません。別の根拠があるなら、調査に加えてください")
        if x["decision"] == "外す":
            if not any(ans[k] == "いいえ" for k, (_, must) in QUESTIONS.items() if must) and x.get("review", {}).get("verdict") != "やめる" and not (NEED <= x.keys() and numbers(x)["left"] <= 0):
                pb.note(w, "必ず外す条件には当たっていません。「あなたが残せる案」として、理由と負担を報告書に載せます")
            for k in ("better", "paying"):
                if ans[k] == "いいえ" and not x.get("rivals"):
                    pb.error(w, f"{k} を「いいえ」にした根拠になる、今ある方法（rivals）を書いてください")
            if ans["paying"] == "いいえ" and p and p.get("pay_kind") == "お金":
                pb.error(w, "調査では、この困りごとにお金を払っている人がいます。paying は「いいえ」にできません。払わないと考える理由は、decision_reason に書いてください")
            continue
        if lack := [k for k in FULL if k in NEED and k not in x]:
            pb.error(w, f"候補にする案に必要な項目がありません：{'、'.join(lack)}")
            continue
        if p and p["strength"] == "弱い":
            pb.error(w, f"もとにした困りごと「{p['name']}」の根拠が弱いため、候補にできません。`research` のスキルで、困っている人の声か、支払いの根拠を加えてください")
        if BULK.search(x["price_basis"]) and "per" not in x and x["revenue"] == "月額":
            pb.error(w, "値段の根拠に、何か月分かをまとめて払う書き方があります。まとめて払う値段なら、price に1回の金額、per にその月数（1年なら 12）を書いてください。書かないと、1か月にその金額が入る計算になります。1か月ごとに払う値段なら、per に 1 と書いてください")
        if x.get("per", 1) != 1 and unit(x) != "1か月分":
            pb.error(w, "per は、続けて払う案（月額など）で、何か月分かをまとめて払うときだけ書きます。1回だけ払う案では、書かないでください。書くと、1件で残る金額が、その月数で割られます")
        if x.get("per", 1) > x["months"] and unit(x) == "1か月分":
            pb.error(w, "months（1人が払い続ける月数）が、1回の支払いの月数（per）より短くなっています")
        n = numbers(x)
        goal, seen = GOALS[0], n["need"][GOALS[0]][1]
        if seen and seen > x["reach_month"] * 10:
            pb.note(w, f"月の利益{ops.yen(goal)}のために毎月見てもらう人数（{seen:,}人）が、見込みの{x['reach_month']:,}人の10倍を超えています。値段、お金の受け取り方、知らせる方法のどれかを変えて計算し直したかを確かめてください")
        repeat = [v["what"] for v in x["human_work"] if v["when"] != "最初だけ"]
        if repeat and ans["automatic"] == "はい":
            pb.error(w, f"毎月かお客さんごとの人の作業があるのに、automatic が「はい」です：{'、'.join(repeat)}")
        if not repeat and ans["automatic"] == "いいえ":
            pb.error(w, "automatic が「いいえ」なのに、human_work に、残る人の作業と時間がありません")
        if x["ai_runs_for_customers"] and x["cost_per_sale"] == 0:
            pb.error(w, "お客さんが使うたびに商品の中でAIが動くのに、1件の費用が0円です。使った分だけ払うAPIの料金を、1件あたりの使う量から計算して cost_per_sale に入れ、計算の式を cost_basis に書いてください")
        if x["reach_month"] > 3000:
            pb.note(w, f"月に{x['reach_month']:,}人が見る見込みです。お金をかけずに、始めたばかりの状態で届くかを、reach_basis の根拠で確かめてください")
        for q in x.get("rivals", []):
            if ops.is_sample(q["source"]):
                pb.error(w, f"今ある方法「{q['name']}」のアドレスは説明の見本用で、実在のページではありません")
            if q["checked"] > ops.today().isoformat():
                pb.error(w, f"今ある方法「{q['name']}」の確認日が未来です")
        for k, (q, must) in QUESTIONS.items():
            if ans[k] == "いいえ" and must:
                pb.error(w, f"「{q}」が「いいえ」の案は、候補にできません")
            elif ans[k] == "いいえ":
                pb.note(w, f"「{q}」が「いいえ」です。burden に、増える手間、費用、期間を具体的に書き、本人が選べるようにしてください")
        if n["left"] <= 0:
            pb.error(w, f"1件売れるごとに残る金額が{ops.yen(n['left'])}です。何件売れても利益が出ない案は、候補にできません")
        if x["buy_rate"] == 0 or x["reach_month"] == 0:
            pb.error(w, "見る人数か買う割合が0です。根拠のある見込みを書いてください")
        if x["buy_rate"] > 0.1:
            pb.note(w, f"見た人の{ops.pct(x['buy_rate'])}が買う見込みです。高すぎないか、buy_rate_basis の根拠を確かめてください")
        if x["review"]["verdict"] == "やめる":
            pb.error(w, "business-review の判定が「やめる」です。外すか、指摘を解消してからもう一度見てください")
        unknown = [QUESTIONS[k][0] for k, v in ans.items() if v == "まだ分からない"]
        if len(x["to_check"]) < len(unknown):
            pb.error(w, f"「まだ分からない」の数だけ、確かめることを書いてください：{'、'.join(unknown)}")
        if ans["paying"] == "まだ分からない":
            pb.note(w, "今お金を払っている人がいるかが分かっていません。需要の確認では、これを最初に確かめてください")
    if len(kept) > 5:
        pb.error("候補", f"{len(kept)}件あります。本人が比べられるように5件以内にしてください")
    if kept and d["recommend"] not in {x["name"] for x in kept}:
        pb.error("勧める案", "候補にした案の名前を書いてください")
    if not kept:
        if d["recommend"] != "なし":
            pb.error("勧める案", "候補がないため、recommend は「なし」にし、recommend_reason に、外れた理由の共通点と、次に調べる範囲を書いてください")
        pb.note("候補", "ありません。本人には、案ではなく、足りなかったことと次に調べる範囲を伝えてください")


def later(x: dict) -> str:
    n = numbers(x)
    return ops.yen(n["profit"]) + (f"（約{math.ceil(n['months'])}か月後）" if n["months"] > 1 else "（最初の月から）")


def report(d: dict) -> str:
    kept = [x for x in d["ideas"] if x["decision"] == "候補にする"]
    kept.sort(key=lambda x: x["name"] != d["recommend"])
    out = ["# 商品の案", "", f"作成日：{d['date']}　もとにした調査：{'、'.join(d['research'])}", ""]
    out += [f"勧める案：**{d['recommend']}**。{d['recommend_reason']}", ""] if kept else [f"**勧められる案はありません。**{d['recommend_reason']}", ""]
    if kept:
        out += ["## 候補を並べて比べる", "", "**利益は、見る人数、買う割合、続く月数を仮に置いて計算した値です。**需要を確かめるまで、事実として扱いません。", "", ops.table(["案", "お金を払う人", "値段", "1件で残る金額", "最初の月の見込みの利益", "払う人がたまった後の月の利益", "毎月残る人の作業", "いちばん大きい弱点"],
                [[x["name"], x["who_pays"], f"{ops.yen(x['price'])}（{paid_as(x)}）", f"{ops.yen(numbers(x)['left'])}（{unit(x)}）", ops.yen(numbers(x)["first"]), later(x), f"約{hours(x):,.0f}分", x["review"]["worst_risk"]] for x in kept]), ""]
    for x in kept:
        n, ad = numbers(x), x["revenue"] == "広告"
        payers = n["new"] * n["months"]
        out += [f"## {x['name']}", "",
                f"- お金を払う人と困りごと：{x['who_pays']}。{x['problem']}", f"- 売るもの：{x['offer']}", f"- {'使う人1人から1か月に受け取る広告のお金' if ad else '値段'}：{ops.yen(x['price'])}（{paid_as(x)}）。{x['price_basis']}",
                f"- これを選んでもらえる理由：{x['reason_to_choose']}", f"- 最初の10人に知らせる方法：{x['first10']}",
                f"- 1件で残る金額（{unit(x)}）：{ops.yen(n['left'])}。かかる費用は{ops.yen(x['cost_per_sale'])}（{x['cost_basis']}）、決済などの手数料は{ops.pct(x['fee_rate'])}",
                f"- 見込みの月の利益（仮の数字で計算）：最初の月は{ops.yen(n['first'])}、{'使う人' if ad else '払う人'}がたまった後は{later(x)}。月に{x['reach_month']:,}人が見て（{x['reach_basis']}）、{ops.pct(x['buy_rate'])}が{'使い始め' if ad else '買い'}（{x['buy_rate_basis']}）" + (f"、{ops.num(x['months'])}か月{'使い' if ad else '払い'}続ける（{x['months_basis']}）と置いた計算" if n["months"] != 1 else "と置いた計算"),
                f"- 今ある方法：{'、'.join(f'[{q['name']}]({q['source']})（{q['price']}。{q['lacks']}）' for q in x['rivals'])}",
                f"- いちばん大きい弱点：{x['review']['worst_risk']}（{x['review']['answer']}）", f"- 作る前に確かめること：{'、'.join(x['to_check'])}",
                "- 残る人の作業：" + ("、".join(f"{v['what']}（{v['when']}、{ops.num(v['minutes'])}分）" for v in x["human_work"]) + f"。見込みの{payers:,.0f}人なら、毎月約{hours(x):,.0f}分" if x["human_work"] else "なし"),
                f"- 始めるときの負担：{x['burden']}", "",
                ops.table(["月の利益", "使っている人" if ad else "お金を払っている人" if n["months"] != 1 else "その月に買う人", "毎月見てもらう人数"], [[ops.yen(g), f"{c:,}人", f"{v:,}人" if v else "計算できない"] for g, (c, v) in n["need"].items()]), ""]
    spare = [x for x in d["ideas"] if x["decision"] == "外す" and not any(x["answers"][k]["answer"] == "いいえ" for k, (_, must) in QUESTIONS.items() if must) and x.get("review", {}).get("verdict") != "やめる"]
    if spare:
        out += ["## 担当は候補にしていないが、あなたが残せる案", "", "買う人がいないと分かった案ではありません。負担や見込みの理由で外しています。残したい案があれば、名前を答えてください。", "",
                ops.table(["案", "だれに、何を売るか", "候補にしなかった理由", "始めるときと続けるときの負担"], [[x["name"], f"{x['who_pays']}に、{x['offer']}", x["decision_reason"], x["burden"]] for x in spare]), ""]
    out += ["## 比べた全ての案", "", ops.table(["案", "もとにした困りごと", "結果", "理由", "今ある方法", "1件で残る金額", "払う人がたまった後の月の利益"],
            [[x["name"], x["problem_from"].partition("/")[2], x["decision"], x["decision_reason"], "、".join(f"[{q['name']}]({q['source']})（{q['price']}）" for q in x.get("rivals", [])) or "調べていない", *((f"{ops.yen(numbers(x)['left'])}（{unit(x)}）", later(x)) if NEED <= x.keys() else ("計算していない", "計算していない"))] for x in d["ideas"]]),
            "", "## 6つの問いへの答え", "", ops.table(["案", *(q for q, _ in QUESTIONS.values())], [[x["name"], *(x["answers"][k]["answer"] for k in QUESTIONS)] for x in d["ideas"]]), "",
            "この表の利益も、仮に置いた数字から計算した値です。"]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "check", "report"])
    ap.add_argument("--id", required=True)
    ap.add_argument("--research", action="append", default=[])
    a = ap.parse_args()
    f = path(a.id, "json")
    if a.action == "new":
        if not a.research:
            raise ops.OpsError("--research に、もとにする調査のidを書いてください")
        d = ops.blank(SPEC) | {"id": a.id, "research": a.research, "date": ops.today().isoformat()}
        print(f"作りました：{ops.save(f, d, new=True)}\n\nanswers の問い：\n" + "\n".join(f"- {k}：{q}{'（「いいえ」なら候補にできない）' if m else ''}" for k, (q, m) in QUESTIONS.items()) + f"\n\n候補にする案だけに要る項目：{'、'.join(k for k in FULL if k in NEED)}（年払いなど、1回の支払いが1か月分でないときは per も）")
        return 0
    d, pb = ops.load(f), ops.Problems()
    ops.mine(d, "id", a.id)
    examine(d, pb)
    if a.action == "check" and not pb.errors:
        ops.same_report(path(a.id, "md"), report(d), pb)
    code = pb.finish("合格の基準を満たしています")
    if a.action == "report" and code == 0:
        print(f"作りました：{ops.save_report(path(a.id, 'md'), report(d))}")
    return code


if __name__ == "__main__":
    ops.run(main)
