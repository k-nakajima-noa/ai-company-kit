"""記録のリポジトリに、最初に置くファイルを置く。

  init [--repo 場所]    印のファイル、CLAUDE.md、records/、business/、knowledge/ を置く。すでにあるファイルは変えない

置くファイルは、このプラグインの template/ にある。ほかのスクリプトは、印のファイルのある場所でしか動かないため、このスクリプトだけは、印がなくても動く。
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[3] / "template"
MARK = ".operation-data"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["init"])
    ap.add_argument("--repo", default=".", help="記録のリポジトリの場所。省くと、今いるリポジトリ")
    a = ap.parse_args()
    r = subprocess.run(["git", "-C", a.repo, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if r.returncode:
        print(f"入力の誤り：gitのリポジトリの中で動かすか、--repo に、記録のリポジトリの場所を渡してください：{a.repo}", file=sys.stderr)
        return 2
    root = Path(r.stdout.strip())
    if (root / MARK).is_file():
        print(f"入力の誤り：このリポジトリには、もう印のファイル（{MARK}）があります。最初の設定は済んでいます：{root}", file=sys.stderr)
        return 2
    if (root / "skills").is_dir() and (root / "template" / MARK).is_file():
        print("入力の誤り：ここは、プラグインのリポジトリです。記録のリポジトリの中で動かしてください", file=sys.stderr)
        return 2
    made, kept = [], []
    for src in sorted(p for p in TEMPLATE.rglob("*") if p.is_file()):
        rel = src.relative_to(TEMPLATE)
        if rel.parts[0] == "dist" or "__pycache__" in rel.parts:  # 検査やテストが作った、その場だけのファイル
            continue
        to = root / rel
        if to.exists():
            kept.append(rel.as_posix())
            continue
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, to)
        made.append(rel.as_posix())
    print("置いたファイル：\n" + "\n".join(f"- {x}" for x in made))
    if kept:
        print("すでにあったため、変えなかったファイル：\n" + "\n".join(f"- {x}" for x in kept))
    print("続けて、work-record のスキルの「最初の設定」の3から行ってください")
    return 0


if __name__ == "__main__":
    sys.exit(main())
