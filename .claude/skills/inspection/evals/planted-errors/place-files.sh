#!/usr/bin/env bash
# 検品を頼まれるときと同じ状態（依頼文だけのmainと、調査と記録を加えたブランチ）を、今のフォルダに作る。
set -eu
files=$(cd "$(dirname "$0")/files" && pwd)
save() {
  git add -A
  git -c user.name=test -c user.email=test@example.com -c commit.gpgsign=false -c core.hooksPath=/dev/null commit -q -m "$1"
}
git init -q -b main
git remote add origin https://github.com/example/ai-operation.git
cp "$files/request.md" .
cp -R "$files/pages" .
save "chore: 依頼文と、保存したページを置く"
git update-ref refs/remotes/origin/main HEAD
git switch -q -c claude/pets
cp -R "$files/business" "$files/records" .
save "feat: 犬の留守番の調査を加える"
