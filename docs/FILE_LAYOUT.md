# フォルダと主な実装

```text
data_manager_layered/
├─ main.py                    Viewを起動
├─ View/                      表示・模擬画面・保守CLI
├─ UseCase/                   加工解析の手順、編集管理、AppContext
├─ Domain/                    設定・行モデル、Presets、計算、帳票明細
├─ DataManager/
│  ├─ repositories.py         Object / Rowsのファイル操作
│  ├─ binary_repository.py    バイナリI/O
│  ├─ file_io.py / storage.py 一時ファイル、共有編集権、ガード清掃
│  ├─ versioning.py           版判定と隣接版castの呼出
│  ├─ *_models.py            現在モデルとcast用辞書のcodec
│  ├─ serializers/           各形式と専用options
│  ├─ analysis_files.py       本体の設定・測定一式
│  ├─ analysis_layout.py      ファイル配置と保存版
│  ├─ preparation/           模擬例のSession / Files
│  ├─ application_settings.py 起動設定
│  ├─ accounts.py             利用者一覧
│  └─ Excel/                  帳票定義、配置、描画、テンプレート
├─ examples/                  個別の実行例と合成入力
├─ sample_data/               全工程の入力例
├─ sample_outputs/            データ出力見本
├─ tests/ / typecheck/        動作と型の確認
├─ tools/                     負の型テスト・配布物の検証
├─ docs/                      現行説明
└─ reference/                 過去コード・資料の保管
```

| 調べること | 起点 |
|---|---|
| モデルから形式へ変換 | [model_conversion.py](../DataManager/model_conversion.py)、[serializers](../DataManager/serializers) |
| 版付きObject / Rows / 波形 | [versioning.py](../DataManager/versioning.py)、[codec契約](../DataManager/version_codecs.py) |
| SessionとFiles | [DataManager/preparation](../DataManager/preparation)、[UseCase/preparation.py](../UseCase/preparation.py) |
| 現行の解析編集 | [UseCase/analysis.py](../UseCase/analysis.py)、[analysis_files.py](../DataManager/analysis_files.py) |
| 帳票出力 | [report_repository.py](../DataManager/report_repository.py)、[Excel](../DataManager/Excel) |
| 実行例を選ぶ | [対応表](EXAMPLE_CLASS_MAP.md) |

DataManager内のservices.py・report_export.pyなどは互換窓口です。新規の呼出はRepository / Filesから始めます。
自作パッケージのインストール、src、sys.path / PYTHONPATHの変更は使いません。
