"""Bounded process execution; no shell, inherited secrets or model-selected flags."""

import os
import re
import selectors
import signal
import subprocess
import tempfile
import time
from contextlib import suppress
from pathlib import Path
from datetime import date

import config
from config import Refused, text

TIMEOUT = 25
MONTH_PATTERN = r"[0-9]{4}-(?:0[1-9]|1[0-2])"
UUID_PATTERN = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
FLAGS = {
    "orderBy": (str, 16), "query": (str, 1024), "pageSize": (int, 50), "pageToken": (str, 2048),
    "messageId": (str, 256), "threadId": (str, 256), "calendarId": (str, 256),
    "eventId": (str, 256), "fileId": (str, 256), "fullText": (str, 1024),
    "startTime": (str, 40), "endTime": (str, 40), "timeZone": (str, 80),
    "account": (str, 256), "start": (str, 10), "end": (str, 10),
    "type": (str, 32), "name": (str, 256), "table": (str, 32),
    "limit": (int, 100), "offset": (int, 100000),
}
IDS = {"messageId", "threadId", "eventId", "fileId", "account"}


class OutputLimit(Refused):
    pass


class ProgramFailed(Refused):
    def __init__(self, stderr):
        super().__init__("program failed")
        self.stderr = stderr


def execute(argv, *, timeout=TIMEOUT, limit=config.MAX_RESULT, stdin=None, discard_stderr=False):
    if not os.path.isabs(argv[0]):
        raise Refused("program unavailable")
    with tempfile.TemporaryDirectory(prefix="life-") as scratch, tempfile.TemporaryFile() as source:
        if stdin is not None:
            source.write(stdin)
            source.seek(0)
        env = {"HOME": str(Path.home()), "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8",
               "TMPDIR": scratch, "SSL_CERT_FILE": config.CERT, "NIX_SSL_CERT_FILE": config.CERT}
        process = subprocess.Popen(argv, stdin=source if stdin is not None else subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=scratch,
                                   env=env, start_new_session=True, close_fds=True)
        try:
            deadline = time.monotonic() + timeout
            output, errors, size = bytearray(), bytearray(), 0
            with selectors.DefaultSelector() as selector:
                for stream in (process.stdout, process.stderr):
                    selector.register(stream, selectors.EVENT_READ)
                while selector.get_map():
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise Refused("program timeout")
                    for key, _ in selector.select(min(left, 0.1)):
                        chunk = os.read(key.fd, 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                            continue
                        if discard_stderr and key.fileobj is process.stderr:
                            continue
                        size += len(chunk)
                        if size > limit:
                            raise OutputLimit("program output limit")
                        if key.fileobj is process.stdout:
                            output.extend(chunk)
                        else:
                            errors.extend(chunk)
                try:
                    code = process.wait(timeout=max(0.001, deadline - time.monotonic()))
                except subprocess.TimeoutExpired:
                    raise Refused("program timeout") from None
            if code != 0:
                raise ProgramFailed(bytes(errors))
            return bytes(output)
        finally:
            # macOS can report EPERM for a zombie-only group; cleanup must preserve the original outcome.
            with suppress(OSError):
                os.killpg(process.pid, signal.SIGKILL)
            with suppress(OSError):
                process.wait()
            with suppress(OSError):
                process.stdout.close()
            with suppress(OSError):
                process.stderr.close()


def run(program, fixed_args, values, *, positional=None, output_limit=config.MAX_RESULT, timeout=TIMEOUT):
    if program not in (config.GWS, config.ACTUAL):
        raise Refused("program unavailable")
    arguments = [program, *fixed_args]
    if positional is not None:
        prefix = ("actual", "--cache-ttl=86400", "--format=json")
        command = tuple(fixed_args)
        if program != config.ACTUAL:
            raise Refused("invalid positional argument")
        if command == (*prefix, "budgets", "month"):
            text(positional, 7)
            if not re.fullmatch(MONTH_PATTERN, positional):
                raise Refused("invalid month")
            try:
                date(int(positional[:4]), int(positional[5:]), 1)
            except ValueError:
                raise Refused("invalid month") from None
        elif command == (*prefix, "accounts", "balance"):
            text(positional, 36)
            if not re.fullmatch(UUID_PATTERN, positional):
                raise Refused("invalid account UUID")
        else:
            raise Refused("invalid positional argument")
        arguments.append(positional)
    for flag, value in values.items():
        if flag not in FLAGS:
            raise Refused("invalid flag")
        kind, maximum = FLAGS[flag]
        if type(value) is not kind:
            raise Refused("invalid input")
        if kind is str:
            text(value, maximum)
            if flag in IDS and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", value):
                raise Refused("invalid identifier")
        elif not (0 if flag == "offset" else 1) <= value <= maximum:
            raise Refused("invalid input")
        arguments.append(f"--{flag}={value}")
    return execute(arguments, limit=output_limit, timeout=timeout).decode("utf-8")
