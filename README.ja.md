[简体中文](README.md) | [English](README.en.md) | **日本語**

# KH Stage 0.3 · ZBrush 2 ステージ切り替えプラグイン

同じ Tool 内のソースサブツールとアクセサリに **Home / Target の 2 つの空間位置**を設定し、グループ全体を切り替えて彫刻を続けられます。2 つのステージは同じ現在の彫刻内容を共有します。

まずソースの実際のメッシュを 2 回キャプチャし、平行移動・回転・等倍スケールの関係をフィットします。その後、この関係を現在のメッシュに適用します。トポロジー固定のまま、2 つの配置状態を行き来して作業する場面に向いています。

**[Windows x64 完全インストールパッケージをダウンロード](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/download/v0.3/KHStage_0.3_Windows_x64.zip)** · [リリースページとチェックサム](https://github.com/regdiliKUN/ZBrush-KH-Stage/releases/tag/v0.3) · [詳しい使い方（中国語）](docs/使用说明.md)

現在の受け入れ環境は **Windows x64 + ZBrush 2025.0.1** で、`stage_fixture` テスト Tool を使っています。他の ZBrush バージョンや実際の複雑なキャラクター資産は今回の受け入れ対象外です。L1/L2 のマスクにはネイティブのサブディビジョン伝播による制限があります（下記参照）。

## インストール

1. Release から **`KHStage_0.3_Windows_x64.zip`** をダウンロードして解凍します。GitHub が自動生成する `Source code (zip)` / `Source code (tar.gz)` は開発用ソースで、完全なインストールパッケージとしては使えません。
2. Tool を保存して ZBrush を終了します。
3. 解凍した `KHStage_0.3/ZStartup/ZPlugs64/` から、次の 3 つをまとめて ZBrush インストール先の `ZStartup/ZPlugs64/` にコピーします：

   ```text
   KHStage.zsc
   KHStage.txt
   KHStageData/       ← フォルダごと。空の io/ フォルダも残すこと
   ```

4. ZBrush を起動し、**`ZPlugin > KH Stage 0.3`** を開きます。

パッケージには Python 3.12.16 x64 と NumPy 2.3.5 が同梱されているので、Python を別途入れる必要はありません。.NET Framework 4.x が必要です。現在のユーザーが `KHStageData` に書き込める必要があり、プログラムはそこにグループ状態、トランザクション、Tool 全体の復旧用バックアップを保存します。アップグレード前に、既存の `KHStageData` のユーザーデータを丸ごとバックアップしてください。

## 初めての実際の使用

例えば本体が `Body`、アクセサリが `Accessory` の場合：

1. Tool を開いてすべての頂点を表示し、参加する各サブツールに一意の ASCII 名（1〜80 文字）を付けます。先に元の ZTL を保存してください。
2. `Body` を選び、**`New Group` → `Capture Home`** を押して現在の位置を Home として記録します。
3. `Body` だけを平行移動・回転・等倍スケールでもう一つの位置に置き、**`Capture Target`** を押します。2 回のキャプチャの間に、彫刻・ミラー・非等倍スケール・せん断・トポロジー変更をしないでください。
4. `Accessory` を選びます。今 Home にあるなら **`Register in Home`**、Target にあるなら **`Register in Target`** を押します。他のアクセサリも一つずつ登録します。1 グループは自動登録されるソースを含めて最大 32 メンバーです。
5. グループ全体を Target へ：**`Prepare Target` → `Import + Verify` → `Status`**。Home へ：**`Prepare Home` → `Import + Verify` → `Status`**。
6. 成功して `pending 0` になったことを確認したら彫刻を続けます。以後も同じ 2 ステップで切り替え、どちらのステージで追加した彫刻も現在のメッシュとともに保持されます。

Prepare と Import の間に Tool を変えたり、メンバーを切り替えたり、メッシュを編集したりしないでください。使用中はずっと頂点数・頂点順・トポロジー・メンバー名・ID を保ってください。ソースの参照メッシュには十分な立体形状が必要で、同一平面や退化した形状は不可です。

## ボタン早見表

| ボタン | 用途 |
|---|---|
| `New Group` | 空のグループを作成。続く Capture Home で選択中のサブツールをソースとして登録 |
| `Open Group` | このインストールのデータフォルダ内の `group_N.zvr` を開く |
| `Capture Home` / `Capture Target` | ソースのメッシュを 2 回キャプチャし、2 ステージの関係を固定 |
| `Register in Home` / `Register in Target` | アクセサリを実際の現在位置で登録 |
| `Prepare Home` / `Prepare Target` | Tool 全体のバックアップを保存し、グループ全体の変換結果を生成 |
| `Import + Verify` | 読み込み、再書き出しで検証。成功するとステージを確定 |
| `Status` | ソースのステージ、登録数、pending を表示 |
| `Recover Backup` | Prepare 前の Tool 全体の ZTL を読み込み、復旧を検証 |

## 保存・失敗・復旧

現在の Tool の ZTL を保存するときは、同時に **`KHStageData` 全体**もバックアップしてください。同じ Tool を読み込み直したら、`Open Group` で現在のインストールフォルダ内の `group_N.zvr` を選び、まず `Status` を確認します。ZVR 単体だけをコピーしないでください。既存グループには絶対パスが含まれており、フォルダや PC をまたぐ移行は検証していません。

失敗・中断・pending が出た場合は、まず `Status`、次に `Recover Backup` を押します。復旧は未登録メンバーも含めて **Tool 全体**を Prepare 前に戻し、Prepare 後の変更も巻き戻します。検証に合格して初めて pending が消えます。pending やバックアップのファイルを手で削除しないでください。

## 対象範囲と受け入れ

- 独立したメッシュキャプチャと行列変換を使います。ネイティブの Stager は呼ばず、任意の Gizmo のリアルタイム値も読みません。[ZBrush-StageKeep](https://github.com/regdiliKUN/ZBrush-StageKeep) とは別のプロジェクトです。
- 全工程トポロジー固定です。ミラー、DynaMesh、ZRemesher、非等倍スケール、せん断のあとに元のグループ関係を使い続けることはできません。
- フィクスチャでの実機カーネル往復 50 回、両ステージでの追加彫刻、失敗後の Tool 全体の復旧が記録されています。カーネルスクリプトのテストと正式なボタンテストは分けて記載しています。
- **L3 のフィクスチャマスクテストは合格。L1/L2 は頂点単位での保持を保証しません。** ネイティブのサブディビジョン切り替え自体が下位レベルへのマスク伝播を起こすため、本バージョンが 3 レベルすべてのマスクを保持するとは考えないでください。
- `Register in Target` は実装済みですが、今回は物理ボタンの受け入れテストを別途行っていません。

具体的な数値、証拠の種類、未カバーの範囲は[受け入れ記録](docs/验收记录.md)（中国語）を参照してください。生のフィクスチャ、グループデータ、トランザクションの OBJ/ZTL、ユーザー資産はソースリポジトリに含めていません。

## ソースとビルド

`src/ZStartup/ZPlugs64/` はプラグインのフォルダ構造を保ち、フロントエンドの ZScript、Python バックエンド、x64 C# Worker のソースを含みます。ランタイムとコンパイル済み成果物は Release で提供します。

公開している Worker のソースからは開発機の Python 絶対パスのフォールバックを削除し、同梱の相対パス `../python/python.exe` だけを探すようにしています。残り 3 つのソースは受け入れパッケージとバイト単位で一致します。**v0.3 の完全インストール ZIP は受け入れ済みの元のバイトのままで、整理後の Worker で再パッケージしたものではありません。** 詳しくは[ビルドとリリースの説明](docs/构建与发布.md)（中国語）と[ソースの由来](docs/source-provenance.json)を参照。

## ライセンス

自作コードは [GNU AGPL-3.0 License](LICENSE) で、v0.3 インストール ZIP 内の自作コードにも適用されます。Python、NumPy とその依存関係は元のライセンスのままです。[サードパーティライセンス一覧](docs/第三方许可证.md)を参照してください。ZBrush 本体はパッケージに含まれません。
