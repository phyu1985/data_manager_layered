# 波形：V0バイナリとV1 HDF5

WaveformRepositoryはV0バイナリをWaveformDocumentとして読み書きします。V0とV1を切り替える場合は、両Serializerを登録したBinaryRepositoryへVersionedWaveformRepositoryを組み合わせ、現在メタモデルへ復元します。

| 部品 | 担当 |
|---|---|
| BinaryWaveformSerializer | V0のヘッダとバイナリ配列の読書き |
| Hdf5WaveformSerializer | V1のHDF5格納・圧縮 |
| VersionConverter | メタの改名・補完、旧版へ戻す規則 |
| VersionedWaveformRepository | 形式・版の接続、現在メタ型への復元 |

BinaryWaveformSerializerは通常・版付きで同じものを使います。公開していないヘッダ境界は推測せず、正式な読取・出力処理を注入します。暗号化入力も外部の復号ハンドラへ委譲します。実行例のヘッダは架空仕様です。

## HDF5の格納

```text
waveform.h5
├── [attrs] format、version
├── metadata/
│   ├── [attrs] 単純なメタ値
│   └── 複雑な項目のJSON dataset
├── data              数値配列dataset
└── retained_values   JSON dataset
```

配列はdtype・shape・byte orderを保持し、圧縮はSerializer側の保存設定で選びます。圧縮あり・なしでRepositoryやメタモデルを分けません。旧レイアウトのversion datasetとmetadata JSON datasetも読み込めます。

## 変換コストと旧版出力

メタの変換で大きな配列全体を複製しません。メタは独立した値にし、保存時は配列の読取専用viewを使います。配列の数値変換が必要な場合だけ、その処理を明示します。

サンプルV0は16bit整数で、shapeは(samples, channels, 2)です。V1からV0への保存は、丸め方や範囲外の扱い、維持項目を旧ヘッダへ戻す規則が必要です。HDF5へ保存できる任意の配列が、旧バイナリにも保存できるわけではありません。

通常のWaveformRepositoryにはload / saveに加えて、先頭サンプルを参照するpeekがあります。版付きの入口はload / save / for_versionです。HDF5の追加依存はrequirements-hdf5.txtです。実行例：[array_waveform.py](../examples/array_waveform.py)。版変換の基本は[codec](VERSIONED_CODECS.md)を参照してください。
