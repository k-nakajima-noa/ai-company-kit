"""問い合わせの個人情報を隠し、本人に聞くべき内容を担当に1つずつ答えさせ、回答を送ってよいかを調べる。

  new-scope --business 事業                                  返信の送り方と、受け取りの連絡の文（scope.json）のひな形を作る。事業ごとに1回
  scope     --business 事業                                  範囲の書き方を調べる（本人に聞く前と、検品で使う）
  receipt   --business 事業 [--emergency]                    本人が決めた、受け取りの連絡の文を出す。--emergency は、けがや火災のときの文
  intake    --in 問い合わせ.txt --out DIR --names 名前1,名前2   個人情報を隠した記録を作る。人の名前がなければ --names なし
  known     --business 事業 --case case.json                 同じ機能か原因の、過去の問い合わせを探す
  split     --case case.json --reply 回答.txt                回答を1文ずつに分け、担当が種類を選ぶ一覧（sentences）を入れる
  reply     --business 事業 --case case.json --reply 回答.txt   送ってよい状態かを調べる
  log       --business 事業 --case case.json                 回答した後に、本文を除いて、聞かれたことと原因だけを残す
"""

import argparse
import hashlib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

ASK = {
    "お金": "返金、請求の誤り、二重の引き落とし、値引き、請求書",
    "契約": "解約、退会、契約の変更、特別な対応",
    "個人情報": "情報の開示、訂正、削除。ほかの人の情報が見えた、漏れた",
    "法律と苦情": "弁護士、行政の窓口、権利の侵害、訴え",
    "安全": "けが、火災、体調、命にかかわること",
    "取材と提携": "取材、掲載、提携、買収",
}
# 見落としを知らせるための言葉。担当の答えの代わりにはしない
HINT = {
    "お金": r"返金|返して|返し(ほし|欲し)|払い戻|引き落と|請求|課金|二重|2回|値引|割引|領収|無料に",
    "契約": r"解約|退会|やめたい|辞めたい|止めたい|停止|契約|プラン(の|を)変",
    "個人情報": r"消して|削除して|開示|訂正|漏(え|れて)|流出|(他|ほか|別)の(人|方|先生|会社).{0,20}(見え|表示|届)|知らない(人|名前)",
    "法律と苦情": r"弁護士|訴(え|訟)|損害|内容証明|消費(生活|者)センター|警察|違法|著作権|商標|通報",
    "安全": r"けが|怪我|やけど|火傷|発火|煙|感電|救急|倒れ|死",
    "取材と提携": r"取材|掲載|提携|買収|メディア",
}
KINDS = ["不具合", "使い方", "要望", "その他"]
YESNO = {"answer": ("one", ["はい", "いいえ"]), "why": "text"}
REPLY = ["確かめた事実", "商品の事実", "済んだこと", "これからすること", "お願いか質問", "あいさつかおわび"]
NEED = {"確かめた事実": "どう確かめたか", "済んだこと": "実行した後に確かめた画面か記録", "これからすること": "必ずできると言える根拠"}
CASE = {
    "id": "text", "body": "text", "hidden": ("texts", 0), "feature": "text", "kind": ("one", KINDS), "ask": {k: YESNO for k in ASK},
    "asked": ("list", {"q": "text", "a": "text"}, 1), "cause": "text", "evidence": "text", "now": "text", "owner_record?": "any", "sentences": ("list", ops.SENTENCE, 1),
}
SCOPE = {"business": "text", "owner_record": "text", "channel": "text", "receipt": "text", "emergency": "text"}
RECEIPT = "お問い合わせを受け取りました。内容を確かめてから、このメールへの返信でお答えします。追加で伝えたいことがあれば、このメールに返信してください。"
EMERGENCY = "すぐに使うのをやめて、安全な場所に離れてください。けがや火災があるときは、先に119番に電話してください。お問い合わせは受け取りました。内容を確かめて、このメールへの返信でご連絡します。"
CALLED = re.compile(r"[一-龠々ァ-ヶーA-Za-z]{1,8}(?:[ぁ-ん]{1,4})?(?:さん|さま|様|ちゃん|くん|君|先生)(?![ァ-ヶ])|[ぁ-ん]{2,4}(?:ちゃん|くん)")
# 種類の選び間違いを知らせるための言葉。担当の判断の代わりにはしない
DONE = re.compile(r"(し|いたし|し終え)(まし|ておりまし)た|済み(です|ました)|(なり|でき|止まり|消え|戻り)ました")
WILL = re.compile(r"[しりちいきみ](ます|たします)(?!か)|予定|次第|つもり|二度と|早急|至急|近日")
INTERNAL = re.compile(r"Traceback|SQLSTATE|stack trace|localhost|/home/|records/|CEO|検品|スレッド|プロンプト|本人の答え|担当のAI")


def intake(text: str, names: list[str]) -> dict:
    body, found = ops.hide(text)
    for n in sorted(names, key=len, reverse=True):
        body, k = re.subn(r"\s*".join(map(re.escape, ops.unicodedata.normalize("NFKC", n))), "［名前］", body)
        if not k:
            raise ops.OpsError(f"--names の「{n}」が、文の中に見つかりません。書かれているとおりに渡してください")
        found.append("名前")
    return {"id": "case-" + hashlib.sha256(text.strip().encode()).hexdigest()[:8], "body": body.strip(), "hidden": sorted(set(found)), "feature": "", "kind": "｜".join(KINDS), "ask": {k: {"answer": "はい｜いいえ", "why": ""} for k in ASK},
            "asked": [{"q": "", "a": ""}], "cause": "", "evidence": "", "now": "", "owner_record": "", "sentences": []}


def hints(body: str) -> dict[str, str]:
    return {k: m.group(0) for k, rx in HINT.items() if (m := re.search(rx, body))}


def names_of(case_file: str) -> list[str]:
    """intake で隠した名前。作業フォルダにだけ残し、リポジトリに残す文に入っていないかを調べるのに使う。"""
    f = Path(case_file).with_suffix(".names")
    return [n for n in ops.read(f).splitlines() if n.strip()] if f.is_file() else []


def scope_of(b: str, pb: ops.Problems, waiting_ok: bool = False) -> dict:
    """AIがお客さんに返信してよいかの、本人の答え。"""
    f = ops.ROOT / "business" / ops.slug(b, "business") / "support" / "scope.json"
    d = ops.load(f)
    if ops.check(d, SCOPE, "問い合わせの範囲", pb):
        ops.owner_decided(d["owner_record"], "問い合わせの範囲", f.relative_to(ops.ROOT).as_posix(), pb, "問い合わせの範囲", waiting_ok=waiting_ok)
        for k, label in (("receipt", "受け取りの連絡"), ("emergency", "けがや火災のときの連絡")):
            for t in ops.sentences(d[k]):
                if DONE.search(t.replace("受け取りました", "")) or re.search(r"\d|予定|次第|二度と|早急|至急|近日", t.replace("119番", "")):
                    pb.error(label, f"受け取ったこと、連絡の方法、安全の案内のほかの、期限や約束を書かないでください：「{t}」")
    return d


def check_reply(b: str, case: dict, reply: str, names: list[str], pb: ops.Problems) -> None:
    if not ops.check(case, CASE, "問い合わせ", pb):
        return
    scope_of(b, pb)
    pb.note("問い合わせの文（個人情報を隠した後の全文）", "\n　　" + case["body"].replace("\n", "\n　　"))
    found = hints(case["body"])
    pb.listed("本人に聞くことの判断", "上の全文と合うかを、1つずつ見てください", [f"{k}：{case['ask'][k]['answer']}（理由：{case['ask'][k]['why']}）" + (f"　★文に「{found[k]}」があります" if k in found and case["ask"][k]["answer"] == "いいえ" else "") for k in ASK])
    yes = [k for k in ASK if case["ask"][k]["answer"] == "はい"]
    if yes and not case.get("owner_record"):
        pb.error("本人の答え", f"{'、'.join(yes)}に当たります。本人に聞き、答えの記録のidを owner_record に書いてから回答してください")
    elif yes:
        ops.owner_decided(case["owner_record"], "問い合わせ", case["id"], pb, "本人の答え")
    prod, flat = ops.product(b), ops.normalize(reply)
    given = [*prod["names"], prod["what"], prod["for_whom"], prod["price"], prod["tax"], *prod["can"], *prod["cannot"]]
    facts = {ops.normalize(v) for v in given}
    for x in case["asked"]:
        if ops.normalize(x["a"]) not in flat:
            pb.error("聞かれたこと", f"「{x['q'][:40]}」への答えの文（a）が、回答にありません。回答の中の文をそのまま写してください")
        else:
            pb.note("聞かれたこと", f"質問に答えているかを見てください：「{x['q'][:60]}」→「{x['a'][:80]}」")
    judged = []
    for x in ops.match_sentences("回答", reply, case["sentences"], REPLY, pb):
        s, kind, basis = ops.hide(x["s"])[0], x["kind"], ops.hide(str(x.get("basis") or "").strip())[0]
        if kind == "商品の事実" and ops.normalize(basis) not in facts:
            pb.error("回答", f"basis に、商品の事実（product.json）の文をそのまま写してください：「{s[:50]}」")
        elif kind == "商品の事実" and (lack := sorted(ops.numbers(s) - ops.numbers(" ".join(given)))):
            pb.error("回答", f"商品の事実にない数字です：{'、'.join(lack)}（「{s[:50]}」）")
        elif kind in NEED and not basis:
            pb.error("回答", f"basis に、{NEED[kind]}を書いてください：「{s[:50]}」")
        elif kind != "済んだこと" and DONE.search(s) or kind != "これからすること" and WILL.search(s) or kind == "あいさつかおわび" and re.search(r"\d", s):
            judged.append(f"★「{s[:100]}」：{kind}" + (f"←{basis[:60]}" if basis else ""))
        else:
            judged.append(f"「{s[:100]}」：{kind}" + (f"←{basis[:60]}" if basis else ""))
    pb.listed("回答", "種類と根拠が合っているかを、1文ずつ見てください（★は、別の種類かもしれない言葉があるもの）", judged)
    for n in names:
        if ops.normalize(n) in flat:
            pb.note("名前", "問い合わせに書かれた人の名前が入っています。あて名として正しいか、ほかの人の名前ではないかを確かめてください")
    for m in INTERNAL.finditer(reply):
        pb.error("内部の情報", f"お客さんに見せない言葉です：「{m.group(0)}」")
    for n in ops.find_secrets(reply):
        pb.error("鍵", f"{n}が入っています")
    if ops.guess_secrets(reply):
        pb.note("鍵", f"{ops.GUESSED}が入っています。お客さんに送ってよいものかを確かめてください")
    for name, _ in ops.find_personal(reply):
        pb.note("個人情報", f"{name}が入っています。こちらの窓口の連絡先かを確かめてください")
    if not 40 <= len(reply.strip()) <= 1200:
        pb.note("長さ", f"{len(reply.strip())}字です。短すぎて伝わらないか、長すぎて読まれないかを見てください")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new-scope", "scope", "receipt", "intake", "known", "split", "reply", "log"])
    ap.add_argument("--emergency", action="store_true")
    ap.add_argument("--in", dest="src")
    ap.add_argument("--reply", dest="reply_file")
    for k in ("out", "case", "names", "business"):
        ap.add_argument("--" + k)
    a = ap.parse_args()
    if a.action == "intake":
        if not a.src or not a.out or not a.names:
            raise ops.OpsError("--in、--out、--names を渡してください。元の文を読み、書かれた人の名前（子どもや相手の名前も）を全て --names に書きます。なければ --names なし")
        out = Path(a.out).resolve()
        if out.is_relative_to(ops.ROOT.resolve()) or Path(a.src).resolve().is_relative_to(ops.ROOT.resolve()):
            raise ops.OpsError("元の文と作業中の記録は、リポジトリの外に置いてください。gitの履歴に個人情報が残るためです")
        r = intake(ops.read(a.src), [] if a.names == "なし" else [n for n in re.split(r"[,、]", a.names) if n.strip()])
        f = out / f"{r['id']}.json"
        if f.exists():
            raise ops.OpsError(f"同じ文の問い合わせが、すでにあります：{f}")
        ops.save(f, r)
        ops.save(f.with_suffix(".names"), "" if a.names == "なし" else "\n".join(n.strip() for n in re.split(r"[,、]", a.names) if n.strip()))
        print(f"作りました：{f}\n隠した情報：{'、'.join(r['hidden']) or 'なし'}\n\n隠した後の文：\n{r['body']}\n\n残っている個人情報がないかを読んで確かめ、次の全てに「はい」か「いいえ」と理由を書いてください。「はい」が1つでもあれば、回答の前に本人に聞きます。")
        if left := sorted({m.group(0) for m in CALLED.finditer(r["body"])}):
            print(f"確認　名前かもしれない言葉が残っています：{'、'.join(left)}。人の名前なら、作ったファイルを消し、--names に加えてもう一度動かしてください")
        found = hints(r["body"])
        print(ops.table(["本人に聞くこと", "当たるもの", "文の中の手がかり"], [[k, v, found.get(k, "")] for k, v in ASK.items()]))
        return 0
    if a.action in ("new-scope", "scope", "receipt"):
        if not a.business:
            raise ops.OpsError("--business を渡してください")
        if a.action == "new-scope":
            f = ops.ROOT / "business" / ops.slug(a.business, "business") / "support" / "scope.json"
            print(f"作りました：{ops.save(f, ops.blank(SCOPE) | {'business': a.business, 'receipt': RECEIPT, 'emergency': EMERGENCY}, new=True)}")
            return 0
        pb = ops.Problems()
        d = scope_of(a.business, pb, waiting_ok=a.action == "scope")
        code = pb.finish("範囲の書き方に問題はありません")
        if a.action == "receipt" and code == 0:
            print("\n" + d["emergency" if a.emergency else "receipt"])
        return code
    if not a.case:
        raise ops.OpsError("--case を渡してください")
    case = ops.load(a.case)
    if a.action in ("known", "log"):
        if not a.business:
            raise ops.OpsError("--business を渡してください")
        f = ops.ROOT / "business" / ops.slug(a.business, "business") / "support" / "log.json"
        past, pb = ops.load(f) if f.is_file() else [], ops.Problems()
        if a.action == "known":
            words = " ".join(str(case.get(k) or "") for k in ("feature", "cause", "now")) + " ".join(x["q"] for x in case.get("asked") or [])
            rows = []
            for c in past:
                same = [w for w, k in (("同じ機能", "feature"), ("同じ原因", "cause")) if case.get(k) and ops.normalize(c[k]) == ops.normalize(str(case[k]))]
                near = ops.similarity(words, " ".join([c["feature"], c["cause"], c["now"], *c["asked"]]))
                if same or near >= 0.15:
                    rows.append((len(same), near, [c["date"], "、".join(same) or "内容が近い", c["feature"], "、".join(c["asked"]), c["cause"], c["now"]]))
            rows.sort(key=lambda t: (-t[0], -t[1]))
            print(ops.table(["日付", "似ている点", "機能", "聞かれたこと", "原因", "今できる方法"], [r for *_, r in rows[:10]]) if rows else "似た問い合わせはありません")
            if len(rows) >= 2:
                print("確認　今回を含めて3件以上あります。回答だけで終えず、画面か説明の改善を提案してください")
            return 0
        if not ops.check(case, CASE, "問い合わせ", pb):
            return pb.finish("")
        row = {"date": ops.today().isoformat(), "kind": case["kind"], "feature": case["feature"], "asked": [x["q"] for x in case["asked"]], "cause": case["cause"], "now": case["now"]}
        text = " ".join([row["feature"], row["cause"], row["now"], *row["asked"]])
        if found := [n for n, _ in ops.find_personal(text)] + ops.find_secrets(text) + ([ops.GUESSED] if ops.guess_secrets(text) else []) + ["お客さんが書いた名前" for n in names_of(a.case) if ops.normalize(n) in ops.normalize(text)]:
            raise ops.OpsError(f"残す項目（feature、asked、cause、now）に、{'、'.join(found)}が入っています。個人が分からない書き方にしてください")
        print(f"残しました：{ops.save(f, past + [row])}\n問い合わせの本文は残していません。その人だけの事情が書かれていないかを読んで確かめてください")
        return 0
    if not a.reply_file:
        raise ops.OpsError("--reply を渡してください")
    text = ops.read(a.reply_file)
    if a.action == "split":
        case["sentences"] = ops.split_into(text, case.get("sentences"))
        print(f"書き込みました：{ops.save(a.case, case)}\n{len(case['sentences'])}文の kind を、{'・'.join(REPLY)} から選んでください。basis には、" + "、".join(f"「{k}」なら{v}" for k, v in NEED.items()) + "を書きます")
        return 0
    if not a.business:
        raise ops.OpsError("--business を渡してください")
    pb = ops.Problems()
    check_reply(a.business, case, text, names_of(a.case), pb)
    return pb.finish("機械で分かる問題はありません。聞かれたことに答えているかは、読んで確かめてください")


if __name__ == "__main__":
    ops.run(main, alone=True)
