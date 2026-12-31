"""Content-minimal calendar JSON for a local panel, without a model."""

import json
import os
import re
import signal
import time
import unicodedata
from datetime import date, datetime, time as midnight, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

import config
from run import ProgramFailed, run

ERRORS = ("off", "login", "offline", "failed")


def local_zone():
    # /etc/localtime is macOS's system zone, including future clock changes.
    with open("/etc/localtime", "rb") as source:
        return ZoneInfo.from_file(source)


def milliseconds(value):
    return int(value.timestamp() * 1000)


def day_bounds(now, zone):
    today = now.astimezone(zone).date()
    return (datetime.combine(today, midnight(), zone),
            datetime.combine(today + timedelta(days=1), midnight(), zone))


class PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.output, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden += 1
        if tag in ("br", "p", "div", "li") and not self.hidden:
            self.output.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        if tag in ("p", "div", "li") and not self.hidden:
            self.output.append(" ")

    def handle_data(self, value):
        if not self.hidden:
            self.output.append(value)


def plain(value):
    if value is None:
        return ""
    if type(value) is not str:
        raise config.Refused("invalid event text")
    parser = PlainText()
    parser.feed(value)
    parser.close()
    value = "".join(parser.output)
    value = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]", "", value)
    value = "".join(" " if c.isspace() else c for c in value
                    if not unicodedata.category(c).startswith("C") or c.isspace())
    return " ".join(value.split())


def event_time(value, zone):
    if type(value) is not dict:
        raise config.Refused("invalid event time")
    if "date" in value and "dateTime" not in value:
        return milliseconds(datetime.combine(date.fromisoformat(value["date"]), midnight(), zone)), True
    if "dateTime" in value and "date" not in value:
        parsed = datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(value["timeZone"]) if value.get("timeZone") else zone)
        return milliseconds(parsed), False
    raise config.Refused("invalid event time")


def item(event, at, until, zone):
    if type(event) is not dict:
        raise config.Refused("invalid event")
    if event.get("status") == "cancelled":
        return None
    attendees = event.get("attendees", [])
    if type(attendees) is not list or any(type(a) is not dict for a in attendees):
        raise config.Refused("invalid attendees")
    if any(a.get("self") is True and a.get("responseStatus") == "declined" for a in attendees):
        return None
    start, all_day = event_time(event.get("start"), zone)
    end = None
    if event.get("end") is not None:
        end, end_all_day = event_time(event["end"], zone)
        if end_all_day != all_day or end <= start:
            raise config.Refused("invalid event range")
    if start >= until or (end is not None and end <= at) or (end is None and start < at):
        return None
    title = plain(event.get("summary"))[:120] or "Busy"
    location = plain(event.get("location"))
    if re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*:\S|//|www\.|[^\s/]+\.[a-z]{2,}(?:[/:?#]|$))", location):
        location = ""
    return {"title": title, "detail": location[:120], "when": start, "end": end, "allDay": all_day}


def today(settings, at, now, zone, deadline):
    _, end = day_bounds(now, zone)
    values = {"calendarId": settings.calendar, "startTime": now.isoformat(),
              "endTime": end.isoformat(), "orderBy": "startTime", "pageSize": 50}
    items, tokens = [], set()
    while True:
        raw = run(config.GWS, ("calendar", "list_events"), values,
                  timeout=max(0.001, deadline - time.monotonic()))
        page = config.decode(raw.encode("utf-8"))
        if type(page) is not dict or type(page.get("events", [])) is not list:
            raise config.Refused("invalid calendar response")
        for event in page.get("events", []):
            entry = item(event, at, milliseconds(end), zone)
            if entry is not None:
                items.append(entry)
        items.sort(key=lambda e: (not e["allDay"], e["when"]))
        del items[5:]
        token = page.get("nextPageToken")
        if token is None or token == "":
            return {"at": at, "dataAt": at, "items": items}
        config.text(token, 2048)
        if token in tokens:
            raise config.Refused("repeated calendar page")
        tokens.add(token)
        values["pageToken"] = token


def sample(kind, at):
    if kind == "money":
        return {"at": at, "dataAt": None, "sample": True, "spent": 123450,
                "budget": 200000, "currency": None, "decimals": 2,
                "items": [{"title": "Groceries", "detail": "", "when": None,
                           "spent": 45050, "budget": 60000},
                          {"title": "Transport", "detail": "", "when": None,
                           "spent": 21000, "budget": 20000}]}
    zone = local_zone()
    start, end = day_bounds(datetime.fromtimestamp(at / 1000, zone), zone)
    return {"at": at, "dataAt": at, "sample": True,
            "items": [{"title": "Sample holiday", "detail": "", "when": milliseconds(start),
                       "end": milliseconds(end), "allDay": True},
                      {"title": "Sample dentist", "detail": "12 Example Street",
                       "when": at + 45 * 60000, "end": at + 75 * 60000, "allDay": False}]}


def program_error(failure):
    message = failure.stderr.decode("utf-8", errors="replace")
    calendar_failure = 'failed listing tools on server "calendar":' in message
    if ("failed to obtain token source: no valid cached token found." in message
            or calendar_failure and "JSON-RPC error 401:" in message):
        return "login"
    if (calendar_failure
            and "dial tcp " in message and "connect: connection refused" in message):
        return "offline"
    return "failed"


def timeout(*_):
    raise config.Refused("widget timeout")


def main(arguments, started):
    at = int(time.time() * 1000)
    result = {"at": at, "error": "failed"}
    audit = None
    sampled = False
    signal.signal(signal.SIGALRM, timeout)
    signal.setitimer(signal.ITIMER_REAL, max(0.001, started + 9 - time.monotonic()))
    try:
        if not arguments or arguments[0] not in ("today", "money") or len(arguments) not in (1, 2):
            raise config.Refused("invalid widget arguments")
        kind = arguments[0]
        if len(arguments) == 2:
            if arguments[1] not in ("--sample", *("--sample=" + e for e in ERRORS)):
                raise config.Refused("invalid sample argument")
            sampled = True
            result = (sample(kind, at) if arguments[1] == "--sample" else
                      {"at": at, "error": arguments[1].split("=", 1)[1], "sample": True})
        elif kind == "money":
            result["error"] = "off"
        else:
            audit = config.Audit(str(Path.home()))
            try:
                settings = config.Config(open_folders=False)
            except FileNotFoundError:
                result["error"] = "off"
            else:
                zone = local_zone()
                result = today(settings, at, datetime.fromtimestamp(at / 1000, zone), zone, started + 8)
    except ProgramFailed as failure:
        result = {"at": at, "error": program_error(failure)}
    except (Exception, KeyboardInterrupt):
        result = {"at": at, "error": "failed"}
    finally:
        try:
            if audit is not None:
                audit.write("widget_today", result.get("error", "ok"))
        except (Exception, KeyboardInterrupt):
            result = {"at": at, "error": "failed"}
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            if audit is not None:
                os.close(audit.fd)
    if sampled:
        result["sample"] = True
    return emit(result)


def emit(result):
    print(json.dumps(result, ensure_ascii=True, separators=(",", ":")))
    return 1 if "error" in result else 0
