"""投稿と記事が、本人の決めた範囲、媒体の上限、商品の事実、表示の決まりに合うかを調べる。

  new-scope --business 事業 --medium X            本人に決めてもらう範囲のひな形を作る。媒体ごとに1つ
  scope     --business 事業 --medium X            範囲の書き方を調べる（本人に聞く前と、検品で使う）
  new-posts --business 事業 --name 名前           投稿の一覧（posts-名前.json）のひな形を作る
  split     --business 事業 --posts posts.json    投稿を1文ずつに分け、担当が種類を選ぶ一覧（sentences）を入れる。記事は --name
  check     --business 事業 --posts posts.json    投稿する前に調べる
  record    --business 事業 --posts posts.json    投稿したものを残す（次の件数と重複の検査に使う）。記事は --name
  result    --business 事業 --medium X --id 番号 --days 7 --views 表示 --saves 保存 --signups 登録   投稿の結果を残す（--at は番号が重なるとき）
  types     --business 事業 --medium X            型ごとに、同じ日数の結果を並べる
  new-article --business 事業 --name 名前         記事（article-名前.md と .json）のひな形を作る
  article   --business 事業 --name 名前           記事を出す前に調べる
"""

import argparse
import datetime as dt
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

LIMITS = ops.merged(Path(__file__).resolve().parents[1] / "references" / "limits.json")  # 確かめ直した上限と足した媒体は、記録のリポジトリの knowledge/limits.json に書く
SCOPE = {"business": "text", "medium": "text", "owner_record": "text", "style": "text", "per_day": "int", "until": "date", "own_links": ("texts", 0), "other_links": ("texts", 0), "never": ("texts", 0)}
PROMO = ["自分の商品だと分かる", "広告か提携", "宣伝ではない"]
POST = {"id": "text", "medium": "text", "type": "text", "at": "text", "text": "text", "title?": "text", "tags": ("texts", 0), "link?": "url", "media": ("texts", 0),  # media は、画像と動画に入る文字と、動画で話す言葉
        "promotion": ("one", PROMO), "sentences": ("list", ops.SENTENCE, 1)}
ARTICLE = {"title": "text", "at": "text", "description": "text", "reader": "text", "query": "text", "only_here": "text", "promotion": ("one", PROMO), "sentences": ("list", ops.SENTENCE, 1)}
SAME = 0.6           # 過去の投稿とこれ以上近ければ、同じ投稿の繰り返しと見る
LIMIT_AGE_DAYS = 90  # 媒体の上限は変わるため、この日数を過ぎたら公式の資料で確かめ直す
LIGHT = ((0, 4351), (8192, 8205), (8208, 8223), (8242, 8247))  # Xが1と数える文字の範囲（twitter-text v3の設定）
JST = dt.timezone(dt.timedelta(hours=9))
URL = re.compile(r"(?i)https?://[!-~]+")
BARE = re.compile(r"(?i)(?<![\w@./-])(?:[a-z0-9-]+\.)+(?:com|net|org|jp|ly|co|io|app|me|page|link|to|be|site|shop|store|info|biz|dev|tv)(?:/[!-~]*)?(?![\w.])")  # https:// を付けずに書いたアドレス
_E = "[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\u3030\u303D]\uFE0F?[\U0001F3FB-\U0001F3FF]?"
EMOJI = re.compile(rf"[\U0001F1E6-\U0001F1FF]{{2}}|[#*0-9]\uFE0F?\u20E3|{_E}(?:\u200D{_E})*")
AD = re.compile(r"\s*(?:[【\[(<](?:PR|広告|プロモーション)[】\])>]|#?(?:PR|広告|プロモーション)(?=[\s:|]|$))", re.I)


def length(text: str, how: str) -> int:
    if how == "x":
        text = unicodedata.normalize("NFC", text)
        body, links = URL.subn("", text)
        body, emoji = EMOJI.subn("", body)
        return links * 23 + emoji * 2 + sum(1 if any(a <= ord(c) <= b for a, b in LIGHT) else 2 for c in body)
    if how == "utf16":
        return len(text.encode("utf-16-le")) // 2
    if how == "threads":
        return sum(len(c.encode()) if ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF else 1 for c in text)
    return len(text)


def folder(b: str) -> Path:
    return ops.ROOT / "business" / ops.slug(b, "business") / "marketing"


def scope_of(b: str, medium: str, pb: ops.Problems, waiting_ok: bool = False) -> dict | None:
    f = folder(b) / f"scope-{medium.lower()}.json"
    if not f.is_file():
        pb.error(medium, f"本人が決めた範囲（{f.name}）がありません。本人が決めていない媒体には出せません")
        return None
    s = ops.load(f)
    if not ops.check(s, SCOPE, f"{medium} の範囲", pb):
        return None
    ops.owner_decided(s["owner_record"], "媒体と投稿の範囲", f.relative_to(ops.ROOT).as_posix(), pb, f"{medium} の範囲", waiting_ok=waiting_ok)
    if s["medium"] != medium or s["business"] != b or not s["per_day"]:
        pb.error(f"{medium} の範囲", "business と medium をファイルの場所と名前に合わせ、per_day は1以上にしてください")
    return s


def said(p: dict) -> str:
    """見る人の目と耳に入る文の全て。題名、本文、タグ、画像と動画の中の文字と言葉。"""
    return "\n".join(x for x in (p.get("title", ""), p["text"], *(t.lstrip("#") for t in p.get("tags") or []), *(p.get("media") or [])) if x)


def own(whole: str, links: list[str], scope: dict | None, prod: dict) -> list[str]:
    """自分たちのサイトへ案内しているもの。https:// のない書き方も含める。"""
    ours = [x.removeprefix("www.") for x in (scope or {}).get("own_links", [])] + ([ops.host(prod["url"])] if prod.get("url") else [])
    return [h for h in ours if h in whole.lower() or any(ops.host(u) == h for u in links)]


def check_words(w: str, whole: str, links: list[str], promotion: str, scope: dict | None, prod: dict, pb: ops.Problems) -> None:
    norm = ops.normalize(whole)
    bare = sorted({m.group(0) for m in BARE.finditer(URL.sub(" ", whole))})
    pb.note(w, f"種類は「{promotion}」、案内する先は {'、'.join([*links, *bare]) or 'なし'} です。自分たちの商品をすすめる投稿か、お金や物を受け取った紹介なのに「宣伝ではない」にしていないか、お客さんやほかの人の感想を装っていないかを見てください")
    named = [n for n in prod["names"] if ops.normalize(n) in norm] or own(whole, links, scope, prod)
    if promotion == "宣伝ではない" and named:
        pb.error(w, f"自分たちの商品かサイト（{named[0]}）に触れているのに、「宣伝ではない」になっています。作っている側だと分かる文にして、種類を直してください")
    if promotion == "自分の商品だと分かる" and not re.search(r"(作って(い|お)|作りました|開発して|運営して|私たち|自分たち|弊社|当社)", whole):
        pb.error(w, "作っている側だと分かる言葉がありません（例：「〜を作っています」）。お客さんの感想に見える文は出せません")
    if promotion == "広告か提携" and not AD.match(re.sub(r"^\s*#\s+", "", unicodedata.normalize("NFKC", whole))):
        pb.error(w, "広告だと分かる表示（PR、広告、プロモーション）を、本文の先頭に、ほかの言葉と区切って置いてください")
    for m in ops.STOCK.finditer(whole):
        pb.note(w, f"決まり文句になっていないかを見てください：「{m.group(0)}」")
    for m in re.finditer(r"[^。\n]{2,20}ではなく[、]?[^。\n]{2,30}|([^、。\n]{2,10})、([^、。\n]{2,10})、([^、。\n]{2,10})(?=[。\n])", whole):
        pb.note(w, f"だれも言っていないことの否定か、調子を整えるための3つ並べになっていないかを見てください：「{m.group(0)[:40]}」")
    for name, _ in ops.find_personal(whole):
        pb.note(w, f"{name}が入っています。載せてよいものかを確かめてください")


def when(at: str) -> dt.datetime:
    """日本時間。時差が書かれていなければ、日本時間とみなす。"""
    t = dt.datetime.fromisoformat(at)
    return t.replace(tzinfo=JST) if t.tzinfo is None else t.astimezone(JST)


def key(p: dict) -> tuple:
    """同じ投稿か。番号だけで見ると、別の一覧の同じ番号を投稿済みと取り違え、件数と重複の検査が外れるため。"""
    return p.get("id"), p.get("medium"), p.get("at"), p.get("text")


def examine(b: str, posts: list, past: list, pb: ops.Problems, done: set) -> None:
    if not isinstance(posts, list) or not posts:
        raise ops.OpsError("投稿の一覧（[]）に、1件以上書いてください")
    if not all([ops.check(p, POST, f"投稿 {p.get('id', i + 1) if isinstance(p, dict) else i + 1}", pb) for i, p in enumerate(posts)]):
        return
    ops.selling(prod := ops.product(b), pb)
    scopes = {m: scope_of(b, m, pb) for m in dict.fromkeys(p["medium"] for p in posts)}
    days, now = Counter(), dt.datetime.combine(ops.today(), dt.time(0), JST)
    for m in set(scopes) & set(LIMITS):
        if (ops.today() - dt.date.fromisoformat(LIMITS[m]["checked"])).days > LIMIT_AGE_DAYS:
            pb.error(m, f"上限の確認から{LIMIT_AGE_DAYS}日を過ぎています。{LIMITS[m]['source']} で確かめ、記録のリポジトリの knowledge/limits.json に、この媒体の上限と、確かめた日（checked）を書いてください（同じ名前の項目が、初めの値に優先します）")
    for i, p in enumerate(posts):
        w, whole, scope, lim = f"投稿 {p['id']}", said(p), scopes[p["medium"]], LIMITS.get(p["medium"])
        links = [u.rstrip("。、)）」") for u in URL.findall(p["text"])] + ([p["link"]] if p.get("link") else [])
        if not lim:
            pb.error(w, f"{p['medium']} の上限がありません。公式の資料で確かめて、記録のリポジトリの knowledge/limits.json に加えてください")
        else:
            full = " ".join([p["text"], *(f"#{t.lstrip('#')}" for t in p["tags"]), p.get("link", "")]).strip()
            for name, text in (("text", full), ("title", p.get("title", ""))):
                if name in lim and (n := length(text, lim["count"])) > lim[name]:
                    pb.error(w, f"{'本文' if name == 'text' else '題名'}が{n}で、上限の{lim[name]}を超えています（タグとリンクを含む）")
            for name, n, label in (("tags", len(p["tags"]), "ハッシュタグ"), ("links", len(links), "リンク")):
                if name in lim and n > lim[name]:
                    pb.error(w, f"{label}が{n}個で、上限の{lim[name]}個を超えています")
            if "title" in lim and not p.get("title"):
                pb.error(w, "題名がありません")
            if any(c in whole for c in lim.get("forbidden", "")):
                pb.error(w, f"使えない文字が入っています：{lim['forbidden']}")
        try:
            at = when(p["at"])
        except ValueError:
            pb.error(w, "at は 2026-12-25T19:00+09:00 の形で書いてください")
        else:
            days[(p["medium"], at.date())] += 1
            if key(p) not in done and at < now:
                pb.error(w, "投稿する日時が、もう過ぎています")
            if scope and at.date().isoformat() > scope["until"]:
                pb.error(w, f"本人が決めた期限（{scope['until']}）を過ぎています")
        check_words(w, whole, links, p["promotion"], scope, prod, pb)
        ops.check_facts(w, whole, p["sentences"], prod, pb)
        if scope:
            for x in scope["never"]:
                if x in whole or any(x in t for t in p["tags"]):
                    pb.error(w, f"本人が使わないと決めた言葉です：「{x}」")
            for u in links:
                if ops.host(u) not in {x.removeprefix("www.") for x in scope["own_links"] + scope["other_links"]}:
                    pb.error(w, f"本人が決めていないリンク先です：{ops.host(u)}")
        for q in past + posts[:i]:
            if ops.similarity(q["text"], p["text"]) >= SAME and q["medium"] == p["medium"]:
                pb.error(w, f"投稿 {q['id']} とほとんど同じ文です")
                break
    for (m, d), n in days.items():
        n += sum(1 for q in past if q["medium"] == m and when(q["at"]).date() == d)
        if scopes[m] and n > scopes[m]["per_day"]:
            pb.error(f"{m} {d}", f"{n}件で、本人が決めた1日{scopes[m]['per_day']}件を超えています")


def article_text(text: str) -> str:
    """記事の文を取り出す。資料の一覧は除き、リンクと画像は表示される文にする。囲みの中は、日本語の行だけを残す。"""
    body = re.sub(r"(?ms)^```[^\n]*\n(.*?)^```", lambda m: "\n".join(x for x in m.group(1).splitlines() if re.search(r"[ぁ-んァ-ヶ一-龠]", x)), text.partition("## 確かめた資料")[0])
    return re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", body)


def article_said(d: dict, text: str) -> str:
    """記事の本文と、検索結果に出る説明文。"""
    return f"{article_text(text)}\n{d['description']}"


def examine_article(b: str, d: dict, text: str, past: list, pb: ops.Problems) -> None:
    if not ops.check(d, ARTICLE, "記事", pb):
        return
    ops.selling(prod := ops.product(b), pb)
    s = scope_of(b, "記事", pb)
    try:
        at = when(d["at"])
    except ValueError:
        pb.error("公開する日", "at は 2026-12-25T19:00+09:00 の形で書いてください")
    else:
        if s and (n := sum(when(q["at"]).date() == at.date() for q in past if q["medium"] == "記事") + 1) > s["per_day"]:
            pb.error(f"記事 {at.date()}", f"{n}件で、本人が決めた1日{s['per_day']}件を超えています")
        if s and at.date().isoformat() > s["until"]:
            pb.error("公開する日", f"本人が決めた期限（{s['until']}）を過ぎています")
    if near := next((q for q in past if q["medium"] == "記事" and ops.similarity(q["text"], text) >= SAME), None):
        pb.error("本文", f"公開した記事 {near['id']} とほとんど同じ文です")
    if not re.match(rf"# {re.escape(d['title'])}\s*\n", text):
        pb.error("題名", "本文の1行目を「# 題名」にし、json の title と同じにしてください")
    if not 10 <= len(d["title"]) <= 60:
        pb.note("題名", f"{len(d['title'])}字です。検索結果で途中で切れないか、短すぎて中身が分からないかを見てください")
    if not 40 <= len(d["description"]) <= 160:
        pb.note("説明文", f"{len(d['description'])}字です。検索結果に出る説明として、中身が分かる長さかを見てください")
    body, _, sources = text.partition("## 確かめた資料")
    urls = [u.rstrip(")）") for u in URL.findall(sources)]
    if not urls or any(ops.is_sample(u) for u in urls):
        pb.error("資料", "「## 確かめた資料」の見出しに、実際に開いた資料のアドレスを並べてください")
    if re.search(r"(?m)^(?!\s*$|\s*[-*] \[[^\]]+\]\(https://[^)]+\)).+", sources):
        pb.error("資料", "「## 確かめた資料」の下には、「- [資料の名前](アドレス)」の行だけを書いてください")
    if len(re.findall(r"(?m)^## ", body)) < 2:
        pb.error("見出し", "見出し（##）が2つ以上必要です")
    if re.search(r"(?m)^#{1,3} [^\n]+\n+(?=#{1,3} )", body[body.find("\n## "):] if "\n## " in body else ""):
        pb.error("見出し", "中身のない見出しがあります")
    if m := re.search(r"〇〇|ここに|TODO|サンプル文|example\.com", text):
        pb.error("本文", f"仮の文が残っています：「{m.group(0)}」")
    if s and ops.today().isoformat() > s["until"]:
        pb.error("期限", f"本人が決めた期限（{s['until']}）を過ぎています")
    plain = article_said(d, text)
    check_words("本文", plain, URL.findall(body), d["promotion"], s, prod, pb)
    ops.check_facts("本文", plain, d["sentences"], prod, pb)
    if s:
        for u in URL.findall(body):
            if ops.host(u.rstrip(")）")) not in {x.removeprefix("www.") for x in s["own_links"] + s["other_links"]} | {ops.host(x) for x in urls}:
                pb.error("リンク", f"本人が決めたリンク先でも、確かめた資料でもありません：{ops.host(u)}")
        for x in s["never"]:
            if x in text:
                pb.error("本文", f"本人が使わないと決めた言葉です：「{x}」")


def results(a, d: Path) -> int:
    """投稿の結果を残し、型ごとに並べる。日数の違うものを混ぜると、古い投稿ほど良く見えるため、日数ごとに分ける。"""
    f, log = d / "results.json", d / "posted.json"
    got, posted = ops.load(f) if f.is_file() else [], ops.load(log) if log.is_file() else []
    if a.action == "result":
        if not a.id or not a.medium or None in (a.days, a.views, a.saves, a.signups) or min(a.days, a.views, a.saves, a.signups) < 0:
            raise ops.OpsError("--medium、--id、--days、--views、--saves、--signups を、0以上の数で渡してください。取れない数字がある媒体では、取れる数字だけで比べず、取り方を先に決めます")
        hit = [q for q in posted if q["id"] == a.id and q["medium"] == a.medium and (not a.at or q["at"] == a.at)]
        if len(hit) != 1:
            raise ops.OpsError(f"投稿した記録に、当てはまるものが{len(hit)}件あります。" + ("--at に投稿した日時を渡してください" if hit else "先に record で残してください"))
        if a.saves > a.views or a.signups > a.views:
            raise ops.OpsError("保存か登録が、表示より多くなっています")
        row = {"id": a.id, "medium": a.medium, "at": hit[0]["at"], "type": hit[0]["type"], "days": a.days, "views": a.views, "saves": a.saves, "signups": a.signups}
        if any({k: x[k] for k in ("id", "medium", "at", "days")} == {k: row[k] for k in ("id", "medium", "at", "days")} for x in got):
            raise ops.OpsError("同じ投稿の、同じ日数の結果が、すでにあります")
        print(f"残しました：{ops.save(f, got + [row])}")
        return 0
    groups: dict[tuple, list] = {}
    for x in got:
        if not a.medium or x["medium"] == a.medium:
            groups.setdefault((x["medium"], x["days"], x["type"]), []).append(x)
    if not groups:
        raise ops.OpsError("結果がまだありません。result で残してください")
    table = []
    for (m, days, kind), xs in sorted(groups.items()):
        v, s, u = (sum(x[k] for x in xs) for k in ("views", "saves", "signups"))
        table.append([m, f"{days}日後", kind, f"{len(xs)}件", f"{v:,}", ops.pct(s / v) if v else "-", ops.pct(u / v) if v else "-", "まだ決めない（5件未満）" if len(xs) < 5 else "比べてよい"])
    print(ops.table(["媒体", "数えた時点", "型", "投稿", "表示の合計", "保存の割合", "登録の割合", "判断"], table))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["new-scope", "scope", "new-posts", "split", "check", "record", "result", "types", "new-article", "article"])
    ap.add_argument("--business", required=True)
    for k in ("posts", "medium", "name", "id", "at"):
        ap.add_argument("--" + k)
    for k in ("days", "views", "saves", "signups"):
        ap.add_argument("--" + k, type=int)
    a = ap.parse_args()
    d = folder(a.business)
    if a.action == "new-scope":
        if not a.medium or (a.medium not in LIMITS and a.medium != "記事"):
            raise ops.OpsError(f"--medium に、{'・'.join(LIMITS)}・記事 のどれかを渡してください。ほかの媒体は、先に、記録のリポジトリの knowledge/limits.json に上限を加えます")
        print(f"作りました：{ops.save(d / f'scope-{a.medium.lower()}.json', ops.blank(SCOPE) | {'business': a.business, 'medium': a.medium}, new=True)}")
        return 0
    if a.action in ("result", "types"):
        return results(a, d)
    if a.action in ("new-posts", "new-article", "article") or a.action == "record" and a.name:
        if not a.name:
            raise ops.OpsError("--name に、英小文字、数字、ハイフンの名前を渡してください")
        name = ops.slug(a.name, "name")
    if a.action == "new-posts":
        print(f"作りました：{ops.save(d / f'posts-{name}.json', [ops.blank(POST) | {'sentences': []}], new=True)}\n文を書いたら split で sentences を作ります。link と title は、使わなければ消します")
        return 0
    if a.action == "new-article":
        ops.save(d / f"article-{name}.json", ops.blank(ARTICLE) | {"sentences": []}, new=True)
        print(f"作りました：{ops.save(d / f'article-{name}.md', '# 題名\n\n## 見出し\n\n\n## 確かめた資料\n\n- [資料の名前](https://)', new=True)}")
        return 0
    if a.action == "split":
        if a.name:
            f = d / f"article-{ops.slug(a.name, 'name')}.json"
            data = ops.load(f)
            data["sentences"] = ops.split_into(article_said(data, ops.read(f.with_suffix(".md"))), data.get("sentences"))
            left = data["sentences"]
        elif a.posts:
            f, data = Path(a.posts), ops.load(a.posts)
            for p in data:
                p["sentences"] = ops.split_into(said(p), p.get("sentences"))
            left = [x for p in data for x in p["sentences"]]
        else:
            raise ops.OpsError("--posts か --name を渡してください")
        print(f"書き込みました：{ops.save(f, data)}\n{len(left)}文のうち{sum(x['kind'] not in ops.FACT_KINDS for x in left)}文の kind を、{'・'.join(ops.FACT_KINDS)} から選んでください。basis の書き方は references/writing.md にあります")
        return 0
    pb = ops.Problems()
    if a.action == "scope":
        names = {m.lower(): m for m in [*LIMITS, "記事"]}
        if (a.medium or "").lower() not in names:
            raise ops.OpsError(f"--medium に、{'・'.join(names.values())} のどれかを渡してください")
        scope_of(a.business, names[a.medium.lower()], pb, waiting_ok=True)
        return pb.finish("範囲の書き方に問題はありません")
    log = d / "posted.json"
    past = ops.load(log) if log.is_file() else []
    if a.action == "article" or a.action == "record" and a.name:
        meta, text = ops.load(d / f"article-{name}.json"), ops.read(d / f"article-{name}.md")
        row = {"id": name, "medium": "記事", "at": meta.get("at", ""), "type": "記事", "text": text}
        examine_article(a.business, meta, text, past if a.action == "record" else [q for q in past if key(q) != key(row)], pb)
        if a.action == "record" and not pb.errors:
            print(f"残しました：{ops.save(log, [*past, row])}")
        return pb.finish("機械で分かる問題はありません。事実、読みやすさ、上位の記事にない情報があるかは、読んで確かめてください")
    if not a.posts:
        raise ops.OpsError("--posts に、投稿の一覧のファイルを渡してください")
    posts = ops.load(a.posts)
    examine(a.business, posts, past if a.action == "record" else [q for q in past if key(q) not in {key(p) for p in posts}], pb, {key(p) for p in (posts if a.action == "record" else past)})
    code = pb.finish("決めた範囲と上限に収まっています。事実と読みやすさは、読んで確かめてください")
    if a.action == "record" and code == 0:
        print(f"残しました：{ops.save(log, past + posts)}")
    return code


if __name__ == "__main__":
    ops.run(main, alone=True)
