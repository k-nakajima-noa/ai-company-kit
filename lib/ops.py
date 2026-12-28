"""各スキルのスクリプトが使う共通部品。Pythonの標準ライブラリだけで動く。

終了コード：0は問題なし、1は検査で問題が見つかった、2は入力の誤り。
"""

from __future__ import annotations

import base64
import csv
import datetime as dt
import difflib
import fcntl
import hashlib
import io
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unicodedata
from decimal import Decimal
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse

CODE = Path(os.environ.get("AI_COMPANY_KIT_CODE") or Path(__file__).resolve().parents[1])  # 手順書、プログラム、ひな形のある場所（プラグインの一番上）
DATA_MARK = ".operation-data"   # 記録のリポジトリの一番上に置く印のファイル
NOREPLY_MARK = ".noreply-only"  # 公開するリポジトリの一番上に置く印のファイル。あると、pushの前の検査が、commitの名義を調べる
NOREPLY = ("@users.noreply.github.com", "noreply@github.com")


def _repo_top(here: Path) -> Path:
    """今いる場所を含むリポジトリの一番上。リポジトリの中でなければ、今いる場所。"""
    return next((d for d in (here, *here.parents) if (d / ".git").exists()), here)


def _data_root() -> Path:
    """記録と事業の中身を置く場所。印のファイルのある、記録のリポジトリ。

    1. 環境変数があれば、その場所。
    2. 今いる場所か、その上のフォルダに印があれば、そこ（記録のリポジトリの中で動かしたとき）。
    3. 今いるフォルダの直下か、今いるリポジトリの隣に、印のあるフォルダが1つだけあれば、そこ（事業のリポジトリの中や、リポジトリを並べたフォルダで動かしたとき）。
    見つからなければ止まる。記録を、関係のない場所に書かないため。
    印のあるものが2つ以上あっても止まる。別の事業の記録に、取り違えて書かないため。
    """
    if os.environ.get("AI_COMPANY_KIT_ROOT"):
        return Path(os.environ["AI_COMPANY_KIT_ROOT"])
    here = Path.cwd().resolve()
    for d in (here, *here.parents):
        if (d / DATA_MARK).is_file():
            return d
    found = set()
    for base in (here, _repo_top(here).parent):
        if (base / ".claude-plugin").is_dir():  # プラグインのリポジトリの中。ひな形（template/）にも印があるが、記録の場所ではない
            continue
        try:
            found |= {d.resolve() for d in base.iterdir() if d.is_dir() and (d / DATA_MARK).is_file()}
        except OSError:
            pass
    if len(found) == 1:
        return found.pop()
    if found:
        why = f"記録のリポジトリが2つ以上あります：{'、'.join(sorted(d.name for d in found))}。使うほうのリポジトリの中に移ってから動かすか、環境変数 AI_COMPANY_KIT_ROOT に、その場所を入れてください"
    else:
        why = (f"記録のリポジトリが見つかりません。記録は書いていません。印のファイル（{DATA_MARK}）のある記録のリポジトリの中か、その隣のリポジトリの中で動かしてください。"
               "まだ作っていないなら、work-record のスキルの「最初の設定」を行ってください")
    print(why, file=sys.stderr)
    sys.exit(2)  # 検査の結果（0か1）と区別する。pushの前の検査が、「鍵が見つかった」と取り違えないため


ROOT = _data_root()


class OpsError(Exception):
    """入力の誤り。スクリプトを動かした担当が直せるように、場所と直し方を書く。"""


# ---- ファイル ----

def read(path: Path | str) -> str:
    p = Path(path)
    if not p.is_file():
        raise OpsError(f"ファイルがありません：{p}")
    try:
        return p.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise OpsError(f"{p}：文字コードがUTF-8ではありません。UTF-8で保存し直してください（Excelなら「CSV UTF-8」を選ぶ）") from None


def rows(path: Path | str, columns: set[str]) -> list[tuple[int, dict]]:
    """CSVを、行番号と一緒に読む。列が足りない行も、空の文字として返す。"""
    got = csv.DictReader(io.StringIO(read(path), newline=""))
    items = [(got.line_num, x) for x in got]
    if wide := [i for i, x in items if None in x]:  # 引用符で囲まない「,」で列がずれると、残りを黙って捨てることになる
        raise OpsError(f"{path}：{wide[0]}行目の列が、1行目より多くなっています。値の中の「,」は、値の全体を「\"」で囲んでください（ほかに{len(wide) - 1}行）")
    lack = columns - set(got.fieldnames or [])
    if lack:
        raise OpsError(f"{path}：1行目に列の名前がありません：{'、'.join(sorted(lack))}")
    return [(i, {k: (v or "").strip() for k, v in x.items()}) for i, x in items]


def load(path: Path | str):
    p = Path(path)
    if not p.is_file():
        raise OpsError(f"ファイルがありません：{p}")
    try:
        return json.loads(read(p))
    except json.JSONDecodeError as e:
        raise OpsError(f"{p}：JSONとして読めません（{e.lineno}行目 {e.colno}文字目）：{e.msg}") from e


def save(path: Path | str, data, *, new: bool = False) -> Path:
    p = Path(path)
    if new and p.exists():
        raise OpsError(f"すでにあります：{p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
    try:
        raw = (text.rstrip("\n") + "\n").encode("utf-8")
    except UnicodeEncodeError as e:
        raise OpsError(f"保存できない文字があります（{e.start + 1}文字目の近く。途中で切れた文字か、片方だけの絵文字）。文を直してから、もう一度動かしてください") from None
    part = p.with_name(f".{p.name}.{os.getpid()}.part")  # 別の名前で書き終えてから入れ替える。途中で止まっても、前の中身が残る
    part.write_bytes(raw)
    if p.exists():
        part.chmod(p.stat().st_mode)
    part.replace(p)
    return p


def _over(base, mine):
    if isinstance(base, dict) and isinstance(mine, dict):
        return base | {k: _over(base[k], v) if k in base else v for k, v in mine.items()}
    if isinstance(base, list) and isinstance(mine, list) and all(isinstance(x, dict) and "id" in x for x in [*base, *mine]):
        rows = {x["id"]: x for x in base} | {x["id"]: x for x in mine}  # id が同じ行は、行ごと差し替える
        return list(rows.values())
    return mine


def merged(default: Path | str):
    """スキルに付いている初めの値に、記録のリポジトリの knowledge/ にある同じ名前のファイルを重ねたもの。

    スキルの中のファイルは書き換えられない。公式の資料で確かめ直した上限や法律、足した言葉は、記録のリポジトリの側に書く。
    重ね方：項目の集まり（{}）は、同じ名前の項目だけを上書きし、ない項目は足す。id を持つ行の並びは、同じ id の行を差し替え、ない行は足す。
    """
    base, mine = load(default), ROOT / "knowledge" / Path(default).name
    return _over(base, load(mine)) if mine.is_file() else base


MARK = "<!-- ここから下は手で書く。作り直しても残る -->"


def save_report(path: Path | str, text: str) -> Path:
    """スクリプトが作る報告書を保存する。印より下に手で書いた説明は、作り直しても残す。"""
    p = Path(path)
    old = p.read_text(encoding="utf-8") if p.is_file() else ""
    return save(p, f"{text.rstrip()}\n\n{MARK}\n{old.split(MARK, 1)[1].strip(chr(10)) if MARK in old else ''}")


def same_report(path: Path | str, text: str, pb: Problems) -> None:
    """本人が読む報告書が、今の記録から作り直したものと同じか。記録だけを直すと、本人は古い数字で決めてしまう。"""
    p = Path(path)
    if p.is_file() and read(p).split(MARK, 1)[0].strip() != text.strip():
        pb.error(p.name, "今の記録から作ったものと違います。報告書を作る命令を、もう一度動かしてください（印より上は手で直さない）")


def today() -> dt.date:
    """日本時間の今日。試験では AI_COMPANY_KIT_TODAY で固定する。"""
    fixed = os.environ.get("AI_COMPANY_KIT_TODAY")
    if fixed:
        return dt.date.fromisoformat(fixed)
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()


def mine(d, key: str, want: str) -> None:
    """別の事業か、別の記録を写したまま使うことを防ぐ。"""
    if not isinstance(d, dict):
        raise OpsError("ファイルの中身は、項目の集まり（{}）で書いてください")
    if d.get(key) != want:
        raise OpsError(f"{key}（{d.get(key)}）が、ファイルかフォルダの名前（{want}）と違います。別の記録を写していないかを確かめてください")


def slug(value: str, label: str = "id") -> str:
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value or ""):
        raise OpsError(f"{label} は英小文字、数字、ハイフンで書いてください：{value!r}")
    return value


# ---- 入力の検査 ----

class Problems:
    """見つかった問題を集める。errorは直すまで通らない。noteは読んで判断する。"""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.notes: list[str] = []

    def error(self, where: str, message: str) -> None:
        self.errors.append(f"{where}：{message}")

    def note(self, where: str, message: str) -> None:
        self.notes.append(f"{where}：{message}")

    def listed(self, where: str, message: str, xs: list[str]) -> None:
        """担当の判断を、手がかりの言葉に当たるかに関係なく全て並べる。当たらない見落としも、検品の目に触れるようにするため。"""
        if xs:
            self.note(where, message + "：" + "".join(f"\n　　・{x}" for x in xs))

    def finish(self, ok: str) -> int:
        for n in self.notes:
            print("確認　" + n)
        for e in self.errors:
            print("要修正　" + e)
        print(f"結果：要修正 {len(self.errors)}件、確認 {len(self.notes)}件" if self.errors else f"結果：{ok}（確認 {len(self.notes)}件）")
        return 1 if self.errors else 0


def _is_date(v) -> bool:
    try:
        return isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) is not None and bool(dt.date.fromisoformat(v))
    except ValueError:
        return False


_KINDS = {
    "any": (lambda v: True, "", None),
    "text": (lambda v: isinstance(v, str) and v.strip() != "", "空でない文を書いてください", ""),
    "int": (lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0, "0以上の整数を書いてください", None),
    "num": (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v), "数を書いてください", None),
    "rate": (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1, "0から1の割合を書いてください（3%は0.03）", None),
    "date": (_is_date, "2026-12-25 の形で書いてください", ""),
    "month": (lambda v: isinstance(v, str) and _is_date(v + "-01"), "2026-12 の形で書いてください", ""),
    "plus": (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0, "0より大きい数を書いてください", None),
    "money": (lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0, "0以上の金額を書いてください", None),
    "url": (lambda v: isinstance(v, str) and re.fullmatch(r"https://[\w.-]+(:\d+)?([/?#][^\s|]*)?", v) is not None, "https:// で始まるアドレスを書いてください", ""),
    "web": (lambda v: isinstance(v, str) and re.fullmatch(r"https?://[\w.-]+(:\d+)?([/?#][^\s|]*)?", v) is not None, "http:// か https:// で始まるアドレスを書いてください", ""),
    "bool": (lambda v: isinstance(v, bool), "true か false を書いてください", None),
}


def check(data, spec: dict, where: str, pb: Problems) -> bool:
    """specの形に合うかを調べる。

    値の種類：上の _KINDS の名前、("one", [選択肢])、("texts", 最小数)、("list", spec, 最小数)、入れ子のdict。
    キーの末尾に ? を付けると省略できる。決まりにないキーは書き間違いとして扱う。
    """
    before = len(pb.errors)
    if not isinstance(data, dict):
        pb.error(where, "項目の集まり（{}）で書いてください")
        return False
    names = {k.rstrip("?") for k in spec}
    for k in data:
        if k not in names:
            near = difflib.get_close_matches(k, names, 1)
            pb.error(where, f"「{k}」という項目はありません" + (f"。「{near[0]}」の書き間違いですか" if near else ""))
    for key, kind in spec.items():
        name = key.rstrip("?")
        at = f"{where} の {name}"
        if name not in data:
            if not key.endswith("?"):
                pb.error(at, "がありません" + (f"。次から選んで書いてください：{'、'.join(map(str, kind[1]))}" if isinstance(kind, tuple) and kind[0] == "one" else "" if isinstance(kind, (dict, tuple)) else f"。{_KINDS[kind][1]}"))
            continue
        v = data[name]
        if isinstance(kind, dict):
            check(v, kind, at, pb)
        elif isinstance(kind, tuple) and kind[0] == "one":
            if v not in kind[1]:
                pb.error(at, f"次のどれかにしてください：{'、'.join(map(str, kind[1]))}")
        elif isinstance(kind, tuple) and kind[0] == "texts":
            if not isinstance(v, list) or len(v) < kind[1] or not all(_KINDS["text"][0](x) for x in v):
                pb.error(at, f"空でない文を{kind[1]}つ以上並べてください")
        elif isinstance(kind, tuple) and kind[0] == "list":
            if not isinstance(v, list) or len(v) < kind[2]:
                pb.error(at, f"{kind[2]}件以上書いてください")
            else:
                for i, x in enumerate(v):
                    label = x.get("id") or x.get("name") if isinstance(x, dict) else None
                    check(x, kind[1], f"{at}[{label or i + 1}]", pb)
        elif not _KINDS[kind][0](v):
            pb.error(at, _KINDS[kind][1])
    return len(pb.errors) == before


def blank(spec: dict) -> dict:
    """specから、書き込むための空のひな形を作る。"""
    out = {}
    for key, kind in spec.items():
        if isinstance(kind, dict):
            v = blank(kind)
        elif isinstance(kind, tuple):
            v = "｜".join(map(str, kind[1])) if kind[0] == "one" else [] if kind[0] == "texts" or (kind[0] == "list" and kind[2] == 0) else [blank(kind[1])]
        else:
            v = _KINDS[kind][2]
        out[key.rstrip("?")] = v
    return out


# ---- 計算 ----

def binom_cdf(k: int, n: int, p: float) -> float:
    """成功率pの試行をn回行ったとき、成功がk回以下になる確率。"""
    if k < 0:
        return 0.0
    if k >= n or p <= 0:
        return 1.0
    if p >= 1:
        return 0.0
    lp, lq, lg = math.log(p), math.log1p(-p), math.lgamma
    return min(1.0, math.fsum(math.exp(lg(n + 1) - lg(i + 1) - lg(n - i + 1) + i * lp + (n - i) * lq) for i in range(k + 1)))


def interval(x: int, n: int, level: float = 0.95) -> tuple[float, float]:
    """割合の信頼区間（Clopper-Pearson法。人数が少なくても使える）。"""
    if not 0 <= x <= n or n == 0:
        raise OpsError(f"人数と件数が合いません：{n}人中{x}件")
    a = (1 - level) / 2

    def solve(f):
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if f(mid) else (lo, mid)
        return (lo + hi) / 2

    low = 0.0 if x == 0 else solve(lambda p: 1 - binom_cdf(x - 1, n, p) < a)
    high = 1.0 if x == n else solve(lambda p: binom_cdf(x, n, p) > a)
    return low, high


def compare_rates(x1: int, n1: int, x2: int, n2: int) -> float:
    """2つの割合に差がないとしたとき、今以上の差が偶然出る確率（フィッシャーの正確検定、両側）。"""
    interval(x1, n1), interval(x2, n2)
    k, n = x1 + x2, n1 + n2
    lg = math.lgamma

    def lc(a, b):
        return lg(a + 1) - lg(b + 1) - lg(a - b + 1)

    def prob(i):
        return math.exp(lc(n1, i) + lc(n2, k - i) - lc(n, k))

    seen = prob(x1)
    return min(1.0, math.fsum(p for i in range(max(0, k - n2), min(k, n1) + 1) if (p := prob(i)) <= seen * (1 + 1e-9)))


# ---- 文章 ----

def normalize(text: str) -> str:
    text = re.sub(r"https?://\S+", "", unicodedata.normalize("NFKC", text)).lower()
    return re.sub(r"[\s、。,.!！?？「」『』（）()・:：]+", "", text)


def similarity(a: str, b: str) -> float:
    """3文字ずつの重なりで測る文の近さ。0は別、1は同じ。"""
    def grams(t):
        t = normalize(t)
        return {t[i:i + 3] for i in range(max(1, len(t) - 2))} if t else set()
    x, y = grams(a), grams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


# 根拠がないと景品表示法の問題になりうる言い方。使うなら根拠のアドレスを付ける。全角と半角をそろえてから探す。
_CLAIMS = re.compile(
    r"(No\.?\s*1(?!\d)|第?1位|ナンバーワン|日本一|世界一|業界初|日本初|世界初|最安|最高品質|最大級|唯一|満足度|"
    r"絶対に|確実に|100\s*%|誰でも|だれでも|簡単に稼|永久|完全無料|通常価格|今だけ|限定\s*\d|残り\s*\d|保証|"
    r"(?<!\d)\d[\d,]*\s*(人|社|名)(が|以上が)(利用|導入|登録|愛用)|(多くの|大勢の)[^。、]{0,12}(選ばれ|使われ|利用|愛用|支持)|大人気|選ばれ(て|る)|効果が(出|あ)|治る|治り|痩せ)", re.I)


def claims(text: str) -> list[str]:
    return [m.group(0) for m in _CLAIMS.finditer(unicodedata.normalize("NFKC", text))]


# AIの文章でよく見る言い回し。使ってはいけない決まりではなく、言い換えられないかを見る。
STOCK = re.compile(
    r"(いかがでしたか|と言えるでしょう|ではないでしょうか|シームレス|革新的|画期的|圧倒的|劇的に|最適化された|"
    r"を実現します|可能性を広げ|次のステージ|新たな一歩|寄り添|時代は終わ|まさに|究極の|魔法のよう|解き放|"
    r"ただの[^。]{1,15}ではありません)")

# 個人情報。狭い式は、止める検査で使う。間違えて止めると、正しい文を直させることになるため。
_COUNTED = r"(?!\s*(?:年|か月|月|日|時|分|人|名|件|社|店|軒|円|千|万|億|割|倍|回|個|度|%|の))"
_PREF = r"(?:東京都|北海道|(?:京都|大阪)府|[一-龠]{2,3}県)"
_CITY = r"[一-龠ぁ-んァ-ヶ]{1,6}(?:市|区|町|村|郡)"
_BETWEEN = r"(?:(?![はでにをが])[一-龠ぁ-んァ-ヶー]|\s){0,16}"  # 「港区で20社」のような文を、住所と間違えない
_NUM = r"[\d一二三四五六七八九十]+"
_PII = [
    ("メールアドレス", re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("カード番号", re.compile(r"(?<![\d-])[3-6]\d{3}([ -]?)(?:\d{4}\1\d{4}\1\d{4}|\d{6}\1\d{4,5})(?![\d-])")),
    ("電話番号", re.compile(r"(?<![\d.\-])(?:\+81[- ]?\(?0?\)?\d{1,4}|\(?0\d{1,4})\)?[- ]?\(?\d{1,4}\)?[- ]\d{3,4}(?![\d-])|(?<![\d.\-])\(0\d{1,3}\) ?\d{6,8}(?!\d)|(?<![\d.\-])0\d{1,4}\(\d{1,4}\)\d{3,4}(?!\d)|\+81\d{9,10}(?!\d)|(?<![\d.])0\d{1,3}\.\d{2,4}\.\d{4}(?![\d.])|"
                          r"(?<![\d.\-])(?:0[5789]0\d{8}|0120\d{6}|0800\d{7})(?!\d)|(?i:電話|tel|fax|phone)[^\d\n]{0,8}0\d{9}(?!\d)")),
    ("郵便番号", re.compile(r"〒\s*\d{3}-?\d{4}|(?<![\d-])\d{3}-\d{4}(?![\d-])")),
    ("住所", re.compile(rf"(?:{_PREF}\s*)?{_CITY}\s?{_BETWEEN}(?:{_NUM}(?:丁目|番地|番\s?\d|条(?=[東西南北\d]))[\d\-番号地の丁目東西南北]*|\d+[-の]\d+(?:[-の]\d+)*(?!\d){_COUNTED}|(?<=[一-龠])\d+(?=\s*(?:$|\n|[、。\s])))")),
]
# 広い式は、お客さんの文を隠すときだけ狭い式に足す。隠しすぎるより、見逃すほうが害が大きいため。
_PII_WIDE = [
    ("カード番号", re.compile(r"(?<![\d-])\d{19}(?![\d-])")),
    ("電話番号", re.compile(r"(?<![\d-])(?:\+81[- ]?\d{1,4}|0\d{1,4})(?:[- .]?\(?\d{1,4}\)?[- .]?)\d{3,4}(?![\d-])")),
    ("住所", re.compile(rf"(?:{_PREF}\s*)?{_CITY}\s?[一-龠ぁ-んァ-ヶー\s]{{0,12}}{_NUM}(?:丁目|番地?|-)[\d一二三四五六七八九十\-番号地の丁目]*")),
    ("パスワード", re.compile(r"(?:パスワード|パスコード|暗証番号|合言葉|(?i:password|passcode))[はがを:=\s「『\"']{0,4}(?=[!-~]{0,30}\d)[!-~]{4,40}")),
    ("口座番号", re.compile(r"(?:普通|当座|口座(?:番号)?|貯蓄)[^\d\n]{0,8}\d{6,8}(?!\d)")),
    ("マイナンバー", re.compile(r"(?:マイナンバー|個人番号)[^\d\n]{0,8}\d{4}[ -]?\d{4}[ -]?\d{4}(?!\d)")),
]

# 先頭に長さの決まっていないくり返しを置くと、1行が長いファイルで終わらなくなる。くり返しの始まりを1か所に決めるか、長さを限る
_SECRETS = [
    ("秘密鍵", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\\nr\"'+,]{0,20}(?:[A-Za-z0-9+/]{16}|Proc-Type)")),
    ("Stripeの鍵", re.compile(r"(?a)(?<![A-Za-z0-9])(?:[sr]k_(?:live|test)|whsec)_[A-Za-z0-9]{10,}")),
    ("Cloudflareの鍵", re.compile(r"(?a)\bcf(?:ut|at|k|oat)_[A-Za-z0-9_-]{20,}")),
    ("サービスの鍵", re.compile(r"(?a)\b(?:xapp-\d-[A-Za-z0-9-]{20,}|shp(?:at|ss|ca|pa)_[a-fA-F0-9]{20,}|figd_[\w-]{20,}|ntn_[A-Za-z0-9]{20,})")),
    ("GitHubのトークン", re.compile(r"(?a)\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})")),
    ("AWSの鍵", re.compile(r"(?a)\bAKIA[0-9A-Z]{16}\b")),
    ("Googleの鍵", re.compile(r"(?a)\b(?:AIza[0-9A-Za-z_-]{35}\b|GOCSPX-[\w-]{20,})")),
    ("AnthropicかOpenAIの鍵", re.compile(r"(?a)\bsk-(?:(?:ant|proj|svcacct|admin|or-v1)-[A-Za-z0-9_-]{16,}|[A-Za-z0-9]{40,})")),
    ("SlackかDiscordの鍵", re.compile(r"(?a)\bxox[abprs]-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/T\w+/B\w+/\w+|discord(?:app)?\.com/api/webhooks/\d+/[\w-]{20,}")),
    ("Supabaseかメール送信サービスの鍵", re.compile(r"(?a)\b(?:sb_secret_[A-Za-z0-9_-]{10,}|sbp_[a-f0-9]{30,}|re_[A-Za-z0-9]{8,}_[A-Za-z0-9]{8,}|SG\.[\w-]{16,}\.[\w-]{16,})")),
    ("npm、GitLab、Hugging Faceの鍵", re.compile(r"(?a)\b(?:npm_[A-Za-z0-9]{36}\b|glpat-[\w-]{20,}|hf_[A-Za-z0-9]{30,})")),
    ("パスワード入りの接続先", re.compile(r"(?a)\b[a-z][a-z0-9+]*://[^\s:/@]+:[^\s:/@$<{]{4,}@(?!localhost\b|127\.0\.0\.1\b)[^\s/]+")),
]
_JWT = re.compile(r"(?a)\beyJ[\w-]{10,2000}\.(eyJ[\w-]{10,4000})\.[\w-]{20,}")
_VALUE = r"[A-Za-z0-9+/=_.!@#%^&*-]"
# 形では決められず、名前から推測するもの。仮の値や、変数の名前のこともある
_GUESS = [
    re.compile(rf"(?ai)(?:\benv\b|environ|getenv)[^\n;]{{0,20}}?(?:api[_-]?key|secret|password|passwd|token)[\w\]'\")]*\s*(?:\?\?|\|\||\bor\b|,)\s*[\"']({_VALUE}{{8,}})[\"']"),
    re.compile(rf"(?im)(?:(?:api|access|stripe|hash|auth|private|signing|encryption)[_-]?key|secret|password|passwd|token|パスワード)[\w-]{{0,40}}[\"']?[ \t]*[:=：][ \t]*(?:[\"']({_VALUE}{{12,}})[\"']|({_VALUE}{{12,}})(?=[ \t,;]*(?:(?:#|//).*)?$))"),
    re.compile(rf"(?i)Authorization[\"']?\s*:\s*[\"']?(?:Bearer|Basic) ({_VALUE}{{12,}})"),
    re.compile(r"(?a)\b[a-z][a-z0-9+]*://[^\s:/@]+:([^\s:/@$<{]{4,})@(?:localhost|127\.0\.0\.1)\b"),
]
GUESSED = "鍵かパスワードらしい値"


def _luhn(number: str) -> bool:
    """カード番号の検査の計算。予約番号や会員番号を、カード番号と取り違えないため。"""
    d = [int(c) for c in number if c.isdigit()][::-1]
    return sum(x if i % 2 == 0 else sum(divmod(x * 2, 10)) for i, x in enumerate(d)) % 10 == 0


_NUM = r"\d[\d,]*(?:\.\d+)?"
_AMOUNT = re.compile(rf"(?:{_NUM}\s*[億万千]\s*)+(?:{_NUM})?|{_NUM}")
_UNIT = {"億": 10**8, "万": 10**4, "千": 10**3, "": 1}


def numbers(text: str, unit: str = "") -> set[str]:
    """文の中の数。980円の中の80のような、数の一部だけの一致を、同じ数と見ないため。「1万2000円」は12000と読む。unit を渡すと、その単位が続く数だけを出す。"""
    out = set()
    for m in _AMOUNT.finditer(t := unicodedata.normalize("NFKC", text)):
        if t[m.end():].lstrip().startswith(unit):
            v = sum(Decimal(n.replace(",", "").rstrip(".")) * _UNIT[u] for n, u in re.findall(rf"({_NUM})\s*([億万千]?)", m.group(0)))
            out.add(f"{v.normalize():f}")
    return out


def plain(text: str) -> str:
    """「\\n」「\\t」「\\"」「\\u5c71」のような書き方を、元の文字に戻した文。JSONやプログラムの中の文では、鍵の直前が改行の印の「n」になり、鍵の始まりと見なされないため、戻した文も調べる。"""
    return re.sub(r"\\(u[0-9a-fA-F]{4}|.)", lambda m: chr(int(m.group(1)[1:], 16)) if len(m.group(1)) == 5 else {"n": "\n", "r": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


def added_lines(diff: str) -> str:
    """git show と git diff の出力から、足した行だけを取り出す。

    ファイルの見出しは「diff --」の行から最初の「@@」の行まで。「+++」で始まる行を全て見出しと見ると、中身が「++」で始まる行を読み飛ばす。
    改行だけで分ける。行の中の復帰の文字や改ページでも分けると、その後ろが「+」で始まらず、調べられない。gitの出力は、バイトで受け取ってから文字に直したものを渡す。
    """
    out, head = [], True
    for x in diff.split("\n"):
        if x.startswith("diff --"):
            head = True
        elif x.startswith("@@"):
            head = False
        elif not head and x.startswith("+"):
            out.append(x[1:])
    return "\n".join(out)


def texts(v) -> list[str]:
    """入れ子の中の文を、1つずつ取り出す。JSONの文字列にしてから探すと、改行や引用符の印が付いて鍵を見逃すため。"""
    if isinstance(v, str):
        return [v]
    return [t for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else []) for t in texts(x)] + (list(v) if isinstance(v, dict) else [])


def _even(text: str) -> str:
    """全角を半角にし、数字の間の長音と横棒を「-」にそろえる。日本語の入力では、電話番号の横棒が長音になりやすいため。"""
    return re.sub(r"(?<=\d)[ー−‐‑‒–—―](?=\d)", "-", unicodedata.normalize("NFKC", text))


def _is_person(name: str, value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if name == "カード番号":
        return _luhn(value)
    return name != "電話番号" or value.startswith("+") or len(digits) in (10, 11)


def find_personal(text: str) -> list[tuple[str, str]]:
    text = _even(text)
    return [(name, m.group(0)) for name, rx in _PII for m in rx.finditer(text) if _is_person(name, m.group(0))]


def _service_key(m) -> bool:
    """データベースの全てを読み書きできる鍵か。公開してよい鍵も同じ形のため、中の役割で見分ける。"""
    try:
        d = json.loads(base64.urlsafe_b64decode(m.group(1) + "=" * (-len(m.group(1)) % 4)))
    except ValueError:
        return False
    return isinstance(d, dict) and d.get("role") == "service_role" and d.get("iss") != "supabase-demo"


def _guessed(m) -> bool:
    v = next(g for g in m.groups() if g)
    if m.group(0).lower().startswith("authorization"):  # 決まった書き方の後に続く値は、数字がなくても鍵のことがある
        return re.search(r"[a-z]", v) is not None and re.search(r"[A-Z]", v) is not None
    names = re.fullmatch(r"[A-Za-z_$][\w$]*(\.[A-Za-z_$][\w$]*)+", v) and not any(len(x) >= 20 and re.search(r"\d", x) for x in v.split("."))  # config.apiKey1 のような、変数の名前のつながり
    return re.search(r"\d", v) is not None and re.search(r"[A-Za-z]", v) is not None and not names


_HIDDEN = {"名前", GUESSED, "Supabaseの鍵", *(n for n, _ in _SECRETS), *(n for n, _ in _PII), *(n for n, _ in _PII_WIDE)}


def hide(text: str) -> tuple[str, list[str]]:
    """個人情報と鍵を、種類の名前に置き換える。一度隠した文をもう一度渡しても、変わらない。"""
    text, found = re.sub(r"\[([^\[\]\n]{1,20})\]", lambda m: f"［{m.group(1)}］" if m.group(1) in _HIDDEN else m.group(0), _even(text)), []
    for name, rx, ok in [*((n, r, None) for n, r in _SECRETS), ("Supabaseの鍵", _JWT, _service_key), *((GUESSED, r, _guessed) for r in _GUESS), *((n, r, lambda m, n=n: n != "カード番号" or _luhn(m.group(0))) for n, r in [*_PII, *_PII_WIDE])]:
        def swap(m, name=name, ok=ok):
            if ok and not ok(m):
                return m.group(0)
            found.append(name)
            return f"［{name}］"
        text = rx.sub(swap, text)
    return text, sorted(set(found))


def find_secrets(text: str) -> list[str]:
    """形で決まる鍵の種類だけを返す。値を返すと、画面と記録に鍵が残るため。"""
    text = unicodedata.normalize("NFKC", text)
    return [name for name, rx in _SECRETS if rx.search(text)] + (["Supabaseの鍵"] if any(map(_service_key, _JWT.finditer(text))) else [])


def guess_secrets(text: str) -> bool:
    """名前から、鍵かパスワードらしい値があるか。仮の値のこともあるため、使う側で「確認」にするか、理由を書いて残せるようにする。"""
    text = unicodedata.normalize("NFKC", text)
    return any(_guessed(m) for rx in _GUESS for m in rx.finditer(text))


def is_sample(url: str) -> bool:
    """説明の見本のために予約された名前か。実在のページではないため、根拠にできない。"""
    return re.search(r"(^|\.)example(\.(com|net|org|jp|co\.jp))?$|\.(test|invalid|localhost)$", host(url)) is not None


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def same_page(url: str) -> str:
    """同じページを、wwwの有無や計測用の印の違いで2つと数えないための形。"""
    u = urlparse(url)
    q = urlencode(sorted((k, v) for k, v in parse_qsl(u.query) if not re.match(r"utm_|fbclid|gclid|ref$", k)))
    return f"{host(url)}{u.path.rstrip('/')}" + (f"?{q}" if q else "")


# ---- 出力 ----

def line(v) -> str:
    """1行の文にする。改行が残ると、偽の見出しや、壊れた表ができるため。"""
    return " ".join(str(v).split())


def table(head: list[str], rows: list[list]) -> str:
    def cell(v):
        v = re.sub(r"\((https?://[^)\s]*)\)", lambda m: m.group(0).replace("|", "%7C"), str(v))
        return line(v).replace("|", "｜")
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(cell, r)) + " |" for r in rows])


def yen(v: float) -> str:
    """円にする。100円に満たない額は、丸めると0円や別の額に見えるため、2桁まで出す。"""
    return f"{num(round(v, 2)) if 0 < abs(v) < 100 else f'{round(v):,}'}円"


def num(v: float) -> str:
    """数を、桁を略さずに出す。"""
    return f"{v:,.4f}".rstrip("0").rstrip(".")


def rate(v: float) -> str:
    """決めた基準の率。丸めると基準が変わって見えるため、そのまま出す。"""
    return f"{v * 100:.4g}%"


def pct(v: float) -> str:
    return f"{v * 100:.1f}%"


# ---- 本人の答えと、商品の事実 ----

ABOUT = ["進める案", "需要を確かめる計画", "需要の確認の後", "公開", "媒体と投稿の範囲", "営業の範囲", "続けるか", "お金", "権限", "問い合わせ", "問い合わせの範囲", "画面", "価格と範囲", "その他"]


GOAL = {"name": "text", "profit": "bool", "target": "num", "stop_below": "num", "source": "text"}  # profit は、月の利益の目標か。実績を、お金の集計から取る


def fingerprint(path: Path | str) -> str:
    """本人が決めた時点の中身を覚える印。決めた後に中身が変わったことを見つけるために使う。"""
    p = Path(path)
    if p.suffix != ".json" or not isinstance(d := load(p), dict):
        return hashlib.sha256(p.read_bytes()).hexdigest()[:16]
    return hashlib.sha256(json.dumps({k: v for k, v in d.items() if k != "owner_record"}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


NO, PART = "どれも選ばない", "条件付き"  # 選択肢のほかに、本人の答えとして残せるもの


def approval(d: dict) -> dict:
    """記録の review.steps を時間の順に見て、今も有効な承認かを決める。

    検品の承認は、その後に差し戻し、修正、本人の指摘、許可待ち、条件付きの答えがあると無効になる。
    CEOの承認は、検品の承認と本人の答えより後のものだけが有効。
    本人の答えは、差し戻しや修正では無効にならない。答えた後に対象の中身が変わったかは owner_state で調べる。
    """
    steps = (d.get("review") or {}).get("steps") or []

    def last(who, res, also=lambda s: True):
        return max((i for i, s in enumerate(steps) if s["who"] in who and s["res"] in res and also(s)), default=-1)

    reset = max(last({"検品", "CEO", "担当", "本人"}, {"差し戻し", "修正", "指摘", "許可待ち"}), last({"本人"}, {"答え"}, lambda s: s.get("choice") == PART and s.get("about") != "権限"))
    checked, ceo, answer = last({"検品"}, {"承認"}), last({"CEO"}, {"承認"}), last({"本人"}, {"答え"})
    verdicts = [s for s in steps if s["who"] == "CEO"]
    return {"steps": steps, "checked": checked > reset, "ceo": checked > reset and ceo > max(checked, answer), "checked_at": checked, "ceo_at": ceo, "answer_at": answer,
            "stopped": bool(verdicts) and verdicts[-1]["res"] == "中止", "open": [q for q in d.get("ask") or [] if not answer_of(d, q["about"], q["target"])]}


def ask_print(q: dict) -> str:
    """質問の中身を覚える印。答えの後に、金額や選択肢を書き換えたことを見つけるために使う。"""
    return hashlib.sha256(json.dumps(q, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def answer_of(d: dict, about: str, target: str) -> dict | None:
    """この質問への、最後の答え。答えた後に質問の中身が変わっていれば、答えはないものとして、もう一度聞く。"""
    q = next((q for q in d.get("ask") or [] if q.get("about") == about and q.get("target") == target), None)
    hits = [s for s in (d.get("review") or {}).get("steps") or [] if s["who"] == "本人" and s["res"] == "答え" and s.get("about") == about and s.get("target") == target]
    return hits[-1] if q and hits and hits[-1].get("asked") == ask_print(q) else None


def behind_main() -> bool:
    """mainに、手元にないcommitがあるか。本人の取り消し、断られた会社、事業の終了、ほかの担当が送った記録は、取り込むまで手元のファイルに出ない。

    調べる前に、mainの最新を取りに行く。取りに行くのを忘れると、取り消しの前の答えで、公開や投稿をしてしまうため。
    GitHubにつないでいない場所（origin がない）では False。つないであるのに取れないときは、止める。
    """
    if subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"], capture_output=True).returncode:
        return False
    if subprocess.run(["git", "-C", str(ROOT), "fetch", "-q", "origin"], capture_output=True).returncode:
        raise OpsError("mainの最新を取得できません。本人の取り消しが入っていないかを確かめられないため、実行しないでください。通信を確かめて、もう一度動かしてください")
    r = subprocess.run(["git", "-C", str(ROOT), "rev-list", "--count", "HEAD..origin/main"], capture_output=True, text=True)
    return r.returncode == 0 and r.stdout.strip() not in ("", "0")


HOOK_SOURCE = "skills/inspection/assets/pre-push"  # pushの前の仕掛けのひな形


def hooks_home() -> Path:
    """pushの前の仕掛けを置く場所。どのリポジトリへのpushにも効くよう、gitの全体の設定から指す。"""
    return Path.home() / ".config" / "ai-company-kit" / "githooks"


def push_guard() -> str:
    """pushの前の仕掛け（pre-push）を、この環境で効く状態にする。ないと、鍵や本人の値の入ったcommitも、mainへの直接のpushも、止まらない。

    gitがフックを探す場所（core.hooksPath）が、
    - 決まっていない：仕掛けを置き、gitの全体の設定に、その場所を入れる。
    - この仕掛けの置き場所：中身を、今のプログラムの場所に合わせて置き直す（プラグインが新しくなると、プログラムの場所が変わるため）。
    - 別の場所で、pre-push がある：そのまま使う（環境の側で入れた仕掛け）。
    - 別の場所で、pre-push がない：止まる。ほかの人が決めた置き場所を、黙って書き換えない。
    """
    now = subprocess.run(["git", "-C", str(ROOT), "config", "--get", "core.hooksPath"], capture_output=True, text=True).stdout.strip()
    home = hooks_home()
    if now and (ROOT / now).resolve() != home.resolve():  # 相対の場所は、リポジトリの一番上から数える
        if (ROOT / now / "pre-push").is_file():
            return "pushの前の仕掛けは、環境の側で入っています"
        raise OpsError(f"pushの前の仕掛け（pre-push）が、この環境に入っていません。gitがフックを探す場所は {now} に決まっていますが、そこに pre-push がありません。"
                       "鍵や本人の値の入ったcommitと、mainへの直接のpushが、止まらない状態です。作業を始めずに、CEOへ報告してください")
    text = read(CODE / HOOK_SOURCE).replace("@INSPECTION@", str((CODE / "skills/inspection/scripts/inspection.py").resolve()))
    hook = home / "pre-push"
    if not hook.is_file() or hook.read_text(encoding="utf-8") != text:
        save(hook, text)
        hook.chmod(0o755)
    if not now:
        r = subprocess.run(["git", "config", "--global", "core.hooksPath", str(home)], capture_output=True, text=True)
        if r.returncode:
            raise OpsError(f"pushの前の仕掛けを、gitの設定に入れられませんでした：{r.stderr.strip()[:200]}。作業を始めずに、CEOへ報告してください")
    return "pushの前の仕掛けは、入っています"


BEHIND = "mainに、手元にない変更があります。本人の取り消し、今後の連絡を断った会社、事業の終了、ほかの担当が送った記録が入っているかもしれません。`git merge origin/main` で取り込んでから、もう一度調べてください"


def owner_state(rid: str, about: str, target: str) -> tuple[str, str]:
    """本人の答えの状態。（決まった・断られた・待っている・ない・変わった）と、説明の文を返す。

    target がファイルなら、答えた時点から中身が変わっていないことも調べる。
    """
    f = ROOT / "records" / f"{rid}.json"
    if not re.fullmatch(r"[a-z0-9-]+", rid or "") or not f.is_file():
        return "ない", f"記録がありません：records/{rid or '（空）'}.json。owner_record には、この質問を本人に聞く作業の記録のidを書いてください"
    d = load(f)
    if d.get("sample") or (d.get("review") or {}).get("byOwner"):
        return "ない", f"記録「{rid}」は、見本か、本人と直接進めた作業の記録です。質問と答えのある記録を使ってください"
    hit = answer_of(d, about, target)
    if hit and not hit.get("go"):
        return "断られた", f"本人は、進めないと答えています（「{line(hit['t'])[:40]}」）。実行しないでください"
    if hit and (ROOT / target).is_file():
        at = d["review"]["steps"].index(hit)
        marks = [s["prints"][target] for s in d["review"]["steps"][at:] if target in (s.get("prints") or {})] if hit.get("choice") == PART else []
        if (marks[-1] if marks else hit.get("print")) != fingerprint(ROOT / target):
            return "変わった", f"本人が答えた後に {target} の中身が変わっています。答えの条件に合わせて直したなら、検品を受け直してください。ほかの変更なら、変えた点を新しい記録で本人に聞いてください"
    if hit and hit.get("choice") != PART and (moved := sorted(f for f, mark in (hit.get("shown") or {}).items() if not (ROOT / f).is_file() or fingerprint(ROOT / f) != mark)):
        return "変わった", f"本人が答えた後に、質問と一緒に見せた画像か資料が変わっています：{'、'.join(moved)}。本人は前のものを見て答えています。元に戻すか、変えた点を本人に聞き直してください"
    ok = approval(d)
    if ok["stopped"]:
        return "断られた", "この作業は、CEOが中止しています。実行しないでください"
    if hit and ok["ceo"] and d.get("status") in ("決定", "答え待ち"):  # 質問ごとに決まる。同じ記録に答えのない別の質問が残っていても、答えのあった質問は進められる
        return "決まった", "本人の答えの記録があります"
    if hit:
        return "待っている", "本人の答えは受けました。その後のCEOの承認と、ステータスを「決定」（答えのない質問が残っていれば「答え待ち」）にすることを待っています"
    if any(q.get("about") == about and q.get("target") == target for q in d.get("ask") or []):
        return "待っている", "本人の答えと、その後のCEOの承認を待っています。そろうまで実行しないでください"
    return "ない", f"記録「{rid}」に、「{target}」の「{about}」についての質問がありません。先に、記録の ask に質問を書いてください"


def decided_on(rid: str, about: str, target: str) -> str:
    """本人が、この質問に答えた日。答えがなければ空。"""
    f = ROOT / "records" / f"{rid}.json"
    hit = answer_of(load(f), about, target) if re.fullmatch(r"[a-z0-9-]+", rid or "") and f.is_file() else None
    return (hit or {}).get("date", "")


def owner_decided(rid: str, about: str, target: str, pb: Problems, where: str, *, waiting_ok: bool = False) -> bool:
    """本人が、この対象を進めると答えたことが記録にあるか。検品とCEOの承認だけでは足りない。

    waiting_ok は、書き方だけを調べる検品で使う。実行してよいかを決める場面では使わない。
    """
    if not waiting_ok and behind_main():
        pb.error(where, BEHIND)
        return False
    state, why = owner_state(rid, about, target)
    if state in ("待っている", "断られた") and waiting_ok:
        pb.note(where, why)
    elif state != "決まった":
        pb.error(where, why)
    return state == "決まった"


# 本人の氏名、住所、電話番号は、リポジトリに書かずに環境変数で受け取る。文の中には {{氏名}} のように書く
OWNER_INFO = {"氏名": "OWNER_NAME", "住所": "OWNER_ADDRESS", "電話番号": "OWNER_PHONE", "メールアドレス": "OWNER_EMAIL"}


def find_owner(text: str) -> list[str]:
    """環境変数にある本人の氏名、住所、電話番号、メールアドレスのうち、文の中に値が出ているもの。値は返さない。"""
    flat = lambda t: re.sub(r"\s+", "", unicodedata.normalize("NFKC", t)).casefold()  # noqa: E731　空白、全角と半角、大文字と小文字の違いで見逃さない
    return [label for label, k in OWNER_INFO.items() if len(v := flat(os.environ.get(k) or "")) > 1 and v in flat(text)]


def fill_owner(text: str, how=str) -> str:
    """{{氏名}} などを、環境変数の値に置き換える。how は、値の直し方（HTMLに入れるなら html.escape）。値がなければ、設定の仕方を示して止まる。"""
    def swap(m):
        key = OWNER_INFO.get(m.group(1))
        if not key:
            raise OpsError(f"{m.group(0)} は使えません。使えるのは {'、'.join('{{' + k + '}}' for k in OWNER_INFO)} です")
        if not os.environ.get(key):
            raise OpsError(f"環境変数 {key} がありません。本人に、クラウド環境の Environment variables へ {key} と値を入れてもらってください（値をチャットや記録に書かない）")
        return how(os.environ[key])
    return re.sub(r"\{\{([^{}]+)\}\}", swap, text)


# ---- 1文ずつの判断 ----
# 言葉の一致だけで合否を決めると、言い換えを見逃し、正しい文を止める。
# スクリプトが全ての文を書き出し、担当が1文ずつ種類を選ぶ。スクリプトは、抜けと、根拠の形と、見落としの手がかりだけを調べる。

SENTENCE = {"s": "text", "kind": "any", "basis": "any"}
FACT_KINDS = ["商品の事実", "資料", "自分で確かめた", "事実を伝える文ではない"]
_HINT = re.compile(r"\d|[一二三四五六七八九十]+(?:人|割|倍|分の|時間|円)|無料|半分|平均|大半|多くの|ほとんど|みんな|人気|選ばれ|好評|喜び|声が|届いて|実績|一番|最も|だけで済|短く|減[っりる]|増え|速く|楽に|使えます|作れます|できます|できるように|付[いき]")


def sentences(text: str) -> list[str]:
    """文に分ける。見出しと箇条書きも1文と数える。アドレスだけの行は除く。"""
    out = []
    for part in re.split(r"(?<=[。!?！？])|\n", re.sub(r"(?i)https?://[!-~]+", " ", text)):  # アドレスの中の「?」で文を切らないよう、先に除く
        s = line(re.sub(r"^(?:[#>|\-・ 　]+|\d+[.．] )", "", part.strip()))
        if re.search(r"[^\W\d_]|\d|[★☆⭐◎]", s):  # 星だけの行も、評価として読まれる
            out.append(s)
    return out


def split_into(text: str, old: list) -> list[dict]:
    """文の一覧を作り直す。変わっていない文は、前に選んだ種類と根拠を残す。"""
    keep = {x["s"]: x for x in old or [] if isinstance(x, dict) and "s" in x}
    return [{"s": s, "kind": keep.get(s, {}).get("kind", ""), "basis": keep.get(s, {}).get("basis", "")} for s in dict.fromkeys(sentences(text))]


def match_sentences(where: str, text: str, given: list, kinds: list[str], pb: Problems) -> list[dict]:
    """今の文と、種類を選んだ一覧が、1文ずつ合うかを調べる。合ったものを返す。"""
    now, have = list(dict.fromkeys(sentences(text))), {x.get("s"): x for x in given or [] if isinstance(x, dict)}
    if set(now) != set(have):
        pb.error(where, f"文の一覧（sentences）が、今の文と合いません（足りない{len(set(now) - set(have))}文、余り{len(set(have) - set(now))}文）。split を動かして作り直してください")
        return []
    bad = [s for s in now if have[s].get("kind") not in kinds]
    for s in bad[:5]:
        pb.error(where, f"種類（kind）を {'・'.join(kinds)} から選んでください：「{s[:50]}」")
    if len(bad) > 5:
        pb.error(where, f"種類を選んでいない文が、ほかに{len(bad) - 5}文あります")
    return [] if bad else [have[s] for s in now]


def check_facts(where: str, text: str, given: list, prod: dict, pb: Problems) -> None:
    """事実として読まれる文に、根拠があるかを調べる。検品が読む一覧も出す。"""
    facts, plainly = [*prod["names"], prod["what"], prod["for_whom"], prod["price"], prod["tax"], *prod["can"], *prod["cannot"]], []
    for x in match_sentences(where, text, given, FACT_KINDS, pb):
        s, kind, basis = x["s"], x["kind"], str(x.get("basis") or "").strip()
        plain = unicodedata.normalize("NFKC", re.sub(r"https?://\S+", "", s))
        if kind == "商品の事実":
            if normalize(basis) not in {normalize(v) for v in facts}:
                pb.error(where, f"basis に、商品の事実（product.json）の文をそのまま写してください：「{s[:50]}」")
            elif lack := sorted(numbers(plain) - numbers(" ".join(facts))):
                pb.error(where, f"商品の事実にない数字です：{'、'.join(lack)}（「{s[:50]}」）")
            else:
                note = "。まだ使えない機能なので、使えると読めないかを見てください" if prod["stage"] == "予定" else ""
                pb.note(where, f"商品の事実と同じ意味かを見てください：「{s[:80]}」←「{basis[:60]}」{note}")
        elif kind == "資料":
            if not re.match(r"https://", basis) or is_sample(basis):
                pb.error(where, f"basis に、開いた資料のアドレスを書いてください：「{s[:50]}」")
            else:
                pb.note(where, f"資料に書かれているかを見てください：「{s[:80]}」←{basis}")
        elif kind == "自分で確かめた":
            m = re.match(r"([a-z0-9]+(?:-[a-z0-9]+)*)(?:：|:|$)", basis)
            if not m or not (ROOT / "records" / f"{m.group(1)}.json").is_file():
                pb.error(where, f"basis に、確かめた作業の記録のidと、測り方を「id：測り方」の形で書いてください：「{s[:50]}」")
            else:
                pb.note(where, f"記録に、確かめた結果があるかを見てください：「{s[:80]}」←{basis}")
        elif claims(plain) and not basis:
            pb.error(where, f"「{claims(plain)[0]}」は、根拠のアドレスがないと書けません。商品や実績の話ではないなら、その理由を basis に書いてください：「{s[:50]}」")
        elif _HINT.search(plain) and not basis:
            pb.error(where, f"事実として読まれる可能性があります。種類を選び直すか、事実を伝える文ではない理由を basis に書いてください：「{s[:50]}」")
        else:
            plainly.append(("★" if claims(plain) else "") + f"「{s[:100]}」" + (f"（理由：{basis[:60]}）" if basis else ""))
    pb.listed(where, "事実を伝える文ではない、で合っているかを、1文ずつ見てください（★は、実績や効果を大きく見せる言葉があるもの）", plainly)
    if prod["stage"] == "予定" and any(x.get("kind") == "商品の事実" for x in given or [] if isinstance(x, dict)) and not re.search(r"準備中|作っている|作っています|開発中|開発して|予定|これから|まだ|公開前", text):
        pb.error(where, "商品はまだ使えません。準備中か開発中であることが、文のどこにも書かれていません")
    for c in prod["cannot"]:
        pb.note(where, f"できないことを、できるように書いていないかを見てください：{c}")


PRODUCT = {
    "business": "text", "stage": ("one", ["予定", "手作業で提供中", "公開中", "終了"]), "names": ("texts", 1), "what": "text", "for_whom": "text", "url?": "url",
    "price": "text", "tax": ("one", ["税込み", "税別", "無料"]), "can": ("texts", 1), "cannot": ("texts", 0), "checked": "date", "checked_how": "text",
    "next?": {"stage?": ("one", ["手作業で提供中", "公開中"]), "what?": "text", "for_whom?": "text", "price?": "text", "tax?": ("one", ["税込み", "税別", "無料"]), "can?": ("texts", 1), "cannot?": ("texts", 0), "checked_how": "text"}, "before?": "any",
}


def product(business: str) -> dict:
    """お客さんに伝えてよい、商品の事実。集客、営業、問い合わせの回答は、ここにないことを書かない。"""
    f = ROOT / "business" / slug(business, "business") / "product.json"
    if not f.is_file():
        raise OpsError(f"商品の事実のファイルがありません：{f}。release.py product で作り、実際に動かして確かめてください")
    d, pb = load(f), Problems()
    if not check(d, PRODUCT, "商品の事実", pb):
        raise OpsError("商品の事実（product.json）に不備があります：" + " / ".join(pb.errors[:3]))
    return d


def released(d: dict, checked: str) -> dict:
    """公開を待っていた事実（next）を、今の事実に移したもの。元に戻せるよう、変わる前の値を before に残す。"""
    old = {k: d[k] for k in dict.fromkeys([*d["next"], "stage", "checked"])}
    return {k: v for k, v in d.items() if k not in ("next", "before")} | d["next"] | {"stage": d["next"].get("stage", "公開中"), "checked": checked, "before": old | {"next": d["next"]}}


def releases(business: str) -> list[dict]:
    """公開の記録（released.json）のうち、今も有効な公開。元に戻した公開は除く。記録は足すだけで、行を消さない。"""
    f = ROOT / "business" / business / "released.json"
    return effective(load(f) if f.is_file() else [])


def effective(rows: list) -> list[dict]:
    """公開の記録の行のうち、今も有効な公開。元に戻したという行は、その前の公開を1つ打ち消す。"""
    out: list[dict] = []
    for x in rows:
        if not x.get("rolled_back"):
            out.append(x)
        elif out:
            out.pop()
    return out


def unreleased(d: dict) -> dict:
    """公開を元に戻したときの事実。変わる前の値を戻し、公開を待つ所（next）を、公開の前に書いてあったとおりに戻す。

    公開の後に、次の公開のために書いた next があっても、戻した公開の中身で置き換える。残すと、次に公開し直したときに、本人が決めていない中身が今の事実になる。
    """
    was = d["before"]
    return {k: v for k, v in d.items() if k not in ("before", "next")} | {k: v for k, v in was.items() if k != "next"} | ({"next": was["next"]} if "next" in was else {})


def selling(prod: dict, pb: Problems) -> None:
    if prod["stage"] == "終了":
        pb.error("商品の事実", "この事業は終了しています。新しい投稿と営業の連絡はしないでください")


def run(main, alone: bool = False) -> None:
    """alone は、記録を読んで、足して、書くスクリプトに付ける。並べて動かしても、片方の行が消えないよう、同じ置き場所では1つずつ動かす。"""
    try:
        if alone and "--help" not in sys.argv and "-h" not in sys.argv:
            run.lock = open(Path(tempfile.gettempdir()) / f"ai-company-kit-{hashlib.sha256(str(ROOT).encode()).hexdigest()[:12]}.lock", "w")  # 閉じると外れるため、終わるまで持っておく
            fcntl.flock(run.lock, fcntl.LOCK_EX)
        sys.exit(main() or 0)
    except OpsError as e:
        print(f"入力の誤り：{e}", file=sys.stderr)
    except Exception as e:  # 途中の誤りの表示と「検査で問題が見つかった」を取り違えないよう、必ず2で終える
        print(f"入力の誤り：ファイルの形か値が想定と違います（{type(e).__name__}：{line(hide(str(e))[0])[:200]}）。ひな形を出し直して、項目の名前と形を比べてください", file=sys.stderr)
    sys.exit(2)
