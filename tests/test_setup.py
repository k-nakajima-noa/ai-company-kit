"""プラグインとして入れた人が、最初の設定から使えること。書き換えられないプラグインの外で、直せるものを直せること。"""
import json
import os
import shutil
import subprocess
import sys

import ops
import pytest
from conftest import REPO, SKILLS, TEMPLATE, TODAY, git, load

SETUP, HAND, LE, PO, RU, W = "work-record/scripts/setup.py", "ceo/scripts/handoff.py", "legal/scripts/legal.py", "marketing/scripts/posts.py", "rule-fix/scripts/rules.py", "work-record/scripts/record.py"


def run(script, *args, cwd, code=0, **env):
    base = {k: v for k, v in os.environ.items() if k != "AI_COMPANY_KIT_ROOT"} | {"AI_COMPANY_KIT_TODAY": TODAY} | env
    r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True, env=base, cwd=cwd)
    out = r.stdout + r.stderr
    assert "Traceback" not in out and r.returncode == code, out
    return out


# ---- 最初の設定 ----

@pytest.fixture
def fresh(tmp_path):
    """本人が作ったばかりの、README だけのリポジトリ。"""
    root = tmp_path / "mine"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True)
    (root / "README.md").write_text("# mine\n")
    git(root, "add", "-A"), git(root, "commit", "-qm", "a")
    return root


def test_setup_places_the_first_files_once(fresh):
    """最初の設定は、印のファイルがない場所でも動き、ひな形を置く。すでにあるファイルは変えない。2回目は止まる。"""
    assert "見つかりません" in run(W, "check", cwd=fresh, code=2)  # 設定の前は、ほかの命令は止まる
    out = run(SETUP, "init", cwd=fresh)
    made = {p.relative_to(fresh).as_posix() for p in fresh.rglob("*") if p.is_file() and ".git/" not in p.as_posix()}
    want = {p.relative_to(TEMPLATE).as_posix() for p in TEMPLATE.rglob("*") if p.is_file() and p.relative_to(TEMPLATE).parts[0] != "dist" and "__pycache__" not in p.parts}
    assert made == want | {"README.md"} and {".operation-data", "CLAUDE.md", "records/page.json", "knowledge/automation.json"} <= made
    assert (fresh / "README.md").read_text() == "# mine\n" and "README.md" not in out  # ひな形にないファイルには触れない
    assert "問題はありません" in run(W, "check", cwd=fresh)  # 置いた後は、今いるリポジトリを、記録の場所として見つける
    assert "問題はありません" in run(RU, "lint", cwd=fresh)  # 置いた決まりのファイルが、そのまま検査に通る
    assert "済んでいます" in run(SETUP, "init", cwd=fresh, code=2)


def test_setup_keeps_files_that_exist_and_refuses_wrong_places(fresh, tmp_path):
    (fresh / "CLAUDE.md").write_text("前からある決まり\n")
    out = run(SETUP, "init", cwd=fresh)
    assert (fresh / "CLAUDE.md").read_text() == "前からある決まり\n" and "変えなかったファイル" in out and "- CLAUDE.md" in out.split("変えなかったファイル")[1]
    assert "gitのリポジトリの中で" in run(SETUP, "init", cwd=tmp_path, code=2)
    assert "プラグインのリポジトリです" in run(SETUP, "init", "--repo", REPO, cwd=tmp_path, code=2)
    assert not (REPO / ".operation-data").exists()


# ---- 書き換えられないプラグインの外で、初めの値を直す ----

def test_merged_lays_own_values_over_the_first_values(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "ROOT", tmp_path)
    first = tmp_path / "first" / "x.json"
    first.parent.mkdir()
    first.write_text(json.dumps({"a": {"n": 1, "day": "2026-01-01"}, "b": {"n": 2}, "rows": [{"id": "p", "t": "前"}, {"id": "q", "t": "前"}], "list": [1, 2]}))
    assert ops.merged(first)["a"] == {"n": 1, "day": "2026-01-01"}  # 自分の値がなければ、初めの値のまま
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "x.json").write_text(json.dumps({"a": {"day": "2026-12-25"}, "c": {"n": 3}, "rows": [{"id": "q", "t": "後"}, {"id": "r", "t": "足した"}], "list": [9]}))
    got = ops.merged(first)
    assert got["a"] == {"n": 1, "day": "2026-12-25"} and got["b"] == {"n": 2} and got["c"] == {"n": 3}  # 同じ名前の項目だけを上書きし、ない項目は足す
    assert got["rows"] == [{"id": "p", "t": "前"}, {"id": "q", "t": "後"}, {"id": "r", "t": "足した"}]  # id が同じ行は、行ごと差し替える
    assert got["list"] == [9]  # id のない並びは、丸ごと替える


def test_limits_checked_again_are_written_outside_the_plugin(tmp_path):
    """媒体の上限の確認日が古くなっても、記録のリポジトリの側に書けば、投稿の検査を続けられる。新しい媒体も足せる。"""
    (tmp_path / ".operation-data").write_text("")
    first = json.loads((SKILLS / "marketing/references/limits.json").read_text(encoding="utf-8"))
    later = "2027-06-01"  # 初めの値の確認日から、90日を過ぎた日
    assert all(v["checked"] < "2027-03-01" for v in first.values())
    m = lambda: subprocess.run([sys.executable, "-c", f"import sys, json; sys.path.insert(0, {str(SKILLS / 'marketing/scripts')!r}); import posts; print(json.dumps(posts.LIMITS, ensure_ascii=False))"],  # noqa: E731
                               capture_output=True, text=True, cwd=tmp_path, env={k: v for k, v in os.environ.items() if k != "AI_COMPANY_KIT_ROOT"})
    assert json.loads(m().stdout) == first
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "limits.json").write_text(json.dumps({"X": {"checked": later}, "Bluesky": {"text": 300, "count": "plain", "checked": later, "source": "https://docs.bsky.app/", "note": "n"}}))
    got = json.loads(m().stdout)
    assert got["X"] == first["X"] | {"checked": later} and got["Threads"] == first["Threads"] and got["Bluesky"]["text"] == 300
    out = run(PO, "new-scope", "--business", "b", "--medium", "Bluesky", cwd=tmp_path)  # 足した媒体で、範囲のひな形を作れる
    assert "作りました" in out and "knowledge/limits.json" in run(PO, "new-scope", "--business", "b", "--medium", "Mastodon", cwd=tmp_path, code=2)


def test_laws_and_words_can_be_corrected_outside_the_plugin(tmp_path):
    (tmp_path / ".operation-data").write_text("")
    (tmp_path / "knowledge").mkdir()
    first = json.loads((SKILLS / "legal/references/laws.json").read_text(encoding="utf-8"))
    one = first["laws"][0] | {"checked": "2027-06-01", "name": first["laws"][0]["name"] + "（直した）"}
    (tmp_path / "knowledge" / "laws.json").write_text(json.dumps({"laws": [one], "facts": {"new_fact": "足した事実"}}, ensure_ascii=False))
    out = run(LE, "new", "--business", "b", cwd=tmp_path)
    assert "new_fact：足した事実" in out and len(json.loads((tmp_path / "business/b/legal.json").read_text())["facts"]) == len(first["facts"]) + 1
    code = f"import sys; sys.path.insert(0, {str(SKILLS / 'legal/scripts')!r}); import legal; print(len(legal.TABLE['laws']), legal.TABLE['laws'][0]['name'])"
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=tmp_path, env={k: v for k, v in os.environ.items() if k != "AI_COMPANY_KIT_ROOT"})
    assert r.stdout.split() == [str(len(first["laws"])), one["name"]]  # 同じ id の行は差し替わり、数は増えない
    (tmp_path / "CLAUDE.md").write_text("# このリポジトリだけの決まり\n\n会員には、必ず確かめる。\n")
    assert "問題はありません" in run(RU, "lint", cwd=tmp_path)
    (tmp_path / "knowledge" / "avoid.json").write_text(json.dumps({"会員": "お客さんと書く"}, ensure_ascii=False))
    out = run(RU, "lint", cwd=tmp_path, code=1)
    assert "CLAUDE.md:3：「会員」は使わない言葉です。お客さんと書く" in out  # 足した言葉が、記録のリポジトリだけの決まりに当たる


def test_own_rules_are_checked_with_the_plugin(tmp_path):
    """記録のリポジトリだけの決まりも、参照、命令、プラグインの手順書と同じ文がないかを調べる。"""
    (tmp_path / ".operation-data").write_text("")
    line = "2通りに読める文を残さない。だれが、何を、どうするのかを省かない。"
    assert f"- {line}\n" in (SKILLS / "work-record/SKILL.md").read_text(encoding="utf-8")
    (tmp_path / "CLAUDE.md").write_text(f"# このリポジトリだけの決まり\n\n- {line}\n- `record.py publish` を使う。\n- `records/none.json` を見る。\n")
    out = run(RU, "lint", cwd=tmp_path, code=1)
    assert "同じ文が" in out and "publish という命令はありません" in out and "ファイルがありません：records/none.json" in out


# ---- CEOがスレッドに渡す依頼文 ----

GOOD = """作業名：小さな飲食店の困りごとの調査
記録のid：shop-pains
目的：次に案を考える担当が、この調査だけで判断できるようにする。

完了の条件
1. 困りごとごとに、困っている人の声と、支払いの根拠がある
2. 価格を、公式のページで確かめている

使うスキル：research
読むファイル：なし
本人の指示（原文）：飲食店まわりで調べて
続きの作業：いいえ
使ってよい権限：検索と、公開されているページを読むこと
しないこと：案を出すこと
"""


def test_handoff_template_and_check(tmp_path):
    """ひな形のままでは通らず、全て埋めると通る。担当のスクリプトが、同じ文から完了の条件を取り出せる。"""
    form = run(HAND, "new", "--id", "shop-pains", "--title", "調査", cwd=tmp_path)  # 記録のリポジトリがない場所（Projectsの会話）でも動く
    f = tmp_path / "o.txt"
    f.write_text(form)
    assert "ひな形の文が残っています" in run(HAND, "check", "--in", f, cwd=tmp_path, code=1)
    f.write_text(GOOD)
    out = run(HAND, "check", "--in", f, cwd=tmp_path)
    assert "依頼文の項目はそろっています" in out and "困りごとごとに" in out
    assert load(W).conditions(GOOD) == ["困りごとごとに、困っている人の声と、支払いの根拠がある", "価格を、公式のページで確かめている"]
    assert "英小文字" in run(HAND, "new", "--id", "Shop", "--title", "t", cwd=tmp_path, code=2)


@pytest.mark.parametrize("old, new, message", [
    ("記録のid：shop-pains", "記録のid：Shop Pains", "英小文字、数字、ハイフン"), ("記録のid：shop-pains", "記録のid：list", "別のidに"), ("目的：次に案を考える担当が、この調査だけで判断できるようにする。\n", "", "「目的：」の行がありません"),
    ("1. 困りごと", "・困りごと", "完了の条件"), ("2. 価格", "3. 価格", "番号が続いていません"), ("使うスキル：research", "使うスキル：しらべる", "スキルの名前が1つもありません"),
    ("しないこと：案を出すこと", "しないこと：", "中身がないか"), ("読むファイル：なし", "読むファイル：sk_live_" + "a" * 24, "鍵かパスワードらしい値"),
])
def test_handoff_finds_what_is_missing(tmp_path, old, new, message):
    assert old in GOOD
    f = tmp_path / "o.txt"
    f.write_text(GOOD.replace(old, new))
    assert message in run(HAND, "check", "--in", f, cwd=tmp_path, code=1)


def test_handoff_notes_skills_outside_the_plugin(tmp_path, monkeypatch):
    f = tmp_path / "o.txt"
    f.write_text(GOOD.replace("使うスキル：research", "使うスキル：research、mkt-06-social-listening（入っていれば）"))
    assert "「mkt-06-social-listening」は、このプラグインにないスキルです" in run(HAND, "check", "--in", f, cwd=tmp_path)
    f.write_text(GOOD.replace("飲食店まわりで調べて", "山田太郎の店で調べて"))
    assert "本人の氏名" in run(HAND, "check", "--in", f, cwd=tmp_path, code=1, OWNER_NAME="山田 太郎")
