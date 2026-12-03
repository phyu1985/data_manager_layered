""" 共有保存領域の入口と、取消可能なフォルダ編集権を管理する。

編集中は所有者情報だけを保持する。短時間のOSロックで権利変更と保存確定を
直列化し、失効した編集者の書込みを拒否する。SMB等での実機確認は別途必要。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import AbstractContextManager, ExitStack, contextmanager, nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import socket
import stat
from typing import Any, cast
from uuid import uuid4

import portalocker

from DataManager.errors import ConfigurationError
from DataManager.read_only_inputs import guard_path_change, read_only_input
from DataManager.file_io import (
    LockCleanupIssue,
    LockCleanupReport,
    LockInfo,
    lock_failure,
    cleanup_lock_files,
    temporary_lock,
    write_file_atomically,
)


class StorageFinalizedError(PermissionError):
    """ 確定済みのフォルダ配下への変更を拒否する。
    """


class EditConflictError(portalocker.exceptions.LockException):
    """ 他のハンドルが対象の編集権を保持している。強制引継ぎは呼出側が明示する。
    """


class EditRevokedError(RuntimeError):
    """ 編集権が失効したため、保存・終了時の他者の情報削除を拒否する。
    """


@dataclass(frozen=True)
class EditorInfo:
    """ 操作者の確認用情報。PIDや時刻を権利の有効性の根拠には使わない。
    """

    resource: str
    session_id: str
    user: str
    host: str
    process_id: int
    started_at: str


class Storage:
    """ 全クライアントが同じ保存領域から管理場所を決定する入口。

    初期化はselectまたはinitializeで行う。findとdiscoverは既存の管理場所を探す。
    ガード数はプロトコルで固定し、管理パスは共有の識別ファイルから決める。
    """

    _PROTOCOL = 2
    _GUARD_COUNT = 32
    _CONTROL_NAME = "application_control"
    _FINALIZATION_GUARD_NAME = "finalization.guard"

    # 保存領域を開く
    def __init__(self, root: Path):
        # 既存領域を開く。識別ファイルと管理フォルダがそろっていることを確認する。
        self._root = root.resolve()
        protocol, self._storage_id, control_directory = self._read_descriptor(self._root)
        if protocol != self._PROTOCOL:
            raise ConfigurationError(
                "旧方式の保存領域です。全クライアントを停止し、python -m View.storage 保存先 --upgrade を実行してください",
            )

        # 保存領域の識別を確認できた場合だけ、全端末共通の管理場所を使う。
        self._control = self._resolve_control(self._root, control_directory)
        if not (self._control / "guards").is_dir() or not (self._control / "editors").is_dir():
            raise ConfigurationError(f"管理フォルダがそろっていません: {self._control}")

    @property
    def root(self) -> Path:
        return self._root

    @property
    def control_directory(self) -> Path:
        """ ガードや編集者情報を調査するときに参照する管理フォルダのパス。
        """
        return self._control

    @classmethod
    def find(cls, path: Path) -> Storage | None:
        """ 親の固定マーカーを探す。データ一覧や編集者一覧は走査しない。
        """
        resolved = path.resolve()

        # 対象から親へたどり、アプリの配置ではなくデータ保存領域の識別情報を探す。
        for parent in (resolved, *resolved.parents):
            if (parent / "storage.json").exists():
                return cls(parent)
        return None

    @classmethod
    def discover(cls, path: Path) -> Storage:
        """ 編集を開始する際は初期化済みの保存領域を必須にする。
        """
        # 開く側で設定漏れを検出する。ここから別の管理場所を作ると端末間で排他が分かれる。
        storage = cls.find(path)
        if storage is None:
            raise ConfigurationError("保存領域が未設定です。先にデータ保存先をpython -m View.storage 保存先で設定してください")
        return storage

    @classmethod
    def select(cls, root: Path) -> Storage:
        """ 利用者が選んだデータ保存先を設定し、既存領域内なら同じ管理場所を使う。
        """
        # 子フォルダから選択しても、初期化済みの親があれば同じ排他の範囲を使う。
        return cls.find(root) or cls.initialize(root)

    @classmethod
    def initialize(cls, root: Path, *, control_directory: str | Path | None = None) -> Storage:
        """ 指定したルートに保存領域を初期設定する。設定済みなら既存の領域を開く。
        """
        root = root.resolve()
        control = cls._resolve_control(root, cls._CONTROL_NAME if control_directory is None else control_directory)
        descriptor = root / "storage.json"

        # 再設定しても領域IDを維持する。途中まで作られた管理場所は運用者が確認する。
        if descriptor.exists():
            storage = cls(root)
            if control_directory is not None and control != storage.control_directory:
                raise ConfigurationError(
                    f"設定済みの管理フォルダは変更できません: 設定済み={storage.control_directory} / 指定={control}",
                )
            return storage
        if cls.find(root.parent) is not None:
            raise ConfigurationError("保存領域の入れ子初期化はできません。既存の保存領域を使ってください")
        if control.exists():
            raise ConfigurationError("識別情報なしで管理フォルダが存在します。自動復旧はしません")

        with guard_path_change(root), guard_path_change(control, include_descendants=True):
            # 識別情報を最後に作り、通常のdiscoverには初期化済みの領域だけを見せる。
            (control / "guards").mkdir(parents=True)
            (control / "editors").mkdir()
            # 実運用では全クライアント停止中に実行する。xモードで既存の定義を置換しない。
            configuration = {"protocol": cls._PROTOCOL, "storage_id": uuid4().hex}
            if control != root / cls._CONTROL_NAME:
                configuration["control_directory"] = control.relative_to(root).as_posix()
            with descriptor.open("x", encoding="utf-8") as stream:
                json.dump(configuration, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            return cls(root)

    # 閲覧・編集・確定
    @contextmanager
    def edit(self, directory: Path, *, force: bool = False) -> Generator[EditHandle, None, None]:
        """ 対象フォルダの編集権を取得し、終了時は自分の情報だけを片付ける。
        """
        with guard_path_change(directory):
            # 共有管理場所を確認し、今回の編集を識別する所有者情報を作る。
            # フォルダの相対パスごとに登録するため、親や子の編集権までは取得しない。
            self._check_configuration()
            directory = directory.resolve()
            owner = EditorInfo(
                self._resource(directory),
                uuid4().hex,
                getpass.getuser(),
                socket.gethostname(),
                os.getpid(),
                datetime.now(timezone.utc).isoformat(),
            )

            # 所有者の確認と登録を同じガード内で行う。空きの確認と登録を分けると、2端末が同時に取得できてしまう。
            with self.write_guard(directory), self._guard(directory, "editor"):
                self._check_configuration()
                previous = self._read_owner(directory)
                if previous is not None and not force:
                    raise EditConflictError(
                        f"編集中です。対象={directory} / 所有者={previous.user}@{previous.host} / "
                        f"PID={previous.process_id} / 開始={previous.started_at} / 所有者JSON={self._owner_path(directory)}",
                    )
                # 通常は先行側Aの所有者登録を尊重する。Bがforce=Trueで開いた場合は、ここで
                # 登録をBへ切り替える。Aのウィンドウや未保存の値はそのまま残り、Aのハンドルは失効する。
                # Aがすでに保存確定のガードを保持していれば、この所有者の切替は保存が終わるまで待つ。
                payload = json.dumps(owner.__dict__, ensure_ascii=False, indent=2) + "\n"
                write_file_atomically(self._owner_path(directory), payload.encode("utf-8"))

            # ガードを解放してから作業を渡す。編集中に保持するのは対象フォルダの所有者記録で、
            # 編集を始める別の呼出元はこの記録を見て競合を判定する。
            guard_path = self._guard_path(directory, "editor")
            handle = EditHandle(
                directory,
                owner,
                validate=lambda: self._check_token(directory, owner.session_id),
                guard_key=(self._storage_id, guard_path.name),
                guard_path=guard_path,
                check_writable=lambda: self.write_guard(directory),
            )
            try:
                yield handle
            finally:
                # 通常終了・例外のどちらも、現在の所有者を同じガード内で読み直す。
                # 自分のセッションIDが一致する場合だけ消し、引継ぎ先の登録を保護する。
                with self._guard(directory, "editor"):
                    current = self._read_owner(directory)
                    if current is not None and current.session_id == owner.session_id:
                        self._owner_path(directory).unlink()

    def finalize(self, directory: Path):
        """ 指定した既存フォルダとその配下を確定済みにする。
        """
        self._set_finalized(directory, finalized=True)

    def unfinalize(self, directory: Path):
        """ 指定フォルダの確定だけを解除する。親や子の登録は維持する。
        """
        self._set_finalized(directory, finalized=False)

    # ファイル操作と状態表示
    @contextmanager
    def file_guard(self,
        path: Path,
        timeout: float,
        *,
        purpose: str = "save",
        read_only: bool = False,
    ) -> Generator[LockInfo, None, None]:
        """ 管理領域で排他し、書込みの場合は確定状態も確認する。
        """
        # pathはガードを選ぶキー。OSが排他するのはguards内の.lockで、データ本体への直接I/Oには及ばない。
        # Repositoryなど、同じガードを取得してから処理する呼出元同士がここで競合する。
        self._check_configuration()
        with nullcontext() if read_only else self.write_guard(path, timeout=timeout):
            with self._guard(path, "file", timeout, purpose=purpose) as info:
                yield info

    @contextmanager
    def write_guard(self, path: Path, *, timeout: float = 10, include_descendants: bool = False) -> Generator[None, None, None]:
        """ 確定状態を確認し、処理中の確定変更を防ぐ。フォルダ一括操作では配下も確認できる。
        """
        path = path.resolve()
        with guard_path_change(path, include_descendants=include_descendants), self._finalization_guard(timeout=timeout):
            directory = self._finalized_scope(path, include_descendants=include_descendants)
            if directory is not None:
                raise StorageFinalizedError(f"確定済みフォルダは変更できません。対象={path} / 確定フォルダ={directory}")
            yield

    @contextmanager
    def read_files_guard(self, directory: Path) -> Generator[EditHandle | None, None, None]:
        """ 同じフォルダの複数ファイルを読み終えるまで、ほかの編集開始や確定解除を待たせる。
        """
        # 参照用の入力はアプリ内で保護済みなので、既存Storageから読む場合も管理ファイルを開かない。
        if read_only_input(directory) is not None:
            yield None
            return

        with self._finalization_guard():
            # 確定済みなら編集権を登録せずに参照できる。解除は参照区間の終了を待つ。
            if self._finalized_scope(directory) is not None:
                yield None
                return
            with self.edit(directory) as handle:
                yield handle

    def finalized_ancestor(self, path: Path) -> Path | None:
        """ 対象自身または最も近い確定済みの親フォルダを返す。
        """
        with self._finalization_guard():
            return self._finalized_scope(path)

    def editor_info(self, directory: Path) -> EditorInfo | None:
        """ 指定フォルダの所有者JSONを読む。読み終えるまで所有者の変更を待たせる。
        """
        # 登録の追加・引継ぎ・終了と同じガードで読む。残存記録も所有者情報としてそのまま返す。
        with self._guard(directory, "editor"):
            return self._read_owner(directory)

    def observe_folder(self, directory: Path) -> tuple[Path | None, EditorInfo | None]:
        """ 指定フォルダに効く確定元と、そのフォルダ自身の所有者記録を返す。
        """
        # 各JSONは書込み側が原子的に置き換える。監視画面はその時点の記録を表示する。
        self._check_configuration()
        return self._finalized_scope(directory), self._read_owner(directory)

    # 保守
    def cleanup_guards(self) -> LockCleanupReport:
        """ 管理場所の既知ガードだけを清掃し、使用中・不明な対象は理由とともに残す。
        """
        directory = self._control / "guards"
        try:
            self._check_configuration()
            # 管理フォルダがリンクへ差し替わった場合は、リンク先のファイルを清掃しない。
            if directory.resolve() != directory:
                return LockCleanupReport(
                    remaining=(
                        LockCleanupIssue(
                            path=directory,
                            kind="unsafe",
                            reason="リンク経由の管理場所は清掃しません",
                        ),
                    ),
                )
            entries = tuple(directory.iterdir())
        except (OSError, ConfigurationError) as error:
            return LockCleanupReport(remaining=(LockCleanupIssue(path=directory, kind="error", reason=str(error)),))

        # データ領域やeditorsへは入らず、プロトコルで定めた最大64個だけを候補にする。
        names = {f"{kind}-{bucket:02}.lock" for kind in ("file", "editor") for bucket in range(self._GUARD_COUNT)}
        paths = [path for path in entries if path.name in names]
        unknown = tuple(
            LockCleanupIssue(path=path, kind="unsafe", reason="既知のガード名ではありません")
                            for path in entries if path.suffix == ".lock" and path.name not in names
        )
        # ファイルの存在だけでは使用中か分からない。I/O層で取得可否とファイルの同一性を確認してから回収する。
        report = cleanup_lock_files(sorted(paths))
        return LockCleanupReport(removed=report.removed, remaining=report.remaining + unknown)

    def cleanup_finalization_guard(self) -> LockCleanupReport:
        """ 全クライアント停止中に、確定用の固定ガードを削除する。
        """
        path = self._control / self._FINALIZATION_GUARD_NAME
        try:
            self._check_configuration()
            with guard_path_change(path):
                original = path.lstat()
                if not stat.S_ISREG(original.st_mode):
                    return LockCleanupReport(remaining=(
                        LockCleanupIssue(path=path, kind="unsafe", reason="通常ファイル以外は清掃しません"),
                    ))

                # 停止漏れによる使用中のガードは削除しない。r+bなので未作成のファイルは作らない。
                with portalocker.Lock(
                    str(path),
                    mode="r+b",
                    timeout=0,
                    fail_when_locked=True,
                    flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
                    raise_on_release_error=True,
                ) as stream:
                    identity = os.fstat(stream.fileno())

                # Windowsではハンドルを閉じてから削除する。取得と削除の間に再起動しないことが保守操作の前提。
                if not os.path.samestat(original, identity) or not os.path.samestat(identity, path.lstat()):
                    return LockCleanupReport(remaining=(
                        LockCleanupIssue(path=path, kind="unsafe", reason="清掃中に対象が差し替えられました"),
                    ))
                path.unlink()
        except FileNotFoundError:
            return LockCleanupReport()
        except portalocker.exceptions.AlreadyLocked:
            return LockCleanupReport(remaining=(
                LockCleanupIssue(path=path, kind="busy", reason="確定用のガードを使用中です"),
            ))
        except (OSError, ConfigurationError, portalocker.exceptions.LockException) as error:
            kind = "busy" if isinstance(error, PermissionError) and getattr(error, "winerror", None) == 32 else "error"
            return LockCleanupReport(remaining=(LockCleanupIssue(path=path, kind=kind, reason=str(error)),))
        return LockCleanupReport(removed=(path,))

    @classmethod
    def upgrade(cls, root: Path) -> Storage:
        """ 全クライアント停止中の保守操作として、保存領域IDを維持して旧方式から移行する。
        """
        root = root.resolve()

        # 既存の領域識別を確認してから管理規約を切り替え、別の領域として作り直さない。
        protocol, storage_id, control_directory = cls._read_descriptor(root)
        if protocol == cls._PROTOCOL:
            return cls(root)

        control = cls._resolve_control(root, control_directory)
        if not (control / "guards").is_dir() or not (control / "editors").is_dir():
            raise ConfigurationError("管理フォルダがありません。保存領域を確認してください")
        if any((control / "editors").iterdir()):
            raise ConfigurationError("編集者情報が残っています。所有者と復旧内容を確認してから移行してください")

        # 旧ガードをすべて確保してから規約を切り替える。使用中のガードがあれば取得失敗で中断する。
        with guard_path_change(root), guard_path_change(control, include_descendants=True), ExitStack() as stack:
            guards = sorted((control / "guards").glob("*.lock"))
            for guard in guards:
                stack.enter_context(
                    portalocker.Lock(
                        str(guard),
                        mode="a",
                        timeout=0,
                        flags=portalocker.LOCK_EX | portalocker.LOCK_NB,
                        raise_on_release_error=True,
                    ),
                )
            write_file_atomically(
                root / "storage.json",
                (
                    json.dumps(
                        {
                            "protocol": cls._PROTOCOL,
                            "storage_id": storage_id,
                            **({"control_directory": control_directory} if control_directory != cls._CONTROL_NAME else {}),
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n"
                ).encode("utf-8"),
            )

            # OSロックを先に閉じ、アプリ内の書込み登録を保ったまま旧ガードを削除する。
            stack.close()
            for guard in guards:
                guard.unlink(missing_ok=True)
        return cls(root)

    # 内部処理
    @classmethod
    def _read_descriptor(cls, root: Path) -> tuple[int, str, str]:
        """ 版を確認する前に、識別情報の構造と保存領域IDを検証する。
        """
        try:
            raw: object = json.loads((root / "storage.json").read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("保存領域の識別情報は辞書が必要です")
            descriptor = cast(dict[str, Any], raw)
            # 従来の識別ファイルは直下のapplication_controlを使う。
            control_directory: object = descriptor.get("control_directory", cls._CONTROL_NAME)
            if (
                set(descriptor) - {"protocol", "storage_id", "control_directory"}
                or type(descriptor["protocol"]) is not int or descriptor["protocol"] not in {1, 2}
                or not isinstance(descriptor["storage_id"], str) or not descriptor["storage_id"]
                or not isinstance(control_directory, str)
            ):
                raise ValueError("未対応の管理規約です")
            return descriptor["protocol"], descriptor["storage_id"], control_directory
        except (OSError, ValueError, KeyError) as error:
            raise ConfigurationError(f"保存領域を開けません: {root}") from error

    @staticmethod
    def _resolve_control(root: Path, directory: str | Path) -> Path:
        """ 共有ルートを基準に、管理フォルダの相対パスを検証する。
        """
        relative = Path(directory)
        if (
            relative.anchor
            or not relative.parts
            or ".." in relative.parts
            or any(part.casefold() == "storage.json" for part in relative.parts)
        ):
            raise ConfigurationError(f"control_directoryには保存ルート配下の相対パスを指定してください: {directory}")

        # 管理場所のリンク差し替えで別の端末と違う場所を使わないようにする。
        control = root / relative
        if control.resolve() != control:
            raise ConfigurationError(f"管理フォルダはリンク経由で指定できません: {control}")
        return control

    def _resource(self, path: Path) -> str:
        resolved = path.resolve()
        if not resolved.is_relative_to(self._root):
            raise ConfigurationError("保存領域外は指定できません")
        relative = resolved.relative_to(self._root)
        if resolved.is_relative_to(self._control) or resolved == self._root / "storage.json":
            raise ConfigurationError("管理領域は解析対象として指定できません")
        # Windows/Linuxのマウント名をキーに含めない。大文字小文字の差は保守的に同一視する。
        return relative.as_posix().casefold()

    def _check_configuration(self):
        """ 稼働中にマーカーが消失・差替えされても、古い保存領域情報で継続しない。
        """
        current = Storage(self._root)
        if current._storage_id != self._storage_id or current._control != self._control:
            raise ConfigurationError("保存領域の識別情報が変更されました。アプリを終了して確認してください")

    def _digest(self, path: Path) -> str:
        return hashlib.sha256(f"{self._storage_id}/{self._resource(path)}".encode()).hexdigest()

    def _guard_path(self, path: Path, kind: str) -> Path:
        """ 対象ごとの短時間ロックを固定数のガードへ振り分ける。
        """
        # 解析フォルダが増えてもガード数は増やさない。同じ枠への衝突は順番待ちになる。
        bucket = int(self._digest(path)[:8], 16) % self._GUARD_COUNT
        return self._control / "guards" / f"{kind}-{bucket:02}.lock"

    @contextmanager
    def _guard(self,
        path: Path,
        kind: str,
        timeout: float = 10,
        *,
        purpose: str | None = None,
    ) -> Generator[LockInfo, None, None]:
        with temporary_lock(
            self._guard_path(path, kind),
            timeout_seconds=timeout,
            resources=(self._resource(path),),
            purpose=purpose if purpose is not None else kind,
        ) as info:
            yield info

    def _owner_path(self, directory: Path) -> Path:
        """ 短時間のガードとは別に、所有者情報を置く対象ごとのJSONパスを返す。
        """
        return self._control / "editors" / f"{self._digest(directory)}.json"

    def _read_owner(self, directory: Path) -> EditorInfo | None:
        # 所有者情報がない場合と、存在するが読めない・壊れている場合を分ける。
        path = self._owner_path(directory)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise ConfigurationError("編集者情報を読み取れません。ロックなしの継続はしません") from error

        if not isinstance(value, dict):
            raise ConfigurationError("編集者情報が壊れています")
        try:
            fields = cast(dict[str, Any], value)
            if set(fields) != set(EditorInfo.__dataclass_fields__):
                raise ValueError("項目が一致しません")
            if (
                any(not isinstance(fields[key], str) for key in ("resource", "session_id", "user", "host", "started_at"))
                or type(fields["process_id"]) is not int
            ):
                raise ValueError("項目の型が一致しません")
            owner = EditorInfo(**fields)
            if owner.resource != self._resource(directory) or not owner.session_id:
                raise ValueError("対象が一致しません")
            return owner
        except (TypeError, ValueError) as error:
            raise ConfigurationError("編集者情報を解釈できません") from error

    def _check_token(self, directory: Path, session_id: str):
        self._check_configuration()

        # 開始時の情報ではなく今の所有者を確認し、強制引継ぎで失効した保存を拒否する。
        current = self._read_owner(directory)
        if current is None or current.session_id != session_id:
            raise EditRevokedError(
                f"編集権が失効しました。共有データを読み直してください。対象={directory} / 所有者JSON={self._owner_path(directory)}",
            )

    @contextmanager
    def _finalization_guard(self, *, exclusive: bool = False, timeout: float = 10) -> Generator[None, None, None]:
        # 確定の変更と保存の間で同じOSロックを使う。通常の保存同士は共有ロックなので並行できる。
        # ガードを削除すると別端末が別ファイルを開けるため、このファイルは固定で残す。
        self._check_configuration()
        flags = portalocker.LOCK_EX if exclusive else portalocker.LOCK_SH
        guard = self._control / self._FINALIZATION_GUARD_NAME
        lock = portalocker.Lock(
            str(guard),
            mode="a+b",
            timeout=timeout,
            flags=flags | portalocker.LOCK_NB,
            raise_on_release_error=True,
        )
        with guard_path_change(guard), ExitStack() as stack:
            try:
                stack.enter_context(lock)
            except (PermissionError, portalocker.exceptions.LockException) as error:
                purpose = "change finalization" if exclusive else "check finalization"
                raise lock_failure(error, guard, resources=(str(self._root),), purpose=purpose, recorded=False) from error
            yield

    def _finalized_resources(self) -> dict[str, str]:
        # 既存の保存領域では確定情報を作るまでファイルがない。破損は空の設定として扱わない。
        record = self._control / "finalized.json"
        try:
            entries: object = json.loads(record.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            raise ConfigurationError(f"確定情報を読み取れません: {record}") from error

        if not isinstance(entries, list):
            raise ConfigurationError(f"確定情報の形式が不正です: {record}")
        resources: dict[str, str] = {}
        for entry in cast(list[object], entries):
            if not isinstance(entry, str):
                raise ConfigurationError(f"確定情報の対象パスが不正です: {record}")
            path = Path(entry)
            if path.anchor or ".." in path.parts or not entry or path.as_posix() != entry:
                raise ConfigurationError(f"確定情報の対象パスが不正です: {record}")
            # 照合では大小文字を区別せず、診断には登録時の表記を使う。
            resources[entry.casefold()] = entry
        return resources

    def _finalized_scope(self, path: Path, *, include_descendants: bool = False) -> Path | None:
        resource = self._resource(path)
        resources = self._finalized_resources()
        if not resources:
            return None

        # 相対パスを要素単位でたどる。data1の確定はdata10には及ばない。
        # 上位と下位が両方確定しているときは、対象に近い方を表示する。
        relative = Path(resource)
        actual = path.resolve()
        for depth, ancestor in enumerate((relative, *relative.parents)):
            if ancestor.as_posix() in resources:
                return actual if depth == 0 else actual.parents[depth - 1]

        # ディレクトリ丸ごとの移動・削除では、配下に個別の確定がある場合も拒否する。
        if include_descendants:
            for key in sorted(resources):
                if Path(key).is_relative_to(relative):
                    return self._root / resources[key]
        return None

    def _set_finalized(self, directory: Path, *, finalized: bool):
        # 保存が進行中なら完了を待ち、その後に設定を一度に切り替える。
        with guard_path_change(directory), self._finalization_guard(exclusive=True):
            directory = directory.resolve()
            resource = self._resource(directory)
            if finalized and not directory.is_dir():
                raise NotADirectoryError(f"確定するフォルダが存在しません: {directory}")

            resources = self._finalized_resources()
            if (resource in resources) == finalized:
                return
            if finalized:
                resources[resource] = directory.relative_to(self._root).as_posix()
            else:
                del resources[resource]
            write_file_atomically(
                self._control / "finalized.json",
                (json.dumps([resources[key] for key in sorted(resources)], ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            )


class EditHandle:
    """ Storage.editで取得した編集権の窓口。共有側の所有者を照合し、保存確定を保護する。
    """

    def __init__(self,
        directory: Path,
        owner: EditorInfo,
        *,
        validate: Callable[[], None],
        guard_key: tuple[str, str],
        guard_path: Path,
        check_writable: Callable[[], AbstractContextManager[None]],
    ):
        self._directory = directory
        self._owner = owner
        self._validate = validate
        self._guard_key = guard_key
        self._guard_path = guard_path
        self._check_writable = check_writable

    @property
    def directory(self) -> Path:
        """ この編集権を取得したフォルダ。グループ単位のUseCaseが対象範囲を確認する。
        """
        return self._directory

    @property
    def owner(self) -> EditorInfo:
        """ 表示に必要な所有者情報だけを公開する。
        """
        return self._owner

    def check(self):
        """ 編集処理の節目で権利を確認する。保存時には別途同じ排他内で再確認する。
        """
        # check()が戻るとガードは解放される。Aが確認に通った直後でも、Bは編集権を引き継げる。
        # 保存時はcommit_guardで再確認し、権利の確認と書き込みを同じガード内で行う。
        with self._guard_handles([self]):
            pass

    @contextmanager
    def commit_guard(self, target: Path) -> Generator[None, None, None]:
        """ 書き込み直前に編集権と確定状態を確認し、書き込みが終わるまで保護する。
        """
        # 出力先が編集中のフォルダと同じかを判定し、追加の編集権が必要かを決める。
        target = target.resolve()
        same_directory = target.parent == self._directory or (
            target.parent.exists() and self._directory.exists() and target.parent.samefile(self._directory)
        )
        # edit(force=True)と同じ管理用のeditorガードを取る。Bへ引継ぎ済みならAの
        # 所有者IDの確認で失敗し、yieldに達しない。Aが先に入れば、書き込み中は所有者登録が変わらない。
        if same_directory:
            with self._guard_handles([self], purpose="commit"):
                yield
            return

        # 別フォルダへの出力は、出力先の編集権も通常のeditで取得する。出力先に別の所有者が
        # いればその編集を尊重し、空いていれば元と出力先の両方を確認してから書き込む。
        other_storage = Storage.discover(target.parent)
        with other_storage.edit(target.parent) as destination_handle:
            with self._guard_handles([self, destination_handle], purpose="commit"):
                yield

    @staticmethod
    @contextmanager
    def _guard_handles(
        handles: Sequence[EditHandle],
        *,
        purpose: str = "editor",
    ) -> Generator[None, None, None]:
        """ 固定順で取得し、異なるマウント表記でも同じガードを二重取得しない。
        """
        # 元と出力先のガードを一定順に取得して、互いに相手の解放を待つ状況を防ぐ。
        # 同じ枠に割り当てられたガードはまとめて取得する。
        guards = {handle._guard_key: handle._guard_path for handle in handles}
        with ExitStack() as stack:
            # 編集を開始した後にもフォルダは確定できるため、ここで再確認する。
            # 確定状態を切り替える処理も同じロックを使う。書き込みが終わるまで共有ロックを保つ。
            for handle in handles:
                stack.enter_context(handle._check_writable())
            for key in sorted(guards):
                # 同じガードに割り当てられた複数の解析も、調査用の対象一覧へ残す。
                resources = tuple(sorted({handle._owner.resource for handle in handles if handle._guard_key == key}))
                stack.enter_context(
                    temporary_lock(
                        guards[key],
                        timeout_seconds=10,
                        resources=resources,
                        purpose=purpose,
                    ),
                )
            # 所有者JSONは全ガードの取得後に読む。commit_guardではyieldの先で呼出側が
            # 本体を置き換えたり追記したりする。その処理が戻るまでExitStackがガードを保持する。
            for handle in handles:
                handle._validate()
            yield
