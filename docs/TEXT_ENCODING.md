# 文字コードの読込と保存

ファイル版・CSV等の文法と、文字コードは別の指定である。Serializerはstrを解釈し、Repositoryが復号後のbytesを文字列へ変換する。保存は逆に、文書を文字列にしてからencode・暗号化・アトミック置換する。

## 呼び分け

```python
value = repository.load("old.csv")                       # 自動判定
value = repository.load("old.csv", encoding="euc_jp")    # 明示指定
repository.save("new.csv", value)                        # UTF-8
repository.save("compat.csv", value, encoding="euc_jp")  # 互換出力
```

Object/Rows、VersionedObject/VersionedRowsのload/saveとRowsの文書操作に同じencoding指定を用意している。Noneは読込では自動、保存ではUTF-8を意味する。既存のSerializer.encodingは自動読込の候補として利用する。UTF-8 BOMを指定したSerializerの出力は既存書式として維持する。

形式の違いだけならSerializer、項目や意味の版変換はcast、文字コードはRepositoryのbytes境界で扱う。Filesでは「過去入力」「通常保存」「互換出力」の操作へまとめ、UseCaseへ文字コード指定を散らさない。

## 自動判定と失敗時の扱い

1. 明示指定があれば、その文字コードで厳密にdecodeする。失敗しても別候補へ切り替えない。
2. 自動時はBOMを確認する。
3. UTF-8・EUC-JP・Serializer.encodingを候補として全体をdecodeする。
4. 一つの解釈だけが残る場合に採用する。複数候補で同じ文字列になるASCII等も受け付ける。
5. 異なる文字列が残る場合、または読めない場合はchardetで推定し、TextDecodingErrorへ候補・推定名・信頼度を含めて返す。

chardetは曖昧な入力を無条件採用する根拠にはしない。推定候補を表示して文字コードを指定し直すかは呼出側が決める。UIは `candidates` / `suggested_encoding` / `confidence` を利用できる。推定対象は先頭1 MiBに制限するが、採用候補のdecodeは全体を確認する。

`errors="replace"` / `"ignore"`は使わない。構文・モデル検証の失敗を文字コードの再試行へ回さない。保存先文字コードで表現できない文字も、置換せずエラーにする。

実装は[DataManager/text_encoding.py](../DataManager/text_encoding.py)、実行例は[examples/text_encoding.py](../examples/text_encoding.py)にある。chardetのAPIは[公式説明](https://chardet.readthedocs.io/en/latest/usage.html)を参照する。

## 文書更新・追記・テンプレート

- `update_document()`と全件置換型の`append()`は、自動読込後に通常保存としてUTF-8へ揃える。EUC-JPを維持するときはencodingを明示する。
- `append_jsonl()`は既存内容と同じ文字コードで新しい行をencodeし、途中へBOMを挿入しない。自動判定では中間行も確認するため全体のbytesを読む。文字コードが既知で従来の先頭・末尾確認だけにしたい場合は明示指定する。
- UTF-16/32等の直接追記は受け付けない。文書全体をsave_documentで出力する。
- ObjectのYAML等では、出力のencodingと独立に `existing_encoding` / `template_encoding` を指定できる。省略時はそれぞれ自動判定する。既存文書・テンプレートを出力側の文字コードで決め打ちしない。
- 外部エディタ経由では、編集者が保存したbytesを検証・再暗号化する。通常保存のUTF-8化を勝手に適用しない。edit_externalのencodingは検証時の読込指定である。
- HDF5等のバイナリ形式へのencoding指定はエラーとする。

## 実行

```sh
python -m examples.text_encoding
python -m examples.text_encoding --output demo_encoding
```

例はEUC-JPの旧V0を現在モデルへcastし、同じV0のCSVをUTF-8/EUC-JPで出力する。現在版JSONLの出力と、曖昧な入力の停止も確認する。--outputは未作成のフォルダに限る。
