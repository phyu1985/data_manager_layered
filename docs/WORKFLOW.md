# 生データから再解析・帳票まで

```powershell
python -m View.end_to_end
python main.py outputs/run01
python main.py outputs/run02 --report-format xlsx
```

処理は[UseCase/end_to_end.py](../UseCase/end_to_end.py)、表示は[View/end_to_end.py](../View/end_to_end.py)です。引数なしではサンプルの生データを使い、一時領域に結果を出力します。

`run()` をコードから呼ぶ場合も同じ手順を実行します。進み方を見るには `on_progress=print` を渡します。処理が完了すると、初回と再解析の集計、解析フォルダ、帳票ファイルを `DemoResult` で受け取れます。

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from UseCase.end_to_end import run

with TemporaryDirectory() as temporary:
    result = run(Path(temporary) / "output", on_progress=print)
    print(result.first.order, result.second.order)
    print(result.analysis_directory, result.report_path)
```

```mermaid
flowchart LR
    Raw[CSV / 外部JSONL] --> Input[ProcessingPresets]
    Input --> Processing[加工]
    Processing --> Initial[設定と測定を新規保存]
    Initial --> Select[解析フォルダを選択・再読]
    Select --> Analysis[解析と結果反映]
    Analysis --> Save[変更したファイルを保存]
    Save --> Reopen[再読・条件変更・再解析]
    Reopen --> Report[帳票明細をCSV / JSONL / Excelへ出力]
```

| 段階 | 実装と判断 |
|---|---|
| 読込 | read_rawがCSV / メタなし外部JSONLをRawReadingへ復元 |
| 加工入力 | UseCaseが必要な値をProcessingPresetsへ集める |
| 加工 | Domain.process_readingsが先頭値を基準に倍率補正し、新しい解析入力を返す |
| 初回保存 | AnalysisWorkspace.save_initialで設定YAML・測定JSONLを揃える |
| 選択 | 必要ファイルのあるフォルダを列挙。メモリ上の加工結果を流用せず再読 |
| 初回解析 | Domainが確認順を計算し、UseCaseが反映。例では測定JSONLだけ更新 |
| 再解析 | 閉じて再読し、しきい値も変更するため設定と測定を更新 |
| 帳票 | 保存済みの値からReportRowを作り、ReportRepository.saveへ渡す |

帳票は出力専用です。加工・解析の保存データとして読み戻しません。全工程で増えるデータは設定・測定・選択形式の帳票です。

編集はworkspace.editの間だけ有効です。同じPresetsを同じスレッドから保存し、置換直前にも編集権を検証します。
ファイル選択や処理手順はUseCase、数式・並び順はDomain、形式と保存はDataManagerに置きます。

画面をまたいで編集値を保持する例は[Sessionの流れ](APPLICATION_SESSIONS.md)へ。配列を含む複数ファイルの例は[保存構成](ANALYSIS_STORAGE.md)へ。
