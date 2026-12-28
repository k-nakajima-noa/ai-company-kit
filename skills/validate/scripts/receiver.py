"""受け取りのプログラム（Cloudflare Workers）の鍵を入れ、記録と、登録した人の一覧を取り出す。鍵の値は、画面にもファイルにも出さない。

  key     --account アカウントのID --script Workerの名前                     HASH_KEY に無作為な値を入れる。もう入っていれば止まる
  fetch   --account … --script … --url https://受け取り先 --what events --business 事業    記録（events）か、登録した人の一覧（signups）を dist/事業/ に取り出す
  invited --account … --script … --url https://受け取り先 --emails 送り終えた人.txt        案内を送り終えた人に、印を付ける

ADMIN_TOKEN は、fetch と invited のたびに新しい値を入れ直し、同じ実行の中だけで使う。値を残さないため。
Cloudflare のAPIに付ける鍵は、環境の設定（Network secrets）が api.cloudflare.com への要求に付ける。このスクリプトは持たない。
Cloudflare のAPIの形は、公式の資料（https://developers.cloudflare.com/api/resources/workers/subresources/scripts/subresources/secrets/）のとおりに書いた。
"""

import argparse
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

API = "https://api.cloudflare.com/client/v4"
WAIT, TRIES = 2, 15  # 入れた鍵が受け取り先に届くまで、2秒おきに15回まで待つ
WHAT = {"events": "time,visitor,event,source,user_agent", "signups": "email"}


def quoted(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def call(method: str, url: str, *, bearer: str = "", body: dict | None = None) -> tuple[int, str]:
    """curl で送る。鍵と本文は、命令の引数ではなく標準入力で渡す。引数は、ほかのプログラムから見えるため。"""
    cfg = [f"url = {quoted(url)}", f"request = {quoted(method)}", "silent", "show-error", "max-time = 60", 'write-out = "\\n%{http_code}"']
    if bearer:
        cfg.append(f"header = {quoted('Authorization: Bearer ' + bearer)}")
    if body is not None:
        cfg += [f"header = {quoted('Content-Type: application/json')}", f"data = {quoted(json.dumps(body, ensure_ascii=False))}"]
    r = subprocess.run(["curl", "--config", "-"], input="\n".join(cfg), capture_output=True, text=True)
    if r.returncode:
        raise ops.OpsError(f"つながりませんでした（{url.split('/')[2]}）。このサイトが許可されているかを確かめてください：{hide(r.stderr, bearer)[:300]}")
    text, _, code = r.stdout.rpartition("\n")
    return int(code), text


def hide(text: str, *values: str) -> str:
    for v in values:
        if v:
            text = text.replace(v, "［鍵］")
    return ops.line(text)


def cloudflare(method: str, a: argparse.Namespace, body: dict | None = None) -> list:
    code, text = call(method, f"{API}/accounts/{a.account}/workers/scripts/{a.script}/secrets", body=body)
    try:
        d = json.loads(text)
    except json.JSONDecodeError:
        d = {}
    if code != 200 or not d.get("success"):
        raise ops.OpsError(f"Cloudflare のAPIが断りました（{code}）。アカウントのID、Workerの名前、鍵の権限（Workers Scripts Write）を確かめてください：{hide(text, (body or {}).get('text', ''))[:300]}")
    return d.get("result") or []


def put(a: argparse.Namespace, name: str) -> str:
    value = secrets.token_hex(32)
    cloudflare("PUT", a, {"name": name, "text": value, "type": "secret_text"})
    return value


def inside(a: argparse.Namespace, method: str, path: str, body: dict | None = None) -> str:
    """ADMIN_TOKEN を入れ直し、その値で受け取り先に送る。"""
    token = put(a, "ADMIN_TOKEN")
    for _ in range(TRIES):
        code, text = call(method, a.url.rstrip("/") + path, bearer=token, body=body)
        if code != 401:
            break
        time.sleep(WAIT)  # 入れた鍵が、まだ届いていない
    if code != 200:
        raise ops.OpsError(f"受け取り先が断りました（{code}）：{hide(text, token)[:300]}")
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["key", "fetch", "invited"])
    ap.add_argument("--account", required=True, help="Cloudflare のアカウントのID（32文字）")
    ap.add_argument("--script", required=True, help="Workerの名前")
    ap.add_argument("--url", help="受け取り先のアドレス")
    ap.add_argument("--what", choices=sorted(WHAT))
    ap.add_argument("--business")
    ap.add_argument("--emails", help="送り終えた人のメールアドレスを、1行に1つ書いたファイル（dist/ の下）")
    a = ap.parse_args()
    if not re.fullmatch(r"[0-9a-f]{32}", a.account) or not re.fullmatch(r"[A-Za-z0-9_-]{1,63}", a.script):
        raise ops.OpsError("--account は32文字のID、--script はWorkerの名前（英数字、「-」「_」）で渡してください")
    if a.action == "key":
        if any(x.get("name") == "HASH_KEY" for x in cloudflare("GET", a)):
            raise ops.OpsError("HASH_KEY は、もう入っています。入れ直すと、同じ場所からの送信の数え方が途中で変わるため、入れ直しません")
        put(a, "HASH_KEY")
        print("HASH_KEY を入れました。値は、どこにも残していません")
        return 0
    if not (a.url or "").startswith("https://"):
        raise ops.OpsError("--url に、受け取り先のアドレスを https:// から渡してください")
    if a.action == "fetch":
        if not a.what or not re.fullmatch(r"[a-z0-9-]+", a.business or ""):
            raise ops.OpsError("--what に events か signups を、--business に事業の名前を渡してください")
        text = inside(a, "GET", f"/v1/{a.what}")
        if not text.lstrip("\ufeff").startswith(WHAT[a.what]):
            raise ops.OpsError(f"返ってきたものが、{a.what} のCSVではありません。受け取り先のアドレスを確かめてください")
        out = ops.ROOT / "dist" / a.business / f"{a.what}.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        print(f"取り出しました：{out}（{max(len(text.strip().splitlines()) - 1, 0)}行）" + ("。使い終えたら消してください" if a.what == "signups" else ""))
        return 0
    p = Path(a.emails or "").resolve()
    if not a.emails or not p.is_file() or (ops.ROOT / "dist").resolve() not in p.parents:
        raise ops.OpsError("--emails に、dist/ の下のファイルを渡してください。メールアドレスを、リポジトリに入るところへ置かないためです")
    emails = [x.strip() for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    if not emails:
        raise ops.OpsError("送り終えた人が、1人も書かれていません")
    try:
        count = json.loads(inside(a, "POST", "/v1/signups/invited", {"emails": emails})).get("count")
    except json.JSONDecodeError:
        count = None
    if count != len(emails):
        raise ops.OpsError(f"印が付いたのは{count}人で、送り終えた{len(emails)}人と違います。一覧にないメールアドレスがないかを確かめてください")
    print(f"{count}人に、案内済みの印を付けました")
    return 0


if __name__ == "__main__":
    ops.run(main)
