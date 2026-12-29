"""The read surface. CLI commands and flags are selected here, never by a caller."""

import base64
import heapq
import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

import config
from config import Refused, parts
from run import MONTH_PATTERN, UUID_PATTERN, OutputLimit, execute, run


def string(maximum=256, **extra):
    return {"type": "string", "minLength": 1, "maxLength": maximum, **extra}


def integer(maximum, minimum=1):
    return {"type": "integer", "minimum": minimum, "maximum": maximum}


def schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def variants(branches, selector):
    properties = {key: value for branch in branches for key, value in branch["properties"].items()}
    properties[selector] = string(enum=[value for branch in branches
                                       for value in branch["properties"][selector]["enum"]])
    return schema(properties, (selector,))


ID = string(pattern=r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")
QUERY = string(1024)
PAGE = {"limit": integer(50), "page_token": string(2048)}
DATE = string(10, pattern=r"^\d{4}-\d{2}-\d{2}$")
TABLE = string(enum=["transactions", "accounts", "categories", "payees", "rules", "schedules"])
MONTH = string(7, pattern="^" + MONTH_PATTERN + "$")
UUID = string(36, pattern="^" + UUID_PATTERN + "$")


class PlainHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output, self.link, self.hidden = [], "", 0

    def finish_link(self):
        if self.link:
            self.output.append(" <" + self.link + ">")
        self.link = ""

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if self.hidden:
            return
        if tag == "a":
            self.finish_link()
            self.link = next((value for name, value in attrs if name == "href"), "") or ""
        if tag in ("p", "br", "div", "li", "tr"):
            self.output.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag == "a":
            self.finish_link()

    def handle_data(self, data):
        if not self.hidden:
            self.output.append(data)

    def close(self):
        super().close()
        self.finish_link()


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
                parser.close()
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


def gws(arguments, values, *, output_limit=config.MAX_RESULT):
    raw = run(config.GWS, arguments, values, output_limit=output_limit)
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
    base = tuple(parts(request["path"])) if "path" in request else ()
    scope = hashlib.sha256(json.dumps([request["folder"], base, folder.identity]).encode()).hexdigest()
    after = ()
    if "cursor" in request:
        try:
            version, token_scope, token = request["cursor"].split(".", 2)
            if version != "c1" or token_scope != scope:
                raise ValueError()
            after = tuple(os.fsdecode(base64.b64decode(token, altchars=b"-_", validate=True)).split("/"))
            if (not 1 <= len(after) <= 17 or any(not name or len(name) > 255
                    or name in (".", "..") or "\0" in name for name in after)):
                raise ValueError()
        except (ValueError, UnicodeError):
            raise Refused("invalid listing cursor") from None
    entries, depth_limited = [], []
    visited, skipped, data_bytes, last = 0, 0, 0, after
    limit = request.get("limit", 50)

    def reserve(value):
        nonlocal data_bytes
        size = len(json.dumps(value))
        if data_bytes + size > config.MAX_RESULT // 4:
            return False
        data_bytes += size
        return True

    def walk(fd, prefix, depth):
        nonlocal visited, skipped, last
        with os.scandir(fd) as source:
            names = heapq.nsmallest(2000 - visited + 2, (
                entry.name for entry in source
                if prefix + (entry.name,) > after or after[:len(prefix) + 1] == prefix + (entry.name,)))
        for name in names:
            key = prefix + (name,)
            ancestor = key <= after
            if not ancestor:
                if visited >= 2000 or len(entries) + len(depth_limited) >= limit:
                    return False
                visited += 1
            path = "/".join(base + key)
            try:
                parts(name)
                config.text(path, 4096)
            except config.InvalidInput:
                if not ancestor:
                    skipped += 1
                    last = key
                continue
            try:
                info = os.stat(name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    if depth >= 16:
                        if not ancestor:
                            if not reserve(path):
                                return False
                            depth_limited.append(path)
                            last = key
                        continue
                    if not ancestor:
                        last = key
                    child = os.open(name, config.DIRECTORY, dir_fd=fd)
                    try:
                        if not walk(child, key, depth + 1):
                            return False
                    finally:
                        os.close(child)
                elif not ancestor:
                    if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and Path(name).suffix.lower() in TEXT_TYPES | {".pdf"}:
                        row = {"path": path, "bytes": info.st_size,
                               "cloud_only": bool(getattr(info, "st_flags", 0) & config.DATALESS)}
                        if not reserve(row):
                            return False
                        entries.append(row)
                    else:
                        skipped += 1
                    last = key
            except OSError:
                if not ancestor:
                    skipped += 1
                    last = key
        return True

    with folder.open(request.get("path"), directory=True) as fd:
        complete = walk(fd, (), 0)
    # The cursor chooses only a comparison position, never a filesystem path to open.
    cursor = None if complete else "c1." + scope + "." + base64.urlsafe_b64encode(os.fsencode("/".join(last))).decode()
    return {"files": entries, "skipped": skipped, "scanned": visited,
            "incomplete": not complete or bool(depth_limited), "next_cursor": cursor,
            "depth_limited": depth_limited}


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
    metadata = {}
    if suffix == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise Refused("invalid PDF")
        page, count = request.get("page", 1), request.get("pages", 1)
        chunks = []
        with tempfile.TemporaryDirectory(prefix="life-pdf-") as temporary:
            scratch = Path(temporary).resolve()
            source = scratch / "input.pdf"
            source.write_bytes(data)
            info = execute([config.PDFINFO, str(source)]).decode("utf-8")
            counts = re.findall(r"^Pages:\s+([0-9]{1,10})\s*$", info, re.MULTILINE)
            if not counts or int(counts[-1]) < 1:
                raise Refused("PDF page count unavailable")
            total = int(counts[-1])
            metadata = {"page_count": total, "pages_read": [], "next_page": None,
                        "page_out_of_range": page > total}
            if page > total:
                return {"text": "", "total_chars": 0, "next_offset": None, **metadata}
            last = min(page + count - 1, total)
            for number in range(page, last + 1):
                bounds = ["-f", str(number), "-l", str(number)]
                extracted = execute([config.PDFTEXT, *bounds, "-layout", str(source), "-"])
                if len(extracted.strip()) < 40:
                    prefix = str(scratch / "page")
                    execute([config.PDFPNG, *bounds, "-r", "150", "-scale-to", "1800", "-singlefile", "-png", str(source), prefix])
                    extracted = execute([config.OCR, prefix + ".png", "stdout", "-l", "eng"])
                chunks.append(extracted.decode("utf-8"))
                metadata["pages_read"].append(number)
            metadata["next_page"] = last + 1 if last < total else None
        content = "\n".join(chunks)
    else:
        if "page" in request or "pages" in request:
            raise Refused("PDF paging requires a PDF")
        content = data.decode("utf-8")
    start, limit = request.get("offset", 0), request.get("limit", 12000)
    if start > len(content):
        raise Refused("offset beyond content")
    return {"text": content[start:start + limit], "total_chars": len(content),
            "next_offset": start + limit if start + limit < len(content) else None, **metadata}


BUDGET = {name: {} for name in (
    "accounts list", "budgets list", "budgets months", "categories list", "category-groups list",
    "payees list", "payees common", "tags list", "rules list", "schedules list", "query tables", "server version")}
BUDGET.update({
    "budgets month": {"month": MONTH},
    "accounts balance": {"account": UUID},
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
    positional = None
    if command == "budgets month":
        positional = values.pop("month")
    elif command == "accounts balance":
        positional = values.pop("account")
    # Actual may post owner-scheduled automatic transactions when opening a budget; the owner accepted this effect.
    return config.decode(run(config.ACTUAL, ("actual", "--cache-ttl=86400", "--format=json", *command.split()),
                             values, positional=positional).encode())


def register(registry, settings):
    add = registry.register_read
    add("mail_search", schema({"query": QUERY, **PAGE}, ("query",)),
        lambda r: gws(("gmail", "search_threads"), {**workspace(r), "query": r["query"]}))
    add("mail_read", schema({"kind": string(enum=["message", "thread", "labels"]), "id": ID,
                             "offset": integer(config.MAX_MAIL_RAW * 2, 0), "limit": integer(8000)}, ("kind",)),
        mail_read, description="kind=message or thread requires id; optional offset and limit (up to 8000) "
        "page through converted mail text using next_offset. kind=labels accepts no other fields.")
    calendar_schemas = [schema({"operation": string(enum=["list"]), **PAGE, "query": QUERY,
                        "start": string(40), "end": string(40), "time_zone": string(80)}, ("operation",)),
                schema({"operation": string(enum=["search"]), "query": QUERY, **PAGE}, ("operation", "query")),
                schema({"operation": string(enum=["get"]), "id": ID}, ("operation", "id"))]
    add("calendar_read", variants(calendar_schemas, "operation"), lambda r: calendar_read(settings, r),
        validation={"oneOf": calendar_schemas}, description="operation=list accepts optional query, start, end, "
        "time_zone, limit and page_token. operation=search requires query and accepts limit/page_token; "
        "it requires the primary calendar. operation=get requires id and accepts no other fields.")
    add("drive_search", schema({"query": QUERY, **PAGE}, ("query",)),
        lambda r: gws(("drive", "search_files"), {**workspace(r), "query": r["query"]}))
    add("drive_read", schema({"id": ID}, ("id",)),
        lambda r: gws(("drive", "read_file_content", "--includeComments=false"), {"fileId": r["id"]}))
    folder = string(80, **({"enum": list(settings.folders)} if settings.folders else {}))
    add("files_list", schema({"folder": folder, "path": string(4096), "limit": integer(100),
                              "cursor": string(32768)}, ("folder",)), lambda r: files_list(settings, r),
        description="List supported files in stable depth-first name order. folder is required; path is an "
        "optional subdirectory. Reuse next_cursor with the same folder/path to continue an incomplete result. "
        "skipped counts omitted entries. depth_limited lists subdirectories to visit with path.")
    add("file_read", schema({"folder": folder, "path": string(4096), "offset": integer(config.MAX_FILE, 0),
                             "limit": integer(12000), "page": integer(10000), "pages": integer(3)}, ("folder", "path")),
        lambda r: file_read(settings, r), description="Read a configured folder-relative path. Text supports "
        "offset/limit. PDFs accept page and pages (up to 3), report page_count, pages_read and next_page, "
        "and use English OCR when needed. A page past the end returns page_out_of_range and empty text.")
    budget_schemas = [
        schema({"command": string(enum=[name]), **fields},
               ("command", *[f for f in fields if f not in ("limit", "offset")]))
        for name, fields in BUDGET.items()]
    add("budget_read", variants(budget_schemas, "command"), lambda r: budget_read(settings, r),
        validation={"oneOf": budget_schemas}, description="Select a fixed read command. transactions list "
        "requires account, start and end (YYYY-MM-DD). budgets month requires month (YYYY-MM). accounts "
        "balance requires account (lowercase UUID). server get-id requires type and name. query run requires "
        "table and accepts limit/offset. All other commands accept only command; no extra fields are allowed.")


def mail_read(request):
    kind = request["kind"]
    if (kind == "labels") != ("id" not in request):
        raise Refused("id required only for message or thread")
    if kind == "labels":
        if set(request) != {"kind"}:
            raise Refused("labels accepts no other fields")
        return gws(("gmail", "list_labels"), {})
    values = {kind + "Id": request["id"]}
    message_format = "FULL_CONTENT"
    try:
        content = gws(("gmail", "get_" + kind, "--messageFormat=FULL_CONTENT"), values,
                      output_limit=config.MAX_MAIL_RAW)
    except OutputLimit:
        message_format = "PLAIN_TEXT"
        content = gws(("gmail", "get_" + kind, "--messageFormat=PLAIN_TEXT"), values,
                      output_limit=config.MAX_MAIL_RAW)
    text = json.dumps(content, ensure_ascii=False, separators=(",", ":"))
    start, limit = request.get("offset", 0), request.get("limit", 8000)
    if start > len(text):
        raise Refused("offset beyond content")
    return {"text": text[start:start + limit], "total_chars": len(text), "message_format": message_format,
            "next_offset": start + limit if start + limit < len(text) else None}
