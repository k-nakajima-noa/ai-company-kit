"""設計書のひな形を作り、書き方、API、要件、テストの対応を検査する。

  init  --docs DIR --feature 名前 --title 日本語名   要件定義書と設計書を作り、索引に加える（最初の1回は共通の設計書も作る）
  check --docs DIR                                   書き方、抜けた場合、要件とAPIの対応、リンクを調べる
  api   --openapi openapi.json                       URLとメソッドを、決めた基準で調べる
  trace --docs DIR --tests DIR [--feature 名前]      要件と例外の1行ごとに、確かめるテストがあるかを調べる
"""

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
import ops  # noqa: E402

ASSETS = Path(__file__).resolve().parents[1] / "assets"
ACTORS = {"GUEST", "USER", "ADMIN", "SYSTEM"}
UNFINISHED = re.compile(r"後で決める|実装時に決め|別工程|確定したら|未定|TBD")
LEFT = sorted({m for f in ASSETS.glob("*.md") for m in re.findall(r"<[^>\n]+>", f.read_text(encoding="utf-8"))}, key=len, reverse=True)  # ひな形にある、書き換える前の文
MAYBE = re.compile(r"保留|TODO")
SCOPE = re.compile(r"後続(の)?リリース|将来(的に)?対応|初期(リリース)?では(提供|対応)しない|次のフェーズ")
VAGUE = re.compile(r"適切に|必要に応じて|可能なら|原則として|速やかに|しばらく|すぐに|使いやすい|うまく|いい感じ|きちんと|ちゃんと|など(?=[、。をのに])|等(?=[、。をのに])")
FRAMES = {"requirements.md": ["1. 業務ルール"], "design.md": ["1. 処理の一覧", "2. 状態遷移", "3. 処理詳細"],
          "common.md": ["1. 機能の一覧", "2. 固定のページ", "3. 技術の構成", "4. データ", "5. 公開先と環境", "6. 送る仕組み", "7. 動きの記録", "8. 鍵と設定値", "9. 見た目", "10. 日時と金額の書き方", "11. 作る順番"]}
SCENES = ["知る", "申し込む", "払う", "払えなかった", "使う", "ログインできなくなった", "解約する", "情報を消す", "問い合わせる"]
SECRET_CODE = {"access", "auth", "backup", "confirmation", "invite", "invitation", "join", "login", "otp", "pass", "pin", "private", "reset", "secret", "signing", "verification", "verify", "api"}  # languageCode のような、分類を表すものと分ける
DETAIL = ["画面", "送る文", "シーケンス図", "例外処理"]
SCREEN = ["出るもの", "押したとき", "待っている間", "失敗したとき"]
FAIL = ["条件を満たさない", "入力の誤り", "2回の実行", "同時の操作", "通信の切断", "外部のサービスの停止", "権限の喪失", "悪用と大量の操作"]
EMPTY_WHY = re.compile(r"(絶対に|特に)?(起き|起こら|発生し|あり|考えられ)(ない|ません|得ない|えない)(ため|から|ので)?|なし|不要|問題(ない|ありません)")


def lines(text: str):
    """コードブロックの外の行だけを、行番号と一緒に返す。"""
    code = False
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            code = not code
        elif not code:
            yield i, line


def headings(text: str) -> list[tuple[int, int, str]]:
    return [(i, len(m.group(1)), m.group(2).strip()) for i, line in lines(text) if (m := re.match(r"(#{1,6})\s+(.*)", line))]


def anchors(text: str) -> set[str]:
    """GitHubが見出しから作るリンク先の名前。同じ見出しの2つ目からは -1、-2 が付く。"""
    seen, out = {}, set()
    for _, _, t in headings(text):
        a = re.sub(r"[^\w\- ]", "", t.lower(), flags=re.UNICODE).replace(" ", "-")
        out.add(a if a not in seen else f"{a}-{seen[a]}")
        seen[a] = seen.get(a, 0) + 1
    return out


def targets(text: str):
    for i, line in lines(text):
        for t in re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", line):
            if not re.match(r"[a-z]+:", t):
                yield i, unquote(t)


def check_links(f: Path, text: str, pb: ops.Problems) -> None:
    for i, target in targets(text):
        file, _, frag = target.partition("#")
        dest = (f.parent / file).resolve() if file else f
        if not dest.exists():
            pb.error(f"{f}:{i}", f"リンク先のファイルがありません：{target}")
        elif frag and dest.suffix == ".md" and frag not in anchors(ops.read(dest)):
            pb.error(f"{f}:{i}", f"リンク先の見出しがありません：{target}")


def rules(text: str) -> dict[str, str]:
    """要件の番号と文。"""
    return {m.group(1): m.group(2) for _, x in lines(text) if (m := re.match(r"- \[(1\.\d+\.\d+)\] (.+)", x))}


def errors(text: str) -> dict[str, str]:
    return {m.group(1): m.group(2) for _, x in lines(text) if (m := re.match(r"- \[(3\.\d+\.E\d+)\] (.+)", x))}


def check_rules(rel: str, text: str, pb: ops.Problems) -> None:
    group, seen = "", set()
    for i, line in lines(text):
        if m := re.match(r"## (1\.\d+) ", line):
            group = m.group(1)
        elif line.startswith("- "):
            m = re.match(r"- \[(1\.\d+)\.(\d+)\] \S", line)
            if not m or m.group(1) != group:
                pb.error(f"{rel}:{i}", f"要件の先頭に、[{group or '1.1'}.1] のような番号を付けてください")
            elif line.split("]")[0] in seen:
                pb.error(f"{rel}:{i}", "同じ番号の要件があります")
            seen.add(line.split("]")[0])
    if not rules(text):
        pb.error(rel, "要件が1つもありません")


def check_design(rel: str, text: str, wants: dict[str, str], writes: set[str], pb: ops.Problems) -> set[str]:
    rows = [[c.strip() for c in line.strip().strip("|").split("|")] for _, line in lines(text) if re.match(r"\|\s*3\.\d+\s*\|", line)]
    details = {t.split(" ", 1)[0]: t.split(" ", 1)[1] for _, lv, t in headings(text) if lv == 2 and re.match(r"3\.\d+ \S", t)}
    listed, used, covered, used_by = {}, set(), set(), {}
    for r in rows:
        if len(r) != 6:
            pb.error(rel, f"処理の一覧の列は6つです（番号、処理名、実行者、実行タイミング、API、要件）：{r[0]}")
            continue
        if r[0] in listed:
            pb.error(rel, f"同じ番号の処理があります：{r[0]}")
        listed[r[0]] = r[1]
        if not set(re.split(r"[・、]", r[2])) <= ACTORS:
            pb.error(rel, f"{r[0]} の実行者は {'・'.join(sorted(ACTORS))} から選んでください：{r[2]}")
        if not re.search(r"[うくすつぬぶむるえ]$", r[1]):
            pb.note(rel, f"{r[0]} の処理名は「〜する」の形にしてください：{r[1]}")
        used_by[r[0]] = {x for x in re.split(r"[、,\s]+", r[4]) if x and x != "なし"} & writes
        used |= {x for x in re.split(r"[、,\s]+", r[4]) if x and x != "なし"}
        nos = set(re.findall(r"1\.\d+\.\d+", r[5]))
        covered |= nos
        if not nos and "なし" not in r[5]:
            pb.error(rel, f"{r[0]} の要件の列に、守る要件の番号を書いてください")
        for n in sorted(nos - set(wants)):
            pb.error(rel, f"{r[0]} の要件 {n} が、要件定義書にありません")
    for n in sorted(set(wants) - covered):
        pb.error(rel, f"要件 {n} を守る処理がありません：{wants[n][:40]}")
    if not listed:
        pb.error(rel, "処理の一覧に処理がありません")
    for no in sorted(set(listed) | set(details)):
        if listed.get(no) != details.get(no):
            pb.error(rel, f"{no} の名前が、一覧「{listed.get(no, 'なし')}」と詳細「{details.get(no, 'なし')}」で違います")
    for part in re.split(r"(?m)^## (?=3\.\d+ )", text)[1:]:
        no = part.split(" ", 1)[0]
        if not re.search(r"(?m)^- 実行できる条件：\S", part):
            pb.error(rel, f"{no} に「実行できる条件」がありません")
        got = [t for _, lv, t in headings(part) if lv == 3]
        if got != DETAIL:
            pb.error(rel, f"{no} の見出しは {'、'.join(DETAIL)} をこの順番で置いてください（今は {'、'.join(got) or 'なし'}）")
            continue
        body = {t: b for t, b in re.findall(r"(?ms)^### ([^\n]+)\n(.*?)(?=^### |\Z)", part)}
        if not re.search(r"(?m)^- なし。$", body["画面"]):
            for k in SCREEN:
                if not re.search(rf"(?m)^\s*- {k}：\S.{{4,}}", body["画面"]):
                    pb.error(rel, f"{no} の画面に「{k}：」がありません。画面がない処理なら「- なし。」と書いてください")
        if not re.search(r"sequenceDiagram\s*\n(?:\s*(?!```)\S.*\n)*?\s*\S+?-{1,2}(?:>>|>|x|\)).+?:\s*\S", body["シーケンス図"]):
            pb.error(rel, f"{no} のシーケンス図に、やり取り（A->>B: 内容）がありません")
        tail = body["例外処理"]
        none = " ".join(re.findall(r"(?m)^- 起きないもの：(.+)$", tail))
        who = set(re.split(r"[・、]", next((r[2] for r in rows if r[0] == no and len(r) == 6), "")))
        must = ({"同時の操作", "2回の実行"} if "SYSTEM" in who else set()) | ({"悪用と大量の操作"} if "GUEST" in who and (used_by.get(no) or "なし。" not in body["送る文"]) else set())
        for k, why in re.findall(rf"({'|'.join(FAIL)})（([^）]*)）", none):
            if EMPTY_WHY.fullmatch(why.strip("。 ")):
                pb.error(rel, f"{no} の「{k}」に、起きない理由が書かれていません。何が防いでいるかを書いてください：「{why}」")
            elif k in must:
                pb.error(rel, f"{no} の「{k}」は、起きないものにできません。" + ("自動で動く処理は、前の回が終わる前に次が始まることも、もう一度動くこともあります" if k != "悪用と大量の操作" else "ログインしていない人が使えて、データを変えるか、だれかに文を送る処理です。回数の上限と、他人のアドレスを使われたときの扱いを決めてください"))
            else:
                pb.note(rel, f"{no} の「{k}」が本当に起きないかを確かめてください：{why}")
        for k in FAIL:
            hit = re.search(rf"(?m)^- \[{re.escape(no)}\.E\d+\] {k}：.+場合：\S.{{9,}}", tail)
            if not hit and not re.search(rf"{k}（[^）]{{4,}}）", none):
                pb.error(rel, f"{no} の例外処理に「{k}」がありません。「- [{no}.E1] {k}：〜の場合：〜する。」と書くか、起きない理由を「- 起きないもの：{k}（理由）」に書いてください")
        ids = re.findall(r"(?m)^- \[(3\.\d+\.E\d+)\]", tail)
        if len(ids) != len(set(ids)):
            pb.error(rel, f"{no} の例外に、同じ番号があります")
    return used


def check_scenes(text: str, features: set[str], pb: ops.Problems) -> None:
    """お客さんが知ってからやめるまでの場面に、機能の抜けがないかを調べる。1つの機能だけを作り、払う方法のない商品を公開しないため。"""
    rows = {c[0]: c[1] for _, x in lines(text) if x.startswith("|") and len(c := [y.strip() for y in x.strip().strip("|").split("|")]) >= 2}
    named = set()
    for k in SCENES:
        v = rows.get(k, "")
        got = set(re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.sub(r"（[^）]*）", "", v)))  # 括弧の中は、理由か説明
        named |= got
        if not v:
            pb.error("common.md", f"機能の一覧に「{k}」がありません")
        elif miss := sorted(got - features):
            pb.error("common.md", f"「{k}」の機能の設計書がありません：{'、'.join(miss)}")
        elif not got and not re.search(r"ない（[^）]{8,}）|固定のページ", v):
            pb.error("common.md", f"「{k}」には、機能のフォルダの名前か、「固定のページ」か、「ない（理由）」を書いてください")
        elif not got and "ない（" in v:
            pb.note("common.md", f"「{k}」がなくてよいかを確かめてください：{v}")
    for x in sorted(features - named):
        pb.error("common.md", f"機能 {x} が、機能の一覧にありません")


def check_docs(docs: Path, pb: ops.Problems) -> None:
    files = [f for f in sorted(docs.rglob("*.md")) if "node_modules" not in f.parts]
    index = docs / "INDEX.md"
    linked = {(docs / t.partition("#")[0]).resolve() for _, t in targets(ops.read(index))} if index.is_file() else set()
    if not index.is_file():
        pb.error(str(docs), "INDEX.md（索引）がありません")
    if not (docs / "common.md").is_file():
        pb.error("common.md", "共通の設計書がありません。技術、データ、公開先、送る仕組み、見た目が決まっていないと、開発の担当が勝手に決めることになります")
    features = sorted({f.parent for f in files if f.name in ("requirements.md", "design.md")})
    if not features:
        pb.error(str(docs), "機能の設計書が1つもありません")
    seen: dict[str, str] = {}
    used: set[str] = set()
    if (docs / "common.md").is_file():
        check_scenes(ops.read(docs / "common.md"), {d.name for d in features}, pb)
    api = next((p for p in (docs / "contracts" / "openapi.json", docs.parent / "contracts" / "openapi.json") if p.is_file()), None)
    spec = ops.load(api) if api else {}
    writes = {op.get("operationId") for x in (spec.get("paths") or {}).values() for m, op in x.items() if m in ("post", "patch", "delete", "put")} - {None}
    for d in features:
        for n in ("requirements.md", "design.md"):
            if not (d / n).is_file():
                pb.error(d.name, f"{n} がありません")
    for f in files:
        text, rel = ops.read(f), f.relative_to(docs).as_posix()
        check_links(f, text, pb)
        if f == index:
            continue
        if f.resolve() not in linked:
            pb.error(rel, "索引に載っていません")
        hs = headings(text)
        if f.name in FRAMES and [t for _, lv, t in hs if lv == 1][1:] != FRAMES[f.name]:
            pb.error(rel, f"大見出しは {'、'.join(FRAMES[f.name])} をこの順番で置いてください")
        for (i, lv, t), nxt in zip(hs, hs[1:] + [(len(text.splitlines()) + 1, 0, "")]):
            if i != hs[0][0] and nxt[1] <= lv and not "".join(text.splitlines()[i:nxt[0] - 1]).strip():
                pb.error(f"{rel}:{i}", f"中身のない見出しです：{t}")
        for i, line in lines(text):
            for x in LEFT:
                if x in line:
                    pb.error(f"{rel}:{i}", f"ひな形の文が残っています：「{x[:40]}」")
                    break
            for rx, msg, add in ((UNFINISHED, "決まっていないことが残っています", pb.error), (SCOPE, "今回の範囲に入らないことは書きません", pb.error),
                                 (VAGUE, "条件か対象を具体的に書けないかを見てください", pb.note), (MAYBE, "決まっていないという意味なら、決めてから書いてください", pb.note)):
                if m := rx.search(line):
                    add(f"{rel}:{i}", f"{msg}：「{m.group(0)}」")
            key = ops.normalize(re.sub(r"^\s*- (\[[^\]]+\] )?", "", line))
            if line.lstrip().startswith("- ") and len(key) >= 20 and "](" not in line and "起きないもの" not in line:
                if key in seen and seen[key] != rel:
                    pb.error(f"{rel}:{i}", f"同じ内容が {seen[key]} にもあります。1か所にまとめ、もう片方からリンクしてください")
                seen.setdefault(key, rel)
        if f.name == "requirements.md":
            check_rules(rel, text, pb)
        if f.name == "design.md":
            req = f.parent / "requirements.md"
            used |= check_design(rel, text, rules(ops.read(req)) if req.is_file() else {}, writes, pb)
    if api:
        check_api(spec, pb)
        have = {op.get("operationId") for x in (spec.get("paths") or {}).values() for m, op in x.items() if m in ("get", "post", "patch", "delete", "put")}
        for x in sorted(used - have):
            pb.error("API", f"設計書にある {x} が、{api.name} にありません")
        for x in sorted(have - used - {None}):
            pb.error("API", f"{x} を使う処理が、設計書にありません")
    elif used:
        pb.error("API", f"contracts/openapi.json がありません。設計書は {'、'.join(sorted(used)[:3])} を使っています")


def words(name: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)]


def is_secret(name: str) -> bool:
    """秘密の値か個人情報の名前か。最後の語で決める（emailTemplate は秘密ではない）。pageToken は一覧の続きを示す値で、秘密ではない（AIP-158）。"""
    w = words(name)
    if not w or name in ("pageToken", "nextPageToken"):
        return False
    return w[-1] in {"token", "secret", "password", "email", "phone"} or w[-1] in {"key", "code"} and (len(w) == 1 or w[-2] in SECRET_CODE)


def resolve(spec: dict, x: dict) -> dict:
    """$ref の先をたどる。なければ空を返し、呼んだ側で「書かれていない」と扱う。"""
    for _ in range(10):
        if not isinstance(x, dict) or "$ref" not in x:
            return x if isinstance(x, dict) else {}
        here = spec
        for k in x["$ref"].removeprefix("#/").split("/"):
            here = here.get(k, {}) if isinstance(here, dict) else {}
        x = here
    return {}


def shape(spec: dict, x: dict) -> bool:
    """本文か応答に、項目の形が書かれているか。"""
    for c in (x.get("content") or {}).values():
        got = resolve(spec, c.get("schema") or {})
        if any(got.get(k) for k in ("properties", "items", "allOf", "oneOf", "anyOf")):
            return True
    return False


def check_api(spec: dict, pb: ops.Problems) -> None:
    if not spec.get("paths"):
        pb.error("API", "paths が空です")
    ids: dict[str, str] = {}
    for p, ops_ in (spec.get("paths") or {}).items():
        path, _, verb = p.partition(":")  # 動詞は、最後の「:」の後ろに置く（AIP-136）
        parts = [s for s in path.split("/") if s]
        if parts and re.fullmatch(r"v\d+", parts[0]):
            parts = parts[1:]
        else:
            pb.error(p, "先頭に /v1 のような番号を付けてください")
        for s in parts:
            if s.startswith("{"):
                if is_secret(s.strip("{}")):
                    pb.error(p, f"「{s}」をURLに入れると記録に残ります。Authorization ヘッダーか、POST の本文で送ってください")
            elif not re.fullmatch(r"[a-z]+([A-Z][a-z]+)*", s):
                pb.error(p, f"「{s}」は camelCase にしてください")
            elif len(re.findall(r"[A-Z]", s)) > 1:
                pb.error(p, f"「{s}」は3語以上です。1語か2語にしてください")
        plural = lambda s: s.endswith("s") or s in ("people", "children", "media")  # noqa: E731
        if verb and not re.fullmatch(r"[a-z]+([A-Z][a-z]+){0,2}", verb):
            pb.error(p, f"「:」の後ろには、動詞を camelCase で1つだけ、URLの最後に置いてください：「{verb}」")
        if re.fullmatch(r"(get|list|create|update|delete)([A-Z]\w*)?", verb or (parts[-1] if parts else "")):
            pb.error(p, "URLに get、list、create、update、delete を付けず、メソッドで表してください")
        used = {m for m in ops_ if m in ("get", "post", "put", "patch", "delete")}
        single = len(parts) >= 2 and not verb and not parts[-1].startswith("{") and not plural(parts[-1]) and (parts[-2].startswith("{") or parts[-2] == "me") and used <= {"get", "patch"}  # 1つしかないもの（AIP-156。例：/v1/shops/{shop}/calendar）
        for k, s in enumerate(parts):
            after = parts[k + 1] if k + 1 < len(parts) else ""
            top = k == 0 or not parts[k - 1].startswith("{") and parts[k - 1] != "me"
            if k == len(parts) - 1 and single:
                continue
            if not s.startswith("{") and s != "me" and (after.startswith("{") or top or k == len(parts) - 1) and not s.endswith("s") and s not in ("people", "children", "media"):
                pb.error(p, f"「{s}」は、集まりの名前を複数形で書いてください。動きを表すURLなら、対象の後ろに「:」と動詞を置きます（例：/v1/reservations/{{reservation}}:cancel）")
        for a, b in zip(parts, parts[1:]):
            if a.startswith("{") and b.startswith("{"):
                pb.error(p, "IDが続いています。IDの前には、何の集まりかを書いてください")
        shared = ops_.get("parameters") or []
        for m, op in ops_.items():
            if m not in ("get", "post", "put", "patch", "delete"):
                continue
            w = f"{m.upper()} {p}"
            oid = op.get("operationId")
            if not oid:
                pb.error(w, "operationId がありません")
            elif oid in ids:
                pb.error(w, f"operationId が {ids[oid]} と同じです")
            ids[oid or w] = w
            if m == "put":
                pb.error(w, "値の変更は PATCH にしてください")
            if m in ("get", "delete") and op.get("requestBody"):
                pb.error(w, "GET と DELETE は本文を持たせません")
            if verb and m not in ("get", "post"):
                pb.error(w, "「:」の後ろに動詞があるURLは、読むだけなら GET、ほかは POST にしてください")
            elif verb and m == "get":
                pb.note(w, f"「:{verb}」が、読むだけで何も変えないことを確かめてください。変えるなら POST にします")
            for q in [*shared, *(op.get("parameters") or [])]:
                q = resolve(spec, q)
                name = q.get("name", "")
                if q.get("in") in ("query", "path") and is_secret(name) and "{" + name + "}" not in parts:
                    pb.error(w, f"「{name}」をURLに入れると記録に残ります。Authorization ヘッダーか、POST の本文で送ってください")
            given = {q.get("name") for q in (resolve(spec, x) for x in [*shared, *(op.get("parameters") or [])]) if q.get("in") == "path"}
            for x in re.findall(r"\{(\w+)\}", p):
                if x not in given:
                    pb.error(w, f"パスの値 {{{x}}} の説明が、parameters にありません")
            if (m == "patch" or m == "post" and not verb) and not shape(spec, resolve(spec, op.get("requestBody") or {})):
                pb.error(w, "送る項目（requestBody の schema）が書かれていません")
            good = [resolve(spec, x) for c, x in (op.get("responses") or {}).items() if str(c).startswith("2")]
            if not good:
                pb.error(w, "成功したときの応答（2xx）が書かれていません")
            elif m == "get" and not any(shape(spec, x) for x in good):
                pb.error(w, "受ける項目（応答の schema）が書かれていません")
            if "security" not in op and "security" not in spec:
                pb.error(w, "本人確認の方法（security）が書かれていません。だれでも使えるなら [] と書いてください")
            elif not op.get("security", spec.get("security")):
                pb.note(w, "だれでも使えるAPIです。回数の上限と、見せてよい情報かを確かめてください")
            if not any(str(c).startswith("4") or c == "default" for c in op.get("responses") or {}):
                pb.error(w, "失敗したときの応答（4xx か default）が書かれていません")


SKIPPED = re.compile(r"\.(?:skip|todo|fixme|fails)\b|\b(?:xit|xtest|xdescribe)\(|\b(?:skip|todo):\s*(?:true|['\"])")


def trace(docs: Path, tests: Path, feature: str | None, pb: ops.Problems) -> None:
    """テストの名前に「feature:1.2.1」「feature:3.1.E1」と書いて、要件と例外に結び付ける。"""
    names = []
    for f in tests.rglob("*"):
        if f.is_file() and "node_modules" not in f.parts and f.suffix in {".ts", ".tsx", ".js", ".mjs", ".py", ".go", ".yaml", ".yml", ".dart", ".kt", ".swift"}:
            names += [x for x in f.read_text(encoding="utf-8", errors="ignore").splitlines() if not re.match(r"\s*(//|#|\*)", x) and not SKIPPED.search(x)]
    marks = set(re.findall(r"\b([a-z0-9]+(?:-[a-z0-9]+)*):((?:1\.\d+\.\d+)|(?:3\.\d+\.E\d+))\b", "\n".join(re.sub(r"(?<![:\"'`\w])//.*", "", x) for x in names)))
    want = {}
    for f in docs.rglob("requirements.md"):
        if feature in (None, f.parent.name):
            d = f.parent / "design.md"
            want |= {(f.parent.name, k): t for k, t in (rules(ops.read(f)) | (errors(ops.read(d)) if d.is_file() else {})).items()}
    if not want:
        pb.error(str(docs), "対象の要件が1つもありません")
    for k, t in sorted(want.items()):
        if k not in marks:
            pb.error(f"{k[0]}:{k[1]}", f"確かめるテストがありません：{t[:60]}")
    for k in sorted(marks - set(want)):
        if k[0] in {w[0] for w in want}:
            pb.error(f"{k[0]}:{k[1]}", "テストが指す要件か例外がありません")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    p = sub.add_parser("init")
    for k in ("docs", "feature", "title"):
        p.add_argument("--" + k, required=True)
    sub.add_parser("check").add_argument("--docs", required=True)
    sub.add_parser("api").add_argument("--openapi", required=True)
    p = sub.add_parser("trace"); p.add_argument("--docs", required=True); p.add_argument("--tests", required=True); p.add_argument("--feature")
    a = ap.parse_args()
    pb = ops.Problems()
    if a.action == "init":
        docs = Path(a.docs)
        for name in ("requirements.md", "design.md"):
            ops.save(docs / ops.slug(a.feature, "feature") / name, ops.read(ASSETS / name).replace("{{name}}", a.title), new=True)
        if not (docs / "common.md").is_file():
            ops.save(docs / "common.md", ops.read(ASSETS / "common.md"))
        index = docs / "INDEX.md"
        text = ops.read(index) if index.is_file() else "# 設計文書の索引\n\n- [共通の設計書](common.md)：技術、データ、公開先、送る仕組み、見た目、作る順番\n\n| 機能 | 要件定義書 | 設計書 |\n|---|---|---|\n"
        ops.save(index, text.rstrip("\n") + f"\n| {a.title} | [{a.feature}/requirements.md]({a.feature}/requirements.md) | [{a.feature}/design.md]({a.feature}/design.md) |")
        print(f"作りました：{docs / a.feature}")
        return 0
    if a.action == "api":
        if not a.openapi.endswith(".json"):
            raise ops.OpsError("JSONの契約を渡してください。YAMLで管理しているなら、JSONに変換してから渡します")
        check_api(ops.load(a.openapi), pb)
        return pb.finish("APIは基準に合っています")
    if not Path(a.docs).is_dir():
        raise ops.OpsError(f"フォルダがありません：{a.docs}")
    if a.action == "check":
        check_docs(Path(a.docs), pb)
        return pb.finish("設計書の書き方に問題はありません。内容が目的に合うかは、読んで確かめてください")
    if not Path(a.tests).is_dir():
        raise ops.OpsError(f"フォルダがありません：{a.tests}")
    trace(Path(a.docs), Path(a.tests), a.feature, pb)
    return pb.finish("要件と例外の全てに、名前が合うテストがあります。テストの中身が要件と同じかは、読んで確かめてください")


if __name__ == "__main__":
    ops.run(main)
