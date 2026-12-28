"""営業の相手、文面、見積もりが、本人の決めた範囲と法律の表示に合うかを調べる。

  new-scope --business 事業                          本人に決めてもらう範囲（scope.json）のひな形を作る
  scope     --business 事業                          範囲の書き方を調べる（本人に聞く前と、検品で使う）
  new-leads --business 事業 --name 名前              相手の一覧（leads-名前.json）のひな形を、gitに入らない dist/ に作る
  page      --business 事業 --leads dist/…/leads-名前.json   宛先と連絡先を隠した一覧を business/ に作り、連絡先のページの文を1文ずつ、断る文かを担当が判断する形（judged）で入れる。この後は business/ の一覧を使う
  split     --business 事業 --leads leads-名前.json  文面を1文ずつに分け、担当が種類を選ぶ一覧（sentences）を入れる
            page と split は、business/ の一覧に書かれた宛先も dist/ に移し、元に戻せない印だけを残す
  leads     --business 事業 --leads leads-名前.json  送ってよい相手と、文面を調べる
  fill      --business 事業 --leads leads-名前.json  検査に通った文面の {{氏名}} などを、環境変数の値に替えて dist/ に出す（リポジトリに入らない）。見積もりは --input
  record    --business 事業 --leads leads-名前.json  送ったものを残す（次の件数と重なりの検査に使う）
  replied   --business 事業 --company 名前           返信が来たことを残す
  refused   --business 事業 --company 名前 --url アドレス --text 断られた日と要点   今後の連絡を断った会社を、全ての事業で共通の一覧に残す
  restart   --business 事業 --text 変えた点          返信がなくて止めた営業を、文面か相手を変えて始め直す
  new-quote --business 事業 --name 名前              見積もりのひな形を作る
  quote     --business 事業 --input quote-名前.json  見積もりを計算し、本人の範囲に収まるかを調べる
"""

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import unicodedata
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

SENDER = {"name": "text", "address": "text", "contact": "text"}
SCOPE = {"business": "text", "owner_record": "text", "target": "text", "message_pattern": "text", "per_day": "int", "max_discount": "rate",
         "min_unit_price": "money", "tax_rate": ("one", [0, 0.08, 0.1]), "tax_included": "bool", "earliest_delivery_days": "int", "until": "date", "sender": SENDER}
CHANNEL = ["問い合わせフォーム", "公開されたメールアドレス", "相手からの連絡への返信"]
LEAD = {"company": "text", "url": "web", "why": "text", "why_url": "web", "why_quote": "text", "channel": ("one", CHANNEL), "contact_url": "web", "contact_page": "text", "read_on": "date",
        "contact_use": "text", "stop_how": "text", "reply_proof?": "text", "judged": ("list", {"sentence": "text", "refuses": "bool"}, 1), "to": "text", "subject": "text", "message": "text", "sentences": ("list", ops.SENTENCE, 1)}
ANSWER = {"company": "text", "url": "web", "channel": ("one", CHANNEL), "reply_proof": "text", "to": "text", "subject": "text", "message": "text", "sentences": ("list", ops.SENTENCE, 1)}
QUOTE = {"customer": "text", "date": "date", "valid_days": "int", "delivery_days": "int", "billing": ("one", ["1回払い", "月額"]), "months": "int", "payment": "text", "discount": "rate",
         "lines": ("list", {"item": "text", "quantity": "plus", "unit_price": "money"}, 1), "answered": ("list", {"q": "text", "a": "text"}, 0), "sentences": ("list", ops.SENTENCE, 1), "not_included": ("texts", 1)}
# 断る文は、言葉だけでは見つけきれない。担当が全ての文を判断し、この言葉は「断っていない」とした文を検品に見せるために使う
MAYBE = re.compile(r"営業(?![日時所中])|セールス|勧誘|売り?込|業者|広告|宣伝|ご案内|ご提案|DM|特定電子メール|専用|以外|のみ|限り|遠慮|控え|お断り|受け付け(て|し|ま)|返信(いた|でき|し)|お返事|お答え|ご了承|sales|solicit|marketing|vendor|only", re.I)
# 1つのサイトを、別々の会社が使っているもの
SHARED = re.compile(r"(^|\.)(ameblo\.jp|instagram\.com|facebook\.com|x\.com|note\.com|jimdo(free)?\.com|wixsite\.com|crayonsite\.(net|com)|google\.com|line\.me|peraichi\.com|amebaownd\.com|wordpress\.com|hp\.peraichi\.com)$")


def folder(b: str) -> Path:
    return ops.ROOT / "business" / ops.slug(b, "business") / "sales"


def scope_of(b: str, pb: ops.Problems, waiting_ok: bool = False) -> dict:
    f = folder(b) / "scope.json"
    s = ops.load(f)
    if ops.check(s, SCOPE, "本人が決めた範囲", pb):
        ops.owner_decided(s["owner_record"], "営業の範囲", f.relative_to(ops.ROOT).as_posix(), pb, "本人が決めた範囲", waiting_ok=waiting_ok)
        if any(n in ("住所", "電話番号") for n, _ in ops.find_personal(json.dumps(s["sender"], ensure_ascii=False))):
            pb.error("送る人", "住所か電話番号の値が書かれています。リポジトリに残るため、{{住所}} {{電話番号}} と書いてください")
        if ops.today().isoformat() > s["until"]:
            pb.error("本人が決めた範囲", f"期限（{s['until']}）を過ぎています")
    return s


def sealed(to: str) -> str:
    """宛先を、元に戻せない印にする。同じ相手かは比べられ、リポジトリに個人の連絡先が残らない。"""
    return to if to.startswith("sha-") else "sha-" + hashlib.sha256(to.strip().lower().encode()).hexdigest()[:16]


def letters_of(b: str, src: str) -> Path:
    """宛先の本当の値を置く場所。gitに入らない。"""
    return ops.ROOT / "dist" / b / f"to-{Path(src).stem}.json"


def seal(b: str, src: str, data: list) -> str:
    """宛先を dist/ に移し、一覧に残る文から連絡先を消す。リポジトリの履歴に、相手の連絡先を残さないため。返すのは、リポジトリに置く一覧の場所。"""
    f, p = letters_of(b, src), Path(src).resolve()
    keep = str(folder(b) / p.name) if p.is_relative_to((ops.ROOT / "dist").resolve()) else src
    if keep != src and Path(keep).exists():
        raise ops.OpsError(f"すでに隠した一覧があります：{keep}。相手を足すときは、別の名前で new-leads から始めてください")
    to = ops.load(f) if f.is_file() else {}
    for x in data:
        if x.get("to") and not x["to"].startswith("sha-"):
            to[sealed(x["to"])] = x["to"].strip()
            x["to"] = sealed(x["to"])
        for k in ("contact_page", "contact_use", "reply_proof"):
            if x.get(k):
                x[k] = ops.hide(x[k])[0]
        for j in x.get("judged") or []:
            if isinstance(j, dict) and "sentence" in j:
                j["sentence"] = ops.hide(j["sentence"])[0]
    ops.save(f, to)
    return keep


def refusals() -> Path:
    """今後の連絡を断った会社。別の事業からも送らないよう、全ての事業で1つの一覧にする。"""
    return ops.ROOT / "business" / "refused.json"


def same(a: dict, b: dict) -> bool:
    ha, hb = ops.host(a["url"]), ops.host(b["url"])
    site = ops.same_page(a["url"]) == ops.same_page(b["url"]) if SHARED.search(ha) else ha == hb
    return site or ops.normalize(a["company"]) == ops.normalize(b["company"]) or bool(a.get("to") and b.get("to")) and sealed(a["to"]) == sealed(b["to"])


def sent_as(x: dict) -> tuple:
    """同じ連絡か。残した記録では文面の連絡先が隠れているため、そろえてから比べる。"""
    return x["company"], x["url"], x["to"], ops.hide(x["message"])[0]


def check_message(s: dict, x: dict, prod: dict, w: str, reply: bool, pb: ops.Problems) -> None:
    text = unicodedata.normalize("NFKC", x["message"])
    ops.check_facts(w, f"{x['subject']}\n{x['message']}", x["sentences"], prod, pb)
    if any(n == "メールアドレス" and sealed(v) == x["to"] for n, v in ops.find_personal(x["message"])):
        pb.error(w, "文面に、相手のメールアドレスが書かれています。リポジトリに残るため、消してください。宛先は、送るときに入ります")
    if reply:
        return
    norm = ops.normalize(text)
    for k, label in (("name", "送る人の名前"), ("address", "送る人の住所"), ("contact", "苦情や問い合わせの受付先")):
        if ops.normalize(s["sender"][k]) not in norm:
            pb.error(w, f"文面に{label}がありません。特定電子メール法で表示が必要です：{s['sender'][k]}")
    if len(ops.normalize(x["stop_how"])) < 8 or ops.normalize(x["stop_how"]) not in norm:
        pb.error(w, "stop_how に、今後の連絡を断る方法を書いた文を、文面からそのまま写してください。文面になければ加えてください")
    else:
        pb.note(w, f"相手がこの文だけで、今後の連絡を断れるかを見てください：「{x['stop_how'][:100]}」")
    q = ops.normalize(x["why_quote"])
    grams = {q[i:i + 6] for i in range(max(1, len(q) - 5))}
    if not any(g in norm for g in grams if len(g) == 6):
        pb.error(w, "相手のページの文（why_quote）に触れていません。どの会社にも送れる文は送らないでください")
    if ops.normalize(x["company"]) not in norm:
        pb.error(w, "文面に相手の会社の名前がありません")


def check_leads(s: dict, leads: list, log: list, prod: dict, pb: ops.Problems) -> list[dict]:
    if not isinstance(leads, list) or not leads:
        raise ops.OpsError("相手の一覧（[]）に、1件以上書いてください")
    ops.selling(prod, pb)
    good: list[dict] = []
    sent = [p for p in log if "message" in p]
    done = {sent_as(p) for p in sent}
    refused = ops.load(refusals()) if refusals().is_file() else []
    for i, x in enumerate(leads):
        w = f"相手「{x.get('company') or i + 1 if isinstance(x, dict) else i + 1}」"
        before = len(pb.errors)
        reply = isinstance(x, dict) and x.get("channel") == "相手からの連絡への返信"
        if not ops.check(x, ANSWER if reply else LEAD, w, pb):
            continue
        if not x["to"].startswith("sha-") or not reply and ops.hide(x["contact_page"])[1]:
            pb.error(w, "相手の連絡先が、リポジトリに残る一覧に書かれています。page か split を動かして、dist/ に移してください")
        no = next((r for r in refused if same(r, x)), None)
        if no and reply:
            pb.note(w, f"今後の連絡を断った会社です（{no['on']}）。相手から新しく来た連絡への返事だけになっているかを見てください")
        elif no:
            pb.error(w, f"今後の連絡を断った会社です（{no['on']}、事業「{no['business']}」）。どの事業からも送らないでください")
        if reply:
            pb.note(w, f"相手から来た連絡への返事になっているかを見てください：{x['reply_proof'][:80]}")
        else:
            page = list(dict.fromkeys(ops.sentences(x["contact_page"])))
            judged = {j["sentence"]: j["refuses"] for j in x["judged"]}
            if set(page) != set(judged):
                pb.error(w, "judged が、contact_page の文と合いません。page を動かして作り直し、全ての文を判断してください")
            for t in page:
                if judged.get(t):
                    pb.error(w, f"営業の連絡を断っています：「{t[:80]}」。この相手には送らず、一覧から外してください")
            fine = [t for t in page if judged.get(t) is False]
            pb.listed(w, "営業を断る文か、使い道を限る文ではない、で合っているかを、1文ずつ見てください（★は、断る文でよく見る言葉があるもの）", [("★" if MAYBE.search(unicodedata.normalize("NFKC", t)) else "") + f"「{t[:120]}」" for t in fine])
            if ops.normalize(x["contact_use"]) not in ops.normalize(x["contact_page"]):
                pb.error(w, "contact_use には、連絡先の使い道を書いた文を、contact_page からそのまま写してください")
            if len(x["contact_page"]) < 40:
                pb.error(w, "contact_page に、連絡先のページの文を、要約せずに全て写してください")
            if (ops.today() - dt.date.fromisoformat(x["read_on"])).days not in range(0, 8):
                pb.error(w, "連絡先のページは、送る前の7日以内に開き直してください")
            for past in [p for p in sent if sent_as(p) != sent_as(x)] + good:
                if same(past, x):
                    pb.error(w, f"「{past['company']}」と同じ相手です" + (f"（{past['sent_on']}に連絡済み）" if "sent_on" in past else ""))
                    break
            for other in good + [p for p in sent if sent_as(p) != sent_as(x)]:
                if ops.similarity(other["message"].replace(other["company"], ""), x["message"].replace(x["company"], "")) >= 0.75:
                    pb.error(w, f"「{other['company']}」への文面とほとんど同じです")
                    break
        check_message(s, x, prod, w, reply, pb)
        if len(pb.errors) == before:
            good.append(x)
    new = [x for x in good if x["channel"] != "相手からの連絡への返信" and sent_as(x) not in done]
    today = sum(not p["reply"] and p["sent_on"] == ops.today().isoformat() for p in sent)
    if len(new) + today > s["per_day"]:
        pb.error("件数", f"今日送ったものと合わせて{len(new) + today}件で、本人が決めた1日{s['per_day']}件を超えています")
    start = max((i for i, p in enumerate(log, 1) if p.get("restart")), default=0)
    count = sum("message" in p and not p["reply"] for p in log[start:])
    if new and count >= 20 and not any("replied" in p for p in log[start:]):
        pb.error("返信", f"{count}件に連絡して返信が1件もありません。件数を増やさず、相手の選び方、困りごとの見立て、文面のどれが外れたかを調べ、変えた点を CEO に承認してもらってから restart を使ってください")
    return [x for x in good if sent_as(x) not in done]


def quote_text(q: dict) -> str:
    return "\n".join([*(x["item"] for x in q["lines"]), *(x["a"] for x in q["answered"])])


def quote(s: dict, q: dict, prod: dict, pb: ops.Problems) -> str:
    if not ops.check(q, QUOTE, "見積もり", pb):
        return ""
    if q["discount"] > s["max_discount"]:
        pb.error("値引き", f"{ops.pct(q['discount'])}は、本人が決めた上限の{ops.pct(s['max_discount'])}を超えています。本人に聞いてください")
    if q["delivery_days"] < s["earliest_delivery_days"]:
        pb.error("納期", f"本人が決めた最短の{s['earliest_delivery_days']}日より短くなっています。本人に聞いてください")
    if q["billing"] == "月額" and q["months"] < 1:
        pb.error("期間", "月額なら、months に契約の月数（1以上）を書いてください")
    if dt.date.fromisoformat(q["date"]) + dt.timedelta(days=q["valid_days"]) < ops.today():
        pb.error("有効期限", "もう過ぎています")
    ops.check_facts("見積もりの文", quote_text(q), q["sentences"], prod, pb)
    D = lambda v: Decimal(str(v))  # noqa: E731
    down = lambda v: v.quantize(Decimal(1), rounding=ROUND_DOWN)  # noqa: E731
    for x in q["lines"]:
        net = D(x["unit_price"]) * (1 - D(q["discount"]))
        if ops.num(x["unit_price"]).replace(",", "") in ops.numbers(prod["price"]) and prod["tax"] in ("税込み", "税別") and (prod["tax"] == "税込み") != s["tax_included"]:
            pb.error(f"明細「{x['item']}」", f"単価{ops.num(x['unit_price'])}円は、商品の事実では{prod['tax']}の値段です。営業の範囲（scope.json の tax_included）は{'税込み' if s['tax_included'] else '税別'}のため、このままだと、公開している値段と違う金額を請求します。単価を{'税込み' if s['tax_included'] else '税別'}の金額に直してください")
        if ops.num(x["unit_price"]).replace(",", "") not in ops.numbers(prod["price"]):
            pb.note(f"明細「{x['item']}」", f"単価{ops.num(x['unit_price'])}円が、商品の事実の値段（{prod['price']}）と違います。違う理由を記録に書いたかを確かめてください")
        if net < D(s["min_unit_price"]):
            pb.error(f"明細「{x['item']}」", f"値引き後の単価{ops.yen(net)}が、本人が決めた下限の{ops.yen(s['min_unit_price'])}を下回っています")
    rows = [[x["item"], ops.num(x["quantity"]), f"{D(x['unit_price']).normalize():,f}円", ops.yen(down(D(x["quantity"]) * D(x["unit_price"])))] for x in q["lines"]]
    subtotal = sum(down(D(x["quantity"]) * D(x["unit_price"])) for x in q["lines"])
    off = down(subtotal * D(q["discount"]))  # 1円未満は切り捨てる。値引きも消費税も同じ
    base, r = subtotal - off, D(s["tax_rate"])
    tax = down(base * r / (1 + r)) if s["tax_included"] else down(base * r)
    total = base if s["tax_included"] else base + tax
    per = "（1か月分）" if q["billing"] == "月額" else ""
    until = dt.date.fromisoformat(q["date"]) + dt.timedelta(days=q["valid_days"])
    kind = "税込み" if s["tax_included"] else "税別"
    out = [f"# 見積書：{ops.line(q['customer'])} 様", "", f"- 作成日：{q['date']}", f"- 有効期限：{until}", f"- 使い始められる日：お申し込みから{q['delivery_days']}日以内", f"- お支払い：{q['billing']}。{ops.line(q['payment'])}", "",
           ops.table(["内容", "数量", f"単価（{kind}）", f"金額（{kind}）"], rows), "", f"- 小計{per}：{ops.yen(subtotal)}（{kind}）", *([f"- 値引き：-{ops.yen(off)}"] if off else []),
           f"- {'うち' if s['tax_included'] else ''}消費税（{ops.rate(s['tax_rate'])}）：{ops.yen(tax)}", f"- **合計{per}：{ops.yen(total)}（税込み）**"]
    if q["billing"] == "月額":
        out.append(f"- {q['months']}か月の合計：{ops.yen(total * q['months'])}（税込み）")
    talk = [y for x in q["answered"] for y in (f"- {ops.line(x['q'])}", f"  {ops.line(x['a'])}")]
    return "\n".join([*out, "", "含まれないもの：" + "、".join(map(ops.line, q["not_included"])), *(["", "ご質問への答え：", *talk] if talk else []), "", f"{s['sender']['name']}　{s['sender']['address']}　{s['sender']['contact']}"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new-scope", "scope", "new-leads", "page", "split", "leads", "fill", "record", "replied", "refused", "restart", "new-quote", "quote"])
    for k in ("business", "leads", "input", "text", "name", "company", "url"):
        ap.add_argument("--" + k)
    ap.add_argument("--reply", action="store_true", help="new-leads で、相手から来た連絡への返事のひな形を作る")
    a = ap.parse_args()
    if not a.business:
        raise ops.OpsError("--business を渡してください")
    d = folder(a.business)
    if a.action.startswith("new-"):
        if a.action != "new-scope":
            ops.slug(a.name, "--name")
        name, data = {"new-scope": ("scope.json", ops.blank(SCOPE) | {"business": a.business}), "new-leads": (f"leads-{a.name}.json", [ops.blank(ANSWER) | {"channel": "相手からの連絡への返信", "sentences": []} if a.reply else ops.blank(LEAD) | {"judged": [], "sentences": []}]), "new-quote": (f"quote-{a.name}.json", ops.blank(QUOTE) | {"sentences": []})}[a.action]
        to = ops.ROOT / "dist" / a.business if a.action == "new-leads" else d  # 宛先を書く一覧は、始めからリポジトリの外に作る。途中でcommitしても、履歴に連絡先が残らないようにするため
        print(f"作りました：{ops.save(to / name, data, new=True)}")
        return 0
    if a.action in ("page", "split"):
        src = a.leads or a.input
        if not src:
            raise ops.OpsError("--leads か、見積もりなら --input を渡してください")
        data = ops.load(src)
        if isinstance(data, list):
            src = seal(a.business, src, data)
        for x in data if isinstance(data, list) else [data]:
            if a.action == "page":
                old = {j["sentence"]: j["refuses"] for j in x.get("judged") or [] if isinstance(j, dict) and "sentence" in j}
                x["judged"] = [{"sentence": t, "refuses": old.get(t)} for t in dict.fromkeys(ops.sentences(x["contact_page"]))]
            else:
                x["sentences"] = ops.split_into(f"{x['subject']}\n{x['message']}" if "message" in x else quote_text(x), x.get("sentences"))
        print(f"書き込みました：{ops.save(src, data)}\n" + ("refuses に、営業の連絡を断る文か、連絡先の使い道を営業以外に限る文なら true、違うなら false を書いてください" if a.action == "page" else f"kind を、{'・'.join(ops.FACT_KINDS)} から選び、basis に根拠を書いてください（marketing のスキルの資料 writing.md の「事実の扱い」と同じ）"))
        return 0
    pb, log_file = ops.Problems(), d / "sent.json"
    log = ops.load(log_file) if log_file.is_file() else []
    if a.action == "replied":
        if not any(ops.normalize(p.get("company", "")) == ops.normalize(a.company or "") for p in log):
            raise ops.OpsError(f"送った記録に「{a.company}」がありません")
        print(f"残しました：{ops.save(log_file, [*log, {'company': a.company, 'replied': ops.today().isoformat()}])}")
        return 0
    if a.action == "refused":
        if not a.company or not a.text or not re.match(r"https?://", a.url or ""):
            raise ops.OpsError("--company、--url（会社のページ）、--text（断られた日と要点。人の名前と連絡先は書かない）を渡してください")
        if ops.find_personal(a.text):
            raise ops.OpsError("--text に連絡先が入っています。要点だけを書いてください")
        to = next((p["to"] for p in reversed(log) if ops.normalize(p.get("company", "")) == ops.normalize(a.company) and p.get("to")), "")
        old = ops.load(refusals()) if refusals().is_file() else []
        print(f"残しました：{ops.save(refusals(), [*old, {'company': a.company, 'url': a.url, 'to': to, 'on': ops.today().isoformat(), 'business': a.business, 'text': a.text}])}")
        return 0
    if a.action == "restart":
        if not a.text or not log:
            raise ops.OpsError("--text に、変えた点を書いてください（送った記録があるときだけ使えます）")
        print(f"書き込みました：{ops.save(log_file, [*log, {'restart': a.text, 'on': ops.today().isoformat()}])}")
        return 0
    if a.action == "scope":
        scope_of(a.business, pb, waiting_ok=True)
        return pb.finish("範囲の書き方に問題はありません")
    src = a.leads or a.input
    if not src:
        raise ops.OpsError("--leads か --input に、ファイルを渡してください")
    prod = ops.product(a.business)
    s = scope_of(a.business, pb)
    if pb.errors:
        return pb.finish("")
    if a.action == "quote" or a.action == "fill" and a.input:
        text = quote(s, ops.load(src), prod, pb)
        code = pb.finish("本人が決めた範囲に収まっています")
        if code == 0 and a.action == "fill":
            print(f"作りました：{ops.save(ops.ROOT / 'dist' / a.business / f'{Path(src).stem}.md', ops.fill_owner(text))}（送り終えたら消してください）")
        elif code == 0:
            print("\n" + text)
        return code
    new = check_leads(s, ops.load(src), log, prod, pb)
    code = pb.finish("送る前の条件に合っています。文の種類と根拠が合うかは、読んで確かめてください")
    if a.action in ("fill", "record") and code == 0 and not new:
        raise ops.OpsError("この一覧の連絡は、全て送ったことになっています")
    if a.action == "fill" and code == 0:
        f = letters_of(a.business, src)
        to = ops.load(f) if f.is_file() else {}
        if lost := [x["company"] for x in new if x["to"] not in to]:
            raise ops.OpsError(f"宛先の値が dist/ にありません：{'、'.join(lost)}。作業の場所が新しくなると失われます。連絡先のページを開き直して to に書き、split を動かしてください。前と同じ宛先なら、同じ印になります")
        ready = [{"company": x["company"], "to": to[x["to"]], "subject": ops.fill_owner(x["subject"]), "message": ops.fill_owner(x["message"])} for x in new]
        print(f"作りました：{ops.save(ops.ROOT / 'dist' / a.business / Path(src).name, ready)}（送り終えたら消してください）")
    if a.action == "record" and code == 0:
        # 重なりの検査に要る項目だけを残す。宛先は印にし、文面の中の連絡先は隠す
        keep = [{"company": x["company"], "url": x["url"], "to": x["to"], "message": ops.hide(x["message"])[0], "reply": x["channel"] == "相手からの連絡への返信", "sent_on": ops.today().isoformat()} for x in new]
        print(f"残しました：{ops.save(log_file, log + keep)}")
    return code


if __name__ == "__main__":
    ops.run(main, alone=True)
