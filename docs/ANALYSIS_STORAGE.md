# フォルダ一式と保存構成

本体のAnalysisFilesは設定YAMLと測定JSONLをまとめる。7〜8種類への展開は[analysis_bundle](../examples/analysis_bundle)の架空例で確認できる。

```powershell
python -m examples.analysis_layouts outputs/layouts
python -m examples.analysis_bundle outputs/bundle
```

## ファイルごとにServiceを増やさない

Filesが基準フォルダ・配置・対象別Repositoryを持ち、load/saveで必要なデータをまとめる。
UseCaseへファイル名を散らさず、同じ対象のpath・Repository・FileServiceを三重に保持しない。

| 部品 | 対応する変更 |
|---|---|
| AnalysisLayout | 相対ファイル名と既定の設定出力版 |
| 各VersionedRepository | ファイル内部の版、旧形式と現在モデルの対応 |
| Files | 配置とモデルの対応、対象別保存 |
| UseCase / Domain | Presetsの組立て・計算・結果反映 |

A / A' / Bというシステム名ごとにFilesを複製せず、必要な配置を明示して接続する。
内部の版は各Repositoryが読む。フォルダ名から版を推測しない。

## モードごとに10ファイルの名前と版が異なる場合

モード別にAnalysisLayoutの設定値を用意し、同じFilesへ渡す。モードごとのLayoutクラスやFilesクラスは増やさない。解析方法も異なる場合、その切替えはUseCase / Domainが担当する。

10ファイルを扱うなら、最終的には10件分の名前と、版付きファイルの出力版が決まる必要がある。ただし、全モードに同じ10件を繰り返し記述する必要はない。共通の既定値を一か所に置き、各モードでは違う項目だけを指定する。

### 現在の実装と拡張案

現在の[AnalysisLayout](../DataManager/analysis_layout.py)は設定・測定の2ファイルを扱い、出力版を指定できるのはsettings_versionだけである。測定は通常のRowsRepositoryであり、版管理は持たない。[analysis_layouts.py](../examples/analysis_layouts.py)が、この実装を使う例である。

10ファイルへ広げる場合は、ファイル名と出力版を一組にする構成を候補とする。以下は**未実装の構成案**であり、FileSpecや下記の引数は現在のAPIには存在しない。共通の10件を既定値として定義済みとした場合、モード差分は次のように表せる。

```python
# 構成案：残りのファイルは共通の既定値を使う。
system_a = AnalysisLayout(
    settings=FileSpec(path="config.json", version=2),
    structure=FileSpec(path="structure.json", version=3),
)

system_b = AnalysisLayout(
    settings=FileSpec(path="settings.yaml", version=4),
    measurements=FileSpec(path="measurements.jsonl"),
)
```

ファイル名と版を別々の一覧へ分散させず、一組にすることで対応関係を追いやすくする。既定値と差分を合わせた、実際に使う10件の構成も一か所で確認できる形にする。ファイル一覧を明示することはフォルダの仕様の記述であり、減らす対象はモード間の重複と対応付けの分散である。

| 決めること | 担当 |
|---|---|
| ファイル名・相対配置・出力版 | Layoutの設定 |
| 版管理の有無、モデル、Serializer、cast | Repositoryの構築処理 |
| Session / Presetsの項目と保存先の対応、保存対象 | Files |
| モードによる解析内容の切替え | UseCase / Domain |

この案のversion=Noneは「出力版の個別指定なし」である。版付きRepositoryでは現在版、版なしRepositoryでは通常保存となり、Noneから版管理の有無を判別しない。版なしRepositoryへ具体的な版を指定する矛盾は、構成時に拒否する設計とする。

出力版は読込版の固定指定ではない。読込時はVersionedRepositoryがファイル内部の版を判別し、現在モデルへcastする。旧システム向けに出力版を固定するモードでは版番号を明示し、現在版に追従するモードだけ個別指定を省略する。

## 読取元と保存先

- `open_analysis_folder()` は旧フォルダを読み取り専用で開き、そのフォルダと配下をアプリ終了まで参照用に登録する。解析の入口が別の場合も、起動時に `register_read_only_input(directory)` で登録できる。
- 登録した入力は、親に保存領域があっても元ファイルを読み取り専用で開く。参照元には `storage.json` やガードを作らない。別のRepositoryから指定しても、書込みや新規フォルダ作成は `ReadOnlyInputError` で拒否する。結果の出力先は参照元の外に置く。
- 登録はプロセス内で共有する。別端末や別起動でも保護する場合は、それぞれのアプリで同じ入力フォルダを登録する。`python -m examples.analysis_layouts` で参照、書込み拒否、別フォルダへの保存を確認できる。
- create_analysis_folderは未作成の保存先を構成し、save_initialで初回一式を保存する。
- 初回後は設定・測定など、更新した対象だけを保存する。
- 旧版への出力は別パスへ行い、通常の設定ファイルを置き換えない。

初回保存の失敗時は今回の作成対象を片付ける。呼出元は編集権を取得し、保存・後始末へcommit_guardを渡す前提である。複数ファイルを一括確定するトランザクションではない。

## 配列・表・Session

配列はNpzArraySerializer、波形はHdf5WaveformSerializer、行一覧はRowsRepositoryを使う。圧縮はSerializer、パス・排他・置換はRepositoryである。
NPZのArrayDumpOptionsはcompression="deflate"が既定で、"none"なら非圧縮である。compression_levelはdeflate時だけ0〜9を指定でき、省略時はZIPの既定値を使う。読込時に圧縮方式を指定する必要はない。
DataFrameは[to_frame / FrameReader](FRAME_AND_PRESETS.md)で変換する。

Filesの読込結果を作業状態として保持する例は[PreparationSession](FILES_AND_SESSIONS.md)である。既存mainのAnalysisDocument / Presetsと混同せず、適用範囲を選ぶ。
