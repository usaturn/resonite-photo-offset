# Photo Offset

Resonite の Shift+P（撮影）のカメラ位置を、アバターのメニュー「撮影位置」から 0〜30cm の範囲で調整するツールです。ResoLoop と ProtoFlux で構成されています。

## 状態

開発中です。撮影位置の調整、アバター保存、装備・解除、三人称・フリーカメラ・タイマー中の標準参照への復元など、主要な動作は実機で確認しています。一方、次の項目は未完了または既知の制限があります。

- UI の一部が、画面内に名札（NamePlate）がある状態で欠落することがあります。回避策として、名札を画面外にして操作してください。原因調査は [usaturn/create-reso-world#339](https://github.com/usaturn/create-reso-world/issues/339) で継続しています。
- VR・二人同時操作・途中参加などは未検証です。
- 完全な受け入れ確認は完了していません。実機で使う前に、自分のワールドで対象・復元先・設定値を確認してください。

## 構成

| パス | 内容 |
| --- | --- |
| `content/photo-offset/avatar.json` | 保存するアバター側モジュールの宣言 |
| `content/photo-offset/bridge.template.json` | ワールド側ブリッジのテンプレート |
| `content/photo-offset/bridge-basis.template.json` | 撮影参照の basis テンプレート |
| `flux/photo-offset/*.pg` | ProtoGraph / Flux のソース |
| `flux/photo-offset/native-lifecycle.flux.json` | ブリッジのモジュール一覧 |
| `scripts/photo_offset.py` | 初期接続用の CLI（prepare / connect / disconnect） |
| `tests/test_photo_offset.py` | オフラインの回帰テスト（偽の resoloop を使用） |

## 必要な環境

- Dev Container（[usaturn/create-reso-world](https://github.com/usaturn/create-reso-world) の開発環境）
- `resoloop`（Resonite への接続と書き込み）
- `flux-sdk`（ProtoGraph のビルド）
- `uv` と Python 3.12 以上

ResoLoop / Flux-SDK / Resonite の managed DLL はリポジトリに含めません。Dev Container の手順で導入してください。

## 開発

```bash
uv sync
uv run pytest
```

CLI のヘルプ:

```bash
uv run --no-project python -m scripts.photo_offset --help
```

## 初期接続

アバター側モジュールとワールド側ブリッジは、ワールドごとに一度だけ初期接続します。

```bash
# 対象のユーザールートを確認して bundle を作る
uv run python -m scripts.photo_offset prepare \
  --url ws://localhost:<port> \
  --user-root <UserRoot の Slot ID> \
  --output <bundle ディレクトリ>

# bundle を検証して接続する
uv run python -m scripts.photo_offset connect \
  --url ws://localhost:<port> \
  --bundle <bundle ディレクトリ>

# 標準の撮影参照へ戻して補助を削除する
uv run python -m scripts.photo_offset disconnect \
  --url ws://localhost:<port> \
  --bundle <bundle ディレクトリ>
```

- `prepare` は書き込みません。対象の `UserRoot`、`PhotoCaptureManager`、装備リンク、標準 Camera の関係を検証し、bundle を作ります。
- `connect` は所有する `ResoLoop_Test_PhotoOffset_Bridge` と `ResoLoop_Test_PhotoOffset_Basis` だけを作成・更新します。第三者や既存の撮影参照は上書きしません。
- `disconnect` は標準参照への復元を読み戻してから、自分の補助だけを削除します。復元を確認できないときは補助を残してエラーにします。
- Resonite の ID はセッションごとに変わります。前の bundle / state を別セッションへ再利用しないでください。

## 公開していないもの

このリポジトリには次を含めていません。

- `artifacts/`（実機検証の画像・生ログ・証跡）
- `.resoloop/`（セッション固有の state / deploy checkpoint）
- `*.brson`（Flux-SDK のビルド出力。再生成できます）
- 実セッション ID を含むプローブ・fixture の宣言

アバター側 4 モジュール（SettingsActions / SettingsPresentation / SettingsInput / AvatarSettings）の deploy manifest は、セッション固有の ID を含むため含めていません。`flux/photo-offset/*.pg` から、対象ワールドの現在の ID を使って作り直してください。

## 安全上の注意

- 書き込みは `resoloop` だけを使い、Reflection / Flux-SDK のメタデータで型とメンバーを確認してください。
- `Root`、未検証の ID、所有外のユーザーコンテンツを削除・変更しないでください。
- 実験は `ResoLoop_Test_*` の所有ルートの下で行い、削除は対象を確認してから `--yes` を付けてください。
- 装備中のアバターへ apply / deploy しないでください。
