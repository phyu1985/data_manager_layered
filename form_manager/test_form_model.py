""" 主要な候補制御と初期値の回帰テスト。 """
import unittest
from graphlib import CycleError
from example import create_form, Country, OtherSettings, CONFIG_DIR
from loader import apply_defaults, load_defaults


class FormTests(unittest.TestCase):
    def test_defaults_and_labels(self) -> None:
        form = create_form()
        self.assertIs(form.address.country, Country.JP)
        self.assertEqual(form.profile.department, 'sales')
        choices = form.form_choices('address.country')
        assert choices is not None
        self.assertEqual(choices[0]['label'], '日本')

    def test_preserve_and_clear(self) -> None:
        form = create_form()
        form.form_set('profile.memo', 'memo')
        self.assertEqual(form.profile.department, 'sales')
        form.form_set('address.continent', 'europe')
        self.assertIsNone(form.address.country)
        self.assertIsNone(form.profile.department)
        self.assertEqual(form.form_choices('profile.department'), [])

    def test_multiple_updates(self) -> None:
        form = create_form()
        form.form_update({'profile.department': 'admin', 'address.country': 'us', 'address.continent': 'america'})
        self.assertIs(form.address.country, Country.US)
        self.assertEqual(form.profile.department, 'admin')

    def test_invalid_choice(self) -> None:
        form = create_form()
        with self.assertRaises(ValueError):
            form.form_set('address.country', 'fr')
        self.assertIs(form.address.country, Country.JP)

    def test_cycle(self) -> None:
        form = create_form()
        engine = form._engine
        assert engine is not None
        with self.assertRaises(CycleError):
            engine.inject_static_choices(target='address.continent', choices=['asia'], when={'profile.department': 'sales'})
        self.assertFalse(engine.has_static_rules('address.continent'))

    def test_other_model_defaults(self) -> None:
        model = OtherSettings()
        defaults = load_defaults(root_model=model, defaults_path=CONFIG_DIR / 'forms.defaults.yaml')
        apply_defaults(root_model=model, defaults=defaults)
        self.assertEqual(model.timeout, 60)


if __name__ == '__main__':
    unittest.main()
