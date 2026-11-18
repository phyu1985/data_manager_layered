# 版変換と現在モデルの接続

過去版ごとのBaseModelは増やさず、現在モデル一つと隣接版のcastを維持します。ファイルの書式変更と項目の意味の変更を分けるため、Serializer・VersionConverter・codecを順に接続します。

```mermaid
flowchart LR
    F[ファイル] --> R[Repository / Serializer]
    R --> D[過去版の辞書]
    D --> U[upcast]
    U --> C[codec.decode]
    C --> M[現在モデル]
    M --> E[codec.encode]
    E --> V[downcast]
    V --> W[Repositoryで保存]
```

| 部品 | 担当 |
|---|---|
| 元のRepository | パス・ロック・形式の選択・アトミック保存 |
| VersionConverter | 辞書の版間変換。項目の改名・補完・廃止 |
| codec | 現在版の辞書と現在モデルの変換 |
| Versioned…Repository | 版判別、上記の実行順、保存版の選択 |

Pydanticへ渡す前にupcastするため、過去の項目が先に捨てられません。Rowsはmetadataとrowsを一文書として変換します。

## 通常の構成

Objectは`VersionedObjectRepository.for_model(repository=raw, converter=converter, model=Settings)`、Rowsは`VersionedRowsRepository.for_models(..., metadata_model=Metadata, model_tags={Reading: "reading"})`を使います。現在モデルのcodecは内部で構成されます。

維持項目を含む独自文書にはFunctionCodec / RowsFunctionCodecで既存のdecode_current / encode_currentを接続します。ObjectModelCodec / RowsModelCodecを直接渡す場合はcurrent_versionとversion_fieldをconverterに合わせます。encodeは現在版の版番号を持つ辞書を返します。

## 必要な経路だけを登録する

`upcasts[n]`はVn→Vn+1、`downcasts[n]`はVn→Vn-1です。V2とV3だけを使うならupcastsの2とdowncastsの3で足り、V0 / V1の架空の変換は不要です。V2→V6は登録した隣接castを順に通ります。未登録の経路を必要とした時点で失敗します。

版が欠ける入力はV0です。V2だと見なしたい独自形式にはread_versionを明示し、項目の形から推測させません。

## ファイル上の版キー

version_fieldsは版ごとのキー名です。未指定の版はconverter.version_field、Noneはその版でキーを出さない指定です。Objectでは辞書直下、Rowsではmetadataへ適用します。V1以降でキーを省くならread_versionが必要です。

標準判別は整数と十進整数文字列を受け付け、bool・未来版・矛盾した版キーを拒否します。read_versionはObjectの辞書またはRowsのmetadataを受け取ります。版管理の名前は業務項目へ流用しません。

## 保存方針

既定は現在版です。`for_version(n)`は出力版を変えた新しい構成を返し、読込結果は引き続き現在モデルです。saveのtarget_versionによる指定も使えます。

旧版への出力で表現できない現在項目はdowncastで除きます。以前使われていた値はretained_valuesなどへ保持し、初めから不要として廃止した値は復活させません。値がない場合の旧版用既定値もdowncastへまとめます。元の決定版ファイルは残し、別名へ出力します。

実行例：[versioned_codecs](../examples/versioned_codecs.py)、[versioned_object](../examples/versioned_object.py)。メタとmixedは[Versioned Rows](VERSIONED_ROWS.md)、キー名変更は[版キー](VERSION_KEY_NAMES.md)、YAML配置は[テンプレート](TEMPLATES_AND_VERSIONS.md)へ進んでください。
