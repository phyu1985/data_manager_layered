# 実行例の選び方

プロジェクト直下でpython -mを使います。依存の導入は[ルートREADME](../README.md)、全入口のコマンドと主要クラスは[対応表](../docs/EXAMPLE_CLASS_MAP.md)に集約しています。

| 最初に確認すること | 例 |
|---|---|
| UseCaseの全工程と初回・再解析の戻り値 | `python -m View.end_to_end` |
| UseCaseの結果と、保存・外部反映・帳票の再読 | `python -m examples.workflow` |
| グループの編集権・info・進捗 | python -m examples.data_group |
| 複数対象のSession・選択・逐次加工 | python -m examples.batch_preparation |
| AppContext / Session / Files | python -m examples.application_sessions |
| PySide6で解析比較・対象選択・反映待ちを確認 | `python -m View.gui_examples` |
| PySide6の画面をまたぐログインと同一IDの競合 | `python -m View.session_flow_gui` |
| PySide6の画面をまたぐ編集権 | `python -m View.analysis_session` |
| 通常Repositoryの各形式 | python -m examples.formats |
| メタ付き文書 | python -m examples.metadata |
| 版変換とcodec | python -m examples.versioned_codecs |
| CSVの変則入力 | csv_layouts / csv_comments / csv_l / two_table_csv / number_count_csv |
| Storage単体のAPI・編集競合・清掃 | `python -m examples.storage_locks` |
| Storageのガードと所有者JSONを画面で観察 | `python -m examples.storage_locks --gui` |
| 配列・波形・HDF5 | array_waveform / hdf5_rows |

## PySide6で試す

```powershell
python -m pip install -r requirements-gui.txt
python -m View.gui_examples
```

- **解析結果の比較**では、しきい値を変えて、初回と再解析の超過件数・確認順を左右に見比べます。
- **対象を選んで逐次加工**では、一覧で処理対象を選びます。「別の操作で changed の出力設定を無効にする」を押してから加工すると、成功・失敗・再読時のスキップが別々に表示されます。
- **グループの保存と反映**では、データ保存後に管理infoだけが反映待ちになる場面と、再加工せず反映をやり直す場面を確認できます。
- **画面をまたぐログイン**では、前準備画面と子画面で同じIDからの二重ログインを試し、ログアウト後に成功することを確認できます。
- **画面をまたぐ編集セッション**では、別ウィンドウで解析と結果確認を行き来し、別の作業窓口で競合を試せます。
- **Storageのガードと編集権**では、実ファイルの有無、ガードの取得記録、別窓口から試したときの例外を並べて確認できます。直接開く場合は `python -m examples.storage_locks --gui` を実行します。

出力先を省略すると、架空のデータを一時領域に保存し、ウィンドウを閉じると片付けます。結果を残すなら `python -m View.gui_examples outputs/gui-samples` のように、既存の保存領域外にある新規フォルダを指定します。

## 出力を確認する

- 出力先を受け取る例は未作成のフォルダを指定する。再実行は別名を使う。
- 引数なしで実行できる。出力を生成する例は一時フォルダを使い、終了時に片付ける。
- 結果を残すには `python -m examples.excel_reports outputs/excel` のように新規出力先を指定する。
- sample_outputsは[出力見本](../sample_outputs)で、機密データや実運用の管理情報は含めない。

共有領域の.lockは処理中だけguardsへ作られます。異常終了後の扱いは[共有編集](../docs/SHARED_EDITING.md)へ。
独自波形の境界・暗号化や社内形式は架空例です。実仕様への対応を示すものではありません。
