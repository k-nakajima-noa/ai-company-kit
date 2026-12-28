"""操作ごとの自動化の方法を1つの一覧で管理する（knowledge/automation.json）。

  show                    一覧を表で出す
  new --op 操作の名前     調べる操作を1つ加える
  check                   書き方と根拠を調べる
  stale --days 30         調べ直す操作と、その理由を出す
  cover --ops ops.json    事業に必要な操作（[{"op": 名前, "per_month": 月の回数, "minutes": 1回の分}]）に、人の操作がどれだけ残るかを調べる
"""

import argparse
import datetime as dt
import difflib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

FILE = ops.ROOT / "knowledge" / "automation.json"
ROUTES = ["公式のAPIかCLI", "コネクタ", "無料の別サービス", "別の媒体か作り方", "ブラウザの自動操作"]
STATES = ["自動でできる", "最初だけ人が行う", "人が行う", "分からない"]
RESULTS = ["できる", "できない", "候補", "未確認"]
PROOFS = ["動かして確かめた", "公式の資料", "公式以外の資料", "なし"]
WHY = ["本人確認", "契約への同意", "支払いの承認", "ほかの人の協力", "全ての方法が使えない", "なし"]  # 人が行う理由
FIXED = {"本人確認", "契約への同意", "支払いの承認"}  # 方法を探しても、代わりに行わないもの
FACT = {"text": "text", "source": "text"}  # source は、開いた資料のアドレスか、動かした作業の記録のid。どちらもなければ「確かめていない」
UNSURE = "確かめていない"
ROW = {
    "op": "text", "state": ("one", STATES), "use": ("one", [*ROUTES, "なし"]), "how": "text", "human": FACT, "human_why": ("one", WHY),
    "cost": FACT, "limits": FACT, "renew": "text", "needs": ("texts", 0), "checked": "date",
    "tried": {r: {"result": ("one", RESULTS), "detail": "text", "proof": ("one", PROOFS), "source": "any"} for r in ROUTES},
}


def known(source: str) -> bool:
    return (source.startswith("https://") and not ops.is_sample(source)) or (ops.ROOT / "records" / f"{source}.json").is_file()


def examine(rows: list, pb: ops.Problems) -> None:
    if not isinstance(rows, list) or not rows:
        raise ops.OpsError("操作の一覧（[]）に、1件以上書いてください")
    seen = set()
    for r in rows:
        w = f"操作「{r.get('op', '名前なし') if isinstance(r, dict) else r}」"
        if not ops.check(r, ROW, w, pb):
            continue
        if ops.normalize(r["op"]) in seen:
            pb.error(w, "同じ操作が2行あります")
        seen.add(ops.normalize(r["op"]))
        if r["checked"] > ops.today().isoformat():
            pb.error(w, "確認日が未来です")
        for k, label in (("cost", "費用"), ("limits", "制限"), ("human", "人が行うこと")):
            src = r[k]["source"].strip()
            if src != UNSURE and not known(src):
                pb.error(w, f"{label}の source に、開いた資料のアドレスか、動かした作業の記録のidを書いてください。どちらもなければ「{UNSURE}」と書きます")
            elif src == UNSURE and r["state"] != "分からない":
                pb.error(w, f"{label}の根拠を確かめていないため、「{r['state']}」と決められません。資料を開くか、state を「分からない」にしてください")
        left = [k for k, t in r["tried"].items() if t["result"] in ("未確認", "候補")]
        for k, t in r["tried"].items():
            if t["result"] in ("できる", "できない") and t["proof"] == "なし":
                pb.error(w, f"「{k}」を「{t['result']}」と決めた根拠がありません。資料を開くか、「未確認」にしてください")
            if t["proof"] in ("公式の資料", "公式以外の資料") and (not str(t["source"]).startswith("https://") or ops.is_sample(t["source"])):
                pb.error(w, f"「{k}」の source に、開いた資料のアドレスを書いてください")
            if t["proof"] == "動かして確かめた" and not (ops.ROOT / "records" / f"{t['source']}.json").is_file():
                pb.error(w, f"「{k}」の source に、動かした作業の記録のidを書いてください（records にあるもの）")
        if r["state"] in ("自動でできる", "最初だけ人が行う"):
            t = r["tried"].get(r["use"])
            if not t or t["result"] != "できる" or t["proof"] not in ("動かして確かめた", "公式の資料"):
                pb.error(w, f"「{r['state']}」にするには、使う方法（use）が「できる」で、公式の資料か実際の動作で確かめられている必要があります")
        if r["state"] == "自動でできる" and r["human_why"] != "なし":
            pb.error(w, "人の操作が残るなら、「自動でできる」にしないでください")
        if r["state"] in ("人が行う", "最初だけ人が行う") and r["human_why"] == "なし":
            pb.error(w, "human_why に、人が行う理由を書いてください")
        if r["state"] == "人が行う" and (never := [k for k, t in r["tried"].items() if t["result"] == "未確認"]):
            pb.error(w, f"毎回、人の操作が残る操作なのに、まだ調べていない方法があります：{'、'.join(never)}。人の操作をなくせる方法がないかを、全て調べてください")
        if r["state"] == "人が行う" and r["human_why"] == "全ての方法が使えない" and left:
            pb.error(w, f"人が行うと決めるには、残りの方法も調べてください：{'、'.join(left)}")


def again(r: dict, days: int) -> list[str]:
    """調べ直す理由。なければ空。"""
    out = []
    if (ops.today() - dt.date.fromisoformat(r["checked"])).days > days:
        out.append(f"確認から{days}日を過ぎた")
    if r["state"] == "分からない":
        out.append("できるかが決まっていない")
    if r["state"] == "人が行う":
        out.append("毎回、人の操作が残っている")
    if r["use"] != "なし" and r["tried"][r["use"]]["proof"] != "動かして確かめた":
        out.append("使う方法を、まだ動かしていない")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["show", "new", "check", "stale", "cover"])
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--ops")
    ap.add_argument("--op")
    a = ap.parse_args()
    rows, pb = ops.load(FILE) if FILE.is_file() else [], ops.Problems()
    if a.action == "new":
        if not (a.op or "").strip():
            raise ops.OpsError("--op に、操作の名前を「何をどうする」の形で書いてください（例：Xへの投稿）")
        if any(ops.normalize(r["op"]) == ops.normalize(a.op) for r in rows):
            raise ops.OpsError(f"すでにあります：{a.op}")
        empty = {"result": "未確認", "detail": "調べていない", "proof": "なし", "source": ""}
        rows.append({"op": a.op, "state": "分からない", "use": "なし", "how": "調べていない", "human": {"text": "調べていない", "source": UNSURE}, "human_why": "なし", "cost": {"text": "調べていない", "source": UNSURE}, "limits": {"text": "調べていない", "source": UNSURE}, "renew": "調べていない",
                     "needs": [], "checked": ops.today().isoformat(), "tried": {k: dict(empty) for k in ROUTES}})
        print(f"加えました：{ops.save(FILE, rows)}")
        return 0
    if a.action == "check":
        examine(rows, pb)
        return pb.finish(f"{len(rows)}件の操作の書き方に問題はありません")
    examine(rows, pb)
    if pb.errors:
        return pb.finish("")
    if a.action == "show":
        print(ops.table(["操作", "状態", "使う方法", "人が行うこと", "費用", "制限", "期限が切れるもの", "まだ調べ終えていない方法", "確認日"],
                        [[r["op"], r["state"], r["how"], r["human"]["text"], r["cost"]["text"], r["limits"]["text"], r["renew"], "、".join(k for k, t in r["tried"].items() if t["result"] in ("未確認", "候補")) or "なし", r["checked"]] for r in rows]))
        return 0
    if a.action == "stale":
        old = [[r["op"], r["state"], "、".join(x), "、".join(k for k, t in r["tried"].items() if t["result"] in ("未確認", "候補")) or "なし"] for r in rows if (x := again(r, a.days))]
        print(ops.table(["操作", "状態", "調べ直す理由", "まだ調べ終えていない方法"], old) if old else "調べ直す操作はありません")
        return 0
    need = ops.load(a.ops) if a.ops else None
    if not isinstance(need, list) or not need:
        raise ops.OpsError('--ops に、必要な操作の一覧（[{"op": "Xへの投稿", "per_month": 30, "minutes": 5}]）を渡してください')
    by, out, total = {ops.normalize(r["op"]): r for r in rows}, [], 0.0
    for n in need:
        if not ops.check(n, {"op": "text", "per_month": "money", "minutes": "money"}, "必要な操作", pb):
            continue
        r = by.get(ops.normalize(n["op"]))
        time = n["per_month"] * n["minutes"] if r and r["state"] == "人が行う" else 0
        total += time
        out.append([n["op"], r["state"] if r else "一覧にない", r["human"]["text"] if r else "new で加えて調べる", f"{time:g}分" if time else "-"])
        near = difflib.get_close_matches(n["op"], [x["op"] for x in rows], 1, 0.4)
        if not r and near:
            pb.error(n["op"], f"一覧にありません。「{near[0]}」のことなら、同じ名前で書いてください")
        elif not r or r["state"] == "分からない":
            pb.error(n["op"], "自動でできるかが分かっていません。先に調べてください")
        elif r["state"] == "人が行う":
            pb.note(n["op"], f"毎回、人の操作が残ります（{r['human_why']}）：{r['human']['text']}")
        elif r["state"] == "最初だけ人が行う":
            pb.note(n["op"], f"最初の1回だけ、本人の操作が要ります（{r['human_why']}）：{r['human']['text']}")
        if r and r["renew"].strip() not in ("なし", "調べていない"):
            pb.note(n["op"], f"期限が切れるもの、後で人の操作が要るもの：{r['renew']}")
        if r and r["use"] != "なし" and r["tried"][r["use"]]["proof"] != "動かして確かめた":
            pb.note(n["op"], "資料で確かめただけで、実際には動かしていません")
    print(ops.table(["操作", "状態", "人が行うこと", "月にかかる人の時間"], out))
    return pb.finish(f"必要な操作は全て調べてあります。毎月決まって残る人の作業は{total:g}分です。「確認」に出た、最初の操作と、期限で要る操作は、この時間に入っていません")


if __name__ == "__main__":
    ops.run(main)
