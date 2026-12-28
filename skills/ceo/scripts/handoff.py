"""CEOがスレッドに渡す依頼文のひな形を作り、渡す前に、足りない項目を調べる。

  new   --id 記録のid --title 作業名     依頼文のひな形を出す
  check --in 依頼文.txt                  項目、記録のid、完了の条件、スキルの名前、鍵と本人の値を調べる

担当のスクリプト（record.py order）は、依頼文の「完了の条件」の番号付きの行を読み取る。形が違うと、担当が始める前に聞き返すことになる。
"""

import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

# 依頼文を調べるだけで、記録は読み書きしない。記録のリポジトリがない場所（Projectsの会話）でも動くようにする
os.environ.setdefault("AI_COMPANY_KIT_ROOT", tempfile.gettempdir())
sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "lib"), str(Path(__file__).resolve().parents[2] / "work-record" / "scripts")]
import ops  # noqa: E402
import record  # noqa: E402

# 項目の名前と、ひな形に入れる説明。「完了の条件」だけは、見出しと番号付きの行で書く
ITEMS = [
    ("作業名", "<何をするか>"), ("記録のid", "<英小文字、数字、ハイフン>"), ("目的", "<何のために行い、終わると何が決まるか>"),
    ("使うスキル", "<スキルの名前を「、」で並べる>"), ("読むファイル", "<場所。なければ「なし」>"), ("本人の指示（原文）", "<この作業に関わるものを、原文のまま。なければ「なし」>"),
    ("続きの作業", "<新しい作業なら「いいえ」。続きなら、続きだということと、止まった後に受けた本人の答えを原文のまま>"), ("使ってよい権限", "<許可されているもの。なければ「なし」>"), ("しないこと", "<範囲の外のこと>"),
]
SKILLS = Path(__file__).resolve().parents[2]


def template(rid: str, title: str) -> str:
    fill = {"作業名": title, "記録のid": rid}
    top = [f"{k}：{fill.get(k, v)}" for k, v in ITEMS[:3]]
    return "\n".join([*top, "", "完了の条件", "1. <満たしたかを確かめられる文>", "2. <条件は、1つずつ番号を付ける>", "", *(f"{k}：{v}" for k, v in ITEMS[3:])])


def examine(text: str, pb: ops.Problems) -> None:
    got = {}
    for k, _ in ITEMS:
        m = re.search(rf"(?m)^{re.escape(k)}[：:][ \t]*(.*(?:\n(?![^\n：:]{{1,12}}[：:]|\s*$|完了の条件).*)*)", text)
        got[k] = m.group(1).strip() if m else None
        if got[k] is None:
            pb.error(k, f"「{k}：」の行がありません")
        elif not got[k] or re.search(r"<[^<>\n]+>", got[k]):
            pb.error(k, "中身がないか、ひな形の文が残っています")
    rid = got.get("記録のid") or ""
    if rid and not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", rid):
        pb.error("記録のid", f"英小文字、数字、ハイフンで書いてください：{rid}")
    elif rid in ("list", "q"):
        pb.error("記録のid", "この名前は、説明資料のページの中で使っています。別のidにしてください")
    try:
        cs = record.conditions(text)
    except ops.OpsError as e:
        pb.error("完了の条件", str(e))
    else:
        if not cs:
            pb.error("完了の条件", "「完了の条件」という見出しだけの行と、その下の 1. 2. の形の行がありません")
        elif any(re.search(r"<[^<>\n]+>", c) for c in cs):
            pb.error("完了の条件", "ひな形の文が残っています")
        else:
            pb.listed("完了の条件", "担当と検品が、満たしたかを確かめられる文になっているかを、1つずつ見てください", cs)
    have = {p.name for p in SKILLS.iterdir() if (p / "SKILL.md").is_file()}
    named = [x for x in re.split(r"[、,\s]+", re.sub(r"（[^）]*）", "", got.get("使うスキル") or "")) if x]
    if named and "<" not in (got.get("使うスキル") or "") and not have & set(named):
        pb.error("使うスキル", f"このプラグインのスキルの名前が1つもありません。次から選んでください：{'、'.join(sorted(have - {'ceo'}))}")
    for x in named:
        if x not in have and re.fullmatch(r"[a-z0-9-]+", x):
            pb.note("使うスキル", f"「{x}」は、このプラグインにないスキルです。環境に入っていなければ、担当は使えません")
    if ops.find_secrets(text) or ops.guess_secrets(text):
        pb.error("依頼文", "鍵かパスワードらしい値が入っています。担当は、この依頼文を保存できません。その部分を［鍵］に替えてください")
    if mine := ops.find_owner(text):
        pb.error("依頼文", f"本人の{'、'.join(mine)}の値が入っています。値の部分を {{{{{mine[0]}}}}} のように替えてください")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "check"])
    ap.add_argument("--id")
    ap.add_argument("--title")
    ap.add_argument("--in", dest="source")
    a = ap.parse_args()
    if a.action == "new":
        if not a.id or not a.title:
            raise ops.OpsError("--id に記録のid、--title に作業名を渡してください")
        print(template(ops.slug(a.id, "--id"), a.title))
        return 0
    if not a.source:
        raise ops.OpsError("--in に、依頼文を保存したファイルを渡してください")
    pb = ops.Problems()
    examine(ops.read(a.source), pb)
    return pb.finish("依頼文の項目はそろっています。会話の経緯を知らない担当が、この文だけで始められるかは、読んで確かめてください")


if __name__ == "__main__":
    ops.run(main)
