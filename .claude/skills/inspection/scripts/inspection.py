"""検品のうち、機械で確かめられるものを全て動かし、検品の結果の書き方を調べる。

  run      --base origin/main [--repo 事業のリポジトリ]          変わったファイルに合う検査を選んで動かす。--repo に指示書のリポジトリを渡すと、指示書の検査とテストを動かす
  run      --files ファイル ...                                 渡されたファイルだけを検査する（gitがないとき）
  run      --business 事業 --case case.json --reply 回答.txt     問い合わせの回答を検査する（リポジトリの外にあるため）
  template --id 記録のid [--repo 事業のリポジトリ] --out FILE   依頼文の条件と、今のcommitを入れたひな形を作る
  verdict  --input verdict.json                                 結果が判定の決まりに合うかを調べて表にする
  keys     [--repo 場所] [--head commit]                        pushの前に、鍵、本人の値、commitの名義を調べる
  identity --repo 場所                                          そのリポジトリで作るcommitの名義を、GitHubの隠す用のアドレスにする
"""

import argparse
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

S = Path(__file__).resolve().parents[2]
SPEC = {
    "record": "text", "commits": "any", "result": ("one", ["承認", "差し戻し", "許可待ち"]),
    "conditions": ("list", {"text": "text", "met": ("one", ["満たす", "満たさない", "確かめられない"]), "where": "text"}, 1),
    "opened": ("list", {"what": "text", "compared": "text", "match": ("one", ["一致", "不一致"])}, 1),
    "findings": ("list", {"level": ("one", ["重大", "任意"]), "where": "text", "problem": "text", "evidence": "text", "needed": "text"}, 0),
    "blocked": ("list", {"what": "text", "need": "text"}, 0),
}
# ファイルの場所 → 動かす検査。どれにも当てはまらないものは「機械の検査なし」と表に出す
RULES = [
    (r"business/research/([a-z0-9-]+)\.(?:json|md)", "調査 {0}", ["research/scripts/research.py", "check", "--id", "{0}"]),
    (r"business/ideas/([a-z0-9-]+)\.(?:json|md)", "商品の案 {0}", ["ideas/scripts/ideas.py", "check", "--id", "{0}"]),
    (r"business/([a-z0-9-]+)/(?:validation\.(?:json|md)|plan\.md|tally\.json|started\.json|sold\.(?:json|md))", "需要の確認 {0}", ["validate/scripts/validation.py", "check", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/invite\.(?:json|txt)", "登録した人への案内 {0}", ["validate/scripts/validation.py", "letter", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/legal\.(?:json|md)", "法律の確認 {0}", ["legal/scripts/legal.py", "check", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/(tokusho|privacy|terms)\.(?:json|html)", "法律で必要なページ {0} {1}", ["legal/scripts/legal.py", "page", "--business", "{0}", "--kind", "{1}", "--check"]),
    (r"business/([a-z0-9-]+)/release\.json", "公開の計画 {0}", ["release/scripts/release.py", "check", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/product\.json", "商品の事実 {0}", ["release/scripts/release.py", "product", "--business", "{0}", "--check"]),
    (r"business/([a-z0-9-]+)/results/(\d{4}-\d{2}-\d{2})\.(?:json|md)", "改善 {0} {1}", ["improve/scripts/improve.py", "check", "--business", "{0}", "--date", "{1}"]),
    (r"business/([a-z0-9-]+)/goals/(\d{4}-\d{2}-\d{2})\.json", "次の目標 {0} {1}", ["improve/scripts/improve.py", "check-goals", "--business", "{0}", "--date", "{1}"]),
    (r"business/([a-z0-9-]+)/finance/(\d{4}-\d{2})\.(?:csv|json|md)", "お金の集計 {0} {1}", ["finance/scripts/finance.py", "month", "--business", "{0}", "--month", "{1}"]),
    (r"business/([a-z0-9-]+)/support/scope\.json", "問い合わせの範囲 {0}", ["support/scripts/support.py", "scope", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/marketing/scope-(.+)\.json", "投稿の範囲 {0} {1}", ["marketing/scripts/posts.py", "scope", "--business", "{0}", "--medium", "{1}"]),
    (r"business/([a-z0-9-]+)/sales/scope\.json", "営業の範囲 {0}", ["sales/scripts/sales.py", "scope", "--business", "{0}"]),
    (r"business/([a-z0-9-]+)/marketing/posts-([a-z0-9-]+)\.json", "投稿 {0} {1}", ["marketing/scripts/posts.py", "check", "--business", "{0}", "--posts", "{path}"]),
    (r"business/([a-z0-9-]+)/marketing/article-([a-z0-9-]+)\.(?:md|json)", "記事 {0} {1}", ["marketing/scripts/posts.py", "article", "--business", "{0}", "--name", "{1}"]),
    (r"business/([a-z0-9-]+)/sales/leads-([a-z0-9-]+)\.json", "営業の相手 {0} {1}", ["sales/scripts/sales.py", "leads", "--business", "{0}", "--leads", "{path}"]),
    (r"business/([a-z0-9-]+)/sales/quote-([a-z0-9-]+)\.json", "見積もり {0} {1}", ["sales/scripts/sales.py", "quote", "--business", "{0}", "--input", "{path}"]),
    (r"business/([a-z0-9-]+)/((?:.*/)?[^/]+)\.sentences\.json", "紹介ページ {0} {1}", ["validate/scripts/validation.py", "page", "--business", "{0}", "--html", "{root}/business/{0}/{1}.html"]),
    (r"business/([a-z0-9-]+)/((?:.*/)?[^/]+)\.html", "紹介ページ {0} {1}", ["validate/scripts/validation.py", "page", "--business", "{0}", "--html", "{path}"]),
    (r"knowledge/automation\.json", "自動化の一覧", ["automation/scripts/automation.py", "check"]),
    (r"(?:CLAUDE|README)\.md|LICENSE|project/.*|\.claude/.*|\.github/.*|tests/.*|template/.*", "指示書とスキル", ["rule-fix/scripts/rules.py", "lint"]),
]


def git(repo: Path, *args: str) -> list[str]:
    r = subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=off", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")  # UTF-8でないファイルがあっても、調べ続ける
    if r.returncode:
        raise ops.OpsError(f"git {' '.join(args)}：{r.stderr.strip()[:200]}")
    return r.stdout.splitlines()


def names(repo: Path, *args: str) -> list[str]:
    """ファイルの名前の一覧。区切りを空文字にして読む。引用符や日本語の入った名前を、読み飛ばさないため。"""
    return [x for x in "\n".join(git(repo, *args, "-z")).split("\0") if x]


def tests() -> list[str]:
    """テストを、ファイルごとに同時に動かす。1つずつ動かすと、命令の時間の上限を超えることがあるため。"""
    return [sys.executable, str(Path(__file__).resolve()), "tests"]


def run_tests() -> int:
    one = lambda f: subprocess.run([sys.executable, "-P", "-m", "pytest", "-q", "-c", "/dev/null", "-p", "no:cacheprovider", "--rootdir", str(ops.CODE), str(f)], capture_output=True, text=True)  # noqa: E731
    files = sorted((ops.CODE / "tests").glob("test_*.py"), key=lambda f: -f.stat().st_size)
    with ThreadPoolExecutor(max_workers=max(2, os.cpu_count() or 2)) as pool:
        done = list(zip(files, pool.map(one, files)))
    for f, r in done:
        if r.returncode:
            print(f"### {f.name}\n{(r.stdout + r.stderr).strip()[-3000:]}")
    print("、".join(f"{f.name} {(r.stdout.strip().splitlines() or ['出力なし'])[-1]}" for f, r in done) or "テストがありません")
    return int(not done or any(r.returncode for _, r in done))


def plan(files: list[str], records: bool = True) -> list[tuple[str, list[str]]]:
    py, jobs = sys.executable, {}
    if records:
        jobs["作業の記録"] = [py, str(S / "work-record/scripts/record.py"), "check"]
    for f in files:
        if f.startswith("records/") and f.endswith(".json"):
            jobs.setdefault("作業の記録", [py, str(S / "work-record/scripts/record.py"), "check"])
            jobs.setdefault(f"変わった記録：{f}", [])
            continue
        for rx, label, cmd in RULES:
            if m := re.fullmatch(rx, f):
                fill = lambda x, m=m, f=f: x.format(*m.groups(), path=ops.ROOT / f, root=ops.ROOT)  # noqa: E731
                jobs.setdefault(fill(label), [py, str(S / cmd[0]), *map(fill, cmd[1:])])
                if label == "指示書とスキル" and (ops.CODE / "tests").is_dir():
                    jobs.setdefault("スクリプトのテスト", tests())
                break
        else:
            jobs.setdefault(f"機械の検査なし：{f}", [])
    return list(jobs.items())


def leaks(repo: Path, base: str, files: list[str], head: str = "HEAD") -> tuple[str, int]:
    """変わった全てのファイルと、途中のcommitに、鍵と個人情報がないか。個人情報は、窓口の連絡先のこともあるため、確認に出す。"""
    pb = ops.Problems()
    for f in files:
        p = repo / f
        if not p.is_file() or b"\0" in (raw := p.read_bytes())[:8000]:
            continue
        text = raw.decode("utf-8", errors="replace")
        text += "\n" + ops.plain(text)  # JSONやプログラムの中の文では、改行や「"」が「\\n」「\\"」と書かれる。元の文字に戻した文も調べる
        for n in ops.find_secrets(text):
            pb.error(f, f"{n}が書かれています。すぐに消し、使える鍵なら無効にするよう本人へ伝えてください")
        if ops.guess_secrets(text):
            pb.note(f, f"{ops.GUESSED}があります。本物でないことを確かめてください")
        if mine := ops.find_owner(text):
            pb.error(f, f"本人の{'、'.join(mine)}の値が書かれています。{{{{{mine[0]}}}}} のように書き、値は環境変数から入れてください")
        if found := sorted({n for n, _ in ops.find_personal(text)}):
            pb.note(f, f"{'、'.join(found)}らしい文字があります。残してよいもの（公開の窓口、見本）かを確かめてください")
    for at in git(repo, "rev-list", f"{base}..{head}"):  # 1つずつ読む。まとめて読むと、文の中の「commit」という行を、区切りと取り違える
        shown = subprocess.run(["git", "-C", str(repo), "show", "--format=", "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv", "--text", at], capture_output=True)
        if shown.returncode:
            raise ops.OpsError(f"git show {at[:7]}：{shown.stderr.decode('utf-8', errors='replace').strip()[:200]}")
        diff = ops.added_lines(shown.stdout.decode("utf-8", errors="replace"))
        text = "\n".join(git(repo, "log", "-1", "--format=%B", at)) + "\n" + diff + "\n" + ops.plain(diff)
        for n in ops.find_secrets(text):
            pb.error(f"途中のcommit {at[:7]}", f"{n}が書かれています（説明の文も含む）。後で消しても履歴に残ります。使える鍵なら無効にするよう本人へ伝えてください")
        if mine := ops.find_owner(text):
            pb.error(f"途中のcommit {at[:7]}", f"本人の{'、'.join(mine)}の値が書かれています（説明の文と、後で消したものも含む）。後で消しても履歴に残ります。CLAUDE.md の「鍵をcommitしてしまったとき」の2から行ってください")
        if got := [*([ops.GUESSED] if ops.guess_secrets(text) else []), *sorted({f"{n}らしい文字" for n, _ in ops.find_personal(text)})]:
            pb.note(f"途中のcommit {at[:7]}", f"{'、'.join(got)}があります（説明の文と、後で消したものも含む）。実在の個人のものか本物の鍵なら、履歴に残っているため、すぐにCEOへ報告してください")
    lines = [*(f"確認　{x}" for x in pb.notes), *(f"要修正　{x}" for x in pb.errors), f"{len(files)}個のファイルと、途中のcommitを調べました。要修正 {len(pb.errors)}件、確認 {len(pb.notes)}件"]
    return "\n".join(lines), int(bool(pb.errors))


def authors(repo: Path, base: str, head: str) -> list[str]:
    """公開するリポジトリ（印のファイルがあるもの）へ送るcommitの名義が、GitHubの隠す用のアドレスか。公開すると、名義のメールアドレスはだれでも見られる。値は出さない。"""
    if subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{head}:{ops.NOREPLY_MARK}"], capture_output=True).returncode:
        return []
    span = f"{base}..{head}" if git(repo, "cat-file", "-t", base) == ["commit"] else head  # mainがまだない場所では、全てのcommitを調べる
    bad = [row.split("\t")[0][:7] for row in git(repo, "log", "--format=%H%x09%ae%x09%ce", span) if not all(x.endswith(ops.NOREPLY) for x in row.split("\t")[1:])]
    return [f"要修正　commit {'、'.join(bad[:5])}：名義のメールアドレスが、GitHubの隠す用のアドレスではありません。公開するリポジトリでは、だれでも見られます。`inspection.py identity --repo <このリポジトリ>` で名義を切り替え、`pr.py restart` でcommitを作り直してください"] if bad else []


def identity(repo: Path) -> int:
    """このリポジトリで作るcommitの名義を、GitHubの隠す用のアドレス（番号+名前@users.noreply.github.com）にする。

    番号と名前は、GitHubにつないでいる本人のものを読む。読めないときだけ、リポジトリの持ち主が個人なら、持ち主のものを使う。
    書き込む権限のないリポジトリでは止まる。ほかの人のリポジトリをそのまま加えていると、pushもPRの作成も、その人のリポジトリに向かうため。
    """
    def ask(path: str):
        r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except ValueError:
            return None
    m = re.search(r"[/:]([^/:]+/[^/]+?)(?:\.git)?/?$", git(repo, "remote", "get-url", "origin")[0])
    info = ask(f"repos/{m.group(1)}") if m else None
    if not isinstance(info, dict) or not isinstance(info.get("owner"), dict):
        raise ops.OpsError("GitHubから、リポジトリの持ち主の番号と名前を読めませんでした。通信と、origin のアドレスを確かめてください")
    if (info.get("permissions") or {}).get("push") is not True:
        raise ops.OpsError(f"リポジトリ {m.group(1)} に、書き込む権限がありません。ブランチのpushも、PRの作成もできません。ほかの人のリポジトリを、そのままProjectに加えていないかを確かめてください。"
                           "指示書のリポジトリは、自分のアカウントにフォークしたものを加えます（README.md の「最初の設定」）")
    now = subprocess.run(["git", "-C", str(repo), "config", "--get", "user.email"], capture_output=True, text=True).stdout.strip()
    if now.endswith(ops.NOREPLY[0]):
        print("名義は、すでに隠す用のアドレスです")
        return 0
    me = ask("user")
    who = me if isinstance(me, dict) and me.get("id") and me.get("login") else info["owner"] if info["owner"].get("type") == "User" else None
    try:
        mail = f"{int(who['id'])}+{who['login']}{ops.NOREPLY[0]}"
    except (KeyError, TypeError, ValueError):
        raise ops.OpsError("GitHubから、本人の番号と名前を読めませんでした。通信を確かめてください") from None
    git(repo, "config", "user.email", mail)
    print("このリポジトリの名義を、隠す用のアドレスにしました。前に作ったcommitは変わりません")
    return 0


def execute(jobs: list[tuple[str, list[str]]], ready: tuple = ()) -> int:
    rows, detail, bad = [], [], False
    for label, (out, code) in ready:
        rows.append([label, "失敗" if code else "通過", out.splitlines()[-1]])
        if code or "確認　" in out:
            detail.append(f"\n### {label}\n{out}")
        bad |= code != 0
    for label, cmd in jobs:
        if not cmd:
            rows.append([label, "-", "読んで確かめてください"])
            continue
        r = subprocess.run(cmd, capture_output=True, text=True)
        out = (r.stdout + r.stderr).strip()
        rows.append([label, "通過" if r.returncode == 0 else "失敗", out.splitlines()[-1][:120] if out else ""])
        if r.returncode or "確認　" in out:
            detail.append(f"\n### {label}\n{out}")
        bad |= r.returncode != 0
    print(ops.table(["検査", "結果", "最後の行"], rows) + "\n" + "\n".join(detail))
    print("\n機械の検査は、事実の正しさ、抜け、意味の矛盾を調べません。続けて、確認表に沿って読んで確かめてください")
    return int(bad)


def verdict(d: dict, pb: ops.Problems) -> None:
    if not ops.check(d, SPEC, "検品の結果", pb):
        return
    if not isinstance(d["commits"], dict) or not d["commits"]:
        pb.error("検品の結果", "commits がありません。template で作り直してください")
    heavy = [f for f in d["findings"] if f["level"] == "重大"]
    unmet = [c for c in d["conditions"] if c["met"] == "満たさない"]
    unknown = [c for c in d["conditions"] if c["met"] == "確かめられない"]
    differ = [o for o in d["opened"] if o["match"] == "不一致"]
    want = "差し戻し" if heavy or unmet or differ else "許可待ち" if d["blocked"] or unknown else "承認"
    if d["result"] != want:
        pb.error("判定", f"内容からは「{want}」になります（重大な指摘{len(heavy)}件、満たさない条件{len(unmet)}件、不一致{len(differ)}件、確かめられない条件{len(unknown)}件、許可が要るもの{len(d['blocked'])}件）")
    if differ and not heavy:
        pb.error("指摘", "不一致があるのに、重大な指摘として書かれていません")
    if unknown and not d["blocked"]:
        pb.error("許可が要るもの", "確かめられない条件があるのに、何があれば確かめられるかが書かれていません")


def show(d: dict) -> str:
    out = [f"検品の結果：{d['result']}（{d['record']}）", ops.table(["完了の条件", "結果", "確かめた場所"], [[c["text"], c["met"], c["where"]] for c in d["conditions"]]),
           *(["確認　開いた資料が5件より少なくなっています。成果物の数字、日付、固有の名前の根拠が5件以上あるなら、全体で5件以上を開いてください"] if len(d["opened"]) < 5 else []),
           ops.table(["開いたもの", "比べたもの", "結果"], [[o["what"], o["compared"], o["match"]] for o in d["opened"]]),
           "\n\n".join(f"{i}. **{f['level']}**　{ops.line(f['where'])}\n   - 問題：{ops.line(f['problem'])}\n   - 根拠：{ops.line(f['evidence'])}\n   - 直ったと言える条件：{ops.line(f['needed'])}" for i, f in enumerate(d["findings"], 1)) or "指摘はありません"]
    if d["blocked"]:
        out.append(ops.table(["確かめられないもの", "必要なもの"], [[b["what"], b["need"]] for b in d["blocked"]]))
    return "\n\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["run", "verdict", "template", "tests", "keys", "identity"])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", help="keys で調べる最後のcommit。pushの前の仕掛けが、送るcommitを渡す。省くと、今のブランチと今のファイル")
    ap.add_argument("--repo")
    ap.add_argument("--files", nargs="+")
    ap.add_argument("--input")
    ap.add_argument("--id")
    ap.add_argument("--out")
    for k in ("business", "case", "reply"):
        ap.add_argument("--" + k)
    a = ap.parse_args()
    if a.action == "tests":
        return run_tests()
    if a.action == "identity":
        if not a.repo:
            raise ops.OpsError("--repo に、リポジトリの場所を渡してください")
        return identity(Path(a.repo).resolve())
    if a.action == "template":
        if not a.id or not a.out:
            raise ops.OpsError("--id と --out を渡してください")
        sys.path.insert(0, str(S / "work-record/scripts"))
        import record
        d = ops.load(record.path(a.id))
        if "order" not in d:
            raise ops.OpsError("記録に依頼文（order）がありません。担当に返してください")
        v = ops.blank(SPEC) | {"record": a.id, "commits": record.commits([a.repo] if a.repo else []), "conditions": [{"text": c, "met": "満たす｜満たさない｜確かめられない", "where": ""} for c in record.wanted(d)]}
        print(f"作りました：{ops.save(a.out, v)}\n\n依頼文：\n{d['order']['text']}")
        if record.wanted(d) != d["order"]["conditions"]:
            print("\nCEOが中止した作業です。依頼文の条件ではなく、残す成果物が正しいかだけを確かめてください")
        if got := record.answers(d):
            print("\n本人の答え。選んだ選択肢が原文と合うか、成果物が答えのとおりかを照らしてください。ここで許可された権限は、書かれた範囲で検品にも使えます：\n" + ops.table(["質問", "選んだ選択肢", "実行してよいか", "原文"], got))
        if said := [s["t"] for s in (d.get("review") or {}).get("steps") or [] if s["who"] == "本人" and s["res"] == "指摘"]:
            print("\n本人の指摘（原文）：\n" + "\n".join(f"- {t}" for t in said))
        return 0
    if a.action == "keys":  # pushの前に、鍵だけを調べる。pushした後では、GitHubの履歴に残る
        repo = Path(a.repo).resolve() if a.repo else ops.ROOT
        head = a.head or "HEAD"
        git(repo, "rev-parse", "--verify", "-q", f"{head}^{{commit}}")  # 読めないcommitなら、ここで止まる（終了コード2）
        at = subprocess.run(["git", "-C", str(repo), "merge-base", a.base, head], capture_output=True, text=True)
        base = at.stdout.strip() if at.returncode == 0 else "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # mainがまだない場所では、全てを調べる
        # 送るcommitを渡されたときは、commitだけを調べる。今のファイルは、別のブランチのものかもしれないため。足した行は、全てcommitの中にある
        out, _ = leaks(repo, base, [] if a.head else names(repo, "diff", "--name-only", "--diff-filter=d", base), head)
        bad = [x for x in out.splitlines() if x.startswith("要修正")]
        maybe = [x for x in out.splitlines() if x.startswith("確認") and ops.GUESSED in x]
        bad += authors(repo, base, head)
        print("\n".join([*bad, *maybe]) or "鍵も、本人の値も見つかりません")
        if maybe and not bad:
            print("形の決まった鍵は見つかりませんが、上の値が本物の鍵でないことを確かめてください。本物なら、pushせずに、CLAUDE.md の「鍵をcommitしてしまったとき」のとおりにします")
        return int(bool(bad))
    if a.action == "run":
        if a.files:
            try:
                return execute(plan([Path(f).resolve().relative_to(ops.ROOT.resolve()).as_posix() for f in a.files], records=False))
            except ValueError:
                raise ops.OpsError(f"このリポジトリの中のファイルを渡してください：{ops.ROOT}") from None
        if a.case or a.reply:
            if not (a.case and a.reply and a.business):
                raise ops.OpsError("--business、--case、--reply を全て渡してください")
            return execute([("問い合わせの回答", [sys.executable, str(S / "support/scripts/support.py"), "reply", "--business", a.business, "--case", a.case, "--reply", a.reply])])
        base = git(ops.ROOT, "merge-base", a.base, "HEAD")[0]
        changed = lambda repo, base: names(repo, "diff", "--name-only", "--diff-filter=d", base) + names(repo, "ls-files", "--others", "--exclude-standard")  # noqa: E731
        files = changed(ops.ROOT, base)
        jobs, checked = plan(files), [("鍵と個人情報", leaks(ops.ROOT, base, files))]
        if a.repo:
            repo = Path(a.repo).resolve()
            there = git(repo, "merge-base", a.base, "HEAD")[0]
            moved = changed(repo, there)
            if repo == ops.CODE.resolve() != ops.ROOT.resolve():  # 指示書のリポジトリ。商品のコードの検査ではなく、指示書の検査とテストを動かす
                checked.append(("鍵と個人情報（指示書のリポジトリ）", leaks(repo, there, moved)))
                jobs += [j for j in plan(moved, records=False) if j[0] not in dict(jobs)]
                gone = names(repo, "diff", "--name-only", "--diff-filter=D", there) + names(ops.ROOT, "diff", "--name-only", "--diff-filter=D", base)
                return execute(jobs + [(f"消したファイル：{f}", []) for f in gone], checked)
            checked.append(("鍵と個人情報（事業のリポジトリ）", leaks(repo, there, moved)))
            v, design = str(S / "build/scripts/verify.py"), str(S / "product-design/scripts/design.py")
            jobs += [("コードの検査", [sys.executable, v, "run", "--repo", str(repo)]), ("コードの差分", [sys.executable, v, "diff", "--repo", str(repo), "--base", a.base])]
            if (repo / "docs").is_dir():
                jobs.append(("設計書", [sys.executable, design, "check", "--docs", str(repo / "docs")]))
        gone = names(ops.ROOT, "diff", "--name-only", "--diff-filter=D", base)
        return execute(jobs + [(f"消したファイル：{f}", []) for f in gone], checked)
    if not a.input:
        raise ops.OpsError("--input を渡してください")
    d, pb = ops.load(a.input), ops.Problems()
    verdict(d, pb)
    if not pb.errors:
        print(show(d))
    return pb.finish("判定の決まりに合っています")


if __name__ == "__main__":
    ops.run(main)
