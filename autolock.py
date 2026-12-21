"""Send opt-in AutoLock ntfy messages for freshly observed rule matches."""
import logging
import os
import re
from collections import defaultdict
from datetime import datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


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


def send_autolock(state, rules_by_id, observed_categories, now, deliver=send_message):
    """One successful notification per show category, even when rules overlap."""
    if deliver is send_message and not os.environ.get("NTFY_AUTOLOCK_TOPIC", "").strip():
        if any((rule.get("autolock") or {}).get("enabled") for rule in rules_by_id.values()):
            logging.warning("AutoLock is enabled but NTFY_AUTOLOCK_TOPIC is not configured")
        return 0
    sent = 0
    for venue, dates in state.items():
        for date, shows in dates.items():
            for sid, show in shows.items():
                if show.get("removed"):
                    continue
                try:
                    if datetime.fromisoformat(show.get("start") or "") <= now:
                        continue
                except (TypeError, ValueError):
                    continue
                groups = defaultdict(list)
                for category, info in (show.get("classes") or {}).items():
                    if (venue, date, sid, category) not in observed_categories:
                        continue
                    if str(info.get("status")) not in ("1", "2", "3") or info.get("autolock_ntfy"):
                        continue
                    for mark in show.get("tracked_by_rules") or []:
                        rule = rules_by_id.get(mark.get("rule_id"))
                        if not rule:
                            continue
                        settings = rule.get("autolock") or {}
                        if not settings.get("enabled"):
                            continue
                        venue_settings = (settings.get("venues") or {}).get(venue) or {}
                        if not venue_settings.get("enabled"):
                            continue
                        try:
                            count = int(venue_settings.get("seat_count", 2))
                            price = float(info.get("price") or 0)
                            if not 1 <= count <= 100 or price <= 0:
                                continue
                            if rule.get("mode") == "budget" and price > float(rule.get("max_price") or 0):
                                continue
                        except (TypeError, ValueError):
                            continue
                        groups[count].append((category, info, mark.get("rule_id")))
                        break
                for count, entries in groups.items():
                    if deliver(show, [entry[0] for entry in entries], count):
                        for _, info, rule_id in entries:
                            info["autolock_ntfy"] = {"sent_at": now.isoformat(timespec="seconds"),
                                                     "rule_id": rule_id, "seat_count": count}
                        sent += 1
    return sent
