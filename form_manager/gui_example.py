""" FormModelの入力・依存更新・DTO反映を、一つのPySide6画面で確認する例。

サンプル固有の画面であり、候補判定はFormModelに任せる。
画面側が持つのは部品への参照だけで、編集値を別モデルへ複製しない。
"""
import json
from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

if __package__:
    from form_manager.form_model import FormModel
else:
    from form_model import FormModel


_FIELD_LABELS = {
    "address.continent": "大陸",
    "address.country": "国",
    "profile.department": "部署",
    "profile.memo": "メモ",
    "run_decision": "実行するか",
}


class FormExampleWindow(QWidget):
    """ 入力をFormModelへ渡し、候補と現在値を表示し直すサンプル画面。

    初期状態へ戻す方法は呼出側に任せ、この画面では渡されたresetだけを呼ぶ。
    """

    def __init__(self, form: FormModel, *, reset: Callable[[], None]):
        super().__init__()
        self._form = form
        self._reset_form = reset
        self._choices: dict[str, QComboBox] = {}
        self._text_fields: dict[str, QLineEdit] = {}

        self.setWindowTitle("Form Manager：候補と編集値の連動")
        self.resize(900, 460)
        explanation = QLabel(
            "大陸 → 国 → 部署の順に選ぶと、候補が変わる。\n"
            "europe → フランスでは部署が選択不可になる。メモも含め、入力結果を右側で確認できる。"
        )
        explanation.setWordWrap(True)

        # DTOで選択欄と自由入力を区別し、入力だけをform_setへ接続する。
        # 初回表示や再描画で、画面からモデルへ値を送り返さない。
        editor_group = QGroupBox("入力する")
        editor = QFormLayout(editor_group)
        for field in form.form_dto()["fields"]:
            path = str(field["name"])
            if field["choices"] is None:
                text_field = QLineEdit()
                text_field.textEdited.connect(lambda text, path=path: self._set_value(path, text))
                self._text_fields[path] = text_field
                editor.addRow(_FIELD_LABELS.get(path, path), text_field)
            else:
                combo = QComboBox()
                combo.activated.connect(lambda index, path=path: self._select_value(path, index))
                self._choices[path] = combo
                editor.addRow(_FIELD_LABELS.get(path, path), combo)

        model_group = QGroupBox("同じモデルの現在値（JSON表示）")
        self._model_text = QPlainTextEdit()
        self._model_text.setReadOnly(True)
        self._model_text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        model_layout = QVBoxLayout(model_group)
        model_layout.addWidget(self._model_text)
        panels = QHBoxLayout()
        panels.addWidget(editor_group, 1)
        panels.addWidget(model_group, 1)

        reset_button = QPushButton("初期値へ戻す")
        reset_button.clicked.connect(self._reset)
        self._status = QLabel("初期値を表示中。入力はメモリ上のモデルへ反映し、ファイルには保存しない。")
        self._status.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(explanation)
        layout.addLayout(panels, 1)
        layout.addWidget(reset_button)
        layout.addWidget(self._status)
        self._refresh()

    def _select_value(self, path: str, index: int):
        """ 表示ラベルではなく、選択肢に紐付けた外部コードを入力する。
        """
        self._set_value(path, self._choices[path].itemData(index))

    def _set_value(self, path: str, value: object):
        """ 一項目を反映し、依存先を含めた現在の状態を再表示する。
        """
        try:
            self._form.form_set(path, value)
            self._status.setText(f"「{_FIELD_LABELS.get(path, path)}」を反映した。候補と現在値を再表示している。")
        except ValueError as error:
            self._status.setText(f"入力を確認してください：{error}")

        # 候補外となった値のクリアもモデル側で完了している。画面は結果を読むだけである。
        self._refresh()

    def _reset(self):
        """ 起動時の値を、現在のモデルの実体へ適用する。
        """
        try:
            self._reset_form()
            self._status.setText("同じモデルへ初期値を適用した。ファイルへの保存は行っていない。")
        except ValueError as error:
            self._status.setText(f"初期値の適用に失敗した：{error}")
        self._refresh()

    def _refresh(self):
        """ DTOで部品を更新し、編集値の正本からJSON表示を作る。
        """
        for field in self._form.form_dto()["fields"]:
            path = str(field["name"])
            value = field["value"]
            if path in self._text_fields:
                text_field = self._text_fields[path]
                text = "" if value is None else str(value)
                # 入力途中の同じ文字列を書き直さず、カーソル位置を保つ。
                if text_field.text() != text:
                    text_field.setText(text)
                text_field.setEnabled(not field["disabled"])
                continue

            combo = self._choices[path]
            with QSignalBlocker(combo):
                combo.clear()
                combo.addItem("（未選択）", None)
                for choice in field["choices"]:
                    combo.addItem(choice["label"], choice["value"])
                index = combo.findData(value)
                if index < 0:
                    # 非Enumの静的候補では、候補外の既存値をモデルが保持する場合がある。
                    # 画面だけを未選択にせず、実際に保持している値だと分かる表示にする。
                    combo.addItem(f"{value}（保持値・現在の候補外）", value)
                    index = combo.count() - 1
                combo.setCurrentIndex(index)
                combo.setEnabled(not field["disabled"])

        self._model_text.setPlainText(json.dumps(self._form.model_dump(mode="json"), ensure_ascii=False, indent=2))


def run_gui(form: FormModel, *, reset: Callable[[], None]) -> int:
    """ example.pyで組み立てたモデルを使い、サンプル画面の終了を待つ。
    """
    application = QApplication([])
    window = FormExampleWindow(form, reset=reset)
    window.show()
    return application.exec()
