# 出力見本

実行例から生成した人工データです。実行時はoutputsなど別の保存先へ書き、この見本は変更しません。すべての実行例の出力を収録しているわけではありません。

| 見ること | フォルダ |
|---|---|
| 加工・解析・帳票 | demo-csv / demo-jsonl / demo-xlsx |
| Excelのコード方式・テンプレート方式 | excel |
| 一覧とメタ、部分読み込み | metadata / hdf5_rows / repository_interfaces |
| 版変換・維持項目 | versioned_object / versioned_rows / versioned_codecs / retained_values |
| 旧版キーと再出力 | version_key_names / number_count_csv |
| YAML一覧とV2 / V3の互換 | yaml_rows |
| 7〜8ファイルの構成と画面間の状態 | analysis_bundle / application_sessions |
| 配列と波形 | array_waveform |

versioned_files/yamlではtemplatesとdataを分けています。設定の現在版はV4です。旧入力v3.jsonは生成指示をTrueへ補完し、現在のsettings.yamlではFalseを保持します。

管理用のロック・所有者情報は含めません。compat/latest_status/example_status.jsonの機械依存の絶対パスは相対表記へ置換しています。独自形式とExcelの入力も人工データです。

作り直すコマンドは[実行例一覧](../docs/EXAMPLE_CLASS_MAP.md)、書式は[形式一覧](../docs/FORMATS.md)を参照してください。
