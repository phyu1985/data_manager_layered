""" モデルとルールを組み立て、PySide6画面で編集するサンプル。

通常実行では画面を開く。--consoleを付けると従来のコンソール例を実行する。
"""
import argparse
from enum import StrEnum
from pathlib import Path
from pprint import pprint

from pydantic import BaseModel, Field

if __package__:
    from form_manager.form_model import FormModel
    from form_manager.loader import apply_defaults, load_defaults, load_rules_and_defaults
else:
    from form_model import FormModel
    from loader import apply_defaults, load_defaults, load_rules_and_defaults


class Continent(StrEnum):
    ASIA = 'asia'
    AMERICA = 'america'
    EUROPE = 'europe'


class Country(StrEnum):
    JP = 'jp'
    US = 'us'
    FR = 'fr'
    CN = 'cn'

    @property
    def label(self) -> str:
        # 実際のアプリでは既存の翻訳処理を使用する。
        return {'jp': '日本', 'us': '米国', 'fr': 'フランス', 'cn': '中国'}[self.value]


class ExecuteOption(StrEnum):
    RUN = 'run'
    SKIP = 'skip'

    @property
    def label(self) -> str:
        return '実行する' if self is self.RUN else '実行しない'


class Address(BaseModel):
    """ 住所の編集値。候補ルールは保持せず、AppFormの子として共有する。
    """

    continent: Continent | None = None
    country: Country | None = None


class Profile(BaseModel):
    """ 部署と自由入力の編集値。ルール設定モデルとは別の実データである。
    """

    department: str | None = None
    memo: str = ''


class AppForm(FormModel):
    """ 住所とプロフィールを一画面で編集する入口。子モデルを作り直さず操作する。
    """

    address: Address = Field(default_factory=Address)
    profile: Profile = Field(default_factory=Profile)
    run_decision: ExecuteOption | None = None


class OtherSettings(BaseModel):
    """ 候補制御が不要な通常の設定。FormModelを継承せず初期値だけを利用する。
    """

    timeout: int = 30


CONFIG_DIR = Path(__file__).parent / 'config'


def create_form() -> AppForm:
    """ 初回起動時のフォームを組み立てる。
    """
    form = AppForm()
    engine, defaults = load_rules_and_defaults(
        root_model=form,
        rules_path=CONFIG_DIR / "forms.rules.yaml",
        defaults_path=CONFIG_DIR / "forms.defaults.yaml",
    )
    # 外部から取得した候補を条件別に登録する。
    engine.inject_static_choices_many(target='profile.department', entries=[
        ({'address.country': 'jp'}, ['sales', 'support']),
        ({'address.country': 'us'}, ['support', 'admin']),
    ])
    form.attach_rules(engine)
    apply_defaults(root_model=form, defaults=defaults)
    return form


def run_console_example():
    """ 画面を使わず、候補・複数入力・通常モデルへの初期値適用を確認する。
    """
    form = create_form()
    pprint(form.form_dto())
    # Viewから受け取ったコードを入力する。親子順は内部で解決する。
    form.form_update({'profile.department': 'admin', 'address.country': 'us', 'address.continent': 'america'})
    # フォームが保持する子モデルへ入力が反映されるため、DTOからの再変換は不要。
    assert form.address.country is Country.US
    assert form.profile.department == 'admin'
    pprint(form.model_dump(mode='json'))
    settings = OtherSettings()
    defaults = load_defaults(root_model=settings, defaults_path=CONFIG_DIR / "forms.defaults.yaml")
    apply_defaults(root_model=settings, defaults=defaults)
    print(settings)


def main():
    """ 起動方法を選び、画面とモデルを接続する。
    """
    parser = argparse.ArgumentParser(description="Form Managerの画面サンプル")
    parser.add_argument("--console", action="store_true", help="画面を開かず、従来のコンソール例を実行する")
    arguments = parser.parse_args()
    if arguments.console:
        run_console_example()
        return

    # コンソール利用・モデルのimport時にはPySide6を要求しない。
    if __package__:
        from form_manager.gui_example import run_gui
    else:
        from gui_example import run_gui

    form = create_form()
    # YAMLで省略されたメモ等も含め、画面を開いた時点の全項目をリセット用に控える。
    initial_values = {field["name"]: field["value"] for field in form.form_dto()["fields"]}
    # 画面へ同じモデルと初期状態へ戻す操作を渡す。設定ファイルの読込は画面へ持ち込まない。
    exit_code = run_gui(form, reset=lambda: form.form_update(initial_values))
    raise SystemExit(exit_code)


if __name__ == '__main__':
    main()
