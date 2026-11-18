# 版ごとに異なる版キー

cast内の名前、ファイル上の名前、テキストの書式は別々に指定します。`config 0`をV0、`version: 1`をV1に使う例です。

| 指定先 | 指定例 | 意味 |
|---|---|---|
| VersionConverter.version_field | "version" | castが使う内部文書の版キー |
| Repositoryのversion_fields | {0: "config", 1: "version"} | ファイルに書く版キー |
| V0 Serializerのヘッダ | CsvHeaderField.whitespace("config") | `config 0`という物理書式 |

Rowsではファイルの版キーをmetadataへ記録し、Objectでは辞書直下へ記録します。現在のConfigモデルへ旧名configを定義する必要はありません。通常項目のlimit→thresholdなどはcastで変換します。

`version_fields={0: None}`ならV0へ版キーを出しません。欠損をV0として読めるため、特別な判別関数は不要です。V1以降で版キーを省く場合や、版が別の場所にある場合はread_versionを明示します。

## サンプル

[version_key_names.py](../examples/version_key_names.py)のcreate_repositoryが接続箇所です。入力V0は残し、V1とV0の別名出力を作り、再読結果を確認します。

```console
python -m examples.version_key_names outputs/version-key-names
```

| ファイル | 版表現 | 業務項目 |
|---|---|---|
| source_v0.blocks | config 0 | limit |
| current_v1.jsonl | metadata.version: 1 | threshold |
| export_v0.blocks | config 0 | limit |

見本：[V0入力](../sample_outputs/version_key_names/source_v0.blocks)、[V1出力](../sample_outputs/version_key_names/current_v1.jsonl)、[V0再出力](../sample_outputs/version_key_names/export_v0.blocks)。判別の制約は[共通の版変換](VERSIONED_CODECS.md)を参照してください。
