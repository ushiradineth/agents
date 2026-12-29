"""The read surface. CLI commands and flags are selected here, never by a caller."""

import os
import stat
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import config
from config import Refused, parts
from run import execute, run


def string(maximum=256, **extra):
    return {"type": "string", "minLength": 1, "maxLength": maximum, **extra}


def integer(maximum, minimum=1):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def variants(branches):
    return {**schema({key: value for branch in branches for key, value in branch["properties"].items()}),
            "oneOf": branches}


ID = string(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")
QUERY = string(1024)
PAGE = {"limit": integer(50), "page_token": string(2048)}
DATE = string(10, pattern=r"^\d{4}-\d{2}-\d{2}$")
TABLE = string(enum=["transactions", "accounts", "categories", "payees", "rules", "schedules"])


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output, self.links, self.hidden = [], [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if self.hidden:
            return
        if tag == "a":
            self.links.append(dict(attrs).get("href", ""))
        if tag in ("p", "br", "div", "li", "tr"):
            self.output.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag == "a" and self.links:
            self.output.append(" <" + self.links.pop() + ">")

    def handle_data(self, data):
        if not self.hidden:
            self.output.append(data)


def plain(value):
    if type(value) is list:
        return [plain(v) for v in value]
    if type(value) is dict:
        result = {}
        for key, child in value.items():
            if key in ("attachments", "attachmentIds", "raw", "rawBody"):
                continue
            if key in ("htmlBody", "html", "bodyHtml") and type(child) is str:
                parser = PlainHTML()
                parser.feed(child)
                child = "".join(parser.output)
                key = "convertedText"
            result[key] = plain(child)
        return result
    return value


def workspace(request):
    limit = request.get("limit", 20)
    values = {"pageSize": limit}
    if "page_token" in request:
        values["pageToken"] = request["page_token"]
    return values


def gws(arguments, values):
    raw = run(config.GWS, arguments, values)
    return plain(config.decode(raw.encode("utf-8")))


def calendar_read(settings, request):
    command = request["operation"]
    if command == "search":
        if settings.calendar != "primary":
            raise Refused("semantic search requires the primary calendar; use list with query")
        return gws(("calendar", "search_events"), {**workspace(request), "query": request["query"]})
    values = {"calendarId": settings.calendar}
    if command == "get":
        return gws(("calendar", "get_event"), {**values, "eventId": request["id"]})
    values.update(workspace(request))
    for source, target in (("query", "fullText"), ("start", "startTime"), ("end", "endTime"), ("time_zone", "timeZone")):
        if source in request:
            values[target] = request[source]
    for key in ("start", "end"):
        if key in request:
            datetime.fromisoformat(request[key])
    if "start" in request and "end" in request:
        if datetime.fromisoformat(request["start"]) >= datetime.fromisoformat(request["end"]):
            raise Refused("invalid time range")
    return gws(("calendar", "list_events"), values)


TEXT_TYPES = {"", ".txt", ".md", ".csv", ".json", ".log", ".rst", ".yaml", ".yml", ".xml", ".html"}


def regular(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise Refused("regular file with one link required")


def files_list(settings, request):
    folder = settings.folders[request["folder"]]
    entries = []
    visited = 0

    def walk(fd, prefix, depth):
        nonlocal visited
        with os.scandir(fd) as source:
            for entry in source:
                visited += 1
                if visited > 2000 or depth > 16:
                    raise Refused("folder listing limit")
                if entry.name.startswith("."):
                    continue
                parts(entry.name)
                info = entry.stat(follow_symlinks=False)
                path = prefix + entry.name
                if stat.S_ISDIR(info.st_mode):
                    child = os.open(entry.name, config.DIRECTORY, dir_fd=fd)
                    try:
                        walk(child, path + "/", depth + 1)
                    finally:
                        os.close(child)
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and Path(path).suffix.lower() in TEXT_TYPES | {".pdf"}:
                    entries.append({"path": path, "bytes": info.st_size,
                                    "cloud_only": bool(getattr(info, "st_flags", 0) & config.DATALESS)})
                    if len(entries) >= request.get("limit", 50):
                        return
                if len(entries) >= request.get("limit", 50):
                    return
    with folder.open(request.get("path"), directory=True) as fd:
        prefix = request["path"] + "/" if "path" in request else ""
        walk(fd, prefix, 0)
    return {"files": entries, "limit_reached": len(entries) >= request.get("limit", 50)}


def file_read(settings, request):
    folder, path = settings.folders[request["folder"]], request["path"]
    suffix = Path(path).suffix.lower()
    if suffix not in TEXT_TYPES | {".pdf"}:
        raise Refused("unsupported file type")
    with folder.open(path) as fd:
        before = os.fstat(fd)
        regular(before)
        if getattr(before, "st_flags", 0) & config.DATALESS:
            raise Refused("cloud-only file; not downloaded")
        if before.st_size > config.MAX_FILE:
            raise Refused("file size limit")
        data = bytearray()
        while chunk := os.read(fd, min(65536, config.MAX_FILE + 1 - len(data))):
            data.extend(chunk)
            if len(data) > config.MAX_FILE:
                raise Refused("file size limit")
        after = os.fstat(fd)
        regular(after)
        if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
            raise Refused("file changed")
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise Refused("invalid PDF")
        page, count = request.get("page", 1), request.get("pages", 1)
        chunks = []
        with tempfile.TemporaryDirectory(prefix="life-pdf-") as temporary:
            scratch = Path(temporary).resolve()
            source = scratch / "input.pdf"
            source.write_bytes(data)
            for number in range(page, page + count):
                bounds = ["-f", str(number), "-l", str(number)]
                extracted = execute([config.PDFTEXT, *bounds, "-layout", str(source), "-"])
                if len(extracted.strip()) < 40:
                    prefix = str(scratch / "page")
                    execute([config.PDFPNG, *bounds, "-r", "150", "-scale-to", "1800", "-singlefile", "-png", str(source), prefix])
                    extracted = execute([config.OCR, prefix + ".png", "stdout", "-l", "eng"])
                chunks.append(extracted.decode("utf-8"))
        content = "\n".join(chunks)
    else:
        if "page" in request or "pages" in request:
            raise Refused("PDF paging requires a PDF")
        content = data.decode("utf-8")
    start, limit = request.get("offset", 0), request.get("limit", 12000)
    if start > len(content):
        raise Refused("offset beyond content")
    return {"text": content[start:start + limit], "total_chars": len(content),
            "next_offset": start + limit if start + limit < len(content) else None}


BUDGET = {name: {} for name in (
    "accounts list", "budgets list", "budgets months", "categories list", "category-groups list",
    "payees list", "payees common", "tags list", "rules list", "schedules list", "query tables", "server version")}
BUDGET.update({
    "transactions list": {"account": ID, "start": DATE, "end": DATE},
    "server get-id": {"type": string(enum=["accounts", "categories", "payees", "schedules"]), "name": string()},
    "query run": {"table": TABLE, "limit": integer(100), "offset": integer(100000, 0)},
})


def budget_read(settings, request):
    if not settings.budget:
        raise Refused("budget disabled")
    command = request["command"]
    values = {key: value for key, value in request.items() if key != "command"}
    if command == "transactions list":
        if datetime.fromisoformat(request["start"]) > datetime.fromisoformat(request["end"]):
            raise Refused("invalid date range")
    if command == "query run":
        values.setdefault("limit", 100)
    # Actual may post owner-scheduled automatic transactions when opening a budget; the owner accepted this effect.
    return config.decode(run(config.ACTUAL, ("actual", "--cache-ttl=86400", "--format=json", *command.split()), values).encode())


def register(registry, settings):
    add = registry.register_read
    add("mail_search", schema({"query": QUERY, **PAGE}, ("query",)),
        lambda r: gws(("gmail", "search_threads"), {**workspace(r), "query": r["query"]}))
    add("mail_read", schema({"kind": string(enum=["message", "thread", "labels"]), "id": ID}, ("kind",)),
        lambda r: mail_read(r))
    calendar_schemas = [schema({"operation": string(enum=["list"]), **PAGE, "query": QUERY,
                        "start": string(40), "end": string(40), "time_zone": string(80)}, ("operation",)),
                schema({"operation": string(enum=["search"]), "query": QUERY, **PAGE}, ("operation", "query")),
                schema({"operation": string(enum=["get"]), "id": ID}, ("operation", "id"))]
    add("calendar_read", variants(calendar_schemas), lambda r: calendar_read(settings, r))
    add("drive_search", schema({"query": QUERY, **PAGE}, ("query",)),
        lambda r: gws(("drive", "search_files"), {**workspace(r), "query": r["query"]}))
    add("drive_read", schema({"id": ID}, ("id",)),
        lambda r: gws(("drive", "read_file_content", "--includeComments=false"), {"fileId": r["id"]}))
    folder = string(80, **({"enum": list(settings.folders)} if settings.folders else {}))
    add("files_list", schema({"folder": folder, "path": string(4096), "limit": integer(100)}, ("folder",)),
        lambda r: files_list(settings, r))
    add("file_read", schema({"folder": folder, "path": string(4096), "offset": integer(config.MAX_FILE, 0),
                             "limit": integer(12000), "page": integer(10000), "pages": integer(3)}, ("folder", "path")),
        lambda r: file_read(settings, r))
    add("budget_read", variants([
        schema({"command": string(enum=[name]), **fields},
               ("command", *[f for f in fields if f not in ("limit", "offset")]))
        for name, fields in BUDGET.items()]), lambda r: budget_read(settings, r))


def mail_read(request):
    kind = request["kind"]
    if (kind == "labels") != ("id" not in request):
        raise Refused("id required only for message or thread")
    if kind == "labels":
        return gws(("gmail", "list_labels"), {})
    return gws(("gmail", "get_" + kind, "--messageFormat=FULL_CONTENT"), {kind + "Id": request["id"]})
