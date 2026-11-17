# V0独自波形とV1 Meta＋配列

VersionedWaveformRepositoryは、BinaryWaveformSerializerが読むV0と、型付きMetaを持つV1を取り持ちます。
構成はObject / Rowsと同じくrepository / converter / codecです。

```mermaid
flowchart LR
    A[V0バイナリ] --> B[V0 Serializer / 辞書と配列]
    B --> C[upcast]
    C --> D[WaveformModelCodec]
    D --> E[WaveformDocument / Metaモデルと配列]
    E --> F[codec.encode / downcast]
    F --> G[V0 Serializer または V1 HDF5 Serializer]
```

## 値の単位

WaveformDocumentはBaseModelで、metadata、data、retained_valuesを持ちます。
metadataは指定した現在のBaseModelまたはdict、dataはNumPy配列です。
配列をmodel_dump(mode="json")へ渡さず、castの辞書へそのまま含めます。
BaseModelの生成や通常のmodel_dumpで配列を複製せず、JSON化はcodec / Serializerの責務として分けます。
retained_valuesには旧版へ戻す値を分けて保持でき、どの項目を残すかはupcast / downcastで明示します。

```python
raw = BinaryRepository(
    base_directory=directory,
    serializers_by_extension={
        ".bin": BinaryWaveformSerializer(options=legacy_options),
        ".h5": Hdf5WaveformSerializer(),
    },
)
repository = VersionedWaveformRepository.for_model(
    repository=raw, converter=converter, model=Meta,
)
document = repository.load("source.bin")
repository.save("current.h5", document)
repository.for_version(0).save("export.bin", document)
```

codecを独自指定する場合はWaveformModelCodecまたはVersionCodec契約を満たす独自codecを渡します。
版は各Serializerが復元した文書直下のversionで扱います。BinaryWaveformSerializerはV0固定、HDF5はV1以降です。
ファイルの拡張子は物理形式の選択に使い、現在モデルの版はVersionConverterが判定します。
形式と出力版が合わない場合は保存前に失敗します。Meta内のversionは必須ではなく、必要ならcastで扱います。

## V0のdump

BinaryWaveformSerializerはdumps / loadsで共通文書とバイト列を相互変換します。
header_readerに加え、header_writer(header_values, body_bytes)を注入します。
header_writerは正式なヘッダのbytesを返し、Serializerが16bitの本体と結合します。
本体を渡すため、必要なチェックサムなども社内側で計算できます。
実際の配列からサンプル数・チャネル・符号・バイト順を記録し、読取関数があれば生成した境界等を照合します。

- V0は(samples, channels, 2)の整数配列。16bit範囲外や浮動小数を黙って丸めません。
- 値の丸め・尺度変換が必要ならdowncastへ明示します。
- 非空のretained_valuesは黙って捨てません。downcastでV0のmetadataへ明示的に戻してください。
- V0のmetadataへ維持項目を戻したら、retained_valuesを空にします。
- 暗号化する場合はencryptorを接続します。.shnをWaveformRepositoryから保存するとき、未設定なら拒否します。
- メモリ上の暗号化V0をloadsで読む場合は、拡張子がないためdecrypt="shn"等を明示します。

WaveformRepositoryにもsaveを追加し、commit_guardを含むアトミック保存を行います。
通常のloadもWaveformDocumentを返し、peekは従来どおり先頭1サンプルの配列を返します。
VersionedWaveformRepositoryの部分読取は提供していません。
通常のVersionConverterはdeepcopyを使いますが、波形Repositoryはcopy_valueへ専用の複製処理を渡します。
メタは複製し、主配列は共有するため、項目名を替えるだけのcastで全配列をコピーしません。
読込直後は外部へ未公開の所有配列を引き継ぎ、保存時は読取専用ビューで渡します。

保存時のcastで配列を直接変更するとエラーです。値を変える必要がある場合は、
`value["data"] = value["data"] * scale`のように新しい配列を明示的に作ります。
ビューのbaseやwriteableを操作して保護を回避するcastには対応しません。
メタ・配列とも、保存中に別スレッドから編集しないことが前提です。

## V1のHDF5

導入: `python -m pip install -r requirements-hdf5.txt`。requirements-dev.txtにも含めています。
他の形式だけを使う環境ではh5pyは不要です。

```text
waveform.h5
├─ [attrs] version  整数（V1以降）
├─ metadata/        小さなメタはattrs、構造のある項目だけJSON dataset
├─ data             NumPy配列のdtype・shapeを保持するデータセット
└─ retained_values  旧版へ維持する値のUTF-8 JSON
```

ルート属性formatはdata_manager.waveformです。Metaの単一値は
`file["metadata"].attrs["項目名"]`で参照できます。NoneはHDF5のNULL dataspaceで区別します。
子dictや混在listなどは、その項目だけ同名のJSON datasetで保持します。
表のメタと同じ[共通規則](HDF5_ROWS.md#保存構造)で、codec / castへは元の辞書を返します。
従来のversionスカラーdataset＋metadata JSON datasetのファイルも読み込めます。
新規保存はattrsの構成へ揃えます。
HDF5自体はバイナリ形式で、テキストエディタで読むための形式ではありません。

```python
serializer = Hdf5WaveformSerializer(
    dump_options=Hdf5DumpOptions(compression="gzip", compression_level=1),
)
plain = Hdf5WaveformSerializer(dump_options=Hdf5DumpOptions(compression="none"))
```

既定のgzip level 1は可逆圧縮です。容量を優先する場合は0〜9で変更できます。
compression="none"ではlevelは使いません。配列の圧縮はチャンクを自動設定し、shuffleを併用します。
スカラーはHDF5でチャンク圧縮できないため非圧縮で保存します。
読込側のoptionsに関係なく、ファイルが記録する圧縮設定で復元します。

## 時間とメモリの扱い

- load_fileでファイルから配列へ直接読み、HDF5全体のbytes化を省きます。
- dump_toでRepositoryの一時ファイルへ直接書き、完成HDF5全体のbytes化を省きます。
- 書込完了・同期・編集権確認を終えてから置換します。失敗時は一時ファイルを除去します。
- 同じ版の保存も、項目だけを変える版変換も、主配列のdeepcopyは行いません。
- dtype・単位など配列値そのものを変えるcastや、圧縮処理の計算時間は残ります。

現在のloadは配列全体をメモリへ復元します。HDF5の部分読込、Versionedのpeek、
既存ファイルの内部だけを更新する保存は提供しません。

## 一般配列のNPZ

NpzArraySerializerは、解析用の一般配列を一つ保存する用途で継続します。
波形のV1保存はHDF5に統一し、以前のNPZ波形クラスとその出力見本は削除しました。

実行例: `python -m examples.array_waveform outputs/array-waveform`。
出力見本はsample_outputs/array_waveform/waveform/current.h5です。
例のV0は4byte長＋JSONヘッダという架空仕様で、暗号化例も接続確認用のXORです。
実運用のヘッダ・復号・暗号化仕様へ対応したことを意味しません。社内の正式なハンドラを注入してください。

HDF5の圧縮・データセットは[h5pyの説明](https://docs.h5py.org/en/stable/high/dataset.html)、
streamとファイルの寿命は[ファイル操作の説明](https://docs.h5py.org/en/stable/high/file.html)を参照してください。


## 役割の分担

BinaryWaveformSerializerとHdf5WaveformSerializerは、どちらも次の辞書を直接読み書きします。

```python
{
    "version": 0,  # HDF5は1以降
    "metadata": {"channels": [0, 2]},
    "data": array,
    "retained_values": {},
}
```

- Serializerは物理形式を解釈し、共通の辞書へ揃える。
- BinaryRepositoryはパス、排他、一時ファイル、編集権確認、置換を担当する。一般配列にも使用する。
- VersionedWaveformRepositoryは文書全体をcastし、codecで現在のMetaと配列へ復元する。
- WaveformRepositoryはV0だけを扱い、同じWaveformModelCodecでWaveformDocumentへ復元する。peekも提供する。

FileBinaryReader / StreamBinaryWriterは追加の契約で、ラッパーを重ねるものではありません。
HDF5全体のbytes化を省くために使用し、バイト列だけの形式はdumps / loadsで接続できます。

## 統合前からの移行

BinaryWaveformDocumentSerializerと旧WaveformObjectは廃止しました。形式の違いで入れ物を変えません。
通常・版付きのRepositoryは、どちらもWaveformDocumentを返します。
通常V0のmetadataはdict、版付きではcodecで指定した現在Metaの型です。

| 以前 | 現在 |
|---|---|
| `.bin: BinaryWaveformDocumentSerializer(...)` | `.bin: BinaryWaveformSerializer(...)` |
| BinaryWaveformSerializer.load / dump | loads / dumps。共通辞書を受け渡す |
| WaveformObject.header | document.metadata |
| WaveformObject.channel_order | document.metadata["channels"] |
| WaveformObject.meta | document.retained_values。V0へ保存する際はmetadataへ明示的に移す |
| WaveformObject.path | 呼出側でパスを管理。データには含めない |

```python
repository = WaveformRepository(base_directory=directory, options=legacy_options)
document = repository.load("source.bin")
channels = document.metadata["channels"]
repository.save("copy.bin", document)
```

V0のヘッダ生成にはheader_writerが必要です。正式な文法は利用側のハンドラへ残しています。
