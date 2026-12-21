"""Build the small poster catalog used by the rule editor from saved BMS responses."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlparse

from check_chennai_movies import poster_release


def read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cards(widget):
    if widget.get("id") == "COMING_SOON_WEB":
        return
    yield from widget.get("cards") or []
    for child in widget.get("childWidgets") or []:
        if isinstance(child, dict):
            yield from cards(child)


def build(snapshot, fallback, previous):
    old = previous.get("movies") or fallback.get("movies") or []
    result = {(m.get("status"), m.get("code") or m.get("title")): dict(m) for m in old if m.get("title")}
    detail_dates = {m.get("code"): m for m in old if m.get("release_date_source") == "movie_details"}
    current = snapshot.get("current")
    pages = snapshot.get("pages") or []
    for status, responses in (("now_showing", [current] if current else []), ("upcoming", pages)):
        if not responses:
            continue
        result = {k: v for k, v in result.items() if k[0] != status}
        for response in responses:
            for widget in response.get("listings") or []:
                for card in cards(widget):
                    if status == "now_showing" and card.get("styleId") != "listings-movie-card-style":
                        continue
                    url = card.get("ctaUrl") or ""
                    match = re.search(r"/(ET\d+)(?:[/?#]|$)", url, re.I)
                    fields = [", ".join(c["text"] for c in f.get("components", []) if c.get("type") == "text" and c.get("text"))
                              for f in card.get("text") or []]
                    if not match or not fields or not fields[0]:
                        continue
                    code = match[1].upper()
                    image = (card.get("image") or {}).get("url") or ""
                    parsed = urlparse(image)
                    host = parsed.hostname or ""
                    if parsed.scheme != "https" or not (host == "bmscdn.com" or host.endswith(".bmscdn.com")):
                        image = ""
                    else:
                        image = re.sub(r"/tr:[^/]+/", "/tr:w-300,h-450/", image)
                    analytics = card.get("analytics") or {}
                    languages = [s.strip() for s in fields[2].split(",") if s.strip()] if status == "now_showing" and len(fields) > 2 else []
                    if not languages and analytics.get("language"):
                        languages = [analytics["language"].title()]
                    movie = {"code": code, "title": fields[0], "status": status, "languages": languages,
                             "url": url, "poster_url": image}
                    if status == "upcoming":
                        movie.update(poster_release((card.get("image") or {}).get("url")))
                        prior = detail_dates.get(code)
                        if prior and prior.get("release_date"):
                            movie.update(release_date=prior["release_date"], release_date_source="movie_details")
                            movie.pop("release_tentative", None)
                    result[(status, code)] = movie
    return {"updated": snapshot.get("fetched_at") or previous.get("updated") or fallback.get("updated"),
            "movies": sorted(result.values(), key=lambda m: (m.get("status", ""), m.get("title", "").casefold()))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="docs/movie-picker.json")
    parser.add_argument("--previous", default="docs/movie-picker.json")
    args = parser.parse_args()
    snapshot = read("catalog-input/chennai-catalog-input.json", {})
    previous = read(args.previous, {}) or read("docs/movie-picker.json", {})
    data = build(snapshot, read("docs/movies.json", {}), previous)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {len(data['movies'])} picker entries to {path}")


if __name__ == "__main__":
    main()
