""" 対象ごとのSessionを一覧で保持し、選んだ対象だけを逐次加工するサンプルUseCase。
"""
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from DataManager.application_settings import ApplicationSettings
from DataManager.errors import SerializationError
from DataManager.preparation.files import PreparationFiles
from DataManager.preparation.session import PreparationSession
from DataManager.storage import EditConflictError, EditRevokedError, EditSession, Storage
from UseCase.preparation import analyze as analyze_session, process as process_session


class BatchPreparationResult(BaseModel):
    """ 一対象の処理結果。選択・進捗用で、加工データのファイルへは保存しない。
    """

    model_config = ConfigDict(frozen=True)

    directory: Path
    status: Literal["processed", "skipped", "failed"]
    saved_files: tuple[str, ...] = ()
    reason: str | None = None


class BatchPreparationUseCase:
    """ 一つのFilesと対象ごとのSessionを保持し、選択・処理・結果表示をつなぐ。

    Session一覧は表示・選択用の読取スナップショット。未保存の手編集は保持しない。
    単独利用では対象ごと、グループ利用では渡された編集権を使う。再読してから処理する。
    並列実行は対象外。
    """

    def __init__(self, settings: ApplicationSettings, *, edit_session: EditSession | None = None):
        """ Filesを一度構成する。画面の選択や処理対象の切替えでは作り直さない。
        """
        self._directory = settings.datasets_directory.resolve()
        self._default_settings = settings.default_settings.model_copy(deep=True)
        self._files = PreparationFiles(self._directory)
        # グループのUseCaseから渡された権利は借りるだけで、このクラスから解放しない。
        self._edit_session = edit_session
        if edit_session is not None and not self._directory.is_relative_to(edit_session.directory):
            raise ValueError("データ領域は編集権を取得したグループの配下にしてください")
        self._sessions: dict[Path, PreparationSession] = {}
        self._selected: tuple[Path, ...] = ()
        self._selection_rule: Callable[[PreparationSession], bool] = lambda session: False
        self._results: dict[Path, BatchPreparationResult] = {}

    @property
    def sessions(self) -> tuple[PreparationSession, ...]:
        """ 一覧画面で参照する値。入力の直接編集は、このサンプルでは行わない。
        """
        return tuple(self._sessions.values())

    @property
    def selected(self) -> tuple[Path, ...]:
        """ 一回ずつprocessへ渡す選択済みのパス。選択順を維持する。
        """
        return self._selected

    @property
    def results(self) -> tuple[BatchPreparationResult, ...]:
        """ 画面の進捗・失敗理由に使う結果。SessionやFilesへ進捗項目を混ぜない。
        """
        return tuple(self._results.values())

    def load(self, directories: Sequence[Path]):
        """ 対象を一括で読み、パスをキーにSessionを保持する。渡された編集権は読込時も確認する。
        """
        # 同じFilesへ対象パスを渡し、フォルダごとの値だけを別々のSessionへ読み込む。
        # 読込途中のエラーでは、以前の一覧を中途半端な新しい一覧に置き換えない。
        if self._edit_session is not None:
            self._edit_session.check()
        sessions: dict[Path, PreparationSession] = {}
        for directory in directories:
            target = self._resolve(directory)
            if target in sessions:
                raise ValueError(f"対象フォルダが重複しています: {target}")
            sessions[target] = self._files.load(target, default_settings=self._default_settings)

        if self._edit_session is not None:
            self._edit_session.check()
        self._sessions = sessions
        self._selected = ()
        self._results = {}

    def select(self, where: Callable[[PreparationSession], bool]) -> tuple[Path, ...]:
        """ 読み込んだ属性で対象を選ぶ。処理直前にも同じ条件を再確認する。
        """
        selected = tuple(directory for directory, session in self._sessions.items() if where(session))
        self._selection_rule = where
        self._selected = selected
        self._results = {}
        return selected

    def _resolve(self, directory: Path) -> Path:
        """ 選択対象を設定済みデータ領域の配下へ限定する。
        """
        target = (self._directory / directory).resolve()
        if target == self._directory or not target.is_relative_to(self._directory):
            raise ValueError("対象はdatasets_directory配下のフォルダにしてください")
        return target

    def refresh(self, directory: Path) -> PreparationSession:
        """ 保存済みの一対象を再読する。info再反映も編集途中のSessionからは作らない。
        """
        target = self._resolve(directory)
        if self._edit_session is not None:
            self._edit_session.check()
        session = self._files.load(target, default_settings=self._default_settings)
        if self._edit_session is not None:
            self._edit_session.check()
        self._sessions[target] = session
        return session

    def process(self, directory: Path) -> BatchPreparationResult:
        """ 選択された一対象を加工する。Presetsの組立てと結果反映は既存処理へ委譲する。
        """
        return self._run(directory, process_session)

    def analyze(self, directory: Path) -> BatchPreparationResult:
        """ 選択された加工済みデータを解析し、同じ保存手順で差分を保存する。
        """
        return self._run(directory, analyze_session)

    def _run(self,
        directory: Path,
        operation: Callable[[PreparationSession], object],
    ) -> BatchPreparationResult:
        """ 編集権・再読・条件確認・保存の手順を、加工と解析で共用する。
        """
        target = self._resolve(directory)
        if target not in self._selected:
            raise ValueError("一覧で選択した対象だけを処理できます")

        try:
            # 1. 単独利用では今回の対象だけ、グループ利用では取得済みの権利で保護する。
            # 一対象用はここで取得し、グループ用は取得済みの権利をそのまま使う。
            # nullcontextは権利を渡すだけなので、ここを抜けてもグループの編集権は解放しない。
            scope = (
                Storage.discover(target).edit(target) if self._edit_session is None
                else nullcontext(self._edit_session)
            )
            with scope as editing:
                editing.check()
                # 2. 一覧表示後に他端末で変わった可能性があるため、処理前に読み直す。
                # 表示用の古いSessionは置き換える。未保存の編集を持つ画面は別の設計が必要。
                session = self._files.load(target, default_settings=self._default_settings)
                editing.check()
                self._sessions[target] = session

                if not self._selection_rule(session):
                    result = BatchPreparationResult(
                        directory=target,
                        status="skipped",
                        reason="再読した値が選択条件を満たさなくなりました",
                    )
                else:
                    # 3. Sessionから独立した加工入力を作り、成功した結果だけSessionへ戻す。
                    updated = session.model_copy(deep=True)
                    # operationはprocess_sessionまたはanalyze_session。
                    # それぞれが用途別Presetsを作り、Domainの計算結果をSessionへ反映する。
                    operation(updated)

                    # 4. 同じFilesへSessionと今回の編集権を渡し、変更したファイルだけ保存する。
                    # Files内に「現在の対象」や「現在の編集権」を書き込まない。
                    saved_files = self._files.save(updated, commit_guard=editing.commit_guard)
                    # 保存が成功した値だけを一覧へ戻し、失敗した編集値を表示用Sessionへ残さない。
                    self._sessions[target] = updated
                    result = BatchPreparationResult(
                        directory=target,
                        status="processed",
                        saved_files=saved_files,
                    )
            # 自分で取得した一対象の権利だけを解放する。借りたグループの権利は継続する。
        except (OSError, SerializationError, ValueError, EditConflictError, EditRevokedError) as error:
            # 想定する入力・I/O・編集競合を一対象の失敗として返す。プログラム上の誤りは隠さない。
            # 複数ファイルの一括巻戻しは行わない。保存途中の失敗は再読して状態を確認する。
            result = BatchPreparationResult(directory=target, status="failed", reason=str(error))

        self._results[target] = result
        return result
