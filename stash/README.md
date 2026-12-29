# Strands Stash単体の検証

リポジトリのルートにある[言語別SDK比較](../README.md)とは独立した実験。ローカルのStash CLIと合成データだけで、ツール結果の保存、必要な行の抽出、マウントを作り直したあとの再利用を確認する。AWS、LLM、Strands Agents SDKは不要。

Bedrockで実測した[Stashなし・Stashのみ・Stash＋汎用ツールの比較](COMPARISON.md)も参照。

## 実行

macOSでStash 0.1.0、Python 3、jq、Bashを使用。Stashを未導入の場合はnpmでインストールする。

```bash
npm install -g @strands-agents/stash@0.1.0
cd stash
bash demo.sh
```

`demo.sh`は一時ディレクトリに専用のデータ領域と制御ソケットを作る。既存のStash環境に接続せず、終了時にこの実験のデーモンを停止し、一時ファイルを削除する。

## 何を確認するか

[tickets.py](tickets.py)はローカルで動くMCPサーバー。全2,000件の障害チケットを返すツールを1つ公開する。サービスは6種類で、決済サービスの障害は5件ある。

1. `stash create`でマウントを作る。Stashがツールの定義とソースの説明をファイルにする。
2. `stash tool call`で一覧を1回取得する。CLIの出力と、マウント内の`content/1.json`を比較する。
3. `stash note save`で調査結果をMarkdownとして保存する。
4. `stash delete study --yes`でマウントを解除する。データを保持したまま同じ設定で再作成する。
5. ノートを読み、元のJSONから決済サービスの5件を`jq`で抽出する。ツールの再呼び出しは不要。

## 実測結果

2026年12月29日、macOS arm64、Stash 0.1.0。

|観測対象|結果|
|---|---:|
|保存したJSON|2,000件、200,382バイト|
|CLIの出力|15,191バイト|
|プレビューの行数|207件、残り1,793件は省略|
|再作成後に抽出した決済サービスの障害|5件、478バイト|
|再作成後のノート|保存時の本文を確認|

CLIの出力にはファイルパス、項目ごとの集計、先頭207件が含まれる。決済サービスのチケットはすべて208件目以降にあり、集計にも件数は出ない。保存したJSONを読むことで、5件の本文も取得できた。出力のバイト数は一時パスの長さなどで変わる。

## この結果の読み方

- **ツール結果の段階的な読み込み**　エージェントがプレビューで判断できる場合は、全文をモデルに渡す必要がなくなる。詳細が必要なときは、保存先のファイルを絞り込んで読む。
- **作業の引き継ぎ**　ノートには判断や根拠を残せる。今回のノートは手動で保存した。自動的に会話からノートを生成する挙動は検証していない。
- **再利用の条件**　ツール結果はキャッシュの容量や保持設定に依存する。保存した結果は取得時点の内容なので、最新の状態が必要ならツールを再実行する。
- **計測範囲**　約92%の差は保存したJSONとCLI出力のバイト数の差。このデモではモデルを使わないため、入力トークン数は[別の比較](COMPARISON.md)で計測した。モデルに渡す内容は利用するエージェント側の実装に依存する。

## 参考資料

- [Strands Stashの設計](https://strandsagents.com/blog/introducing-strands-stash/)
- [MCPソース](https://github.com/strands-agents/stash/blob/main/docs/user/sources/mcp.md)
- [CLIリファレンス](https://github.com/strands-agents/stash/blob/main/docs/user/commands.md)
