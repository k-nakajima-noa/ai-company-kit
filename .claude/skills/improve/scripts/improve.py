"""公開した商品の数字から、直す所、変更の効果、続ける・変える・やめるの判定案を出す。

  new    --business 事業 --date 日付            results/日付.json のひな形を作る。目標は、公開のときに決めたもの（公開の記録 released.json）を写す
  need   --before 0.03 --after 0.05 [--first 90]   変更の効果を確かめるのに必要な、1組あたりの人数を計算する
                                                 前後で比べるなら、変える前の人数を --first に渡す
  new-goals --business 事業 --date 日付          本人に決め直してもらう目標（goals/日付.json）のひな形を作る
  check-goals --business 事業 --date 日付        目標のファイルの書き方を調べる（本人に聞く前と、検品で使う）
  check  --business 事業 --date 日付            書き方と矛盾を調べる
  report --business 事業 --date 日付            計算し、同じ名前の .md を作る
"""

import argparse
import calendar
import datetime as dt
import importlib.util
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

RATE = {"label": "text", "people": "int", "count": "int"}
BASE = ["前の期間", "目標", "なし"]
SPEC = {
    "business": "text", "date": "date", "released": "date",
    "goals": ("list", ops.GOAL | {"actual?": "num"}, 1), "decide_by": "date",
    "profit": ("list", {"month": "month", "amount": "num", "days": "int"}, 1),
    "changes": ("list", {"name": "text", "metric": "text", "design": ("one", ["同時に比べた", "前後で比べた"]), "good": ("one", ["上がるほど良い", "下がるほど良い"]), "planned": "rate", "expected": "rate", "need": "int", "before": RATE, "after": RATE, "other_causes": "text"}, 0),
    "steps": ("list", {"step": "text", "enter": "int", "pass": "int", "base": "rate", "base_from": ("one", BASE), "why": "text", "evidence": "text"}, 1),
    "next": ("list", {"idea": "text", "expect": "text", "metric": "text", "days": "int", "stop_when": "text", "picked": "bool"}, 2),
}
GOALS = {"business": "text", "date": "date", "owner_record": "text", "goals": ("list", ops.GOAL, 1), "decide_by": "date", "why": "text"}
SURE = 0.05  # 差がないのに「効いた」と言ってしまう確率の上限
HARM = 0.001  # 途中で止める基準。必要な人数の前に何度見ても、間違って止めることがほとんど起きない厳しさ（Haybittle-Petoの方法）
MISS = 0.20  # 差があるのに見逃す確率の上限


def need(before: float, after: float, first: int | None = None) -> int:
    """2つの割合の違いを見分けるのに必要な、1組あたりの人数（正規分布による近似。両側5%、見逃し20%）。

    first は、もう増やせない「変える前の人数」。渡すと、変えた後に必要な人数を返す。
    """
    if not 0 < before < 1 or not 0 < after < 1 or before == after:
        raise ops.OpsError("前と後の割合は、0より大きく1より小さい、違う数にしてください")
    room = (after - before) ** 2 / (1.959964 + 0.841621) ** 2
    if first is None:
        return math.ceil((before * (1 - before) + after * (1 - after)) / room)
    left = room - before * (1 - before) / first
    if left <= 0:
        raise ops.OpsError(f"変える前の{first:,}人では、後に何人集めても、{ops.pct(before)}から{ops.pct(after)}への変化を見分けられません。もっと大きく変える案にするか、同時に比べてください")
    return math.ceil(after * (1 - after) / left)


def effect(c: dict) -> tuple[str, str]:
    b, a = c["before"], c["after"]
    p = ops.compare_rates(b["count"], b["people"], a["count"], a["people"])
    rb, ra = b["count"] / b["people"], a["count"] / a["people"]
    seen = f"{ops.pct(rb)}→{ops.pct(ra)}（{b['people']:,}人と{a['people']:,}人、差がなくても偶然これだけ離れる確率は{ops.pct(p)}）"
    better = (ra > rb) == (c["good"] == "上がるほど良い")
    enough = a["people"] >= c["need"] and (c["design"] == "前後で比べた" or b["people"] >= c["need"])
    if not better and p <= HARM:
        return "悪くなった", f"{seen}。必要な人数の前でも、止めてよい差です。戻してください"
    if not enough:
        return "まだ判断できない", f"{seen}。必要な{c['need']:,}人に届いていません"
    if p > SURE:
        return "差があるとは言えない", seen
    res = "良くなった" if better else "悪くなった"
    return (res + "（ほかの原因の可能性あり）", f"{seen}。考えられるほかの原因：{c['other_causes']}") if c["design"] == "前後で比べた" else (res, seen)


def losses(steps: list[dict]) -> list[tuple[dict, float | None]]:
    """段階ごとに、比べる割合を下回ったために、最後の段階まで届かなかった人数。

    割合の低さだけで選ぶと、もともと低い入口がいつも選ばれるため、本来の割合との差で比べる。
    """
    out = []
    for i, s in enumerate(steps):
        later = math.prod(x["pass"] / x["enter"] if x["enter"] else 0 for x in steps[i + 1:])
        out.append((s, None if s["base_from"] == "なし" or not s["enter"] else max(0.0, s["base"] - s["pass"] / s["enter"]) * s["enter"] * later))
    return out


def open_days(d: dict, p: dict) -> int:
    """その月のうち、公開していた日数。"""
    if p["month"] < d["released"][:7]:
        return 0  # 公開より前の月。準備の費用だけの月を、1か月分の結果として使わない
    return p["days"] - (int(d["released"][-2:]) - 1 if p["month"] == d["released"][:7] else 0)


def last_full(d: dict) -> dict | None:
    """1か月分そろった最後の月。数日分の数字で決めないため、月の途中で公開した月も使わない。"""
    return next((p for p in sorted(d["profit"], key=lambda p: p["month"], reverse=True) if open_days(d, p) >= calendar.monthrange(*map(int, p["month"].split("-")))[1]), None)


def verdict(d: dict) -> tuple[str, list[str]]:
    months, last, due = sorted(d["profit"], key=lambda p: p["month"]), last_full(d), d["date"] >= d["decide_by"]
    seen = [g | {"actual": last["amount"]} if g["profit"] and last else g for g in d["goals"] if last or not g["profit"]]  # 利益の目標は、手で写した数字ではなく、お金の集計を使う
    below = [g for g in seen if g["actual"] < g["stop_below"]]
    reached = len(seen) == len(d["goals"]) and all(g["actual"] >= g["target"] for g in seen)
    why = [f"{g['name']}は{ops.num(g['actual'])}（目標{ops.num(g['target'])}、下回ったらやめる数字{ops.num(g['stop_below'])}）" for g in seen]
    why += [f"{g['name']}は、1か月分そろった月がないため、判定に使っていません" for g in d["goals"] if g["profit"] and not last]
    why += [f"{p['month']}に残った金額は、月割りで{ops.yen(p['amount'])}（公開していた{open_days(d, p)}日分）" for p in months[-3:]]
    if not last:
        why.append("1か月分そろった月がないため、赤字かどうかは判定に使っていません")
    loss = bool(last) and last["amount"] < 0
    if reached:
        return ("変える", why + [f"全ての目標に届いていますが、{last['month']}は赤字です。人を増やす前に、費用か値段を変えます"]) if loss else ("続ける", why + ["全ての目標に届いています" + ("。赤字でもありません" if last else "")])
    if due and below:
        return "やめる", why + [f"続けるかを決める日（{d['decide_by']}）が来て、{'、'.join(g['name'] for g in below)}が、下回ったらやめる数字に届いていません"]
    if due and loss:
        return "やめる", why + [f"続けるかを決める日（{d['decide_by']}）が来て、目標に届かず、{last['month']}は赤字です"]
    if due and len(seen) < len(d["goals"]):
        return "変える", why + [f"続けるかを決める日（{d['decide_by']}）が来ましたが、利益の目標は、1か月分そろった月がないため判定できません。次に決める日を、あなたに決めてもらいます"]
    if due:
        return "変える", why + [f"続けるかを決める日（{d['decide_by']}）が来ました。目標には届いていませんが、やめる数字は上回っています。変えて続けるなら、次に決める日と目標を、あなたに決めてもらいます"]
    return "変える", why + [f"目標に届いていません。続けるかを決める日（{d['decide_by']}）まで、変える時間があります"]


def releases(b: str) -> list[dict]:
    """公開の記録。release.py apply が、公開のたびに、公開した日と、そのとき本人が決めていた目標を足す。"""
    return ops.releases(b)


def promised(b: str, day: str, pb: ops.Problems) -> dict | None:
    """この日に使う目標。本人が決め直していれば最新のもの、なければ公開のときのもの。

    公開のときの目標は、公開の計画（release.json）ではなく、公開の記録（released.json）から取る。計画は、後から書き換えられるため。
    """
    folder = ops.ROOT / "business" / b
    done = [x for i, x in enumerate(releases(b)) if (x["date"] <= day if i == 0 else x["date"] < day)]  # 2回目からの公開で決めた目標は、公開した日の次の日から使う。結果を見た日に、その結果の目標を動かさないため
    first, since = (done[-1], done[-1].get("answered") or done[-1]["date"]) if done else (None, "")  # 公開の目標は、本人が公開の質問に答えた日のもの。その後に決め直した目標があれば、そちらが新しい
    for f in sorted((folder / "goals").glob("*.json"), reverse=True):
        g, target = ops.load(f), f.relative_to(ops.ROOT).as_posix()
        if f.stem >= day or not ops.check(g, GOALS, f"目標 {f.stem}", pb):
            continue
        on = ops.decided_on(g["owner_record"], "続けるか", target)
        if on >= day:
            continue  # 本人が答えた日か、その後に決め直した目標は、次の回から使う。結果を見た日に、その結果の目標を動かさないため
        if since > (on or f.stem):
            break  # その後の公開で、本人が新しい目標を決めている
        state, _ = ops.owner_state(g["owner_record"], "続けるか", target)
        if state == "決まった":
            return g
        pb.note("目標", f"{f.stem} の目標は、本人の答えがそろっていないため使っていません（{state}）")
    return first


def finance_of():
    f = Path(__file__).resolve().parents[2] / "finance/scripts/finance.py"
    spec = importlib.util.spec_from_file_location("finance", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def check_profit(d: dict, pb: ops.Problems) -> None:
    """残った金額を、お金の集計から計算し直して照らす。"""
    fin, day = finance_of(), dt.date.fromisoformat(d["date"])
    if len({p["month"] for p in d["profit"]}) != len(d["profit"]):
        pb.error("残った金額", "同じ月が2回あります")
    for p in d["profit"]:
        w = f"残った金額 {p['month']}"
        if p["month"] > d["date"][:7]:
            pb.error(w, "対象日より先の月です")
        elif (fin.folder(d["business"]) / f"{p['month']}.json").is_file():
            sub = ops.Problems()
            _, left, days = fin.closed(d["business"], p["month"], sub)
            if sub.errors:
                pb.error(w, f"お金の集計に不備があります：{sub.errors[0]}")
            elif (float(left), days) != (float(p["amount"]), p["days"]):
                pb.error(w, f"お金の集計と違います。月割りで残る金額は{ops.yen(float(left))}、{days}日分です")
        else:
            pb.error(w, "お金の集計がありません。先に finance のスキルで、この月を集計してください")
    before = (day.replace(day=1) - dt.timedelta(days=1)).isoformat()[:7]
    if before >= d["released"][:7] and before not in {p["month"] for p in d["profit"]}:
        pb.error("残った金額", f"前の月（{before}）がありません。1か月分そろった最後の月がないと、赤字かどうかを判定できません")


def examine(d: dict, name: str, pb: ops.Problems) -> None:
    if not ops.check(d, SPEC, "結果", pb):
        return
    if d["date"] != name:
        pb.error("結果", f"date を、ファイルの名前（{name}）と同じにしてください")
    if not (done := releases(d["business"])):
        pb.error("公開した日", "公開の記録（released.json）がありません。公開したときに release.py apply が作ります。手で作らないでください")
    elif d["released"] != done[0]["date"]:
        pb.error("公開した日", f"released は、公開の記録にある最初の公開の日（{done[0]['date']}）にしてください。遅く書くと、公開した月の結果が判定から外れます")
    for g in d["goals"]:
        if g["stop_below"] >= g["target"]:
            pb.error(f"目標「{g['name']}」", "stop_below は、目標より小さくしてください。小さいほど良い数字は、残った割合などに直して書きます")
        if g["profit"] == ("actual" in g):
            pb.error(f"目標「{g['name']}」", "利益の目標（profit が true）には、actual を書かないでください。お金の集計の「月割りで残る金額」を使います" if g["profit"] else "actual に、今の数字を書いてください")
    base = promised(d["business"], name, pb)
    if base:
        want = {g["name"]: (g["target"], g["stop_below"]) for g in base["goals"]}
        got = {g["name"]: (g["target"], g["stop_below"]) for g in d["goals"]}
        for k in sorted(set(want) | set(got)):
            if want.get(k) != got.get(k):
                pb.error(f"目標「{k}」", "本人が決めた目標と違います（消したものも含む）。数字を見てから動かさず、変えるなら new-goals で本人に決め直してもらってください")
        if base["decide_by"] != d["decide_by"]:
            pb.error("続けるかを決める日", f"本人が決めた日（{base['decide_by']}）と違います")
    else:
        pb.note("目標", "公開の記録（released.json）に、公開のときに決めた目標がありません。数字を見る前に決めたかを確かめてください")
    check_profit(d, pb)
    for s, nxt in zip(d["steps"], d["steps"][1:] + [None]):
        if s["pass"] > s["enter"]:
            pb.error(f"段階「{s['step']}」", "進んだ人が、入った人を超えています")
        elif nxt and nxt["enter"] > s["pass"]:
            pb.error(f"段階「{nxt['step']}」", f"入った人（{nxt['enter']}人）が、前の段階で進んだ人（{s['pass']}人）より多くなっています。同じ期間の同じ人たちで数えてください")
    for c in d["changes"]:
        w = f"変更「{c['name']}」"
        for k in ("before", "after"):
            if c[k]["people"] == 0 or c[k]["count"] > c[k]["people"]:
                pb.error(w, f"{k} の人数と件数が合いません")
                break
        else:
            if (c["expected"] > c["planned"]) != (c["good"] == "上がるほど良い"):
                pb.error(w, "expected（期待する割合）が、planned（計画したときの割合）より悪くなっています")
                continue
            try:
                n = need(c["planned"], c["expected"], c["before"]["people"] if c["design"] == "前後で比べた" else None)
            except ops.OpsError as x:
                pb.error(w, str(x))
                continue
            if c["need"] < n:
                pb.error(w, f"need が小さすぎます。{ops.pct(c['planned'])}から{ops.pct(c['expected'])}への変化を見分けるには、{n:,}人が必要です")
    if sum(n["picked"] for n in d["next"]) != 1:
        pb.error("次に試す案", "picked を true にする案は1つだけにしてください。同時に変えると、どれが効いたか分かりません")


def report(d: dict) -> str:
    v, why = verdict(d)
    ls = losses(d["steps"])
    known = [(s, n) for s, n in ls if n is not None]
    worst = max(known, key=lambda t: t[1], default=None)
    few = worst and (worst[1] < 1 or worst[0]["enter"] < 30)
    focus = ("比べる割合がないため、どの段階を直すかは、数字だけでは決められません。前の期間の数字がたまるまでは、使っている人の行動を1人ずつ見てください。" if not known else "比べる割合を下回った段階はありません。" if not worst or worst[1] <= 0
             else f"いちばん下回ったのは「{worst[0]['step']}」ですが、人数が少ないため（{worst[0]['enter']}人）、偶然かもしれません。1人ずつの行動を見て決めてください。" if few
             else f"直す所は「{worst[0]['step']}」です。{worst[0]['base_from']}の割合（{ops.pct(worst[0]['base'])}）なら、最後まで進んだ人があと約{worst[1]:.0f}人多かったはずです。")
    changes = ops.table(["変更", "見た数字", "結果", "内容"], [[c["name"], c["metric"], *effect(c)] for c in d["changes"]]) if d["changes"] else "この期間に、効果を確かめた変更はありません。"
    return "\n".join([f"# {d['business']}の結果と次の判断", "", f"対象日：{d['date']}", "", f"## 判定案：{v}", "", *(f"- {ops.line(w)}" for w in why), "", "## 変更の効果", "", changes, "",
                      "## 人が減っている所", "", focus, "",
                      ops.table(["段階", "入った人", "進んだ人", "進んだ割合", "比べる割合", "失った人（最後の段階で数えて）", "理由", "根拠"],
                                [[s["step"], f"{s['enter']:,}", f"{s['pass']:,}", ops.pct(s["pass"] / s["enter"]) if s["enter"] else "計算できない（0人）", "なし" if n is None else f"{ops.pct(s['base'])}（{s['base_from']}）", "-" if n is None else f"約{n:.1f}人", s["why"], s["evidence"]] for s, n in ls]),
                      "", "## 次に試す案", "", ops.table(["案", "期待する変化", "見る数字", "期間", "やめる基準", "選んだ案"], [[n["idea"], n["expect"], n["metric"], f"{n['days']}日", n["stop_when"], "○" if n["picked"] else ""] for n in d["next"]])])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "need", "new-goals", "check-goals", "check", "report"])
    ap.add_argument("--business")
    ap.add_argument("--date")
    ap.add_argument("--before", type=float)
    ap.add_argument("--after", type=float)
    ap.add_argument("--first", type=int)
    a = ap.parse_args()
    if a.action == "need":
        if a.before is None or a.after is None:
            raise ops.OpsError("--before に今の割合、--after に期待する割合を、0.03 の形で渡してください")
        print(f"{'変えた後に' if a.first else '1組あたり'}{need(a.before, a.after, a.first):,}人が必要です（{ops.pct(a.before)}から{ops.pct(a.after)}への変化を見分ける場合）")
        return 0
    if not a.business or not ops._is_date(a.date):
        raise ops.OpsError("--business と、2026-12-25 の形の --date を渡してください")
    folder = ops.ROOT / "business" / ops.slug(a.business, "business")
    f = folder / "results" / f"{a.date}.json"
    if a.action == "check-goals":
        f = folder / "goals" / f"{a.date}.json"
        g, pb = ops.load(f), ops.Problems()
        if ops.check(g, GOALS, "目標", pb):
            if (g["business"], g["date"]) != (a.business, a.date):
                pb.error("目標", "business と date を、ファイルの場所と名前に合わせてください")
            if g["decide_by"] <= g["date"]:
                pb.error("続けるかを決める日", "目標を決める日より後にしてください")
            for x in g["goals"]:
                if x["stop_below"] >= x["target"]:
                    pb.error(f"目標「{x['name']}」", "stop_below は、目標より小さくしてください")
            ops.owner_decided(g["owner_record"], "続けるか", f.relative_to(ops.ROOT).as_posix(), pb, "本人の答え", waiting_ok=True)
        return pb.finish("目標の書き方に問題はありません")
    if a.action == "new-goals":
        if a.date != ops.today().isoformat():
            raise ops.OpsError("--date には、今日の日付を渡してください。前の日付にすると、もう見た結果に、新しい目標を当てはめることになります")
        print(f"作りました：{ops.save(folder / 'goals' / f'{a.date}.json', ops.blank(GOALS) | {'business': a.business, 'date': a.date}, new=True)}\n本人が決めた後は、この目標が次の判断に使われます")
        return 0
    if a.action == "new":
        d = ops.blank(SPEC) | {"business": a.business, "date": a.date} | ({"released": done[0]["date"]} if (done := releases(a.business)) else {})
        if base := promised(a.business, a.date, ops.Problems()):
            d |= {"goals": [g | ({} if g["profit"] else {"actual": None}) for g in base["goals"]], "decide_by": base["decide_by"]}
        print(f"作りました：{ops.save(f, d, new=True)}\nprofit の amount には、finance.py の「月割りで残る金額」を書きます")
        return 0
    d, pb = ops.load(f), ops.Problems()
    ops.mine(d, "business", a.business)
    examine(d, a.date, pb)
    if a.action == "check" and not pb.errors:
        ops.same_report(f.with_suffix(".md"), report(d), pb)
    code = pb.finish("計算できます")
    if code == 0:
        v, why = verdict(d)
        print(f"判定案：{v}\n" + "\n".join(f"- {w}" for w in why))
        if a.action == "report":
            print(f"作りました：{ops.save_report(f.with_suffix('.md'), report(d))}")
    return code


if __name__ == "__main__":
    ops.run(main)
