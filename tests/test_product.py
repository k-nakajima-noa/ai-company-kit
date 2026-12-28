"""設計、開発、公開。"""
import http.server
import re
import sys
import threading

import pytest
from conftest import git, load
from test_manage import legal

D, B, P, L = "product-design/scripts/design.py", "build/scripts/verify.py", "release/scripts/release.py", "legal/scripts/legal.py"

DESIGN = """# 予約 設計書

# 1. 処理の一覧

| 番号 | 処理名 | 実行者 | 実行タイミング | API | 要件 |
|---|---|---|---|---|---|
| 3.1 | 予約を取り消す | USER | 取り消しを押したとき | cancelReservation | 1.1.1 |

# 2. 状態遷移

予約済みの予約を取り消すと、取り消し済みになる。

# 3. 処理詳細

## 3.1 予約を取り消す

- 実行できる条件：予約した本人である

### 画面

- 出るもの：予約の日時と、「取り消す」のボタン
- 押したとき：確かめる文を出し、もう一度押すと取り消す
- 待っている間：ボタンを押せない色にする
- 失敗したとき：店舗の電話番号を出す

### 送る文

- 予約した人へのメール。件名「予約を取り消しました」

### シーケンス図

```mermaid
sequenceDiagram
  USER->>API: 取り消す
```

### 例外処理

- [3.1.E1] 条件を満たさない：開始の1時間前を過ぎている場合：取り消さず、店舗の電話番号を表示する。
- [3.1.E2] 2回の実行：すでに取り消し済みの場合：何も変えず、取り消し済みと表示する。
- 起きないもの：入力の誤り（入力する所がない）、同時の操作（取り消せるのは本人だけ）、通信の切断（もう一度押せば同じ結果になる）、外部のサービスの停止（使わない）、権限の喪失（押すたびに調べる）、悪用と大量の操作（ログインした本人の予約だけが対象）
"""
REQ = "# 予約 要件定義書\n\n# 1. 業務ルール\n\n## 1.1 取り消しの期限\n\n- [1.1.1] 開始の1時間前まで取り消せる。\n"
SCENES = {"知る": "固定のページ", "申し込む": "reservation", "払う": "ない（店で払ってもらうため、このサービスでは受け取らない）", "払えなかった": "ない（払う機能がなく、payment の画面もないため）", "使う": "reservation", "ログインできなくなった": "ない（ログインせずに使うため）", "解約する": "ない（契約がなく、予約ごとに終わるため）", "情報を消す": "reservation", "問い合わせる": "固定のページ"}


def common(**kw):
    table = "| 場面 | 機能 |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in (SCENES | kw).items())
    return "# 共通の設計書\n\n" + "\n\n".join(f"# {t}\n\n{table if t[0:2] == '1.' else '決まった内容を書いた文。'}" for t in load(D).FRAMES["common.md"]) + "\n"


BODY = {"content": {"application/json": {"schema": {"properties": {"name": {"type": "string"}}}}}}


def op(i, path="", **kw):
    """必要なものを全て書いた、1つのAPI。"""
    names = re.findall(r"\{(\w+)\}", path)
    return {"operationId": i, "security": [{"user": []}], "parameters": [{"in": "path", "name": n} for n in names], "requestBody": BODY, "responses": {"200": BODY, "400": {}}, **kw}


def get(i, path="", **kw):
    return {k: v for k, v in op(i, path, **kw).items() if k != "requestBody" or "requestBody" in kw}


def docs(box, design=DESIGN, req=REQ):
    box.run(D, "init", "--docs", "docs", "--feature", "reservation", "--title", "予約")
    box.put("docs/reservation/design.md", design)
    box.put("docs/reservation/requirements.md", req)
    box.put("docs/common.md", common())
    box.put("docs/contracts/openapi.json", {"paths": {"/v1/reservations/{reservation}:cancel": {"post": op("cancelReservation", "/{reservation}")}}})


def test_design_template_fails_and_filled_passes(box):
    box.run(D, "init", "--docs", "docs", "--feature", "reservation", "--title", "予約")
    assert "ひな形の文が残って" in box.run(D, "check", "--docs", "docs", code=1)
    box.run(D, "init", "--docs", "docs", "--feature", "reservation", "--title", "予約", code=2)


def test_design_ok(box):
    docs(box)
    box.run(D, "check", "--docs", "docs")


@pytest.mark.parametrize("old, new, message", [
    ("| USER |", "| 会員 |", "実行者は"), ("## 3.1 予約を取り消す", "## 3.1 予約を消す", "名前が、一覧"), ("- 実行できる条件：予約した本人である\n", "", "実行できる条件"), ("  USER->>API: 取り消す\n", "", "シーケンス図に、やり取り"),
    ("権限の喪失（押すたびに調べる）、", "", "「権限の喪失」がありません"), ("押すたびに調べる", "起きません", "起きない理由が書かれていません"), ("| USER |", "| GUEST |", "起きないものにできません"), ("| USER |", "| SYSTEM |", "起きないものにできません"),
    ("予約の日時と、「取り消す」のボタン", "<何が、どの順番で出るか>", "ひな形の文が残って"), ("- 出るもの：予約の日時と、「取り消す」のボタン\n", "- 特になし。\n", "「出るもの：」がありません"), ("：開始の1時間前を過ぎている場合：取り消さず、店舗の電話番号を表示する。", "：適切に処理する。", "「条件を満たさない」がありません"), ("店舗の電話番号を表示する", "後続リリースで対応する", "今回の範囲に入らない"),
    ("店舗の電話番号を表示する", "[規則](none.md)を見る", "リンク先のファイル"), ("店舗の電話番号を表示する", "[規則](requirements.md#99-なし)を見る", "リンク先の見出し"), ("- 待っている間：ボタンを押せない色にする\n", "", "「待っている間：」がありません"),
    ("| cancelReservation | 1.1.1 |", "| cancelReservation | 1.1.9 |", "要件定義書にありません"), ("| cancelReservation | 1.1.1 |", "| cancelReservation | なし |", "守る処理がありません"), ("| cancelReservation |", "| deleteReservation |", "openapi.json にありません"),
    ("| cancelReservation |", "| なし |", "使う処理が、設計書にありません"),
])
def test_design_rejects(box, old, new, message):
    assert old in DESIGN
    docs(box, DESIGN.replace(old, new))
    assert message in box.run(D, "check", "--docs", "docs", code=1)


def test_design_real_brackets_are_ok(box):
    docs(box, DESIGN.replace("件名「予約を取り消しました」", "件名「<教室の場所>の予約を取り消しました」"))
    box.run(D, "check", "--docs", "docs")


@pytest.mark.parametrize("kw, message", [({"払う": "ない"}, "「払う」には"), ({"払う": "payment"}, "設計書がありません：payment"), ({"申し込む": "固定のページ", "使う": "固定のページ", "情報を消す": "固定のページ"}, "機能の一覧にありません")])
def test_design_scenes(box, kw, message):
    docs(box)
    box.put("docs/common.md", common(**kw))
    assert message in box.run(D, "check", "--docs", "docs", code=1)


def test_design_common_and_duplicates(box):
    docs(box)
    (box.root / "docs/common.md").unlink()
    assert "共通の設計書がありません" in box.run(D, "check", "--docs", "docs", code=1)
    docs_rule = "- [1.1.2] 取り消した予約の時間は、すぐに別の人が予約できるようにする。\n"
    box.put("docs/reservation/requirements.md", REQ + docs_rule)
    box.put("docs/shop/requirements.md", REQ.replace("開始の1時間前まで取り消せる。", "店は休める。") + docs_rule)
    out = box.run(D, "check", "--docs", "docs", code=1)
    assert "同じ内容が" in out and "索引に載っていません" in out


def test_trace(box):
    docs(box)
    run = lambda code=0: box.run(D, "trace", "--docs", "docs", "--tests", "t", "--feature", "reservation", code=code)  # noqa: E731
    box.put("t/a.test.ts", '// it("reservation:1.1.1 書いただけ")')
    assert "reservation:1.1.1：確かめるテストがありません" in run(1)
    box.put("t/a.test.ts", 'it("reservation:1.1.1 期限")\nit("reservation:3.1.E1 期限の後")\n')
    assert "reservation:3.1.E2" in run(1)
    box.put("t/b.test.ts", 'it.skip("reservation:3.1.E2 2回")\nf() // reservation:3.1.E2')
    assert "reservation:3.1.E2" in run(1)  # 止めたテストと、コメントの番号は数えない
    box.put("t/b.test.ts", 'it("reservation:3.1.E2 2回")')
    run()
    box.put("t/c.test.ts", 'it("reservation:1.9.1 古い要件")')
    assert "指す要件か例外がありません" in run(1)


def test_api(box):
    P1, P2, P3, P4 = "/v1/shops/{shop}", "/v1/shops/{shop}/reservations", "/v1/reservations/{reservation}:cancel", "/v1/savedItems/{savedItem}"
    page = [{"in": "path", "name": "shop"}, {"in": "query", "name": "pageToken"}]
    good = {P1: {"get": get("getShop", P1), "patch": op("updateShop", P1)}, P2: {"get": get("listR", parameters=page), "post": op("createR", P2)}, P3: {"post": op("cancelR", P3)}, P4: {"delete": get("deleteS", P4)}, "/v1/users/me": {"get": get("getMe")},
            "/v1/emailTemplates/{emailTemplate}": {"get": get("getT", "/{emailTemplate}")}, "/v1/shops/{shop}/calendar": {"get": get("getC", P1)}, "/v1/users/me:verify": {"post": op("verifyMe")}, "/v1/shops:search": {"post": op("searchShops")}, "/v1/countries/{countryCode}": {"get": get("getCountry", "/{countryCode}")}}
    run = lambda paths, code=0, **kw: box.run(D, "api", "--openapi", box.put("o.json", {"paths": paths, **kw}), code=code)  # noqa: E731
    run(good)
    ref = {"get": {**get("a"), "responses": {"200": {"$ref": "#/components/responses/R"}, "400": {}}}}
    run({"/v1/shops": ref}, components={"responses": {"R": BODY}})
    for path, method, item, message in (
        ("/shops", "get", get("a"), "/v1"), (P1, "put", op("a", P1), "PATCH"), ("/v1/saved_items", "get", get("a"), "camelCase"), ("/v1/userSavedShopItems", "get", get("a"), "3語以上"),
        ("/v1/shops/{shop}:getStatus", "post", op("a", P1), "メソッドで表して"), ("/v1/shops/{shop}/close", "post", op("a", P1), "「:」と動詞"), ("/v1/shops/{shop}:close", "patch", op("a", P1), "ほかは POST"), ("/v1/shops:open:now", "post", op("a"), "1つだけ"), ("/v1/shops:close/{shop}", "post", op("a", P1), "1つだけ"), ("/v1/shops", "get", op("a"), "本文を持たせません"), ("/v1/shops", "get", get("a", parameters=[{"in": "query", "name": "email"}]), "記録に残ります"),
        ("/v1/links/{token}", "get", get("a", "/{token}"), "記録に残ります"), ("/v1/shops", "get", get("a", responses={"200": BODY}), "4xx"), ("/v1/shops/{a}/{b}", "get", get("a", "/{a}/{b}"), "IDが続いて"),
        ("/v1/invites/{inviteCode}", "get", get("a", "/{inviteCode}"), "記録に残ります"), ("/v1/shops/search", "get", get("a"), "複数形"), ("/v1/reservation/{reservation}", "get", get("a", "/{reservation}"), "複数形"), ("/v1/cancelReservation", "post", op("a"), "複数形"), ("/v1/shops", "post", {k: v for k, v in op("a").items() if k != "requestBody"}, "送る項目"),
        ("/v1/shops", "get", get("a", responses={"200": {}, "400": {}}), "受ける項目"), (P1, "get", get("a"), "{shop} の説明"), ("/v1/shops", "get", {k: v for k, v in get("a").items() if k != "security"}, "本人確認の方法"),
        ("/v1/shops", "get", get("a", responses={"400": {}}), "2xx"), ("/v1/shops", "get", {"$ref": "#/none", **get("a", responses={"200": {"$ref": "#/components/none"}, "400": {}})}, "受ける項目"),
    ):
        assert message in run({path: {method: item}}, 1), (path, message)
    assert "だれでも使える" in run({"/v1/shops": {"get": get("a", security=[])}})
    run({}, 1)


# ---- 開発 ----

TEST_OK = "node -e \"console.log('Tests  3 passed')\""


@pytest.fixture
def repo(box):
    box.put("package.json", {"scripts": {"test": TEST_OK, "lint": "node -e \"process.exit(0)\""}, "dependencies": {}})
    box.put("src/a.ts", "export const a = 1\n")
    box.put("src/a.test.ts", "it('a', () => expect(1).toBe(1))\n")
    git(box.root, "init", "-q", "-b", "main"), git(box.root, "add", "-A"), git(box.root, "commit", "-qm", "a"), git(box.root, "checkout", "-qb", "work")
    return box


def test_verify_run(repo):
    out = repo.run(B, "run", "--repo", ".")
    assert "| テスト | 成功 | 3件が成功" in out and "| 型 | なし |" in out and repo.get(".verify-tests.json") == {"count": 3}
    for script, message in (("node -e \"console.log('壊れた');process.exit(1)\"", "壊れた"), ("node -e \"console.log('No tests found')\"", "動いたテストが0件"), ("node -e \"process.exit(0)\"", "件数が読み取れません"), ("node -e \"console.log('Tests  1 passed')\"", "前は3件、今は1件"), ("node x.js || true", "で成功に変える命令"), ("echo ok", "何が起きても成功")):
        repo.put("package.json", {"scripts": {"test": script}})
        out = repo.run(B, "run", "--repo", ".", code=1)
        assert message in out and "完了と報告しないで" in out, script
    repo.put("package.json", {"scripts": {}})
    assert "| テスト | なし |" in repo.run(B, "run", "--repo", ".", code=1)


@pytest.mark.parametrize("text, want", [("Ran 10 tests in 0.012s", 10), ("All 10 tests passed!", 10), ("Tests:       50 passed, 50 total\nSnapshots:   3 passed", 50), ("a: 100 passed\nb: 4 passed", 104), (" Test Files  2 passed (2)\n      Tests  7 passed (7)", 7), ("0 tests", 0), ("--- PASS: A\n--- PASS: B", 2), ("ok", None), ("web:test: ℹ pass 4\napi:test: ℹ pass 5", 9)])
def test_verify_counts(text, want):
    assert load(B).count(text) == want


@pytest.mark.parametrize("command, bad", [
    ("vitest run", False), ("tsc && vitest run", False), ("vitest run || exit 1", False), ("vitest run || (echo 失敗; exit 1)", False), ("vitest run > out.txt 2>&1", False), ("node -e \"a||b; c\"", False), ("set -e; tsc; vitest run", False), ("vitest --grep 'a|b;c&d'", False),
    ("vitest run || echo 失敗", True), ("vitest run || true", True), ("vitest run; echo 終わり", True), ("vitest run | tee out.txt", True), ("vitest run & wait", True), ("vitest run || exit 0", True), ("echo ok", True), ("vitest run || (exit 1; true)", True),
])
def test_verify_hidden_failure(command, bad):
    assert bool(load(B).hides_failure(command)) is bad, command


@pytest.mark.parametrize("text, want", [
    ("Tests  2 failed | 3 passed (5)", 2), ("Tests:       1 failed, 4 passed, 5 total", 1), ("===== 2 failed, 3 passed in 1s =====", 2), ("# pass 3\n# fail 1", 1), ("  3 passing\n  1 failing", 1), ("FAILED (failures=2)", 2), ("web:test:  Tests  1 failed | 3 passed", 1),
    ("✓ 2 failed の表示を出す\nTests  3 passed (3)", 0), ("Test Files  1 passed\nTests  0 failed | 3 passed", 0), ("3 passed", 0),
])
def test_verify_failures(text, want):
    assert load(B).failures(text) == want


def test_verify_fails_even_if_exit_code_is_zero(repo):
    repo.put("package.json", {"scripts": {"test": "node -e \"console.log('Tests  1 failed | 3 passed')\""}})
    assert "失敗したテストが1件" in repo.run(B, "run", "--repo", ".", code=1)


def test_diff_guessed_key_can_be_explained(repo):
    diff = lambda code=0: repo.run(B, "diff", "--repo", ".", "--base", "main", code=code)  # noqa: E731
    repo.put("src/a.test.ts", "it('a', () => { const password = " + "'abcdefgh12345'; expect(password).toBe(1) })\n"), repo.put("src/a.ts", "export const demoToken = " + "'abcdefgh12345'\n")
    git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "b")
    out = diff(1)
    assert "確認　src/a.test.ts：鍵かパスワードらしい値" in out and "要修正　src/a.ts：鍵かパスワードらしい値" in out and "abcdefgh12345" not in out
    repo.put(".verify-allow.json", [{"file": "src/a.ts", "contains": "export const demoToken", "reason": "公開の見本の値"}]), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "c")
    assert "公開の見本の値" in diff()


def test_verify_hides_keys_and_finds_history(repo):
    key = "sk_live_" + "a" * 24
    repo.put("package.json", {"scripts": {"test": f"node -e \"console.log('鍵は{key}');process.exit(1)\""}})
    assert key not in repo.run(B, "run", "--repo", ".", code=1)
    repo.put("package.json", {"scripts": {"test": TEST_OK}})
    repo.put("src/b.ts", f"const k = '{key}'\n"), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "b")
    (repo.root / "src/b.ts").unlink(), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "c")
    out = repo.run(B, "diff", "--repo", ".", "--base", "main", code=1)
    assert "途中のcommit" in out and key not in out
    git(repo.root, "reset", "-q", "--hard", "HEAD~2")
    repo.put("src/c.json", {"memo": "鍵です\n" + key}), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "d")  # JSONの中では、改行が「\n」と書かれる
    (repo.root / "src/c.json").unlink(), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "e")
    out = repo.run(B, "diff", "--repo", ".", "--base", "main", code=1)
    assert "途中のcommit" in out and key not in out


def test_verify_run_workspace(repo):
    """一番上にテストがなくても、中の package.json のテストが失敗していれば見つける。"""
    repo.put("package.json", {"scripts": {}})
    repo.put("apps/web/package.json", {"scripts": {"test": "node -e \"process.exit(1)\""}})
    assert "| テスト apps/web | 失敗 |" in repo.run(B, "run", "--repo", ".", code=1)


@pytest.mark.parametrize("path, text, message", [
    ("src/a.test.ts", "it.skip('a', () => expect(1))\n", "テストを止める"),  ("src/a.test.ts", "xit('a', () => expect(1))\n", "テストを止める"), ("src/a.test.ts", "it('a', { todo: true }, () => expect(1))\n", "テストを止める"), ("src/a.test.ts", "test.fixme('a', () => expect(1))\n", "テストを止める"),
    ("src/a.test.ts", "it('a', async () => {})\n", "中身のないテスト"), ("src/a.ts", "const s = process.env.LINK_SECRET ?? " + "'lesson-link-2026'\n", "鍵かパスワードらしい値が書かれています"), ("src/a.ts", "// @ts-expect-error\n", "検査を黙らせる"), ("src/a.ts", "// @ts-ignore\n", "検査を黙らせる"),
    ("src/a.ts", "try{a()}catch(e){}\n", "握りつぶす"), ("src/a.ts", "try{a()}catch(e){\n  // 何もしない\n}\n", "握りつぶす"), ("src/a.ts", "a().catch(() => null)\n", "握りつぶす"), ("src/a.ts", "const k = 'sk_live_" + "a" * 24 + "'\n", "Stripeの鍵"),
    ("src/a.ts", "const u = 'postgres://me:" + "a" * 24 + "@db.jp/x'\n", "パスワード入りの接続先"), ("src/a.ts", "export const a = 2\n", "テストの変更がありません"), (".env", "A=1\n", "環境変数のファイル"),
])
def test_diff_rejects(repo, path, text, message):
    repo.put(path, text)
    git(repo.root, "add", "-Af"), git(repo.root, "commit", "-qm", "b")
    out = repo.run(B, "diff", "--repo", ".", "--base", "main", code=1)
    assert message in out and "a" * 24 not in out


def test_diff_not_fooled_by_settings(repo):
    diff = lambda code=0: repo.run(B, "diff", "--repo", ".", "--base", "main", code=code)  # noqa: E731
    repo.put(".gitattributes", "*.ts -diff\n"), repo.put("src/a.ts", "// @ts-ignore\nexport const a = 2\n")
    git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "b")
    for k in ("diff.noprefix", "diff.mnemonicPrefix"):
        git(repo.root, "config", k, "true")
        assert "検査を黙らせる" in diff(1), k
    repo.put("src/a.test.ts", "it('a', () => 1)\n"), git(repo.root, "commit", "-qam", "c")
    assert "テストの変更がありません" in diff(1)  # 確かめる文を消しただけでは、テストを変えたことにしない
    git(repo.root, "mv", "src/a.test.ts", "src/a.old.txt"), git(repo.root, "commit", "-qm", "d")
    assert "テスト" in diff(1)
    repo.put(".verify-tests.json", {"count": 1})
    git(repo.root, "checkout", "-q", "main"), repo.put(".verify-tests.json", {"count": 9}), git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "e"), git(repo.root, "checkout", "-q", "-b", "less")
    repo.put(".verify-tests.json", {"count": 1}), git(repo.root, "commit", "-qam", "f")
    assert "9件から1件に減って" in diff(1)


def test_diff_ok_allow_and_deleted_test(repo):
    diff = lambda code=0: repo.run(B, "diff", "--repo", ".", "--base", "main", code=code)  # noqa: E731
    repo.put("src/a.ts", "export const a = 2 // eslint-disable-line no-x\n")
    repo.put("src/a.test.ts", "it('a2', () => expect(2).toBe(2))\n")
    repo.put("package.json", {"scripts": {"test": "x"}, "dependencies": {"left-pad": "1.0.0"}})
    git(repo.root, "commit", "-qam", "b")
    assert "検査を黙らせる" in diff(1)
    repo.put(".verify-allow.json", [{"file": "src/a.ts", "contains": "eslint-disable-line no-x", "reason": "この決まりは誤検出する"}])
    git(repo.root, "add", "-A"), git(repo.root, "commit", "-qm", "c")
    out = diff()
    assert "部品が増えました：left-pad" in out and "理由：この決まりは誤検出する" in out
    git(repo.root, "rm", "-q", "src/a.test.ts"), git(repo.root, "commit", "-qm", "d")
    assert "テストを消しています" in diff(1)


# ---- 公開 ----

class Site(http.server.BaseHTTPRequestHandler):
    pages = {"/ok": (200, "<h1>よう&#12371;そ</h1>"), "/bad": (500, "SQLSTATE 42P01"), "/leak": (200, "ようこそ sk_live_" + "b" * 24), "/hidden": (200, "<title>ようこそ</title><!-- ようこそ --><script>'ようこそ'</script>準備中"), "/page": (200, '<html><script src="/none.js"></script><p>ようこそ</p></html>'), "/login": (200, "ようこそ"), "/css": (200, '<html><link href="/none.css" rel="stylesheet"><p>ようこそ</p></html>'), "/law": (200, "<p>ようこそ 03-1234-5678</p>"), "/hole": (200, "<p>ようこそ {{氏名}}</p>"), "/code": (200, "<html><script>x=0312345678-1234;t='03-1234-5678'</script><p>ようこそ</p></html>"), "/mail": (200, '{"note":"\\u3088\\u3046\\u3053\\u305d taro@example.com"}')}
    fails = 0

    def reply(self):
        code, body = self.pages.get(self.path, (404, ""))
        if self.path == "/flaky":
            Site.fails += 1
            code, body = (503, "") if Site.fails == 1 else (200, "ようこそ")
        if self.command == "POST":
            sent = self.rfile.read(int(self.headers["Content-Length"])).decode()
            Site.sent = sent
            code, body = (201, '{"id": "r9", "note": "受け付けました"}') if '"犬"' in sent and self.headers.get("X-Key") == "ひみつ".encode().hex() else (400, "")
        if self.path == "/mine":
            code, body = (200, "ようこそ") if "s=1" in (self.headers.get("Cookie") or "") else (401, "")
        if self.path == "/empty":
            code = 204
        self.send_response(code)
        if self.path == "/login":
            self.send_header("Set-Cookie", "s=1; Path=/")
        self.end_headers()
        self.wfile.write(b"" if code == 204 else body.encode())

    def do_DELETE(self):
        code = 200 if self.path == "/v1/x/r9" else 404
        self.send_response(code), self.end_headers(), self.wfile.write("消しました".encode())

    do_GET = do_POST = reply

    def log_message(self, *a):
        pass


@pytest.fixture
def site(monkeypatch):
    for k in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(k, "127.0.0.1")
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def look(path="/ok", kind="主な操作", **kw):
    return {"name": path, "kind": kind, "path": path, "method": "GET", "status": 200, "contains": "ようこそ", "max_ms": 5000, **kw}


def plan(*checks, test="http://a", **kw):
    return {"business": "b", "version": "1", "changes": ["c"], "price": "月980円", "close": {"steps": ["s"], "tested": "2026-12-20", "worked": True}, "data_change": "データの形は変わらない", "terms_change": "値段も規約も変わらない", "owner_record": "go", "env": {"試験用": test, "本番": "https://a.jp"}, "publish": ["p"], "browser_checked": "始めから終わりまで動かした", "rollback": {"to": "前に公開した状態", "steps": ["s"], "tested": "2026-12-20", "worked": True, "result": "戻った", "minutes": 3, "checks": [look(name="準備中", contains="準備中です")]},
            "checks": list(checks) or [look(), look("/pay", "支払い"), look("/stop", "解約")], "absent": [{"kind": k, "why": "w"} for k in ("最初のページ", "問い合わせ", "法律で必要な表示")], "test_data": "消した", "public_keys": [], "free_tier": ["f"],
            "goals": [{"name": "登録", "profit": False, "target": 10, "stop_below": 3, "source": "s"}], "decide_by": "2027-03-31", **kw}


@pytest.fixture
def ready(box):
    """法律の確認と商品の事実まで済んだ事業。"""
    box.product()
    legal(box, "sells_online", "to_consumers", "subscription")
    box.run(L, "check", "--business", "b")
    return box


F = "business/b/release.json"


def test_release_preflight(ready):
    pre = lambda code=0, action="preflight", **kw: ready.run(P, action, "--business", "b", code=code, **kw)  # noqa: E731
    ready.put(F, plan())
    assert "記録がありません" in pre(1)
    ready.decide("go", "公開", F, answered=False)
    assert "待っています" in pre(1) and "待っています" in pre(action="check")  # 本人に聞く前の検品は通り、公開は止まる
    ready.decide("go", "公開", F)
    pre()
    assert "30日以内" in pre(1, today="2027-02-01")
    for kw, message in (({"changes": ["別の変更"]}, "中身が変わっています"), ({"rollback": plan()["rollback"] | {"worked": False}}, "戻せたこと"), ({"absent": []}, "「問い合わせ」がありません"), ({"goals": [{"name": "登録", "profit": False, "target": 3, "stop_below": 10, "source": "s"}]}, "目標より小さく"), ({"decide_by": "2026-12-01"}, "公開より後"),
                        ({"env": {"試験用": "https://a.jp/", "本番": "https://a.jp"}}, "試験用と本番が同じ"), ({"env": {"試験用": "http://a", "本番": "https://a.example.com"}}, "見本用"), ({"checks": [look(contains="あ")]}, "短すぎます"),
                        ({"checks": [look(method="POST", body={})]}, "消す操作（cleanup が true）がありません"), ({"checks": [look(path="/x/${id}")]}, "save していません"), ({"checks": [look(), look()]}, "同じ名前"), ({"business": "zz"}, "別の記録")):
        ready.put(F, plan(**kw))
        assert message in pre(None), message
    ready.put(F, plan(look(kind="最初のページ"), absent=[{"kind": k, "why": "w"} for k in ("主な操作", "支払い", "解約", "問い合わせ", "法律で必要な表示")]))
    out = pre(1)
    assert all(f"「{k}」は省けません" in out for k in ("主な操作", "支払い", "解約"))


def test_release_price_stage_and_cancelled_decision(ready):
    pre = lambda code=1: ready.run(P, "preflight", "--business", "b", code=code)  # noqa: E731
    ready.put(F, plan())
    ready.decide("go", "公開", F)
    ready.product(price="月1,980円")
    out = pre()
    assert "金額が違います" in out and "本人が答えた値段で公開する" in out
    ready.product(stage="予定")
    assert "「予定」のまま" in pre()
    ready.product(stage="終了")
    assert "終了しています" in pre()
    ready.product(price="月480円", next={"price": "月980円", "checked_how": "h"})
    assert "公開中の値段が変わります" in pre()
    ready.product(stage="予定", next={"checked_how": "試験用で全て動かした"})
    pre(0)
    ready.product()
    pre(0)
    r = ready.get("records/go.json")
    for last, message in (("差し戻し", "待っています"), ("中止", "CEOが中止しています")):
        ready.put("records/go.json", r | {"review": {"steps": r["review"]["steps"] + [{"who": "CEO", "res": last, "t": "t"}]}})
        assert message in pre()


@pytest.mark.parametrize("kw, message", [
    ({"close": {"steps": ["s"], "tested": "2026-11-01", "worked": True}}, "準備中のページ"), ({"close": {"steps": ["s"], "tested": "2026-12-20", "worked": False}}, "準備中のページ"),
    ({"data_change": "データの形が変わる"}, "データの写し"), ({"data_change": "データの形が変わる", "backup": {"how": "h", "restored": "2026-10-01", "result": "r"}}, "データの写し"), ({"terms_change": "値段か規約が変わる"}, "existing に"),
    ({"checks": [look(contains=None)]}, "空でない文"), ({"checks": [{k: v for k, v in look().items() if k != "contains"}]}, "省けるのは"),
])
def test_release_prepares_for_trouble(ready, kw, message):
    ready.put(F, plan(**kw)), ready.decide("go", "公開", F)
    assert message in ready.run(P, "preflight", "--business", "b", code=1)


def test_release_backup_and_terms_ok(ready):
    ready.put(F, plan(data_change="データの形が変わる", backup={"how": "h", "restored": "2026-12-20", "result": "戻せた"}, terms_change="値段か規約が変わる", existing="今のお客さんは、今の値段のまま続ける")), ready.decide("go", "公開", F)
    assert "今のお客さんの扱いが書かれているか" in ready.run(P, "preflight", "--business", "b")


def test_release_needs_legal(ready):
    ready.put(F, plan())
    ready.decide("go", "公開", F)
    d = ready.get("business/b/legal.json")
    d["done"] = []
    ready.put("business/b/legal.json", d)
    assert "法律の確認" in ready.run(P, "preflight", "--business", "b", code=1)


def test_release_smoke_and_watch(box, site, monkeypatch):
    run = lambda *checks, code=0, action="smoke", x=(): (box.put(F, plan(*checks, test=site)), box.run(P, action, "--business", "b", "--env", "試験用", "--wait", "0", *x, code=code))[1]  # noqa: E731
    run(look())
    out = run(look("/leak"), code=1)
    assert "Stripeの鍵" in out and "b" * 24 not in out
    assert "異常" in run(look("/hidden"), code=1)  # 題名、コメント、プログラムの中にだけ文があっても、表示されたことにしない
    assert "/none.js" in run(look("/page"), code=1)  # 部品のファイルがなければ、ページは真っ白になる
    assert "メールアドレスが応答に出ています" in run(look("/mail"), code=1)
    assert "出てはいけない「note」" in run(look("/mail", not_contains=["note"]), code=1)
    assert "確かめられません" in run(look("/a b"), code=1, action="watch")  # つながらない理由が何でも、判断まで進む
    monkeypatch.setenv("SITE_KEY", "ひみつ".encode().hex() + "\n")
    make = look("/v1/x", method="POST", body={"name": "犬", "no": "${uuid}", "at": "${now+3d}"}, headers={"X-Key": "${SITE_KEY}"}, status=201, contains="受け付けました", save={"made": "id"})
    clean = look("/v1/x/${made}", method="DELETE", contains="消しました", cleanup=True)
    run(make, clean)
    first = Site.sent
    run(make, clean, action="watch")
    assert first != Site.sent and "${" not in first
    assert "消す操作" in run(make, code=1, action="watch")
    monkeypatch.setenv("SITE_KEY", "違う鍵".encode().hex())
    assert "応答が400" in run(make, clean, code=1)  # ページは開けても、操作の失敗を見つける
    monkeypatch.delenv("SITE_KEY")
    assert "${SITE_KEY} の値がありません" in run(make, clean, code=1)
    out = run(look("/bad"), code=1, action="watch")
    assert "応答が500" in out and "内部のエラー" in out and "へ戻し" in out
    assert "ミリ秒かかりました" in run(look(max_ms=0), code=1)
    Site.fails = 0
    assert "1回目だけ異常" in run(look("/flaky"), action="watch")
    assert "準備中" in run(look(), code=1, x=["--after-rollback"])


def test_release_smoke_details(box, site, monkeypatch):
    run = lambda *checks, code=0, action="smoke", x=(): (box.put(F, plan(*checks, test=site)), box.run(P, action, "--business", "b", "--env", "試験用", "--wait", "0", *x, code=code))[1]  # noqa: E731
    run(look("/login"), look("/mine"))  # ログインの後の画面
    assert "応答が401" in run(look("/mine"), look("/login"), code=1)
    run({k: v for k, v in look("/empty", status=204).items() if k != "contains"})
    assert "/none.css" in run(look("/css"), code=1)  # href が先でも調べる
    run(look("/code"))  # プログラムの中の数字を、電話番号と間違えない
    monkeypatch.setenv("OWNER_PHONE", "03-1234-5678")
    run(look("/law", "法律で必要な表示"))
    out = run(look("/law"), code=1, action="watch")
    assert "電話番号が応答に出ています" in out and "準備中のページ（close）へ切り替え" in out  # 決めたページのほかに出ていれば異常
    monkeypatch.delenv("OWNER_PHONE")
    assert "OWNER_PHONE" in run(look("/law", "法律で必要な表示"), code=1)
    assert "{{氏名}} に、値が入っていません" in run(look("/hole"))
    m = load(P)
    assert m.fetch(look("/hole"), site, [], {})["ok"] is False  # 本番なら異常


def test_release_apply_and_undo(box, site):
    """公開を待っていた事実は、本番の確かめに通った後にだけ、今の事実になる。戻したら、事実も戻る。"""
    box.product(stage="予定", next={"price": "月1,480円", "can": ["写真から日付を読み取る"], "checked_how": "試験用で動かした"})
    old = box.get("business/b/product.json")
    apply = lambda *x, code=0: box.run(P, "apply", "--business", "b", *x, code=code)  # noqa: E731
    p = plan(look("/bad"), rollback=plan()["rollback"] | {"checks": [look()]})
    box.put(F, p | {"env": {"試験用": "http://a", "本番": site}})
    assert "https://" in apply(code=1)  # 本番は https だけ
    m = load(P)
    new = m.ops.released(old, "2026-12-25")
    assert (new["stage"], new["price"], new["checked"], "next" in new) == ("公開中", "月1,480円", "2026-12-25", False) and m.ops.unreleased(new) == old
    pb = m.ops.Problems()
    assert m.ops.check(new, m.ops.PRODUCT, "x", pb) and m.ops.check(old, m.ops.PRODUCT, "x", pb)


def test_release_apply_runs_smoke_first(box, site, monkeypatch, capsys):
    m = load(P)
    monkeypatch.setattr(m.ops, "ROOT", box.root), monkeypatch.setattr(m, "SPEC", m.SPEC | {"env": {"試験用": "web", "本番": "web"}})
    monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    box.product(stage="予定", next={"checked_how": "h"})
    old = box.get("business/b/product.json")
    def go(*x, path="/ok"):
        box.put(F, plan(look(path), rollback=plan()["rollback"] | {"checks": [look()]}) | {"env": {"試験用": "http://a", "本番": site}})
        monkeypatch.setattr(sys, "argv", ["release.py", "apply", "--business", "b", *x])
        return m.main()
    assert go(path="/bad") == 1 and box.get("business/b/product.json") == old
    assert go() == 0 and box.get("business/b/product.json")["stage"] == "公開中"
    with pytest.raises(Exception, match="もう公開の記録"):
        go()
    log = box.get("business/b/released.json")
    assert len(log) == 1 and log[0]["moved"] is True and log[0]["date"] == "2026-12-25"
    assert go("--after-rollback") == 0 and box.get("business/b/product.json") == old
    assert box.get("business/b/released.json")[1] == {"date": "2026-12-25", "rolled_back": True} and m.ops.releases("b") == []  # 元に戻した公開は、公開していなかったものとして扱う


def test_product_facts(box):
    box.run(P, "product", "--business", "b")
    assert "不備があります" in box.run(P, "product", "--business", "b", "--check", code=2)
    box.product()
    box.run(P, "product", "--business", "b", "--check")
    assert "30日を過ぎて" in box.run(P, "product", "--business", "b", "--check", today="2027-03-01")
