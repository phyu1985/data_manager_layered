""" 二対象の読込・選択・逐次加工だけを操作する、小さなPySide6の実行例。
"""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from UseCase.batch_preparation import BatchPreparationUseCase
from UseCase.sample_preparation import prepare_simple_batch_sample
from UseCase.storage import find_storage_root


class BatchPreparationWindow(QWidget):
    """ 読込・選択・一件の実行をボタンへ対応付け、計算と保存はUseCaseへ委譲する。
    """

    def __init__(self, directory: Path):
        super().__init__()
        settings = prepare_simple_batch_sample(directory)
        self._batch = BatchPreparationUseCase(settings)
        self._targets = tuple(settings.datasets_directory / name for name in ("sample01", "sample02"))
        self._checks: dict[Path, QCheckBox] = {}
        self._pending: list[Path] = []

        self.setWindowTitle("逐次加工の基本：読込 → 選択 → 保存")
        self.resize(850, 300)
        self._load_button = QPushButton("1. 一覧を読む")
        self._select_button = QPushButton("2. 対象を決める")
        self._next_button = QPushButton("3. 次の一件を加工して保存")
        self._load_button.clicked.connect(self._load)
        self._select_button.clicked.connect(self._select)
        self._next_button.clicked.connect(self._process_next)
        self._select_button.setEnabled(False)
        self._next_button.setEnabled(False)

        # 表は編集値の入力には使わず、読んだ値と保存結果の変化だけを見せる。
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(("加工する", "対象", "入力値", "加工後の値", "状態", "保存ファイル"))
        self._table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().hide()
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.horizontalHeader().setStretchLastSection(True)
        self._status = QLabel("「1. 一覧を読む」から始める。まだデータは読み込んでいない。")
        self._status.setWordWrap(True)

        buttons = QHBoxLayout()
        for button in (self._load_button, self._select_button, self._next_button):
            buttons.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("加工は「各入力値 − 先頭の入力値」。保存するのは加工結果だけ。"))
        layout.addLayout(buttons)
        layout.addWidget(self._table)
        layout.addWidget(self._status)
        location = QLabel(f"架空データの保存先：{directory}")
        location.setWordWrap(True)
        layout.addWidget(location)

    def _load(self):
        # 同じFilesで二対象を読み、対象ごとのSessionをUseCaseに保持させる。ここでは加工しない。
        try:
            self._batch.load(self._targets)
        except (OSError, ValueError) as error:
            self._status.setText(f"読込に失敗：{error}")
            return

        self._pending = []
        self._checks.clear()
        self._table.setRowCount(0)
        self._table.setRowCount(len(self._batch.sessions))
        for row, session in enumerate(self._batch.sessions):
            check = QCheckBox()
            check.setAccessibleName(f"{session.directory.name}を加工する")
            check.setChecked(session.measurements is None)
            check.setEnabled(session.measurements is None)
            self._checks[session.directory] = check
            self._table.setCellWidget(row, 0, check)
        self._show_results()
        self._select_button.setEnabled(True)
        self._next_button.setEnabled(False)
        self._status.setText("二件を読み込んだ。加工する対象にチェックを付け、「2. 対象を決める」を押す。")

    def _select(self):
        # 選択は読み込んだ属性だけで行う。同じ条件が処理直前の再読にも使われる。
        checked = {path for path, check in self._checks.items() if check.isChecked()}
        self._pending = list(self._batch.select(
            lambda session: session.directory in checked and session.measurements is None,
        ))
        if not self._pending:
            self._status.setText("未加工の対象を一件以上選ぶ。保存済みの対象は再加工しない。")
            return

        for check in self._checks.values():
            check.setEnabled(False)
        self._load_button.setEnabled(False)
        self._select_button.setEnabled(False)
        self._next_button.setEnabled(True)
        self._status.setText(f"{len(self._pending)}件を選択した。まだ加工・保存はしていない。「3」で一件ずつ進める。")

    def _process_next(self):
        if not self._pending:
            return

        # 一押しで一対象だけを処理する。再読・Presets生成・加工・差分保存は既存UseCaseが行う。
        target = self._pending.pop(0)
        result = self._batch.process(target)
        self._show_results()
        labels = {"processed": "保存済み", "skipped": "スキップ", "failed": "失敗"}
        detail = result.reason or ", ".join(result.saved_files) or "変更なし"
        self._status.setText(f"{target.name}：{labels[result.status]}（{detail}）。残り{len(self._pending)}件。")
        if not self._pending:
            self._next_button.setEnabled(False)
            self._load_button.setEnabled(True)
            self._status.setText(self._status.text() + " 「1」で保存した値を読み直せる。")

    def _show_results(self):
        # 成功後の値はSessionから、保存した名前と失敗理由は処理結果から表示する。
        results = {result.directory: result for result in self._batch.results}
        for row, session in enumerate(self._batch.sessions):
            result = results.get(session.directory)
            output = "未作成" if session.measurements is None else ", ".join(
                f"{item.value:g}" for item in session.measurements
            )
            status = "未加工" if session.measurements is None else "保存済み"
            if result is not None:
                status = {"processed": "保存済み", "skipped": "スキップ", "failed": "失敗"}[result.status]
            values = (
                session.directory.name,
                ", ".join(f"{item.value:g}" for item in session.readings),
                output,
                status,
                ", ".join(result.saved_files) if result is not None else "",
            )
            for column, value in enumerate(values, start=1):
                self._table.setItem(row, column, QTableWidgetItem(value))


def main():
    """ 新規の架空データだけで実行し、出力先省略時はウィンドウ終了後に片付ける。
    """
    parser = argparse.ArgumentParser(description="二件だけで確認する逐次加工の基本")
    parser.add_argument("directory", type=Path, nargs="?", help="結果を残す新規出力先")
    arguments = parser.parse_args()

    with ExitStack() as stack:
        directory = arguments.directory
        if directory is None:
            directory = Path(stack.enter_context(TemporaryDirectory(prefix="dml-"))) / "batch"
        directory = directory.resolve()
        if directory.exists() or find_storage_root(directory.parent) is not None:
            parser.error("既存の保存領域外にある、新規の出力先を指定してください")
        app = QApplication([])
        window = BatchPreparationWindow(directory)
        window.show()
        raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
