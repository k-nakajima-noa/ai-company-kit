# ai-company-kit

ゼロから新しい事業を立ち上げるために、AIがどう仕事を分け、進め、確かめるかを決めるリポジトリ。ClaudeのProjectsに追加して使う。

- **CEO**：Projectsの会話にいるClaude。仕事を分けて渡し、結果を承認するか差し戻す。
- **担当**：スレッドにいるClaude。1つの仕事を最初から最後まで行う。
- **検品**：担当が作ったものを、作った側の自己評価と会話を渡されずに確かめるClaude。

リポジトリは2つに分けて使う。

## 指示書のリポジトリ（このリポジトリ。公開）

| 置き場所 | 中身 |
|---|---|
| `project/instructions.md` | Projectsの「Project instructions」に貼る文。CEOの進め方、本人への聞き方、承認の条件 |
| `project/setup.sh` | クラウド環境の「Setup script」に入れる内容。mainへの直接pushと、鍵か本人の値の入ったcommitのpushを止める |
| `CLAUDE.md` | 全担当が守ること。1つの作業の始め方から終え方まで |
| `.claude/skills/<名前>/SKILL.md` | 仕事ごとの手順と、判断の基準 |
| `.claude/skills/<名前>/scripts/` | 計算、集計、検査、ひな形の作成。Pythonの標準ライブラリだけで動く |
| `.claude/skills/<名前>/references/`、`assets/` | 必要なときだけ読む資料と、ひな形 |
| `.claude/skills/<名前>/evals/` | スキルの効き目を試す題材 |
| `.claude/agents/` | 検品と、量のある単純作業の指示書 |
| `.claude/lib/ops.py` | スクリプトの共通部品 |
| `tests/` | スクリプトの自動テスト。`python3 -m pytest -q tests` で動かす |
| `template/` | 記録のリポジトリを新しく作るときに、最初に置くファイル |
| `.github/workflows/check.yml` | PRのたびに、GitHubの側で動く検査（鍵と名義、指示書、全てのテスト） |
| `.noreply-only` | 公開するリポジトリの印。あると、pushの前の検査が、commitの名義がGitHubの隠す用のアドレスかを調べる |

## 記録のリポジトリ（非公開）

| 置き場所 | 中身 |
|---|---|
| `.operation-data` | 記録のリポジトリの印。プログラムが、記録を書く場所を探すのに使う |
| `records/` | 作業の記録。1つの作業が1ファイル。説明資料のページは、ここから作る |
| `business/` | 調査、商品の案、事業ごとの需要の確認・法律・集客・営業・お金の記録。営業で断られた会社の一覧（`refused.json`）は、全ての事業で共通に使う |
| `dist/` | 説明資料のページと、営業や案内の宛先など、その場で使うもの。GitHubには入れない |
| `knowledge/automation.json` | 操作ごとの自動化の方法と、確かめた日 |

商品のコードと設計書は、事業ごとの別のリポジトリに置く。

## 最初の設定

1. 非公開のリポジトリを1つ作り、`template/` の中身を、そのまま一番上に置く。これが記録のリポジトリになる。
2. ClaudeのProjectsでProjectを作り、指示書のリポジトリと記録のリポジトリの両方を加える。
3. Projectの「Project instructions」に、`project/instructions.md` の中身を入れる。
4. Projectが使うクラウド環境の「Setup script」に、`project/setup.sh` の中身を入れる。入れないと、作業の記録を作る命令が止まる。
5. 説明資料のページを使うときは、ページを作り、記録のリポジトリの `records/page.json` の `url` に、そのアドレスを書く。

指示書と記録を1つのリポジトリに置いても動く。そのときは、`template/` の中身を、指示書のリポジトリの一番上に置く。記録が公開されないよう、リポジトリは非公開にする。
