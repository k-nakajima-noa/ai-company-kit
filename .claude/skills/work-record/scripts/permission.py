"""権限の追加を、本人への1つの質問にまとめて、作業の記録に加える。

  permission.py --template              request.json のひな形を出す
  permission.py --input request.json    依頼の範囲を調べ、記録の質問（ask）に加え、本人に送る文を出す

本人の答えは record.py answer --about 権限 --target <この命令が出す名前> で記録に残す。
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "lib"), str(Path(__file__).resolve().parent)]
import ops  # noqa: E402
import record  # noqa: E402

# 種類 → 本人の操作（公式の資料 cloud-environments、claude-projects を2026-12-25に確認）。操作が要らないものは空にする
OPEN = "ブラウザで https://claude.ai/code を開き、スレッド「{thread}」を開いて、題名の横の「⋯」から「Edit environment」を押す"
HOW = {
    "検索と公開ページを読むこと": [],
    "リポジトリ": [],  # 許可の後に、CEOが会話の中でProjectに加える
    "新しいリポジトリ": ["https://github.com/new を開き、Repository name に下の名前を入れ、「Private」を選び、「Add a README file」をオンにして「Create repository」を押す",
                 "https://github.com/settings/installations を開き、Claude の「Configure」を押す。Repository access が「All repositories」なら、何も変えずに閉じる。「Only select repositories」なら、一覧に今作ったリポジトリを加えて「Save」を押す"],
    "サイト": ["スレッド「{thread}」を開く。AIが出した設定の変更案のカードに、下の文だけが加わっていることを見て、許可する。これで終わり。カードが出ていないときだけ、代わりに次を行う："
            + OPEN + "。「Network access」を開いて「Limited」を選び、「Allowed domains」に下の文を1行ずつ加え、「Save changes」を押す"],
    "鍵": [OPEN, "「Network secrets」を開いて「Add secret」を押す。Secret type は Bearer のまま、Allowed websites と Custom headers に下のとおりに入れ、Value に鍵を貼り、「Add」を押す（鍵はチャットに書かない）。鍵が2つ以上あるときは、鍵ごとに「Add secret」から繰り返す"],
    "環境変数": [OPEN, "「Environment variables」を開き、下の文を加え、「=」の後ろに値を書いて「Save changes」を押す（値はチャットに書かない）"],
    "コネクタ": ["スレッド「{thread}」の入力欄の「+」から「Connectors」を開き、表に書いた名前のものだけをオンにする"],
}
LATER = {"リポジトリ", "新しいリポジトリ", "環境変数"}  # 動いているスレッドには届かず、新しいスレッドから使えるもの
OTHER = ["本人のパソコン", "ほかのProjectsへのメッセージ", "定期実行"]  # 操作が場合ごとに違うため、steps に書く
SPEC = {"record": "text", "work": "text", "thread": "text", "why_now": "text",
        "items": ("list", {"kind": ("one", [*HOW, *OTHER]), "name": "text", "use": "text", "mode": ("one", ["読むだけ", "送る・変える"]), "if_not": "text", "until": "text", "cost": "text", "why_wide?": "text", "get?": ("texts", 1), "to?": "text", "header?": "text"}, 1), "steps?": ("texts", 0)}
# 後で戻すときの操作
BACK = {
    "検索と公開ページを読むこと": "「もう使わないで」と言えば、使うのをやめます", "リポジトリ": "「このリポジトリを外して」と言えば、CEOがProjectから外します",
    "新しいリポジトリ": "作ったリポジトリは、GitHubのそのリポジトリの「Settings」のいちばん下の「Delete this repository」で消せます", "コネクタ": "同じ画面でオフにできます",
}
SITE = r"[a-z0-9-]+(\.[a-z0-9-]+)+"
FREE = re.compile(r"(費用は)?(なし|無料|0円|かかりません|ありません)。?")  # 文の全体がこれだけのとき。「最初の月は無料」を、費用なしと取り違えないため


def examine(d: dict, pb: ops.Problems) -> None:
    seen = set()
    if any(ops.find_secrets(t) or ops.guess_secrets(t) for t in ops.texts(d)):
        pb.error("依頼", "鍵の値を書かないでください。名前だけを書きます")
    for x in d["items"]:
        w = f"{x['kind']}「{x['name']}」"
        if x["kind"] == "鍵":
            if not re.fullmatch(SITE, x.get("to") or ""):
                pb.error(w, "to に、鍵を送る先のサイトを www.example.com の形で1つだけ書いてください。鍵は、この送り先への要求だけに付きます")
            if not re.fullmatch(r"[A-Za-z0-9-]+( \S+)?", x.get("header", "Authorization Bearer")):
                pb.error(w, "header は「Authorization Bearer」のように、名前と、値の前に付く言葉を、空白で分けて書いてください")
            if not x.get("get"):
                pb.error(w, "get に、本人が鍵を手に入れる操作を、開くアドレス、押すものの画面上の名前、選ぶ期限と権限、鍵が出る場所まで、順番に書いてください。自分たちで決める鍵なら、作り方を書きます")
        if (x["kind"], x["name"]) in seen:
            pb.error(w, "同じ依頼が2回あります")
        seen.add((x["kind"], x["name"]))
        if x["kind"] in OTHER and not d.get("steps"):
            pb.error(w, "steps に、本人が行う操作を、開く場所、押すものの画面上の名前、終わったときの画面まで書いてください")
        if x["kind"] == "サイト":
            if not re.fullmatch(rf"(\*\.)?{SITE}", x["name"]):
                pb.error(w, "https:// や / を付けず、www.example.com の形で1つずつ書いてください")
            elif x["name"].startswith("*.") and "why_wide" not in x:
                pb.error(w, "範囲が広い指定です。1つずつ書けない理由を why_wide に書いてください")
        if not FREE.fullmatch(x["cost"].strip()):
            pb.note(w, "費用がかかります。単価、数量、合計の計算を cost に書いてください。本人が金額を答えるまで使いません")


def to_ask(d: dict, target: str) -> dict:
    """依頼を、record.py が出す質問と同じ形にする。"""
    of = lambda kind: [x for x in d["items"] if x["kind"] == kind]  # noqa: E731
    steps, paste = [], []
    for kind, how in HOW.items():
        if of(kind):
            steps += [f"（{x['name']} を手に入れる）{s}" for x in of(kind) for s in x.get("get") or []]
            steps += [t for s in how if (t := s.format(thread=d["thread"])) not in steps]
    for kind, name, text in (("新しいリポジトリ", "Repository name に入れる文", lambda x: x["name"].split("/")[-1]), ("サイト", "Allowed domains に入れる文", lambda x: x["name"]), ("環境変数", "Environment variables に入れる文", lambda x: x["name"] + "=")):
        if of(kind):
            paste.append({"name": name, "text": "\n".join(map(text, of(kind)))})
    for x in of("鍵"):
        head, _, prefix = x.get("header", "Authorization Bearer").partition(" ")
        paste.append({"name": f"{x['name']} を入れるときの、ほかの欄", "text": f"Allowed websites: {x['to']}\nHeader name: {head}\nPrefix: {prefix or '（空にする）'}"})
    steps += d.get("steps", [])
    later = "許可を受けた後、新しいスレッドで続きを始めます。" if any(x["kind"] in LATER for x in d["items"]) else "許可を受けた後、書いた作業を続けます。"
    return {"about": "権限", "target": target, "decide": f"「{d['work']}」のために、AIに次の{len(d['items'])}つを使わせてよいか", "background": d["why_now"],
            "basis": "今は、この権限がないため使っていません。許可された範囲だけを、書いた時期まで使います。" + "".join(f"「{x['name']}」を広く指定するのは、{x['why_wide']}ためです。" for x in d["items"] if "why_wide" in x),
            "table": {"head": ["種類", "名前", "使い道", "読むだけか", "費用", "外す時期"], "rows": [[x["kind"], x["name"], x["use"], x["mode"], x["cost"], x["until"]] for x in d["items"]]},
            "choices": [{"name": "全て許可する", "result": later, "cost": "、".join(dict.fromkeys(x["cost"] for x in d["items"])), "undo": "。".join(dict.fromkeys(BACK.get(x["kind"], "同じ画面で、いつでも外せます" if x["kind"] in HOW else "「もう使わないで」と言えば、使うのをやめます") for x in d["items"])), "go": True},
                        {"name": "許可しない", "result": " / ".join(dict.fromkeys(x["if_not"] for x in d["items"])), "cost": "なし", "undo": "後から許可できます", "go": False}],
            "recommend": "全て許可する", "why": "許可しない場合は、上に書いた作業ができないためです。一部だけを許可する場合は、許可するものの名前を書いてください。",
            "steps": steps, **({"paste": paste} if paste else {})}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input")
    ap.add_argument("--template", action="store_true")
    a = ap.parse_args()
    if a.template:
        print(json.dumps(ops.blank(SPEC), ensure_ascii=False, indent=2))
        print(f"\nwhy_now には、何の作業で、なぜ今必要かを、何も知らない本人に向けて書きます。steps は {'・'.join(OTHER)} のときだけ書き、ほかは [] にします（操作の文は自動で入ります）。鍵には、本人が鍵を手に入れる操作を get に書きます")
        return 0
    if not a.input:
        raise ops.OpsError("--input か --template を渡してください")
    d, pb = ops.load(a.input), ops.Problems()
    if ops.check(d, SPEC, "依頼", pb):
        examine(d, pb)
    if pb.errors:
        return pb.finish("")
    f = record.path(d["record"])
    doc = ops.load(f)
    n = sum(q["about"] == "権限" for q in doc.get("ask", [])) + 1
    doc.setdefault("ask", []).append(to_ask(d, f"権限の追加{n}"))
    bad = ops.Problems()
    record.examine_asks({"ask": doc["ask"][-1:]}, d["record"], bad)  # 書きかけの記録でも、本人に送る質問だけは必ず調べる
    if bad.errors:
        raise ops.OpsError("質問に不備があります：" + " / ".join(bad.errors[:3]))
    ops.save(f, doc)
    print(f"記録に質問を加えました（--about 権限 --target 権限の追加{n}）。次の文をCEOに送ってください：\n\n" + record.question(doc["ask"][-1]))
    return pb.finish("依頼できる形です")


if __name__ == "__main__":
    ops.run(main, alone=True)
