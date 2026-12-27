#!/bin/bash
# mainへの直接pushを止める。失敗したら、止まっていないことに気づけるよう、エラーで終える
set -e
mkdir -p /usr/local/share/githooks
cat > /usr/local/share/githooks/pre-push <<'HOOK'
#!/bin/sh
# 鍵か本人の値の入ったcommitと、公開するリポジトリへの、名義を隠していないcommitを送らない。送った後では、GitHubの履歴に残る
top=$(git rev-parse --show-toplevel 2>/dev/null)
tool=""
for d in "$top" "$top"/../*/; do
  if [ -n "$top" ] && [ -f "$d/.claude/skills/inspection/scripts/inspection.py" ]; then
    tool="$d/.claude/skills/inspection/scripts/inspection.py"
    break
  fi
done
while read -r local_ref local_sha remote_ref remote_sha; do
  case "$remote_ref" in
    refs/heads/main|refs/heads/master)
      echo "mainへの直接pushはできません。PRを作ってください。" >&2
      exit 1 ;;
  esac
  case "$local_sha" in
    *[!0]*) ;;
    *) continue ;;  # ブランチを消すpush。送るcommitがない
  esac
  if [ -n "$tool" ]; then
    # 今いるブランチではなく、送るcommitを調べる
    python3 "$tool" keys --repo "$top" --head "$local_sha" >&2 </dev/null
    code=$?
    if [ "$code" -eq 1 ]; then
      echo "commitの中に、鍵か本人の値があります。または、公開するリポジトリへ送るcommitの名義が、隠す用のアドレスではありません。上の文を見てください。pushを止めました。" >&2
      exit 1
    elif [ "$code" -ne 0 ]; then
      echo "commitを調べられませんでした。鍵が見つかったわけではありません。上の文の原因を直すまで、pushを止めます。" >&2
      exit 1
    fi
  fi
done
exit 0
HOOK
chmod 755 /usr/local/share/githooks/pre-push
git config --system core.hooksPath /usr/local/share/githooks
