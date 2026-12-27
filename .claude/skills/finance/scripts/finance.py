"""売上と費用を月ごとに集計し、元の記録と照らす。無料枠が足りなくなる日を計算する。

  new       --business 事業 --month 2026-12    その月の記録（finance/2026-12.csv と .json）のひな形を作る
  month     --business 事業 --month 2026-12    集計し、元の画面の合計と件数に合うかを調べる
  report    --business 事業 --month 2026-12    照合に通ったら、同じ名前の .md を作る
  new-usage --business 事業                    無料枠の記録（finance/usage.json）のひな形を作る
  free-tier --business 事業                    無料枠の残りと、上限に届く日を計算する
"""

import argparse
import calendar
import datetime as dt
import math
import re
import sys
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

TYPES = ["売上", "返金", "手数料", "集客費", "費用"]  # 集客費は、広告など、新しい人を集めるためのお金
TOTAL = {"amount": "money", "count": "int", "source": "text"}
CONTROL = {"month": "month", "until": "date", "totals": {t: TOTAL for t in TYPES}, "payers": "int", "new_payers": "int"}
COLUMNS = {"id", "date", "type", "amount", "months", "ref", "source"}
USAGE = {"service": "text", "unit": "text", "limit": "plus", "reset": ("one", ["毎日", "毎月", "なし"]), "price_after": "text", "alternative": "text", "source": "url",
         "points": ("list", {"date": "date", "used": "money"}, 1)}
WARN = 0.7      # 上限の7割で知らせる。代わりの方法に切り替える時間を残すため
RECENT = 7      # 増え方は、全体の平均と、最近この日数の平均の速い方で見る。急に増えたときに遅れないため
STALE_DAYS = 7  # 最後の記録がこれより古ければ、見込みを出さない


def folder(b: str) -> Path:
    return ops.ROOT / "business" / ops.slug(b, "business") / "finance"


def money(v: Decimal) -> str:
    return f"{v:,}円" if v != v.to_integral_value() else f"{int(v):,}円"


def amount_of(r: dict) -> Decimal:
    return Decimal(r["amount"].replace(",", "").replace("円", "").replace("¥", ""))


def month(ledger: Path, control: dict, pb: ops.Problems) -> dict[str, Decimal]:
    sums, counts, seen = {t: Decimal(0) for t in TYPES}, dict.fromkeys(TYPES, 0), {}
    for i, r in ops.rows(ledger, COLUMNS):
        w = f"{i}行目"
        try:
            amount = amount_of(r)
            assert amount.is_finite()
        except (InvalidOperation, AssertionError):
            pb.error(w, f"金額が読めません：「{r['amount']}」。1200 のように数字だけで書いてください")
            continue
        if not ops._is_date(r["date"]):
            pb.error(w, f"日付が読めないか、暦にない日です：「{r['date']}」。2026-12-25 の形で書いてください")
            continue
        if not r["date"].startswith(control["month"]):
            pb.error(w, f"{control['month']} の取引ではありません：{r['date']}。その月のファイルに書いてください")
        elif r["date"] > control["until"]:
            pb.error(w, f"数えた期間の終わり（{control['until']}）より後の取引です：{r['date']}")
        if r["type"] == "返金":
            if not re.fullmatch(r"\d|[1-5]\d|60", r["months"]):
                pb.error(w, f"返金の months には、契約が終わったなら 0、契約が続くなら、値引きした月数を 1から60 の数で書いてください：{r['months'] or '（空）'}")
            if not r["ref"]:
                pb.error(w, "返金の ref に、元の売上の番号（id）を書いてください")
        elif r["type"] == "売上" and not r["months"]:
            pb.error(w, "売上の months が空です。何か月分の支払いかを書いてください（1か月分か1回だけの支払いなら 1、年払いなら 12）。空のままだと、年払いの全額が1か月の売上になります")
        elif not re.fullmatch(r"([1-9]|[1-5]\d|60)?", r["months"]):
            pb.error(w, f"months には、何か月分の支払いかを 1から60 の数で書いてください（1か月分か1回だけの支払いなら 1）：{r['months']}")
        if r["type"] not in TYPES:
            pb.error(w, f"種類は {'・'.join(TYPES)} のどれかにしてください：{r['type']}")
            continue
        if amount < 0:
            pb.error(w, "金額は正の数で書き、返金と費用は種類で分けてください")
        if not r["id"] or r["id"] in seen:
            pb.error(w, f"取引の番号がないか、{seen.get(r['id'], '前の行')}と同じです：{r['id']}")
        if not r["source"]:
            pb.error(w, "取得した場所（source）がありません")
        for name in sorted({n for v in r.values() for n, _ in ops.find_personal(v)}):  # 列ごとに調べる。つなげると、番号と日付が1つの番号に見える
            if name != "電話番号":
                pb.error(w, f"{name}が書かれています。取引した人の情報は入れないでください")
        seen[r["id"]] = w
        sums[r["type"]] += amount
        counts[r["type"]] += 1
    for t in TYPES:
        want = control["totals"][t]
        diff = sums[t] - Decimal(str(want["amount"]))
        if diff or counts[t] != want["count"]:
            pb.error(f"{control['month']} の{t}", f"記録は{money(sums[t])}・{counts[t]}件、元の画面（{want['source']}）は{money(Decimal(str(want['amount'])))}・{want['count']}件で、合いません（差は{money(diff)}）")
    return sums


def after(day: str, target: str) -> int:
    """day の月から target の月までの月数。"""
    return (int(target[:4]) - int(day[:4])) * 12 + int(target[5:7]) - int(day[5:7])


def part(amount: Decimal, n: int, k: int) -> Decimal:
    """n か月に割ったときの、k 番目（0から）の月の分。割り切れない分は最後の月に入れ、合計を元の金額と必ず合わせる。"""
    if not 0 <= k < n:
        return Decimal(0)
    one = (amount / n).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    return amount - one * (n - 1) if k == n - 1 else one


def spread(d: Path, target: str, pb: ops.Problems) -> dict[str, Decimal]:
    """年払いなどを、使える月ごとに割った、この月の分。まとめて受け取った月だけ、良く見えないようにするため。

    契約が終わった返金では、元の売上の残りの月の分を、返金した月にまとめる。続く契約の返金は、返金した月から割って引く。その契約が後で終わったら、割った残りも、終わった月にまとめる。
    """
    out = {t: Decimal(0) for t in TYPES}
    rows = []
    for f in sorted(d.glob("????-??.csv")):
        for i, r in ops.rows(f, COLUMNS):
            try:
                ok = amount_of(r).is_finite() and r["type"] in TYPES and ops._is_date(r["date"]) and int(r["months"] or 1) >= 0
            except (InvalidOperation, ValueError):
                ok = False
            if ok:
                rows.append(r)
            else:  # 黙って外すと、年払いの月割りの金額が変わる
                pb.error(f"{f.name} の{i}行目", f"日付、種類、金額、months のどれかが読めません：{r['date']}、{r['type']}、{r['amount']}、{r['months']}")
    if pb.errors:
        return out
    sales = {r["id"]: r for r in rows if r["type"] == "売上"}
    back, ends = {}, {}
    for r in sorted((r for r in rows if r["type"] == "返金"), key=lambda r: r["date"]):
        s, w = sales.get(r["ref"]), f"返金 {r['id']}"
        if not s:
            pb.error(w, f"元の売上（{r['ref']}）が、どの月の記録にもありません")
            continue
        back[r["ref"]] = back.get(r["ref"], Decimal(0)) + amount_of(r)
        if r["date"] < s["date"] or back[r["ref"]] > amount_of(s):
            pb.error(w, f"元の売上（{r['ref']}）より前の日付か、返金の合計が売上より多くなっています")
        elif r["months"] == "0":
            ends.setdefault(r["ref"], r["date"][:7])
        elif (left := max(int(s["months"] or 1) - after(s["date"], r["date"][:7]), 1)) < int(r["months"] or 1):  # 残りが1か月より少なくても、返金した月の1か月分としては書ける
            pb.error(w, f"months（{r['months']}）が、元の売上の残りの月数（{left}）より多くなっています。契約が続く返金は、残りの月に割ります。長く書くと、返金した月の利益が良く見えます。{left} 以下にしてください")
    for r in rows:
        n, k, v = int(r["months"] or 1), after(r["date"], target), amount_of(r)
        end = ends.get(r["id"] if r["type"] == "売上" else r["ref"] if r["type"] in ("手数料", "返金") else "")  # 終わった契約の手数料と、値引きの返金も、残りの月には割らない
        if end and r["date"][:7] > end:
            out[r["type"]] += v if k == 0 else 0  # 契約が終わった後に付いたもの。前の月に戻さず、付いた月に入れる
        elif end:
            stop = after(r["date"], end)
            out[r["type"]] += part(v, n, k) if k < stop else v - sum(part(v, n, i) for i in range(stop)) if k == stop else 0
        else:
            out[r["type"]] += part(v, max(n, 1), k)
    return out


def summary(c: dict, s: dict[str, Decimal], even: dict[str, Decimal]) -> list[list[str]]:
    one = lambda v: money(v.quantize(Decimal(1)))  # noqa: E731
    cost = None
    left = even["売上"] - sum(even[t] for t in TYPES[1:])
    keep = (left + even["集客費"]) / c["payers"] if c["payers"] else None  # 集客費を引く前の、1人の1か月の残り
    if c["new_payers"]:
        cost = even["集客費"] / c["new_payers"]
    back = ("計算できない" if keep is None or cost is None else "集客費を使っていない" if not cost else "取り戻せない（1人の1か月の残りが0円以下）" if keep <= 0 else f"約{float(cost / keep):.1f}か月")
    last = calendar.monthrange(*map(int, c["month"].split("-")))[1]
    days = int(c["until"][-2:])
    return [["受け取ったお金から残る金額", money(s["売上"] - sum(s[t] for t in TYPES[1:]))], ["月割りで残る金額", one(left)], *[[t, money(s[t]) + (f"（月割りでは{one(even[t])}）" if even[t] != s[t] else "")] for t in TYPES],
            ["お金を払った人", f"{c['payers']:,}人（うち新しい人{c['new_payers']:,}人）"], ["1人が1か月に残す金額（集客費を引く前）", one(keep) if keep is not None else "計算できない（払った人が0人）"],
            ["新しい1人を集めるのにかかったお金", one(cost) if cost is not None else "計算できない（新しい人が0人）"], ["集客費を取り戻すまで", back],
            ["数えた期間", f"{c['month']}-01 から {c['until']} まで（{days}日分）" + ("" if days == last else "。1か月分ではありません")]]


def closed(b: str, target: str, pb: ops.Problems) -> tuple[list[list[str]], Decimal, int]:
    """その月の表、月割りで残る金額、数えた日数。改善の判定が、手で写した金額ではなく、この計算と照らせるようにする。"""
    d = folder(b)
    c = ops.load(d / f"{target}.json")
    if ops.check(c, CONTROL, "元の画面の合計", pb) and c["month"] != target:
        pb.error("month", f"{c['month']} と書かれています。ファイルの名前（{target}）と同じにしてください")
    if pb.errors:
        return [], Decimal(0), 0
    if not c["until"].startswith(target) or c["until"] > ops.today().isoformat():
        pb.error("until", f"数えた期間の終わりは、{target} の中の、今日までの日にしてください：{c['until']}")
    whole = f"{target}-{calendar.monthrange(*map(int, target.split('-')))[1]:02d}"
    ended = (f := d.parent / "product.json").is_file() and ops.load(f).get("stage") == "終了"
    if target < ops.today().isoformat()[:7] and c["until"] != whole and not ended:
        pb.error("until", f"終わった月は、月末（{whole}）まで数えてください。途中までの数字だと、この月が判定から外れます")
    if c["new_payers"] > c["payers"]:
        pb.error("new_payers", "新しい人が、払った人より多くなっています")
    s = month(d / f"{target}.csv", c, pb)
    if pb.errors:
        return [], Decimal(0), 0
    even = spread(d, target, pb)
    return summary(c, s, even), (even["売上"] - sum(even[t] for t in TYPES[1:])).quantize(Decimal(1)), int(c["until"][-2:])


def forecast(u: dict, today: dt.date) -> tuple[str, str, float]:
    pts = sorted({p["date"]: p["used"] for p in u["points"]}.items())  # 同じ日に2回あれば、後に書いたものを使う
    day, used = dt.date.fromisoformat(pts[-1][0]), pts[-1][1]
    if day > today:
        return "日付が違う", f"最後の記録（{day}）が、今日より後の日付です", used
    if u["reset"] == "毎月" and (day.year, day.month) != (today.year, today.month):
        return "記録が古い", f"今月の記録がありません（最後は{day}）。上限は月の初めに戻るため、今月の利用量を加えてから計算してください", used
    share = used / u["limit"]
    if (today - day).days > STALE_DAYS:
        return "記録が古い", f"最後の記録が{day}です。今の利用量を加えてから計算してください", used
    if share >= 1:
        return "上限に届いた", "今すぐ止めるか、代わりの方法に替える", used
    if u["reset"] == "毎日":
        top, n = max(v for _, v in pts[-30:]) / u["limit"], (day - dt.date.fromisoformat(pts[0][0])).days
        near = [p for p in pts if (day - dt.date.fromisoformat(p[0])).days >= RECENT][-1:] or pts[:1]
        speed = max((used - v) / (day - dt.date.fromisoformat(at)).days for at, v in {pts[0], *near}) if n else 0  # 1日の量が、1日にどれだけ増えているか
        left = (u["limit"] - used) / speed if speed > 0 else math.inf
        soon = f"。1日の量が今のまま増えると {day + dt.timedelta(days=int(left + 1e-6))} に上限へ届く" if left <= 365 else ""
        return ("注意" if top >= WARN or left <= 30 else "余裕あり"), f"最も多い日で上限の{ops.pct(top)}{soon}", used
    if u["reset"] == "毎月":
        pts = [p for p in pts if p[0][:7] == pts[-1][0][:7]]
        if pts[0][0][-2:] != "01":
            pts.insert(0, (pts[0][0][:8] + "01", 0))
        elif len(pts) == 1 and used > 0:  # 月の1日だけの記録。月の初めは0なので、1日分の増え方が分かる
            pts.insert(0, ((day - dt.timedelta(days=1)).isoformat(), 0))
        end = day.replace(day=calendar.monthrange(day.year, day.month)[1])
    else:
        end = None
    speeds = []
    old = [p for p in pts if (day - dt.date.fromisoformat(p[0])).days >= RECENT]
    for start in (pts[0], old[-1] if old else pts[0]):  # 全体と、最近
        n = (day - dt.date.fromisoformat(start[0])).days
        if n > 0:
            speeds.append((used - start[1]) / n)
    low = max((i for i in range(len(pts))), key=lambda i: (-pts[i][1], i))  # 一度減らした後は、減らした所からの増え方を見る
    if (n := (day - dt.date.fromisoformat(pts[low][0])).days) > 0:
        speeds.append((used - pts[low][1]) / n)
    speed = max(speeds, default=0)
    warn = "注意" if share >= WARN else "余裕あり"
    if not speeds:
        return warn, "記録が1回だけのため、増え方は分からない", used
    if speed <= 0:
        return warn, "増えていない", used
    if (u["limit"] - used) / speed > 3650:
        return warn, "今の増え方では、10年以上届かない", used
    hit = max(day + dt.timedelta(days=int((u["limit"] - used) / speed + 1e-6)), today)
    if end and hit > end:
        return warn, f"今月は届かない見込み（月末で{ops.pct((used + speed * (end - day).days) / u['limit'])}）", used
    return ("注意" if share >= WARN or (hit - today).days <= 30 else "余裕あり"), f"今の増え方だと {hit} に届く", used


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "month", "report", "new-usage", "free-tier"])
    ap.add_argument("--business", required=True)
    ap.add_argument("--month")
    a = ap.parse_args()
    d, pb = folder(a.business), ops.Problems()
    if a.action in ("new", "month", "report") and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", a.month or ""):
        raise ops.OpsError("--month は 2026-12 の形で書いてください")
    if a.action == "new":
        ops.save(d / f"{a.month}.csv", "id,date,type,amount,months,ref,source", new=True)
        print(f"作りました：{ops.save(d / f'{a.month}.json', ops.blank(CONTROL) | {'month': a.month}, new=True)}\ncsv には取引を1行ずつ、json には元の画面に出ている合計と件数を書きます。csv から計算した数字を json に写さないでください")
        return 0
    if a.action == "new-usage":
        print(f"作りました：{ops.save(d / 'usage.json', [ops.blank(USAGE)], new=True)}")
        return 0
    if a.action != "free-tier":
        rows, _, _ = closed(a.business, a.month, pb)
        if pb.errors:
            return pb.finish("")
        text = ops.table(["項目", a.month], rows)
        whole = f"# {a.month} のお金の集計\n\n{text}"
        if a.action == "month":
            ops.same_report(d / f"{a.month}.md", whole, pb)
        print(text)
        code = pb.finish("全ての種類が、元の画面の合計と件数に合いました")
        if a.action == "report" and code == 0:
            print(f"作りました：{ops.save_report(d / f'{a.month}.md', whole)}")
        return code
    data = ops.load(d / "usage.json")
    if not isinstance(data, list) or not data:
        raise ops.OpsError("サービスの一覧（[]）に、1件以上書いてください")
    rows = []
    for u in data:
        w = f"{u.get('service', '名前なし')}（{u.get('unit', '')}）"
        if not ops.check(u, USAGE, w, pb):
            continue
        state, detail, used = forecast(u, ops.today())
        rows.append([w, f"{ops.num(used)} / {ops.num(u['limit'])}" + (f"（{u['reset']}、0に戻る）" if u["reset"] != "なし" else ""), state, detail, u["price_after"]])
        if state in ("記録が古い", "日付が違う"):
            pb.error(w, detail)
        elif state != "余裕あり":
            pb.note(w, f"{state}。代わりの方法：{u['alternative']}")
    print(ops.table(["無料枠", "利用量", "状態", "見込み", "超えたとき"], rows))
    return pb.finish("計算できました")


if __name__ == "__main__":
    ops.run(main)
