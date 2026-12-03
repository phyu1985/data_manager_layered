""" 架空の測定データで、rich_print の表示形式を見比べる。
"""
import logging
import sys

import numpy as np
from pydantic import BaseModel

from tools import rich as rich_print


class Measurement(BaseModel):
    """ 測定名と値を表示するためのサンプルモデル。
    """

    name: str
    value: float
    unit: str


class Report(BaseModel):
    """ 入れ子のモデルと、値がない項目の見え方を確認する。
    """

    device: str
    peak: Measurement
    comment: str | None = None


def main():
    report = Report(
        device="測定器 A",
        peak=Measurement(name="最大値", value=12.345, unit="V"),
    )
    waveform = np.linspace(0.0, 1.0, 24).reshape(4, 6)

    # 入れ子は字下げして表示し、長いリストと配列は表示範囲を絞る。
    print("入れ子と配列")
    rich_print.print(
        data={
            "report": report,
            "channels": ["CH1", "CH2", "CH3", "CH4", "CH5"],
            "waveform": waveform,
        },
        max_list_length=3,
        array_threshold=12,
        array_edgeitems=1,
        array_precision=3,
    )

    # 同じ一覧を使うと、字下げ表示と1行表示の違いを見比べられる。
    measurements = [
        report.peak,
        Measurement(name="最小値", value=-0.25, unit="V"),
    ]
    rows = [{"channel": "CH1", "values": waveform[:2, :3]}]
    print("\n一覧の字下げ表示")
    rich_print.print(measurements=measurements, rows=rows, expand_all=True)
    rich_print.print()
    print("\n一覧の1行表示")
    rich_print.print(measurements=measurements, expand_all=False)
    rich_print.print(rows=rows, expand_all=False)

    print("\nモデルの表")
    rich_print.print(report=report, model_style="table", declared_type=True)

    # ログには整形済みの文字列を渡す。ログ見出しと混ざらないよう1行で表示する。
    print("\nログへの出力")
    logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger(__name__).info("%s", rich_print.format_message(peak=report.peak, expand_all=False))

    # 組み込みの print を使う例。出力に失敗しても、差し替えの適用範囲はここまで。
    print("\n組み込み print の一時切り替え")
    rich_print.install(rich_print.PrintOptions(show_function=True, expand_all=False))
    try:
        print(report.peak)
    finally:
        rich_print.uninstall()


if __name__ == "__main__":
    main()
