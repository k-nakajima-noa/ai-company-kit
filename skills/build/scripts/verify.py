"""実装の確認。リポジトリにある検査を全て動かし、差分に残してはいけないものを探す。

  run  --repo DIR                       lint、型、テスト、ビルドを順に動かし、動いたテストの件数も調べる
  diff --repo DIR --base origin/main    止めたテスト、鍵、検査を黙らせる記述、増えた部品を探す

正しい理由で残すものは、リポジトリの .verify-allow.json に [{"file": "場所", "contains": "その行の一部", "reason": "理由"}] と書く。
テストの件数が減る理由は、file を「.verify-tests.json」として書く。
要修正から「許した例外」に変わり、検品で理由を確かめる。鍵は例外にできない。
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

TIMEOUT = 1800  # 1つの検査にかける上限（秒）。止まった検査で作業全体が止まるのを防ぐ
ADDED = [
    ("要修正", "テストを止める記述", re.compile(r"\b(?:it|test|describe)(?:\.\w+)*\.(?:skip|only|todo|skipIf|runIf|fixme|fails)\b|\b(?:x(?:it|describe|test)|f(?:it|describe))\(|\bt\.(?:skip|todo)\(|\b(?:skip|todo):\s*(?:true|['\"])|"
                                        r"pytest\.(?:mark\.)?(?:skip|xfail|skipif)\b|unittest\.(?:skip|expectedFailure)|\bt\.Skip\(")),
    ("要修正", "中身のないテスト", re.compile(r"\b(?:it|test)\(\s*(?:'[^'\n]*'|\"[^\"\n]*\"|`[^`]*`)\s*,\s*(?:async\s*)?(?:\([^)]*\)\s*=>|function\s*\([^)]*\))\s*\{\s*(?://[^\n]*\n\s*)*\}|def test_\w+\([^)]*\)(?:\s*->\s*None)?:\s*(?:#[^\n]*\n\s*)?(?:pass|\.\.\.)\s*(?:$|\n)")),
    ("要修正", "検査を黙らせる記述", re.compile(r"@ts-(?:ignore|nocheck|expect-error)|(?:eslint|oxlint|biome)-(?:disable|ignore)|#\s*type:\s*ignore|#\s*noqa(?!:)|//\s*nolint")),
    ("要修正", "失敗を握りつぶす記述", re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{(?:\s|//[^\n]*(?=\n)|/\*(?:[^*]|\*(?!/))*\*/)*\}|except(?:\s+[\w.,() ]+)?(?:\s+as\s+\w+)?:\s*(?:#[^\n]*\n\s*)?pass\b|\.catch\(\s*\(\w*\)\s*=>\s*(?:\{\s*\}|null|undefined)\s*\)", re.S)),
    ("確認", "型を外す記述", re.compile(r":\s*any\b|\bas any\b|<any>")),
    ("確認", "調べるための出力", re.compile(r"\bconsole\.(?:log|debug)\(|\bdebugger\b|^\s*print\(", re.M)),
    ("確認", "残った印", re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")),
]
TEST = re.compile(r"(^|/)(tests?|__tests__|e2e)/|\.(test|spec)\.\w+$|(^|/)test_\w+\.py$|_test\.(go|py|dart)$")
CODE = re.compile(r"\.(tsx?|jsx?|mjs|cjs|mts|py|go|dart|kt|swift|sql|vue|svelte)$")
CONFIG = re.compile(r"(^|/)[\w.-]+\.config\.\w+$|(^|/)\.[\w.-]+$|(^|/)(tsconfig|package)[\w.-]*\.json$")
LOCK = {"pnpm-lock.yaml": "pnpm", "yarn.lock": "yarn", "bun.lock": "bun", "package-lock.json": "npm"}
# テストの道具が出す件数。最後に出たものを使う
COUNTS = [r"Tests?:?\s+(?:.*?)(\d+) passed", r"(\d+) passed", r"^#\s*pass\s+(\d+)", r"^ℹ pass (\d+)", r"(\d+) passing", r"Ran (\d+) tests?", r"All (\d+) tests passed"]


FAILS = [r"(\d+) (?:tests? )?(?:failed|failing)\b", r"^#\s*fail\s+(\d+)", r"^ℹ fail (\d+)", r"\bfailures?[:=]\s*(\d+)"]
SUMMARY = re.compile(r"^\s*(?:Tests?:?\s|=+ .*(?:passed|failed)|\d+ (?:tests? )?(?:passed|failed|passing|failing)\b|#\s*(?:pass|fail)\s|ℹ (?:pass|fail)\s|FAILED \()")  # 件数のまとめの行だけを見る。テストの名前の中の数を、件数と取り違えないため
PREFIX = re.compile(r"^(?:\[[\w@/.-]+\] |[\w@/.-]+(?::[\w-]+)+: |[\w@/.-]+ test: )")  # まとめて動かす道具が、行の始めに付ける名前


def hides_failure(command: str) -> str:
    """失敗しても成功になる書き方があれば、その理由を返す。引用符の中は、命令の区切りではないため見ない。"""
    c = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "Q", command)
    if re.fullmatch(r"\s*(?:echo\b[^&|;]*|true|exit 0|:)\s*", c):
        return "何が起きても成功になる命令"
    for right in re.split(r"\|\|", c)[1:]:
        if not re.search(r"(?:\bexit\s+(?:[1-9]\d*|\$\S+)|\bfalse)\s*[})]*\s*$", re.split(r"&&|;", right)[-1] if ";" not in right else right.rstrip("}) ;").split(";")[-1]):
            return "失敗を「||」で成功に変える命令"
    c = re.sub(r"\|\|.*", "", c)
    if re.search(r"(?<!\|)\|(?!\|)", c) and "pipefail" not in c:
        return "前の命令の失敗が「|」で消える命令"
    if ";" in c.rstrip("; ") and not re.match(r"\s*set -\w*e", c):
        return "前の命令の失敗が「;」で消える命令"
    if re.search(r"(?<![&>])&(?![&>\d])", c):
        return "失敗が「&」で消える命令"
    return ""


PLAIN = ["--unified=0", "--no-color", "--text", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]  # 個人の設定で差分の形が変わると、検査が素通りする
COUNT_FILE = ".verify-tests.json"  # 動いたテストの件数。リポジトリに入れて、テストが減ったことを別の環境でも見つける


def allowed(repo: Path) -> list[dict]:
    f = repo / ".verify-allow.json"
    return ops.load(f) if f.is_file() else []


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True)  # バイトで受け取る。文字として受け取ると、行の中の復帰の文字が改行に変わり、差分の行が途中で切れる
    if r.returncode:
        raise ops.OpsError(f"git {' '.join(args)}：{r.stderr.decode('utf-8', errors='replace').strip()[:200]}")
    return r.stdout.decode("utf-8", errors="replace")


def names(repo: Path, *args: str) -> list[str]:
    """ファイルの名前の一覧。「"」や改行の入った名前も、そのまま受け取る。"""
    return [x for x in git(repo, *args, "-z").split("\0") if x]


def packages(repo: Path) -> list[Path]:
    """一番上と、その下（workspace）の package.json の場所。"""
    found = [Path(p).parent for p in names(repo, "ls-files", "--cached", "--others", "--exclude-standard", "*package.json") if Path(p).name == "package.json"]
    return sorted(set(found), key=lambda p: (len(p.parts), str(p)))


def commands(repo: Path) -> list[tuple[str, Path, list[str]]]:
    out, pkgs = [], packages(repo)
    if pkgs:
        pm = next((v for k, v in LOCK.items() if (repo / k).is_file()), "npm")
        scripts = {p: ops.load(repo / p / "package.json").get("scripts") or {} for p in pkgs}
        for label, wanted in (("lint", ("lint",)), ("型", ("typecheck", "type-check", "tsc")), ("テスト", ("test",)), ("ビルド", ("build",))):
            top = next((n for n in wanted if n in scripts.get(Path("."), {})), None)
            more = [n for n in scripts.get(Path("."), {}) if label == "テスト" and n.startswith("test:") and not re.search(r"watch|ui|update", n) and n not in scripts[Path(".")].get("test", "")]
            here = [(Path("."), n) for n in [top, *more]] if top else [(p, n) for p in pkgs for n in scripts[p] if n in wanted or (label == "テスト" and n.startswith("test:") and not re.search(r"watch|ui|update", n))]
            out += [(label + ("" if p == Path(".") else f" {p}") + ("" if n in wanted else f"（{n}）"), repo / p, ["", scripts[p][n], why] if (why := hides_failure(scripts[p][n])) else [pm, "run", n]) for p, n in here] or [(label, repo, [])]
    if (repo / "pyproject.toml").is_file() or (repo / "requirements.txt").is_file():
        text = ops.read(repo / "pyproject.toml") if (repo / "pyproject.toml").is_file() else ""
        has = any(TEST.search(f) for f in names(repo, "ls-files", "--cached", "--others", "--exclude-standard", "*.py"))
        out += [("Pythonのlint", repo, ["ruff", "check", "."] if "ruff" in text else []), ("Pythonの型", repo, ["mypy", "."] if "mypy" in text else []), ("Pythonのテスト", repo, [sys.executable, "-m", "pytest", "-q"] if has else [])]
    if (repo / "go.mod").is_file():
        out += [("Goの検査", repo, ["go", "vet", "./..."]), ("Goのテスト", repo, ["go", "test", "-v", "./..."])]
    return out


def count(text: str) -> int | None:
    plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
    if go := re.findall(r"(?m)^--- PASS", plain):
        return len(go)
    if re.search(r"(?i)no tests? (?:files? )?found|no tests ran|(?<!\d)0 tests", plain):
        return 0
    lines, total, found = [PREFIX.sub("", x) for x in plain.splitlines() if not re.match(r"\s*(?:(?:Snapshots|Test Files|Test Suites)\b|[>$] )", x)], 0, False
    for x in lines:  # 1行に当たる形は1つだけ数え、パッケージごとのまとまりを足す。「> 」と「$ 」は、動かした命令そのものの行
        if m := next((m for rx in COUNTS if (m := re.search(rx, x))), None):
            total, found = total + int(m.group(1)), True
    return total if found else None


def failures(text: str) -> int:
    """失敗した件数。道具の設定によっては、失敗があっても終了コードが0になるため、まとめの行からも調べる。"""
    lines = [PREFIX.sub("", x) for x in re.sub(r"\x1b\[[0-9;]*m", "", text).splitlines()]
    return sum(max((int(m.group(1)) for rx in FAILS for m in re.finditer(rx, x)), default=0) for x in lines if SUMMARY.search(x))


def run_all(repo: Path) -> int:
    logs = Path(git(repo, "rev-parse", "--absolute-git-dir").strip()) / "ai-verify"
    jobs, rows, bad, total = commands(repo), [], False, 0
    if not jobs:
        print("動かす検査がまだありません（package.json、pyproject.toml、requirements.txt、go.mod のどれもない）。コードを作り始める前なら問題ありません。作った後にこの表示なら、場所が違います")
        return int(any(CODE.search(f) for f in names(repo, "ls-files")))
    for label, cwd, cmd in jobs:
        test = "テスト" in label
        if not cmd:
            rows.append([label, "なし", "この検査は用意されていません。用意しない理由を報告に書いてください"])
            bad |= test
            continue
        if not cmd[0]:
            rows.append([label, "失敗", f"{cmd[2]}です：{cmd[1][:60]}"])
            bad = True
            continue
        if not shutil.which(cmd[0]):
            rows.append([label, "動かせない", f"{cmd[0]} が入っていません"])
            bad = True
            continue
        t = time.monotonic()
        try:
            r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=TIMEOUT)
            text, code = r.stdout + r.stderr, r.returncode
        except subprocess.TimeoutExpired:
            text, code = "時間切れ", 124
        log = ops.save(logs / (re.sub(r"[/\s（）]+", "-", label) + ".log"), ops.hide(text)[0] or "出力なし")
        last = ops.hide(next((x.strip() for x in reversed(text.splitlines()) if x.strip()), ""))[0]
        note, state = f"{time.monotonic() - t:.0f}秒。{last[:80]}" if code == 0 else f"{last[:80]}（全文：{log}）", "成功" if code == 0 else "失敗"
        if test and code == 0:
            n = count(text)
            if lost := failures(text):
                state, note = "失敗", f"終了コードは成功ですが、失敗したテストが{lost}件あります（全文：{log}）"
            elif not n:
                state, note = "失敗", ("動いたテストが0件です" if n == 0 else "動いたテストの件数が読み取れません。件数が出る形で動かしてください") + f"（全文：{log}）"
            else:
                total += n
                note = f"{n}件が成功。{note}"
        rows.append([label, state, note])
        bad |= state != "成功"
    memo = repo / COUNT_FILE
    before = ops.load(memo).get("count", 0) if memo.is_file() else 0
    if bad:
        pass  # 失敗した検査があるときの件数は、比べても意味がない
    elif total < before and not any(x.get("file") == COUNT_FILE for x in allowed(repo)):
        rows.append(["テストの件数", "失敗", f"前は{before}件、今は{total}件です。減らした理由を調べ、正しければ .verify-allow.json に file を「{COUNT_FILE}」として理由を書いてください"])
        bad = True
    elif total and total != before:
        ops.save(memo, {"count": total})
        rows.append(["テストの件数", "書き込みました", f"{before}件から{total}件に変わりました。{COUNT_FILE} をcommitしてください"])
    print(ops.table(["検査", "結果", "内容"], rows))
    print("結果：" + ("失敗か、動かせない検査があります。完了と報告しないでください" if bad else "動かした検査は全て成功しました"))
    return int(bad)


def look(name: str, text: str, allow: list[dict], pb: ops.Problems) -> None:
    """追加した行のまとまりを調べる。鍵がある行は、中身を表示しない。"""
    for n in ops.find_secrets(text + "\n" + ops.plain(text)):
        pb.error(name, f"{n}が書かれています。すぐに消し、使える鍵なら無効にするよう本人へ伝えてください")
    for row in text.splitlines():
        if not ops.guess_secrets(row):
            continue
        why = next((x["reason"] for x in allow if x["file"] == name and x["contains"] in row), None)
        if why or TEST.search(name) or re.search(r"\.(md|mdx|txt)$", name):
            pb.note(name, f"{ops.GUESSED}があります（値は表示しません）。" + (f"許した例外。理由：{why}" if why else "本物でないことを確かめてください"))
        else:
            pb.error(name, f"{ops.GUESSED}が書かれています（値は表示しません）。本物なら消し、環境変数から読む形にしてください。本物でなければ、.verify-allow.json に、値を除いた行の一部と理由を書いてください")
    if re.search(r"\.(md|mdx|txt)$|(^|/)\.verify-allow\.json$", name):
        return
    for level, label, rx in ADDED:
        if level == "確認" and TEST.search(name):
            continue
        for m in rx.finditer(text):
            line = text[text.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0].strip()
            shown = "（鍵を含むため表示しません）" if ops.find_secrets(line) or ops.guess_secrets(line) else line[:80]
            why = next((x["reason"] for x in allow if x["file"] == name and x["contains"] in line), None)
            if level == "要修正" and why:
                pb.note(name, f"許した例外：{label}：{shown}。理由：{why}")
            else:
                (pb.error if level == "要修正" else pb.note)(name, f"{label}：{shown}")


def check_diff(repo: Path, base: str, pb: ops.Problems) -> None:
    ref = git(repo, "merge-base", base, "HEAD").strip()
    allow = allowed(repo)
    for i, x in enumerate(allow, 1):
        ops.check(x, {"file": "text", "contains": "text", "reason": "text"}, f".verify-allow.json の{i}件目", pb)
    if pb.errors:
        return
    for part in re.split(r"(?m)^diff --git ", git(repo, "diff", *PLAIN, "--no-renames", ref))[1:]:
        m = re.search(r"(?m)^\+\+\+ b/(.+)$", part)
        if m:
            for hunk in re.split(r"(?m)^@@[^\n]*\n", part)[1:]:
                look(m.group(1).strip(), "\n".join(x[1:] for x in hunk.split("\n") if x.startswith("+")), allow, pb)
    for at in git(repo, "rev-list", f"{ref}..HEAD").split():  # 1つずつ読む。まとめて読むと、文の中の「commit」という行を、区切りと取り違える
        diff = ops.added_lines(git(repo, "show", "--format=", *PLAIN, at))
        for n in ops.find_secrets(diff + "\n" + ops.plain(diff)):
            pb.error(f"途中のcommit {at[:7]}", f"{n}が書かれています。後で消しても履歴に残ります。使える鍵なら無効にするよう本人へ伝え、pushしていなければ、履歴から消してください")
    old = subprocess.run(["git", "-C", str(repo), "show", f"{ref}:{COUNT_FILE}"], capture_output=True, text=True)
    was, now = json.loads(old.stdout).get("count", 0) if old.returncode == 0 else 0, ops.load(repo / COUNT_FILE).get("count", 0) if (repo / COUNT_FILE).is_file() else 0
    if now < was:
        why = next((x["reason"] for x in allow if x["file"] == COUNT_FILE), None)
        (pb.note if why else pb.error)("テストの件数", f"{was}件から{now}件に減っています。" + (f"理由：{why}" if why else "減らした理由を調べてください"))
    changed, code, tests = [], [], []
    rows = iter(names(repo, "diff", "--name-status", "-M", ref))
    for st in rows:
        was_name = next(rows)
        name = next(rows) if st[0] in "RC" else was_name
        changed.append(name)
        f = repo / name
        if st == "D":
            if TEST.search(name):
                pb.error(name, "テストを消しています。要件がなくなった場合だけ消し、.verify-allow.json に理由を書いてください") if not any(x["file"] == name for x in allow) else pb.note(name, "許した例外：テストを消しています")
            continue
        if TEST.search(was_name) and not TEST.search(name):
            pb.error(name, f"テストのファイル（{was_name}）の名前を変えて、テストとして動かなくしています")
        plus = "\n".join(x[1:] for x in git(repo, "diff", *PLAIN, ref, "--", name).splitlines() if re.match(r"\+(?!\+\+ )", x))
        real = "".join(x[1:].strip() for x in git(repo, "diff", *PLAIN, ref, "--", name).splitlines() if re.match(r"[+-](?![+-]{2} )", x) and not re.match(r"[+-]\s*(//|#|\*|/\*|$)", x))
        if TEST.search(name) and re.search(r"expect|assert|should|t\.\w+\(", plus):
            tests.append(name)
        elif CODE.search(name) and not CONFIG.search(name) and real:
            code.append(name)
        if re.search(r"(^|/)\.env", name) and not re.search(r"example|sample|template", name):
            pb.error(name, "環境変数のファイルをリポジトリに入れています")
        if f.is_file() and f.stat().st_size > 1_000_000:
            pb.note(name, f"{f.stat().st_size / 1e6:.1f}MBあります。リポジトリに入れる必要があるかを確かめてください")
        if name.endswith("package.json"):
            deps = lambda text: (d := json.loads(text)).get("dependencies", {}) | d.get("devDependencies", {})  # noqa: E731
            try:
                old, new = deps(git(repo, "show", f"{ref}:{was_name}")) if st != "A" else {}, deps(ops.read(f))
            except json.JSONDecodeError:
                pb.error(name, "JSONとして読めません")
                continue
            for k in sorted(set(new) - set(old)):
                pb.note(name, f"部品が増えました：{k} {new[k]}。ライセンス、最後の更新、費用を確かめて記録に書いてください")
    for name in names(repo, "diff", "--name-only", "--diff-filter=d", ref):
        if name.startswith(".github/workflows/"):
            pb.note(name, "自動で動く設定が変わっています。mainへのマージやpushで、本番に公開する動きが入っていないかを読んでください。本人が公開を決めるまで、入れません")
        if name in ("CLAUDE.md", ".mcp.json") or name.startswith(".claude/"):
            pb.note(name, "AIへの指示か、AIが使う道具の設定が変わっています。依頼された変更かを確かめてください")
    if code and not tests:
        why = next((x["reason"] for x in allow if x["file"] == "テスト"), None)
        msg = f"動きを変えていますが、確かめる文のあるテストの変更がありません（{'、'.join(code[:3])}）"
        pb.note("テスト", f"許した例外：{msg}。理由：{why}") if why else pb.error("テスト", msg + "。文言だけの変更なら、.verify-allow.json に file を「テスト」として理由を書いてください")
    for name in names(repo, "ls-files", "--others", "--exclude-standard"):
        pb.error(name, "commitされていないファイルです。必要なら加え、要らなければ消してください")
        if (repo / name).stat().st_size < 1_000_000:
            for n in ops.find_secrets((repo / name).read_text(encoding="utf-8", errors="ignore")):
                pb.error(name, f"{n}が書かれています")
    if (hook := subprocess.run(["git", "-C", str(repo), "config", "--local", "core.hooksPath"], capture_output=True, text=True).stdout.strip()):
        pb.note("gitの設定", f"このリポジトリはフックの置き場所を変えています（{hook}）。mainへの直接pushを止める設定が効きません。必ずPRで変えてください")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["run", "diff"])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="origin/main")
    a = ap.parse_args()
    repo = Path(git(Path(a.repo), "rev-parse", "--show-toplevel").strip())
    if a.action == "run":
        return run_all(repo)
    pb = ops.Problems()
    check_diff(repo, a.base, pb)
    return pb.finish("差分に、残してはいけないものは見つかりません")


if __name__ == "__main__":
    ops.run(main)
