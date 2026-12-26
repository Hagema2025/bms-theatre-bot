"""Send opt-in AutoLock ntfy messages for freshly observed rule matches."""
import logging
import os
import re
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


def send_message(show, categories, seat_count):
    base = (os.environ.get("NTFY_URL") or "https://ntfy.sh").rstrip("/")
    topic = os.environ.get("NTFY_AUTOLOCK_TOPIC", "").strip().strip("/")
    if not base or not topic:
        return False
    url = str(show.get("url") or "")
    if not re.fullmatch(r"https://in\.bookmyshow\.com/movies/chennai/seat-layout/ET\d+/[A-Z0-9]+/\d+/\d{8}", url, re.I):
        logging.warning("AutoLock skipped an invalid seat-layout URL")
        return False
    dimension = "3D" if re.search(r"\b3D\b", str(show.get("dimension", "")), re.I) else "2D"
    body = (f"FORMAT={dimension}\n{url}\nCATEGORY=[{', '.join(categories)}]\n"
            f"SEAT_COUNT={seat_count}\nADJACENT=true")
    title = " ".join(f"AutoLock | {show.get('movie', '')} | {show.get('time', '')}".splitlines())
    headers = {"Title": title.encode("ascii", "replace").decode()[:250],
               "Priority": "high", "Click": url, "Content-Type": "text/plain; charset=utf-8"}
    token = os.environ.get("NTFY_TOKEN", "").strip()
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        req = Request(f"{base}/{topic}", data=body.encode("utf-8"), headers=headers, method="POST")
        with urlopen(req, timeout=15) as response:
            return response.status in (200, 201)
    except (HTTPError, URLError, OSError, ValueError) as exc:
        logging.warning("AutoLock ntfy delivery failed (%s)", type(exc).__name__)
        return False


def migrate_autolock_records(state):
    """Move legacy category markers to their owning rule, discarding orphaned markers."""
    for dates in state.values():
        for shows in dates.values():
            for show in shows.values():
                marks = {m.get("rule_id"): m for m in show.get("tracked_by_rules") or []}
                for category, info in (show.get("classes") or {}).items():
                    old = info.pop("autolock_ntfy", None)
                    if not isinstance(old, dict):
                        continue
                    mark = marks.get(old.get("rule_id"))
                    if mark is not None:
                        record = {k: v for k, v in old.items() if k != "rule_id"}
                        mark.setdefault("autolock_ntfy", {}).setdefault(category, record)


def movie_settings(settings, title, selected_titles=()):
    """Resolve title overrides, then the general matched-movie profile."""
    overrides = settings.get("movies") or {}
    name = str(title or "").strip().casefold()
    exact = [v for k, v in overrides.items() if k.strip().casefold() == name]
    matches = exact or [v for k, v in overrides.items() if k.strip() and k.strip().casefold() in name]
    if len(matches) > 1:
        return {"enabled": False}
    if len(matches) == 1:
        override = matches[0]
    else:
        is_selected = any(str(k).strip() and str(k).strip().casefold() in name for k in selected_titles)
        override = {} if is_selected else (settings.get("matching") or {})
    if not isinstance(override, dict):
        override = {}
    return override


def schedule_allows(settings, start):
    """Apply optional per-movie AutoLock date/time entries in India time."""
    if not settings.get("windows_enabled"):
        return True
    windows = settings.get("windows") or []
    if not windows:
        return False
    local = start.astimezone(ZoneInfo("Asia/Kolkata"))
    date, minute = local.date().isoformat(), local.hour * 60 + local.minute
    for window in windows:
        if not isinstance(window, dict) or window.get("date") != date:
            continue
        try:
            begin_time = datetime.strptime(window.get("from") or "", "%H:%M")
            end_time = datetime.strptime(window.get("to") or "", "%H:%M")
            begin = begin_time.hour * 60 + begin_time.minute
            end = end_time.hour * 60 + end_time.minute
        except (TypeError, ValueError):
            continue
        if begin <= minute <= end:
            return True
    return False


def send_autolock(state, rules_by_id, observed_categories, now, deliver=send_message, hits=()):
    """One successful notification per rule, show and seat category."""
    migrate_autolock_records(state)
    if deliver is send_message and not os.environ.get("NTFY_AUTOLOCK_TOPIC", "").strip():
        if any((rule.get("autolock") or {}).get("enabled") for rule in rules_by_id.values()):
            logging.warning("AutoLock is enabled but NTFY_AUTOLOCK_TOPIC is not configured")
        return 0
    # Alert delivery can fail, leaving the saved status unchanged for a retry.
    # Use the freshly observed hit for availability in that case as well.
    live_hits = {(h["venue"], h["date"], h["session"], h["category"]): h for h in hits}
    sent = 0
    for venue, dates in state.items():
        for date, shows in dates.items():
            for sid, show in shows.items():
                if show.get("removed"):
                    continue
                try:
                    show_start = datetime.fromisoformat(show.get("start") or "")
                    if show_start <= now:
                        continue
                except (TypeError, ValueError):
                    continue
                for mark in show.get("tracked_by_rules") or []:
                    rule = rules_by_id.get(mark.get("rule_id"))
                    if not rule:
                        continue
                    settings = rule.get("autolock") or {}
                    override = movie_settings(settings, show.get("movie"), rule.get("movies") or [])
                    if not schedule_allows(override, show_start):
                        continue
                    movie_enabled, movie_venues = override.get("enabled", True), override.get("venues") or {}
                    venue_settings = movie_venues.get(venue, (settings.get("venues") or {}).get(venue)) or {}
                    if not settings.get("enabled") or not movie_enabled or not venue_settings.get("enabled"):
                        continue
                    try:
                        count = int(override.get("seat_count", 2) if override.get("seat_mode") == "movie"
                                    else venue_settings.get("seat_count", 2))
                        if not 1 <= count <= 100:
                            continue
                    except (TypeError, ValueError):
                        continue
                    categories = []
                    records = mark.get("autolock_ntfy") or {}
                    for category, info in (show.get("classes") or {}).items():
                        key = (venue, date, sid, category)
                        if key not in observed_categories or category in records:
                            continue
                        live = live_hits.get(key, info)
                        if str(live.get("status")) not in ("1", "2", "3"):
                            continue
                        try:
                            price = float(live.get("price") or 0)
                            if price <= 0:
                                continue
                            if rule.get("mode") == "budget" and price > float(rule.get("max_price") or 0):
                                continue
                        except (TypeError, ValueError):
                            continue
                        categories.append(category)
                    if categories and deliver(show, categories, count):
                        records = mark.setdefault("autolock_ntfy", {})
                        for category in categories:
                            records[category] = {"sent_at": now.isoformat(timespec="seconds"),
                                                 "seat_count": count}
                        sent += 1
    return sent
