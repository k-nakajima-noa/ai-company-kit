"""商品を作る前に、需要を確かめる。基準を先に計算し、紹介ページを調べ、反応を集計して、進めるかやめるかを判定する。

  rate   --profit 30000 --price 980 ...        月の利益の目標から、必要な登録率（目標に届く登録率）を計算する
  design --stop 0.02 --go 0.05                 2つの登録率から、必要な人数と、進めると決める登録の件数を計算する
  new    --business 事業 --id H1 --profit 30000 ...   計画に、確かめることを1つ加える（rate と design の計算も書き込む）
  check  --business 事業                       計画がそろっているかを調べる
  plan   --business 事業                       本人が読む計画書 plan.md を作る
  page   --business 事業 --html ファイル [--split]   紹介ページを調べる。--split は、文を1つずつ分けて、担当が種類を選ぶ一覧を作る
  start  --business 事業 --date 日付 --url アドレス   公開した日を残す。期間はこの日から数える
  tally  --business 事業 --events events.csv --internal 自分たち --signups 登録した人.csv   自分たち、自動巡回、期間の外を除いて集計し、登録した人の一覧と照らす
  judge  --business 事業                       判定し、validation.md を作る
  retry  --business 事業                       判定が「見に来た人が足りない」のときに1回だけ、1回目の記録を残して、今日からやり直す
  letter --business 事業 [--split]             登録した人へ送る案内（invite.txt と invite.json）を調べる。--split は、文を1つずつ分ける
  letter --business 事業 --signups 登録した人.csv --internal 自分たち --stop-url アドレス   検査に通った案内を、1人ずつの文にして dist/ に出す。自分たちの試しの登録には送らない
  sold   --business 事業 --events events.csv --internal 自分たち --signups 登録した人.csv --paid 払った人.csv   案内した人のうち、払った割合を計算し、sold.md を作る。見た人数と登録率は、期間の全体で数え直す。払った人の列は email,paid_at,refunded_at
"""

import argparse
import datetime as dt
import html
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

RISK_WRONG_GO = 0.05    # 登録率が「これ以下ならやめる」値なのに、進めると判定する確率の上限
RISK_WRONG_STOP = 0.20  # 登録率が目標に届くのに、人数が集まった時点で見逃す確率の上限
MAX_N = 3_000
LEAST_INVITE = 14  # 案内する人数の下限。買う割合を高く置くと、1人か2人の答えだけで決めることになるため
JST = dt.timezone(dt.timedelta(hours=9))
HYP = {
    "id": "text", "text": "text", "if_wrong": "text", "method": "text", "event": "text",
    "stop_rate": "rate", "go_rate": "rate", "need": "int", "pass_count": "int", "zero_stop": "int", "days": "int",
}
MONEY = {"profit": "plus", "price": "plus", "fee": "rate", "cost": "money", "keep": "plus", "reach": "int", "buy": "rate", "per?": "plus"}
SPEC = {
    "business": "text", "idea": "text", "name": "text", "name_checked": "text", "price": "text", "money": MONEY, "money_basis": {"cost": "text", "keep": "text", "reach": "text", "buy": "text"},
    "hypotheses": ("list", HYP, 1), "places": ("texts", 1), "second_try": "text", "other_events": ("texts", 0),
    "rivals": ("list", {"name": "text", "price": "text", "source": "url", "checked": "date", "why_pay": "text"}, 1),
    "what": "text", "spend": "text", "public_info": "text",
    "first_sale": {"how": "text", "price": "text", "invite": "int", "collect_days": "int", "within_days": "int"},
    "advice": ("one", ["始める", "始めない"]), "advice_reason": "text", "owner_record": "text",
}
LETTER = {"owner_record": "text", "sentences": ("list", ops.SENTENCE, 1)}
SUBJECT = re.compile(r"件名[：:]\s*(\S.*)")
PAGE = {"soon": "text", "price": "text", "after_signup": "text", "sentences": ("list", ops.SENTENCE, 1)}
ABOUT = "需要を確かめる計画"
BOT = re.compile(r"(?<!cu)bot\b|bot[/;_-]|crawl|spider|slurp|preview|headless|facebookexternalhit|curl/|python-requests|lighthouse", re.I)


def base(business: str) -> Path:
    return ops.ROOT / "business" / ops.slug(business, "business")


def cutoff(n: int, stop: float) -> int:
    """n人のうち何件あれば、本当の率が stop 以下とは考えにくいか。"""
    lp, lq, below, c = math.log(stop), math.log1p(-stop), 0.0, 0
    while 1 - below > RISK_WRONG_GO:  # below は、c件より少ない確率。1件ずつ足して進める
        below += math.exp(math.lgamma(n + 1) - math.lgamma(c + 1) - math.lgamma(n - c + 1) + c * lp + (n - c) * lq)
        c += 1
    return c


def design(stop: float, go: float) -> tuple[int, int, int]:
    """必要な人数、進めると決める件数、0件ならやめてよい人数。"""
    if not 0 < stop < go < 1:
        raise ops.OpsError("--stop は0より大きく、--go より小さくしてください。3%は0.03と書きます")
    zero = zero_stop(go)
    # 正規分布で見積もった人数の7割から探す。1人ずつ正確に計算するため、離れた所から始めると時間がかかる
    guess = ((1.645 * math.sqrt(stop * (1 - stop)) + 0.842 * math.sqrt(go * (1 - go))) / (go - stop)) ** 2

    def ok(n):
        c = cutoff(n, stop)
        return c <= n and ops.binom_cdf(c - 1, n, go) <= RISK_WRONG_STOP

    if guess > MAX_N:
        raise ops.OpsError(f"およそ{guess:,.0f}人が必要で、上限の{MAX_N:,}人を超えます。2つの登録率の差を広げてください")
    n = max(zero, int(guess * 0.7))
    while not ok(n):
        n += 1
    return n, cutoff(n, stop), zero


def needed(m: dict) -> dict:
    """月の利益の目標から、必要な人数と登録率を計算する。"""
    left = m["price"] * (1 - m["fee"]) / m.get("per", 1) - m["cost"]  # 年払いなどは、1か月分に直す
    if left <= 0:
        raise ops.OpsError(f"1人から1か月に残る金額が{left:,.2f}円です。価格を上げるか、費用を下げないと、何人が払っても利益が出ません")
    if min(m["profit"], m["keep"], m["reach"], m["buy"]) <= 0 or m["buy"] > 1 or not 0 <= m["fee"] < 1:
        raise ops.OpsError("利益、続く月数、見る人数、買う割合は0より大きい数、買う割合と手数料は1以下の割合（3.6%は0.036）で書いてください")
    payers = math.ceil(round(m["profit"] / left, 6))
    new = payers / m["keep"]
    return {"left": left, "payers": payers, "new": new, "go": new / m["buy"] / m["reach"]}


def up(rate: float) -> float:
    """登録率を、0.01%の単位に切り上げる。"""
    return math.ceil(round(rate * 10_000, 6)) / 10_000


def zero_stop(rate: float) -> int:
    """本当の割合が rate なら、1人もいない確率が5%以下になる人数。"""
    return math.ceil(math.log(0.05) / math.log(1 - rate)) if rate < 1 else 1


def invites(buy: float) -> int:
    """登録した人のうち、案内する人数。"""
    return max(LEAST_INVITE, zero_stop(buy))


def wrong_go(buy: float, n: int) -> float:
    """本当に払う割合が、置いた値の半分しかないのに、置いた割合以上が払う確率。"""
    return 1 - ops.binom_cdf(math.ceil(round(buy * n, 6)) - 1, n, buy / 2)


def profit_at(m: dict, signup: float, buy: float) -> float:
    """登録率と、登録した人のうち払う割合から、お客さんがたまった後の1か月の利益を計算する。"""
    return m["reach"] * signup * buy * m["keep"] * needed(m)["left"]


def money_table(m: dict) -> str:
    n, k, per = needed(m), m["keep"], m.get("per", 1)
    say = lambda v: f"{ops.rate(round(v, 4))}" + ("（100%を超えるため、届かない）" if v > 1 else "")  # noqa: E731
    rows = [["1人から1か月に残る金額", f"{n['left']:,.2f}円（値段{ops.yen(m['price'])}から手数料{ops.rate(m['fee'])}を引き、" + (f"{per:g}か月分の支払いなので{per:g}で割り、" if per != 1 else "") + f"1人1か月の費用{ops.num(m['cost'])}円を引く）"], ["利益の目標に必要な、お金を払っている人", f"{n['payers']:,}人"],
            ["毎月、新しくお金を払い始める人", f"{n['new']:.1f}人" + (f"（1人が{k:g}か月続けると置く）" if k > 1 else "（1人が1回だけ払うと置く）")], ["最初の月に残る金額", f"約{ops.yen(n['new'] * n['left'])}"],
            [f"目標の{ops.yen(m['profit'])}に届く時期", "最初の月" if k <= 1 else f"約{math.ceil(k)}か月後（毎月同じ人数が新しく払い始めた場合）"],
            ["毎月必要な登録", f"{n['new'] / m['buy']:.1f}件（登録した人の{ops.rate(m['buy'])}が買うと置く）"], ["利益の目標に届く登録率", f"{say(n['go'])}（紹介ページを月{m['reach']:,}人が見ると置く）"],
            ["見る人数か、買う割合が半分だったとき", say(n["go"] * 2)], ["その両方が半分だったとき", say(n["go"] * 4)]]
    if k > 1:
        rows.append(["続く月数が半分だったとき", say(n["go"] * 2)])
    return ops.table(["計算", "結果"], rows)


def below_goal(h: dict) -> float:
    """本当の登録率が目標と同じときに、必要な人数で、件数は届くのに登録率が目標より低く出る確率。"""
    n, p = h["need"], h["go_rate"]
    top = math.ceil(round(p * n, 9)) - 1  # 登録率が目標より低くなる、いちばん多い件数
    return max(ops.binom_cdf(top, n, p) - ops.binom_cdf(h["pass_count"] - 1, n, p), 0.0)


def plan_text(d: dict) -> str:
    sale, m = d["first_sale"], d["money"]
    look = math.ceil(sale["invite"] / d["hypotheses"][0]["go_rate"])
    out = [f"# {d['idea']}：作る前に需要を確かめる計画", "", f"作ろうとしている商品：{d['what']}", "", f"紹介ページに出す商品の名前：{d['name']}（{d['name_checked']}）", "", f"担当の意見：**この確認を{d['advice']}**。{d['advice_reason']}", "",
           f"紹介ページに載せる値段：{d['price']}", "", f"この確認で出ていくお金：{d['spend']}", "", f"あなたについて公開される情報：{d['public_info']}", "", "紹介ページの公開と、知らせる投稿は、あなたの答えを受けてから始めます。", "", "## 利益の目標から計算した、必要な登録率", "",
           "登録率は、紹介ページを見た人のうち、メールアドレスなどを登録した人の割合です。", "", money_table(d["money"]), "",
           "仮に置いた数字と、その根拠：", "", *(f"- {label}：{ops.line(d['money_basis'][k])}" for k, label in (("cost", "1人1か月の費用"), ("keep", "続く月数"), ("reach", "紹介ページを月に見る人数"), ("buy", "登録した人のうち買う人の割合"))), ""]
    for h in d["hypotheses"]:
        n, c = h["need"], h["pass_count"]
        out += [f"## 確かめること：{h['text']}", "", f"- 違っていたら：{h['if_wrong']}", f"- 確かめ方：{h['method']}", f"- 期間：紹介ページを公開した日から{h['days']}日間。判定は、その次の日",
                f"- 利益の目標に届く登録率：{ops.rate(h['go_rate'])}", f"- これ以下ならやめる登録率：{ops.rate(h['stop_rate'])}（この登録率だと、お客さんがたまった後の利益は月{ops.yen(profit_at(m, h['stop_rate'], m['buy']))}）", "",
                ops.table(["結果", "判定"], [
                    [f"来た順に{n:,}人目までの人のうち、登録が{c}件以上", f"需要がある。ただし、登録率が{ops.rate(h['go_rate'])}未満なら、利益は目標に届かない（{n:,}人中{c}件なら、利益は目標の約{c / n / h['go_rate']:.0%}）"],
                    [f"見た人が{n:,}人に届く前に、登録が{c}件に届いた", f"需要がある。利益の目標に届く登録率かは、{n:,}人に届くか、期間が終わってから決める"],
                    [f"{n:,}人が見て、登録が{c - 1}件以下", "やめる"], [f"{h['zero_stop']}人が見て、登録が0件", "期間の途中でも、やめる"],
                    [f"期間が終わっても、見た人が{n:,}人に届かない", f"需要があるかは分からない。1回だけやり直す：{d['second_try']}"]]), "",
                f"{n:,}人より多くの人が見に来ても、判定には、来た順に{n:,}人目までを使います。良い結果が出るまで人数を増やして数え直すと、間違って進める確率が上がるためです。", "",
                f"この基準での間違いやすさ：本当の登録率が{ops.rate(h['stop_rate'])}なのに進めてしまう確率は、1回の確認で最大約5%（見に来た人が足りずに、1回やり直した場合まで含めても、10%を超えません）。本当の登録率が{ops.rate(h['go_rate'])}あるのにやめてしまう確率は、最大で約25%。本当の登録率がちょうど{ops.rate(h['go_rate'])}のときに、{n:,}人で「需要はあるが目標に届かない」と出る確率は、約{below_goal(h):.0%}です。この判定は、目標に届かないと決まったという意味ではありません。作ってからやめる損を避けるため、前者を小さくしています。", ""]
    out += ["## 今ある方法と、それでもお金を払ってもらえる理由", "", ops.table(["方法", "価格", "確かめた日", "それでも払う理由"], [[f"[{x['name']}]({x['source']})", x["price"], x["checked"], x["why_pay"]] for x in d["rivals"]]), "",
            "## 需要があった場合の次の段階", "", f"登録は「使いたい」という答えで、支払いではありません。商品を作る前に、登録した人へ、公開した後と同じ値段の{sale['price']}で案内し、払った人の割合を見ます。始める前に、もう一度あなたに聞きます。", "", f"渡し方：{sale['how']}", "",
            f"案内する人数は{sale['invite']}人です。登録した人の{ops.rate(m['buy'])}が払うと置いた計算が正しければ、{sale['invite']}人に案内して1人も払わないことは、5%以下の確率でしか起きません。反対に、本当は半分の{ops.rate(m['buy'] / 2)}しか払わないのに、{ops.rate(m['buy'])}以上が払ったように見えることは、約{wrong_go(m['buy'], sale['invite']):.0%}の確率で起きます。", "",
            f"{sale['invite']}人の登録を集めるには、登録率が{ops.rate(d['hypotheses'][0]['go_rate'])}なら、約{look:,}人に紹介ページを見てもらう必要があります。月に{m['reach']:,}人が見るなら、公開から約{math.ceil(look / m['reach'] * 30)}日です。需要の確認が終わった後も、最長{sale['collect_days']}日は登録を集めます。", "",
            ops.table(["結果（最後の案内から{}日後に1回だけ判定）".format(sale["within_days"]), "担当が勧めること"], [
                [f"{sale['invite']}人に案内し、{ops.rate(m['buy'])}以上が払い、計算し直した利益が目標の月{ops.yen(m['profit'])}に届く", "作る"], [f"{sale['invite']}人に案内し、1人も払わなかった", "やめる"],
                ["その間", "実際の割合で利益を計算し直し、金額を見せて、あなたに決めてもらう"], [f"{sale['collect_days']}日たっても、{sale['invite']}人に届かない", "分かった割合と、利益の幅を見せて、あなたに決めてもらう"]]), "", "どの結果でも、作るかはあなたが決めます。", "",
            f"知らせる場所：{'、'.join(d['places'])}", "", "基準は、反応を見る前に決めたものです。結果を見てから変えません。"]
    return "\n".join(out)


def period(h: dict, started: str) -> tuple[str, str]:
    """公開した日から数えた、始まりと終わりの日。計画に日付を書くと、本人の答えを待つ間に期間が減るため。"""
    a = dt.date.fromisoformat(started)
    return a.isoformat(), (a + dt.timedelta(days=h["days"] - 1)).isoformat()


def judge(h: dict, n: int, x: int, today: str, end: str, full_on: str = "", zero_on: str = "") -> tuple[str, str]:
    """n と x は、来た順に必要な人数までの人と、そのうち登録した人。人数を固定するのは、何度見ても、間違って進める確率が5%を超えないようにするため。"""
    lo, hi = ops.interval(x, n) if n else (0.0, 1.0)
    seen = f"{n:,}人が見て、登録は{x}件（{ops.pct(x / n)}。本当の登録率は、95%の確かさで{ops.pct(lo)}〜{ops.pct(hi)}）" if n else "見た人が0人"
    c, need = h["pass_count"], h["need"]
    if n and x >= c:
        why = f"{seen}。{need:,}人が見た場合に必要な{c}件に届いています"
        if n < need and today <= end and x / need < h["go_rate"]:
            return WAIT, f"{why}。利益の目標に届く登録率かを見るため、見た人が{need:,}人に届くか、{end}を過ぎるまで待ちます"
        if x / n < h["go_rate"] and full_on and today <= full_on:
            return WAIT, f"{why}。利益の目標に届く登録率かは、{need:,}人目が見た日（{full_on}）の次の日に判定します。その日に見た人の登録を待つためです"
        if x / n < h["go_rate"]:
            return "需要はあるが目標に届かない", f"{why}。ただし、利益の目標に必要な{ops.rate(h['go_rate'])}には届いていません。この結果のままなら、目標の利益になりません。本当の登録率がちょうど{ops.rate(h['go_rate'])}でも、この判定になることがあります（確率は計画書にあります）"
        return "需要がある", why
    if n >= need:
        if full_on and today <= full_on:
            return WAIT, f"{seen}。{need:,}人目が見た日（{full_on}）の次の日に判定します。その日に見た人の登録を待つためです"
        return "やめる", f"{seen}。{need:,}人が見た場合に必要な{c}件に届きません"
    if x == 0 and n >= h["zero_stop"] and zero_on and today <= zero_on:
        return WAIT, f"{seen}。{h['zero_stop']}人目が見た日（{zero_on}）の次の日に判定します。その日に見た人の登録を待つためです"
    if x == 0 and n >= h["zero_stop"]:
        return "やめる", f"{seen}。本当の登録率が{ops.rate(h['go_rate'])}なら、{h['zero_stop']}人が見て1件もない確率は5%以下です"
    if today > end:
        return "見に来た人が足りない", f"{seen}。期間が終わっても{h['need']:,}人に届かず、需要があるかは分かりません"
    return WAIT, f"{seen}。見た人があと{h['need'] - n:,}人増えるか、{end}を過ぎるまで待ちます"


WAIT = "まだ判断できない"


def judged(d: dict, r: dict, fixed: dict) -> list[list]:
    """集計した日を基準に判定する。後の日に同じ集計から作り直しても、同じ結果になる。

    fixed は、もう決まった判定。数え直して良い結果が出るまで待つと、間違って進める確率が上がるため、決まったものは変えない。
    """
    return [[h["id"], h["text"], *([fixed[h["id"]]["result"], fixed[h["id"]]["why"]] if h["id"] in fixed else fresh(h, r))] for h in d["hypotheses"]]


def fresh(h: dict, r: dict) -> tuple[str, str]:
    b = r["by_id"][h["id"]]
    return judge(h, b["visitors"], b["acted"], r["counted"], period(h, r["started"])[1], b["full_on"], b.get("zero_on", ""))


def fixed_of(b: str, name: str = "verdict.json") -> dict:
    f = base(b) / name
    return ops.load(f) if f.is_file() else {}


def fix(business: str, d: dict, r: dict) -> list[list]:
    """決まった判定を verdict.json に残す。判定のときの人数と件数も残し、後から書き換えたことを check で見つける。"""
    old = fixed_of(business)
    rows = judged(d, r, old)
    # 判定のときの集計も残す。後の集計（tally.json）は、ほかの確かめることのために数え直されるため、それとは比べない
    new = {x[0]: {"result": x[2], "why": x[3], "visitors": (b := r["by_id"][x[0]])["visitors"], "acted": b["acted"], "counted": r["counted"], "started": r["started"], "full_on": b["full_on"], "zero_on": b.get("zero_on", "")} for x in rows if x[2] != WAIT and x[0] not in old}
    if new:
        ops.save(base(business) / "verdict.json", old | new)
    return rows


def first_try(business: str) -> list[str]:
    """やり直す前の、1回目の結果。本人が、1回目を知らないまま決めないようにする。"""
    old, began = fixed_of(business, "verdict-1.json"), fixed_of(business, "started-1.json")
    said = {h["id"]: h["text"] for h in fixed_of(business, "validation.json").get("hypotheses", [])}
    return [f"1回目（{began.get('date', '')}から）の結果：" + "、".join(f"「{said.get(i, i)}」は{v['visitors']:,}人が見て登録{v['acted']}件、判定は「{v['result']}」" for i, v in old.items()) + "。今回は、計画に書いた、別の集め方でのやり直しです。", ""] if old else []


def tally(events: Path, d: dict, internal: list[str], started: str, again: bool = False, listed: list[dict] = ()) -> dict:
    """訪問者ごとに1回だけ数える。同じ人の再読み込みで率が変わらないようにするため。

    見に来た元は、その人が期間の中で最初にページを見たときのもので数える。
    listed は、登録した人の一覧。数えるのには使わず、照らすだけに使う。一覧にあって記録にない登録（missing）と、記録で登録と数えたのに一覧にない端末（extra）を出す。
    """
    if "user_agent" not in ops.read(events).splitlines()[0]:
        raise ops.OpsError("user_agent の列がありません。自動巡回を除けないため、記録に加えてください")
    known = {"visit", *(h["event"] for h in d["hypotheses"]), *d["other_events"]}
    rows, dropped, naive = [], {"自分たち": Counter(), "自動巡回": Counter(), "期間の外": Counter()}, 0
    start, end, everyone, early, logged, whole = started, max(period(h, started)[1] for h in d["hypotheses"]), set(), 0, set(), []
    for i, r in ops.rows(events, {"time", "visitor", "event"}):
        if not r["visitor"] or not r["event"]:
            raise ops.OpsError(f"{i}行目：visitor か event が空です")
        try:
            t = dt.datetime.fromisoformat(r["time"].replace("Z", "+00:00"))
        except ValueError:
            raise ops.OpsError(f"{i}行目：time は 2026-12-25T10:00:00+09:00 の形で書いてください：{r['time']}") from None
        if t.tzinfo is None:
            naive += 1
            t = t.replace(tzinfo=JST)
        t = t.astimezone(JST)
        everyone.add(r["visitor"])
        logged.add((r["visitor"], r["event"]))
        who = "自分たち" if r["visitor"] in internal else "自動巡回" if BOT.search(r.get("user_agent", "")) else "期間の外" if not start <= t.date().isoformat() <= end else ""
        early += who == "期間の外" and t.date().isoformat() < start
        if who:
            dropped[who][r["event"]] += 1
        else:
            rows.append((t, r["visitor"], r["event"], r.get("source") or "不明"))
        if who in ("", "期間の外"):
            whole.append((t, r["visitor"], r["event"]))
    if lost := [x for x in internal if x not in everyone]:
        raise ops.OpsError(f"--internal に書いた visitor が、記録にありません：{'、'.join(lost)}。書き間違いだと、自分たちの登録を、お客さんの登録として数えてしまいます")
    if early and not again:
        raise ops.OpsError(f"公開した日（{start}）より前に、自分たちでも自動巡回でもない記録が{early}件あります。公開した日（started.json）が実際より遅いか、--internal に書いていない自分たちの操作です。公開した日が違うなら、理由をCEOに報告してください。都合の悪い記録を、期間の外にすることになるためです")
    rows.sort(key=lambda x: x[0])
    last = {(v, e): t for t, v, e, _ in rows}
    changed = lambda v, e: any((v, x) in last and last[(v, x)] > last[(v, e)] for x in d["other_events"] if x != e)  # noqa: E731  選び直した人は、最後に選んだものだけで数える
    out = {"unknown_events": sorted({e for _, _, e, _ in rows} - known), "without_timezone": naive, "dropped": {k: dict(v) for k, v in dropped.items()}, "internal": internal, "started": started, "counted": ops.today().isoformat(), "days": (dt.date.fromisoformat(min(ops.today().isoformat(), end)) - dt.date.fromisoformat(start)).days + 1, "others": {e: len({v for _, v, x, _ in rows if x == e and not any((v, y) in last and last[(v, y)] > last[(v, e)] for y in [*(h["event"] for h in d["hypotheses"]), *d["other_events"]] if y != e)}) for e in d["other_events"]}, "by_day": {}, "by_id": {}}
    # 記録と、登録した人の一覧を照らす。期間で絞らずに比べる。一覧には、登録した日時しかなく、選び直した日時が分からないため
    at = {(v, e): t for t, v, e in sorted(whole)}
    still = {(v, e) for (v, e) in at if e in {h["event"] for h in d["hypotheses"]} and not any((v, x) in at and at[(v, x)] > at[(v, e)] for x in d["other_events"] if x != e)}
    known_visitors = {x["visitor"] for x in listed}
    out["missing"] = sum(x["visitor"] not in internal and (x["visitor"], x["choice"]) not in logged for x in listed)
    out["extra"] = len({v for v, _ in still} - known_visitors)
    days = defaultdict(Counter)
    seen_once = set()
    for t, v, e, _ in rows:
        if (v, e) not in seen_once:
            seen_once.add((v, e))
            days[e][t.date().isoformat()] += 1
    out["by_day"] = {e: dict(c) for e, c in days.items()}
    for h in d["hypotheses"]:
        first, acted, when = {}, set(), {}
        for t, v, e, s in rows:
            if start <= t.date().isoformat() <= period(h, started)[1]:
                if e == "visit":
                    when.setdefault(v, t.date().isoformat())
                    first.setdefault(v, s)
                elif e == h["event"] and not changed(v, e):
                    acted.add(v)
        src = {s: [sum(1 for x in first.values() if x == s), sum(1 for v in acted if first.get(v) == s)] for s in sorted(set(first.values()))}
        group = list(first)[:h["need"]]  # 判定に使うのは、来た順に、必要な人数まで
        out["by_id"][h["id"]] = {"visitors": len(group), "acted": len(acted & set(group)), "full_on": when[group[-1]] if len(group) >= h["need"] else "", "zero_on": when[group[h["zero_stop"] - 1]] if len(group) >= h["zero_stop"] else "", "days": (dt.date.fromisoformat(min(ops.today().isoformat(), period(h, started)[1])) - dt.date.fromisoformat(start)).days + 1, "all_visitors": len(first), "all_acted": len(acted & set(first)),
                                 "acted_without_visit": len(acted - set(first)), "by_source": src}
    return out


def visible(text: str) -> str:
    """ページに出る文。1つの部品（段落、見出し、ボタン）を1行にする。"""
    text = re.sub(r"(?is)<(script|style|title)\b.*?</\1>|<!--.*?-->", " ", text)
    text = re.sub(r"(?i)</?(p|div|h\d|li|ul|ol|section|header|footer|main|form|label|button|br|tr|td|th|table|dt|dd|figcaption|a)\b[^>]*>", "\n", text)
    return "\n".join(x for y in html.unescape(re.sub(r"<[^>]+>", "", text)).splitlines() if (x := " ".join(y.split())))


def page_said(text: str) -> str:
    """ページの文に、題名、検索結果に出る説明、画像の説明を加えたもの。どれも、お客さんの目か耳に入る。"""
    more = re.findall(r"(?is)<title>(.*?)</title>", text)
    for tag in re.findall(r"(?is)<(?:meta|img)\b[^>]*>", text):
        if not re.match(r"(?i)<meta", tag) or re.search(r"""(?i)(?:name|property)=["'](?:description|og:title|og:description|twitter:title|twitter:description)["']""", tag):
            more += [a or b for a, b in re.findall(r"""(?is)\b(?:content|alt)=(?:"([^"]*)"|'([^']*)')""", tag)]
    return "\n".join([visible(text), *(" ".join(html.unescape(x).split()) for x in more if x.strip())])


def check_page(text: str, info: dict, d: dict, prod: dict, pb: ops.Problems) -> None:
    body, flat = visible(text), ops.normalize(visible(text))
    if ops.normalize(d["name"]) not in flat or d["name"] not in prod["names"]:
        pb.error("名前", f"本人に聞いた商品の名前（{d['name']}）が、ページか、商品の事実（product.json の names）にありません")
    for rx, msg in ((r"(?i)<title>\s*[^<\s]", "ページの題名（title）がありません"), (r"(?i)<meta[^>]+name=[\"']description", "検索結果に出る説明（meta description）がありません"),
                    (r"(?i)<meta[^>]+name=[\"']viewport", "スマートフォンの幅に合わせる設定（viewport）がありません"), (r"(?i)<html[^>]+lang=", "言語の指定（html lang）がありません")):
        if not re.search(rx, text):
            pb.error("ページ", msg)
    form = re.search(r"(?i)<form", text)
    before = ops.normalize(visible(text[:form.start()])) if form else flat
    for k, label in (("soon", "まだ使えないこと"), ("price", "値段"), ("after_signup", "登録すると何が届くか")):
        if ops.normalize(info[k]) not in (flat if k == "after_signup" else before):
            pb.error("文言", f"{label}を伝える文（{k}）が、{'ページ' if k == 'after_signup' else '申込みの操作より前'}にありません。ページの文をそのまま写してください：「{info[k][:40]}」")
    if not re.search(r"準備中|開発中|開発して|作っています|公開前|まだ(使え|利用でき|ご利用)|coming soon|not (yet )?available|in development|pre-?launch", info["soon"], re.I):
        pb.error("文言", f"「{info['soon'][:40]}」では、商品がまだ使えないと分かりません")
    want = ops.numbers(d["price"])
    if not want <= ops.numbers(info["price"]) or (not want and "無料" not in info["price"]):
        pb.error("値段", f"計画の値段（{d['price']}）と、ページの値段の文（{info['price'][:40]}）が違います。値段のないページへの登録は、払う気持ちの根拠になりません")
    for e in [*(h["event"] for h in d["hypotheses"]), *d["other_events"]]:
        if not re.search(rf"data-event=[\"']{re.escape(e)}[\"']", text):
            pb.error("計測", f"「{e}」を数える操作がありません。登録の選択肢に data-event=\"{e}\" を付けてください")
    if not re.search(r"<script[^>]+src=[\"'][^\"']*track\.js", text):
        pb.error("計測", "見た人と登録を数えるプログラム（track.js）を読み込んでいません")
    for m in re.finditer(r"""(?is)<a\b[^>]*href=(?:"\s*(?:#|javascript:[^"]*)?\s*"|'\s*(?:#|javascript:[^']*)?\s*'|#(?=[\s>]))""", text):
        pb.error("リンク", f"行き先のないリンクがあります：「{visible(text[m.start():m.start() + 200])[:30]}」")
    ops.check_facts("ページの文", page_said(text), info["sentences"], prod, pb)
    forms = re.findall(r"(?is)<form.*?</form>", text)
    if not forms:
        pb.error("申込み", "登録のフォームがありません")
    for f in forms:
        fields = [x for x in re.findall(r"(?is)<(?:input|textarea|select)\b[^>]*>", f) if not re.search(r"(?i)type=[\"']?(submit|hidden|button|radio)", x)]
        if len(fields) > 1:
            pb.note("申込み", f"入力が{len(fields)}項目あります。判断に使わない項目は外してください")
        if re.search(r"(?i)<input(?=[^>]*type=[\"']?checkbox)(?=[^>]*\schecked\b)", f):
            pb.error("申込み", "同意の欄が、最初から選ばれています")
        consent = re.search(r"(?is)<(\w+)\b[^>]*data-consent[^>]*>(.*?)</\1>", f)
        if not consent:
            pb.error("申込み", "同意の文（data-consent を付けた部品）が、フォームの中にありません")
        else:
            pb.note("申込み", f"同意の文に、値段の付いた商品の案内をメールで送ることが書かれているかを見てください。書かれていないと、後で案内を送れません：「{visible(consent.group(2))[:120]}」")
    if forms and not any(re.search(r"プライバシーポリシー|個人情報|privacy", visible(x), re.I) for x in re.findall(r"(?is)<a\b[^>]*href=.*?</a>", text)):
        pb.error("申込み", "集めた情報の使い方（プライバシーポリシー）へのリンクがありません")
    if re.search(r"(?i)(checkout|buy|js)\.stripe\.com|paypal\.com|squareup\.com|square\.link|<input\b[^>]*(cc-number|card-?number)", text):
        pb.error("申込み", "支払いを受け取る部品があります。この段階では、お金を受け取りません")
    for m in ops.STOCK.finditer(body):
        pb.note("文言", f"決まり文句になっていないかを見てください：「{m.group(0)}」")
    for name, _ in ops.find_personal(body):
        if name != "メールアドレス":
            pb.note("文言", f"{name}が載っています。載せてよいものかを確かめてください")


def examine(d: dict, pb: ops.Problems) -> None:
    if not ops.check(d, SPEC, "計画", pb):
        return
    if len({h["id"] for h in d["hypotheses"]}) != len(d["hypotheses"]):
        pb.error("計画", "確かめることの id が重なっています")
    if BULK.search(d["price"]) and d["money"].get("per", 1) == 1:
        pb.error("値段", "何か月分かをまとめて払う値段なら、money の per に、1回の支払いが何か月分か（1年なら 12）を書いてください。書かないと、1か月にその金額が入る計算になります。毎月払う値段なら、「月980円（税込み）」のように書いてください")
    if d["money"]["keep"] < d["money"].get("per", 1):
        pb.error("続く月数", "keep（1人が払い続ける月数）が、1回の支払いの月数（per）より短くなっています")
    go = needed(d["money"])["go"]
    if go >= 0.3:
        pb.error("必要な登録率", f"見た人の{ops.rate(round(go, 4))}の登録が必要です。紹介ページで届く率ではないため、値段、見る人の集め方、商品の案のどれかを見直してください")
        return
    prices = ops.numbers(d["price"])
    if plain(d["money"]["price"]) not in prices:
        pb.error("値段", f"計算に使った値段（{plain(d['money']['price'])}円）が、紹介ページに載せる値段（{d['price']}）にありません")
    if d["first_sale"]["invite"] != invites(d["money"]["buy"]):
        pb.error("実際に売ってみる人数", f"first_sale の invite は{invites(d['money']['buy'])}です。買う割合（{ops.rate(d['money']['buy'])}）から計算した、1人も払わなければやめてよい人数を書いてください")
    if min(d["first_sale"]["collect_days"], d["first_sale"]["within_days"]) < 1:
        pb.error("実際に売ってみる日数", "collect_days（登録を集める最長の日数）と within_days（案内してから払うまでの日数）は、1以上にしてください")
    if ops.numbers(d["price"], "円") != ops.numbers(d["first_sale"]["price"], "円"):
        pb.error("実際に売ってみる値段", "紹介ページと違う値段です。安くして売れても、本当の値段で売れるかは分かりません")
    for h in d["hypotheses"]:
        w = f"確かめること {h['id']}"
        if abs(h["go_rate"] - up(go)) > 1e-9:
            pb.error(w, f"go_rate（{ops.rate(h['go_rate'])}）が、利益の目標から計算した登録率（{ops.rate(up(go))}）と違います。高くすると、必要な人数は減りますが、目標に届く商品をやめることになります")
        if not h["go_rate"] / 5 - 1e-9 <= h["stop_rate"] <= h["go_rate"] / 2 + 1e-9:
            pb.error(w, f"stop_rate（{ops.rate(h['stop_rate'])}）は、目標に届く登録率の5分の1から半分（{ops.rate(round(h['go_rate'] / 5, 4))}〜{ops.rate(round(h['go_rate'] / 2, 4))}）にしてください。低すぎると、目標にほど遠い結果でも進めることになり、高すぎると、必要な人数が集まりません")
        per_day = d["money"]["reach"] / 30
        if per_day * h["days"] < h["need"]:
            pb.error(w, f"{h['days']}日間では約{per_day * h['days']:,.0f}人しか見込めず、必要な{h['need']:,}人に届きません。期間を{math.ceil(h['need'] / per_day)}日以上にするか、知らせる場所を増やして見る人数の根拠を直してください")
        if per_day * (h["days"] + d["first_sale"]["collect_days"]) * h["go_rate"] < d["first_sale"]["invite"]:
            pb.error("実際に売ってみる日数", f"collect_days（{d['first_sale']['collect_days']}日）では、案内する{d['first_sale']['invite']}人の登録が集まりません。{math.ceil(d['first_sale']['invite'] / h['go_rate'] / per_day - h['days'])}日以上にしてください")
        need, c, zero = design(h["stop_rate"], h["go_rate"])
        if (h["need"], h["pass_count"], h["zero_stop"]) != (need, c, zero):
            pb.error(w, f"基準が計算と違います。need={need}、pass_count={c}、zero_stop={zero} です。結果を見てから基準を変えないでください")
        if h["days"] < 2:
            pb.error(w, "days は2以上にしてください")
        if h["event"] == "visit":
            pb.error(w, "event には、ページを見た後の行動の名前を書いてください。visit は、ページを見たことに使います")
    for x in d["rivals"]:
        if ops.is_sample(x["source"]):
            pb.error("今ある方法", f"「{x['name']}」のアドレスは説明の見本用で、実在のページではありません")
        if x["checked"] > ops.today().isoformat():
            pb.error("今ある方法", f"「{x['name']}」の確認日が未来です")
    none = [x["name"] for x in d["rivals"] if re.match(r"なし|ない|書けない", x["why_pay"].strip())]
    if none and d["advice"] == "始める":
        pb.error("今ある方法", f"{'、'.join(none)}があってもこちらに払う理由がありません。advice を「始めない」にするか、相手か内容を変えて理由を作ってください")
    if d["second_try"] in d["places"]:
        pb.error("計画", "second_try には、見に来る人が足りなかったときに試す、places とは別の集め方を書いてください")


BULK = re.compile(r"年額|年払い|円\s*[/／]\s*年|1年|年間|半年|一括|(?<!\d)(?:[2-9]|1[0-2])\s*(?:か|ヶ|ケ|カ|ヵ|ヶ|箇|個)月\s*(?:分|ごと|毎|おき|プラン|払い)|年\s*[\d,]+\s*円|(?i:annual|yearly)")  # まとめて払う値段の書き方


def plain(v: float) -> str:
    """桁を略さない数。100万円以上でも、文の中の数と比べられるようにする。"""
    return f"{v:f}".rstrip("0").rstrip(".")


def check_letter(text: str, info: dict, d: dict, prod: dict, pb: ops.Problems) -> None:
    """登録した人へ送る案内。広告のメールにあたるため、特定電子メール法と特定商取引法の表示も調べる。"""
    ops.selling(prod, pb)
    if prod["stage"] == "予定" and (prod.get("next") or {}).get("stage") != "手作業で提供中":
        pb.error("商品の事実", "stage が「予定」のままです。手作業で渡せるなら、product.json の next に、stage を「手作業で提供中」として、渡せるものだけを can に書いてください。本人が売ってみてよいと答えた後に、案内を作る命令が、今の事実に移します")
        return
    if prod["stage"] == "予定":
        prod = ops.released(prod, ops.today().isoformat())  # 本人の答えの後に、今の事実になるもので調べる
    if not ops.numbers(d["first_sale"]["price"]) <= ops.numbers(text):
        pb.error("値段", f"計画の値段（{d['first_sale']['price']}）が、案内の文にありません")
    if other := sorted(ops.numbers(text, "円") - ops.numbers(d["price"], "円")):
        pb.error("値段", f"紹介ページの値段にない金額があります：{'、'.join(other)}円。最初だけ安くした値段や、割引の値段で売れても、本当の値段で売れるかは分かりません")
    if m := re.search(r"無料|割引|半額|オフ|キャンペーン", text):
        pb.note("値段", f"「{m.group(0)}」と書かれています。公開した後と違う条件で売っていないかを見てください")
    for mark, label in (("{{氏名}}", "送る人の名前"), ("{{配信停止}}", "配信を止めるページのアドレス")):
        if mark not in text:
            pb.error("表示", f"{label}がありません。{mark} と書いてください（送る直前に値が入ります）")
    if not re.search(r"\{\{(メールアドレス|電話番号)\}\}|https://", text):
        pb.error("表示", "苦情や問い合わせの受付先（{{メールアドレス}} か、問い合わせのページのアドレス）がありません")
    if "{{住所}}" not in text:
        pb.note("表示", "送る人の住所がありません。案内の中のアドレスから開くページに、住所が載っているかを確かめてください（特定電子メール法の表示）")
    if any(n in ("住所", "電話番号") for n, _ in ops.find_personal(text)):
        pb.error("表示", "住所か電話番号の値が書かれています。{{住所}} {{電話番号}} と書いてください")
    ops.check_facts("案内の文", letter_said(text), info["sentences"], prod, pb)


def letter_parts(text: str) -> tuple[str, str]:
    """案内の件名と本文。件名は、invite.txt の1行目に「件名：」に続けて書く。本人が答える対象のファイルに入れて、答えの後に変えられないようにするため。"""
    head, _, body = text.partition("\n")
    m = SUBJECT.fullmatch(head.strip())
    if not m:
        raise ops.OpsError("invite.txt の1行目に、「件名：<メールの件名>」と書いてください。2行目から本文を書きます")
    return m.group(1).strip(), body.strip("\n")


def letter_said(text: str) -> str:
    return "\n".join(letter_parts(text))


def gap(r: dict, explained: str | None) -> tuple[str, bool]:
    """記録と、登録した人の一覧の差。差の文と、判定を止めるか。差がなければ空の文。

    受け取りのプログラムは、1人の登録と選び直しを、最初に登録した端末の行動として記録に残す。そのため、記録と一覧は合うはずで、合わなければ、取り出した時刻のずれか、記録の漏れ。
    """
    if not r["missing"] and not r["extra"]:
        return "", False
    seen = f"登録した人の一覧にあって、記録にない登録が{r['missing']}件、記録で登録と数えたのに、一覧にない端末が{r['extra']}台あります"
    if explained:
        return f"{seen}。{explained}", False
    return f"{seen}。まだ判定していません。記録と一覧を取り出した時刻がずれているか、記録の漏れです。両方を取り出し直して、もう一度動かしてください。取り出し直しても残るなら、理由を確かめて --explained に書きます。説明できない差なら、CEOに報告してください", True


def people(path: str) -> list[dict]:
    """登録した人の一覧。登録の早い順。"""
    got = [r for _, r in ops.rows(path, {"email", "choice", "time", "stopped_at", "invited_at", "stop_key", "visitor"})]
    return sorted((r | {"email": r["email"].removeprefix("'")} for r in got), key=lambda r: r["time"])  # 「+」で始まるアドレスには、受け取りのプログラムが「'」を付けている


def day_of(text: str, name: str) -> dt.date:
    """日付か、時差の付いた日時を、日本の日付にする。"""
    try:
        if ops._is_date(text):
            return dt.date.fromisoformat(text)
        t = dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=JST)).astimezone(JST).date()
    except ValueError:
        raise ops.OpsError(f"{name} は 2026-12-25 か 2026-12-25T10:00:00Z の形で書いてください：{text or '（空）'}") from None


def sold(d: dict, signup: float, invited: int, paid: int, today: str, due: str, collect_end: str, *, reach: int | None = None, verdict: str = "需要がある", seen: tuple = (0, 0), period_end: str = "") -> tuple[str, str]:
    """reach は、需要の確認の間に実際に見た、1か月あたりの人数。seen は、登録した人数と見た人数。"""
    m, sale = d["money"], d["first_sale"]
    real = min(reach if reach is not None else m["reach"], m["reach"])
    m = m | {"reach": real}
    if invited < sale["invite"] and today <= collect_end:
        return "案内を続ける", f"{invited}人に案内し、{paid}人が払いました。判定に必要な{sale['invite']}人まで、あと{sale['invite'] - invited}人です。登録を集める期限は{collect_end}です"
    if today <= due:
        return "まだ判断できない", f"{invited}人に案内し、{paid}人が払いました。支払いを待つ期限の{due}を過ぎてから、1回だけ判定します"
    if today <= period_end:
        return "まだ判断できない", f"{invited}人に案内し、{paid}人が払いました。需要の確認の期間（{period_end}まで）が終わってから、1回だけ判定します。見た人数と登録率を、期間の全体で数えるためです。公開した直後は人が集まりやすく、途中の人数で計算すると、利益が大きく出ます"
    if not invited:
        return "あなたが決める", "案内できる人がいませんでした。買う人がいるかは分かりません"
    r, (lo, hi) = paid / invited, ops.interval(paid, invited)
    money = lambda s, b: ops.yen(profit_at(m, s, b))  # noqa: E731
    s_lo, s_hi = ops.interval(*seen) if seen[1] else (signup, signup)
    why = (f"{invited}人に案内し、{paid}人が払いました（{ops.pct(r)}。本当の割合は、95%の確かさで{ops.pct(lo)}〜{ops.pct(hi)}）。計画では{ops.rate(m['buy'])}と置いていました。"
           f"この割合が続くと、お客さんがたまった後の利益は月{money(signup, r)}（登録率と払う割合の幅を入れると{money(s_lo, lo)}〜{money(s_hi, hi)}）、目標は月{ops.yen(m['profit'])}です。紹介ページを月{real:,}人が見て、{ops.pct(signup)}が登録すると置いた計算です"
           + (f"。計画では月{d['money']['reach']:,}人と置いていましたが、需要の確認の間に実際に見たのは1か月あたり約{real:,}人だったため、実際の人数で計算しています" if real < d["money"]["reach"] else ""))
    if invited < sale["invite"]:
        return "あなたが決める", why + f"。案内した人数が、判定に必要な{sale['invite']}人に届いていないため、勧めは出しません"
    if not paid:
        return "やめることを勧める", why
    if verdict != "需要がある":
        return "あなたが決める", f"需要の確認の判定は「{verdict}」でした。そのため、勧めは出しません。{why}"
    short = m["profit"] - profit_at(m, signup, r)
    if short > 0:
        return "あなたが決める", f"この割合のままでは、利益が目標に月{ops.yen(short)}届きません。値段、見る人数、費用のどれかを変えて進めるか、やめるかを決めてもらいます。{why}"
    return ("作ることを勧める" if r >= m["buy"] else "あなたが決める"), why


def sources(r: dict) -> str:
    return ops.table(["確かめること", "見に来た元", "見た人", "登録した人"], [[i, s, v, x] for i, b in r["by_id"].items() for s, (v, x) in b["by_source"].items()] or [["-", "記録なし", 0, 0]])


def per_month(r: dict, i: str) -> int:
    """需要の確認の間に実際に見た人数を、1か月あたりに直したもの。"""
    return round(r["by_id"][i]["all_visitors"] / r["by_id"][i].get("days", r["days"]) * 30)  # 日数は、その確かめることの期間で数える


def result_text(d: dict, r: dict, rows: list, before: list[str] = ()) -> str:
    sale, i, reach = d["first_sale"], d["hypotheses"][0]["id"], d["money"]["reach"]
    real = per_month(r, i)
    looked = f"見た人：{r['by_id'][i].get('days', r['days'])}日間で{r['by_id'][i]['all_visitors']:,}人（1か月あたり約{real:,}人。計画では月{reach:,}人と置いていました）。" + (f"見る人数がこのままなら、利益は、計画の人数で計算した額の約{real / reach:.0%}になります。" if real < reach else "")
    end = max(period(h, r["started"])[1] for h in d["hypotheses"])
    if r["counted"] <= end:
        looked += f"期間（{end}まで）の途中の人数です。公開した直後は人が集まりやすいため、売ってみた結果の計算では、期間の全体で数え直します。"
    return "\n".join([f"# {d['idea']}：需要の確認の結果", "", f"集計した日：{r['counted']}", "", *before, looked, "", *([f"登録の数と、登録した人の一覧の人数の差について：{r['explained']}", ""] if r.get("explained") else []), ops.table(["番号", "確かめたこと", "判定", "理由"], rows), "", "## 見に来た元ごとの反応", "", sources(r), "", *(["判定に数えていない行動（かっこの外は、記録に残る行動の名前）：" + "、".join(f"{k} {v}人" for k, v in r["others"].items()), ""] if r["others"] else []),
                    f"需要があった場合の次の段階（商品を作る前に、登録した人へ実際に売ってみる）：{sale['price']}で{sale['invite']}人に案内し、払った人の割合を見る。{sale['how']}", "", f"見に来た人が足りなかった場合のやり直し：{d['second_try']}"])


def selling(a, d: dict, r: dict, started: str, pb: ops.Problems) -> int:
    """作る前に、登録した人へ売ってみる段階。"""
    here, out = base(a.business), ops.ROOT / "dist" / a.business
    if a.action == "letter":
        note, text = here / "invite.json", ops.read(here / "invite.txt")
        if a.split:
            info = ops.load(note) if note.is_file() else {"owner_record": "", "sentences": []}
            info["sentences"] = ops.split_into(letter_said(text), info["sentences"])
            print(f"書き込みました：{ops.save(note, info)}\nowner_record に、売ってみてよいかを本人に聞く作業の記録のidを書き、全ての文（件名も含む）の kind を {'・'.join(ops.FACT_KINDS)} から選んでください")
            return 0
        info = ops.load(note)
        if ops.check(info, LETTER, "案内", pb):
            check_letter(text, info, d, ops.product(a.business), pb)
        code = pb.finish("機械で分かる問題はありません。文の内容が事実と合うかは、読んで確かめてください")
        if code or not a.signups:
            return code
        ops.owner_decided(info["owner_record"], "需要の確認の後", f"business/{a.business}/invite.txt", decided := ops.Problems(), "売ってみることへの本人の答え")
        if decided.errors:
            raise ops.OpsError(decided.errors[0])
        if not (a.stop_url or "").startswith("https://"):
            raise ops.OpsError("--stop-url に、配信を止めるページ（stop.html）のアドレスを https:// から渡してください")
        prod = ops.product(a.business)
        if prod["stage"] == "予定":  # 本人が売ってみてよいと答えた。ここで初めて、手作業で渡せることを今の事実にする
            print(f"書き込みました：{ops.save(base(a.business) / 'product.json', ops.released(prod, ops.today().isoformat()))}（商品の事実を「手作業で提供中」に移しました）")
        ours = [x.strip() for x in (a.internal or "").split(",") if x.strip()]
        if not ours:
            raise ops.OpsError("--internal に、集計のときと同じ、自分たちの visitor を渡してください。渡さないと、自分たちの試しの登録にも案内を送り、案内した人数に数えてしまいます")
        want, everyone = {h["event"] for h in d["hypotheses"]}, [x for x in people(a.signups) if x["visitor"] not in ours]
        room = d["first_sale"]["invite"] - sum(bool(x["invited_at"]) for x in everyone)
        if room <= 0:
            raise ops.OpsError(f"計画の{d['first_sale']['invite']}人に案内し終えています。増やすなら、計画を直して、本人にもう一度答えてもらってください")
        to = [x for x in everyone if x["choice"] in want and not x["stopped_at"] and not x["invited_at"]][:room]
        subject, body = letter_parts(text)
        letters = [{"to": x["email"], "subject": subject, "message": ops.fill_owner(body.replace("{{配信停止}}", f"{a.stop_url}?k={x['stop_key']}"))} for x in to]
        print(f"作りました：{ops.save(out / 'invite.json', letters)}（{len(letters)}人。登録の早い順に、計画の{d['first_sale']['invite']}人まで。自分たちの試しの登録、配信を止めた人、案内済みの人は除きました）\n送り終えた人のメールアドレスを、1行に1つずつ dist/ の下のファイルに書き、receiver.py invited で印を付けてください")
        return 0
    f = here / "sold.json"
    fixed = fixed_of(a.business)
    if any(h["id"] not in fixed for h in d["hypotheses"]):
        raise ops.OpsError("需要の確認の判定が、まだ決まっていません。先に tally で集計してください")
    if f.is_file():
        raise ops.OpsError(f"もう判定しています（{ops.load(f)['result']}）。良い結果が出るまで数え直すと、間違って作る確率が上がります。数え間違いを直すときだけ、理由を作業の記録に書き、sold.json を消してからやり直してください")
    invited = {x["email"].lower(): x["invited_at"] for x in people(a.signups) if x["invited_at"]}  # 配信を止めた人も、選び直した人も、案内した人として数える
    paid_on: dict[str, dt.date] = {}
    back = 0
    for i, x in ops.rows(a.paid, {"email", "paid_at", "refunded_at"}):
        if not x["email"].strip():
            raise ops.OpsError(f"払った人の一覧の{i}行目に、メールアドレスがありません。黙って外すと、払った人を少なく数えてしまいます。支払いのサービスの画面で確かめて、書いてください")
        if x["refunded_at"].strip():
            day_of(x["refunded_at"].strip(), f"払った人の一覧の{i}行目の refunded_at（返金していなければ、空にします）")
            back += 1  # 返金した人は、払った人に数えない
            continue
        on = day_of(x["paid_at"], "paid_at")
        paid_on[x["email"].strip().lower()] = min(on, paid_on.get(x["email"].strip().lower(), on))
    if back:
        pb.note("払った人", f"返金した{back}件は、払った人に数えていません")
    payers = set(paid_on)
    if others := payers - set(invited):
        pb.note("払った人", f"{len(others)}人は、案内した人の一覧にありません。割合には数えていません。自分たちの試しの支払いか、別のアドレスで払った人かを確かめてください")
    today = ops.today()
    ends = dt.date.fromisoformat(max(period(h, started)[1] for h in d["hypotheses"])) + dt.timedelta(days=d["first_sale"]["collect_days"])
    sent = max((day_of(t, "invited_at") for t in invited.values()), default=ends)
    due = sent + dt.timedelta(days=d["first_sale"]["within_days"]) if invited else ends
    paid = sum(e in invited and on <= due for e, on in paid_on.items())
    if late := sum(e in invited and on > due for e, on in paid_on.items()):
        pb.note("払った人", f"期限の{due}より後に払った人が{late}人います。割合には数えていません")
    ours = [x.strip() for x in a.internal.split(",") if x.strip()]
    if not ours:
        raise ops.OpsError("--internal が空です。集計のときと同じ、自分たちの visitor を渡してください")
    # 判定の後に来た人も含めて、期間の全体で数え直す。判定が早く決まった日の人数だけで計算すると、公開した直後の人数が続くものとして、利益が大きく出る。判定そのものは変えない
    now = tally(Path(a.events), d, ours, started, again=(here / "started-1.json").exists(), listed=people(a.signups))
    differ, hold = gap(now, a.explained)
    if hold:
        pb.error("登録の人数", differ)
        return pb.finish("")
    if differ:
        pb.note("登録の人数", f"{differ}（検品で、この理由が合っているかを見てください）")
    rate_of = lambda h: now["by_id"][h["id"]]["all_acted"] / max(now["by_id"][h["id"]]["all_visitors"], 1)  # noqa: E731
    worst = min(d["hypotheses"], key=rate_of)["id"]  # 確かめることが2つあるときは、登録率の低いほうで計算する
    b = now["by_id"][worst]
    if not b["all_visitors"]:
        raise ops.OpsError("記録に、見た人がいません。--events に、集計のときと同じ記録を渡してください")
    verdicts = [(h["id"], fixed[h["id"]]["result"]) for h in d["hypotheses"]]
    said = {h["id"]: h["text"] for h in d["hypotheses"]}  # 本人が読む文には、番号ではなく、確かめることの文を出す
    verdict = "需要がある" if all(v == "需要がある" for _, v in verdicts) else verdicts[0][1] if len(verdicts) == 1 else "、".join(f"「{said[i]}」は{v}" for i, v in verdicts)
    result, why = sold(d, rate_of(next(h for h in d["hypotheses"] if h["id"] == worst)), len(invited), paid, today.isoformat(), due.isoformat(), ends.isoformat(), reach=per_month(now, worst), verdict=verdict, seen=(b["all_acted"], b["all_visitors"]), period_end=max(period(h, started)[1] for h in d["hypotheses"]))
    if result not in ("案内を続ける", "まだ判断できない") and invited:
        why += f"。見る人数と登録率は、公開した日から{b['days']}日間の全体（{b['all_visitors']:,}人が見て、登録は{b['all_acted']}件）で数え直したものです"
    pb.finish(result)
    print(why)
    if result not in ("案内を続ける", "まだ判断できない"):
        got = {"result": result, "why": why, "invited": len(invited), "paid": paid, "last_sent": sent.isoformat(), "judged": today.isoformat(), "visitors": b["all_visitors"], "acted": b["all_acted"], "days": b["days"], **({"explained": differ} if differ else {})}
        ops.save(f, got)
        print(f"作りました：{ops.save_report(here / 'sold.md', sold_text(d, got, first_try(a.business)))}")
    return 0


def sold_text(d: dict, got: dict, before: list[str] = ()) -> str:
    return "\n".join([f"# {d['idea']}：作る前に売ってみた結果", "", f"判定した日：{got['judged']}", "", *before, f"AIの意見：**{'勧めは出しません。あなたに決めてもらいます' if got['result'] == 'あなたが決める' else got['result']}**", "", got["why"], "", *([f"登録の数と、登録した人の一覧の差について：{got['explained']}", ""] if got.get("explained") else []), "作るか、やめるか、条件を変えてもう一度試すかは、あなたが決めます。"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("design"); p.add_argument("--stop", type=float, required=True); p.add_argument("--go", type=float, required=True)
    def numbers(p):
        for k in ("profit", "price", "cost", "keep", "fee"):
            p.add_argument("--" + k, type=float, required=True)
        p.add_argument("--reach", type=int, required=True); p.add_argument("--buy", type=float, default=0.1); p.add_argument("--per", type=float, default=1, help="1回の支払いが何か月分か。年払いなら 12")

    numbers(sub.add_parser("rate"))
    p = sub.add_parser("new"); numbers(p)
    p.add_argument("--replace", action="store_true", help="本人が決める前に、同じ id を作り直す")
    for k in ("business", "id", "idea", "text", "event"):
        p.add_argument("--" + k, required=True)
    p.add_argument("--stop", type=float, required=True); p.add_argument("--days", type=int, required=True)
    p.add_argument("--record", required=True, help="この計画を本人に聞く作業の記録のid"); p.add_argument("--reopen", action="store_true", help="本人が答えた後の計画を直す。もう一度答えが要る")
    p = sub.add_parser("start"); p.add_argument("--business", required=True); p.add_argument("--date", required=True); p.add_argument("--url", required=True)
    for k in ("check", "plan", "judge", "retry"):
        sub.add_parser(k).add_argument("--business", required=True)
    p = sub.add_parser("letter"); p.add_argument("--business", required=True); p.add_argument("--split", action="store_true"); p.add_argument("--signups"); p.add_argument("--internal", help="自分たちの visitor を、コンマで区切って並べる。--signups と一緒に渡す"); p.add_argument("--stop-url")
    p = sub.add_parser("sold"); p.add_argument("--business", required=True); p.add_argument("--events", required=True, help="集計のときと同じ形の記録。期間の全体で、見た人数と登録率を数え直す"); p.add_argument("--internal", required=True, help="自分たちの visitor を、コンマで区切って並べる"); p.add_argument("--signups", required=True); p.add_argument("--paid", required=True, help="払った人のCSV。列は email,paid_at,refunded_at（返金していなければ空）"); p.add_argument("--explained", help="記録と、登録した人の一覧の差の理由。取り出し直しても残るときに、確かめた後に書く")
    p = sub.add_parser("page"); p.add_argument("--business", required=True); p.add_argument("--html", required=True); p.add_argument("--split", action="store_true")
    p = sub.add_parser("tally"); p.add_argument("--business", required=True); p.add_argument("--events", required=True); p.add_argument("--internal", required=True, help="自分たちの visitor を、コンマで区切って並べる"); p.add_argument("--signups", required=True, help="登録した人の一覧。記録に漏れがないかを照らす"); p.add_argument("--explained", help="記録と、登録した人の一覧の差の理由。取り出し直しても残るときに、確かめた後に書く")
    a = ap.parse_args()
    if a.action == "rate":
        print(money_table({k.rstrip("?"): getattr(a, k.rstrip("?")) for k in MONEY}))
        return 0
    if a.action == "design":
        n, c, z = design(a.stop, a.go)
        print(f"紹介ページを見てもらう人数：{n:,}人\n進めると決める登録：{c}件以上\n0件ならやめてよい人数：{z}人")
        return 0
    f, pb, target = base(a.business) / "validation.json", ops.Problems(), f"business/{a.business}/validation.json"
    if a.action == "new":
        money = {k.rstrip("?"): getattr(a, k.rstrip("?")) for k in MONEY}
        go = up(needed(money)["go"])
        n, c, z = design(a.stop, go)
        d = ops.load(f) if f.is_file() else ops.blank(SPEC) | {"business": a.business, "idea": a.idea, "hypotheses": [], "owner_record": a.record}
        if ops.owner_state(d["owner_record"], ABOUT, target)[0] in ("決まった", "変わった") and not a.reopen:
            raise ops.OpsError("本人が答えた後の計画です。基準を変えるなら、変える理由をCEOに報告し、--reopen を付けて直し、もう一度本人に答えてもらってください")
        if a.reopen:
            d["owner_record"] = a.record  # 直した計画は、新しい記録で本人に聞く
        if any(h["id"] == a.id for h in d["hypotheses"]) and not a.replace:
            raise ops.OpsError(f"{a.id} はすでにあります。作り直すなら --replace を付けてください")
        if a.days < 2:
            raise ops.OpsError("--days は2以上にしてください")
        old = next((h for h in d["hypotheses"] if h["id"] == a.id), ops.blank(HYP))
        d["money"] = money
        d["first_sale"]["invite"] = invites(money["buy"])
        new = old | {"id": a.id, "text": a.text, "event": a.event, "stop_rate": a.stop, "go_rate": go, "need": n, "pass_count": c, "zero_stop": z, "days": a.days}
        d["hypotheses"] = [new if h["id"] == a.id else h for h in d["hypotheses"]] if any(h["id"] == a.id for h in d["hypotheses"]) else [*d["hypotheses"], new]  # 作り直しても、順番を変えない
        print(f"書き込みました：{ops.save(f, d)}\n紹介ページを{n:,}人に見てもらい、登録が{c}件以上なら進めます。残りの空の項目を埋めてください")
        return 0
    d = ops.load(f)
    ops.mine(d, "business", a.business)
    if a.action == "page":
        note = Path(a.html).with_suffix(".sentences.json")
        text = ops.read(a.html)
        if a.split:
            info = ops.load(note) if note.is_file() else ops.blank(PAGE) | {"sentences": []}
            info["sentences"] = ops.split_into(page_said(text), info["sentences"])
            print(f"書き込みました：{ops.save(note, info)}\nsoon（まだ使えないこと）、price（値段）、after_signup（登録すると何が届くか）に、ページの文を写し、全ての文の kind を {'・'.join(ops.FACT_KINDS)} から選んでください")
            return 0
        info = ops.load(note)
        if ops.check(d, SPEC, "計画", pb) and ops.check(info, PAGE, "ページの文", pb):
            check_page(text, info, d, ops.product(a.business), pb)
        return pb.finish("機械で分かる問題はありません。文の内容が事実と合うかは、読んで確かめてください")
    examine(d, pb)
    decided = ops.owner_decided(str(d.get("owner_record") or ""), ABOUT, target, pb, "本人の答え", waiting_ok=a.action in ("check", "plan"))
    if a.action in ("check", "plan"):
        here = base(a.business)
        if a.action == "check" and not pb.errors:
            ops.same_report(here / "plan.md", plan_text(d), pb)
            if (here / "validation.md").is_file():
                r = ops.load(here / "tally.json")
                ops.same_report(here / "validation.md", result_text(d, r, judged(d, r, fixed_of(a.business)), first_try(a.business)), pb)
            if (here / "tally.json").is_file():
                r = ops.load(here / "tally.json")
                for h in d["hypotheses"]:
                    v = fixed_of(a.business).get(h["id"])
                    if v and v["result"] != judge(h, v["visitors"], v["acted"], v["counted"], period(h, v.get("started", r["started"]))[1], v.get("full_on", ""), v.get("zero_on", ""))[0]:
                        pb.error("判定", f"固定した判定（verdict.json）の {h['id']} が、そこに残した人数と件数から計算した判定と違います。判定の後に書き換えられています")
            elif fixed_of(a.business):
                pb.error("判定", "固定した判定（verdict.json）があるのに、集計（tally.json）がありません")
            if (here / "sold.json").is_file():
                ops.same_report(here / "sold.md", sold_text(d, ops.load(here / "sold.json"), first_try(a.business)), pb)
        code = pb.finish("計画はそろっています。" + ("本人が答えた計画のままです" if decided else "本人の答えを待っているため、まだ公開も投稿もしないでください"))
        if a.action == "plan" and code == 0:
            print(f"作りました：{ops.save_report(base(a.business) / 'plan.md', plan_text(d))}")
        return code
    if pb.errors:
        return pb.finish("")
    begun = base(a.business) / "started.json"
    if a.action == "start":
        if not ops._is_date(a.date) or a.date > ops.today().isoformat() or not a.url.startswith("https://"):
            raise ops.OpsError("--date に公開した日を 2027-01-12 の形で、--url に https:// で始まるアドレスを書いてください")
        ops.save(begun, {"date": a.date, "url": a.url}, new=True)
        print("\n".join(f"{h['id']}：{'から'.join(period(h, a.date))}まで。判定はその次の日" for h in d["hypotheses"]))
        return 0
    here, ids = base(a.business), {h["id"] for h in d["hypotheses"]}
    if a.action == "retry":
        fixed = fixed_of(a.business)
        if (here / "started-1.json").exists():
            raise ops.OpsError("やり直しは1回だけです。1回目の記録（started-1.json）が、もうあります")
        if set(fixed) != ids or any(v["result"] != "見に来た人が足りない" for v in fixed.values()):
            raise ops.OpsError("やり直せるのは、判定が全て「見に来た人が足りない」のときだけです。「やめる」などの判定をやり直すと、間違って進める確率が上がります")
        url = ops.load(begun)["url"]
        for n in ("started.json", "tally.json", "verdict.json", "validation.md"):
            if (here / n).exists():
                (here / n).rename(here / n.replace(".", "-1.", 1))
        ops.save(begun, {"date": ops.today().isoformat(), "url": url}, new=True)
        print(f"1回目の記録を、名前に -1 を付けて残しました。今日（{ops.today().isoformat()}）から、計画の second_try の集め方でやり直します。\n" + "\n".join(f"{h['id']}：{'から'.join(period(h, ops.today().isoformat()))}まで。判定はその次の日" for h in d["hypotheses"]))
        return 0
    started = ops.load(begun)["date"]
    if a.action == "tally":
        if set(fixed_of(a.business)) >= ids:
            raise ops.OpsError("もう判定しています（verdict.json）。良い結果が出るまで数え直すと、間違って進める確率が上がります。判定が「見に来た人が足りない」なら、retry で1回だけやり直せます。数え間違いを直すときだけ、理由を作業の記録に書き、verdict.json を消してください")
        ours = [x.strip() for x in a.internal.split(",") if x.strip()]
        if not ours:
            raise ops.OpsError("--internal が空です。公開した後に自分で操作して確かめたときの visitor を渡してください。書かないと、自分たちの登録を、お客さんの登録として数えてしまいます")
        r = tally(Path(a.events), d, ours, started, again=(here / "started-1.json").exists(), listed=people(a.signups))
        print(sources(r))
        for who, ev in r["dropped"].items():
            print(f"除いた記録（{who}）：" + ("、".join(f"{k} {v}件" for k, v in ev.items()) or "なし"))
        if r["unknown_events"]:
            pb.error("行動の名前", f"計画にない名前です：{'、'.join(r['unknown_events'])}。計画の event の書き間違いなら、計測の側を直して数え直してください。判定に使わない行動なら、計画の other_events に加え、本人の答えを受け直してください")
        differ, hold = gap(r, a.explained)
        if hold:
            r["hold"] = True
            pb.note("登録の人数", differ)
        elif differ:
            r["explained"] = differ
            pb.note("登録の人数", f"{differ}（検品で、この理由が合っているかを見てください）")
        if r["without_timezone"]:
            pb.note("日時", f"{r['without_timezone']}行に時差の表示がないため、日本時間として数えました。違うなら、+00:00 などを付けて数え直してください")
        for i, b in r["by_id"].items():
            if b["acted_without_visit"]:
                pb.note(i, f"ページを見た記録がないのに、登録した記録がある人が{b['acted_without_visit']}人います。判定には数えていません。計測の漏れを確かめてください")
            for s in b["by_source"]:
                if s not in d["places"]:
                    pb.note(i, f"計画の places にない、見に来た元です：{s}")
        for e, by in r["by_day"].items():
            top, n = max(by.items(), key=lambda t: t[1]), sum(by.values())
            if e != "visit" and n >= 3 and len(r["by_day"].get("visit", {})) >= 3 and top[1] / n >= 0.6:
                pb.note("偏り", f"{e} {n}件のうち{top[1]}件が {top[0]} に集中しています。その日の知らせ方、ページの変更、計測の始まりを確かめてください")
        ops.save(here / "tally.json", r)
        if not pb.errors and not r.get("hold"):
            for x in fix(a.business, d, r):
                print(f"{x[0]}：{x[2]}" + ("" if x[2] == WAIT else "（判定を固定しました。judge で、結果の文書を作ってください）"))
        return pb.finish("集計しました")
    r = ops.load(base(a.business) / "tally.json")
    if a.action in ("letter", "sold"):
        return selling(a, d, r, started, pb)
    if r["started"] != started or r["unknown_events"] or r.get("hold") or set(r["by_id"]) != ids:
        raise ops.OpsError("集計が計画と合っていません。tally で出た問題を直し、数え直してから判定してください")
    end = max(period(h, started)[1] for h in d["hypotheses"])
    if r["counted"] <= end < ops.today().isoformat() and not set(fixed_of(a.business)) >= ids:  # 全て固定した後は、数え直さずに文書を作れる
        raise ops.OpsError(f"集計したのは{r['counted']}で、期間の終わり（{end}）より前の記録が抜けています。数え直してから判定してください")
    rows = fix(a.business, d, r)
    ops.save_report(base(a.business) / "validation.md", result_text(d, r, rows, first_try(a.business)))
    print(ops.table(["番号", "判定", "理由"], [[x[0], x[2], x[3]] for x in rows]))
    return 0


if __name__ == "__main__":
    ops.run(main)
