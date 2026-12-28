"""手順書、エージェント、記録が、今のリポジトリの中で整合しているか。"""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest
from conftest import REPO, SKILLS, TEMPLATE, load

SCRIPTS = sorted(SKILLS.glob("*/scripts/*.py"))


def run(script, *args, **env):
    return subprocess.run([sys.executable, str(SKILLS / script), *args], capture_output=True, text=True, env=os.environ | env)


DATA = {"AI_COMPANY_KIT_ROOT": str(TEMPLATE)}  # プラグインのリポジトリには記録がないため、最初に置くファイルを記録の場所として使う
def test_lint():
    r = run("rule-fix/scripts/rules.py", "lint", **DATA)
    assert r.returncode == 0, r.stdout


def test_records_page_and_automation():
    for args in (("work-record/scripts/record.py", "check"), ("automation/scripts/automation.py", "check"), ("work-record/scripts/page.py", "build", "--offline")):
        r = run(*args, **DATA)
        assert r.returncode == 0, r.stdout + r.stderr


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: f"{p.parent.parent.name}/{p.name}")
def test_help(script):
    r = subprocess.run([sys.executable, "-I", str(script), "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "usage" in r.stdout, r.stderr


def test_every_skill_has_script():
    assert not [p.name for p in SKILLS.iterdir() if p.is_dir() and not list(p.glob("scripts/*.py"))]


@pytest.fixture
def copy(tmp_path):
    root = tmp_path / "r"
    shutil.copytree(REPO, root, ignore=shutil.ignore_patterns(".git", "dist", "__pycache__", ".pytest_cache"))
    return root


@pytest.mark.parametrize("line, message", [
    ("mkt-99-none を使う。", "存在しないスキル"), ("`python3 <このスキルのフォルダ>/scripts/none.py`", "ファイルがありません：<このスキルのフォルダ>/scripts/none.py"), ("`python3 <このスキルのフォルダ>/../legal/scripts/none.py`", "ファイルがありません"), ("`python3 skills/ideas/scripts/ideas.py check`", "リポジトリの中の場所で書いています"), ("`ideas.py delete --id x`", "delete という命令はありません"), ("`ideas.py check --name x`", "--name という指定はありません"),
    ("`validation.py tally --stop 1`", "--stop という指定はありません"), ("利用者に聞く。", "使わない言葉"), ("`references/none.md`", "ファイルがありません"),
    ("実在の個人の連絡先や問い合わせの本文を、リポジトリ、記録、説明資料に入れない。", "同じ文が"),
])
def test_lint_finds_broken_rules(copy, line, message):
    f = copy / "skills/ideas/SKILL.md"
    f.write_text(f.read_text(encoding="utf-8") + f"\n{line}\n", encoding="utf-8")
    r = run("rule-fix/scripts/rules.py", "lint", AI_COMPANY_KIT_CODE=str(copy), AI_COMPANY_KIT_ROOT=str(copy / "template"))
    assert r.returncode == 1 and message in r.stdout, r.stdout


def test_uses_and_rejections(copy):
    env = {"AI_COMPANY_KIT_CODE": str(copy), "AI_COMPANY_KIT_ROOT": str(copy / "template")}
    out = run("rule-fix/scripts/rules.py", "uses", "--word", "owner_record", **env).stdout
    assert all(k in out for k in ("決まりと手順書\t", "スクリプト\t", "テストと試験の題材\t"))
    out = run("rule-fix/scripts/rules.py", "uses", "--word", "予約サービス", **env).stdout
    assert "記録\trecords/sample-review.json" in out  # 記録は、記録の場所から読む
    d = json.loads((copy / "template/records/sample-review.json").read_text()) | {"id": "w", "title": "別の作業"}
    del d["sample"]
    d["review"]["steps"] = [{"who": "本人", "res": "指摘", "t": "読みにくい"}]
    (copy / "template/records/w.json").write_text(json.dumps(d, ensure_ascii=False))
    out = run("rule-fix/scripts/rules.py", "rejections", **env).stdout
    assert "読みにくい" in out and "予約サービス" not in out  # 見本は数えない


def test_numbers_in_deciding_match_script():
    """資料に書いた人数の例が、計算と同じ。"""
    m, text = load("validate/scripts/validation.py"), (SKILLS / "validate/references/deciding.md").read_text(encoding="utf-8")
    rows = re.findall(r"\| (\d+)% \| (\d+)% \| (\d+)人 \| (\d+)件以上 \| (\d+)人 \|", text)
    assert len(rows) == 3
    for stop, go, *want in rows:
        assert m.design(int(stop) / 100, int(go) / 100) == tuple(map(int, want))


def test_legal_fact_count_in_skill():
    n = len(load("legal/scripts/legal.py").TABLE["facts"])
    assert f"{n}の事実" in (SKILLS / "legal/SKILL.md").read_text(encoding="utf-8")


def test_only_owner_can_merge_rules():
    m = load("work-record/scripts/pr.py")
    for f in ("CLAUDE.md", "README.md", ".claude/skills/a/SKILL.md", ".github/workflows/x.yml", "project/instructions.md", "tests/a.py", "records/page.json", "template/records/a.json", "LICENSE", ".operation-data", ".noreply-only"):
        assert m.OWNER_ONLY.match(f), f
    assert not m.OWNER_ONLY.match("business/x/CLAUDE.md") and not m.OWNER_ONLY.match("records/a.json") and not m.OWNER_ONLY.match("knowledge/automation.json")
    over = {re.search(r'"(\w+\.json)"', line).group(1) for p in sorted(SKILLS.glob("*/scripts/*.py")) for line in p.read_text(encoding="utf-8").splitlines() if "ops.merged(" in line}
    assert over == {"limits.json", "laws.json", "avoid.json"}  # 検査の初めの値を、記録のリポジトリの側で直せるファイル。AIが検査を緩めないよう、本人だけがマージする
    assert all(m.OWNER_ONLY.match(f"knowledge/{f}") for f in over)


def test_hook_blocks_push_to_main(tmp_path):
    """pushの前の仕掛け（skills/inspection/assets/pre-push）が、mainへの直接pushと、鍵の入ったcommitを止める。"""
    tool = SKILLS / "inspection/scripts/inspection.py"
    f = tmp_path / "pre-push"
    f.write_text((SKILLS / "inspection/assets/pre-push").read_text(encoding="utf-8").replace("@INSPECTION@", str(tool)))
    biz = tmp_path / "biz"
    biz.mkdir()
    git = lambda *a: subprocess.run(["git", "-C", str(biz), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q", "-b", "claude/a"), (biz / "a.txt").write_text("a\n"), git("add", "-A"), git("commit", "-qm", "a")
    sha = lambda: subprocess.run(["git", "-C", str(biz), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()  # noqa: E731
    push = lambda ref, at=None, hook=f: subprocess.run(["sh", str(hook)], input=f"refs/heads/x {at or sha()} {ref} 0\n", text=True, capture_output=True, cwd=biz, env=os.environ | DATA)  # noqa: E731
    for ref, code in (("refs/heads/main", 1), ("refs/heads/master", 1), ("refs/heads/claude/a", 0), ("refs/heads/claude/main", 0)):
        assert push(ref).returncode == code
    (biz / "a.txt").write_text("sk_live_" + "a" * 24), git("add", "-A"), git("commit", "-qm", "b"), (biz / "a.txt").write_text("a\n"), git("add", "-A"), git("commit", "-qm", "c")
    r = push("refs/heads/claude/a")  # 後で消しても、途中のcommitに鍵があればpushを止める
    assert r.returncode == 1 and "鍵か本人の値があります" in r.stderr and "sk_live_" not in r.stderr
    bad = sha()
    git("checkout", "-q", "--orphan", "other"), git("rm", "-rqf", "."), (biz / "b.txt").write_text("b\n"), git("add", "-A"), git("commit", "-qm", "d")
    assert push("refs/heads/claude/a", bad).returncode == 1  # 今いるブランチではなく、送るcommitを調べる
    assert push("refs/heads/other").returncode == 0 and push("refs/heads/claude/a", "0" * 40).returncode == 0  # ブランチを消すpushは止めない
    (biz / "s.csv").write_bytes("名前,金額\n".encode("shift_jis")), git("add", "-A"), git("commit", "-qm", "e")
    assert push("refs/heads/other").returncode == 0  # UTF-8でないファイルがあっても、鍵があるとは言わない
    r = push("refs/heads/other", "1" * 40)
    assert r.returncode == 1 and "調べられませんでした" in r.stderr
    gone = tmp_path / "old"
    gone.write_text((SKILLS / "inspection/assets/pre-push").read_text(encoding="utf-8").replace("@INSPECTION@", str(tmp_path / "moved" / "inspection.py")))
    r = push("refs/heads/other", hook=gone)  # プラグインの場所が変わって、検査のプログラムがなくなったら、調べずに通さない
    assert r.returncode == 1 and "inspection.py guard" in r.stderr
    assert push("refs/heads/main", hook=gone).returncode == 1


def test_plugin_manifest_lists_this_repository():
    """プラグインの定義が、このリポジトリの一番上を指し、版の番号を持たない。版の番号を書くと、番号を上げるまで、更新が使う人に届かない。"""
    plugin = json.loads((REPO / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    market = json.loads((REPO / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
    assert plugin["name"] == "ai-company-kit" and "version" not in plugin
    assert [(p["name"], p["source"]) for p in market["plugins"]] == [("ai-company-kit", "./")]
    assert not (REPO / "CLAUDE.md").exists() and not (REPO / ".claude").exists() and not (REPO / "bin").exists()  # 一番上の CLAUDE.md は読み込まれない。bin/ があると、入れられない場所がある


def test_readme_names_the_skills_that_start_everything():
    """Project instructions に入れる文が、CEOと担当が最初に読み込むスキルを、実在する名前で指している。"""
    text = (REPO / "README.md").read_text(encoding="utf-8")
    block = text[text.index("### Project instructions に入れる文"):text.index("## 自分用に変える所")]
    for name in ("ceo", "work-record"):
        assert f"ai-company-kit:{name}" in block and (SKILLS / name / "SKILL.md").is_file()
