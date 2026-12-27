---
name: marketing
description: 1つの媒体について、本人が決めた範囲の中で、企画、制作、投稿前の検査、結果の集計、手直しを続けて行う。集客の段階、「投稿を作って」「集客」「バズらせたい」「記事を書いて」と頼まれたときに必ず使う。
---

# 集客

1つのスレッドで1つの媒体を、企画から手直しまで続けて担当する。結果を見る人と次を作る人が同じでないと、学んだことが次に生きない。

## 始める前
1. 商品の事実（`business/<名前>/product.json`）を読む。ここにないことは書けない。なければ `release` のスキルの手順で作る。商品がまだ使えない段階の書き方も、そこにある。
2. 媒体を選ぶ。買う人がそこにいるかと、集める・投稿する・数字を取るの3つが費用なしでできるかを、`automation` のスキルで確かめる。どれかができない媒体は勧めない。
3. `python3 .claude/skills/marketing/scripts/posts.py new-scope --business <名前> --medium <媒体>` で範囲のひな形を作る。投稿の型（`style`）、1日の件数、期限、自分たちのサイト（`own_links`）、ほかに載せてよいサイト（`other_links`）、使わない言葉を案として埋め、`owner_record` にこの作業の記録のidを書く。
4. `posts.py scope --business <名前> --medium <媒体>` に通し、記録の `ask`（`about` は「媒体と投稿の範囲」、`target` は範囲のファイル）で本人に決めてもらう。質問の文には、媒体、1日の件数、期限、リンク先、使わない言葉と、投稿の例を3つ書く。本人はファイルを開かないため、質問に書いていないことは決めたことにならない。
5. 本人の答えとCEOの承認がそろうまで、投稿しない。

mkt- で始まるスキルのデータを置く `marketing-engineering-data` リポジトリと、投稿に使うコネクタは、1回にまとめて許可を依頼する。

## 仕事ごとのスキル

| 仕事 | スキル | この仕事で決めること |
|---|---|---|
| どこで人が減っているか | mkt-02-growth-strategy | 媒体を増やす前に、登録した後の問題ではないかを確かめる |
| SNSの企画と台本 | mkt-05-social-content | 伸びた投稿の共通点と、商品に合うもの |
| 買う前の人の言葉 | mkt-06-social-listening | 投稿と紹介ページに使う言葉 |
| 検索向けの記事 | mkt-07-seo-articles、aiseo-writing | 今の上位の記事が答えていないこと |
| 順位が落ちた記事 | mkt-09-rank-recovery | 直す記事の順番 |
| AI検索 | mkt-12-ai-search-citations、llmo-audit | 聞かれる質問と、足りない情報 |
| 紹介ページ | mkt-13-cvr-improvement、lp-structure | 直す場所は1回に1つ |
| 記事への掲載の依頼 | mkt-11-earned-media | 相手ごとの資料 |
| 登録した後の案内 | mkt-15-lifecycle | 止まっている人への次の一歩 |

## 投稿の1回の流れ
1. **企画**：同じ分野で伸びた投稿を20件以上集め、`references/writing.md` の表で、最初の1行、見せ方、終わり方に分ける。3件以上に共通する型だけを使う。
2. **制作**：`posts.py new-posts --business <名前> --name <名前>` で形を作り、`references/writing.md` の順番で書く。1つの投稿で伝えることは1つにする。`type` に、使った型の名前を書く。型ごとの結果は、この名前で集計する。
   書いたら `posts.py split --business <名前> --posts <posts.json>` で1文ずつに分け、全ての文の種類（`kind`）と根拠（`basis`）を書く。画像と動画の中に出る文は、`media` に全て書く。なければ `[]` にする。種類の選び方は `references/writing.md` の「事実の扱い」にある。
3. **検査**：`posts.py check --business <名前> --posts <posts.json>` に通す。媒体の上限は `references/limits.json` にある。
4. **検品とCEOの承認**を受けて投稿し、`posts.py record --business <名前> --posts <posts.json>` で残す。
5. **集計**：投稿から、伸びが落ち着く同じ日数がたった時点で、表示、保存、登録の数を取り、`posts.py result --business <名前> --medium <媒体> --id <番号> --days <日数> --views <数> --saves <数> --signups <数>` で残す。
6. **手直し**：`posts.py types --business <名前> --medium <媒体>` で、型ごとの割合を見る。日数の違う投稿は、別の行に分かれる。型ごとに5件以上たまるまで、良し悪しを決めない。変えるのは1回に1つ。

## 記事の1回の流れ
1. 狙う言葉でWebSearchを使い、上に出た記事を5本以上開き、答えていないことを1つ以上見つける。見つからなければ書かない。
2. `posts.py new-article --business <名前> --name <名前>` で形を作る。`only_here` に、この記事にしかない情報を、`at` に公開する日時を書く。
3. 書いたら `posts.py split --business <名前> --name <名前>` で1文ずつに分け、投稿と同じように種類と根拠を書く。説明文、画像の説明、囲みの中の日本語も1文として出る。その後、`posts.py article --business <名前> --name <名前>` に通す。
4. 検品とCEOの承認を受けて公開し、`posts.py record --business <名前> --name <名前>` で残す。集計は、投稿の5と同じ命令を `--medium 記事` で使う。

## 投稿の承認
mkt- で始まるスキルは、投稿の前に本人の承認を求める。本人が範囲を決めた記録があり、`posts.py check` に通った投稿は、検品とCEOの承認で進める。範囲にない投稿、広告、費用がかかるもの、他人への返信は、本人に聞く。

## 止まる条件
- 媒体から警告や制限を受けた。投稿を全て止め、すぐにCEOへ報告する。別のアカウントで続けない。
- 批判が続いている。返信も削除もせず、すぐにCEOへ報告する。
- 決めた期限までに、目標に届かない。件数を増やして補わず、媒体か型を変える案を出す。
