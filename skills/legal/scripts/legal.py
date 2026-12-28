"""事業の事実から、確かめる法律と、必要な対応を選び出す。法律で必要なページを、書いた項目から組み立てる。

  new   --business 事業                        事実を答えるひな形を作る
  list  --business 事業                        当てはまる法律と、必要な対応の一覧を出す（done に書くための形も出す）
  check --business 事業                        対応が全て終わっているかを調べる。ファイルは変えない
  report --business 事業                       check に通ったら legal.md を作る
  page  --business 事業 --kind tokusho [--check]   項目の抜けを調べ、ページ（HTML）を作る。privacy はプライバシーポリシー、terms は利用規約
                                               {{氏名}} などは dist/ に作る公開用のファイルだけで、環境変数の値に置き換える（--fill）
"""

import argparse
import datetime as dt
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

TABLE = ops.merged(Path(__file__).resolve().parents[1] / "references" / "laws.json")  # 直した行と足した行は、記録のリポジトリの knowledge/laws.json に書く
AGE_DAYS = 90  # 法律と運用は変わるため、確認からこの日数を過ぎた資料は開き直す
RESULT = ["対応した", "当てはまらない", "機能を外した", "本人の手続き待ち"]
DONE = {"law": "text", "duty": "text", "result": ("one", RESULT), "detail": "text", "where": "text", "source": "url", "checked": "date", "why?": "text"}
# 文の全体がこれだけなら、中身がない。文の中に含まれるだけなら、正しい文のことがあるため止めない
EMPTY = re.compile(r"(未記入|未定|後で(書く|決める|記入)?|載せていません|記載していません|ここに.*|[○〇●]+|x+|サンプル(文)?|ダミー|[\s\-ー－]*)[。]?", re.I)
OMITS = {"seller": "氏名", "address": "住所", "phone": "電話番号"}  # 特定商取引法の表示で省ける項目と、値の代わりに書く印
FULL = {"liability", "cancel", "change"}  # 消費者との契約で無効になりやすい条項。言葉に当たらなくても、いつも全文を検品に見せる
# 事実の答えと、照らす項目
FACES = {"privacy": {"share": ["shares_personal"], "country": ["stores_abroad"], "cookie": ["external_tags"]}, "terms": {"entrusted": ["handles_entrusted"], "renewal": ["subscription"], "cancel": ["subscription"]}, "tokusho": {"renewal": ["subscription"], "cancel": ["subscription"]}}
RISKY = re.compile(r"一切|いかなる(場合|理由)|(法律|法令)(上|に|で)[^。]{0,12}(許され|認められ|反しない)[^。]{0,4}(範囲|限り)|解約(は|する?ことは)?(でき|認め)(ない|ません)")  # 消費者との契約では無効になることがある書き方
UNSURE = re.compile(r"可能性が高|と思われ|おそらく|たぶん|かもしれ|はず(です|だ)|専門家に(確認|相談)")
SAMPLE = re.compile(r"(?a)[\w.-]+\.(?:test|example|invalid)\b|example\.(?:com|net|org|jp)|[○〇]{2,}")
CONTACT = re.compile(r"[^@\s]+@[^@\s]+\.\w+|https://\S+|\{\{メールアドレス\}\}")


def path(b: str) -> Path:
    return ops.ROOT / "business" / ops.slug(b, "business") / "legal.json"


def applies(when: dict, facts: dict) -> bool | None:
    """True=当てはまる、False=当てはまらない、None=答えがそろっていない。"""
    if when.get("always"):
        return True
    vals = [facts[k]["answer"] for k in when.get("all") or when.get("any")]
    if "all" in when:
        return False if "いいえ" in vals else None if "未確認" in vals else True
    return True if "はい" in vals else None if "未確認" in vals else False


def hits(d: dict, pb: ops.Problems) -> list[dict]:
    if isinstance(d.get("facts"), dict):  # 一覧に後から加わった事実は、答えていないものとして扱う
        d["facts"] = {k: d["facts"].get(k, {"answer": "未確認", "why": "一覧に後から加わった事実。まだ答えていない"}) for k in [*TABLE["facts"], *(k for k in d["facts"] if k not in TABLE["facts"])]}
    spec = {"business": "text", "name": "text", "what": "text", "facts": {k: {"answer": ("one", ["はい", "いいえ", "未確認"]), "why": "text"} for k in TABLE["facts"]}, "done": ("list", DONE, 0)}
    if not ops.check(d, spec, "法律の確認", pb):
        return []
    yes = {k for k, v in d["facts"].items() if v["answer"] == "はい"}
    for a, b in (("stores_abroad", "shares_personal"), ("shares_personal", "collects_personal"), ("handles_entrusted", "collects_personal"), ("subscription", "sells_online")):
        if a in yes and b not in yes:
            pb.error("事実", f"「{TABLE['facts'][a][:30]}」が「はい」なら、「{TABLE['facts'][b][:30]}」も「はい」のはずです")
    out = []
    for law in TABLE["laws"]:
        r = applies(law["when"], d["facts"])
        if r is None:
            pb.error(law["name"], "当てはまるかを決める事実が未確認です。「いいえ」とみなさず、確かめてください")
        elif r:
            out.append(law)
    return out


def review(d: dict, pb: ops.Problems) -> list[dict]:
    hit, today = hits(d, pb), ops.today()
    if not hit:
        return hit
    valid = {(x["id"], u["id"]): (u, x) for x in TABLE["laws"] for u in x["duties"]}
    done = {}
    for x in d["done"]:
        key = (x["law"], x["duty"])
        w = f"対応の記録「{x['law']}/{x['duty']}」"
        if key not in valid:
            pb.error(w, "law と duty は、list に出る id を写してください")
            continue
        done[key] = x
        age = (today - dt.date.fromisoformat(x["checked"])).days
        if age > AGE_DAYS or age < 0:
            pb.error(w, f"資料の確認日が{'未来です' if age < 0 else f'{AGE_DAYS}日を過ぎています。開き直してください'}")
        if ops.is_sample(x["source"]):
            pb.error(w, "資料のアドレスが見本用です。実際に開いた公式の資料にしてください")
        elif not re.search(r"\.go\.jp$|(^|\.)j-platpat\.inpit\.go\.jp$", ops.host(x["source"])):
            pb.note(w, f"国の資料ではありません（{ops.host(x['source'])}）。公式の資料で確かめられないかを見てください")
        elif ops.host(x["source"]) != ops.host(valid[key][1]["url"]):
            pb.note(w, f"一覧の資料（{ops.host(valid[key][1]['url'])}）と違うサイトです。この対応のことが書かれているかを見てください：{x['source']}")
        if not re.search(r"https://[^/]+/.*[^/]", x["source"]) and "j-platpat" not in x["source"]:
            pb.error(w, "資料のアドレスが、サイトの入口です。内容が書かれたページのアドレスにしてください")
        if len(x["detail"].strip()) < 15 or len(x["where"].strip()) < 4:
            pb.error(w, "detail に何をどうしたかを、where に、それを確かめられる画面かファイルを書いてください。短すぎて確かめられません")
        if m := UNSURE.search(x["detail"]):
            pb.note(w, f"決まらないまま進めていないかを見てください：「{m.group(0)}」。決まらないなら、その機能を外してください")
        if x["result"] == "当てはまらない" and not valid[key][0].get("na"):
            pb.error(w, "この対応は、「当てはまらない」にできません。事実の答えが違うなら、facts を直してください")
        if x["result"] in ("当てはまらない", "機能を外した"):
            if len(str(x.get("why") or "")) < 15:
                pb.error(w, f"「{x['result']}」とした理由を、資料のどの条件に照らしたかまで why に書いてください")
            else:
                pb.note(w, f"「{x['result']}」の理由が、資料と合うかを見てください：{x['why'][:80]}")
        if x["result"] == "本人の手続き待ち":
            pb.error(w, f"本人の手続きが終わっていません：{x['detail']}")
    texts = [x["detail"] for x in d["done"]]
    for t in sorted({t for t in texts if texts.count(t) > 1}):
        pb.error("対応の記録", f"同じ文を{texts.count(t)}件に使っています。対応ごとに、何をしたかを書いてください：「{t[:40]}」")
    for kind in dict.fromkeys(law["display"] for law in hit if law.get("display")):
        first = next(u for law in hit if law.get("display") == kind for u in law["duties"])
        if kind == "tokusho" and (done.get(("tokusho", "display")) or {}).get("result") == "当てはまらない":
            continue
        if not path(d["business"]).with_name(f"{kind}.json").is_file():
            pb.error(TABLE["displays"][kind]["title"], f"ページの項目がありません（{first['text'][:30]}…のために必要です）。page --kind {kind} で作ってください")
        else:
            page(d["business"], kind, pb, d, make=False)
    for law in hit:
        for u in law["duties"]:
            if (law["id"], u["id"]) not in done:
                pb.error(law["name"], f"終わっていません（{law['id']}/{u['id']}）：{u['text']}")
    return hit


def markdown(d: dict, hit: list[dict]) -> str:
    done = {(x["law"], x["duty"]): x for x in d["done"]}
    rows = [[law["name"], u["text"], (x := done[(law["id"], u["id"])])["result"], x["detail"], x["where"], f"[資料]({x['source']})（{x['checked']}）"] for law in hit for u in law["duties"]]
    return "\n".join([f"# {ops.line(d['name'])}の法律の確認", "", ops.line(d["what"]), "", "## 当てはまる法律と対応", "", ops.table(["法律", "必要な対応", "結果", "内容", "対応した場所", "資料と確認日"], rows), "",
                      "## 判断のもとにした事実", "", ops.table(["事実", "答え", "理由"], [[TABLE["facts"][k], v["answer"], v["why"]] for k, v in d["facts"].items()])])


def page(b: str, kind: str, pb: ops.Problems, law: dict, make: bool = True) -> str:
    t, f = TABLE["displays"][kind], path(b).with_name(f"{kind}.json")
    fields = [x for x in t["fields"] if "when" not in x or law["facts"].get(x["when"], {}).get("answer") != "いいえ"]
    if not f.is_file() and make:
        ops.save(f, {"updated": ops.today().isoformat(), **{x["key"]: "" for x in fields}, "omit": [], "proof": {x["key"]: "" for x in fields if x.get("proof")}})
        raise ops.OpsError(f"項目を書くひな形を作りました：{f}\n" + "\n".join(f"- {x['key']}：{x['label']}{'（' + x['hint'] + '）' if x['hint'] else ''}" for x in fields)
                           + "\n氏名、住所、電話番号、メールアドレスは {{氏名}} {{住所}} {{電話番号}} {{メールアドレス}} と書き、値を書かないでください。\n請求されたら渡す形で省く項目は、omit に key を並べます。proof には、書いたとおりに動くことを確かめた設計書の処理の番号か画面を書きます")
    d, rows = ops.load(f), []
    if not ops.check(d, {"updated": "date", **{x["key"]: "any" for x in fields}, "omit": ("texts", 0), "proof?": "any"}, kind, pb):
        return ""
    where = next(x["label"] for x in fields if x["key"] in ("email", "contact"))
    for x in fields:
        v, w = str(d[x["key"]] or "").strip(), f"{t['title']}の{x['label']}"
        if x["key"] in d["omit"]:
            if not x["may_omit"]:
                pb.error(w, "省けない項目です")
            v = f"請求があれば、遅滞なくお知らせします。下の「{where}」へご連絡ください。"
        elif EMPTY.fullmatch(v):
            pb.error(w, f"中身がありません：「{v[:30]}」" if v else "書かれていません")
        elif m := SAMPLE.search(v):
            pb.error(w, f"見本の文かアドレスが残っています：「{m.group(0)}」")
        elif x["key"] in ("email", "contact") and not CONTACT.search(v):
            pb.error(w, "メールアドレスか、フォームのアドレスを書いてください")
        for m in RISKY.finditer(v) if kind == "terms" else []:
            pb.note(w, f"「{m.group(0)}」は、消費者との契約では条項の全体が無効になることがあります。何の責任を、どの場合に、いくらまでにするのかを書けないかを見てください（消費者契約法第8条から第10条）")
        if x.get("proof") and len(str((d.get("proof") or {}).get(x["key"]) or "").strip()) < 2:
            pb.error(w, "proof に、書いたとおりに動くことを確かめた、設計書の処理の番号か画面を書いてください")
        for n, _ in ops.find_personal(v):
            if n in ("住所", "電話番号"):
                pb.error(w, f"{n}の値が書かれています。リポジトリに残るため、{{{{{n}}}}} と書いてください")
        for k in FACES.get(kind, {}).get(x["key"], []):
            pb.note(w, f"「{TABLE['facts'][k][:40]}」の答えは「{law['facts'].get(k, {}).get('answer')}」です。書いた文と合うかを見てください：「{v[:160]}」")
        if kind == "terms" and x["key"] in FULL:
            pb.note(w, f"こちらの責任を全て免除する、わざとか重い過失を免除する、解約を認めない、実際の損害より大きい解約料を取る、理由も知らせ方も決めずに変える、のどれにも当たらないかを、全文で見てください：「{v}」")
        rows.append((x["label"], v))
    if kind == "tokusho" and "price" in d and not re.search(r"\d[\d,]*\s*円|無料", str(d["price"])):
        pb.error("販売価格", "税込みの金額を「980円（税込み）」の形で書いてください")
    if kind == "tokusho":
        s = str(d.get("seller") or "")
        if "seller" not in d["omit"] and "{{氏名}}" not in s and not re.search(r"(株式|合同|有限|合名|合資)会社|法人|組合", s):
            pb.error("販売する人の氏名", "個人なら、値を書かずに {{氏名}} と書いてください（屋号を足すのはかまいません）。値はリポジトリに残ります。屋号だけでは、表示が足りません")
    elif (other := f.with_name("tokusho.json")).is_file():
        hidden = {OMITS[k] for k in ops.load(other).get("omit") or [] if k in OMITS}
        for k in sorted(hidden):
            if any(f"{{{{{k}}}}}" in v for _, v in rows):
                pb.error(t["title"], f"特定商取引法の表示で省いた{k}が、このページに出ます。「請求があれば、遅滞なくお知らせします」のように書くか、どちらのページにも載せてください")
    if kind == "tokusho" and re.search(r"税別|税抜|[+＋][^。]{0,6}税", str(d.get("price"))):
        pb.error("販売価格", "買う人が払う、税込みの金額を書いてください")
    e = html.escape
    body = "".join(f"<tr><th>{e(k)}</th><td>{e(v).replace(chr(10), '<br>')}</td></tr>" for k, v in rows)
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>{t["title"]}</title><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<link rel="stylesheet" href="legal.css"></head><body><p><a href="/">トップページへ戻る</a></p><h1>{t["title"]}</h1><table>{body}</table><p>最終更新：{d["updated"]}</p></body></html>')


# 別のファイルにするのは、ページの設定（Content-Security-Policy）で、HTMLの中の見た目の指定が止められることがあるため
CSS = """:root{color-scheme:light dark}
body{font:16px/1.8 sans-serif;max-width:720px;margin:auto;padding:24px 16px}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;vertical-align:top;border-bottom:1px solid #8886;padding:12px 8px}
th{width:34%}
@media(max-width:520px){th,td{display:block;width:auto}th{border:0;padding-bottom:0}}"""


def may_fill(b: str) -> None:
    """本人の氏名や住所の値を入れてよいか。公開される範囲を書いた質問に、本人が進めると答えた後だけ。"""
    here = path(b).parent
    if ops.behind_main():
        raise ops.OpsError(ops.BEHIND)
    states = [ops.owner_state(str(ops.load(f).get("owner_record") or ""), about, f.relative_to(ops.ROOT).as_posix()) for name, about in (("validation.json", "需要を確かめる計画"), ("release.json", "公開")) if (f := here / name).is_file()]
    if not states or states[-1][0] != "決まった":  # 公開の計画があれば、そちらの答えだけを使う。公開を断られた後に、前の答えで作らないため
        raise ops.OpsError("氏名や住所の値を入れるのは、公開される範囲を書いた質問（需要を確かめる計画か、公開）に、本人が進めると答えた後だけです。" + (states[-1][1] if states else "計画がまだありません"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "list", "check", "report", "page"])
    ap.add_argument("--business", required=True)
    ap.add_argument("--kind", choices=list(TABLE["displays"]))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--fill", action="store_true")
    a = ap.parse_args()
    pb, f = ops.Problems(), path(a.business)
    if a.action == "page":
        if not a.kind:
            raise ops.OpsError("--kind を渡してください")
        text = page(a.business, a.kind, pb, ops.load(f), not a.check)
        if a.check and not pb.errors:
            ops.same_report(f.with_name(f"{a.kind}.html"), text, pb)
        code = pb.finish("項目は全て書かれています。内容が実際の動きと合うかは、設計書と画面を見て確かめてください")
        if code == 0 and not a.check:
            if a.fill:
                may_fill(a.business)
            to = ops.ROOT / "dist" / a.business if a.fill else f.parent
            ops.save(to / "legal.css", CSS)
            print(f"作りました：{ops.save(to / (a.kind + '.html'), ops.fill_owner(text, html.escape) if a.fill else text)}" + ("（個人の情報が入っています。リポジトリに入れず、公開する場所へ直接置いてください）" if a.fill else ""))
        return code
    if a.action == "new":
        d = {"business": a.business, "name": "", "what": "", "facts": {k: {"answer": "未確認", "why": ""} for k in TABLE["facts"]}, "done": []}
        print(f"作りました：{ops.save(f, d, new=True)}\n\n答える事実：\n" + "\n".join(f"- {k}：{v}" for k, v in TABLE["facts"].items()))
        return 0
    d = ops.load(f)
    ops.mine(d, "business", a.business)
    if a.action == "list":
        hit = hits(d, pb)
        if hit:
            print(ops.table(["法律", "対応の id", "必要な対応", "公式の資料", "一覧を確かめた日"], [[x["name"], f"{x['id']}/{u['id']}", u["text"], x["url"], x["checked"] or "未確認。必ず開く"] for x in hit for u in x["duties"]]))
            have = {(x["law"], x["duty"]) for x in d["done"]}
            left = [ops.blank(DONE) | {"law": x["id"], "duty": u["id"]} for x in hit for u in x["duties"] if (x["id"], u["id"]) not in have]
            print("\ndone に加える形：\n" + json.dumps(left, ensure_ascii=False, indent=1))
        return pb.finish(f"{len(hit)}個の法律が当てはまります")
    hit = review(d, pb)
    if a.action == "check" and not pb.errors:
        ops.same_report(f.with_suffix(".md"), markdown(d, hit), pb)
    code = pb.finish("当てはまる法律の対応が全て終わっています")
    if a.action == "report" and code == 0:
        print(f"作りました：{ops.save_report(f.with_suffix('.md'), markdown(d, hit))}")
    return code


if __name__ == "__main__":
    ops.run(main)
