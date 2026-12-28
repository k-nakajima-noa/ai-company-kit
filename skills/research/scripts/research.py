"""調査の記録を作り、根拠の強さ、反対の情報、調べ終えたかを検査して、報告書を組み立てる。

  new    --id ID --question 問い     business/research/ID.json のひな形を作る
  search --id ID --query 言葉 --place 場所 --purpose 目的 --result 結果   検索を1件、記録に加える
  check  --id ID                     合格の基準を満たすかを調べる
  hosts  --id ID                     まだ開いていない資料のサイトを、許可の依頼に使う形で出す
  report --id ID                     business/research/ID.md を作る（検査に通ったときだけ）
"""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

KINDS = ["公的統計", "公式ページ", "困っている人の声", "周りの人の声", "第三者記事"]  # 周りの人は、困っている人の従業員や取引先。声の数に入れない
PURPOSES = ["困りごと", "支払い", "今ある方法", "市場", "反対の情報"]
REASONS = ["技術が足りない", "費用が合わない", "規制がある", "困っている人が少ない", "困っている人に知られていない", "だれも気づいていない", "不明"]
SPEC = {
    "id": "text", "question": "text", "answer": "text", "scope": "text", "date": "date",
    "searches": ("list", {"query": "text", "place": "text", "purpose": ("one", PURPOSES), "result": "text"}, 1),
    "sources": ("list", {"id": "text", "title": "text", "url": "web", "publisher": "text", "kind": ("one", KINDS),
                         "published": "text", "checked": "date", "opened": "bool", "says": "text"}, 1),
    "problems": ("list", {"name": "text", "who": "text", "scene": "text", "now": "text", "pays": "text", "pay_kind": ("one", ["お金", "時間だけ", "なし"]), "pay_sources": ("texts", 0),
                          "sources": ("texts", 1), "reason": ("one", REASONS), "reason_detail": "text", "rank_reason": "text"}, 1),
    "budget": {"text": "text", "source": "text"},
    "alternatives": ("list", {"name": "text", "type": ("one", ["製品", "公的なサービス", "掲載の契約", "人への依頼", "表計算", "手作業", "何もしない"]), "price": "text",
                              "price_source": "text", "weak": "text"}, 1),
    "conclusions": ("list", {"text": "text", "sources": ("texts", 0), "counter_query": "text", "counter_result": "text",
                             "type": ("one", ["事実", "推測", "見つからなかった"]), "fit": ("one", ["対象と同じ", "対象より広い", "別の対象"])}, 1),
    "unknown": ("list", {"what": "text", "how": "text", "change": "text"}, 0), "next": ("texts", 1),
    "stop?": {"why": ("one", ["依頼文に量の上限がある", "決めた場所を全て調べた"]), "detail": "text"},
}
SATURATION = 5  # 最後の5件の声から新しい困りごとが出なければ、同じ場所を調べ続けても増えにくいと見る


def path(rid: str, ext: str) -> Path:
    return ops.ROOT / "business" / "research" / f"{ops.slug(rid)}.{ext}"


def strength(ids: list[str], src: dict, fit: str = "対象と同じ") -> str:
    """結論を支える根拠の強さ。開いていない資料は数えない。

    統計や公式ページが、調べたい対象そのものについて述べていなければ「強い」にしない。飲食業全体の統計は、
    小さな個人店のことを直接は示さないため。
    件数は多数であることの証明ではない。1人の声や1本の記事を、全体の事実と取り違えないための下限。
    """
    ok = [src[i] for i in ids if i in src and src[i].get("opened")]
    if any(s["kind"] in ("公的統計", "公式ページ") for s in ok):
        return "強い" if fit == "対象と同じ" else "中くらい"
    if fit == "別の対象":
        return "弱い"
    voices = [s for s in ok if s["kind"] == "困っている人の声"]
    sites = {ops.host(s["url"]) for s in voices}
    if len(voices) >= 5 and len(sites) >= 2:
        return "強い"
    if len(voices) >= 3 or len({s["publisher"] for s in ok if s["kind"] == "第三者記事"}) >= 2:
        return "中くらい"
    return "弱い"


def problem_strength(p: dict, src: dict) -> str:
    """困りごとの根拠の強さ。困っている人の声と、支払いの根拠を合わせて見る。声だけでは、払うかが分からないため。"""
    ok = lambda ids: [src[i] for i in dict.fromkeys(ids) if i in src and src[i].get("opened")]  # noqa: E731
    voices = [s for s in ok(p["sources"]) if s["kind"] == "困っている人の声"]
    paid = p["pay_kind"] == "お金" and bool(ok(p["pay_sources"]))
    if paid and len(voices) >= 5 and len({ops.host(s["url"]) for s in voices}) >= 2:
        return "強い"
    return "中くらい" if paid and voices or len(voices) >= 3 else "弱い"


def new_problem_in_tail(d: dict) -> bool | None:
    """最後の数件の声で、初めて出た困りごとがあるか。声が少なければ None。"""
    voices = [s["id"] for s in d["sources"] if s["kind"] == "困っている人の声" and s["opened"]]
    if len(voices) <= SATURATION:
        return None
    tail = set(voices[-SATURATION:])
    return any(set(p["sources"]) & tail and not (set(p["sources"]) & set(voices[:-SATURATION])) for p in d["problems"])


def examine(d: dict, pb: ops.Problems) -> None:
    if not ops.check(d, SPEC, "調査", pb):
        return
    src = {s["id"]: s for s in d["sources"]}
    if len(src) != len(d["sources"]):
        pb.error("資料", "idが重なっています")
    pages = [ops.same_page(s["url"]) for s in d["sources"]]
    for u in sorted({u for u in pages if pages.count(u) > 1}):
        pb.error("資料", f"同じページを2回以上数えています：{u}")
    if len(d["conclusions"]) > 5:
        pb.error("結論", f"{len(d['conclusions'])}件あります。読む人が覚えられるように、5件までにまとめてください")

    def refs(ids, where):
        for i in ids:
            if i not in src:
                pb.error(where, f"資料「{i}」がありません")

    today = ops.today().isoformat()
    for s in d["sources"]:
        if s["checked"] > today:
            pb.error(f"資料 {s['id']}", "確認日が未来です")
        if ops.is_sample(s["url"]):
            pb.note(f"資料 {s['id']}", "説明の見本のために予約されたアドレスで、実在のページではありません。本当の出典に替えてください")
        if not s["opened"]:
            pb.note(f"資料 {s['id']}", "元のページを開いていないため、根拠に数えません")
    for p in d["problems"]:
        w = f"困りごと「{p['name']}」"
        refs(p["sources"] + p["pay_sources"], w)
        if p["pay_kind"] == "お金" and not p["pay_sources"]:
            pb.error(w, "お金を払っている根拠がありません。pay_sources に資料を書くか、pay_kind を直してください")
        if p["pay_kind"] != "お金":
            pb.note(w, f"払っているものは「{p['pay_kind']}」です。案出しでは、paying を「まだ分からない」として扱います")
        if problem_strength(p, src) == "弱い":
            pb.note(w, "根拠が弱いため、この困りごとだけに頼る案は候補にできません。声を増やすか、支払いの根拠を探してください")
        if p["reason"] == "不明":
            pb.note(w, "解決されていない理由が不明です。すでに解決済みの困りごとではないかを確かめてください")
    if d["budget"]["source"] not in src:
        pb.note("払える額", "根拠の資料がありません。案出しでは、値段が高すぎないかを、作る前に確かめることに入れてください")
    for a in d["alternatives"]:
        w = f"今ある方法「{a['name']}」"
        if a["type"] == "製品":
            refs([a["price_source"]], w)
            s = src.get(a["price_source"])
            if s and (s["kind"] != "公式ページ" or not s["opened"]):
                if "確かめていない" in a["price"]:
                    pb.note(w, "公式ページを開けなかったため、価格を確かめていません。案で比べる前に、許可を受けて開いてください")
                else:
                    pb.error(w, "価格は、提供元の公式ページを開いて確かめてください。開けなければ、price に「確かめていない」と書いて残します")
    if {a["type"] for a in d["alternatives"]} <= {"製品"}:
        pb.error("今ある方法", "製品だけです。人への依頼、表計算、手作業、何もしない、のうち実際に使われているものを加えてください")
    counters = {s["query"] for s in d["searches"] if s["purpose"] == "反対の情報"}
    for c in d["conclusions"]:
        w = f"結論「{c['text'][:20]}」"
        refs(c["sources"], w)
        if c["counter_query"] not in counters:
            pb.error(w, "反対の情報を探した検索が、目的「反対の情報」で検索の一覧に残っていません")
        against = [s for s in d["sources"] if s["id"] in re.findall(r"[A-Za-z]+\d+", c["counter_result"]) and s["opened"]]
        if not against and not re.search(r"見つから|出てこな|出なかった|(?<![\d,])0件", c["counter_result"]):
            pb.error(w, "counter_result に、開いて確かめた反対の情報の資料の番号（例：S7）と内容を書いてください。何も出なければ、見つからなかったと書きます")
        if (m := re.search(r"多く|ほとんど|大半|過半|\d+割|\d+(\.\d+)?\s*[%％]|誰もが|みんな", c["text"])) and not any(src.get(i, {}).get("kind") == "公的統計" for i in c["sources"]):
            pb.note(w, f"「{m.group(0)}」は、対象と調べ方が分かる統計で言えることですか。声の件数だけなら、件数で書いてください")
        if c["type"] == "見つからなかった":
            if len([s for s in d["searches"] if s["purpose"] != "反対の情報"]) < 3:
                pb.error(w, "3回以上、言葉か場所を変えて検索してから「見つからなかった」と書いてください")
            continue
        if not c["sources"]:
            pb.error(w, "根拠の資料がありません")
        elif strength(c["sources"], src, c["fit"]) == "強い":
            for i in c["sources"]:
                if src.get(i, {}).get("kind") in ("公的統計", "公式ページ") and src[i]["opened"]:
                    pb.note(w, f"資料 {i} が、結論そのものを述べているかを見てください。述べていなければ sources から外します：「{src[i]['says'][:80]}」")
        elif strength(c["sources"], src, c["fit"]) == "弱い" and c["type"] == "事実":
            pb.error(w, "根拠が弱いため事実にできません。開いた資料を増やすか、type を「推測」にしてください")
    used = {i for p in d["problems"] for i in p["sources"] + p["pay_sources"]} | {i for c in d["conclusions"] for i in c["sources"]} | {a["price_source"] for a in d["alternatives"]} | {d["budget"]["source"]}
    for i in sorted(set(src) - used):
        pb.note(f"資料 {i}", f"どこからも使われていません（{src[i]['title']}）。困りごとか今ある方法に入れ忘れていないかを確かめてください")
    tail = new_problem_in_tail(d)
    stop = d.get("stop")
    looked = {s["place"] for s in d["searches"] if s["purpose"] == "困りごと"}
    if stop and stop["why"] == "決めた場所を全て調べた" and len(looked) < 3:
        pb.error("調査の終わり", f"目的「困りごと」の検索が{len(looked)}か所しか残っていません。3か所以上を調べた記録がないと、全て調べたと言えません")
    elif stop:
        pb.note("調査の終わり", f"調べ終える前に止めた理由が、依頼文か検索の記録と合うかを見てください：{stop['why']}。{stop['detail']}")
    if tail is not False and not stop:
        pb.error("調査の終わり", ("困っている人の声が少なく、" if tail is None else f"最後の{SATURATION}件の声からも新しい困りごとが出ていて、")
                 + "調べ終えたと言えません。続けてください。依頼文に量の上限があるか、決めた場所を全て調べたときだけ、stop に理由を書いて止められます")


def report(d: dict) -> str:
    src = {s["id"]: s for s in d["sources"]}
    order = ["事実", "推測", "見つからなかった"]
    cs = sorted(d["conclusions"], key=lambda c: order.index(c["type"]))  # 同じ種類の中では、書いた順（大事な順）を保つ
    level = lambda c: "-" if c["type"] == "見つからなかった" else strength(c["sources"], src, c["fit"])  # noqa: E731
    link = lambda ids: "、".join(f"[{i}]({src[i]['url']})" for i in dict.fromkeys(ids)) or "なし"  # noqa: E731
    out = [f"# {d['question']}", "", f"**答え**：{d['answer']}", "", f"調べた範囲：{d['scope']}　調べた日：{d['date']}", "", "## 結論と根拠", "",
           ops.table(["種類", "結論", "根拠の強さ", "資料が示す範囲", "根拠", "反対の情報"],
                     [[c["type"], c["text"], level(c), c["fit"], link(c["sources"]), c["counter_result"]] for c in cs]),
           "", "## 困りごと（案の候補として有望な順）", "",
           ops.table(["困りごと", "この順位の理由", "だれが、どの場面で", "今の対処", "払っているもの", "解決されていない理由", "声の数", "根拠の強さ", "根拠"],
                     [[p["name"], p["rank_reason"], f"{p['who']}。{p['scene']}", p["now"], p["pays"] + ("" if p["pay_kind"] == "お金" else f"（{p['pay_kind']}）"), f"{p['reason']}：{p['reason_detail']}",
                       sum(1 for i in set(p["sources"]) if src[i]["kind"] == "困っている人の声" and src[i]["opened"]), problem_strength(p, src), link(p["sources"] + p["pay_sources"])]
                      for p in d["problems"]]),
           "", "## 対象の人が払える額", "", d["budget"]["text"] + (f"（{link([d['budget']['source']])}）" if d["budget"]["source"] in src else "（根拠の資料なし）"),
           "", "## 今ある解決方法", "",
           ops.table(["方法", "種類", "価格", "弱い点"], [[a["name"], a["type"], a["price"] + (f"（{link([a['price_source']])}）" if a["price_source"] in src else ""), a["weak"]] for a in d["alternatives"]]),
           "", "## 分からなかったこと", "",
           ops.table(["分からなかったこと", "確かめ方", "結果によって変わる判断"], [[u["what"], u["how"], u["change"]] for u in d["unknown"]]) if d["unknown"] else "なし。"]
    out += ["", "## 次に調べるか、案出しで使うこと", ""] + [f"- {x}" for x in d["next"]]
    if d.get("stop"):
        out += ["", f"調べ終える前に止めた理由：{d['stop']['why']}。{d['stop']['detail']}"]
    out += ["", "## 資料", "", ops.table(["番号", "資料", "種類", "公開日", "確認日", "書かれていたこと"],
            [[s["id"], f"[{s['title']}]({s['url']})（{s['publisher']}）", s["kind"] + ("" if s["opened"] else "・開いていない"), s["published"], s["checked"], s["says"]] for s in d["sources"]]),
            "", "## 検索の記録", "", ops.table(["目的", "場所", "検索した言葉", "結果"], [[s["purpose"], s["place"], s["query"], s["result"]] for s in d["searches"]])]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new", "search", "check", "hosts", "report"])
    ap.add_argument("--id", required=True)
    ap.add_argument("--question", default="")
    for k in ("query", "place", "result"):
        ap.add_argument("--" + k, default="")
    ap.add_argument("--purpose", choices=PURPOSES)
    a = ap.parse_args()
    f = path(a.id, "json")
    if a.action == "new":
        if not a.question.strip():
            raise ops.OpsError("--question に、この調査で答える問いを書いてください")
        d = ops.blank(SPEC) | {"id": a.id, "question": a.question, "date": ops.today().isoformat()}
        print(f"作りました：{ops.save(f, d, new=True)}")
        return 0
    d = ops.load(f)
    ops.mine(d, "id", a.id)
    if a.action == "search":
        if not (a.query and a.place and a.purpose and a.result):
            raise ops.OpsError("--query、--place、--purpose、--result を全て書いてください")
        d["searches"] = [s for s in d["searches"] if s["query"]] + [{"query": a.query, "place": a.place, "purpose": a.purpose, "result": a.result}]
        ops.save(f, d)
        print(f"検索を加えました（{len(d['searches'])}件目）")
        return 0
    if a.action == "hosts":
        need = {}
        for s in d.get("sources", []):
            if not s.get("opened") and s.get("url"):
                need.setdefault(urlparse(s["url"]).netloc.lower(), []).append(s.get("title") or s["url"])
        for h, titles in sorted(need.items()):
            print(f"{h}\t{'、'.join(titles)}")
        if not need:
            print("開いていない資料はありません")
        return 0
    pb = ops.Problems()
    examine(d, pb)
    if a.action == "check" and not pb.errors:
        ops.same_report(path(a.id, "md"), report(d), pb)
    code = pb.finish("合格の基準を満たしています")
    if a.action == "report" and code == 0:
        print(f"作りました：{ops.save_report(path(a.id, 'md'), report(d))}")
    return code


if __name__ == "__main__":
    ops.run(main)
