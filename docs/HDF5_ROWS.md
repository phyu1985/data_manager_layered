# HDF5の行一覧

Hdf5RowsSerializerは同じキーを持つdictまたは単一種類のBaseModelの一覧を保存する。`.h5 / .hdf5`をRowsRepositoryで扱い、メタがあればload_document / save_documentを使う。追加依存はrequirements-hdf5.txtである。

Hdf5DumpOptionsはcompression="gzip"、compression_level=1が既定である。圧縮しない場合はcompression="none"を指定する。波形HDF5も同じ設定を使う。

## 保存構造

```text
readings.h5
├── [attrs] format = data_manager.rows
├── metadata/
│   ├── [attrs] version、operatorなど
│   └── 複雑なメタ項目のJSON dataset
├── rows/
│   ├── [attrs] row_count
│   └── 列名ごとの1次元dataset
└── nulls/
    └── Noneの位置を示す列別bool dataset
```

| 値 | 格納・制約 |
|---|---|
| int / float / str / bool | ネイティブの列dataset。文字列はUTF-8 |
| None | 別マスクで保持。0・False・空文字・NaNと区別 |
| 子dict / list | encoding="json"のUTF-8 dataset。空の入れ子も保持 |
| メタの単一値・単純な同型list | metadataのattrs。Noneはh5py.Empty |
| 複雑なメタ | 項目ごとのJSON dataset |

同じ列で子dict / listと単一値を混在させない。入れ子はJSONで往復できる値に限り、tuple・任意オブジェクト・非文字列キー・入れ子のNaN / Infは拒否する。

全行のキー集合は共通、列順は先頭行、行順は入力順である。空一覧・空dictの行も件数を保持する。整数はint64 / uint64で、範囲外やfloat混在による桁落ちは拒否する。列名・メタ名にもHDF5で使える文字列の制約がある。mixedモデルの直接保存は対象外である。

## 範囲読み込みと更新

| API | 処理 |
|---|---|
| load(path, row_slice=slice(...)) | 通常のHDF5なら必要範囲を直接読む |
| load_document(path, row_slice=...) | 全メタと選択した行 |
| iter_documents(path, chunk_size=1000) | メタ付きの行を分割して読む |
| append(path, rows) | 全件読込後にファイルをアトミック置換 |
| update_document(path, update) | 読込・変更・保存を同一ロックで行う |

appendはdatasetの直接resizeではない。全件分のメモリと一時ファイル容量が必要である。HDF5以外の形式やVersionedRowsRepositoryでは全体を読込・cast後に範囲選択するため、同じAPIでもメモリ削減効果は異なる。

encrypted=Trueの場合もファイル全体の復号が先に必要となり、直接範囲読取は使わない。[暗号化入出力](ENCRYPTION.md)を参照する。

実行例：[hdf5_rows.py](../examples/hdf5_rows.py)。波形配列のHDF5は[別の保存構造](WAVEFORM_VERSIONS.md)である。
