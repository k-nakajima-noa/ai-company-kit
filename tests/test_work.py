"""作業の記録、PR、権限、検品、単純作業、説明資料のページ。"""
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from conftest import commit, git, load, ops

W, Q, N, B, G = "work-record/scripts/record.py", "work-record/scripts/permission.py", "inspection/scripts/inspection.py", "batch-work/scripts/batch.py", "work-record/scripts/page.py"
TEXT = "調べてください。\n\n完了の条件\n1. c1\n2. c2\n\n使うスキル\n1. research\n"
ASK = {"decide": "進めてよいか", "about": "公開", "target": "business/x/release.json", "background": "背景", "basis": "根拠", "choices": [{"name": n, "result": "r", "cost": "0円", "undo": "戻せる", "go": n == "進める"} for n in ("進める", "やめる")], "recommend": "進める", "why": "理由", "steps": []}


def start(b, rid="a-b", ask=(), **kw):
    """依頼文から記録を作り、全ての項目を埋めてcommitする。"""
    b.run(W, "order", "--in", b.put(f"../order-{rid}.txt", TEXT), "--out", b.root.parent / f"order-{rid}.json")
    b.run(W, "new", "--id", rid, "--group", "g", "--title", "t", "--by", "調査", "--order", b.root.parent / f"order-{rid}.json")
    d = b.get(f"records/{rid}.json")
    d |= {"sum": "s", "result": "r", "next": "n", "premise": ["p"], "problem": ["p"], "why": [["q", "a"], ["q", "a"]], "basis": [{"k": "k", "t": "t"}], "ask": list(ask),
          "options": [{"n": n, "d": "d", "good": "g", "bad": "b", "pick": n == "A"} for n in "AB"], "report": d["report"] | {"used": ["なし"], "want": ["なし"], "release": ["なし"], "human": ["なし"], "cost": ["なし"]}} | kw
    b.put(f"records/{rid}.json", d)
    return commit(b)


def inspect(b, rid="a-b", result="承認", **kw):
    f = b.root.parent / "verdict.json"
    b.run(N, "template", "--id", rid, "--out", f)
    v = json.loads(f.read_text()) | {"result": result, "opened": [{"what": "w", "compared": "c", "match": "一致"}], "findings": [], "blocked": []}
    v["conditions"] = [c | {"met": "満たす", "where": "w"} for c in v["conditions"]]
    f.write_text(json.dumps(v | kw, ensure_ascii=False))
    return f


def checked(b, rid="a-b"):
    b.run(W, "review", "--id", rid, "--who", "検品", "--input", inspect(b, rid))
    commit(b)


def ceo(b, rid="a-b", result="承認", **kw):
    out = b.run(W, "review", "--id", rid, "--who", "CEO", "--result", result, "--text", "t", **kw)
    commit(b)
    return out


def answer(b, choice="進める", rid="a-b", **kw):
    out = b.run(W, "answer", "--id", rid, "--about", "公開", "--target", ASK["target"], "--choice", choice, "--text", "いいよ", **kw)
    commit(b)
    return out


def to(b, status, rid="a-b", **kw):
    out = b.run(W, "status", "--id", rid, "--to", status, **kw)
    commit(b)
    if status == "答え待ち" and kw.get("code", 0) == 0:  # 質問は、mainに入ってから本人に送る
        git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    return out


def test_record_flow(gitbox):
    b = gitbox
    start(b)
    assert "検品、CEOの順で承認" in b.run(W, "status", "--id", "a-b", "--to", "決定", code=1)
    assert "検品の承認がありません" in ceo(b, code=2)
    checked(b)
    ceo(b)
    b.run(W, "status", "--id", "a-b", "--to", "決定")
    b.run(W, "check")
    out = b.run(W, "report", "--id", "a-b", "--pr", "https://x")
    assert "【選んだ案】A" in out and "| c1 | 満たす | w |" in out and "資料1件を開いて" in out and "| w | c | 一致 |" in out
    b.run(W, "feedback", "--id", "a-b", "--text", "違うよ")
    assert b.get("records/a-b.json")["status"] == "作業中"
    assert "検品の承認がありません" in ceo(b, code=2)  # 指摘の後は、前の検品の承認が使えない


def test_order_takes_conditions_from_text(box):
    box.run(W, "order", "--in", box.put("o.txt", TEXT), "--out", "o.json")
    assert box.get("o.json") == {"text": TEXT.strip(), "conditions": ["c1", "c2"]}
    assert "番号付きの行がありません" in box.run(W, "order", "--in", box.put("p.txt", "調べてください"), "--out", "p.json", code=2)


@pytest.mark.parametrize("text, want", [
    ("完了の条件：\n1. a\n2. b", ["a", "b"]), ("## 完了の条件\n1. a\n   続き\n2. b\n\nお願いします", ["a 続き", "b"]), ("**完了の条件**\n① a\n② b\n## 次", ["a", "b"]), ("完了の条件\n1. a\n\n2. b", ["a", "b"]),
    ("完了の条件を先に読んでください。\n1. ちがう\n\n完了の条件\n1. a", ["a"]), ("完了の条件\n1. a\n\n使うスキル\n1. research", ["a"]),
])
def test_conditions(text, want):
    assert load(W).conditions(text) == want


@pytest.mark.parametrize("text, message", [("完了の条件\n1. a\n3. c", "番号が続いていません"), ("完了の条件\n1. a\n2.", "2番目に中身がありません"), ("完了の条件\n2. a", "番号が続いていません")])
def test_conditions_never_shrink_silently(text, message):
    with pytest.raises(Exception, match=message):
        load(W).conditions(text)


def test_reorder_keeps_old_order_and_cancels_approval(gitbox):
    b = gitbox
    start(b), checked(b)
    old = b.root.parent / "order-a-b.json"
    assert "今の依頼文と同じ" in b.run(W, "reorder", "--id", "a-b", "--order", old, code=2)
    b.run(W, "order", "--in", b.put("../n.txt", TEXT.replace("c2", "c3")), "--out", b.root.parent / "new.json")
    b.run(W, "reorder", "--id", "a-b", "--order", b.root.parent / "new.json"), commit(b)
    d = b.get("records/a-b.json")
    assert d["orders_before"][0]["conditions"] == ["c1", "c2"] and d["order"]["conditions"] == ["c1", "c3"]
    assert "検品の承認がありません" in ceo(b, code=2)
    checked(b), ceo(b), to(b, "決定")


def test_answer_is_void_if_question_changed(gitbox):
    """答えの後に、金額や選択肢を書き換えると、答えはないものになる。"""
    b = gitbox
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち")
    answer(b), ceo(b)
    d = b.get("records/a-b.json")
    d["ask"][0]["choices"][0]["cost"] = "10,000円"
    b.put("records/a-b.json", d), commit(b)
    assert "本人の答えがない質問" in to(b, "決定", code=1)


def test_owner_words_with_secrets_are_not_saved(gitbox):
    b = gitbox
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち")
    key = "sk_live_" + "a" * 24
    before = (b.root / "records/a-b.json").read_text()
    for args in (("answer", "--about", "公開", "--target", ASK["target"], "--choice", "進める"), ("feedback",)):
        for text, message in ((f"鍵は{key}です", "鍵かパスワードが入っています"), ("暗証は Password: hunter2x です", "鍵かパスワード"), ("電話は090-1234-5678です", "住所、電話番号、メールアドレス")):
            out = b.run(W, args[0], "--id", "a-b", *args[1:], "--text", text, code=2)
            assert message in out and key not in out
    assert (b.root / "records/a-b.json").read_text() == before


def test_report_shows_answers_and_recommendation(gitbox):
    b = gitbox
    start(b, ask=[ASK], options=[{"n": n, "d": "d", "good": "g", "bad": "b", "pick": n == "進める"} for n in ("進める", "やめる")]), checked(b), ceo(b), to(b, "答え待ち")
    answer(b, "やめる")
    out = b.run(W, "report", "--id", "a-b")
    assert "| 進めてよいか | やめる | いけない | いいよ |" in out and "【勧めた案】進める" in out and "【選んだ案】" not in out


def test_question_with_table_and_paste(gitbox):
    q = ASK | {"table": {"head": ["名前", "使い道"], "rows": [["release.json", "調べる"]]}, "paste": [{"name": "入れる文", "text": "a.jp\nb.jp"}]}
    start(gitbox, ask=[q])
    m = load(W)
    text = m.question(q)
    assert "| release.json | 調べる |" in text and "```text\na.jp\nb.jp\n```" in text
    gitbox.run(W, "check", "--id", "a-b")  # 「名前」の列は、替えられない名前なので止めない
    for rows, message in (([["a"]], "同じ数"), ([["a", "goalsを読む"]], "本人が知らない言葉")):
        start(gitbox, f"t-{len(rows[0])}", ask=[q | {"table": q["table"] | {"rows": rows}}])
        assert message in gitbox.run(W, "check", "--id", f"t-{len(rows[0])}", code=1)


def test_record_edited_by_hand(gitbox):
    """条件を減らす、承認を手で書く、のどちらも見つける。"""
    b = gitbox
    start(b)
    d = b.get("records/a-b.json")
    b.put("records/a-b.json", d | {"order": d["order"] | {"conditions": ["c1"]}})
    assert "order.conditions が違います" in b.run(W, "check", "--id", "a-b", code=1)
    b.put("records/a-b.json", d | {"review": {"steps": [{"who": "検品", "res": "承認", "t": "見ました"}]}})
    assert "手で書かないで" in b.run(W, "check", "--id", "a-b", code=1)


def test_permission_wait_cancels_approval(gitbox):
    b = gitbox
    start(b)
    checked(b)
    f = inspect(b, result="許可待ち", blocked=[{"what": "w", "need": "サイトの許可"}])
    b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f), commit(b)
    assert "検品の承認がありません" in ceo(b, code=2)


def test_review_needs_same_commit_and_conditions(gitbox):
    b = gitbox
    start(b)
    f = inspect(b)
    b.put("a.md", "x")
    assert "commitしていない変更" in b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f, code=2)
    commit(b)
    assert "commitが違います" in b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", f, code=2)
    v = json.loads(inspect(b).read_text())
    v["conditions"] = v["conditions"][:1]
    assert "完了の条件と合いません" in b.run(W, "review", "--id", "a-b", "--who", "検品", "--input", b.put("../v.json", v), code=2)


def test_question_waits_for_answer(gitbox):
    b = gitbox
    b.put("business/x/release.json", {"v": 1})
    start(b, ask=[ASK, ASK | {"about": "お金", "target": "広告の費用", "decide": "お金を使ってよいか"}])
    checked(b), ceo(b)
    assert "本人の答えがない質問" in to(b, "決定", code=1)
    to(b, "答え待ち")
    ask = ["answer", "--id", "a-b", "--about", "公開", "--target", ASK["target"], "--text", "いいよ"]
    assert "質問（ask）が、記録にありません" in b.run(W, "answer", "--id", "a-b", "--about", "公開", "--target", "x", "--choice", "進める", "--text", "いいよ", code=2)
    assert "--choice" in b.run(W, *ask, code=2)
    assert "のどれか" in b.run(W, *ask, "--choice", "たぶん進める", code=2)
    assert "住所、電話番号、メールアドレス" in b.run(W, *ask[:-1], "東京都千代田区丸の内1-1-1に送って", "--choice", "進める", code=2)
    answer(b)
    assert b.get("records/a-b.json")["status"] == "作業中"
    out = b.run(W, "report", "--id", "a-b")
    assert "決めてほしいこと：お金を使ってよいか" in out and "決めてほしいこと：進めてよいか" not in out  # 答えをもらった質問だけを消す
    ceo(b)
    assert "お金を使ってよいか" in to(b, "決定", code=1)  # 2つの質問のうち1つに答えただけでは進めない
    b.run(W, "answer", "--id", "a-b", "--about", "お金", "--target", "広告の費用", "--choice", "どれも選ばない", "--text", "だめ"), commit(b)
    assert "CEOの順で承認" in to(b, "決定", code=1)  # 答えの後に、もう一度CEOの承認が要る
    ceo(b)
    to(b, "決定")


def test_owner_state(gitbox, monkeypatch):
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    t = "business/x/release.json"
    state = lambda rid="r", about="公開", target=t: ops.owner_state(rid, about, target)[0]  # noqa: E731
    b.put(t, {"v": 1, "owner_record": ""})
    assert state() == "ない" and state("../../x") == "ない"
    b.decide("r", "公開", t, answered=False)
    assert state() == "待っている" and state(about="お金") == "ない" and state(target="business/y/release.json") == "ない"
    b.decide("r", "公開", t)
    assert state() == "決まった"
    b.put(t, {"v": 1, "owner_record": "r"})
    assert state() == "決まった"
    b.put(t, {"v": 2, "owner_record": "r"})
    assert state() == "変わった"
    b.decide("r", "公開", t, go=False)
    assert state() == "断られた"
    b.put("records/r.json", b.get("records/r.json") | {"review": b.get("records/r.json")["review"] | {"byOwner": True}})
    assert state() == "ない"


def test_conditional_answer(gitbox, monkeypatch):
    """条件付きの答えは、成果物を直して検品を受け直すと使える。その後に変えると使えない。"""
    b = gitbox
    monkeypatch.setattr(ops, "ROOT", b.root)
    b.put(ASK["target"], {"v": 1})
    start(b, ask=[ASK])
    checked(b), ceo(b), to(b, "答え待ち")
    assert "検品を受け直して" in answer(b, "条件付き")
    assert "検品の承認がありません" in ceo(b, code=2)
    b.put(ASK["target"], {"v": 2}), commit(b)
    checked(b), ceo(b), to(b, "決定")
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "決まった"
    b.put(ASK["target"], {"v": 3})
    assert ops.owner_state("a-b", "公開", ASK["target"])[0] == "変わった"


@pytest.mark.parametrize("kw, message", [
    ({"decide": "先ほどの計画で進めてよいか"}, "前の文を見ないと"), ({"decide": "A案で進めてよいか"}, "前の文を見ないと"), ({"background": "goalsとdecide_byを決めます"}, "本人が知らない言葉"),
    ({"basis": "release.jsonのとおりです"}, "本人が知らない言葉"), ({"choices": [c | {"go": False} for c in ASK["choices"]]}, "実行してよくなる選択肢"),
])
def test_question_words(gitbox, kw, message):
    start(gitbox, ask=[ASK | kw])
    assert message in gitbox.run(W, "check", "--id", "a-b", code=1)


def test_question_text_and_bad_records(gitbox):
    b = gitbox
    start(b, ask=[ASK | {"recommend": "やらない"}])
    assert "選択肢の名前と同じ" in b.run(W, "check", "--id", "a-b", code=1)
    (b.root / "records/a-b.json").unlink()
    start(b, "c-d", ask=[ASK])
    checked(b, "c-d")
    out = b.run(W, "report", "--id", "c-d")
    assert out.index("背景") < out.index("決めてほしいこと：進めてよいか") < out.index("**A：進める**") < out.index("勧めるのはA（進める）")
    start(b, "e-f", options=[])
    assert "no_options" in b.run(W, "check", "--id", "e-f", code=1)
    start(b, "g-h", sum="鍵は sk_live_" + "a" * 20)
    out = b.run(W, "check", "--id", "g-h", code=1)
    assert "Stripeの鍵" in out and "aaaa" not in out


def test_stop(gitbox):
    b = gitbox
    start(b)
    assert "「中止」である必要" in b.run(W, "status", "--id", "a-b", "--to", "中止", code=1)
    ceo(b, result="中止")
    to(b, "中止")
    b.run(W, "check")
    checked(b)  # 残す成果物があるときは、中止の後にも検品を受けられる
    b.run(W, "check")
    assert [c["text"] for c in b.get("records/a-b.json")["review"]["steps"][-1]["conditions"]] == ["残す成果物に誤りがなく、終わっていない所が書かれている"]  # 満たせなかった条件は、もう問わない
    for st in ("決定", "答え待ち"):
        assert "CEOが中止した作業は" in to(b, st, code=1)


# ---- マージ ----

@pytest.fixture
def merge(gitbox, monkeypatch):
    """GitHubの返事だけを差し替えて、pr.py merge を動かす。"""
    b, m = gitbox, load("work-record/scripts/pr.py")
    for x in (m.ops, m.record.ops, ops):
        monkeypatch.setattr(x, "ROOT", b.root)
    monkeypatch.setenv("AI_COMPANY_KIT_ROOT", str(b.root))
    monkeypatch.setenv("AI_COMPANY_KIT_TODAY", "2026-12-25")
    done = []

    def run(rid="a-b", action="merge"):
        head = commit(b)
        git(b.root, "push", "-q", "-u", "origin", "HEAD")
        names = git(b.root, "diff", "--name-status", "-M", "origin/main...HEAD").splitlines()
        files = [{"filename": n.split("\t")[-1], **({"previous_filename": n.split("\t")[1]} if n.startswith("R") else {})} for n in names]

        def gh(*a):
            if "PUT" in a:
                done.append(a)
                return {"message": "merged"}
            return files if "/files" in a[0] else {"merged": False, "head": {"sha": head}, "changed_files": len(files), "base": {"ref": "main"}, "mergeable": True} | run.pr
        monkeypatch.setattr(m, "gh", gh)
        monkeypatch.setattr(sys, "argv", ["pr.py", action, "--id", rid, "--number", "1"])
        return m.main()
    run.pr = {}
    return b, m, run, done


def ready(b, rid="a-b"):
    checked(b, rid), ceo(b, rid), to(b, "決定", rid)


def test_merge_ok(merge):
    b, _, run, done = merge
    b.put("business/x/note.md", "x")
    start(b)
    ready(b)
    assert run() == 0 and done


@pytest.mark.parametrize("change, message", [
    (lambda b: b.put("business/x/note.md", "変えた"), "承認の後に中身が変わっています"),
    (lambda b: b.put("CLAUDE.md", "変えた"), "本人がマージするファイル"),
    (lambda b: b.put("records/a-b.json", b.get("records/a-b.json") | {"result": "変えた"}), "承認の後に中身が変わっています"),
    (lambda b: git(b.root, "mv", "README.md", "business/x/README2.md"), "本人がマージするファイル"),
    (lambda b: b.put("business/x/CLAUDE.md", "変えた"), "本人がマージするファイル"),
    (lambda b: b.put(".mcp.json", "{}"), "本人がマージするファイル"),
    (lambda b: b.put("records/a-b.json", json.loads(json.dumps(b.get("records/a-b.json"), ensure_ascii=False).replace('"t": "t"', '"t": "書き換えた"'))), "承認の後に中身が変わっています"),
    (lambda b: b.put("records/a-b.json", b.get("records/a-b.json") | {"status": "作業中"}), "作業中"),
    (lambda b: b.put("records/a-b.json", b.get("records/a-b.json") | {"sample": True}), "見本の記録"),
])
def test_merge_refuses(merge, change, message):
    b, m, run, done = merge
    b.put("business/x/note.md", "x")
    start(b)
    ready(b)
    change(b)
    with pytest.raises(Exception, match=message):
        run()
    assert not done


def test_merge_refuses_undone_or_executable(merge):
    """承認した直しを消してmainと同じに戻した場合と、実行できるファイルに変えた場合も、承認の後の変更として止める。"""
    b, _, run, done = merge
    b.put("business/x/note.md", "古い"), commit(b), git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    b.put("business/x/note.md", "直した")
    start(b), ready(b)
    b.put("business/x/note.md", "古い")
    with pytest.raises(Exception, match="承認の後に中身が変わっています"):
        run()
    b.put("business/x/note.md", "直した")
    (b.root / "business/x/note.md").chmod(0o755)
    with pytest.raises(Exception, match="承認の後に中身が変わっています"):
        run()
    (b.root / "business/x/note.md").chmod(0o644)
    assert run() == 0 and done


def land(b, branch):
    """今のブランチをmainに入れ、次のブランチを作る。"""
    git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q"), git(b.root, "checkout", "-q", "-b", branch)


def test_merge_protects_what_main_has(merge):
    b, _, run, done = merge
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), land(b, "claude/a-b-2")
    good = b.get("records/a-b.json")
    d = json.loads(json.dumps(good))
    d["ask"][0]["choices"][0]["cost"] = "10,000円"  # 送った質問を書き換えてから、答えを加える
    b.put("records/a-b.json", d), commit(b)
    assert "まだ本人に送られていません" in answer(b, code=2)  # 命令では、答えを加えられない
    b.put("records/a-b.json", good), commit(b), answer(b)
    d = b.get("records/a-b.json")
    d["ask"][0]["choices"][0]["cost"] = "10,000円"  # 手で書き換えても、マージで止まる
    d["review"]["steps"][-1]["asked"] = ops.ask_print(d["ask"][0])
    b.put("records/a-b.json", d), commit(b), checked(b), ceo(b), to(b, "決定")
    with pytest.raises(Exception, match="答えのないまま消えたか変わっています"):
        run()
    d = json.loads(json.dumps(good))
    d["review"]["steps"][0]["t"] = "書き換えた"
    b.put("records/a-b.json", d), commit(b), answer(b), checked(b), ceo(b), to(b, "決定")
    with pytest.raises(Exception, match="mainにある前の結果"):
        run()
    b.put("records/a-b.json", good), commit(b), answer(b), b.put("records/a-b.json", b.get("records/a-b.json") | {"sum": "変えた"}), commit(b), ceo(b), to(b, "決定")
    with pytest.raises(Exception, match="答えを加えるだけのPR"):
        run()
    assert not done


@pytest.fixture
def no_inspection(merge, monkeypatch):
    """マージの直前の機械の検査だけを飛ばす。検査そのものは、別のテストで調べる。"""
    real, m = subprocess.run, merge[1]
    monkeypatch.setattr(m.subprocess, "run", lambda cmd, **k: SimpleNamespace(returncode=0, stdout="", stderr="") if "inspection.py" in str(cmd) and "run" in cmd else real(cmd, **k))


def test_merge_records_of_what_was_done(merge, no_inspection):
    """投稿した、送った、公開した、という事実を足すだけのPRは、承認をやり直さずにマージできる。前の行を変えたら止まる。"""
    b, m, run, done = merge
    log, product = "business/x/marketing/posted.json", "business/x/product.json"
    facts = {"business": "x", "stage": "予定", "price": "月980円", "can": ["a"], "checked": "2026-12-01", "checked_how": "h", "next": {"price": "月480円", "checked_how": "h2"}}
    release, started = "business/x/release.json", "business/x/started.json"
    b.put(log, [{"id": 1}]), b.put(product, facts)
    start(b), ready(b), land(b, "claude/a-b-2")
    b.put(started, {"date": "2026-12-25"})
    with pytest.raises(Exception, match="「需要を確かめる計画」に本人が進めると答えた記録のid"):
        run()
    (b.root / started).unlink()
    b.put(product, ops.released(facts, "2026-12-25"))
    with pytest.raises(Exception, match="「公開」に本人が進めると答えた記録のid"):
        run()
    plan = "business/x/validation.json"
    b.put(product, facts), b.put(release, {"owner_record": "a-b"}), b.put(plan, {"owner_record": "a-b"})
    d = b.get("records/a-b.json")
    d["ask"] = [ASK, ASK | {"about": "需要を確かめる計画", "target": plan}]
    d["review"]["steps"] += [{"who": "本人", "res": "答え", "t": "いいよ", "about": q["about"], "target": q["target"], "choice": "進める", "go": True, "asked": ops.ask_print(q), "print": ops.fingerprint(b.root / q["target"])} for q in d["ask"]] + [{"who": "CEO", "res": "承認", "t": "t"}]
    b.put("records/a-b.json", d), commit(b), land(b, "claude/a-b-4")  # 2つの質問に、本人が進めると答えている
    b.put(log, [{"id": 1}, {"id": 2}]), b.put(product, ops.released(facts, "2026-12-25")), b.put("business/x/started.json", {"date": "2026-12-25"})
    assert run() == 0 and done
    b.put(log, [{"id": 9}, {"id": 2}])
    with pytest.raises(Exception, match="records/a-b.json がありません"):
        run()
    b.put(log, [{"id": 1}, {"id": 2}]), b.put(product, ops.released(facts, "2026-12-25") | {"price": "月1円"})
    with pytest.raises(Exception, match="records/a-b.json がありません"):
        run()
    b.put(product, ops.released(facts, "2026-12-25")), commit(b), land(b, "claude/a-b-3")
    b.put(product, facts)
    assert run() == 0  # 公開を元に戻したときの、事実の戻し


def test_pr_check_before_and_after_owner_merges(merge, no_inspection):
    b, m, run, done = merge
    b.put("CLAUDE.md", "直した")
    start(b), ready(b)
    go = lambda **pr: (run.pr.update(pr), run(action="check"))[1]  # noqa: E731
    assert go() == 0 and not done
    head = git(b.root, "rev-parse", "HEAD")
    git(b.root.parent / "me/ops.git", "config", "uploadpack.allowAnySHA1InWant", "true")
    def merged(change=None):
        git(b.root, "checkout", "-q", "-B", "m", "origin/main"), git(b.root, "merge", "-q", "--no-ff", "--no-commit", "claude/a-b")
        if change:
            b.put("CLAUDE.md", change)
        sha = commit(b)
        git(b.root, "push", "-q", "-f", "origin", "HEAD:refs/heads/tmp"), git(b.root, "checkout", "-q", "claude/a-b")
        return sha
    assert go(merged=True, head={"sha": head}, merge_commit_sha=merged()) == 0
    with pytest.raises(Exception, match="承認したものと違います"):
        go(merged=True, head={"sha": head}, merge_commit_sha=merged("別の中身"))


def test_merge_refuses_other_record_and_old_main(merge):
    b, m, run, done = merge
    start(b)
    ready(b)
    assert run() == 0
    git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q")
    git(b.root, "checkout", "-q", "-b", "claude/z", "origin/main")
    b.put("business/x/other.md", "確かめていない")
    done.clear()
    with pytest.raises(Exception, match="別の作業の承認では"):
        run("a-b")
    git(b.root, "checkout", "-q", "-b", "claude/y", "origin/main~1")
    with pytest.raises(Exception, match="取り込んでいない変更|別の作業"):
        run("a-b")
    assert not done


def test_merge_answer_only_needs_ceo(merge):
    """答えを書き足しただけのPRは、CEOの承認だけでマージできる。成果物も変えたら検品が要る。"""
    b, m, run, done = merge
    b.put("business/x/release.json", {"v": 1})
    start(b, ask=[ASK])
    checked(b), ceo(b), to(b, "答え待ち")
    git(b.root, "push", "-q", "origin", "HEAD:main"), git(b.root, "fetch", "-q"), git(b.root, "checkout", "-q", "-b", "claude/a-b-2")
    answer(b)
    b.put("records/a-b.json", b.get("records/a-b.json") | {"result": "進めることに決まりました"}), commit(b)
    ceo(b), to(b, "決定")
    b.put("business/x/extra.md", "確かめていない")
    with pytest.raises(Exception, match="中身が変わっています|分かりません"):
        run()
    (b.root / "business/x/extra.md").unlink()
    assert run() == 0 and done


def test_merge_stopped_needs_inspection_after_change(merge):
    b, m, run, done = merge
    b.put("business/x/note.md", "x")
    start(b)
    ceo(b, result="中止"), to(b, "中止")
    with pytest.raises(Exception, match="検品の承認が要ります"):
        run()
    checked(b)
    b.put("business/x/note.md", "変えた")
    with pytest.raises(Exception, match="中身が変わっています"):
        run()
    b.put("business/x/note.md", "x")
    assert run() == 0 and done


def test_pr_body(tmp_path):
    m = load("work-record/scripts/pr.py")
    f = tmp_path / "b.md"
    f.write_text("# 変更前\n何もありません。ここに書きます。\n# 変更後\n作りました。ここに書きます。\n# 理由\n")
    with pytest.raises(Exception, match="理由、確かめたこと"):
        m.body_of(str(f))


# ---- ページ ----

def test_page_shows_question_and_escapes(gitbox):
    b = gitbox
    b.put("records/page.json", {"url": "https://x"})
    b.put("business/x/plan.md", "# 計画\n\n| 値段 | 人数 |\n|---|---|\n| 980円 | 226人 |\n\n- <b>太字</b>の計画\n")
    start(b, ask=[ASK], sum="<script>alert(1)</script>", doc="business/x/plan.md")
    checked(b), ceo(b), to(b, "答え待ち")
    b.run(G, "build", "--offline")
    html = (b.root / "dist/index.html").read_text()
    assert "あなたに決めてほしいこと" in html and "進めてよいか" in html and "<script>alert(1)" not in html
    assert '<td data-l="値段">980円</td>' in html and "<b>太字" not in html and "開いて比べたもの" in html
    answer(b)
    b.run(G, "build", "--offline")
    html = (b.root / "dist/index.html").read_text()
    assert "あなたの答え：進める" in html and "あなたの答え：「進める」" in html  # 作業のページと、一覧の両方
    assert "最新のmainと違います" in b.run(G, "build", code=2)  # マージしていない記録は、ページに載せない


# ---- 権限 ----

def test_permission(gitbox):
    b = gitbox
    start(b)
    item = {"kind": "サイト", "name": "www.e-stat.go.jp", "use": "人口を調べる", "mode": "読むだけ", "if_not": "人口を調べられません", "until": "調査が終わるまで", "cost": "なし"}
    run = lambda *x, code=0, **kw: b.run(Q, "--input", b.put("../r.json", {"record": "a-b", "work": "調査", "thread": "困りごとの調査", "why_now": "困っている人の数を調べるためです", "items": list(x), "steps": []} | kw), code=code)  # noqa: E731
    out = run(item, item | {"name": "www.meti.go.jp"})
    assert "```text\nwww.e-stat.go.jp\nwww.meti.go.jp\n```" in out and out.count("「Network access」") == 1 and "全て許可する" in out and "スレッド「困りごとの調査」を開く" in out
    assert "くわしい説明：" not in out  # まだページに載っていない作業のリンクを付けない
    b.run(W, "answer", "--id", "a-b", "--about", "権限", "--target", "権限の追加1", "--choice", "全て許可する", "--text", "いいよ")
    assert "why_wide" in run(item | {"name": "*.go.jp"}, code=1)
    assert "www.example.com の形" in run(item | {"name": "https://a.jp/"}, code=1)
    assert "費用がかかります" in run(item | {"cost": "月500円"}) and "費用がかかります" not in run(item | {"cost": "0円"})
    assert "鍵の値" in run(item | {"kind": "鍵", "name": "K", "to": "api.a.jp", "get": ["https://a.jp/keys を開き、「Create key」を押す"], "use": "sk_live_" + "a" * 20}, code=1)
    assert "to に、鍵を送る先" in run(item | {"kind": "鍵", "name": "K"}, code=1)
    out = run(item | {"kind": "鍵", "name": "BUFFER_API_KEY", "to": "api.a.jp", "get": ["https://a.jp/keys を開き、「Create key」を押す"]})
    assert "Allowed websites: api.a.jp\nHeader name: Authorization\nPrefix: Bearer" in out
    assert "Header name: X-Key\nPrefix: （空にする）" in run(item | {"kind": "鍵", "name": "K", "to": "api.a.jp", "get": ["https://a.jp/keys を開き、「Create key」を押す"], "header": "X-Key"})
    out = run(item | {"kind": "新しいリポジトリ", "name": "me/shop"}, item | {"kind": "環境変数", "name": "OWNER_NAME"})
    assert out.index("github.com/new") < out.index("settings/installations") and "```text\nshop\n```" in out and "OWNER_NAME=" in out and "新しいスレッドで続き" in out
    assert "steps に" in run(item | {"kind": "定期実行", "name": "毎朝の確認"}, code=1)
    assert "あなたにしてもらう操作" not in run(item | {"kind": "検索と公開ページを読むこと", "name": "検索"})
    assert "ファイルがありません" in run(item, code=2, record="zz")


# ---- 検品 ----

def verdict(**kw):
    return {"record": "a", "commits": {"me/ops": "x"}, "result": "承認", "conditions": [{"text": "c", "met": "満たす", "where": "w"}], "opened": [{"what": "w", "compared": "c", "match": "一致"}], "findings": [], "blocked": [], **kw}


FIND = {"where": "w", "problem": "p", "evidence": "e", "needed": "n"}


@pytest.mark.parametrize("kw, want", [
    ({}, None), ({"opened": [{"what": "w", "compared": "c", "match": "不一致"}]}, "差し戻し"), ({"findings": [FIND | {"level": "重大"}]}, "差し戻し"), ({"findings": [FIND | {"level": "任意"}]}, None),
    ({"blocked": [{"what": "w", "need": "n"}]}, "許可待ち"), ({"conditions": [{"text": "c", "met": "満たさない", "where": "w"}]}, "差し戻し"), ({"conditions": [{"text": "c", "met": "確かめられない", "where": "w"}]}, "許可待ち"),
])
def test_verdict(box, kw, want):
    out = box.run(N, "verdict", "--input", box.put("v.json", verdict(**kw)), code=1 if want else 0)
    assert not want or f"「{want}」になります" in out


def test_verdict_needs_opened_sources(box):
    assert "opened" in box.run(N, "verdict", "--input", box.put("v.json", verdict(opened=[])), code=1)


def test_inspection_picks_checks():
    m = load("inspection/scripts/inspection.py")
    files = ["business/research/a.md", "business/research/a.json", "business/app/validation.json", "business/app/index.html", "business/app/tokusho.html", "business/app/marketing/scope-x.json", "business/app/sales/scope.json",
             "business/app/release.json", "knowledge/automation.json", "business/app/sold.md", "business/app/invite.txt", "business/app/memo.txt"]
    assert [n for n, _ in m.plan(files)] == ["作業の記録", "調査 a", "需要の確認 app", "紹介ページ app index", "法律で必要なページ app tokusho", "投稿の範囲 app x", "営業の範囲 app", "公開の計画 app", "自動化の一覧", "登録した人への案内 app", "機械の検査なし：business/app/memo.txt"]


def test_every_inspection_command_exists(box):
    """検品が動かす命令が、本当にあるか。命令の名前を変えたときに、検品が必ず失敗するのを防ぐ。"""
    m = load("inspection/scripts/inspection.py")
    for _, label, cmd in m.RULES:
        r = subprocess.run([sys.executable, str(m.S / cmd[0]), *(x.replace("{0}", "zz").replace("{1}", "privacy" if "ページ" in label else "2026-12-25" if "改善" in label else "x").replace("{path}", "/none") for x in cmd[1:])], capture_output=True, text=True, env=os.environ | {"AI_COMPANY_KIT_ROOT": str(box.root)})
        assert "invalid choice" not in r.stderr and "unrecognized" not in r.stderr and "the following arguments" not in r.stderr, (label, r.stderr)


def test_inspection_run_without_git(box):
    box.put("business/research/zz.json", {})
    assert "| 調査 zz | 失敗 |" in box.run(N, "run", "--files", "business/research/zz.json", code=1)


def test_inspection_finds_keys_everywhere(gitbox):
    """どの検査にも当てはまらないファイルと、途中のcommitの鍵も見つける。値は表示しない。"""
    b, key = gitbox, "sk_live_" + "a" * 24
    run = lambda code: b.run(N, "run", "--base", "main", code=code)  # noqa: E731
    b.put("business/x/memo.txt", f"鍵 {key}"), commit(b)
    out = run(1)
    assert "business/x/memo.txt：Stripeの鍵" in out and key not in out
    b.put("business/x/memo.txt", "連絡先 a@kakei.jp　api_key = abcd1234efgh"), commit(b)
    out = run(1)
    assert "途中のcommit" in out and key not in out and "メールアドレスらしい文字" in out and "鍵かパスワードらしい値" in out
    git(b.root, "reset", "-q", "--soft", "main"), commit(b)
    assert "| 鍵と個人情報 | 通過 |" in run(None)


def test_inspection_of_reply(box, tmp_path):
    assert "--business、--case、--reply" in box.run(N, "run", "--reply", "r.txt", code=2)
    assert "| 問い合わせの回答 | 失敗 |" in box.run(N, "run", "--business", "b", "--case", tmp_path / "c.json", "--reply", tmp_path / "r.txt", code=1)


def test_inspection_shows_answers_and_words(gitbox):
    b = gitbox
    start(b, ask=[ASK]), checked(b), ceo(b), to(b, "答え待ち"), answer(b, "条件付き")
    b.run(W, "feedback", "--id", "a-b", "--text", "色が違うよ"), commit(b)
    out = b.run(N, "template", "--id", "a-b", "--out", b.root.parent / "t.json")
    assert "| 進めてよいか | 条件付き | よい | いいよ |" in out and "- 色が違うよ" in out


# ---- 単純作業 ----

def test_batch(box):
    items = [{"key": f"k{i}", "input": str(i)} for i in range(5)]
    box.run(B, "split", "--items", box.put("i.json", items), "--size", "2", "--out", "w")
    for i in (1, 2, 3):
        box.put(f"w/result-00{i}.json", [{"key": x["key"], "seen": x["input"], "output": int(x["input"]), "skipped": ""} for x in box.get(f"w/part-00{i}.json")])
    box.run(B, "merge", "--out", "w", "--to", "all.json")  # 数字の0も、処理した結果として数える
    assert [x["key"] for x in box.get("all.json")] == [x["key"] for x in items]
    box.run(B, "merge", "--out", "w", "--to", "all.json", code=2)
    box.put("w/result-002.json", [{"key": "k2", "seen": "2", "output": "a", "skipped": ""}, {"key": "k2", "seen": "2", "output": "a", "skipped": "b"}, {"key": "zz", "seen": "2", "output": "a", "skipped": ""}])
    out = box.run(B, "check", "--out", "w", code=1)
    assert "「k2」の結果が2件" in out and "「k3」の結果が0件" in out and "頼んでいない結果" in out and "どちらか1つ" in out
    box.put("w/result-002.json", [{"key": "k2", "seen": "3", "output": "a", "skipped": ""}])
    assert "別の件の結果" in box.run(B, "check", "--out", "w", code=1)
    box.run(B, "redo", "--out", "w", "--result", box.put("w/redo-1.json", [{"key": k, "seen": k[1], "output": "a", "skipped": ""} for k in ("k2", "k3")]))
    box.run(B, "check", "--out", "w")
    box.put("w/result-002.json", {"k2": "a"})
    assert "一覧（[]）で書かせて" in box.run(B, "check", "--out", "w", code=1)
    box.put("w/result-009.json", [])
    assert "同じ番号の part がありません" in box.run(B, "check", "--out", "w", code=1)
    box.run(B, "split", "--items", "i.json", "--out", "w", code=2)


def test_batch_seen_uses_the_end_when_starts_are_same(box):
    """画像の場所は始めが同じため、始めの文字を写させても、隣の画像の結果と取り違えたことが分からない。"""
    items = [{"key": f"k{i}", "input": f"images/2026-12/receipt_{i:04}.jpg"} for i in range(4)]
    assert "終わりの12文字を写させて" in box.run(B, "split", "--items", box.put("i.json", items), "--out", "w")
    rows = [{"key": x["key"], "seen": x["input"][-12:], "output": str(i), "skipped": ""} for i, x in enumerate(items)]
    box.put("w/result-001.json", rows)
    box.run(B, "check", "--out", "w")
    box.put("w/result-001.json", [rows[0] | {"seen": rows[1]["seen"]}, *rows[1:]])
    assert "終わりの12文字と違います" in box.run(B, "check", "--out", "w", code=1)
    assert "見つかりません" in box.run(B, "split", "--items", box.put("j.json", [{"key": k, "input": "同じ"} for k in "ab"]), "--out", "w2")


def test_batch_lazy_results(box):
    box.run(B, "split", "--items", box.put("i.json", [{"key": f"k{i}", "input": str(i)} for i in range(10)]), "--out", "w")
    box.put("w/result-001.json", [{"key": f"k{i}", "seen": str(i), "output": "良い", "skipped": ""} for i in range(10)])
    assert "10件のうち10件が同じ結果" in box.run(B, "check", "--out", "w")
    box.put("w/result-001.json", [{"key": f"k{i}", "seen": str(i), "output": "", "skipped": "分からない"} for i in range(10)])
    assert "10件が処理されていません" in box.run(B, "check", "--out", "w", code=1)
