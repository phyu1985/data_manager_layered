""" 架空の旧A配置から新配置へ移し、解析結果だけを更新する実行例。
"""
import argparse
from pathlib import Path
import numpy as np
from DataManager import Storage
from examples.analysis_bundle.files import AnalysisFiles
from examples.analysis_bundle.models import Annotation, History, Layout, Presets, Result, Segment
from examples._output import example_output


def run(root: Path):
    root.mkdir(parents=True, exist_ok=False)
    storage = Storage.initialize(root)

    # ファイル名・保存版・圧縮だけを配置として切り替える。同じPresetsの処理を複製しない。
    legacy = Layout(signal="raw.npz", settings="config.json", settings_version=0, compress_signal=False)
    current = Layout()
    presets = Presets(
        signal=np.zeros((4096, 2), dtype=np.float32),
        threshold=5,
        gain=1,
        sample_rate=1000,
        channel_names=["A", "B"],
        channel_positions=[0, 1],
        segments=[Segment(start=0, stop=512)],
        offset=0,
        scale=1,
        annotations=[Annotation(sample=0, text="check")],
        results=[],
        history=[],
    )
    source = root / "source_A"

    # 旧配置の人工データを初回保存する。commit_guardにはメソッドを渡し、Filesが各Repositoryへつなぐ。
    # 保存時にRepositoryが対象ファイルごとに呼び出す。保存済みのbytesは後で比較できるよう控える。
    with storage.edit(source) as handle:
        AnalysisFiles(source, layout=legacy, commit_guard=handle.commit_guard).save_initial(presets)
    before = {name: (source / name).read_bytes() for name in legacy.files}

    # 旧版の意味はRepositoryで現在モデルへ揃え、Filesが一つの平坦なPresetsへ集める。
    reader = AnalysisFiles(source, layout=legacy, read_only=True)
    restored = reader.load()
    np.testing.assert_array_equal(restored.signal, presets.signal)
    try:
        reader.save_results([])
    except PermissionError:
        pass
    else:
        raise AssertionError("旧フォルダへ保存してはいけません")

    # 移行先へ初回の8ファイルを揃え、結果・履歴以外のファイルを比較用に控える。
    destination = root / "current"
    with storage.edit(destination) as handle:
        files = AnalysisFiles(destination, layout=current, commit_guard=handle.commit_guard)
        files.save_initial(restored)
        unchanged = {name: (destination / name).read_bytes() for name in current.files if name not in (current.results, current.history)}
        values = files.load()

        # 解析で変わった結果と履歴だけを保存する。設定や配列まで毎回書き直さない。
        results = [Result(index=0, score=float(values.signal.max()) + values.threshold)]
        files.save_results(results, overwrite=True)
        files.save_history([History(run=1, label="checked")], overwrite=True)
        assert files.load().results == results
        assert all((destination / name).read_bytes() == raw for name, raw in unchanged.items())

    # 編集期間が終わったら、旧データの不変・変更対象の限定・新配置の圧縮効果を確認する。
    assert all((source / name).read_bytes() == raw for name, raw in before.items())
    assert (destination / current.signal).stat().st_size < (source / legacy.signal).stat().st_size
    print("8-file analysis bundle:", root.resolve())


def main():
    parser = argparse.ArgumentParser(description="配列を含む8ファイルの解析一式")
    parser.add_argument("output", type=Path, nargs="?", help="結果を残す出力先")
    with example_output(parser.parse_args().output) as root:
        run(root)


if __name__ == "__main__":
    main()
