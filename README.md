# ai-company-kit

ゼロから新しい事業を立ち上げるために、AIがどう仕事を分け、進め、確かめるかを決めるリポジトリ。ClaudeのProjectsに追加して使う。

- **CEO**：Projectsの会話にいるClaude。仕事を分けて渡し、結果を承認するか差し戻す。
- **担当**：スレッドにいるClaude。1つの仕事を最初から最後まで行う。
- **検品**：担当が作ったものを、作った側の自己評価と会話を渡されずに確かめるClaude。

## 使う前に知っておくこと

- **日本語で書かれ、日本で事業をする人に向けて作られている。** 法律の一覧は日本の法律で、金額は円、消費税は日本の税率、日付は日本時間で扱う。日本の外の法律は調べない。
- **法律の一覧は、確かめる所を見つける手がかりで、法律の助言ではない。** 判断に迷うものは、専門家に確かめる。
- **作ったばかりで、実際の事業を最後まで通した実績は、まだない。** プログラムは自動のテストで確かめている。需要の確認で登録を受け取る部品（Cloudflare Workers と D1 を使う）は、実際の Cloudflare では、まだ動かしていない。
- **PRは受け付けない。** 不具合と要望は、Issueに書く。直すのは、このリポジトリの持ち主の側で行う。

## 要るもの

- Claude のProjectsを使えるプラン。Projectsは公開ベータで、Pro、Max、Ultra のプランに順番に提供されている。
- GitHubのアカウントと、Claude とGitHubの連携。
- 動かす場所は、Claude のクラウド環境（Linux）。Windows では動かない。手元のパソコンで検査とテストを動かすなら、Linux か macOS で、Python 3.12 以上、pytest、Node.js 22.5 以上、git が要る。

## リポジトリは2つに分けて使う

### 指示書のリポジトリ（このリポジトリをフォークしたもの。公開）

| 置き場所 | 中身 |
|---|---|
| `project/instructions.md` | Projectsの「Project instructions」に入れる文。CEOの進め方、本人への聞き方、承認の条件 |
| `project/setup.sh` | クラウド環境の「Setup script」に入れる内容。mainへの直接pushと、鍵か本人の値の入ったcommitのpushを止める |
| `CLAUDE.md` | 全担当が守ること。1つの作業の始め方から終え方まで |
| `.claude/skills/<名前>/SKILL.md` | 仕事ごとの手順と、判断の基準 |
| `.claude/skills/<名前>/scripts/` | 計算、集計、検査、ひな形の作成。Pythonの標準ライブラリだけで動く |
| `.claude/skills/<名前>/references/`、`assets/` | 必要なときだけ読む資料と、ひな形 |
| `.claude/skills/<名前>/evals/` | スキルの効き目を試す題材 |
| `.claude/agents/` | 検品と、量のある単純作業の指示書 |
| `.claude/lib/ops.py` | スクリプトの共通部品 |
| `tests/` | スクリプトの自動テスト |
| `template/` | 記録のリポジトリを新しく作るときに、最初に置くファイル |
| `.github/workflows/check.yml` | PRのたびに、GitHubの側で動く検査（鍵と名義、指示書、全てのテスト） |
| `.noreply-only` | 公開するリポジトリの印。あると、pushの前の検査が、commitの名義がGitHubの隠す用のアドレスかを調べる。フォークも公開されるので、消さない |

### 記録のリポジトリ（自分で作る。非公開）

| 置き場所 | 中身 |
|---|---|
| `.operation-data` | 記録のリポジトリの印。プログラムが、記録を書く場所を探すのに使う |
| `records/` | 作業の記録。1つの作業が1ファイル。説明資料のページは、ここから作る |
| `business/` | 調査、商品の案、事業ごとの需要の確認・法律・集客・営業・お金の記録。営業で断られた会社の一覧（`refused.json`）は、全ての事業で共通に使う |
| `dist/` | 説明資料のページと、営業や案内の宛先など、その場で使うもの。GitHubには入れない |
| `knowledge/automation.json` | 操作ごとの自動化の方法と、確かめた日 |

商品のコードと設計書は、事業ごとの別のリポジトリに置く。

## 最初の設定

上から順に行う。

1. **このリポジトリを、自分のアカウントにフォークする。** GitHubでこのリポジトリのページを開き、右上の「Fork」を押し、「Create fork」を押す。元のリポジトリを、そのままProjectに加えない。AIは、指示書を直すときに、加えられたリポジトリへブランチを送り、PRを作る。元のリポジトリには書き込めないため、作業がそこで止まる。
2. **フォークで、GitHubの側の検査を動くようにする。** フォークの「Actions」のタブを開き、「I understand my workflows, go ahead and enable them」を押す。
3. **フォークの main を守る。** フォークの「Settings」、「Rules」、「Rulesets」の順に開き、「New ruleset」から「New branch ruleset」を選ぶ。Ruleset name に `main` と入れ、Enforcement status を「Active」にする。Target branches の「Add target」から「Include default branch」を選ぶ。「Restrict deletions」「Block force pushes」「Require a pull request before merging」「Require status checks to pass」をオンにし、status checks に `check` を加えて、「Create」を押す。Setup script が止めるのは、クラウド環境からのpushだけのため、GitHubの側でも守る。
4. **記録のリポジトリを作る。** GitHubで、非公開のリポジトリを1つ作り、`template/` の中身を、そのまま一番上に置く。無料のプランでは、非公開のリポジトリに 3 の設定は使えない。記録のリポジトリの main は、Setup script が守る。
5. **Projectを作り、2つのリポジトリを加える。** https://claude.ai/code でProjectを作る。「Project settings」の「Environment」にある「Repositories in every thread」に、フォークと、記録のリポジトリを加える。記録のリポジトリを加え忘れると、プログラムは記録を書かずに止まり、加えるように表示する。
6. **Project instructions を入れる。** 「Project settings」の「General」にある「Project instructions」に、`project/instructions.md` の全文を入れる。
7. **モデルを選ぶ。** 同じ「General」で、Coordinator（会話）と Threads（スレッド）のモデルを選ぶ。指示書は、考える仕事を全て Opus で行う前提で書かれている。
8. **Setup script を入れる。** Projectでスレッドを1つ立て、次の文を送る。出てきたカードの中身が `project/setup.sh` と同じことを見て、許可する。

   ```text
   指示書のリポジトリの project/setup.sh の全文を、このクラウド環境の Setup script に入れる変更案を出してください。ほかの設定は変えないでください。
   ```

   カードが出ないときは、スレッドの題名の横の「⋯」から「Edit environment」を押し、「Setup script」に `project/setup.sh` の全文を貼って、「Save changes」を押す。入れないと、作業の記録を作る命令が止まる。
9. **会話に、最初の文を送る。** Projectの会話に、次の文を送る。`＿＿` には、調べてほしい分野を書く。決めていなければ「決めていない」と書く。

   ```text
   ゼロから新しい事業を立ち上げます。調べてほしい分野は、＿＿です。最初の調査を始める前に、私に聞くことを聞いてください。
   ```

   CEOは、検索の許可と、月の利益の目標を聞いてから、最初の調査をスレッドに渡す。説明資料のページは、最初の作業の中で担当が作り、アドレスを記録のリポジトリの `records/page.json` に書く。

## 自分用に変える所

次は、このリポジトリを作った人の使い方に合わせた、初めの値。変えてよい。

| 決まり | 書いてある所 |
|---|---|
| 思考も文も、日本語の丁寧語だけにする | `project/instructions.md` の「全員」と、`CLAUDE.md` の「判断の基準」 |
| 本人は、スマートフォンで、届いた文だけを読む | `project/instructions.md` の「本人に送る文」 |
| 同時に進めるスレッドは2つまで。スレッドのモデルはOpus | `project/instructions.md` の「仕事の分け方」 |
| 本人への質問の選択肢は6つまで | `.claude/skills/work-record/scripts/record.py` の、選択肢の数を調べる行 |
| 指示書に書かない言葉と、言い換え | `.claude/skills/rule-fix/references/avoid.json` |
| 画面を決めるときに参考にするサイト | `.claude/skills/product-design/references/screens.md` の「参考にするサイト」 |

`project/instructions.md` を変えたら、Project instructions に入れ直す。

## このリポジトリに入っていないスキル

手順書は、次のスキルの名前を挙げる。環境に入っていれば使い、入っていなければ、手順書に書かれたことを担当が自分で行う。

| スキル | 手に入れる方法 |
|---|---|
| `mkt-` で始まるスキル（集客、営業、改善で使う） | 公開されている。入れ方は https://github.com/k-nakajima-noa/marketing-engineering の README にある |
| `frontend-design` | Claude に元々ある |
| `mobile-01-setup` から `mobile-06-release`、`review-typescript`、`review-python`、`review-go`、`review-security`、`review-performance`、`review-refactoring`、`logging-design`、`lp-structure`、`aiseo-writing`、`llmo-audit`、`business-review` | 公開されていない。同じ名前のスキルを自分で用意すれば、使われる |

## 検査とテストの動かし方

フォークの一番上で動かす。指示書の検査は、記録の場所として `template/` を指定する。

```text
AI_COMPANY_KIT_ROOT="$PWD/template" python3 .claude/skills/rule-fix/scripts/rules.py lint
python3 -m pytest -q tests
```

テストは、1つずつ動かすと約8分、GitHubの側の検査では約3分かかる。
