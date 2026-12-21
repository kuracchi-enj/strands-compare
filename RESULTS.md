# Strands 計測結果

macOS 27.2.1 arm64（JSON の OS release は 27.2.0）、Python 3.12.16、Node.js 26.13.1、npm 11.20.0、rustc 1.100.1。Strands は Python 1.70.0、TypeScript 1.29.0、Rust 0.1.0。TypeScript は Zod 4.5.4。依存関係の完全な固定値は各ロックファイルを参照。

Bedrock は ap-northeast-1 の apac.amazon.nova-lite-v1:0 を使用。init は推論なし。各言語のプロセスを順番に実行し、開始順をラウンドごとに変更した。すべて中央値。失敗は各言語・各モードで 0 回。

## 初期化

各言語 20 の新規プロセスを起動した。OS のファイルキャッシュは温まっている可能性がある。wall は起動と import を含み、init は Agent とモデルの構築を計測する。RSS はプロセスのピーク。

| 言語 | wall (ms) | init (ms) | user CPU (ms) | system CPU (ms) | RSS (MiB) |
|---|---:|---:|---:|---:|---:|
| python | 323.51 | 48.46 | 247.73 | 71.25 | 76.13 |
| typescript | 212.54 | 2.36 | 211.19 | 38.48 | 122.38 |
| rust | 5.37 | 0.17 | 2.55 | 2.07 | 9.16 |

## 推論

各言語 3 プロセス、各プロセス 3 呼び出し。first は 3 サンプル、warm は 6 サンプル。

| 言語 | wall (ms) | first (ms) | warm (ms) | RSS (MiB) |
|---|---:|---:|---:|---:|
| python | 1592.41 | 480.08 | 324.84 | 79.20 |
| typescript | 1444.51 | 480.43 | 359.65 | 129.48 |
| rust | 1218.67 | 540.13 | 314.25 | 23.58 |

## ツール実行

各言語 3 プロセス、各プロセス 3 呼び出し。first は 3 サンプル、warm は 6 サンプル。

| 言語 | wall (ms) | first (ms) | warm (ms) | RSS (MiB) |
|---|---:|---:|---:|---:|
| python | 17338.66 | 7266.12 | 5091.57 | 79.38 |
| typescript | 17737.72 | 5386.23 | 6069.00 | 129.73 |
| rust | 18738.05 | 6128.26 | 6452.51 | 25.88 |

## 注意

推論時間にはネットワーク、認証、Bedrock の負荷と再試行が含まれる。サンプル数は少なく、実行時刻による変動が大きい。wall は全呼び出しの合計を含む。RSS は OS の wait4 による値で、Lambda のメモリ指標とは異なる。SDK バージョンやランタイムも異なるため、言語単体の性能差は判断できない。

応答とツール実行回数の検証は各 JSON に保存されている。生データは results/init.json、results/invoke.json、results/tool.json。

Zod 4.5.4 は npm audit で GHSA-mrhx-c7xc-m3w5（制約付きコレクションの巨大入力によるメモリ消費）が報告された。測定の再現性のため固定値を維持した。修正版として npm は 4.6.7 を提示している。

## Lambda 推論

ap-northeast-1、arm64、1024 MiB。Python 3.12、Node.js 26、Rust provided.al2023 を計測した。各言語 3 コールド、6 ウォーム呼び出しの中央値。全 27 呼び出しで応答検証に成功した。

Python と TypeScript は同一バッチ、Rust は別バッチで実行した。Bedrock とネットワークの変動が比較に影響する。

| 言語 | ZIP (bytes) | cold Init Duration (ms) | warm Duration (ms) | Max Memory Used (MiB) |
|---|---:|---:|---:|---:|
| python | 31929521 | 2105.33 | 219.84 | 125.00 |
| typescript | 10227132 | 1137.61 | 224.53 | 151.00 |
| rust | 6608736 | 61.13 | 294.44 | 32.00 |

| 言語 | cold client (ms) | warm client (ms) | cold billed (ms) | warm billed (ms) |
|---|---:|---:|---:|---:|
| python | 2890.46 | 292.63 | 2331.00 | 220.50 |
| typescript | 1767.68 | 320.52 | 1535.00 | 225.00 |
| rust | 737.68 | 361.11 | 495.00 | 294.50 |

Init Duration、Duration、Billed Duration、Max Memory Used は Lambda REPORT の値。client は呼び出し側の往復時間。コールドの Duration は Init Duration を含まない。サンプル数は少ない。生データは results/lambda-invoke-python-typescript.json と results/lambda-invoke-rust.json。

再実行用に接頭辞 strands-compare-20261221 のリソースを保持している。不要になったら README の delete 手順で削除する。
