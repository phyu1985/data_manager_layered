""" 架空の旧A配置から新配置へ移し、解析結果だけを更新する実行例。
"""
import argparse
from pathlib import Path
import numpy as np
from DataManager import Storage
from examples.analysis_bundle.files import AnalysisFiles
from examples.analysis_bundle.models import Annotation, History, Layout, Presets, Result, Segment


def main():
    parser = argparse.ArgumentParser(description="配列を含む8ファイルの解析一式")
    parser.add_argument("output", type=Path)
    root = parser.parse_args().output
    root.mkdir(parents=True, exist_ok=False)
    storage = Storage.initialize(root)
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
    with storage.edit(source) as session:
        AnalysisFiles(source, layout=legacy, commit_guard=session.commit_guard).save_initial(presets)
    before = {name: (source / name).read_bytes() for name in legacy.files}
    reader = AnalysisFiles(source, layout=legacy, read_only=True)
    restored = reader.load()
    np.testing.assert_array_equal(restored.signal, presets.signal)
    try:
        reader.save_results([])
    except PermissionError:
        pass
    else:
        raise AssertionError("旧フォルダへ保存してはいけません")

    destination = root / "current"
    with storage.edit(destination) as session:
        files = AnalysisFiles(destination, layout=current, commit_guard=session.commit_guard)
        files.save_initial(restored)
        unchanged = {name: (destination / name).read_bytes() for name in current.files if name not in (current.results, current.history)}
        values = files.load()
        results = [Result(index=0, score=float(values.signal.max()) + values.threshold)]
        files.save_results(results, overwrite=True)
        files.save_history([History(run=1, label="checked")], overwrite=True)
        assert files.load().results == results
        assert all((destination / name).read_bytes() == raw for name, raw in unchanged.items())
    assert all((source / name).read_bytes() == raw for name, raw in before.items())
    assert (destination / current.signal).stat().st_size < (source / legacy.signal).stat().st_size
    print("8-file analysis bundle:", root.resolve())


if __name__ == "__main__":
    main()
