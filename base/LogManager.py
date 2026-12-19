import logging
import os
import time
import traceback
from logging.handlers import TimedRotatingFileHandler
from base.compat import Self

from rich.console import Console
from rich.logging import RichHandler
from base.AppPaths import get_app_paths

# 活动日志始终写 app.log。按天轮转保留 3 份；单文件超过 20MB 时额外按时间戳切开。
_LOG_MAX_BYTES = 20 * 1024 * 1024
_LOG_BACKUP_COUNT = 3
_LOG_SIZE_BACKUP_COUNT = 10


class SizedTimedRotatingFileHandler(TimedRotatingFileHandler):
    """按天轮转，同时限制单文件大小；当前文件名保持不变。"""

    def __init__(
        self,
        filename,
        *,
        maxBytes: int = _LOG_MAX_BYTES,
        sizeBackupCount: int = _LOG_SIZE_BACKUP_COUNT,
        **kwargs,
    ):
        super().__init__(filename, **kwargs)
        self.maxBytes = max(0, int(maxBytes))
        self.sizeBackupCount = max(0, int(sizeBackupCount))
        self._size_rollover = False

    def shouldRollover(self, record):
        if super().shouldRollover(record):
            self._size_rollover = False
            return 1
        if self.maxBytes <= 0:
            return 0
        if self.stream is None:
            self.stream = self._open()
        message = f"{self.format(record)}\n"
        encoding = self.encoding or "utf-8"
        self.stream.seek(0, os.SEEK_END)
        if self.stream.tell() + len(message.encode(encoding, errors="replace")) >= self.maxBytes:
            self._size_rollover = True
            return 1
        return 0

    def doRollover(self):
        if not self._size_rollover:
            super().doRollover()
            self._cleanup_size_backups()
            return
        if self.stream:
            self.stream.close()
            self.stream = None
        stamp = time.strftime("%Y-%m-%d_%H%M%S")
        target = self.rotation_filename(f"{self.baseFilename}.{stamp}")
        suffix = 1
        candidate = target
        while os.path.exists(candidate):
            candidate = f"{target}.{suffix}"
            suffix += 1
        if os.path.exists(self.baseFilename):
            os.rename(self.baseFilename, candidate)
        self._cleanup_size_backups()
        if not self.delay:
            self.stream = self._open()
        self._size_rollover = False

    def _cleanup_size_backups(self) -> None:
        if self.sizeBackupCount <= 0:
            return
        directory = os.path.dirname(self.baseFilename) or "."
        prefix = os.path.basename(self.baseFilename) + "."
        matches: list[tuple[float, str]] = []
        try:
            names = os.listdir(directory)
        except OSError:
            return
        for name in names:
            if not name.startswith(prefix):
                continue
            path = os.path.join(directory, name)
            if not os.path.isfile(path):
                continue
            stamp = name[len(prefix):]
            # 按天轮转文件名是 YYYY-MM-DD，留给 TimedRotatingFileHandler 自己清理。
            if len(stamp) == 10 and stamp[4] == "-" and stamp[7] == "-":
                continue
            try:
                matches.append((os.path.getmtime(path), path))
            except OSError:
                continue
        matches.sort(reverse=True)
        for _mtime, path in matches[self.sizeBackupCount:]:
            try:
                os.remove(path)
            except OSError:
                continue


class LogManager():

    PATH: str = str(get_app_paths().log_path)

    def __init__(self) -> None:
        super().__init__()

        # 控制台实例
        self.console = Console()

        # 文件日志实例
        os.makedirs(__class__.PATH, exist_ok = True)
        self.file_handler = SizedTimedRotatingFileHandler(
            f"{__class__.PATH}/app.log",
            when = "midnight",
            interval = 1,
            encoding = "utf-8",
            backupCount = _LOG_BACKUP_COUNT,
            maxBytes = _LOG_MAX_BYTES,
            sizeBackupCount = _LOG_SIZE_BACKUP_COUNT,
        )
        self.file_handler.setFormatter(logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt = "%Y-%m-%d %H:%M:%S"))
        self.file_logger = logging.getLogger("linguagacha_file")
        self.file_logger.propagate = False
        self.file_logger.setLevel(logging.DEBUG)
        self.file_logger.addHandler(self.file_handler)

        # 控制台日志实例
        self.console_handler = RichHandler(
            markup = True,
            show_path = False,
            rich_tracebacks = False,
            tracebacks_extra_lines = 0,
            log_time_format = "[%X]",
            omit_repeated_times = False,
        )
        self.console_logger = logging.getLogger("linguagacha_console")
        self.console_logger.propagate = False
        self.console_logger.setLevel(logging.INFO)
        self.console_logger.addHandler(self.console_handler)

    @classmethod
    def get(cls) -> Self:
        if getattr(cls, "__instance__", None) is None:
            cls.__instance__ = cls()

        return cls.__instance__

    def is_expert_mode(self) -> bool:
        if getattr(self, "expert_mode", None) is None:
            from module.Config import Config
            self.expert_mode = Config().load().expert_mode
            self.console_logger.setLevel(logging.DEBUG if self.expert_mode == True else logging.INFO)

        return self.expert_mode

    def print(self, msg: str, e: Exception = None, file: bool = True, console: bool = True) -> None:
        msg_e: str = f"{msg} {e}" if msg != "" else f"{e}"
        if e == None:
            self.file_logger.info(f"{msg}") if file == True else None
            self.console.print(f"{msg}") if console == True else None
        elif self.is_expert_mode() == False:
            self.file_logger.info(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console.print(msg_e) if console == True else None
        else:
            self.file_logger.info(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console.print(f"{msg_e}\n{self.get_trackback(e)}\n") if console == True else None

    def debug(self, msg: str, e: Exception = None, file: bool = True, console: bool = True) -> None:
        msg_e: str = f"{msg} {e}" if msg != "" else f"{e}"
        if e == None:
            self.file_logger.debug(f"{msg}") if file == True else None
            self.console_logger.debug(f"{msg}") if console == True else None
        elif self.is_expert_mode() == False:
            self.file_logger.debug(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.debug(msg_e) if console == True else None
        else:
            self.file_logger.debug(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.debug(f"{msg_e}\n{self.get_trackback(e)}\n") if console == True else None

    def info(self, msg: str, e: Exception = None, file: bool = True, console: bool = True) -> None:
        msg_e: str = f"{msg} {e}" if msg != "" else f"{e}"
        if e == None:
            self.file_logger.info(f"{msg}") if file == True else None
            self.console_logger.info(f"{msg}") if console == True else None
        elif self.is_expert_mode() == False:
            self.file_logger.info(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.info(msg_e) if console == True else None
        else:
            self.file_logger.info(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.info(f"{msg_e}\n{self.get_trackback(e)}\n") if console == True else None

    def error(self, msg: str, e: Exception = None, file: bool = True, console: bool = True) -> None:
        msg_e: str = f"{msg} {e}" if msg != "" else f"{e}"
        if e == None:
            self.file_logger.error(f"{msg}") if file == True else None
            self.console_logger.error(f"{msg}") if console == True else None
        elif self.is_expert_mode() == False:
            self.file_logger.error(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.error(msg_e) if console == True else None
        else:
            self.file_logger.error(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.error(f"{msg_e}\n{self.get_trackback(e)}\n") if console == True else None

    def warning(self, msg: str, e: Exception = None, file: bool = True, console: bool = True) -> None:
        msg_e: str = f"{msg} {e}" if msg != "" else f"{e}"
        if e == None:
            self.file_logger.warning(f"{msg}") if file == True else None
            self.console_logger.warning(f"{msg}") if console == True else None
        elif self.is_expert_mode() == False:
            self.file_logger.warning(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.warning(msg_e) if console == True else None
        else:
            self.file_logger.warning(f"{msg_e}\n{self.get_trackback(e)}\n") if file == True else None
            self.console_logger.warning(f"{msg_e}\n{self.get_trackback(e)}\n") if console == True else None

    def get_trackback(self, e: Exception) -> str:
        if e is None:
            return ""
        if isinstance(e, str):
            return e
        try:
            return f"{''.join(traceback.format_exception(e)).strip()}"
        except Exception:
            return str(e)
