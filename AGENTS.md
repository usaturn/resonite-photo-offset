# Photo Offset — 開発ルール

このリポジトリは Resonite 向けツール Photo Offset のソースです。ResoLoop のワールドプロジェクトから抽出した初期版で、機能は開発中です。

## 書き込み

- Resonite への変更は `resoloop` だけをインターフェースにする。
- 未知の Component / メンバー / Flux ノードは Reflection または Flux-SDK のメタデータで確認し、推測で書かない。
- 変更前に `diff --brief` で対象と理由を確認する。`apply` は事前検査を繰り返し、同じ apply が書き込み 0 で収束することを確認する。
- 宣言は `content/`、ProtoGraph は `flux/`、セッション状態は `.resoloop/` に置く。`.resoloop/` はコミットしない。

## 安全

- `Root`、未検証の ID、所有外のユーザーコンテンツを削除・変更しない。
- 実験は `ResoLoop_Test_*` の所有ルートの下で行い、削除の対象を確認してから `--yes` を付ける。
- Resonite の ID はセッション固有である。再起動・再接続後は現在の観測から取り直す。
- 装備中のアバターへ apply / deploy しない。アバター側モジュールの変更は未装備のコピーで確認する。
- Photo Offset の処理は、自分の所有 root と、意図した撮影参照の範囲だけを対象にする。第三者・既存の撮影参照・標準 Camera の関係を上書きしない。

## 開発

- Python は `uv` で実行する。テストは `uv run pytest`。
- テストは、壊れてもエラーにならずに損害が残る振る舞い（誤った対象への書き込み、復元失敗を成功と報告する、別セッションの state を使う等）に限って追加する。
- `.resoloop/`、`artifacts/`、`tmp/`、`*.brson`、実セッション ID を含むファイルをコミットしない。
- 実機確認の結果や制限は README に追記する。特定セッションの ID・アバター名・画像を含めない。

## 既知の制限

- UI の一部が、画面内に名札（NamePlate）がある状態で欠落することがある。回避策は名札を画面外にすること。原因は [usaturn/create-reso-world#339](https://github.com/usaturn/create-reso-world/issues/339) で調査中。
- VR・二人同時操作・途中参加・完全な受け入れ確認は未実施。
