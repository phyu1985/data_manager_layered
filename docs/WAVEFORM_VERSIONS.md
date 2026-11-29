# 波形：V0バイナリとV1 HDF5

WaveformRepositoryはV0バイナリをWaveformDocumentとして読み書きする。V0とV1を切り替える場合は、両Serializerを登録したBinaryRepositoryへVersionedWaveformRepositoryを組み合わせ、現在メタモデルへ復元する。

| 部品 | 担当 |
|---|---|
| BinaryWaveformSerializer | V0のヘッダとバイナリ配列の読書き |
| Hdf5WaveformSerializer | V1のHDF5格納・圧縮 |
| VersionConverter | メタの改名・補完、旧版へ戻す規則 |
| VersionedWaveformRepository | 形式・版の接続、現在メタ型への復元 |

BinaryWaveformSerializerは通常・版付きで同じものを使う。公開していないヘッダ境界は推測せず、正式な読取・出力処理を注入する。暗号化入力も外部の復号ハンドラへ委譲する。実行例のヘッダは架空仕様である。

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

配列はdtype・shape・byte orderを保持し、圧縮はSerializer側の保存設定で選ぶ。圧縮あり・なしでRepositoryやメタモデルを分けない。旧レイアウトのversion datasetとmetadata JSON datasetも読み込める。

## 変換コストと旧版出力

メタの変換で大きな配列全体を複製しない。メタは独立した値にし、保存時は配列の読取専用viewを使う。配列の数値変換が必要な場合だけ、その処理を明示する。

サンプルV0は16bit整数で、shapeは(samples, channels, 2)である。V1からV0への保存は、丸め方や範囲外の扱い、維持項目を旧ヘッダへ戻す規則が必要である。HDF5へ保存できる任意の配列が、旧バイナリにも保存できるわけではない。

通常のWaveformRepositoryにはload / saveに加えて、先頭サンプルを参照するpeekがある。版付きの入口はload / save / for_versionである。HDF5の追加依存はrequirements-hdf5.txtである。実行例：[array_waveform.py](../examples/array_waveform.py)。版変換の基本は[codec](VERSIONED_CODECS.md)を参照する。
