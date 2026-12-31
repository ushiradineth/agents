"""Private configuration, anchored folders and content-free audit records."""

import json
import ctypes
import errno
import os
import stat
import sys
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

GWS = "@gwscli@"
ACTUAL = "@assistant@"
APPROVER = "@approver@"
PDFTEXT = "@pdftotext@"
PDFINFO = "@pdfinfo@"
PDFPNG = "@pdftoppm@"
OCR = "@tesseract@"
CERT = "@certificate@"
MAX_MESSAGE = 65536
MAX_RESULT = 262144
MAX_MAIL_RAW = 4 * 1024 * 1024
MAX_FILE = 25 * 1024 * 1024
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
DATALESS = getattr(stat, "SF_DATALESS", 0x40000000)


class Refused(ValueError):
    pass


class InvalidInput(Refused):
    pass


def text(value, maximum=1024):
    if (type(value) is not str or not value.strip() or len(value) > maximum
            or value.startswith(("@", "-")) or ".." in value.split("/")
            or any(unicodedata.category(c).startswith("C") or c in "\u2028\u2029" for c in value)):
        raise InvalidInput("invalid input")
    return value


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise Refused("duplicate key")
        result[key] = value
    return result


def decode(raw):
    def invalid(_):
        raise Refused("invalid JSON")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid)


def parts(path):
    text(path, 4096)
    result = path.split("/")
    if any(not p or p in (".", "..") or p.startswith(".") for p in result):
        raise InvalidInput("invalid path")
    return result


def directory_parts(path):
    if not path.startswith("/") or any(p in ("", ".", "..") for p in path[1:].split("/")):
        raise Refused("invalid directory")
    return path[1:].split("/")


def absolute_directory(path, create=False):
    components = directory_parts(path)
    fd = os.open("/", DIRECTORY)
    try:
        for component in components:
            if create:
                try:
                    os.mkdir(component, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(component, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        return fd
    except BaseException:
        os.close(fd)
        raise


def private(fd, directory=False):
    info = os.fstat(fd)
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise Refused("private storage unavailable")
    if not directory and info.st_nlink != 1:
        raise Refused("private storage unavailable")
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        libc.acl_get_fd.argtypes, libc.acl_get_fd.restype = [ctypes.c_int], ctypes.c_void_p
        libc.acl_free.argtypes = [ctypes.c_void_p]
        ctypes.set_errno(0)
        acl = libc.acl_get_fd(fd)
        if acl:
            libc.acl_free(acl)
            raise Refused("private storage has an ACL")
        if ctypes.get_errno() != errno.ENOENT:
            raise Refused("private storage unavailable")


class Folder:
    def __init__(self, path):
        text(path, 4096)
        self.path = path
        self.fd = absolute_directory(path)
        info = os.fstat(self.fd)
        self.identity = (info.st_dev, info.st_ino)

    def check(self):
        fd = absolute_directory(self.path)
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) != self.identity:
                raise Refused("folder changed")
        finally:
            os.close(fd)

    @contextmanager
    def open(self, path=None, directory=False):
        self.check()
        fd = os.dup(self.fd)
        try:
            components = parts(path) if path is not None else []
            for index, component in enumerate(components):
                is_dir = directory or index < len(components) - 1
                info = os.stat(component, dir_fd=fd, follow_symlinks=False)
                if not is_dir and getattr(info, "st_flags", 0) & DATALESS:
                    raise Refused("cloud-only file; not downloaded")
                flags = DIRECTORY if is_dir else os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                next_fd = os.open(component, flags, dir_fd=fd)
                os.close(fd)
                fd = next_fd
            yield fd
            self.check()
        finally:
            os.close(fd)


class Config:
    def __init__(self, *, open_folders=True):
        self.home = str(Path.home())
        parent = absolute_directory(self.home + "/.config/life")
        try:
            fd = os.open("config.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        finally:
            os.close(parent)
        with os.fdopen(fd, "rb") as source:
            private(source.fileno())
            if stat.S_IMODE(os.fstat(source.fileno()).st_mode) != 0o600:
                raise Refused("private storage unavailable")
            raw = source.read(MAX_MESSAGE + 1)
        if len(raw) > MAX_MESSAGE:
            raise Refused("invalid configuration")
        value = decode(raw)
        if type(value) is not dict or set(value) != {"folders", "calendar", "budget"}:
            raise Refused("invalid configuration")
        self.calendar = text(value["calendar"], 256)
        self.budget = value["budget"]
        if type(self.budget) is not bool or type(value["folders"]) is not list or len(value["folders"]) > 40:
            raise Refused("invalid configuration")
        self.folders = {}
        for folder in value["folders"]:
            if type(folder) is not dict or set(folder) != {"name", "path"}:
                raise Refused("invalid configuration")
            name = text(folder["name"], 80)
            if name in self.folders:
                raise Refused("duplicate folder")
            path = text(folder["path"], 4096)
            directory_parts(path)
            self.folders[name] = Folder(path) if open_folders else path


class Audit:
    def __init__(self, home):
        directory = absolute_directory(home + "/.local/state/life", create=True)
        try:
            private(directory, directory=True)
            self.fd = os.open("actions.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW
                              | os.O_NONBLOCK, 0o600, dir_fd=directory)
            private(self.fd)
        finally:
            os.close(directory)

    def write(self, tool, outcome):
        private(self.fd)
        entry = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                 "tool": tool, "outcome": outcome}
        data = (json.dumps(entry) + "\n").encode()
        if os.write(self.fd, data) != len(data):
            raise Refused("audit unavailable")
        os.fsync(self.fd)
