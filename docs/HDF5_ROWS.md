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

- 通常の列はint・float・str・bool・Noneを保存します。
- 子dict・listの列はUTF-8のJSON datasetとし、属性`encoding="json"`を付けて復元します。空dict・空listとNoneも区別します。
- 同じ列で子dict・listと単一値を混在させません。通常の文字列をJSONとして誤読することもありません。
- 入れ子はJSONで往復できる値に限定します。tuple・任意オブジェクト・非文字列キー・入れ子のNaN / Infなどは拒否します。
- Noneの位置を別に持つため、0・False・空文字・NaNと区別できます。文字列はUTF-8です。
- 全行のキー集合を揃えます。列順は先頭行、行順は入力順です。空の一覧と空dictの行も件数を保持します。
- 整数はint64またはuint64です。範囲外や、floatとの混在で整数の桁落ちが起こる列は拒否します。
- キーは空文字・`.`・`..`・`/`・NULを使えません。通常の文字列列の値にもNULは使えません。入れ子内の文字列はJSONのエスケープで保持します。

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

dictの保存・BaseModelへの読込と版変換を、5つのデータファイルで確認できます。
出力見本は[sample_outputs/hdf5_rows](../sample_outputs/hdf5_rows)です。
子モデルの一覧を持つ`StructuredReading`の例も含みます。

## 部分読取・分割読取

```python
selected = repository.load("readings.h5", row_slice=slice(10, 20))
document = repository.load_document("readings.h5", row_slice=slice(-10, None))
for chunk in repository.iter_documents("readings.h5", chunk_size=1000):
    process(chunk.rows)
```

`row_slice`はPythonのsliceです。負のstart / stopは末尾から、正のstepは間引きに使えます。
step=0や負のstepは使えません。指定範囲が空なら空の一覧を返します。
メタは範囲にかかわらず文書全体の値です。件数を示すメタも自動で範囲内の件数へ変えません。

通常のHDF5は必要な行だけをdatasetから取得します。ファイル全体のbytes化も省きます。
部分読取は選択した値を検証する操作です。選択外のセルを含めて検証するには全件を読んでください。
分割読取は一つのファイルとロックを反復中に保持し、空の表では何もyieldしません。
途中で打ち切る場合は、明示的に閉じてください。

```python
from contextlib import closing

with closing(repository.iter_documents("readings.h5", chunk_size=1000)) as chunks:
    first = next(chunks, None)
```

CSV・JSONL・YAML、VersionedRowsRepositoryにも同じ読込引数を使えます。
これらは全件を読んでから選択・分割します。特に版変換は他の行・メタを参照できるため、
HDF5でもVersionedRowsRepositoryは**全体をcastしてから**選択します。版付きでは省メモリ化を保証しません。

## 追記と文書更新

```python
repository.append("readings.h5", [Reading(index=2, value=1.5)])
```

`append`は通常・版付きのRowsRepositoryで同じ名前です。既存ファイルが必要で、新規作成にはsaveを使います。
読み込んだメタを維持し、行を追加して**全件を一時ファイルへ書き直し**ます。
読込・変更・置換を同じロックで守り、変換や保存に失敗した場合は元ファイルを維持します。
上書きはappendという操作自体で明示します。空の追加一覧は何もしません。

HDF5の直接追記・datasetのresizeは使っていません。クラッシュで本体だけ・欠損情報だけが増える事態を避けるためです。
全件のメモリと書換え時間、一時ファイル分の空き容量が必要です。
JSONLで書込負荷を優先する既存の`append_jsonl`は、直接追記の別経路として維持しています。

版付きでは、ファイルの版と設定した出力版が一致する場合だけ更新します。
異なる場合はエラーにして、別ファイルへのsave_documentを促します。
明示的に`for_version(0)`とした場合はV0のまま更新できますが、決定版には追記せず別名で保存してください。

行と一緒に件数などのメタも変えたい場合は`update_document`を使います。
通常・版付きのどちらも、指定した現在の型でcallbackを受け取れます。

```python
def update(document):
    return RowsDocument(metadata=document.metadata, rows=[*document.rows, Reading(index=2, value=1.5)])

repository.update_document("readings.h5", update)
```

callbackは新しい文書を返す計算だけを行い、内部から同じファイルのRepository操作を呼ばないでください。
版付きでは、メタと行をまとめてupcast→callback→downcastします。


部分読取は[h5pyのdataset slicing](https://docs.h5py.org/en/stable/high/dataset.html#reading-writing-data)を使います。
