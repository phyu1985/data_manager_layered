""" CSVの桁区切り付き整数を、対象のモデルフィールドで変換する架空例。
"""
import re

from pydantic import BaseModel, field_validator

from DataManager import CsvSerializer
from DataManager.model_conversion import ModelBinding


class Record(BaseModel):
    """ amountには整数と、正しく桁区切りされた整数文字列を受け付ける。
    """

    amount: int

    @field_validator("amount", mode="before")
    @classmethod
    def parse_amount(cls, value: object) -> object:
        if isinstance(value, str) and re.fullmatch(r"[+-]?[0-9]{1,3}(?:,[0-9]{3})+", value):
            return int(value.replace(",", ""))
        return value


def main():
    # カンマ区切りCSVでは値のカンマを引用し、1セルとしてモデルに渡す。
    text = 'amount\n"18,296,325"\n18296325\n'
    records = CsvSerializer().loads(text, ModelBinding(Record))
    assert records == [Record(amount=18296325), Record(amount=18296325)]
    for record in records:
        print(record.amount)


if __name__ == "__main__":
    main()
