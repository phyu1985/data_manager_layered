""" 共有保存領域の入口と、取消可能なフォルダ編集権を管理する。

編集中は所有者情報だけを保持する。短時間のOSロックで権利変更と保存確定を
直列化し、失効した編集者の書込みを拒否する。SMB等での実機確認は別途必要。
"""
from __future__ import annotations

from collections.abc import Callable, Generator, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import socket
from typing import Any, cast
from uuid import uuid4

import portalocker

from DataManager.errors import ConfigurationError
from DataManager.file_io import LockCleanupIssue, LockCleanupReport, LockInfo, cleanup_lock_files, temporary_lock, write_file_atomically


class EditConflictError(portalocker.exceptions.LockException):
    """ 他のセッションが対象を編集中。強制引継ぎは呼出側が明示する。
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

    @classmethod
    def select(cls, root: Path) -> Storage:
        """ 利用者が選んだデータ保存先を設定し、既存領域内なら同じ管理場所を使う。
        """
        # 子フォルダから選択しても、初期化済みの親があれば同じ排他の範囲を使う。
        return cls.find(root) or cls.initialize(root)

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
        with ExitStack() as stack:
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
                json.dumps(
                    {
                        "protocol": cls._PROTOCOL,
                        "storage_id": storage_id,
                        **({"control_directory": control_directory} if control_directory != cls._CONTROL_NAME else {}),
                    },
                ).encode(
                    "utf-8",
                ),
            )

        for guard in guards:
            guard.unlink(missing_ok=True)
        return cls(root)

    @property
    def root(self) -> Path:
        return self._root

    @property
    def control_directory(self) -> Path:
        """ ガードや編集者情報を調査するときに参照する管理フォルダのパス。
        """
        return self._control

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

        # 識別情報を最後に作り、通常のdiscoverには初期化済みの領域だけを見せる。
        (control / "guards").mkdir(parents=True)
        (control / "editors").mkdir()
        # 実運用では全クライアント停止中に実行する。xモードで既存の定義を置換しない。
        configuration = {"protocol": cls._PROTOCOL, "storage_id": uuid4().hex}
        if control != root / cls._CONTROL_NAME:
            configuration["control_directory"] = control.relative_to(root).as_posix()
        with descriptor.open("x", encoding="utf-8") as stream:
            json.dump(configuration, stream)
            stream.flush()
            os.fsync(stream.fileno())
        return cls(root)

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

    @contextmanager
    def file_guard(self,
        path: Path,
        timeout: float,
        *,
        purpose: str = "save",
    ) -> Generator[LockInfo, None, None]:
        """ 管理領域で排他し、ガードへ記録した取得者情報を返す。
        """
        # pathはガードを選ぶキー。OSが排他するのはguards内の.lockで、データ本体への直接I/Oには及ばない。
        # Repositoryなど、同じガードを取得してから処理する呼出元同士がここで競合する。
        self._check_configuration()
        with self._guard(path, "file", timeout, purpose=purpose) as info:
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

    def editor(self, directory: Path) -> EditorInfo | None:
        """ 存在だけでロック中と判断せず、短時間の排他中に所有者情報を読む。
        """
        # 登録の追加・引継ぎ・終了と同じガードで読む。残存記録も所有者情報としてそのまま返す。
        with self._guard(directory, "editor"):
            return self._read_owner(directory)

    @contextmanager
    def edit(self, directory: Path, *, force: bool = False) -> Generator[EditSession, None, None]:
        """ 対象フォルダの編集権を取得し、終了時は自分の情報だけを片付ける。
        """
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
        with self._guard(directory, "editor"):
            self._check_configuration()
            previous = self._read_owner(directory)
            if previous is not None and not force:
                raise EditConflictError(
                    f"編集中です。対象={directory} / 所有者={previous.user}@{previous.host} / "
                    f"PID={previous.process_id} / 開始={previous.started_at} / 所有者JSON={self._owner_path(directory)}",
                )
            # force時も既存プロセスは終了させない。所有者を入れ替え、旧セッションの保存を失効させる。
            write_file_atomically(self._owner_path(directory), json.dumps(owner.__dict__).encode("utf-8"))

        # ガードを解放してから作業を渡す。編集中に保持するのは対象フォルダの所有者記録で、
        # 編集を始める別の呼出元はこの記録を見て競合を判定する。
        guard_path = self._guard_path(directory, "editor")
        session = EditSession(
            directory,
            owner,
            validate=lambda: self._check_token(directory, owner.session_id),
            guard_key=(self._storage_id, guard_path.name),
            guard_path=guard_path,
        )
        try:
            yield session
        finally:
            # 通常終了・例外のどちらも、現在の所有者を同じガード内で読み直す。
            # 自分のセッションIDが一致する場合だけ消し、引継ぎ先の登録を保護する。
            with self._guard(directory, "editor"):
                current = self._read_owner(directory)
                if current is not None and current.session_id == owner.session_id:
                    self._owner_path(directory).unlink()

    def _check_token(self, directory: Path, session_id: str):
        self._check_configuration()

        # 開始時の情報ではなく今の所有者を確認し、強制引継ぎで失効した保存を拒否する。
        current = self._read_owner(directory)
        if current is None or current.session_id != session_id:
            raise EditRevokedError(
                f"編集権が失効しました。共有データを読み直してください。対象={directory} / 所有者JSON={self._owner_path(directory)}",
            )


class EditSession:
    """ フォルダの編集権。保存確定時の検証に使い、OSロックは保持し続けない。
    """

    def __init__(self,
        directory: Path,
        owner: EditorInfo,
        *,
        validate: Callable[[], None],
        guard_key: tuple[str, str],
        guard_path: Path,
    ):
        self._directory = directory
        self._owner = owner
        self._validate = validate
        self._guard_key = guard_key
        self._guard_path = guard_path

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
        # この節目の確認だけでガードを解放する。後続の保存にはcommit_guardで再照合が必要になる。
        with self._guard_sessions([self]):
            pass

    @contextmanager
    def commit_guard(self, target: Path) -> Generator[None, None, None]:
        """ 別フォルダへ出力するときも、元の権利と出力先の権利を同時に確認する。
        """
        # 出力先が編集中のフォルダと同じかを判定し、追加の編集権が必要かを決める。
        target = target.resolve()
        same_directory = target.parent == self._directory or (
            target.parent.exists() and self._directory.exists() and target.parent.samefile(self._directory)
        )
        # 所有者の再確認から呼出元の書込み確定までを一つのガードで囲み、その間の引継ぎを防ぐ。
        if same_directory:
            with self._guard_sessions([self], purpose="commit"):
                yield
            return

        # 別フォルダへの出力は、元の編集権と出力先の編集権を両方確保する。
        other_storage = Storage.discover(target.parent)
        with other_storage.edit(target.parent) as destination:
            with self._guard_sessions([self, destination], purpose="commit"):
                yield


    @staticmethod
    @contextmanager
    def _guard_sessions(
        sessions: Sequence[EditSession],
        *,
        purpose: str = "editor",
    ) -> Generator[None, None, None]:
        """ 固定順で取得し、異なるマウント表記でも同じガードを二重取得しない。
        """
        # 元と出力先のガードを一定順に取得して、互いに相手の解放を待つ状況を防ぐ。
        # 同じ枠に割り当てられたガードはまとめて取得する。
        guards = {session._guard_key: session._guard_path for session in sessions}
        with ExitStack() as stack:
            for key in sorted(guards):
                # 同じガードに割り当てられた複数の解析も、調査用の対象一覧へ残す。
                resources = tuple(sorted({session._owner.resource for session in sessions if session._guard_key == key}))
                stack.enter_context(
                    temporary_lock(
                        guards[key],
                        timeout_seconds=10,
                        resources=resources,
                        purpose=purpose,
                    ),
                )
            # 全ガードを取得してから確認し、権利確認と保存の間に引き継がせない。
            for session in sessions:
                session._validate()
            yield
