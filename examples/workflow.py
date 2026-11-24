""" 旧設定から加工・条件変更・外部反映・帳票出力を行い、保存結果を読み直して確認する。
"""
import argparse
from pathlib import Path
from typing import Any

from DataManager.storage import Storage
from DataManager import ObjectRepository, RowsRepository
from DataManager.analysis_layout import AnalysisLayout
from UseCase.processing import load_processing_presets
from UseCase.analysis import AnalysisWorkspace
from Domain.processing import process_data
from DataManager.report_repository import ReportRepository
from DataManager.services import FileWriter
from Domain.reporting import ReportRow, build_report_rows
from Domain.results import ExternalUpdateResult
from UseCase.external_updates import ExternalUpdater
from DataManager.summary import create_summary_writer
from examples._output import example_output


def show_update(stage: str, result: ExternalUpdateResult):
    """ 外部反映の戻り値から、成功先と失敗理由を表示する。
    """
    print(f"{stage}の外部反映 → 成功先 {', '.join(result.succeeded_targets) or 'なし'}")
    for failure in result.failures:
        print(f"  失敗先 {failure.target}｜{failure.error}")


def run(output_directory: Path, *, include_excel: bool = False):
    """ 実ファイルを残し、各段階の保存内容を読んで確認できるようにする。
    """
    # 例の再実行で以前の結果を壊さない。利用者が新しい保存先を選ぶ。
    output_directory.mkdir(parents=True, exist_ok=False)
    if Storage.find(output_directory) is None:
        Storage.initialize(output_directory)
    source_repository = ObjectRepository[dict[str, Any]](model=dict, base_directory=output_directory)
    source_repository.save(
        "legacy.json",
        {
            "version": 2,
            "threashold": 100,
            "operator_note": "以前は使用していたので維持",
            "draft_flag": "未使用なので廃止",
        },
    )

    # 旧設定を現在の加工入力へ揃えて処理し、初回の設定・測定結果を解析フォルダへ保存する。
    analysis = AnalysisWorkspace(output_directory / "analysis")
    processing, retained_values = load_processing_presets(
        (output_directory / "legacy.json").resolve(),
        [80, 120, 150],
    )
    print(f"旧設定を変換 → しきい値 {processing.threshold:g}、維持項目 {retained_values}")
    presets = process_data(processing)
    analysis.save_initial(presets, retained_values=retained_values)

    # 初回保存した内容を読み直し、加工結果がファイルに反映されたことを確かめる。
    initial = analysis.load()
    assert initial == presets
    print(f"初回保存を再読 → しきい値 {initial.threshold:g}、測定値 {[row.value for row in initial.measurements]}")

    # 本体の保存後に集約先を更新する。外部反映だけ失敗した場合は、加工をやり直さず再反映する。
    summary_directory = output_directory / "latest_status"
    external_updates = ExternalUpdater(
        analysis,
        targets={
            "summary": create_summary_writer(summary_directory),
        },
    )
    show_update("初回保存後", external_updates.refresh())

    # 再読した解析用Presetsを編集し、設定ファイルだけを更新する。
    # 測定JSONLの保存前後の内容を比較し、設定だけが更新されたことを確かめる。
    measurement_path = analysis.directory / AnalysisLayout().measurements
    original_measurements = measurement_path.read_bytes()
    with analysis.edit() as presets:
        presets.threshold = 110
        analysis.save_settings(presets, overwrite=True)

        # 旧形式は別の保存先へ出す。gainはV2にないためdowncastで除外される。
        analysis.export_settings("settings_v2.json", presets, target_version=2)
        show_update("条件変更後", external_updates.refresh(presets=presets))

    # 編集終了後の設定と互換出力を読み、測定JSONLの内容は初回保存時と一致するか確かめる。
    latest = analysis.load()
    compatibility = source_repository.load(analysis.directory / "settings_v2.json")
    assert latest.threshold == 110
    assert compatibility["threashold"] == latest.threshold and compatibility["version"] == 2
    assert measurement_path.read_bytes() == original_measurements
    print(f"保存後に再読 → しきい値 {latest.threshold:g}、互換出力 V{compatibility['version']}、測定JSONLの内容は初回と同じ")

    # ボタンを押したときもこの呼び出しを使う。解析処理を再実行しない。
    # 最新情報は同じ保存先を更新するため、繰り返してもファイルは増えない。
    retry = external_updates.refresh()
    show_update("再実行", retry)
    if "summary" in retry.succeeded_targets:
        summary_path, = summary_directory.glob("*.json")
        summaries = ObjectRepository[dict[str, Any]](model=dict, base_directory=summary_directory)
        summary = summaries.load(summary_path)
        assert summary["threshold"] == latest.threshold
        assert summary["measurement_count"] == len(latest.measurements)
        print(f"集約JSONを再読 → 1ファイル、しきい値 {summary['threshold']:g}、測定 {summary['measurement_count']} 件")

    # 再読した解析データから明細を組み立て、選んだ形式の出力担当へ渡す。
    rows = build_report_rows([latest])
    if include_excel:
        from DataManager.Excel.adapter import build_voltage_excel

    report_repository = ReportRepository(
        output_directory / "reports",
        excel_writer=build_voltage_excel if include_excel else None,
    )
    reports = FileWriter(repository=report_repository, path="summary.csv")
    reports.save(rows)
    reports.save_as("summary.jsonl", rows)
    if include_excel:
        reports.save_as("summary.xlsx", rows)

    # CSVとJSONLを別々に再読し、同じ明細が保存されたことを値で確かめる。
    saved_reports = RowsRepository(model=ReportRow, base_directory=output_directory / "reports")
    assert saved_reports.load("summary.csv") == saved_reports.load("summary.jsonl") == rows
    print(f"帳票を再読 → CSVとJSONLで {len(rows)} 件が一致、しきい値超過 {sum(row.exceeds_threshold for row in rows)} 件")
    if include_excel:
        print("Excel帳票も出力しました。")
    print(f"出力先: {output_directory.resolve()}")


def main():
    parser = argparse.ArgumentParser(description="加工・条件変更・外部反映・帳票の結果確認")
    parser.add_argument("output_directory", type=Path, nargs="?", help="結果を残す出力先")
    parser.add_argument("--excel", action="store_true", help="同梱のDataManager.Excelで出力する")
    arguments = parser.parse_args()

    with example_output(arguments.output_directory) as directory:
        run(directory, include_excel=arguments.excel)


if __name__ == "__main__":
    main()
