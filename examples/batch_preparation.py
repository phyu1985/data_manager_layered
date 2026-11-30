""" 四つの人工データを一覧で読み、選択・加工・保存・スキップ・失敗を確認する。
"""
import argparse
from pathlib import Path

from UseCase.batch_preparation import BatchPreparationUseCase
from UseCase.sample_preparation import disable_sample_output, prepare_batch_sample as create_sample
from examples._output import example_output


def sample(directory: Path):
    """ 一つのUseCaseを画面の一覧操作に使い、対象の処理結果を順に受け取る。
    """
    settings = create_sample(directory)
    directories = [settings.datasets_directory / name for name in ("ready", "invalid", "changed", "excluded")]

    # 一覧画面の寿命で一つのUseCaseを保持する。内部のFilesも対象の切替えでは作り直さない。
    batch = BatchPreparationUseCase(settings)

    batch.load(directories)
    print("読込済み:", [session.directory.name for session in batch.sessions])
    batch.select(lambda session: session.measurements is None and session.settings.generate_output)
    print("選択済み:", [target.name for target in batch.selected])

    # 一覧表示後に別操作が設定を変更した状況を作る。処理前の再読で選択条件の変化を検出する。
    disable_sample_output(settings, directories[2])

    # 一対象ずつ処理して結果を受け取る。失敗・スキップがあっても、次の対象へ進める。
    for target in batch.selected:
        result = batch.process(target)
        print(target.name, result.status, result.saved_files, result.reason or "")

    # 保存した対象だけに結果ファイルができ、失敗・対象外のデータには作らないことを確認する。
    assert [result.status for result in batch.results] == ["processed", "failed", "skipped"]
    assert batch.results[0].saved_files == ("measurements.jsonl",)
    assert len(batch.sessions) == 4
    for name in ("invalid", "changed", "excluded"):
        assert not (settings.datasets_directory / name / "measurements.jsonl").exists()

    batch.load(directories)

    # 再読後のSessionで保存内容を確認する。一覧の再読では前の選択・進捗を引き継がない。
    ready = next(session for session in batch.sessions if session.directory.name == "ready")
    assert ready.measurements is not None
    assert [row.value for row in ready.measurements] == [0, 12, 30]
    assert batch.selected == ()
    print("再読後:", [(session.directory.name, session.measurements is not None) for session in batch.sessions])
    print("保存したreadyの測定値:", [row.value for row in ready.measurements])
    assert not list((directory / "application_control" / "editors").glob("*.json"))
    print("失敗・スキップ・選択外の測定ファイルは未作成。編集権も解放済みです")


def main():
    parser = argparse.ArgumentParser(
        description="一覧のSessionを保持し、対象を選んで逐次加工",
        epilog="正常な二件で基本を画面で確認する場合：python -m View.batch_preparation",
    )
    parser.add_argument("directory", type=Path, nargs="?", help="結果を残す新規出力先")
    arguments = parser.parse_args()
    with example_output(arguments.directory) as directory:
        if directory.exists():
            parser.error("未作成の出力先を指定してください")
        sample(directory.resolve())


if __name__ == "__main__":
    main()
