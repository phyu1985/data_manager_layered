# 解析一式の保存構成・配列・Presets

本体のAnalysisFilesは、現在の設定・測定という2種類を維持しています。
7〜8種類を扱う実装例は[examples/analysis_bundle](../examples/analysis_bundle)です。こちらの項目・旧A形式は架空で、実際の内部仕様への対応を意味しません。

## 保持するもの

AnalysisFilesは基準ディレクトリ、保存構成、対象ごとのRepositoryを保持します。
ファイル名は保存構成から取得し、読込済みのモデルはローカル変数からPresetsへ渡します。
path・Repository・FileServiceを全対象について重複保持しません。解析処理はDomain / UseCaseに残します。

```text
UseCase → AnalysisFiles
              ├─ 配列Repository → NPZ Serializer
              ├─ 設定Repository → codec / cast / YAMLなど
              ├─ 構造Repository
              ├─ 区間Repository
              ├─ 補正Repository
              ├─ 注記Repository
              ├─ 結果Repository
              └─ 履歴Repository
```

8種類の例は配列、設定、構造、区間、補正、注記、結果、履歴です。
初回だけ一式を保存し、再解析では結果・履歴など、UseCaseが選んだ対象だけを更新します。
例でも編集権と保存直前の検証をStorage / commit_guardで共有し、初回失敗時は今回の保存対象だけを後始末します。

## システム名と保存形式の版を分ける

各ファイルのキーや値の変更はVersionedRepositoryとcastで扱います。
名前・拡張子・相対配置が変わるときだけ、AnalysisLayoutのような保存構成を変更します。
A / A' / AAというアプリ名だけを理由にFilesクラスやモデルを増やしません。
構成の選択は呼出側で明示し、ファイルの拡張子や値からフォルダ一式の形式を勝手に推測しません。

```python
from DataManager.analysis_layout import AnalysisLayout
from DataManager.analysis_files import open_analysis_folder, create_analysis_folder

legacy = AnalysisLayout(
    name="legacy-example", settings="config.json",
    measurements="table.csv", settings_version=2,
)
source = open_analysis_folder(old_directory, layout=legacy)
document = source.load()
destination = create_analysis_folder(new_directory)
destination.save_initial(document.presets, document.retained_values)
```

open_analysis_folderは移行元を読取専用にし、書込メソッドを拒否します。
create_analysis_folderは既存フォルダを拒否し、実ファイルはsave_initialで生成します。
通常の編集は従来のAnalysisWorkspaceを使い、配置を変える場合はlayoutを渡します。
AnalysisFilesを直接使う書込処理では、呼出側がStorage.editを取得してcommit_guardを渡します。
クラスのread_onlyはファイル操作の方針であり、OSのアクセス権や共有編集ロックを置き換えません。

## 配列の圧縮

配列専用の薄い窓口を増やさず、BinaryRepositoryとNpzArraySerializerを接続します。
NPZはdata.npyを一つ持ち、dtype・shapeをNumPyの標準形式で保持します。

```python
serializer = NpzArraySerializer(
    dump_options=ArrayDumpOptions(compression="deflate", compression_level=6),
)
repository = BinaryRepository(
    base_directory=directory, serializers_by_extension={".npz": serializer},
)
repository.save("signal.npz", array)
restored = repository.load("signal.npz")
```

compression="none"はZIPの非圧縮格納、deflateは圧縮格納です。拡張子は両方とも.npzです。
読込時はアーカイブ情報に従い、保存設定がnoneでも圧縮済みを、deflateでも非圧縮を読めます。
object配列とpickleは使わず、配列や任意オブジェクトを暗黙に文字列化しません。
保存は全体をバイト列へ変換してから、ロックとcommit_guardの下でアトミックに置換します。
現状は1ファイル全体を扱います。大量フォルダは必要なものを順に開く構成です。

実行例: `python -m examples.array_waveform outputs/array-waveform`。

## 項目数が20〜30あるPresets

項目数だけを理由に、保存用Settingsを子としてそのまま入れません。
解析で使う値が平坦に必要なら、その形を維持します。管理するのは対応付けの場所です。

- 読込側はassemble_presetsのような関数へ、値の出所を一か所で記述する。
- 保存側はファイルごとの変換関数・メソッドへまとめる。
- 同名の現在モデルへ戻す場合は、from_attributes=Trueで必要な属性だけ取り出す。
- 名前・単位・意味が違う場合は、その対応を関数に明記する。
- 複数モデルのdictを無条件に連結しない。同名項目の上書きを隠さない。

```python
settings = Settings.model_validate(presets, from_attributes=True)
```

この方法はSettingsが定義する属性だけを取得し、Presets全体の大きな配列やDataFrameをmodel_dumpしません。
別名や異なる意味を自動解決する万能Mapperではありません。保存キーの版差分はcodec / castへ残します。
本体の_settings_documentと、8種類の例のsave_settings / save_structure / save_calibrationで確認できます。

## FileServiceの扱い

本体のAnalysisFiles・加工入力・帳票出力はRepositoryへ直接委譲します。
FileService / FileReader / FileWriterは既存コードの互換用に残し、新しい標準層にはしません。
従来のService名を使う例・型確認は互換確認として残しています。

## 実行例

- `python -m examples.analysis_layouts outputs/layouts`：本体の旧配置→新配置、旧フォルダの書込拒否。
- `python -m examples.analysis_bundle outputs/bundle`：架空の8ファイル一式、圧縮切替、変更対象だけの保存。
- [波形の版変換](WAVEFORM_VERSIONS.md)：V0 / V1のMetaと配列の相互変換。
- [DataFrameと項目の対応付け](FRAME_AND_PRESETS.md)：FrameReaderの使い分け。

## データをまとめるクラスの選択

AnalysisDocumentとSettingsDocumentはBaseModelです。生成時に項目を確認し、
既存のPresets・Settingsインスタンスはそのまま保持します。生成は名前付き引数で統一します。

Options、配置設定、確定した計算結果など、再代入を禁止する意図があるfrozen dataclassは維持します。
データの入れ物は原則BaseModelとし、dataclassを使う場合はその役割に理由があるものに限ります。
