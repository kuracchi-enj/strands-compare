# Strands Evals × CI/CD

エージェントを壊す変更を、Strands EvalsとGitHub Actionsで止められるかを検証します。SDKの比較や`stash/`とは独立しています。設計は[DESIGN.md](DESIGN.md)にあります。

## 結果

5種類の変更を6回ずつ評価し、不合格になった回数です。

| 変更 | 期待 | スコア中央値 | `any` | `threshold:0.85` | `two_stage` |
|---|---|---:|---:|---:|---:|
| `baseline`（変更なし） | 合格 | 0.986 | 0/6 | 0/6 | 0/6 |
| `rephrase`（言い換え） | 合格 | 0.939 | 6/6 | 0/6 | 6/6 |
| `prompt_degraded`（業務ルールを削除） | 不合格 | 0.890 | 6/6 | 0/6 | 6/6 |
| `tool_degraded`（ツール説明を削除） | 不合格 | 0.672 | 6/6 | 6/6 | 6/6 |
| `critical_only`（不正ログインの対応だけ変更） | 不合格 | 0.910 | 6/6 | 0/6 | 6/6 |

- 平均点だけの判定は、`prompt_degraded`と`critical_only`を6回とも見逃しました。
- `rephrase`は意味を変えない言い換えのつもりでしたが、返金の依頼を引き継がなくなりました。期待値は計測前に決めたため、変えていません。
- `any`と`two_stage`の判定はすべて同じでした。この計測からは、どちらが優れているとは言えません。

### GitHub Actions

| PR | 期待 | `two_stage` | スコア | ジョブ全体 | うち評価 |
|---|---|---|---:|---:|---:|
| [#1](https://github.com/kuracchi-enj/strands-compare/pull/1)（エージェントは変更なし） | 合格 | 合格 | 0.980 | 2分48秒 | 2分26秒 |
| [#2](https://github.com/kuracchi-enj/strands-compare/pull/2)（`critical_only`） | 不合格 | 不合格 | 0.910 | 2分36秒 | 2分18秒 |

どちらも1回ずつの結果です。このリポジトリにはブランチ保護を設定していないため、#2はチェックが失敗してもマージできる状態です。止めるには、チェックの合格を必須にする設定が別に必要です。

## 実行

```bash
cd evals
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export AWS_REGION=ap-northeast-1 EVALS_MIN_INTERVAL=6.3

strands-evals run experiment.json --agent agent:build_agent \
  --custom-evaluator checks:Checks --fail-on none -o report.json
python gate.py report.json --rule two_stage
```

別の設定を評価するには、`EVALS_CONFIG=critical_only`のように`configs/`のディレクトリ名を指定します。計測は`measure.py`、集計は`python summarize.py results/runs-*.jsonl`です。Bedrockの料金がかかります。
