"""作業の記録（records/ID.json）を作り、検品、CEO、本人の結果を加え、完了報告を組み立てる。

  order    --in 依頼文.txt --out order.json               CEOの依頼文と、その中の番号付きの「完了の条件」を取り出す
  new      --id ID --group 分類 --title 題名 --by 担当 --order order.json   記録のひな形を作る
  reorder  --id ID --order order.json                       CEOが直した依頼文に差し替える。前の依頼文は残し、検品からやり直す
  review   --id ID --who 検品 --input verdict.json          検品の結果を加える（inspection.py verdict に通ったもの）
  review   --id ID --who CEO --result 承認 --text 内容      CEOの結果（承認・差し戻し・中止）か、担当の「修正」を加える
  answer   --id ID --about 公開 --target 対象 --choice 選択肢の名前 --text 原文   本人の答えを、原文のまま加える
           --choice には、選んだ選択肢の名前か、「条件付き」「どれも選ばない」を書く
  feedback --id ID --text 原文                              本人の指摘を、原文のまま加える
  status   --id ID --to 決定                                ステータスを変える（条件がそろわなければ変えない）
  report   --id ID [--pr URL]                               CEOに送る報告を作る
  check    [--id ID]                                        記録を調べる（idがなければ全て）

検品とCEOの結果は、先に全てcommitしてから加える。事業のリポジトリも変えたら --repo 場所 を付ける。
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

STATUS = ["作業中", "答え待ち", "決定", "中止"]
OPTION = {"n": "text", "d": "text", "good": "text", "bad": "text", "pick": "bool"}
ASK = {"decide": "text", "about": ("one", ops.ABOUT), "target": "text", "background": "text", "basis": "text",
       "choices": ("list", {"name": "text", "result": "text", "cost": "text", "undo": "text", "go": "bool"}, 2), "recommend": "text", "why": "text", "steps": ("texts", 0),
       "table?": {"head": ("texts", 2), "rows": "any"}, "paste?": ("list", {"name": "text", "text": "text"}, 0)}
ORDER = {"text": "text", "conditions": ("texts", 1)}
STEP = {"who": ("one", ["検品", "CEO", "担当", "本人"]), "res": ("one", ["承認", "差し戻し", "許可待ち", "修正", "中止", "答え", "指摘"]), "t": "text", "date?": "date",
        "commits?": "any", "about?": ("one", ops.ABOUT), "target?": "text", "choice?": "text", "go?": "bool", "print?": "text", "prints?": "any", "shown?": "any", "asked?": "text",
        "conditions?": ("list", {"text": "text", "met": "text", "where": "text"}, 1), "opened?": ("list", {"what": "text", "compared": "text", "match": "text"}, 1),
        "findings?": ("list", {"level": "text", "where": "text", "problem": "text", "evidence": "text", "needed": "text"}, 0), "blocked?": ("list", {"what": "text", "need": "text"}, 0)}
MAY = {"検品": {"承認", "差し戻し", "許可待ち"}, "CEO": {"承認", "差し戻し", "中止"}, "担当": {"修正"}, "本人": {"答え", "指摘"}}
BASE = {"id": "text", "group": "text", "title": "text", "status": ("one", STATUS), "date": "date", "by": "text", "sum": "text", "result": "text", "next": "text"}
SPEC = BASE | {
    "order?": ORDER, "orders_before?": ("list", ORDER, 0), "premise": ("texts", 1), "problem": ("texts", 1), "options": ("list", OPTION, 0), "no_options?": "text", "why": "any", "basis": ("list", {"k": "text", "t": "text", "l?": {"t": "text", "u": "url"}}, 1),
    "review": {"steps?": "any", "note?": "text", "byOwner?": "bool"}, "risk": ("texts", 0), "ask?": ("list", ASK, 0), "files?": ("list", {"t": "text", "u": "url"}, 0),
    "table?": "any", "flow?": ("texts", 1), "sample?": "bool", "images?": ("list", {"t": "text", "f": "text"}, 0), "doc?": "text",
    "report?": {"used": ("texts", 1), "want": ("texts", 1), "release": ("texts", 1), "human": ("texts", 1), "cost": ("texts", 1)},
}
KEYS = {k.rstrip("?") for x in (OPTION, ASK, {"head": 0, "rows": 0, "text": 0, "k": 0, "t": 0, "l": 0, "u": 0, "f": 0, "used": 0, "want": 0, "release": 0, "human": 0, "name": 0, "result": 0, "cost": 0, "undo": 0, "go": 0}) for k in x}
SHORT = {**BASE, "order?": ORDER, "review": SPEC["review"]}  # 中止した作業は、止めた理由（result）と、分かったこと（sum）だけでよい


# 本人は作業を見ていないため、質問の中にあると意味が通らない言葉
INSIDE = re.compile(r"[A-Za-z0-9_/-]+\.(?:json|py|md|csv|html|txt)(?![A-Za-z])|(?<![A-Za-z])[a-z]+_[a-z_]+|(?<![A-Za-z])(?:commit|merge|push|preflight|verdict|owner|target|goals?|scope)(?![A-Za-z])", re.I)
BEFORE = re.compile(r"先ほど|さっき|前回の?案|上記|前述|例の件|[A-HＡ-Ｈ]案|案[A-HＡ-Ｈ](?![一-龠ぁ-んァ-ヶ])")


def conditions(text: str) -> list[str]:
    """依頼文の「完了の条件」の下にある、番号付きの行を取り出す。担当が条件を写すと、抜けたことに気づけないため。

    番号のない行は前の条件の続きとし、空の行の後に番号のない行が来たら終わる。番号が続いていなければ、黙って減らさずに止まる。
    """
    out, on, gap = [], False, False
    for x in text.splitlines():
        if not on:
            on = re.fullmatch(r"[\s#*【\[（(]*完了の条件[】\]）)*\s:：]*", x) is not None
            continue
        m = re.match(r"\s*(\d+)[.．)）]\s*(.*)|\s*([①-⑳])\s*(.*)", x)
        if m:
            no, body = (int(m.group(1)), m.group(2)) if m.group(1) else (ord(m.group(3)) - ord("①") + 1, m.group(4))
            if no != len(out) + 1:
                raise ops.OpsError(f"完了の条件の番号が続いていません（{len(out) + 1}番目が {no}）。1. 2. 3. と続けて書いた依頼文を、CEOに送り直してもらってください")
            out.append(body.strip())
        elif not x.strip():
            gap = bool(out)
        elif gap or not out or re.match(r"\s*(#|【|\*\*)", x):
            break
        else:
            out[-1] = f"{out[-1]} {x.strip()}".strip()
        gap = gap and not m
    if empty := [i for i, x in enumerate(out, 1) if not x]:
        raise ops.OpsError(f"完了の条件の{empty[0]}番目に中身がありません")
    return out


STOPPED = ["残す成果物に誤りがなく、終わっていない所が書かれている"]


def wanted(d: dict) -> list[str]:
    """検品が確かめる条件。中止した作業は、条件を満たさないから止めたので、残す成果物が正しいかだけを見る。"""
    return STOPPED if ops.approval(d)["stopped"] else d["order"]["conditions"]


def path(i: str) -> Path:
    return ops.ROOT / "records" / f"{ops.slug(i)}.json"


def pairs(v, least: int) -> bool:
    return isinstance(v, list) and len(v) >= least and all(isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y.strip() for y in x) for x in v)


def tidy(d: dict) -> dict:
    """途中で止めた記録から、まだ書いていない項目を外す。書いてある項目の形が違えば、ページを作れない。"""
    extra = {x.rstrip("?") for x in SPEC} - {x.rstrip("?") for x in SHORT}
    return {k: v for k, v in d.items() if d.get("status") != "中止" or k not in extra or "".join(t for t in ops.texts(v) if t not in KEYS).strip()}


def examine_asks(d: dict, name: str, pb: ops.Problems) -> None:
    """本人への質問だけを調べる。書きかけの記録からも本人に送るため、記録の全体とは別に使う。"""
    asks = d.get("ask", [])
    if len({(a["about"], a["target"]) for a in asks}) != len(asks):
        pb.error(name, "about と target が同じ質問が2つあります")
    for a in asks:
        w, names = f"{name} の質問「{a['decide'][:20]}」", [c["name"] for c in a["choices"]]
        if len(names) > 6:
            pb.error(w, "選択肢は6つまでにしてください。スマートフォンで比べられる数にするためです")
        if a["recommend"] not in names:
            pb.error(w, "recommend は、選択肢の名前と同じにしてください")
        if len(set(names)) != len(names) or {ops.NO, ops.PART} & set(names):
            pb.error(w, f"選択肢の名前は、重ならないものにし、「{ops.NO}」「{ops.PART}」を使わないでください")
        if not any(c["go"] for c in a["choices"]):
            pb.error(w, "選ぶと実行してよくなる選択肢（go が true）が1つもありません")
        t = a.get("table") or {"head": [], "rows": []}
        if not (isinstance(t["rows"], list) and all(isinstance(r, list) and len(r) == len(t["head"]) and all(isinstance(c, str) and c.strip() for c in r) for r in t["rows"])):
            pb.error(w, "表（table）の rows は、head と同じ数の、空でない文の並びにしてください")
            continue
        shown = [c for r in t["rows"] for h, c in zip(t["head"], r) if h != "名前"]  # 鍵やサイトの名前は、替えられないため調べない
        said = re.sub(r"https?://\S+", "", " ".join([a["decide"], a["background"], a["basis"], a["why"], *shown, *(f"{c['name']} {c['result']} {c['cost']} {c['undo']}" for c in a["choices"])]))
        if m := INSIDE.search(said):
            pb.error(w, f"本人が知らない言葉です：「{m.group(0)}」。何のことかが分かる言葉に替えてください")
        if m := BEFORE.search(said):
            pb.error(w, f"前の文を見ないと分からない言い方です：「{m.group(0)}」。中身を書いてください")


def examine(d: dict, name: str, pb: ops.Problems) -> bool:
    before = len(pb.errors)
    if not isinstance(d, dict):
        pb.error(name, "項目の集まり（{}）で書いてください")
        return False
    stopped = d.get("status") == "中止"
    d = tidy(d)
    ops.check(d, {(k if k in SHORT or k.endswith("?") else k + "?"): v for k, v in SPEC.items()} if stopped else SPEC, name, pb)
    if d.get("id") != name:
        pb.error(name, "id は、ファイルの名前と同じにしてください")
    if name in ("list", "q"):
        pb.error(name, "この名前は、ページの中で使っています。別のidにしてください")
    if (not stopped or "why" in d) and not pairs(d.get("why"), 1 if stopped else 2):
        pb.error(name, "why には [問い, 答え] を2つ以上書いてください")
    t = d.get("table")
    if t is not None and not (isinstance(t, dict) and isinstance(t.get("head"), list) and isinstance(t.get("rows"), list) and all(isinstance(r, list) and len(r) == len(t["head"]) for r in t["rows"])):
        pb.error(name, "table の列の数がそろっていません")
    opts = d.get("options") or []
    if not stopped and isinstance(opts, list):
        if len(opts) == 1 or (not opts and not d.get("no_options")):
            pb.error(name, "比べた案を2つ以上書くか、比べていないなら options を [] にして、no_options に比べなかった理由を書いてください")
        if opts and sum(o.get("pick") is True for o in opts if isinstance(o, dict)) != 1:
            pb.error(name, "選んだ案（pick が true）は1つにしてください")
    review = d.get("review") if isinstance(d.get("review"), dict) else {}
    steps = review.get("steps") or []
    for i, s in enumerate(steps, 1):
        if ops.check(s, STEP, f"{name} の結果{i}", pb) and s["res"] not in MAY[s["who"]]:
            pb.error(name, f"{s['who']}が「{s['res']}」を出すことはできません")
    if len(pb.errors) > before:
        return False
    for x in d.get("images", []):
        f = ops.ROOT / "records" / "images" / x["f"]
        limit = 3_000_000 if f.suffix == ".mp4" else 400_000
        if "/" in x["f"] or f.suffix not in (".png", ".jpg", ".webp", ".mp4") or not f.is_file() or f.stat().st_size > limit:
            pb.error(name, f"records/images/ に、画像は400KB以下の png・jpg・webp、動画は3MB以下の mp4 で置き、f にファイルの名前だけを書いてください：{x['f']}")
    if "doc" in d and not (re.fullmatch(r"business/[\w./-]+\.md", d["doc"]) and ".." not in d["doc"] and (ops.ROOT / d["doc"]).is_file()):
        pb.error(name, "doc には、本人に読んでもらう資料（business/ の中の .md）の場所を書いてください")
    examine_asks(d, name, pb)
    st, ok = d["status"], ops.approval(d)
    if d.get("sample") or review.get("byOwner"):
        if review.get("byOwner") and not review.get("note"):
            pb.error(name, "byOwner は、本人と直接進めた作業だけに使います。note に、どう確かめたかを書いてください")
    else:
        if "order" not in d:
            pb.error(name, "依頼文（order）がありません。CEOの依頼文を原文のまま残してください")
        elif not (want := conditions(d["order"]["text"])) or want != d["order"]["conditions"]:
            pb.error(name, "依頼文の「完了の条件」の番号付きの行と、order.conditions が違います。order で取り出したものを変えないでください")
        for s in steps:
            if s["who"] == "検品" and s["res"] == "承認" and not (s.get("opened") and s.get("commits") and s.get("conditions")):
                pb.error(name, "検品の承認に、開いた資料、条件ごとの結果、commitがありません。結果は review で加え、手で書かないでください")
        if st in ("決定", "答え待ち") and ok["stopped"]:
            pb.error(name, f"CEOが中止した作業は、「{st}」にできません。やり直すなら、新しいidの記録で始めてください")
        elif st in ("決定", "答え待ち") and not (ok["checked"] and ok["ceo"]):
            pb.error(name, f"「{st}」にするには、最後の差し戻しか修正より後に、検品、CEOの順で承認が必要です")
        if st == "決定" and ok["open"]:
            pb.error(name, f"本人の答えがない質問があります：{'、'.join(q['decide'][:30] for q in ok['open'])}")
        if st == "答え待ち" and not ok["open"]:
            pb.error(name, "「答え待ち」なのに、答えのない質問（ask）がありません")
        if st == "中止" and not ok["stopped"]:
            pb.error(name, "「中止」にするには、CEOの最後の結果が「中止」である必要があります")
    hidden = {"commits", "print", "prints", "asked", "shown"}
    parts = ops.texts({**d, "review": {**review, "steps": [{k: v for k, v in s.items() if k not in hidden} for s in steps]}})
    for n in sorted({n for t in parts for n in ops.find_secrets(t)}):
        pb.error(name, f"{n}が書かれています。すぐに消し、使える鍵なら無効にするよう本人へ伝えてください")
    if any(map(ops.guess_secrets, parts)):
        pb.note(name, f"{ops.GUESSED}があります。本物なら、すぐに消し、無効にするよう本人へ伝えてください")
    for n in sorted({n for t in parts for n, _ in ops.find_personal(t)}):
        pb.note(name, f"{n}らしい文があります。実在の個人のものなら消してください")
    return len(pb.errors) == before


def every(pb: ops.Problems) -> list[dict]:
    out = []
    for f in sorted((ops.ROOT / "records").glob("*.json")):
        if f.name == "page.json":
            continue
        try:
            if examine(d := ops.load(f), f.stem, pb):
                out.append(tidy(d))
        except (AttributeError, KeyError, TypeError, ValueError) as e:
            pb.error(f.stem, f"記録の形が想定と違います（{type(e).__name__}：{e}）。見本の記録（records/sample-review.json）と比べてください")
    return out


def question(a: dict, link: str = "") -> str:
    """そのまま本人に送れる質問の文。"""
    out = [a["background"], "", f"**決めてほしいこと：{a['decide']}**", ""]
    if a.get("table"):
        out += [ops.table(a["table"]["head"], a["table"]["rows"]), ""]
    out += [f"分かっていること：{a['basis']}", ""]
    for mark, c in zip("ABCDEFGH", a["choices"]):
        out += [f"- **{mark}：{c['name']}**", f"  - どうなるか：{c['result']}", f"  - 費用：{c['cost']}", f"  - 後で戻せるか：{c['undo']}"]
    mark = "ABCDEFGH"[[c["name"] for c in a["choices"]].index(a["recommend"])]
    out += ["", f"勧めるのは{mark}（{a['recommend']}）です。{a['why']}"]
    if a["steps"]:
        out += ["", "あなたにしてもらう操作：", *(f"{i}. {s}" for i, s in enumerate(a["steps"], 1))]
    for x in a.get("paste") or []:
        out += ["", f"{x['name']}：", "```text", x["text"], "```"]
    return "\n".join(out + (["", f"くわしい説明：{link}"] if link else []))


def answers(d: dict) -> list[list[str]]:
    """本人の答えを、質問、選んだ選択肢、実行してよいか、原文の順に並べる。違う選択肢として記録した誤りに、気づけるようにするため。"""
    asks = {(q["about"], q["target"]): q["decide"] for q in d.get("ask") or []}
    return [[asks.get((s.get("about"), s.get("target")), s.get("target", "")), s.get("choice", ""), "よい" if s.get("go") else "いけない", s["t"]]
            for s in (d.get("review") or {}).get("steps") or [] if s["who"] == "本人" and s["res"] == "答え"]


def pick_label(d: dict, o: dict) -> str:
    """担当が選んだ案に付ける言葉。本人が選んだものと取り違えないよう、本人に聞いた案なら「勧めた案」にする。"""
    if not o["pick"]:
        return ""
    return "勧めた案" if o["n"] in {c["name"] for q in d.get("ask") or [] for c in q["choices"]} else "選んだ案"


def page_link(rid: str) -> str:
    f = ops.ROOT / "records" / "page.json"
    url = str(ops.load(f).get("url") or "") if f.is_file() else ""  # まだページを作っていないときは、空のまま置いてある
    return f"{url}#{rid}" if url else ""


def report(d: dict, pr: str | None) -> str:
    r, steps = d["report"], ops.approval(d)["steps"]
    checked = next((s for s in reversed(steps) if s["who"] == "検品" and s.get("conditions")), None)
    opts = "\n".join(f"- {f'【{pick_label(d, o)}】' if o['pick'] else ''}{o['n']}：{o['d']}。良い点は、{o['good']}。問題点は、{o['bad']}" for o in d["options"]) or f"- 比べていません。{d['no_options']}"
    return "\n\n".join([
        f"報告：{d['title']}（記録のid：{d['id']}）", f"## 結論\n{d['result']}", f"## したこと\n{d['sum']}",
        "## 完了の条件ごとの結果\n" + (ops.table(["条件", "結果", "確かめた場所"], [[c["text"], c["met"], c["where"]] for c in checked["conditions"]]) if checked else "検品の前です"), "## 比べた案\n" + opts,
        "## 選んだ理由\n" + "\n".join(f"- {q}\n  {a}" for q, a in d["why"]),
        "## 本人の答え\n" + (ops.table(["質問", "選んだ選択肢", "実行してよいか", "原文"], answers(d)) if answers(d) else "まだありません"),
        "## 検品とCEOの結果\n" + ("\n".join(f"- {s['who']}：{s['res']}。{s['t']}" for s in steps) or "- まだ受けていません"),
        "## 検品が開いて比べたもの\n" + (ops.table(["開いたもの", "比べたもの", "結果"], [[o["what"], o["compared"], o["match"]] for o in checked["opened"]]) if checked else "検品の前です"),
        "## 権限\n" + ops.table(["使った", "追加してほしい", "外してよい"], [["、".join(r[k]) for k in ("used", "want", "release")]]),
        "## 人の操作が残ったところと、減らす案\n" + "\n".join(f"- {x}" for x in r["human"]),
        "## 費用（この作業でかかったお金と、成果物を使うとかかるお金）\n" + "\n".join(f"- {x}" for x in r["cost"]),
        "## 残っている問題\n" + ("\n".join(f"- {x}" for x in d["risk"]) or "- なし"),
        "## 本人に送る質問（このまま送れる文）\n" + ("\n\n---\n\n".join(question(a, page_link(d["id"])) for a in ops.approval(d)["open"]) or "なし"), f"## PR\n{pr or 'まだ作っていません'}"])


def keepable(text: str) -> None:
    """本人の言葉を記録に残す前に、残してはいけない値がないかを調べる。"""
    hidden = ops.hide(text)[1]
    if mine := ops.find_owner(text):
        raise ops.OpsError(f"文に、本人の{'、'.join(mine)}の値が入っています。記録には残せません。値の部分だけを {{{{{mine[0]}}}}} のように替えてください")
    if ops.find_secrets(text) or ops.guess_secrets(text) or "パスワード" in hidden:
        raise ops.OpsError("文に鍵かパスワードが入っています。記録には残せません。その部分だけを［鍵］に替え、その鍵を無効にするよう本人へ伝えてください")
    if got := [n for n in hidden if n in ("カード番号", "口座番号", "マイナンバー")]:
        raise ops.OpsError(f"文に{'、'.join(got)}が入っています。記録には残せません。その部分だけを［{got[0]}］に替えてください")
    if any(n in ("住所", "電話番号", "メールアドレス") for n, _ in ops.find_personal(text)):
        raise ops.OpsError("文に住所、電話番号、メールアドレスのどれかが入っています。記録には残せません。値の部分だけを {{住所}} {{電話番号}} {{メールアドレス}} に替え、値は環境変数（ops.py の OWNER_INFO）に入れてもらってください")


def no_keys(text: str, what: str) -> None:
    """保存する前に止める。保存した後では、前の文として記録に残り、検査に通らなくなるため。"""
    if ops.find_secrets(text) or ops.guess_secrets(text):
        raise ops.OpsError(f"{what}に、鍵かパスワードらしい値が入っています。保存していません。その部分を［鍵］に替えた文にしてください（依頼文とCEOの文は、CEOに送り直してもらいます）。本物の鍵なら、無効にするよう本人へ伝えてもらいます")
    if mine := ops.find_owner(text):
        raise ops.OpsError(f"{what}に、本人の{'、'.join(mine)}の値が入っています。保存していません。その部分を {{{{{mine[0]}}}}} のように替えた文にしてください（依頼文とCEOの文は、CEOに送り直してもらいます）")


def sent_question(rid: str, q: dict) -> bool | None:
    """この質問が、本人に送ったときのまま（mainの記録にある質問と同じ）か。mainを調べられない場所では None。"""
    if subprocess.run(["git", "-C", str(ops.ROOT), "rev-parse", "-q", "--verify", "origin/main"], capture_output=True).returncode:
        return None
    r = subprocess.run(["git", "-C", str(ops.ROOT), "show", f"origin/main:records/{rid}.json"], capture_output=True, text=True)
    try:
        return r.returncode == 0 and any(ops.ask_print(x) == ops.ask_print(q) for x in json.loads(r.stdout).get("ask") or [])
    except json.JSONDecodeError:
        return False


def changed_since_sent(rid: str, shown: list[str]) -> list[str]:
    """質問と一緒に見せた画像と資料のうち、送ったとき（mainの中身）から変わったもの。mainを調べられない場所では空。"""
    r = subprocess.run(["git", "-C", str(ops.ROOT), "show", f"origin/main:records/{rid}.json"], capture_output=True, text=True)
    if r.returncode:
        return []
    try:
        m = json.loads(r.stdout)
    except json.JSONDecodeError:
        return []
    was = [f"records/images/{x['f']}" for x in m.get("images") or []] + ([m["doc"]] if m.get("doc") else [])
    same = lambda f: subprocess.run(["git", "-C", str(ops.ROOT), "diff", "--quiet", "origin/main", "--", f], capture_output=True).returncode == 0  # noqa: E731
    return sorted(set(was) ^ set(shown) | {f for f in set(was) & set(shown) if not same(f)})


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True, text=True)
    if r.returncode:
        raise ops.OpsError(f"git {' '.join(args)}：{r.stderr.strip()[:200]}")
    return r.stdout.strip()


def asked_with(rid: str, target: str) -> str | None:
    """本人に質問を送ったとき（この記録が最後にmainに入ったとき）の、対象のファイルの印。まだmainにない記録なら None。"""
    q = subprocess.run(["git", "-C", str(ops.ROOT), "log", "-1", "--format=%H", "origin/main", "--", f"records/{rid}.json"], capture_output=True, text=True)
    at = q.stdout.strip() if q.returncode == 0 else ""
    if not at:
        return None
    r = subprocess.run(["git", "-C", str(ops.ROOT), "rev-parse", "-q", "--verify", f"{at}:{target}"], capture_output=True, text=True)
    return r.stdout.strip()


def going_on(rid: str) -> str:
    """同じidの作業が、リモートのブランチに残っていて、今の場所に取り込まれていなければ、そのブランチの名前。なければ空。

    claude/<id> のほかに、2回目以降のPRと、鍵のために作り直したブランチ（claude/<id>-2 など）も調べる。
    別の作業（id が <id>-2）のブランチと取り違えないよう、番号の付いたブランチは、その中に records/<id>.json があるものだけを数える。
    """
    run = lambda *args: subprocess.run(["git", "-C", str(ops.ROOT), *args], capture_output=True, text=True, timeout=30)  # noqa: E731
    try:
        for row in run("ls-remote", "--heads", "origin", f"claude/{rid}", f"claude/{rid}-*").stdout.splitlines():
            sha, _, ref = row.partition("\t")
            name = ref.removeprefix("refs/heads/")
            if name != f"claude/{rid}" and not re.fullmatch(re.escape(f"claude/{rid}") + r"-\d+", name):
                continue
            if run("merge-base", "--is-ancestor", sha, "HEAD").returncode == 0:
                continue
            if name == f"claude/{rid}" or run("fetch", "-q", "origin", ref).returncode == 0 and run("cat-file", "-e", f"{sha}:records/{rid}.json").returncode == 0:
                return name
    except subprocess.TimeoutExpired:
        pass
    return ""


def commits(repos: list[str]) -> dict:
    """確かめた時点のcommitを残す。承認の後に中身が変わったことを、マージのときに見つけるため。"""
    out = {}
    for repo in [ops.ROOT, *map(Path, repos or [])]:
        dirty = git(repo, "status", "--porcelain").splitlines()
        if dirty:
            raise ops.OpsError(f"commitしていない変更があります（{repo}）。承認の対象が決まらないため、先にcommitしてください：{'、'.join(x[3:] for x in dirty[:5])}")
        name = git(repo, "remote", "get-url", "origin").removesuffix(".git").replace(":", "/").split("/")
        out["/".join(name[-2:]).lower()] = git(repo, "rev-parse", "HEAD")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["order", "new", "reorder", "review", "answer", "feedback", "status", "report", "check"])
    for k in ("id", "group", "title", "by", "order", "who", "result", "text", "input", "about", "target", "choice", "to", "pr", "out"):
        ap.add_argument("--" + k)
    ap.add_argument("--in", dest="source")
    ap.add_argument("--repo", action="append")
    a = ap.parse_args()

    def need(*keys):
        lack = [k for k in keys if not getattr(a, k)]
        if lack:
            raise ops.OpsError("足りない指定：" + "、".join(f"--{k}" for k in lack))

    if a.action == "order":
        need("source", "out")
        text = ops.read(a.source).strip()
        no_keys(text, "依頼文")
        got = conditions(text)
        if not got:
            raise ops.OpsError("依頼文に「完了の条件」と、その下の番号付きの行がありません。CEOに、1. 2. の形で書いた依頼文を送り直してもらってください")
        print(f"作りました：{ops.save(a.out, {'text': text, 'conditions': got}, new=True)}\n完了の条件（{len(got)}個）：\n" + "\n".join(f"{i}. {c}" for i, c in enumerate(got, 1)))
        return 0
    pb = ops.Problems()
    if a.action == "check" and not a.id:
        n = len(every(pb))
        return pb.finish(f"{n}件の記録に問題はありません")
    need("id")
    f = path(a.id)
    if a.action == "new":
        need("group", "title", "by", "order")
        order = ops.load(a.order)
        if not ops.check(order, ORDER, "依頼文", pb):
            return pb.finish("")
        ops.push_guard()
        if there := going_on(a.id):
            raise ops.OpsError(f"この作業の続きが、リモートの {there} にあります。`git fetch origin && git switch {there}` で取り出し、その記録に続けて書いてください。別の作業なら、違うidにしてください")
        d = {"id": a.id, "group": a.group, "title": a.title, "status": "作業中", "date": ops.today().isoformat(), "by": a.by, "order": order, "sum": "", "result": "",
             "premise": [""], "problem": [""], "options": [{"n": "", "d": "", "good": "", "bad": "", "pick": p} for p in (True, False)], "why": [["", ""], ["", ""]],
             "basis": [{"k": "", "t": "", "l": {"t": "", "u": ""}}], "review": {"note": "検品の前です。"}, "risk": [], "ask": [], "next": "",
             "report": {"used": [], "want": [], "release": [], "human": [], "cost": []}}
        print(f"作りました：{ops.save(f, d, new=True)}")
        return 0
    d = ops.load(f)
    if a.action == "reorder":
        need("order")
        order = ops.load(a.order)
        if not ops.check(order, ORDER, "依頼文", pb):
            return pb.finish("")
        if order == d["order"]:
            raise ops.OpsError("今の依頼文と同じです")
        old = d["order"]
        if ops.find_secrets(t := "\n".join(ops.texts(old))) or ops.guess_secrets(t) or ops.find_owner(t):  # 前の依頼文に入っていた値を、記録に残さない
            old = {"text": "（鍵か本人の値が入っていたため、前の依頼文の文は消しました）", "conditions": ["（消しました）"]}
        d |= {"orders_before": [*d.get("orders_before", []), old], "order": order, "status": "作業中"}
        d["review"] = {**{k: v for k, v in d.get("review", {}).items() if k != "note"}, "steps": ops.approval(d)["steps"] + [{"date": ops.today().isoformat(), "who": "担当", "res": "修正", "t": "CEOが直した依頼文に差し替えました"}]}
        print(f"書き込みました：{ops.save(f, d)}\n検品から受け直してください")
        return 0
    if a.action in ("check", "report"):
        examine(d, a.id, pb)
        if a.action == "report" and "report" not in d:
            pb.error(a.id, "report に、権限の使い方（used、want、release）、人の操作が残ったところ（human）、費用（cost）を書いてください。なければ「なし」")
        if a.action == "check" or pb.errors:
            return pb.finish("この記録に問題はありません")
        print(report(d, a.pr))
        return 0
    step = {"date": ops.today().isoformat()}
    if a.action == "review":
        need("who")
        if a.who == "検品":
            need("input")
            sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "inspection" / "scripts"))
            import inspection
            v = ops.load(a.input)
            no_keys("\n".join(ops.texts(v)), "検品の結果")  # 見つけた鍵を、根拠として写してしまうことがある
            inspection.verdict(v, pb)
            if pb.errors:
                return pb.finish("")
            if v["record"] != a.id or [c["text"] for c in v["conditions"]] != wanted(d):
                raise ops.OpsError("検品の結果が、この記録か、依頼文の完了の条件と合いません")
            if v["commits"] != commits(a.repo):
                raise ops.OpsError("検品が確かめたcommitと、今のcommitが違います。検品の後に変えたなら、もう一度検品を受けてください")
            words = [f"完了の条件{len(v['conditions'])}個を確かめ、資料{len(v['opened'])}件を開いて成果物と比べました", *(f"{x['level']}：{x['problem']}" for x in v["findings"]), *(f"許可が必要：{b['need']}" for b in v["blocked"])]
            step |= {"who": "検品", "res": v["result"], "t": "。".join(words), **{k: v[k] for k in ("conditions", "opened", "findings", "blocked")}}
            step["prints"] = {q["target"]: ops.fingerprint(ops.ROOT / q["target"]) for q in d.get("ask", []) if (ops.answer_of(d, q["about"], q["target"]) or {}).get("choice") == ops.PART and (ops.ROOT / q["target"]).is_file()}
        else:
            need("result", "text")
            no_keys(a.text, "結果の文")
            if a.who not in MAY or a.result not in MAY[a.who] or a.who == "本人":
                raise ops.OpsError("CEOは「承認・差し戻し・中止」、担当は「修正」だけを加えられます。本人の言葉は answer か feedback で加えてください")
            step |= {"who": a.who, "res": a.result, "t": a.text}
        if step["res"] == "承認":
            if step["who"] == "CEO" and ops.approval(d)["stopped"]:
                raise ops.OpsError("CEOが中止した作業です。やり直すなら、新しいidの記録で始めてください")
            if step["who"] == "CEO" and not ops.approval(d)["checked"]:
                raise ops.OpsError("最後の差し戻しか修正より後に、検品の承認がありません。先に検品を受けてください")
            examine(d if d["status"] == "中止" else {**d, "status": "作業中"}, a.id, pb)
            if pb.errors:
                return pb.finish("")
            step["commits"] = commits(a.repo)
    elif a.action == "answer":
        need("about", "target", "choice", "text")
        q = next((q for q in d.get("ask", []) if q["about"] == a.about and q["target"] == a.target), None)
        if not q:
            raise ops.OpsError("この about と target の質問（ask）が、記録にありません。聞いていないことの答えは残せません")
        go = {c["name"]: c["go"] for c in q["choices"]} | {ops.NO: False, ops.PART: True}
        if a.choice not in go:
            raise ops.OpsError(f"--choice は {'・'.join(go)} のどれかにしてください。どれとも決められない答えなら、本人にもう一度聞いてください")
        keepable(a.text)
        if a.about != "権限" and sent_question(a.id, q) is False:
            raise ops.OpsError("この質問は、今の中身ではまだ本人に送られていません（mainの記録にありません）。質問を送るのは、PRをマージしてページを更新した後です。送った後に質問の中身を変えたなら、元に戻すか、今の中身で聞き直してください")
        step |= {"who": "本人", "res": "答え", "t": a.text, "about": a.about, "target": a.target, "choice": a.choice, "go": go[a.choice], "asked": ops.ask_print(q)}
        shown = [f"records/images/{x['f']}" for x in d.get("images", [])] + ([d["doc"]] if d.get("doc") else [])
        if go[a.choice] and a.about != "権限" and (moved := changed_since_sent(a.id, shown)):
            raise ops.OpsError(f"質問と一緒に本人に見せた画像か資料が、送ったとき（mainの中身）と違います：{'、'.join(moved)}。本人は、送ったときのものを見て答えています。元に戻してから、答えを加えてください")
        step["shown"] = {f: ops.fingerprint(ops.ROOT / f) for f in shown if (ops.ROOT / f).is_file()}  # 答えの後に、見せた画像や資料を替えたことを見つける
        d["status"] = "作業中"  # 答えに合わせて結論を書き直し、CEOの承認を受けてから「決定」にする
        if a.choice == ops.PART:
            print("条件付きの答えです。成果物を答えのとおりに直し、検品を受け直してください。検品では、答えの原文と成果物を照らします")
        if (ops.ROOT / a.target).is_file():
            sent = asked_with(a.id, a.target)
            if go[a.choice] and sent is not None and git(ops.ROOT, "hash-object", a.target) != sent:
                raise ops.OpsError(f"本人に質問を送った後に、{a.target} の中身が変わっています。本人は前の中身を見て答えています。質問を送ったときの中身に戻すか、今の中身で聞き直してください")
            step["print"] = ops.fingerprint(ops.ROOT / a.target)
    elif a.action == "feedback":
        need("text")
        keepable(a.text)
        step |= {"who": "本人", "res": "指摘", "t": a.text}
        d["status"] = "作業中"  # 前の承認は無効になる。直して、検品から受け直す
    if step.get("res") in ("差し戻し", "中止", "許可待ち"):
        d["status"] = "作業中"  # 「決定」の後に戻されたら、実行してよい状態を取り消す
    if a.action != "status":
        d["review"] = {**{k: v for k, v in d.get("review", {}).items() if k != "note" or d["review"].get("byOwner")}, "steps": ops.approval(d)["steps"] + [step]}
        ops.save(f, d)
        print(f"書き込みました：{f}")
        return 0
    need("to")
    if a.to not in STATUS:
        raise ops.OpsError(f"--to は {'・'.join(STATUS)} のどれかです")
    examine({**d, "status": a.to}, a.id, pb)
    if pb.errors:
        return pb.finish("")
    d["status"] = a.to
    ops.save(f, d)
    print(f"書き込みました：{f}")
    return 0


if __name__ == "__main__":
    ops.run(main, alone=True)
