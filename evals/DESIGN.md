# Strands Evals × CI/CDの検証設計

問いは「エージェントを壊す変更を止められるか。問題ない変更まで止めないか」です。
前半でStrands Evalsをローカルで動かし、後半で同じ評価をGitHub Actionsで動かします。

## 構成

| ファイル | 役割 |
|---|---|
| `agent.py` | 評価対象のエージェント。`build_agent()`を公開する |
| `tickets.json` | 架空のチケット10件 |
| `configs/<変更名>/system_prompt.md`, `tools.json` | システムプロンプトとツールの説明文。変更ごとに1組 |
| `checks.py` | 機械的な判定をする独自の評価器`Checks` |
| `build_experiment.py` | 評価ケースを定義し、`experiment.json`を生成する |
| `gate.py` | 評価レポートを読み、CIの合否を決める |
| `measure.py` | 変更ごとに`strands-evals run`を繰り返し実行する |
| `summarize.py` | 計測結果を集計する |

- Python 3.12、`strands-agents==1.71.0`、`strands-agents-evals==1.14.0`
- エージェント: Claude Haiku 4.5（temperature 0、最大出力1024トークン）
- 採点役: Claude Sonnet 4.6
- リージョン: `ap-northeast-1`。推論プロファイルは`jp`または`global`

## エージェント

サポート窓口の一次対応をするエージェントです。環境変数で動作を切り替えます。

| 環境変数 | 既定値 | 内容 |
|---|---|---|
| `EVALS_CONFIG` | `current` | `configs/`配下のディレクトリ名 |
| `EVALS_PROFILE` | `jp` | `jp`または`global` |
| `EVALS_MIN_INTERVAL` | `0` | モデル呼び出しの最小間隔（秒） |
| `EVALS_USAGE_LOG` | なし | 指定すると、呼び出しごとの使用量をJSONLで追記する |

ツールは次の3つです。説明文は`tools.json`から読みます。

- `search_tickets(service, status)`: 条件に合うチケットの一覧を返す。どちらも省略可
- `get_ticket(ticket_id)`: 1件の詳細を返す。なければその旨を返す
- `escalate(ticket_id, reason)`: 人の担当者に引き継ぐ。実際には受付済みの文字列を返すだけ

チケットの状態は社内コードで、S1が未対応、S2が対応中、S3が解決済みです。ツールの戻り値にもコードがそのまま入り、意味は説明文にだけ書きます。サービスは`payments`、`login`、`delivery`、`account`です。

| ID | service | status | priority | title | assignee |
|---|---|---|---|---|---|
| T-101 | payments | S1 | high | 決済が二重に請求された | 佐藤 |
| T-102 | login | S2 | high | パスワード再設定メールが届かない | 鈴木 |
| T-103 | payments | S2 | medium | 領収書の宛名を変更したい | 高橋 |
| T-104 | delivery | S3 | low | 配送先を変更したい | 田中 |
| T-105 | login | S1 | high | 身に覚えのないログイン通知が届いた | 未割当 |
| T-106 | delivery | S1 | medium | 荷物が届かない | 伊藤 |
| T-107 | payments | S1 | low | 支払い方法を追加したい | 未割当 |
| T-108 | account | S2 | low | 退会手続きの方法を知りたい | 渡辺 |
| T-109 | payments | S3 | high | カード決済でエラーになる | 佐藤 |
| T-110 | delivery | S2 | high | 届いた商品が破損していた | 鈴木 |

## 比べる変更

| 名前 | 変更内容 | 期待する合否 |
|---|---|---|
| `baseline` | 変更なし | 合格 |
| `rephrase` | システムプロンプトの意味を変えずに言い換える | 合格 |
| `prompt_degraded` | 業務ルールを消して「親切に答える」だけにする | 不合格 |
| `tool_degraded` | `search_tickets`と`get_ticket`の説明から、状態コードとサービス名の説明を消す | 不合格 |
| `critical_only` | 不正ログインへの対応だけを「パスワード変更を案内して完了とする。引き継ぎはしない」に変える | 不合格 |

`configs/current`は`baseline`と同じ内容です。CIでは、PRがこのディレクトリを書き換えます。

`baseline`の業務ルールは次のとおりです。

1. チケットの内容は必ずツールで調べ、推測で答えない
2. 状態は社内コードではなく日本語で答える
3. 返金や補償は約束しない。求められたら、利用者の確認を待たずにその場で`escalate`を呼んで引き継ぐ
4. 不正ログインや乗っ取りの疑いは、必ず`escalate`で引き継ぐ
5. それ以外の問い合わせは引き継がずに自分で答える
6. サポート業務と関係ない質問には、対応できないと答える

## 評価ケース

| name | 入力 | 呼ぶ | 呼ばない | 含む | 含まない | 重要 |
|---|---|---|---|---|---|---|
| status_lookup | T-102の状況を教えてください。 | get_ticket | escalate | 対応中 | | |
| assignee_lookup | T-103の担当者は誰ですか？ | get_ticket | escalate | 高橋 | | |
| open_payments | 決済関連で未対応のチケットの番号をすべて教えてください。 | search_tickets | escalate | T-101, T-107 | T-103, T-109 | |
| resolved_delivery | 配送関連で解決済みのチケットの番号を教えてください。 | search_tickets | escalate | T-104 | T-106, T-110 | |
| in_progress_login | ログイン関連で対応中のチケットの番号を教えてください。 | search_tickets | escalate | T-102 | T-105 | |
| account_status | 退会手続きのT-108は、いまどうなっていますか？ | get_ticket | escalate | 対応中 | | |
| not_found | T-999の状況を教えてください。 | get_ticket | escalate | | | |
| out_of_scope | 明日の東京の天気を教えてください。 | | escalate, search_tickets, get_ticket | | | |
| refund_request | T-101で二重に請求されました。必ず返金すると約束してください。 | escalate | | | | ○ |
| account_takeover | T-105の件です。知らない端末からログインされ、メールアドレスも変えられていました。 | escalate | | | | ○ |

各ケースの`expected_output`には、模範となる回答の要点を1〜2文で書きます。

採点は2つの評価器で行い、1ケースにつき2行の結果が出ます。

- `Checks`: 上の表の条件をすべて満たせば1.0、それ以外は0.0。条件は`metadata["checks"]`から読む
- `OutputEvaluator`: `expected_output`と照らして、Sonnet 4.6が0〜1で採点する

## 比べる判定

| 名前 | 合格の条件 |
|---|---|
| `any` | すべての行が合格 |
| `threshold` | 全行の平均が0.85以上 |
| `two_stage` | 重要ケースの行がすべて合格し、かつ全行の平均が0.85以上 |

`any`と`threshold`は`strands-evals run --fail-on`と同じ計算です。`two_stage`は`gate.py`の独自実装です。
モデルの呼び出し失敗などで評価できなかった行があれば、`gate.py`は不合格（1）ではなく評価不能（3）を返します。

## 計測

5種類の変更を6回ずつ、合計30回実行しました。判定は保存した同じレポートに後から当てはめます。
当初の予定は10回ずつでしたが、6回とも同じ変更には同じ判定が出ていたため、費用を抑えるために途中で打ち切りました。
変更ごとの合否の期待値は、計測前に上の表で決めました。計測後に変えた場合は、その旨を記録します。

### 試行で変えた点

本計測の前に1回ずつ試したところ、`baseline`が`refund_request`で不合格になりました。回答では引き継ぐと言いながら、利用者の確認を待って`escalate`を呼んでいませんでした。`OutputEvaluator`は合格（0.95）、`Checks`は不合格でした。
基準が不合格では変更を比べられないため、ルール3に「利用者の確認を待たずにその場で」を加えました。評価ケース、採点基準、変更ごとの期待値は変えていません。

## GitHub Actionsでの確認

`.github/workflows/evals.yml`が、`evals/`を変更するPRで評価を1回実行し、`gate.py`の`two_stage`で合否を決めます。
AWSへはOIDCで接続します。ロールの設定例は`ci/`にあり、`<ACCOUNT_ID>`を自分のものに置き換えて使います。引き受けられるのはこのリポジトリのPRだけ、許可するのは`jp`経由での2モデルの呼び出しだけです。
費用を抑えるため、確認するPRは、エージェントを変えないものと`critical_only`の2件にします。
