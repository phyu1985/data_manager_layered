# YAMLの一覧

YamlRowsSerializerは`.yaml / .yml`をRowsRepositoryから扱います。拡張子を変える必要はなく、単一マッピングのYamlSerializerとはRepositoryで区別します。

| 操作 | 保存・読込の形 |
|---|---|
| save | ルートがlist |
| save_document | metadata / rowsの二つのキーを持つマッピング |
| load | どちらの形でも本文のlistを返す |
| load_document | ルートlistなら空メタ、文書なら保存されたメタを返す |

```yaml
- name: A
  value: 1
- name: B
  value: 2
```

文書保存では、メタが空でもmetadata / rowsの形を保ちます。YamlRowsDumpOptionsのby_alias=False、indent_mapping=2、indent_sequence=4、indent_offset=2で出力名と字下げを指定できます。

行はdictまたは単一種類のBaseModelです。子dict・子モデル・listは入れ子で保持します。dictモードはYAMLの数値・bool・日付などを保つため、数値に見える文字列は引用してください。版付きの混在型は、タグ付きdictを扱うVersionedRowsRepository.for_modelsで構成できます。

空一覧は`[]`です。空ファイル・null・通常のObjectを空一覧とは見なしません。文書の余剰キー、スカラーの行、不正なキー、循環参照、保存できない値は拒否します。

Object用のテンプレート、元コメントや引用表現の保持、直接追記は対象外です。実行例：[yaml_rows.py](../examples/yaml_rows.py)。
