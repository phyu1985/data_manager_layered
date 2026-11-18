# フォルダ一式と保存構成

本体のAnalysisFilesは設定YAMLと測定JSONLをまとめます。7〜8種類への展開は[analysis_bundle](../examples/analysis_bundle)の架空例で確認できます。

```powershell
python -m examples.analysis_layouts outputs/layouts
python -m examples.analysis_bundle outputs/bundle
```

## ファイルごとにServiceを増やさない

Filesが基準フォルダ・配置・対象別Repositoryを持ち、load/saveで必要なデータをまとめます。
UseCaseへファイル名を散らさず、同じ対象のpath・Repository・FileServiceを三重に保持しません。

| 部品 | 対応する変更 |
|---|---|
| AnalysisLayout | 相対ファイル名と既定の設定出力版 |
| 各VersionedRepository | ファイル内部の版、旧形式と現在モデルの対応 |
| Files | 配置とモデルの対応、対象別保存 |
| UseCase / Domain | Presetsの組立て・計算・結果反映 |

A / A' / Bというシステム名ごとにFilesを複製せず、必要な配置を明示して接続します。
内部の版は各Repositoryが読みます。フォルダ名から版を推測しません。

## 読取元と保存先

- open_analysis_folderは旧フォルダを読取専用で開く。
- create_analysis_folderは未作成の保存先を構成し、save_initialで初回一式を保存する。
- 初回後は設定・測定など、更新した対象だけを保存する。
- 旧版への出力は別パスへ行い、通常の設定ファイルを置き換えない。

初回保存の失敗時は今回の作成対象を片付けます。呼出元は編集権を取得し、保存・後始末へcommit_guardを渡す前提です。複数ファイルを一括確定するトランザクションではありません。

## 配列・表・Session

配列はNpzArraySerializer、波形はHdf5WaveformSerializer、行一覧はRowsRepositoryを使います。圧縮はSerializer、パス・排他・置換はRepositoryです。
NPZのArrayDumpOptionsはcompression="deflate"が既定で、"none"なら非圧縮です。compression_levelはdeflate時だけ0〜9を指定でき、省略時はZIPの既定値を使います。読込時に圧縮方式を指定する必要はありません。
DataFrameは[to_frame / FrameReader](FRAME_AND_PRESETS.md)で変換します。

Filesの読込結果を作業状態として保持する新しい例は[PreparationSession](APPLICATION_SESSIONS.md)です。既存mainのAnalysisDocument / Presetsと混同せず、適用範囲を選んでください。
