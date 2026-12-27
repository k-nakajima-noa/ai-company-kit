"""作業の記録から、本人が読む説明資料のページ（dist/index.html と、画像と動画の dist/images/）を組み立てる。

  build [--offline]    全ての記録を調べてから組み立てる。記録が最新のmainと違えば止まる（--offline は確かめない）
"""

import argparse
import html
import re
import shutil
import sys
import urllib.parse
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "lib"), str(Path(__file__).resolve().parent)]
import ops  # noqa: E402
import record  # noqa: E402

ASSETS = Path(__file__).resolve().parents[1] / "assets"
TAG = {"決定": "done", "答え待ち": "open", "中止": "stop", "作業中": "plain", "見本": "sample"}
WHO = {"検品": "検品（別のAIが元の資料と照らした結果）", "CEO": "CEO役のAI", "担当": "担当のAI", "本人": "あなた"}


def e(v) -> str:
    return html.escape(str(v), quote=True)


def linked(v) -> str:
    """文の中のアドレスを、押せるようにする。"""
    parts = re.split(r"(https://[^\s\"'<>()（）「」『』、。，．]+)", str(v))
    return "".join(f'<a href="{e(x)}">{e(x)}</a>' if i % 2 else e(x) for i, x in enumerate(parts))


def items(xs: list[str]) -> str:
    return "<ul>" + "".join(f"<li>{e(x)}</li>" for x in xs) + "</ul>" if xs else "<p>ありません。</p>"


def tag(s: str) -> str:
    return f'<span class="tag {TAG[s]}">{e(s)}</span>'


def day(d: dict) -> str:
    y, m, x = d["date"].split("-")
    return f"{y}年{int(m)}月{int(x)}日"


def markdown(text: str) -> str:
    """business/ の資料を、ページの中で読める形にする。スクリプトが作る報告書の書き方（見出し、表、箇条書き、文）だけを扱う。"""
    out, block = [], []

    def words(v):
        v = re.sub(r"\[([^\]]+)\]\((https://[^)\s]+)\)", r"\1（\2）", v)
        return re.sub(r"`([^`]+)`", r"\1", re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", linked(v)))

    def flush():
        if block and block[0].startswith("|"):
            got = [[c.strip() for c in x.strip().strip("|").split("|")] for x in block if not re.fullmatch(r"[|\s:-]+", x)]
            out.append(f'<table class="stack"><thead><tr>{"".join(f"<th>{words(c)}</th>" for c in got[0])}</tr></thead><tbody>'
                       + "".join("<tr>" + "".join(f'<td data-l="{e(h)}">{words(c)}</td>' for h, c in zip(got[0], x)) + "</tr>" for x in got[1:]) + "</tbody></table>")
        elif block and re.match(r"(?:[-*]|\d+\.) ", block[0]):
            kind = "ol" if block[0][0].isdigit() else "ul"
            out.append(f"<{kind}>" + "".join(f"<li>{words(re.sub(r'^(?:[-*]|[0-9]+[.]) ', '', x))}</li>" for x in block) + f"</{kind}>")
        elif block:
            out.append(f'<p>{"<br>".join(map(words, block))}</p>')
        block.clear()

    def kind_of(x):
        return "|" if x.startswith("|") else "li" if re.match(r"(?:[-*]|\d+\.) ", x) else "p"

    for x in re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines():
        head = re.match(r"(#{1,6}) (.+)", x)
        if head or not x.strip() or (block and kind_of(x.strip()) != kind_of(block[0])):
            flush()
        if head:
            level = min(len(head.group(1)) + 1, 4)
            out.append(f"<h{level}>{words(head.group(2))}</h{level}>")
        elif x.strip():
            block.append(x.strip())
    flush()
    return "".join(out)


def grid(head: list[str], rows: list[list[str]]) -> str:
    return (f'<table class="stack"><thead><tr>{"".join(f"<th>{e(h)}</th>" for h in head)}</tr></thead><tbody>'
            + "".join("<tr>" + "".join(f'<td data-l="{e(h)}">{e(c)}</td>' for h, c in zip(head, r)) + "</tr>" for r in rows) + "</tbody></table>")


def section(title: str, body: str) -> str:
    return f"<section><h2>{title}</h2>{body}</section>" if body else ""


def question(a: dict, answer: dict | None) -> str:
    cs = "".join(f'<div class="opt{" pick" if c["name"] == a["recommend"] else ""}"><h3>{m}：{e(c["name"])}{"<b>勧める案</b>" if c["name"] == a["recommend"] else ""}</h3><p>{e(c["result"])}</p>'
                 f'<dl><dt>費用</dt><dd>{e(c["cost"])}</dd><dt>後で戻せるか</dt><dd>{e(c["undo"])}</dd></dl></div>' for m, c in zip("ABCDEFGH", a["choices"]))
    steps = f'<h3>あなたにしてもらう操作</h3><ol>{"".join(f"<li>{linked(s)}</li>" for s in a["steps"])}</ol>' if a["steps"] else ""
    t = a.get("table")
    table = grid(t["head"], t["rows"]) if t else ""
    paste = "".join(f'<h3>{e(x["name"])}</h3><pre class="paste">{e(x["text"])}</pre>' for x in a.get("paste") or [])
    done = f'<p class="ans"><b>あなたの答え：{e(answer["choice"])}</b>{e(answer["t"])}</p>' if answer else ""
    return f'<div class="ask"><h3>{e(a["decide"])}</h3>{done}<p>{e(a["background"])}</p>{table}<p>分かっていること：{e(a["basis"])}</p><div class="opts">{cs}</div><p>勧める理由：{e(a["why"])}</p>{steps}{paste}</div>'


def links(xs: list[dict]) -> str:
    return "<ul>" + "".join(f'<li><a href="{e(x["u"])}">{e(x["t"])}</a></li>' for x in xs) + "</ul>" if xs else ""


def picture(name: str) -> str:
    """画像と動画の場所。ページの隣の images/ に置いたファイルを読む。ページの中に埋め込むと、動画が数本でページの大きさの上限（16MiB）を超えるため。外のサイトの画像は、ページの設定で表示されない。"""
    return "images/" + urllib.parse.quote(name)


def media(x: dict) -> str:
    if x["f"].endswith(".mp4"):
        return f'<video controls playsinline preload="metadata" src="{picture(x["f"])}"></video>'
    return f'<img alt="{e(x["t"])}" src="{picture(x["f"])}">'


def step(s: dict) -> str:
    """検品、CEO、担当、本人の結果を1つ出す。検品は、何を開いて比べ、何を指摘したかまで出す。"""
    mark = "ok" if s["res"] == "承認" else "ng" if s["res"] in ("差し戻し", "中止", "指摘") else ""
    more = "".join(f'<li>{e(o["what"])}を、{e(o["compared"])}と比べて{e(o["match"])}</li>' for o in s.get("opened") or [])
    found = "".join(f'<li><b>{e(f["level"])}</b>{e(f["problem"])}<br>根拠：{linked(f["evidence"])}<br>直ったと言える条件：{e(f["needed"])}</li>' for f in s.get("findings") or [])
    return (f'<li class="{mark}"><b>{WHO[s["who"]]}：{e(s["res"])}</b><span>{e(s["t"])}</span>'
            + (f"<details><summary>指摘と、その根拠</summary><ul>{found}</ul></details>" if found else "")
            + (f"<details><summary>開いて比べたもの</summary><ul>{more}</ul></details>" if more else "") + "</li>")


def article(d: dict) -> str:
    ok, rv, sample = ops.approval(d), d["review"], d.get("sample")
    waiting = d["status"] == "答え待ち"
    told = [(a, ops.answer_of(d, a["about"], a["target"])) for a in d.get("ask", [])]
    asks = "".join(f'<section class="band wait"><h2>{t}</h2>{"".join(question(a, x) for a, x in told if bool(x) == done)}</section>'
                   for t, done in [("あなたに決めてほしいこと" if waiting else "あなたに聞く予定のこと（確認が終わるまで、答えは要りません）", False), ("あなたに決めてもらったこと", True)]
                   if any(bool(x) == done for _, x in told) and (done or d["status"] != "中止"))
    checked = next((s for s in reversed(ok["steps"]) if s["who"] == "検品" and s.get("conditions")), None)
    pick = next((record.pick_label(d, o) for o in d.get("options") or [] if o["pick"]), "選んだ案")
    pick = "勧める案" if waiting and pick == "勧めた案" else pick
    opts = "".join(f'<div class="opt{" pick" if o["pick"] else ""}"><h3>{e(o["n"])}{f"<b>{pick}</b>" if o["pick"] else ""}</h3><p>{e(o["d"])}</p><dl><dt>良い点</dt><dd>{e(o["good"])}</dd><dt>問題点</dt><dd>{e(o["bad"])}</dd></dl></div>'
                   for o in d.get("options") or [])
    t = d.get("table")
    table = grid(t["head"], t["rows"]) if t else ""
    flow = f'<ol class="flow">{"".join(f"<li>{e(f)}</li>" for f in d["flow"])}</ol>' if d.get("flow") else ""
    basis = "".join(f'<li><b>{e(b["k"])}</b><span>{e(b["t"])}' + (f'<br><a href="{e(b["l"]["u"])}">{e(b["l"]["t"])}</a>' if b.get("l") else "") + "</span></li>" for b in d.get("basis") or [])
    why = "".join(f"<li><h3>{e(q)}</h3><p>{e(x)}</p></li>" for q, x in d.get("why") or [])
    steps = "".join(map(step, ok["steps"]))
    images = "".join(f'<figure>{media(x)}<figcaption>{e(x["t"])}</figcaption></figure>' for x in d.get("images") or [])
    body = [
        flow + table,
        section("完了の条件と結果", "<ul>" + "".join(f'<li>{e(c["text"])}：{e(c["met"])}</li>' for c in checked["conditions"]) + "</ul>") if checked else "",
        section("前提", items(d["premise"])) if d.get("premise") else "",
        section("問題だったこと", items(d["problem"])) if d.get("problem") else "",
        section("比べた案", f'<div class="opts">{opts}</div>' if opts else f'<p>比べていません。{e(d.get("no_options", ""))}</p>') if d["status"] != "中止" else "",
        section(f"{pick[:-1]}理由と、そう考えた理由", f'<ol class="why">{why}</ol>') if why else "",
        section("根拠", f'<ul class="basis">{basis}</ul>') if basis else "",
        section("できた資料", links(d.get("files") or [])), section("画像と動画", images),
        section("資料の全文", f'<details><summary>開いて読む</summary><div class="doc">{markdown((ops.ROOT / d["doc"]).read_text(encoding="utf-8"))}</div></details>' if d.get("doc") else ""),
        section("確かめた記録", f'<ol class="rev">{steps}</ol>' if steps else f'<p>{e(rv.get("note", ""))}</p>'),
        section("残っている問題と対処", items(d.get("risk") or [])),
        section("次にすること", f'<p>{e(d["next"])}</p><p><a class="back" href="#list">← 作業の一覧へ戻る</a></p>')]
    return (f'<article id="{d["id"]}" class="work"><header class="band top"><a class="back" href="#list">← 作業の一覧</a><h1 tabindex="-1">{e(d["title"])}</h1><p class="lead">{e(d["sum"])}</p>'
            f'<p class="meta">{tag("見本" if sample else d["status"])}<span>{"見本" if sample else day(d)}</span><span>{e(d["by"])}</span></p></header>'
            + ('<p class="band note">見本のページです。内容は実際の作業や調査の結果ではありません。</p>' if sample else "")
            + asks
            + f'<section class="band key"><h2>{"止めた理由" if d["status"] == "中止" else "結論"}</h2><p>{e(d["result"])}</p></section><div class="band body">{"".join(body)}</div></article>')


def build(works: list[dict]) -> str:
    order = {"答え待ち": 0, "作業中": 1, "決定": 2, "中止": 3}
    works = sorted(sorted(works, key=lambda d: d["date"], reverse=True), key=lambda d: (bool(d.get("sample")), order[d["status"]] if d["status"] == "答え待ち" else 1))
    real = [d for d in works if not d.get("sample")]
    wait = [d for d in real if d["status"] == "答え待ち"]
    count = "、".join(f"{s}{n}件" for s in order if (n := sum(d["status"] == s for d in real)))
    groups = (["あなたの答えを待っている作業"] if wait else []) + list(dict.fromkeys(d["group"] for d in works if d not in wait))

    def row(d):
        pick = next((o["n"] for o in d.get("options") or [] if o["pick"]), "")
        said = "、".join(f"「{x[1]}」" for x in record.answers(d))
        small = "記録の書き方の見本" if d.get("sample") else day(d) + (f"　あなたの答え：{e(said)}" if said else f"　選んだ案：{e(pick)}" if pick and d["status"] == "決定" else "")
        text = "、".join(a["decide"] for a in ops.approval(d)["open"]) if d in wait else d["result"]
        s = "見本" if d.get("sample") else d["status"]
        return f'<li data-s="{s}"><a href="#{d["id"]}"><strong>{e(d["title"])}</strong>{tag(s)}<p>{e(text)}</p><small>{small}</small></a></li>'

    rows = "".join(f'<section class="grp"><h2 class="g">{e(g)}</h2><ul class="rows">{"".join(row(d) for d in (wait if i == 0 and wait else [w for w in works if w["group"] == g and w not in wait]))}</ul></section>' for i, g in enumerate(groups))
    used = [s for s in [*order, "見本"] if any(("見本" if d.get("sample") else d["status"]) == s for d in works)]
    buttons = "".join(f'<button data-s="{s}" aria-pressed="false">{s}</button>' for s in used)
    note = "一番上に、答えてほしい作業を並べています。開くと、最初に質問が出ます。" if wait else "あなたの答えを待っている作業はありません。"
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>作業の説明資料</title>'
            '<meta name="claude:search" content="AIが行った作業の一覧と、作業ごとの説明ページです。質問、結論、前提、問題、比べた案、選んだ理由、根拠、確かめた記録を同じ見出しで読めます。白地に黄色の見出し帯の、作業記録のようなページです。">'
            '<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Zen+Kaku+Gothic+New:wght@400;500;700;900&display=swap">'
            f'<style>{(ASSETS / "page.css").read_text(encoding="utf-8")}</style></head><body><main id="list"><header class="band top"><h1 tabindex="-1">作業の説明資料</h1>'
            '<p class="lead">AIが何をして、なぜそう決めたかを、作業ごとに読めます。作業を選ぶと、結論、前提、比べた案、選んだ理由、根拠が開きます。</p></header>'
            f'<div class="band count"><p>{count or "作業はまだありません"}。{note}</p></div><div class="band" style="padding-top:20px"><div class="tools"><input id="q" type="search" placeholder="作業を探す" aria-label="作業を探す">'
            f'<button data-s="" aria-pressed="true">全て</button>{buttons}</div>{rows}<p class="empty" hidden>条件に合う作業はありません。</p></div></main>{"".join(article(d) for d in works)}'
            f'<script>{{{(ASSETS / "page.js").read_text(encoding="utf-8")}}}</script></body></html>')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["build"])
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    if not a.offline:
        record.git(ops.ROOT, "fetch", "-q", "origin")
        if record.git(ops.ROOT, "diff", "--name-only", "origin/main", "--", "records", "business") or record.git(ops.ROOT, "status", "--porcelain", "--", "records", "business"):
            raise ops.OpsError("記録が、最新のmainと違います。ページに載せるのは、マージした記録だけです。`git switch main && git pull` の後に作ってください")
    pb = ops.Problems()
    works = record.every(pb)
    if pb.errors:
        return pb.finish("")
    for n in pb.notes:
        print("確認　" + n)
    print(f"{len(works)}件を書き出しました：{ops.save(ops.ROOT / 'dist' / 'index.html', build(works))}")
    out = ops.ROOT / "dist" / "images"
    shutil.rmtree(out, ignore_errors=True)  # 前に作ったときの、もう使わないファイルを残さない
    names = sorted({x["f"] for d in works for x in d.get("images") or []})
    for n in names:
        out.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ops.ROOT / "records" / "images" / n, out / n)
    if names:
        print(f"画像と動画を{len(names)}件、{out} に置きました。ページと一緒に、images/<名前> の場所で載せてください：{'、'.join(names)}")
    return 0


if __name__ == "__main__":
    ops.run(main)
