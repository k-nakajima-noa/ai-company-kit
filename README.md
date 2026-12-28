# ai-company-kit

ゼロから新しい事業を立ち上げるために、AIがどう仕事を分け、進め、確かめるかを決めた、Claude のプラグイン。ClaudeのProjectsで使う。

- **CEO**：Projectsの会話にいるClaude。仕事を分けて渡し、結果を承認するか差し戻す。
- **担当**：スレッドにいるClaude。1つの仕事を最初から最後まで行う。
- **検品**：担当が作ったものを、作った側の自己評価と会話を渡されずに確かめるClaude。

## 使う前に知っておくこと

- **日本語で書かれ、日本で事業をする人に向けて作られている。** 法律の一覧は日本の法律で、金額は円、消費税は日本の税率、日付は日本時間で扱う。日本の外の法律は調べない。
- **法律の一覧は、確かめる所を見つける手がかりで、法律の助言ではない。** 判断に迷うものは、専門家に確かめる。
- **作ったばかりで、実際の事業を最後まで通した実績は、まだない。** プログラムは自動のテストで確かめている。需要の確認で登録を受け取る部品（Cloudflare Workers と D1 を使う）は、実際の Cloudflare では、まだ動かしていない。プラグインとして入れた状態で、実際のProjectsのスレッドを最後まで動かした確認も、まだない。
- **動かした環境のgitの全体の設定を、1つ変える。** 作業の記録を始める命令は、フックの置き場所（`core.hooksPath`）が決まっていない環境では、`~/.config/ai-company-kit/githooks/` に仕掛け（pre-push）を置き、gitの全体の設定にその場所を入れる。この仕掛けは、その環境にある全てのリポジトリで、main と master への直接のpushと、鍵か本人の値の入ったcommitのpushを止める。Claude のクラウド環境では、その環境の中だけで効く。自分のパソコンで動かすと、自分のほかのリポジトリのpushにも効く。やめるときは `git config --global --unset core.hooksPath` を動かす。フックの置き場所がすでに決まっている環境では、設定を変えない。
- **PRは受け付けない。** 不具合と要望は、Issueに書く。直すのは、このリポジトリの持ち主の側で行う。

## 要るもの

- Claude のProjectsを使えるプラン。Projectsは公開ベータで、Pro、Max、Ultra のプランに順番に提供されている。
- GitHubのアカウントと、Claude とGitHubの連携。
- 動かす場所は、Claude のクラウド環境（Linux）。Python 3.12 以上と git が要る。

## 入るもの

| 置き場所 | 中身 |
|---|---|
| `skills/ceo/` | CEOの進め方。本人への聞き方、仕事の渡し方、承認の条件 |
| `skills/work-record/` | 全ての担当と検品が守る決まりと、1つの作業の始め方から終え方まで。作業の記録、PR、説明資料のページ |
| `skills/<名前>/SKILL.md` | 仕事ごとの手順と、判断の基準（調査、案出し、需要の確認、法律、設計、開発、公開、集客、営業、問い合わせ、お金、改善、自動化、検品、決まりの修正、量のある単純作業） |
| `skills/<名前>/scripts/` | 計算、集計、検査、ひな形の作成。Pythonの標準ライブラリだけで動く |
| `skills/<名前>/references/`、`assets/` | 必要なときだけ読む資料と、ひな形 |
| `agents/` | 検品と、量のある単純作業のエージェント |
| `lib/ops.py` | スクリプトの共通部品 |
| `template/` | 記録のリポジトリに、最初に置くファイル |

プラグインの中のファイルは、使う人の側では書き換えられない。作業の記録と事業の中身は、使う人が自分で作る非公開のリポジトリ（記録のリポジトリ）に置く。

| 記録のリポジトリの置き場所 | 中身 |
|---|---|
| `.operation-data` | 記録のリポジトリの印。プログラムが、記録を書く場所を探すのに使う |
| `CLAUDE.md` | このリポジトリだけの決まり。本人の指摘から足していく |
| `records/` | 作業の記録。1つの作業が1ファイル。説明資料のページは、ここから作る |
| `business/` | 調査、商品の案、事業ごとの需要の確認・法律・集客・営業・お金の記録。営業で断られた会社の一覧（`refused.json`）は、全ての事業で共通に使う |
| `knowledge/` | 操作ごとの自動化の方法（`automation.json`）と、確かめ直した媒体の上限や法律の一覧 |
| `dist/` | 説明資料のページと、営業や案内の宛先など、その場で使うもの。GitHubには入れない |

商品のコードと設計書は、事業ごとの別のリポジトリに置く。

## 最初の設定

上から順に行う。画面の名前は、Claude の側で変わることがある。

1. **プラグインを入れる。** https://claude.ai/plugins を開き、「Add」から「Add marketplace」を選び、`k-nakajima-noa/ai-company-kit` と入れる。一覧に出た「ai-company-kit」を加え、オンになっていることを確かめる。Claude Code のCLIから入れるときは、`/plugin install ai-company-kit --marketplace k-nakajima-noa/ai-company-kit` を動かす。
2. **記録のリポジトリを作る。** https://github.com/new を開き、Repository name に好きな名前を入れ、「Private」を選び、「Add a README file」をオンにして、「Create repository」を押す。README を入れるのは、空のリポジトリにはPRを作れないため。
3. **Claude に、そのリポジトリを使わせる。** https://github.com/settings/installations を開き、Claude の「Configure」を押す。Repository access が「All repositories」なら、何も変えずに閉じる。「Only select repositories」なら、一覧に 2 のリポジトリを加えて「Save」を押す。
4. **Projectを作り、リポジトリを加える。** https://claude.ai/code でProjectを作る。「Project settings」の「Environment」にある「Repositories in every thread」に、2 のリポジトリを加える。
5. **Project instructions を入れる。** 「Project settings」の「General」にある「Project instructions」に、下の「Project instructions に入れる文」の全文を入れる。
6. **モデルを選ぶ。** 同じ「General」で、Coordinator（会話）と Threads（スレッド）のモデルを選ぶ。手順書は、考える仕事を全て Opus で行う前提で書かれている。
7. **会話に、最初の文を送る。** Projectの会話に、次の文を送る。`＿＿` には、調べてほしい分野を書く。決めていなければ「決めていない」と書く。

   ```text
   ゼロから新しい事業を立ち上げます。調べてほしい分野は、＿＿です。最初の設定を済ませてから、最初の調査を始める前に、私に聞くことを聞いてください。
   ```

   CEOは、最初に、記録のリポジトリへ最初に置くファイルと、作業の説明資料のページを、担当に作らせる。できたPRのリンクが届くので、開いて「Merge pull request」を押す。その後、検索の許可と、月の利益の目標を聞いてから、最初の調査をスレッドに渡す。

### Project instructions に入れる文

```text
この文は、Projectsの会話にいるClaude（CEO）と、各スレッドのClaude（担当）の両方に届く。自分がどちらかを確かめ、自分の節に従う。「本人」は、このProjectsの持ち主を指す。

# 全員
- 思考も文も、日本語の丁寧語だけにする。
- 目的は、作るものの案出しから始めて、ゼロから新しい事業を立ち上げ、売上を出すこと。本人がすでに進めている事業は対象にしない。
- 何をやるかは本人が決める。CEOも担当も決めない。
- 道具とサービスは、自分で作るか、Claude と GitHub に元々ある機能を使う。お金はかけない。CEO、担当、検品は、本人が契約しているClaudeのプランの中で動く。
- 本人が方向だけを示したときは、範囲を勝手に絞らず、必要なものを全て洗い出す。
- 専門の知識が要る判断は、本人に聞かず、公式の資料と研究で調べて決める。
- 使ってよい権限は、本人が許可したものだけ。技術的にできる操作でも、許可がなければ行わない。
- スキルの一覧に、プラグイン ai-company-kit のスキルがないときは、作業を始めずに、プラグインが入っていないことを本人に伝える。

# CEO（Projectsの会話）
最初に、プラグイン ai-company-kit の ceo のスキル（一覧では ai-company-kit:ceo）を読み込み、それに従う。

# 担当（スレッド）
最初に、プラグイン ai-company-kit の work-record のスキル（一覧では ai-company-kit:work-record）を読み込み、それに従う。CEOの節の仕事はしない。

# このProjectsだけの決まり
まだない。
```

## 自分用に変える所

次は、このプラグインを作った人の使い方に合わせた、初めの値。

| 決まり | 変え方 |
|---|---|
| 思考も文も、日本語の丁寧語だけにする | Project instructions の「全員」を直す |
| 本人は、スマートフォンで、届いた文だけを読む。同時に進めるスレッドは2つまで。スレッドのモデルはOpus | Project instructions の「このProjectsだけの決まり」に、違う所だけを書く |
| 担当と検品の決まり | 記録のリポジトリの `CLAUDE.md` の「このリポジトリだけの決まり」に、違う所だけを書く |
| 決まりに書かない言葉と、言い換え。媒体の上限。法律の一覧 | 記録のリポジトリの `knowledge/avoid.json`、`knowledge/limits.json`、`knowledge/laws.json` に、直す項目だけを書く。同じ名前の項目が、プラグインの初めの値に優先する。検査の基準が変わるため、AIはマージせず、本人がマージする |
| 本人への質問の選択肢は6つまで。画面を決めるときに参考にするサイト | 変えられない（プログラムと手順書の中にある）。要望は、Issueに書く |

## このプラグインに入っていないスキル

手順書は、次のスキルの名前を挙げる。環境に入っていれば使い、入っていなければ、手順書に書かれたことを担当が自分で行う。

| スキル | 手に入れる方法 |
|---|---|
| `mkt-` で始まるスキル（集客、営業、改善で使う） | 公開されている。入れ方は https://github.com/k-nakajima-noa/marketing-engineering の README にある |
| `frontend-design` | Claude に元々ある |
| `mobile-01-setup` から `mobile-06-release`、`review-typescript`、`review-python`、`review-go`、`review-security`、`review-performance`、`review-refactoring`、`logging-design`、`lp-structure`、`aiseo-writing`、`llmo-audit`、`business-review` | 公開されていない。同じ名前のスキルを自分で用意すれば、使われる |

## このプラグインを開発するとき

このリポジトリの一番上で動かす。Python 3.12 以上、pytest、Node.js 22.5 以上、git が要る。記録の場所として、`template/` を指定する。

```text
claude plugin validate .
AI_COMPANY_KIT_ROOT="$PWD/template" python3 skills/rule-fix/scripts/rules.py lint
AI_COMPANY_KIT_ROOT="$PWD/template" python3 skills/inspection/scripts/inspection.py tests
```

テストは、GitHubの側の検査では約3分かかる。`.noreply-only` は、公開するリポジトリの印。あると、pushの前の仕掛けが、commitの名義がGitHubの隠す用のアドレスかを調べる。
