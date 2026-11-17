# HDF5の行一覧とメタ

`Hdf5RowsSerializer`は、同じキーを持つ`list[dict]`または単一種類の`list[BaseModel]`を保存します。
本文をJSON文字列へまとめず、列ごとのdatasetにするため、HDF5ビューアやh5pyから列を確認できます。
ファイル操作・ロック・アトミック保存は通常のRowsRepositoryへ任せます。

## 使い方

追加依存を`python -m pip install -r requirements-hdf5.txt`で導入します。
他の形式だけを使う場合はh5pyは不要です。

```python
from pathlib import Path
from pydantic import BaseModel
from DataManager import RowsDocument, RowsRepository

class Reading(BaseModel):
    index: int
    value: float | None

class Meta(BaseModel):
    version: int
    operator: str

repository = RowsRepository(
    model=Reading, metadata_model=Meta, base_directory=Path("data"),
)
repository.save_document(
    "readings.h5",
    RowsDocument(metadata=Meta(version=1, operator="yamada"), rows=[Reading(index=0, value=None)]),
)
document = repository.load_document("readings.h5")  # RowsDocument[Meta, Reading]
rows = repository.load("readings.h5")              # list[Reading]
```

標準の拡張子は`.h5`と`.hdf5`です。dictで扱う場合は`RowsRepository[dict[str, Any]](model=dict, ...)`を使います。
`save / load`は本文だけ、`save_document / load_document`はメタ付きの文書を扱います。
モデルの種類を混在させるmixedモードには対応していません。

## 保存構造

```text
readings.h5
├─ [attrs] format = data_manager.rows
├─ metadata/
│  ├─ [attrs] version = 1
│  ├─ [attrs] operator = yamada
│  └─ 入れ子の項目名    必要な場合だけJSON文字列dataset
├─ rows/
│  ├─ [attrs] row_count = 1
│  ├─ index             1次元の整数dataset
│  └─ value             1次元の数値dataset
└─ nulls/
   └─ value             Noneの行だけTrueにするbool dataset
```

- 本文はint・float・str・bool・None。子dict・list・任意オブジェクトは明示エラーです。
- Noneの位置を別に持つため、0・False・空文字・NaNと区別できます。文字列はUTF-8です。
- 全行のキー集合を揃えます。列順は先頭行、行順は入力順です。空の一覧と空dictの行も件数を保持します。
- 整数はint64またはuint64です。範囲外や、floatとの混在で整数の桁落ちが起こる列は拒否します。
- キーは空文字・`.`・`..`・`/`・NULを使えません。本文の文字列値にもNULは使えません。

小さなメタは`file["metadata"].attrs["operator"]`のように参照できます。
NoneはHDF5のNULL dataspace（h5py.Empty）で保存し、読込時はNoneへ戻します。
同じ型の単純なlistもattrsで保持します。子dict、混在list、64bit範囲外の整数などは、
その項目だけ同名のJSON datasetへ保存します。メタは小さな付帯情報向けです。大量の配列は本文や波形として扱ってください。

## 圧縮と版変換

```python
from DataManager import Hdf5DumpOptions, Hdf5RowsSerializer

serializer = Hdf5RowsSerializer(dump_options=Hdf5DumpOptions(compression="none"))
```

既定はgzip level 1、変更時は`compression_level=0〜9`です。波形と同じ圧縮設定を使います。
読込時に圧縮設定を合わせる必要はありません。

VersionedRowsRepositoryにも同じRowsRepositoryを接続します。
HDF5の版は通常どおりmetadata内の項目で判定し、メタと本文をまとめてupcast / downcastします。
CSV V0→HDF5 V1→CSV V0の[実行例](../examples/hdf5_rows.py)を用意しています。

```powershell
python -m examples.hdf5_rows outputs/hdf5-rows
```

dictの保存・BaseModelへの読込と版変換を、4つのデータファイルで確認できます。
出力見本は[sample_outputs/hdf5_rows](../sample_outputs/hdf5_rows)です。
現時点のRowsはファイル全体をメモリへ読み書きします。部分読取・追記・ストリーミングは提供していません。
