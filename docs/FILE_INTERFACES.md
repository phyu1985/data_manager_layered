# パス固定API：FileService

新しい構成はRepositoryを直接使い、複数ファイルはFilesでまとめる。FileServiceは既存コードの互換用に残している、パス固定の委譲窓口である。同じ入出力を二重に包む必要はない。

| 窓口 | 操作 |
|---|---|
| Repository | load(path)、save(path, value) |
| FileService | load()、save(value)、save_as(path, value) |
| FileReader | load()のみ |
| FileWriter | save(value)、save_as(path, value)のみ |

save_asは通常の保存先を変えない。相対パスは元のRepositoryのbase_directory基準である。既存ファイルの置換にはoverwrite=Trueを指定する。

FileServiceはモデルの中身やSerializerの設定を解釈せず、型付きProtocolを通して委譲する。版付きRepositoryも同じ方法で渡せる。出力版はRepository.for_versionで先に構成する。

読取型と書込型は別に推論される。手書きする場合は`FileService[list[Reading], Sequence[Reading]]`、型引数一つなら読書き共通型である。

RowsFileServiceなどの旧窓口も維持している。ただしRowsFileService.appendはJSONL直接追記専用で、通常・版付きRepositoryのappendとは別である。新しいメタ付き処理はRepositoryのload_document / save_documentを直接使う。

実行例：[application_services.py](../examples/application_services.py)、[versioned_files.py](../examples/versioned_files.py)。現在のアプリ側のまとめ方は[AnalysisFiles](ANALYSIS_STORAGE.md)を参照する。

暗号化のpassword引数は旧FileServiceから中継しない。[暗号化入出力](ENCRYPTION.md)にはRepository / Filesを使用する。

版付きRepositoryの `decode_current / encode_current` 指定も既存コード用の互換入口である。新規構成はcodec、または `for_model / for_models` を使う。短い委譲でも既存利用や型契約のために残しているため、呼出元を確認せず削除しない。
