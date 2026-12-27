"""PRを作り、検品とCEOが確かめた中身から変わっていないときだけマージする。

  create --id ID --title 題名 --body 本文.md      検査を通してからPRを作る
  update --id ID --number 番号 --body 本文.md     PRの本文を、今の差分全体の説明に書き直す
  check  --id ID --number 番号                    マージせずに、同じ条件を全て調べる。本人がマージするPRで、「決定」にしてpushした後と、本人がマージした後に使う
  merge  --id ID --number 番号                    条件が全てそろったときだけマージする
  restart --id ID --title 説明文                  鍵をcommitしてしまったときに、今の中身だけを、最新のmainの上の1つのcommitにした新しいブランチを作る

ほかのリポジトリのPRには --repo 場所 を付ける。記録を先にcommitしてpushしておく。
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[3] / "lib"), str(Path(__file__).resolve().parent)]
import ops  # noqa: E402
import record  # noqa: E402

# AIが自分の決まりを緩めないように、本人だけがマージするもの
OWNER_ONLY = re.compile(r"^(README\.md$|LICENSE$|\.operation-data$|\.noreply-only$|\.github/|project/|tests/|template/|records/page\.json$)|(^|/)(CLAUDE(\.local)?\.md$|AGENTS\.md$|\.mcp\.json$|\.claude/|conftest\.py$|(?:pytest|tox)\.ini$|setup\.cfg$|pyproject\.toml$)")
SECTIONS = ["変更前", "変更後", "理由", "確かめたこと"]


def gh(*args: str):
    r = subprocess.run(["gh", "api", *args], capture_output=True, text=True)
    if r.returncode:
        raise ops.OpsError(f"GitHubへの操作が失敗しました：{(r.stderr or r.stdout).strip()[:400]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def repo_name(cwd: Path) -> str:
    m = re.search(r"[/:]([^/:]+/[^/]+?)(?:\.git)?/?$", record.git(cwd, "remote", "get-url", "origin"))
    if not m:
        raise ops.OpsError("origin のアドレスから、リポジトリの名前が分かりません")
    return m.group(1).lower()  # GitHubは大文字と小文字を区別しないため、そろえて比べる


def body_of(path: str) -> str:
    text = ops.read(path)
    parts = dict(re.findall(r"(?ms)^#+ ([^\n]+)\n(.*?)(?=^#+ (?:変更前|変更後|理由|確かめたこと)|\Z)", text))
    lack = [s for s in SECTIONS if len("".join(parts.get(s, "").split())) < 10]
    if lack:
        raise ops.OpsError(f"PRの本文に、見出しか中身がありません：{'、'.join(lack)}")
    clean("PRの本文", text)
    return text


def clean(where: str, text: str) -> None:
    """GitHubに残る文に、鍵と個人情報がないかを調べる。"""
    if ops.find_secrets(text):
        raise ops.OpsError(f"{where}に鍵が書かれています")
    if mine := ops.find_owner(text):
        raise ops.OpsError(f"{where}に、本人の{'、'.join(mine)}の値が書かれています。GitHubに残るため、値を書かないでください")
    if got := [*([ops.GUESSED] if ops.guess_secrets(text) else []), *sorted({n for n, _ in ops.find_personal(text)})]:
        print(f"確認　{where}に、{'、'.join(got)}らしい文字があります。残してよいもの（公開の窓口、見本）でなければ、消してください")


def names(files: list[dict]) -> list[str]:
    """名前を変えたファイルは、前の名前も含める。前の名前を見ないと、守るファイルを移すことで外せるため。"""
    return sorted({n for f in files for n in (f["filename"], f.get("previous_filename")) if n})


# 承認を受けて実行した事実の記録。前の行を変えずに足しただけなら、承認の後の変更に数えない
DONE = re.compile(r"business/(?:refused|[a-z0-9-]+/(?:marketing/(?:posted|results)|sales/sent|support/log|released))\.json")


def entry(root: Path, ref: str, name: str) -> str:
    """ファイルの種類と中身の印。種類も比べるのは、実行できるようにする変更や、リンクへの差し替えも見つけるため。"""
    return record.git(root, "ls-tree", ref, "--", name).split("\t")[0]


def data(root: Path, ref: str, name: str):
    r = subprocess.run(["git", "-C", str(root), "show", f"{ref}:{name}"], capture_output=True)  # 画像などもあるため、文字としては読まない
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:  # JSONでないもの。UTF-8でないものも含む
        return None


def only_done(name: str, old, new) -> bool:
    """実行した事実を足しただけの変更か。公開した日は、まだないときに1回だけ。商品の事実は、公開を待っていたものを今の事実に移しただけか、元に戻しただけのとき。"""
    if DONE.fullmatch(name):
        return isinstance(new, list) and new[:len(old or [])] == (old or [])
    if re.fullmatch(r"business/[a-z0-9-]+/started\.json", name):
        return old is None and new is not None
    if re.fullmatch(r"business/[a-z0-9-]+/product\.json", name):
        if not isinstance(old, dict) or not isinstance(new, dict):
            return False
        return "next" in old and new == ops.released(old, new.get("checked", "")) or "before" in old and new == ops.unreleased(old)
    return False


def decided_here(rid: str, name: str, old, new, repo: Path, main: str) -> None:
    """公開したという事実は、公開してよいと本人が答えた記録のidだけで残せる。元に戻したことと、送ったものの記録は止めない。止めると、事実が残らないため。"""
    m = re.fullmatch(r"business/([a-z0-9-]+)/(started|product|released)\.json", name)
    if not m or m.group(2) == "product" and ("next" not in (old or {}) or "before" in old and new == ops.unreleased(old)):
        return
    plan, about = ("validation", "需要を確かめる計画") if m.group(2) == "started" else ("release", "公開")
    target = f"business/{m.group(1)}/{plan}.json"
    if m.group(2) == "product" and (new or {}).get("stage") == "手作業で提供中":  # 作る前に売ってみる段階。案内の文に、本人が進めると答えている
        plan, about, target = "invite", "需要の確認の後", f"business/{m.group(1)}/invite.txt"
    asked = plan_of(repo, main, rid, f"business/{m.group(1)}/{plan}.json")
    # 公開の記録は、足した行を1つずつ調べる。元に戻した行は調べない。公開し、戻し、公開し直した3行を、1つのPRで残せるようにする
    rows = [x for x in (new or [])[len(old or []):] if not x.get("rolled_back")] if m.group(2) == "released" else [new or {}]
    if m.group(2) == "released":
        live = [x.get("owner_record") for x in ops.effective(new or [])]
        if any(a == b == rid for a, b in zip(live, live[1:])):  # 元に戻さずに、同じ答えで2回公開した形
            raise ops.OpsError(f"{name} に、記録「{rid}」の公開が、元に戻したという行を挟まずに2つ続いています。1回の答えで公開できるのは、1回だけです")
    for x in rows:
        if m.group(2) == "released" and ({k: x.get(k) for k in ("owner_record", "goals", "decide_by")} != {k: asked.get(k) for k in ("owner_record", "goals", "decide_by")} or not str(x.get("date", "")) <= ops.today().isoformat()):
            raise ops.OpsError(f"{name} に足した行の目標、続けるかを決める日、記録のidが、本人が答えた公開の計画（記録「{rid}」のときの release.json）と違うか、公開した日が今日より後です。release.py apply が書いたままにしてください。別の記録の公開なら、その記録のidのPRに分けてください")
        day = str(x.get("date" if m.group(2) != "product" else "checked", ""))
        if asked.get("owner_record") != rid or ops.owner_state(rid, about, target)[0] != "決まった" and not was_decided(rid, about, target, day):
            raise ops.OpsError(f"{name} は、「{about}」に本人が進めると答えた記録のidでマージしてください")


def plan_of(repo: Path, main: str, rid: str, name: str) -> dict:
    """記録 rid の質問の対象だったときの、計画の中身。mainの計画が、もう次の公開のものに替わっていても、前の公開の事実を残せるようにする。"""
    for at in record.git(repo, "log", "--format=%H", main, "--", name).split():
        if isinstance(d := data(repo, at, name), dict) and d.get("owner_record") == rid:
            return d
    return {}


def was_decided(rid: str, about: str, target: str, day: str) -> bool:
    """実行した日（day）に、本人の「進める」の答えが有効だったか。実行した後に本人が取り消しても、実行したという事実は残せるようにする。"""
    f = record.path(rid)
    hits = [s for s in steps_of(ops.load(f) if f.is_file() else None) if s.get("who") == "本人" and s.get("res") == "答え" and s.get("about") == about and s.get("target") == target]
    go = [s["date"] for s in hits if s.get("go") and s.get("date")]
    return bool(go and day) and min(go) <= day and all(day <= s["date"] for s in hits if not s.get("go") and s.get("date", "") >= min(go))


def steps_of(d: dict | None) -> list:
    return ((d or {}).get("review") or {}).get("steps") or []


def same_record(old: dict, new: dict, who: str, after_answer: bool) -> bool:
    """承認の後の記録の変更が、結果を後ろに加えただけかを調べる。前の結果や答えの原文を書き換えていれば、違うと判断する。"""
    before, now = steps_of(old), steps_of(new)
    if now[:len(before)] != before:
        return False
    if who == "CEO" and [s["who"] for s in now[len(before):]] != ["CEO"]:
        return False
    free = {"review", "status"} | ({"result", "next"} if who == "検品" and after_answer else set())
    return {k: v for k, v in old.items() if k not in free} == {k: v for k, v in new.items() if k not in free}


def changed_after(root: Path, commit: str, main: str, head: str, rid: str | None = None, who: str = "", after_answer: bool = False, asked: frozenset = frozenset()) -> list[str]:
    """承認の後に変わったファイル。除くのは、mainから取り込んだもの、記録に結果を加えただけのもの、実行した事実を足しただけのもの。

    asked は、これから本人に送る質問の対象と、一緒に見せる画像と資料。mainから取り込んだ変更でも除かない。検品が見た中身と違うものについて、本人に聞くことになるため。
    """
    out, fork = [], record.git(root, "merge-base", commit, main)
    for f in filter(None, record.git(root, "diff", "--name-only", "--no-renames", "-z", commit, head).split("\0")):
        if f not in asked and entry(root, commit, f) == entry(root, fork, f) and entry(root, head, f) == entry(root, main, f):
            continue  # 承認のときは触っていなかったファイルが、mainの取り込みで変わった。承認した直しを消したり戻したりしたものは、ここに当たらない
        if not rid and f == ".verify-tests.json":
            continue  # テストの件数。同時に進む機能の数だけ変わり、マージの前の検査が数え直す
        old, new = data(root, commit, f), data(root, head, f)
        if rid and f == f"records/{rid}.json" and old and new and same_record(old, new, who, after_answer):
            continue
        if rid is not None and only_done(f, old, new):
            continue
        out.append(f)
    return out


def ready(rid: str, files: list[str], repo: Path, name: str, main: str, head: str = "HEAD", owner_ok: bool = False) -> None:
    """マージしてよいかを、記録、commit、変えたファイルから決める。"""
    here, pb, own = name == repo_name(ops.ROOT), ops.Problems(), f"records/{rid}.json"
    if here and repo.resolve() != ops.ROOT.resolve():
        raise ops.OpsError(f"記録のリポジトリのPRは、記録のある場所（{ops.ROOT}）から --repo を付けずにマージしてください")
    code = not here and repo.resolve() == ops.CODE.resolve()  # 指示書のリポジトリ。中身の全てが、AIの決まりかプログラム
    d = (data(repo, head, own) if here else None) or ops.load(record.path(rid))
    if d.get("sample") or (d.get("review") or {}).get("byOwner"):
        raise ops.OpsError("見本の記録と、本人と直接進めた記録では、マージできません")
    if not record.examine(d, rid, pb):
        raise ops.OpsError("記録に不備があります：" + " / ".join(pb.errors[:3]))
    if d["status"] == "作業中":
        raise ops.OpsError("記録のステータスが「作業中」のままです")
    if not owner_ok and (mine := files if code else [f for f in files if OWNER_ONLY.search(f)] if here else []):
        raise ops.OpsError(f"本人がマージするファイルを含むため、マージしません：{'、'.join(mine[:5])}")
    other = [f for f in files if re.fullmatch(r"records/[^/]+\.json", f) and f not in (own, "records/page.json")] if here else []
    if other:
        raise ops.OpsError(f"ほかの作業の記録が変わっています：{'、'.join(other[:5])}。記録は、その作業のidのPRだけで変えてください。本人の答えを書き換えられないようにするためです")
    if here and files and all(only_done(f, data(repo, main, f), data(repo, head, f)) for f in files):
        if data(repo, main, own) != d:  # ステータスは見ない。答えのない別の質問が残る記録でも、実行の後にCEOが中止した記録でも、行った事実は残す
            raise ops.OpsError("実行した事実だけのPRは、mainにある記録のidで、記録を変えずにマージしてください")
        for f in files:
            decided_here(rid, f, data(repo, main, f), data(repo, head, f), repo, main)
        return
    if here:
        for f in files:
            if only_done(f, data(repo, main, f), data(repo, head, f)):
                decided_here(rid, f, data(repo, main, f), data(repo, head, f), repo, main)
        for g in record.git(repo, "ls-tree", "--name-only", main, "records/").splitlines():
            r = data(repo, main, g) if g.endswith(".json") else None
            if not r or r.get("status") != "答え待ち" or g == own and d["status"] == "中止":  # このPRで中止する作業の対象は、消しても直してもよい。質問も一緒に閉じるため
                continue
            # このPRで本人の答えが付いた質問は除く。条件付きの答えと、条件のとおりに直した対象を、同じPRで出せるようにするため
            got = {(s.get("about"), s.get("target")) for s in steps_of(data(repo, head, g))[len(steps_of(r)):] if s.get("who") == "本人" and s.get("res") == "答え"}
            still = [q for q in ops.approval(r)["open"] if (q["about"], q["target"]) not in got]
            seen = {q["target"] for q in still} | ({f"records/images/{x['f']}" for x in r.get("images") or []} | {r.get("doc")} if still else set())
            if hit := sorted(x for x in seen & set(files) if x):
                raise ops.OpsError(f"本人の答えを待っている質問（記録 {g[8:-5]}）の対象か、質問と一緒に見せた画像か資料が変わっています：{'、'.join(hit)}。本人は、送ったときのものを見て答えます。元に戻してください。変えるなら、元の記録をCEOの「中止」で閉じ、新しい記録で聞き直します")
    if here and own not in files:
        raise ops.OpsError(f"このPRに {own} がありません。別の作業の承認では、マージできません")
    before = data(repo, main, own) if here else None
    if before:
        kept = steps_of(before)
        if steps_of(d)[:len(kept)] != kept:
            raise ops.OpsError("mainにある前の結果か、本人の答えが書き換えられています。元に戻してください")
        if before["status"] == "答え待ち":  # 答えを待っている間は、ステータスを変えなくても、送った質問を変えられない
            if lost := [q for q in ops.approval(before)["open"] if q not in (d.get("ask") or [])]:
                raise ops.OpsError(f"本人に送った質問「{lost[0]['decide'][:30]}」が、答えのないまま消えたか変わっています。元に戻してください。聞き直すなら、元の質問は変えずに、元の記録をCEOの「中止」で閉じ、新しい記録で聞きます")
        asked = {(q["about"], q["target"]): q for q in before.get("ask") or []}
        for s in steps_of(d)[len(kept):]:
            q = asked.get((s.get("about"), s.get("target")))
            if s["who"] == "本人" and s["res"] == "答え" and q and s.get("asked") != ops.ask_print(q):
                raise ops.OpsError(f"本人が答えた質問「{q['decide'][:30]}」の中身が、本人に送ったもの（mainの記録）と違います。元に戻してください")
    ok = ops.approval(d)
    others = [f for f in files if f != own and not only_done(f, data(repo, main, f), data(repo, head, f))] if here else files
    answer_only = ok["answer_at"] > ok["checked_at"]
    if d["status"] == "中止":
        if not here:
            raise ops.OpsError("中止した作業のPRは、マージせずに閉じてください")
        if others and not ok["checked"]:
            raise ops.OpsError(f"中止した作業で成果物を残すには、検品の承認が要ります。承認を受けるか、外してください：{'、'.join(others[:5])}")
        points = ["検品"] if others else []
    else:
        points = ["CEO", *(["検品"] if others or not answer_only else [])]
        if "検品" not in points and before and not same_record(before, d, "検品", True):
            raise ops.OpsError("答えを加えるだけのPRで、結論、次にすること、ステータスのほかが変わっています。元に戻すか、検品から受け直してください")
    for who in points:
        c = {k.lower(): v for k, v in ok["steps"][ok["ceo_at" if who == "CEO" else "checked_at"]].get("commits", {}).items()}.get(name)
        if not c or subprocess.run(["git", "-C", str(repo), "cat-file", "-e", f"{c}^{{commit}}"], capture_output=True).returncode:
            raise ops.OpsError(f"{who}が確かめたcommitが分かりません。" + ("" if here else "record.py review に --repo を付けて、") + f"もう一度{who}の承認を受けてください")
        shown = frozenset(x for q in ok["open"] for x in (q["target"], *(f"records/images/{i['f']}" for i in d.get("images") or []), d.get("doc")) if x) if here else frozenset()
        moved = changed_after(repo, c, main, head, rid if here else None, who, answer_only or d["status"] == "中止", shown)
        if moved:
            raise ops.OpsError(f"{who}の承認の後に中身が変わっています。担当の「修正」を加え、検品から受け直してください：{'、'.join(moved[:5])}")
    if not here and (record.git(ops.ROOT, "status", "--porcelain") or not record.git(ops.ROOT, "branch", "-r", "--contains", "HEAD")):
        raise ops.OpsError("記録のリポジトリの記録がpushされていません。先に記録をcommitしてpushしてください")


def after_merge(a, pr: dict, files: list[dict], cwd: Path, name: str) -> int:
    """本人がマージした後に、mainに入ったものが、承認したものと同じかを調べる。"""
    head, merged = pr["head"]["sha"], pr["merge_commit_sha"]
    record.git(cwd, "fetch", "-q", "origin", merged, head)
    ready(a.id, names(files), cwd, name, f"{merged}^1", head, owner_ok=True)
    if bad := [f for f in names(files) if entry(cwd, head, f) != entry(cwd, merged, f)]:
        raise ops.OpsError(f"mainに入った中身が、承認したものと違います。すぐにCEOへ報告してください：{'、'.join(bad[:5])}")
    print("マージされた中身は、検品とCEOが承認したものと同じです")
    return 0


def restart(a: argparse.Namespace, cwd: Path, branch: str) -> int:
    """鍵をcommitしてしまったときに、今の中身だけを、最新のmainの上の1つのcommitにした新しいブランチを作る。前のcommitは引き継がない。"""
    if not a.title:
        raise ops.OpsError("--title に、commitの説明文を渡してください")
    if branch != f"claude/{a.id}" and not re.fullmatch(re.escape(f"claude/{a.id}") + r"-\d+", branch):
        raise ops.OpsError(f"claude/{a.id} か、その後ろに番号の付いたブランチで実行してください")
    clean("commitの説明文", a.title)
    record.git(cwd, "fetch", "-q", "origin")
    if subprocess.run(["git", "-C", str(cwd), "merge", "-q", "--no-edit", "origin/main"], capture_output=True).returncode:
        subprocess.run(["git", "-C", str(cwd), "merge", "--abort"], capture_output=True)
        raise ops.OpsError("最新のmainと食い違いがあります。`git merge origin/main` で食い違いを直し、commitしてから、もう一度実行してください")
    used = [int(m.group(1)) for x in record.git(cwd, "branch", "-a", "--format=%(refname:short)").splitlines() if (m := re.fullmatch(r"(?:origin/)?" + re.escape(f"claude/{a.id}") + r"-(\d+)", x))]
    new = f"claude/{a.id}-{max([1, *used]) + 1}"
    at = record.git(cwd, "commit-tree", record.git(cwd, "rev-parse", "HEAD^{tree}"), "-p", "origin/main", "-m", a.title)
    record.git(cwd, "switch", "-q", "-c", new, at)
    keys = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "inspection/scripts/inspection.py"), "keys", "--repo", str(cwd)], capture_output=True, text=True)
    if keys.returncode:
        record.git(cwd, "switch", "-q", branch)
        record.git(cwd, "branch", "-q", "-D", new)
        raise ops.OpsError("今のファイルに、まだ鍵か本人の値が残っています。消してcommitしてから、もう一度実行してください\n" + keys.stdout.strip()[-1500:])
    pushed = subprocess.run(["git", "-C", str(cwd), "rev-parse", "-q", "--verify", f"origin/{branch}"], capture_output=True).returncode == 0
    record.git(cwd, "branch", "-q", "-D", branch)
    print(f"{new} を作りました。前のブランチ {branch} は、手元から消しました。検品から受け直してください")
    if pushed:
        print(f"確認　GitHubに {branch} が残っています。鍵がその中にあれば、ブランチを消しても読めることがあります。鍵を無効にすることと、GitHubの {branch} を消すことを、CEOに報告してください")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["create", "update", "check", "merge", "restart"])
    ap.add_argument("--id", required=True)
    ap.add_argument("--repo", default=str(ops.ROOT), help="PRを出すリポジトリの場所")
    ap.add_argument("--title")
    ap.add_argument("--body")
    ap.add_argument("--number", type=int)
    a = ap.parse_args()
    cwd = Path(record.git(Path(a.repo), "rev-parse", "--show-toplevel"))
    if record.git(cwd, "status", "--porcelain"):
        raise ops.OpsError("commitしていない変更があります")
    name, branch, head = repo_name(cwd), record.git(cwd, "branch", "--show-current"), record.git(cwd, "rev-parse", "HEAD")
    if a.action == "restart":  # 記録が書きかけでも動かす。鍵の入った履歴は、pushできず、作業を残せないため
        return restart(a, cwd, branch)
    pb = ops.Problems()
    record.examine(ops.load(record.path(a.id)), a.id, pb)
    if pb.errors:
        return pb.finish("")
    if a.action == "create":
        if not a.title or not a.body:
            raise ops.OpsError("--title と --body を渡してください")
        if branch in ("", "main", "master"):
            raise ops.OpsError("mainではなく、作業のブランチで実行してください")
        clean("PRの題名", a.title)
        body_of(a.body)
        keys = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[2] / "inspection/scripts/inspection.py"), "keys", "--repo", str(cwd)], capture_output=True, text=True)
        if keys.returncode:
            raise ops.OpsError("pushしていません。commitの中に、鍵か本人の値があります。使える鍵なら、無効にするよう本人へ伝えてください。その後、CLAUDE.md の「鍵をcommitしてしまったとき」のとおりに、ブランチを作り直してください\n" + keys.stdout.strip()[-1500:])
        record.git(cwd, "push", "-u", "origin", branch)
        default = gh(f"repos/{name}")["default_branch"]
        print(gh(f"repos/{name}/pulls", "-f", f"title={a.title}", "-f", f"head={branch}", "-f", f"base={default}", "-F", f"body=@{Path(a.body).resolve()}")["html_url"])
        return 0
    if not a.number:
        raise ops.OpsError("--number を渡してください")
    if a.action == "update":
        if not a.body:
            raise ops.OpsError("--body を渡してください")
        body_of(a.body)
        print(gh("-X", "PATCH", f"repos/{name}/pulls/{a.number}", "-F", f"body=@{Path(a.body).resolve()}")["html_url"])
        return 0
    pr = gh(f"repos/{name}/pulls/{a.number}")
    if pr.get("merged") and a.action == "merge":
        raise ops.OpsError("このPRは、すでにマージされています")
    if pr["head"]["sha"] != head and not pr.get("merged"):
        raise ops.OpsError("PRの最新のcommitと、手元のcommitが違います。pushするか、最新を取得してください")
    files = [x for page in range(1, pr["changed_files"] // 100 + 2) for x in gh(f"repos/{name}/pulls/{a.number}/files?per_page=100&page={page}")]
    if len(files) != pr["changed_files"]:
        raise ops.OpsError("変更したファイルの一覧を全て取得できませんでした")
    if pr.get("merged"):
        return after_merge(a, pr, files, cwd, name)
    main_ref = f"origin/{pr['base']['ref']}"
    record.git(cwd, "fetch", "-q", "origin")
    if record.git(cwd, "rev-list", "--count", f"HEAD..{main_ref}") != "0":
        raise ops.OpsError(f"{main_ref} に、まだ取り込んでいない変更があります。`git merge {main_ref}` で取り込み、検査を通してください。承認したファイルをmainの側でも変えていたら、検品から受け直します")
    ready(a.id, names(files), cwd, name, main_ref, owner_ok=a.action == "check")
    check = [sys.executable, str(Path(__file__).resolve().parents[2] / "inspection/scripts/inspection.py"), "run", "--base", main_ref, *(["--repo", str(cwd)] if name != repo_name(ops.ROOT) else [])]
    r = subprocess.run(check, capture_output=True, text=True)
    if r.returncode:
        raise ops.OpsError("機械の検査に通っていません。inspection.py run で内容を見てください：" + ops.line(r.stdout + r.stderr)[:400])
    if record.git(cwd, "status", "--porcelain"):
        raise ops.OpsError("検査で、commitしていない変更ができました（テストの件数の記録など）。commitしてpushし、もう一度実行してください")
    if a.action == "check":
        print("マージしてよい条件が全てそろっています" + ("。本人がマージするファイルを含むため、本人にマージを頼んでください" if cwd.resolve() == ops.CODE.resolve() != ops.ROOT.resolve() or name == repo_name(ops.ROOT) and any(OWNER_ONLY.search(f) for f in names(files)) else ""))
        return 0
    if pr.get("mergeable") is not True:
        raise ops.OpsError("mainと食い違いがあるか、GitHubがまだ確認中です。少し待ってからもう一度実行してください")
    record.git(cwd, "fetch", "-q", "origin")  # 検査が動いている間に、mainが進んでいないか
    if record.git(cwd, "rev-list", "--count", f"HEAD..{main_ref}") != "0":
        raise ops.OpsError(f"検査の間に、{main_ref} が進みました。`git merge {main_ref}` で取り込み、もう一度実行してください")
    print(gh("-X", "PUT", f"repos/{name}/pulls/{a.number}/merge", "-f", f"sha={head}")["message"])
    return 0


if __name__ == "__main__":
    ops.run(main)
