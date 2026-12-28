import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SKILLS = REPO / "skills"
TEMPLATE = REPO / "template"  # 記録のリポジトリに最初に置くファイル。テストは、記録の見本と自動化の一覧を、ここから読む
os.environ.setdefault("AI_COMPANY_KIT_ROOT", str(TEMPLATE))  # 記録の場所が決まっていない環境では、ひな形を使う。決まっていないと、部品は読み込みの時点で止まる
sys.path.insert(0, str(REPO / "lib"))
import ops  # noqa: E402

TODAY = "2026-12-25"
HOOKS = Path(__file__).resolve().parent / "hooks"  # pushの前の検査の代わり。何も調べない
GUARD = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": str(HOOKS)}


def load(path: str):
    """スクリプトを、部品として読み込む。"""
    spec = importlib.util.spec_from_file_location(Path(path).stem, SKILLS / path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Box:
    """使い捨ての置き場所でスクリプトを動かす。リポジトリの中身には触れない。"""

    def __init__(self, root: Path):
        self.root = root
        self.env: dict | None = None  # スクリプトに渡す環境変数を、テストごとに変えるとき

    def run(self, script: str, *args, code: int | None = 0, today: str = TODAY) -> str:
        env = os.environ | GUARD | {"AI_COMPANY_KIT_ROOT": str(self.root), "AI_COMPANY_KIT_TODAY": today} | (self.env or {})
        r = subprocess.run([sys.executable, str(SKILLS / script), *map(str, args)], capture_output=True, text=True, env=env, cwd=self.root)
        out = r.stdout + r.stderr
        assert "Traceback" not in out, out
        if code is not None:
            assert r.returncode == code, f"終了コード {r.returncode}\n{out}"
        return out

    def put(self, path: str, data) -> Path:
        f = self.root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(data if isinstance(data, str) else json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return f

    def get(self, path: str):
        return json.loads((self.root / path).read_text(encoding="utf-8"))

    def decide(self, rid: str, about: str, target: str, answered: bool = True, go: bool = True) -> None:
        """本人に質問した記録を作る。answered なら、本人の答えとCEOの承認まで済ませる。"""
        f, q = self.root / target, {"about": about, "target": target, "decide": f"{about}を決める"}
        steps = [{"who": "検品", "res": "承認", "t": "t"}, {"who": "CEO", "res": "承認", "t": "t"}]
        if answered:
            steps += [{"who": "本人", "res": "答え", "t": "いいよ", "about": about, "target": target, "choice": "進める" if go else "やめる", "go": go, "asked": ops.ask_print(q), **({"print": ops.fingerprint(f)} if f.is_file() else {})}, {"who": "CEO", "res": "承認", "t": "t"}]
        self.put(f"records/{rid}.json", {"id": rid, "status": "決定" if answered else "答え待ち", "ask": [q], "review": {"steps": steps}})

    def product(self, business: str = "b", **kw) -> None:
        self.put(f"business/{business}/product.json", {"business": business, "stage": "公開中", "names": ["Kakei", "カケイ"], "what": "領収書の写真から一覧を作る", "for_whom": "個人で働く人", "url": "https://kakei.jp/", "price": "月980円", "tax": "税込み",
                                                       "can": ["写真から日付と金額を読み取る", "5人まで使える"], "cannot": ["確定申告の書類は作らない"], "checked": "2026-12-20", "checked_how": "試験用の環境で動かした", **kw})


@pytest.fixture(autouse=True)
def test_identity_for_commits(monkeypatch):
    """スクリプトが自分で作るcommitの名義を、テスト用の実在しないものにする。gitの名義が決まっていない環境でも、同じ結果にする。"""
    for who in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{who}_NAME", "t"), monkeypatch.setenv(f"GIT_{who}_EMAIL", "t@t.invalid")


@pytest.fixture(autouse=True)
def no_owner_values(monkeypatch):
    """本人の値が環境変数に入った環境でも、同じ結果にする。"""
    for k in ops.OWNER_INFO.values():
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path)


def split(text: str, **kinds) -> list[dict]:
    """文の種類の一覧を作る。kinds は {文の一部: (種類, 根拠)}。書かない文は、事実を伝える文ではないとする。"""
    out = []
    for s in dict.fromkeys(ops.sentences(text)):
        k, b = next((v for part, v in kinds.items() if part in s), ("事実を伝える文ではない", "呼びかけ"))
        out.append({"s": s, "kind": k, "basis": b})
    return out


def git(cwd, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def gitbox(tmp_path):
    """GitHubの代わりの置き場所（me/ops）につないだリポジトリ。"""
    bare = tmp_path / "me" / "ops.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    root = tmp_path / "ops"
    subprocess.run(["git", "clone", "-q", str(bare), str(root)], check=True, capture_output=True)
    git(root, "checkout", "-q", "-b", "main")
    b = Box(root)
    b.put("README.md", "r\n")
    b.put("records/.gitkeep", "")
    git(root, "add", "-A"), git(root, "commit", "-q", "-m", "a"), git(root, "push", "-q", "-u", "origin", "main")
    git(root, "checkout", "-q", "-b", "claude/a-b")
    return b


def commit(b: Box, message: str = "x") -> str:
    git(b.root, "add", "-A")
    git(b.root, "commit", "-q", "--allow-empty", "-m", message)
    return git(b.root, "rev-parse", "HEAD")


@pytest.fixture(autouse=True, scope="session")
def _global_git_config_is_untouched():
    """テストが、動かしている人のgitの全体の設定（フックの置き場所）を書き換えていないことを、最後に確かめる。"""
    read = lambda: subprocess.run(["git", "config", "--global", "--get", "core.hooksPath"], capture_output=True, text=True).stdout  # noqa: E731
    before = read()
    yield
    assert read() == before, "テストが、gitの全体の設定の core.hooksPath を書き換えました"
