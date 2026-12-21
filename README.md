# Strands Agents SDK 比較

Python、TypeScript、Rust のプロセス起動と Agent 初期化、Bedrock 呼び出しを計測する。macOS / Linux 向け。

## 準備

Python 3.12、uv、Node.js 22 以上、npm、Rust の stable ツールチェーンと Cargo を用意する。以下はこの README のあるディレクトリで実行する。

```sh
(cd python && uv venv --python 3.12 && uv pip install --python .venv/bin/python -r requirements-lock.txt)
(cd typescript && npm ci && npm run build)
(cd rust && cargo build --release)
```

依存関係の取得にはネットワークが必要。初期化計測は Bedrock の推論を実行しない。

## 実行

```sh
python3.12 bench.py
python3.12 bench.py --mode init --runs 30 --languages python typescript rust --output results/init.json
```

`init` はプロセスごとに Agent を初期化する。既定値は 20 回、各プロセスの呼び出し回数は 3 回。結果は標準出力に要約、`results/bench.json` に全サンプルを保存する。進捗は標準エラーに出す。実行失敗や応答検証失敗があれば終了コードは 1 になる。

Bedrock を呼び出す場合は AWS 認証情報とモデルへのアクセス権が必要。**推論料金が発生する。** `tool` はツール実行のため複数回の推論が発生しうる。ローカル実行では東京リージョンを指定する例を示す。モデルの利用可能なリージョンと推論プロファイルを確認し、必要なら `BENCH_MODEL_ID` を変更する。

```sh
AWS_REGION=ap-northeast-1 BENCH_MODEL_ID=apac.amazon.nova-lite-v1:0 \
  python3.12 bench.py --mode invoke --runs 3 --iterations 3 --output results/invoke.json
AWS_REGION=ap-northeast-1 BENCH_MODEL_ID=apac.amazon.nova-lite-v1:0 \
  python3.12 bench.py --mode tool --runs 3 --iterations 3 --output results/tool.json
```

既定のリージョンは `us-east-1`、モデルは `amazon.nova-lite-v1:0`。 `invoke` は「Reply with exactly the word OK.」を送信する。 `tool` は 17 と 25 の加算を要求する。各言語の CLI は直接実行することもできる。

```sh
(cd python && .venv/bin/python main.py --mode init --iterations 3)
(cd typescript && node dist/main.js --mode init --iterations 3)
(cd rust && target/release/strands-compare-rust --mode init --iterations 3)
```

## 計測方法

各言語を逐次実行し、各ラウンドで開始言語を変える。wall time はプロセス起動から終了までで、ランタイム起動と import も含む。init_ms は SDK とモデルの構築時間で import を含まない。CPU 時間とピーク RSS は OS の wait4 から取得する。RSS は MiB に換算する。

invoke_ms は Agent の呼び出し開始から応答完了まで。first_invoke_ms は各プロセスの最初の呼び出し、warm_invoke_ms は同じプロセスの 2 回目以降を集計する。応答は invoke で OK または OK.、tool で 42 を含むことを確認する。生の応答は JSON に保存する。各呼び出しのツール実行回数も記録し、tool では 1 回以上、invoke では 0 回であることを確認する。要約の p95 は nearest-rank 法を使用する。失敗したサンプルは要約の計測値から除外し、JSON に残す。

初期化と推論の比較は用途が異なる。推論時間にはネットワーク、Bedrock 側の負荷、認証、再試行が影響する。OS キャッシュ、ランタイム、SDK の設定やモデルの挙動にも差があるため、同じマシンと条件で複数回実行し、失敗数と生データを確認する。

## AWS Lambda 計測

Lambda の 3 関数を arm64、1024 MiB で作成する。Python 3.12、Node.js 26、Rust の provided.al2023 を使用する。デプロイと計測には AWS 認証情報と Lambda、IAM、CloudWatch Logs、STS の権限が必要。実行ロールには指定モデルの推論権限を付与する。管理には Bedrock の推論プロファイルまたは基盤モデルの参照権限も必要。リソースには専用の接頭辞と所有タグを付ける。推論、ログ、Lambda 実行には料金が発生する。

パッケージを作成する。Python は uv で arm64 Linux 用 wheel を取得する。TypeScript と Rust のパッケージも同じ `lambda/` に `typescript.zip`、`rust.zip` として配置する。Rust は Linux arm64 向けにビルドした `bootstrap` を含む必要がある。

```sh
bash lambda/package-python.sh
(cd typescript && bash lambda/package.sh)
```

Rust のパッケージには Cargo Lambda、Zig、Rust のターゲットが必要。プロジェクトルートで実行する。

```sh
(cd rust && cargo lambda build --release --arm64 --bin strands-compare-lambda --features lambda)
rm -f lambda/rust.zip
zip -j lambda/rust.zip rust/target/lambda/strands-compare-lambda/bootstrap
```

専用の一意な接頭辞を選び、以下では同じ値を使う。管理スクリプトは Python の仮想環境にある boto3 を使用する。既存リソースの所有タグが一致しなければ操作を中止する。

```sh
PREFIX=strands-bench-your-unique-id
python/.venv/bin/python lambda/manage.py --prefix "$PREFIX" --region ap-northeast-1 deploy
python/.venv/bin/python lambda/manage.py --prefix "$PREFIX" --region ap-northeast-1 bench --mode init --output results/lambda-init.json
python/.venv/bin/python lambda/manage.py --prefix "$PREFIX" --region ap-northeast-1 bench --mode invoke --output results/lambda-invoke.json
python/.venv/bin/python lambda/manage.py --prefix "$PREFIX" --region ap-northeast-1 delete
```

`deploy --model` でモデルを変更できる。既定は `apac.amazon.nova-lite-v1:0`。専用関数、実行ロール、ロググループは最後の delete で削除する。途中で失敗した場合も同じ接頭辞で delete を実行する。

計測は既定で各言語 3 ラウンド、各コールド実行後にウォーム実行 2 回。各ラウンドで環境変数の nonce を更新して新しいバージョンを発行し、そのバージョンを呼び出す。バッチ終了時に発行したバージョンを削除する。結果は各サンプル取得後に保存し、中央値と p95 を表示する。結果にはクライアント側の経過時間、REPORT の Duration、Init Duration、Billed Duration、Max Memory Used、生の応答を保存する。cold_start フラグで実行環境の再利用を確認する。REPORT の Init Duration はコールド時に記録され、ウォーム時は通常空になる。初期化のみのモードも Lambda 呼び出しは発生する。
