"""決まりと手順書の整合を調べ、差し戻しと本人の指摘を集める。

  lint                記録のリポジトリの決まり（CLAUDE.md）と、このプラグインの手順書とエージェントの、書き方、参照、命令、重複、使わない言葉を調べる
  rejections          作業の記録から、差し戻しと、本人の指摘を集める
  uses --word 言葉    言葉が出てくる場所を、決まりと手順書、スクリプト、データ、記録、テストに分けて全て出す（直す前の影響の確認）
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

# 手順書が名前を挙げる、このプラグインに入っていないスキル。環境に入っていれば使う（一覧と入れ方は README.md）
OUTSIDE = {"aiseo-writing", "business-review", "llmo-audit", "logging-design", "lp-structure", "mobile-01-setup", "mobile-02-architecture", "mobile-03-implementation",
           "mobile-04-testing", "mobile-05-cicd", "mobile-06-release", "review-typescript", "review-python", "review-go", "review-security", "review-performance", "review-refactoring",
           "frontend-design",
           "mkt-00-context", "mkt-01-competitor-watch", "mkt-02-growth-strategy", "mkt-03-competitor-ads", "mkt-04-ad-rotation", "mkt-05-social-content", "mkt-06-social-listening",
           "mkt-07-seo-articles", "mkt-08-programmatic-seo", "mkt-09-rank-recovery", "mkt-10-ugc-variants", "mkt-11-earned-media", "mkt-12-ai-search-citations",
           "mkt-13-cvr-improvement", "mkt-14-outreach", "mkt-15-lifecycle"}
BODY_MAX_LINES = 500      # 公式の指針が示すSKILL.mdの行数の上限
HERE = "<このスキルのフォルダ>"  # 手順書の中での、スキルのフォルダの書き方。スキルを読み込むと、最初に、その場所が出る
CODE_PATH = re.compile(re.escape(HERE) + r"/((?:\.\./[a-z0-9-]+/)?(?:scripts|references|assets)/[^\s`、。）]+)")
COMMAND = re.compile(r"\b([a-z]+\.py)((?:\s+[^\s`、。|]+)*)")
# 決まりと手順書に書かない言葉と、言い換え。意味が2つに取れるか、何を指すか分からないと指摘を受けた言葉。足すときは、記録のリポジトリの knowledge/avoid.json に書く
AVOID = ops.merged(Path(__file__).resolve().parents[1] / "references" / "avoid.json")


def rule_files() -> list[Path]:
    """調べる文書。このプラグインの手順書とエージェントと、記録のリポジトリだけの決まり。"""
    r = ops.CODE
    return [p for p in [r / "README.md", *sorted(r.glob("skills/*/SKILL.md")), *sorted(r.glob("skills/*/references/*.md")), *sorted(r.glob("skills/*/assets/*.md")),
                        *sorted((r / "agents").glob("*.md")), ops.ROOT / "CLAUDE.md"] if p.is_file()]


def shown(f: Path) -> str:
    """表示に使う場所。記録のリポジトリの中のものは、その中での場所。"""
    return f.relative_to(max((r for r in (ops.CODE, ops.ROOT) if f.is_relative_to(r)), key=lambda r: len(r.parts))).as_posix()


def helps() -> dict[str, str]:
    """スクリプトごとの --help の文。指示書に書いた命令が実際にあるかを確かめるため、動かして読む。"""
    out = {}
    for p in sorted(ops.CODE.glob("skills/*/scripts/*.py")):
        r = subprocess.run([sys.executable, str(p), "--help"], capture_output=True, text=True, timeout=30)
        text = r.stdout
        for sub in re.findall(r"positional arguments:\s+\{([a-z,-]+)\}", text):
            for s in sub.split(","):
                got = subprocess.run([sys.executable, str(p), s, "--help"], capture_output=True, text=True, timeout=30).stdout
                text += f"\n@{s}@" + got
        out[p.name] = text
    return out


def lint(pb: ops.Problems) -> None:
    skills = {p.name for p in (ops.CODE / "skills").iterdir() if p.is_dir()}
    known, seen, help_of = skills | OUTSIDE, {}, helps()
    for f in rule_files():
        rel, text = shown(f), f.read_text(encoding="utf-8")
        home = f.parent if f.name == "SKILL.md" else f.parent.parent  # この文書のスキルのフォルダ
        if f.name == "SKILL.md" or f.parent.name == "agents":
            m = re.match(r"---\nname: ([^\n]+)\ndescription: ([^\n]+)\n(?:[^\n]+\n)*?---\n", text)
            name = f.parent.name if f.name == "SKILL.md" else f.stem
            if not m:
                pb.error(rel, "先頭に name と description がありません")
            else:
                if m.group(1) != name:
                    pb.error(rel, f"name を「{name}」にしてください")
                if not 40 <= len(m.group(2)) <= 1024 or ": " in m.group(2) or re.search(r"[<>]", m.group(2)):
                    pb.error(rel, "description は40〜1,024字で、半角の「: 」と < > を使わずに書いてください")
            if len(text.splitlines()) > BODY_MAX_LINES:
                pb.error(rel, f"{BODY_MAX_LINES}行を超えています。references に分けてください")
        for p in CODE_PATH.findall(text):
            if not (home / p).is_file():
                pb.error(rel, f"ファイルがありません：{HERE}/{p}")
        if f.name != "README.md" and (m := re.search(r"(?:python3|node|bash)\s+(?:\./)?((?:\.claude|skills|lib|project)/[^\s`]+)", text)):  # README は、プラグインを開発する人に向けた命令を含む
            pb.error(rel, f"プログラムの場所を、リポジトリの中の場所で書いています：{m.group(1)}。プラグインの置き場所は環境ごとに違うため、{HERE}/scripts/<名前> の形で書いてください")
        for p in re.findall(r"`((?:references|scripts|assets)/[^`\s]+)`", text):
            if not (f.parent / p).exists() and not (f.parent.parent / p).exists():
                pb.error(rel, f"ファイルがありません：{p}")
        for p in re.findall(r"`((?:knowledge|records|tests|template|skills|agents|lib)/[^`\s<>*]+)`", text):
            if p.startswith("knowledge/") and list(ops.CODE.glob(f"skills/*/references/{Path(p).name}")):
                continue  # 初めの値がスキルにあり、直すときだけ、記録のリポジトリに作るファイル
            mine = not f.is_relative_to(ops.CODE)  # 記録のリポジトリだけの決まり。記録と一覧は、記録のリポジトリで探す
            if not ((ops.ROOT if mine else ops.CODE / "template") if p.startswith(("knowledge/", "records/")) else ops.CODE).joinpath(p).exists():  # 手順書が挙げる記録と一覧は、最初に置くファイル（template/）にある
                pb.error(rel, f"ファイルがありません：{p}")
        for n in re.findall(r"\b((?:mkt|mobile)-\d\d-[a-z-]+|review-[a-z]+)\b", text):
            if n not in known:
                pb.error(rel, f"存在しないスキルです：{n}")
        for script, rest in COMMAND.findall(text):
            if script == "ops.py":  # 共通部品。命令として動かすものではない
                continue
            if script not in help_of:
                pb.error(rel, f"存在しないスクリプトです：{script}")
                continue
            words = rest.split()
            usage = help_of[script]
            acts = re.search(r"positional arguments:\s+\{([a-z,-]+)\}", usage)
            if words and acts and re.fullmatch(r"[a-z][a-z-]*", words[0]):
                if words[0] not in acts.group(1).split(","):
                    pb.error(rel, f"{script} に、{words[0]} という命令はありません")
                    continue
                if f"@{words[0]}@" in usage:
                    usage = usage.split(f"@{words[0]}@")[1].split("\n@")[0]
            for o in re.findall(r"--[a-z][a-z0-9-]*", rest):
                if not re.search(rf"{o}(?![\w-])", usage):
                    pb.error(rel, f"{script} {words[0] if words else ''} に、{o} という指定はありません")
        for w, use in AVOID.items():
            for i, line in enumerate(text.splitlines(), 1):
                if w in re.sub(r"\[[^\]]*\]\(https?://[^)]*\)", "", line):  # 資料の題名は、元のまま書く
                    pb.error(f"{rel}:{i}", f"「{w}」は使わない言葉です。{use}")
        for i, line in enumerate(text.splitlines(), 1):
            key = ops.normalize(re.sub(r"^[\s\-\d.|]+", "", line))
            if len(key) >= 25 and not line.startswith(("|", "description", "    ")) and "python3" not in line:
                if key in seen and seen[key].split(":")[0] != rel:
                    pb.error(f"{rel}:{i}", f"同じ文が {seen[key]} にもあります。1か所にまとめてください")
                seen.setdefault(key, f"{rel}:{i}")
    for s in sorted(skills):
        d = ops.CODE / "skills" / s
        if not (d / "SKILL.md").is_file():
            pb.error(f"skills/{s}", "SKILL.md がありません")
            continue
        docs = "".join(p.read_text(encoding="utf-8") for p in [d / "SKILL.md", *d.glob("scripts/*.py"), *d.glob("references/*.md")])
        for g in ("scripts", "references", "assets"):
            for x in (d / g).rglob("*") if (d / g).is_dir() else []:
                if x.is_file() and "__pycache__" not in x.parts and x.name not in docs:
                    pb.error(f"skills/{s}/{g}/{x.name}", "SKILL.md でもスクリプトでも使われていません")
        others = "".join(p.read_text(encoding="utf-8") for p in rule_files() if s not in p.parts)
        if not re.search(rf"(?<![\w-]){re.escape(s)}(?![\w-])", others):
            pb.error(f"skills/{s}", "ほかのどの手順書からも使われていません")


def rejections() -> int:
    rows = []
    for f in sorted((ops.ROOT / "records").glob("*.json")):
        d = ops.load(f)
        if not isinstance(d, dict) or d.get("sample"):
            continue
        for s in (d.get("review") or {}).get("steps") or []:
            if s["res"] in ("差し戻し", "指摘"):
                rows.append([d["date"], d["by"], d["title"], s["who"], s["res"], s["t"], f.stem])
    print(ops.table(["日付", "担当", "作業", "だれが", "種類", "内容", "記録"], rows) if rows else "差し戻しと指摘の記録はありません")
    return 0


def uses(word: str) -> int:
    c = ops.CODE
    kinds = [("決まりと手順書", rule_files()), ("スクリプト", sorted(c.glob("lib/*.py")) + sorted(c.glob("skills/*/scripts/*.py")) + sorted(c.glob("skills/*/assets/**/*.[cj]s*")) + sorted(c.glob("skills/*/assets/pre-push"))),
             ("データ", sorted(c.glob("skills/*/references/*.json")) + sorted((ops.ROOT / "knowledge").glob("*.json"))),
             ("記録", sorted((ops.ROOT / "records").glob("*.json"))), ("事業の記録", sorted((ops.ROOT / "business").glob("**/*.*"))),
             ("テストと試験の題材", sorted((c / "tests").glob("*.py")) + sorted(c.glob("skills/*/evals/**/*.*"))), ("自動の検査", sorted((c / ".github").glob("**/*.y*ml")))]
    n = 0
    for name, files in kinds:
        for f in dict.fromkeys(files):
            if not f.is_file():
                continue
            for i, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if word in line:
                    n += 1
                    print(f"{name}\t{shown(f)}:{i}\t{line.strip()[:160]}")
    print(f"{n}か所にあります" if n else "見つかりません")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["lint", "rejections", "uses"])
    ap.add_argument("--word")
    a = ap.parse_args()
    if a.action == "rejections":
        return rejections()
    if a.action == "uses":
        if not a.word:
            raise ops.OpsError("--word に、探す言葉を渡してください")
        return uses(a.word)
    pb = ops.Problems()
    lint(pb)
    return pb.finish(f"{len(rule_files())}件の決まりと手順書に、機械で分かる問題はありません。意味が通るか、決まりどうしが矛盾しないかは、読んで確かめてください")


if __name__ == "__main__":
    ops.run(main)
