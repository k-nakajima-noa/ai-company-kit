"""量のある単純作業を分け、全件が1回ずつ処理されたかを照合する。

  split --items items.json --size 40 --out DIR   作業を分けたファイル（part-001.json など）を作る
  check --out DIR                                結果（result-001.json など）に、抜け、重複、余分がないかを調べる
  redo  --out DIR --result やり直した結果.json     渡し直した件の結果を、元の番号のファイルに入れ替える
  merge --out DIR --to 結果.json                 照合に通った結果を、元の順番で1つにまとめる

items.json：[{"key": "重ならない名前", "input": "処理するもの"}]
result-001.json：[{"key": "同じ名前", "seen": "input の始めの8文字か、終わりの12文字（split が決めて表示する）", "output": "処理した結果", "skipped": ""}]（処理しなかったら output を "" にし、skipped に理由）
"""

import argparse
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

ITEM = {"key": "text", "input": "text"}
RESULT = {"key": "text", "seen": "text", "output": "any", "skipped?": "any"}


ENDS = {"始めの8文字": lambda t: t.strip()[:8], "終わりの12文字": lambda t: t.strip()[-12:]}


def filled(v) -> bool:
    """値が書かれているか。数字の0と false は、処理した結果として数える。"""
    return v is not None and str(v).strip() != ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["split", "check", "redo", "merge"])
    ap.add_argument("--items")
    ap.add_argument("--size", type=int, default=40)
    ap.add_argument("--out", required=True)
    ap.add_argument("--to")
    ap.add_argument("--result")
    a = ap.parse_args()
    out, pb = Path(a.out), ops.Problems()
    if a.action == "split":
        items = ops.load(a.items) if a.items else None
        if not isinstance(items, list) or not items or a.size < 1:
            raise ops.OpsError("--items に1件以上の一覧を、--size に1以上の数を渡してください")
        for i, x in enumerate(items, 1):
            ops.check(x, ITEM, f"{i}件目", pb)
        dup = [k for k, n in Counter(x.get("key") for x in items if isinstance(x, dict)).items() if n > 1]
        if dup:
            pb.error("key", f"重なっています：{'、'.join(map(str, dup[:5]))}")
        if pb.errors:
            return pb.finish("")
        if list(out.glob("part-*.json")) or list(out.glob("result-*.json")):
            raise ops.OpsError(f"前の作業のファイルが残っています。全てやり直すときも、新しい作業フォルダを使ってください：{out}")
        parts = [items[i:i + a.size] for i in range(0, len(items), a.size)]
        for i, p in enumerate(parts, 1):
            ops.save(out / f"part-{i:03d}.json", p)
        kinds = {k: len({cut(x["input"]) for x in items}) for k, cut in ENDS.items()}
        end = max(kinds, key=kinds.get)  # 画像の場所のように始めが同じものでは、始めの文字で取り違えを見つけられない
        ops.save(out / "seen.json", {"seen": end})
        if kinds[end] < len(items):
            print(f"確認　{end}が同じものが{len(items) - kinds[end]}件あります。それらの間の取り違えは、照合では見つかりません。input の始めか終わりに、違いの分かる番号を付けることを考えてください")
        print(f"seen には、input の{end}を写させてください")
        print(f"{len(items)}件を{len(parts)}個に分けました。part-001.json の結果は、同じ番号の result-001.json に保存させてください")
        return 0
    if a.action == "merge" and not a.to:
        raise ops.OpsError("--to に、まとめた結果を保存するファイルを渡してください")
    parts = {f.stem[5:]: ops.load(f) for f in sorted(out.glob("part-*.json"), key=lambda f: (len(f.stem), f.stem))}
    if not parts:
        raise ops.OpsError(f"part-*.json がありません：{out}")
    if a.action == "redo":
        if not a.result:
            raise ops.OpsError("--result に、渡し直した件の結果のファイルを渡してください（名前は result- で始めない）")
        for r in ops.load(a.result):
            no = next((n for n, items in parts.items() if any(x["key"] == r.get("key") for x in items)), None)
            if not no:
                raise ops.OpsError(f"頼んでいない結果があります：「{r.get('key')}」")
            f = out / f"result-{no}.json"
            old = [x for x in (ops.load(f) if f.is_file() else []) if x.get("key") != r["key"]]
            ops.save(f, old + [r])
        print("入れ替えました。check で照合してください")
        return 0
    for f in out.glob("result-*.json"):
        if f.stem[7:] not in parts:
            pb.error(f.name, "同じ番号の part がありません。番号の書き間違いか、前の作業の残りです")
    done, results = [], {}
    end = ops.load(out / "seen.json")["seen"] if (out / "seen.json").is_file() else "始めの8文字"
    for no, items in parts.items():
        f, w = out / f"result-{no}.json", f"result-{no}.json"
        if not f.is_file():
            pb.error(w, "結果のファイルがありません")
            continue
        rows = ops.load(f)
        if not isinstance(rows, list):
            pb.error(w, "結果は、1件ずつを並べた一覧（[]）で書かせてください")
            continue
        rows = [r for i, r in enumerate(rows, 1) if ops.check(r, RESULT, f"{w} の{i}件目", pb)]
        got, want = Counter(r["key"] for r in rows), [x["key"] for x in items]
        text = {x["key"]: ENDS[end](x["input"]).strip() for x in items}
        for r in rows:
            whole = {x["key"]: x["input"].strip() for x in items}.get(r["key"], "")
            if r["key"] in text and len(whole) <= len(text[r["key"]]) and r["seen"].strip() != whole:  # 渡したものが短いときは、全体が同じかを調べる。「1」の結果に「11」の結果が入っても、始めの文字は同じになるため
                pb.error(w, f"「{r['key']}」の seen が、input と違います。別の件の結果が入っていないかを確かめてください")
            elif r["key"] in text and (not (r["seen"].strip().startswith(text[r["key"]]) if end == "始めの8文字" else r["seen"].strip().endswith(text[r["key"]]))):
                pb.error(w, f"「{r['key']}」の seen が、input の{end}と違います。別の件の結果が入っていないかを確かめてください")
        for k in want:
            if got[k] != 1:
                pb.error(w, f"「{k}」の結果が{got[k]}件あります")
        for k in sorted(set(got) - set(want)):
            pb.error(w, f"頼んでいない結果があります：「{k}」")
        for r in rows:
            if filled(r["output"]) == filled(r.get("skipped")):
                pb.error(w, f"「{r['key']}」は、output か skipped のどちらか1つだけを書いてください")
            results[r["key"]] = r
        done += items
    skipped = [r for r in results.values() if filled(r.get("skipped"))]
    same = Counter(str(r["output"]).strip() for r in results.values() if filled(r["output"])).most_common(1)
    if len(results) >= 5 and len(skipped) >= len(results) / 2:
        pb.error("結果", f"{len(results)}件のうち{len(skipped)}件が処理されていません。頼み方か、渡した中身を見直してください")
    if same and len(results) >= 5 and same[0][1] >= len(results) * 0.8:
        pb.note("結果", f"{len(results)}件のうち{same[0][1]}件が同じ結果です：「{same[0][0][:30]}」。読まずに同じ答えを書いていないかを確かめてください")
    code = pb.finish(f"{len(done)}件が1回ずつ処理されています（処理しなかったもの{len(skipped)}件）")
    for r in skipped:
        print(f"処理しなかったもの　{r['key']}：{r['skipped']}")
    if code == 0:
        sample = random.SystemRandom().sample(done, min(5, len(done)))
        print("照合したのは件数だけです。中身は、全件を元と比べて読んでください。最初に比べる5件：" + "、".join(x["key"] for x in sample))
        if a.action == "merge":
            print(f"まとめました：{ops.save(a.to, [results[x['key']] for x in done], new=True)}")
    return code


if __name__ == "__main__":
    ops.run(main)
