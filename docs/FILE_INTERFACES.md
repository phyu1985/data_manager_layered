# パス固定API：FileService

新しい構成はRepositoryを直接使い、複数ファイルはFilesでまとめます。FileServiceは既存コードの互換用に残している、パス固定の委譲窓口です。同じ入出力を二重に包む必要はありません。

| 窓口 | 操作 |
|---|---|
| Repository | load(path)、save(path, value) |
| FileService | load()、save(value)、save_as(path, value) |
| FileReader | load()のみ |
| FileWriter | save(value)、save_as(path, value)のみ |

save_asは通常の保存先を変えません。相対パスは元のRepositoryのbase_directory基準です。既存ファイルの置換にはoverwrite=Trueを指定します。

FileServiceはモデルの中身やSerializerの設定を解釈せず、型付きProtocolを通して委譲します。版付きRepositoryも同じ方法で渡せます。出力版はRepository.for_versionで先に構成します。

読取型と書込型は別に推論されます。手書きする場合は`FileService[list[Reading], Sequence[Reading]]`、型引数一つなら読書き共通型です。

RowsFileServiceなどの旧窓口も維持しています。ただしRowsFileService.appendはJSONL直接追記専用で、通常・版付きRepositoryのappendとは別です。新しいメタ付き処理はRepositoryのload_document / save_documentを直接使います。

実行例：[application_services.py](../examples/application_services.py)、[versioned_files.py](../examples/versioned_files.py)。現在のアプリ側のまとめ方は[AnalysisFiles](ANALYSIS_STORAGE.md)、旧名の整理は[I/Fと互換名](INTERFACE_CONSISTENCY.md)を参照してください。

暗号化のpassword引数は旧FileServiceから中継しません。[暗号化入出力](ENCRYPTION.md)にはRepository / Filesを使用してください。
