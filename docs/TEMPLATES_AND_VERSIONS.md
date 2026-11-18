# YAMLテンプレートと維持項目

テンプレートは現在ObjectのYAMLだけを対象とします。Rowsへは渡しません。保存先と別のディレクトリに置けます。

## 指定の流れ

| 構成・呼出 | 担当 |
|---|---|
| ObjectRepositoryのtemplate_directory | テンプレート専用の基準ディレクトリ |
| saveのtemplate_name | その中の相対名 |
| VersionedObjectRepositoryのtemplates_by_version | 出力版→拡張子→テンプレート名 |
| 既存の保存先 | overwrite時、ロック内で既存テキストを読み込む |

Repositoryがテンプレートと既存ファイルを読み、Serializerへtemplate_text / existing_textとして渡します。呼出側で保存先の中身を先に読む必要はありません。Serializerを直接使う場合だけテキストを明示します。旧FileServiceでもRepositoryへ同じ保存指定を委譲します。

## 値と書式の優先順位

版変換後の出力辞書が正本です。テンプレートと既存文書は、コメント・キー順・引用・空行などの書式を再利用するために使います。モデルやdowncastから除いたキーを復活させません。

保存先の既存内容を読むところからマージ・保存確定までロック内で行います。テンプレートの選択を版ごとに変えても、cast内にYAML処理は入れません。

## retained_valuesを末尾へ出す

YamlDumpOptions.footer_fieldsへ末尾に置くキーを宣言します。アプリ側のencodeで保持値を出力辞書へ含め、YAML側でテンプレート本体の後ろに空行を挟んで配置します。retained_valuesという名前自体をSerializerの必須文法にはしません。

過去に使われた値は保持対象にできます。新しい版で廃止すると決めた値は、旧版出力でも復活させる必要はありません。保持範囲と旧版での既定値はcodec / downcast側で決めます。

実行例：[versioned_object.py](../examples/versioned_object.py)はテンプレートと版別出力、[retained_values.py](../examples/retained_values.py)は通常ObjectRepositoryでの保持値の出力を確認できます。YAMLのコメント・空行は編集内容によって完全再現できない場合があります。限界は[未対応事項](LIMITATIONS.md)を参照してください。
