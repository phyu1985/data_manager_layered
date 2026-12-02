""" 生データから帳票までの手順。画面表示は通知用関数へ委譲する。
"""
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from math import isfinite
from pathlib import Path
from DataManager.read_only_inputs import guard_path_change
from DataManager.storage import Storage
from DataManager.analysis_files import AnalysisFiles
from DataManager.raw_readings import read_raw
from DataManager.report_repository import ReportRepository
from Domain.models import ProcessingPresets
from Domain.processing import process_readings
from Domain.analysis import analyze_readings
from Domain.reporting import ReportFormat, build_report_rows

# ReviewSummaryは旧呼出元のimport互換として、このモジュールからも公開する。
from Domain.results import DemoResult, ReviewSummary as ReviewSummary
from UseCase.analysis import AnalysisWorkspace, apply_analysis_result
from UseCase.storage import LockCleanupReport, storage_session

DEFAULT_RAW = Path(__file__).resolve().parents[1] / "sample_data" / "raw_readings.csv"


def list_analyses(directory: Path) -> list[Path]:
    """ 必要な保存ファイルがあるフォルダを、選択画面の候補として列挙する。
    """
    return [
        path for path in sorted(directory.iterdir())
        if path.is_dir() and AnalysisFiles.exists_at(path)
    ]


def select_analysis(candidates: Sequence[Path], name: str) -> Path:
    """ ユーザーが選んだフォルダ名を確定し、未知の名前を推測で補わない。
    """
    # 候補として列挙済みの名前だけを採用し、入力文字列から任意の保存先を組み立てない。
    for path in candidates:
        if path.name == name:
            return path

    names = ", ".join(path.name for path in candidates)
    raise ValueError(f"解析対象がありません: {name}（候補: {names}）")


def run(
    output_directory: Path,
    *,
    storage_root: Path | None = None,
    raw_path: Path = DEFAULT_RAW,
    dataset: str = "sample01",
    first_threshold: float = 10,
    second_threshold: float = 18,
    gain: float = 1,
    report_format: ReportFormat = "csv",
    on_progress: Callable[[str], None] | None = None,
    on_cleanup: Callable[[str, LockCleanupReport], None] | None = None,
) -> DemoResult:
    """ 生データを加工し、同じ保存データを二つのしきい値で解析する。

    設定・測定・指定形式の帳票を新規の出力先へ保存し、入出力のあとに二回分の集計と保存先を返す。
    """
    # 表示方法をView側で選べるよう、進捗だけを通知する。
    def notify(message: str):
        if on_progress is not None:
            on_progress(message)

    # 入力と保存先の組合せを先に検証し、設定が不正な状態で出力先を作らない。
    if output_directory.exists():
        raise FileExistsError(f"まだ存在しない出力先を指定してください: {output_directory}")
    if dataset in {"", ".", ".."} or Path(dataset).name != dataset:
        raise ValueError("datasetはパスではなく、フォルダ名で指定してください")
    if report_format not in {"csv", "jsonl", "xlsx"}:
        raise ValueError("帳票形式はcsv / jsonl / xlsxから選んでください")
    if not isfinite(second_threshold):
        raise ValueError("再解析のしきい値は有限値が必要です")

    if storage_root is not None:
        output = output_directory.resolve()
        root = storage_root.resolve()
        if output == root or not output.is_relative_to(root):
            raise ValueError("出力先は選択したデータ保存先の配下の新規フォルダに指定してください")

    # 1. Repositoryで実ファイルを読み、処理に必要な値をPresetsへ集める。
    raw = read_raw(raw_path)
    notify(f"生データ読取: {raw_path.resolve()}（{len(raw)}件）")
    processing = ProcessingPresets(
        raw_values=[row.value for row in raw],
        gain=gain,
        threshold=first_threshold,
    )
    processed = process_readings(processing)
    notify(
        f"加工: 補正値=(入力値-{processing.raw_values[0]:g})×{gain:g} / "
        f"測定={len(processed.measurements)}件 / 初回しきい値={processed.threshold:g}",
    )

    # 2. 加工済みの設定と測定を一式で新規保存する。
    if storage_root is not None:
        Storage.select(storage_root)
    storage = Storage.find(output_directory)
    with guard_path_change(output_directory):
        with storage.write_guard(output_directory) if storage is not None else nullcontext():
            output_directory.mkdir(parents=True, exist_ok=False)
    storage = storage or Storage.select(output_directory)
    with storage_session(storage, on_cleanup=on_cleanup):
        data_directory = output_directory / "datasets"
        analysis = AnalysisWorkspace(data_directory / dataset)
        analysis.save_initial(processed)
        notify(f"加工済み保存: 設定と測定を新規保存 → {analysis.directory}")

        # 3. 保存フォルダを列挙して選ぶ。選択後はメモリ上のprocessedを流用せず再読する。
        candidates = list_analyses(data_directory)
        notify("解析候補: " + ", ".join(path.name for path in candidates))
        selected = select_analysis(candidates, dataset)
        analysis = AnalysisWorkspace(selected)
        notify(f"解析対象: {selected.name} の保存済みデータを開き直します")

        # 4. 計算結果を明示的に反映し、変更した測定JSONLだけを保存する。
        with analysis.edit() as presets:
            first_result = analyze_readings(presets)
            apply_analysis_result(presets, first_result)
            analysis.save_measurements(presets, overwrite=True)
        notify("初回解析を保存しました。確認順を測定JSONLへ反映しました")

        # 5. 編集権を取り直し、保存した測定値に新しいしきい値を適用する。加工や倍率補正はここでは繰り返さない。
        notify(f"再解析: 保存済みの測定値を再読し、しきい値を {second_threshold:g} に変更します")
        with analysis.edit() as presets:
            presets.threshold = second_threshold
            second_result = analyze_readings(presets)
            apply_analysis_result(presets, second_result)
            analysis.save_settings(presets, overwrite=True)
            analysis.save_measurements(presets, overwrite=True)
        notify("再解析を保存しました。設定と測定JSONLを更新しました")

        # 6. 再読した最新状態から明細を作る。Excel等の出力処理へ解析ロジックを持ち込まない。
        rows = build_report_rows([analysis.load()])
        report_path = output_directory / f"report.{report_format}"
        reports = ReportRepository(output_directory)
        reports.save(report_path.resolve(), rows)
        notify(f"帳票: {report_path.resolve()}（再解析後の保存値から {len(rows)} 件の明細を出力）")

        # 呼出側には画面表示に使う集計と、保存結果を開くためのパスを渡す。
        return DemoResult(
            analysis_directory=analysis.directory,
            report_path=report_path.resolve(),
            first=first_result.summary,
            second=second_result.summary,
        )
