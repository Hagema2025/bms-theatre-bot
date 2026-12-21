"""Inspect BookMyShow Quickbook's Chennai movie and premiere listings."""
import json
import argparse
import base64
import re
from urllib.parse import unquote
from datetime import datetime
from pathlib import Path
from curl_cffi import requests

URL = "https://in.bookmyshow.com/serv/getData?cmd=QUICKBOOK&type=MT"


def poster_release(image_url):
    """Read the date text BMS embeds in its poster transformation URL."""
    labels = []
    for encoded in re.findall(r"(?:^|:)l-text,ie-([^, /:]+)", unquote(image_url or "")):
        try:
            labels.append(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode().strip())
        except (ValueError, UnicodeError):
            continue
    flags = {"release_tentative": True} if any("TENTATIVE RELEASE" in s.upper() for s in labels) else {}
    for text in labels:
        if re.fullmatch(r"\d{4}", text):
            return {"release_year": text, **flags}
        for fmt, key in (("%d, %b %Y", "release_date"), ("%b %Y", "release_month")):
            try:
                value = datetime.strptime(text, fmt)
                return {key: value.strftime("%Y-%m-%d" if key == "release_date" else "%Y-%m"), **flags}
            except ValueError:
                continue
    return flags


def collect_movies(widget, movies):
    for card in widget.get("cards") or []:
        link = card.get("ctaUrl") or ""
        if "/movies/" not in link:
            continue
        fields = card.get("text") or []
        title = next((c.get("text") for field in fields for c in field.get("components", [])
                      if c.get("type") == "text" and c.get("text")), None)
        if title:
            movie = {"title": title, "url": link}
            movie.update(poster_release((card.get("image") or {}).get("url")))
            language = (card.get("analytics") or {}).get("language")
            if language:
                movie["language"] = language
            movies[link] = movie
    for child in widget.get("childWidgets") or []:
        if isinstance(child, dict):
            collect_movies(child, movies)


def save_response_json(directory, filename, data):
    if directory is None:
        return
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / filename
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"  Saved raw JSON: {path.resolve()}")


def upcoming_discovery(languages=None, max_pages=20, verbose=True, dump_dir=None, strict=False, raw_pages=None):
    url = "https://in.bookmyshow.com/api/explore/v1/discover/upcoming-movies-chennai"
    headers = {
        "Referer": "https://in.bookmyshow.com/explore/upcoming-movies-chennai?referrerBase=movies",
        "x-app-code": "WEB", "x-platform-code": "DESKTOP-WEB", "x-platform": "WEB",
        "x-region-code": "CHEN", "x-region-slug": "chennai", "x-bms-id": "1",
        "x-latitude": "13.056", "x-longitude": "80.206", "x-geohash": "tf3",
        "x-location-selection": "manual", "Accept": "application/json, text/plain, */*",
    }
    params = {"region": "CHEN", "referrerBase": "movies", "embedded": "true", "lat": "13.056", "lon": "80.206"}
    if languages:
        params["languages"] = "|".join(lang.strip().lower() for lang in languages if lang.strip())
    movies = {}
    try:
        for page in range(1, max_pages + 1):
            response = requests.get(url, params=params, headers=headers, impersonate="chrome", timeout=25)
            if verbose:
                print(f"Upcoming discovery: HTTP {response.status_code}")
            response.raise_for_status()
            data = response.json()
            if raw_pages is not None:
                raw_pages.append(data)
            language_label = "-".join(lang.strip().lower() for lang in (languages or []) if lang.strip()) or "all"
            save_response_json(dump_dir, f"upcoming_{language_label}_page_{page}.json", data)
            before = len(movies)
            for widget in data.get("listings") or []:
                collect_movies(widget, movies)
            if verbose:
                print(f"  Page {data.get('pageId')}: {len(movies) - before} new movie links")
            scroll_id, page_id = data.get("scrollId"), data.get("pageId")
            if not scroll_id or not page_id or len(movies) == before:
                break
            params.update(scrollId=scroll_id, pageId=page_id)
        else:
            if strict:
                raise RuntimeError(f"Discovery reached the {max_pages}-page limit")
        return list(movies.values())
    except Exception as exc:
        if strict:
            raise RuntimeError(f"Upcoming discovery failed for {languages or 'all'}: {exc}") from exc
        print(f"Upcoming discovery failed: {type(exc).__name__}")
        return list(movies.values())


def summarize(events):
    movies = []
    for event in events:
        children = event.get("ChildEvents") or []
        variants = [{
            "code": c.get("EventCode"),
            "language": c.get("EventLanguage"),
            "format": c.get("EventDimension"),
            "event_date": c.get("EventDate"),
            "status": c.get("EventStatus"),
        } for c in children]
        dates = sorted(v["event_date"] for v in variants if v.get("event_date"))
        movies.append({"title": event.get("EventTitle"), "code": event.get("EventCode"),
                       "languages": sorted({v["language"] for v in variants if v.get("language")}),
                       "listed_show_date": dates[0] if dates else None, "variants": variants})
    return movies


def main():
    cli = argparse.ArgumentParser(description="Check Chennai movie listings")
    cli.add_argument("--languages", default="tamil|kannada|malayalam",
                     help="Pipe-separated languages, or 'all' for no filter")
    cli.add_argument("--dump-dir", default="bms_raw_json", help="Folder for raw API JSON responses")
    cli.add_argument("--from-dump", action="store_true", help="Rebuild upcoming JSON from saved all-language pages without network requests")
    args = cli.parse_args()
    if args.from_dump:
        pages = sorted(Path(args.dump_dir).glob("upcoming_all_page_*.json"),
                       key=lambda p: int(p.stem.rsplit("_", 1)[-1]))
        if not pages:
            cli.error("No upcoming_all_page_*.json files found")
        movies = {}
        for page in pages:
            for widget in json.loads(page.read_text(encoding="utf-8")).get("listings") or []:
                collect_movies(widget, movies)
        Path("chennai_upcoming.json").write_text(json.dumps(list(movies.values()), indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"Saved {len(movies)} movies to chennai_upcoming.json")
        quickbook = Path(args.dump_dir) / "quickbook.json"
        if quickbook.exists():
            data = json.loads(quickbook.read_text(encoding="utf-8"))["moviesData"]["BookMyShow"]
            result = {"current": summarize(data.get("arrEvents") or []),
                      "premiere": summarize((data.get("arrPremiere") or {}).get("arrEvents") or [])}
            Path("chennai_movies.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
            print("Saved chennai_movies.json")
        return
    languages = [] if args.languages.lower() == "all" else args.languages.split("|")
    upcoming = upcoming_discovery(languages, dump_dir=args.dump_dir)
    print(f"\nUpcoming discovery movies ({len(upcoming)})")
    for movie in upcoming:
        print(f"  {movie['title']} ({movie.get('language') or 'Language unknown'} · "
              f"{movie.get('release_date') or movie.get('release_month') or movie.get('release_year') or 'Date unknown'})")
    with open("chennai_upcoming.json", "w", encoding="utf-8") as f:
        json.dump(upcoming, f, indent=2, ensure_ascii=False)
    try:
        response = requests.get(URL, impersonate="chrome",
                                cookies={"Rgn": "Code=CHEN|text=Chennai"},
                                timeout=25)
        print(f"Quickbook: HTTP {response.status_code}")
        response.raise_for_status()
        raw = response.json()
        save_response_json(args.dump_dir, "quickbook.json", raw)
        data = raw["moviesData"]["BookMyShow"]
    except Exception as exc:
        print(f"Quickbook failed: {type(exc).__name__}: {exc}")
        return

    current = summarize(data.get("arrEvents") or [])
    premiere = summarize((data.get("arrPremiere") or {}).get("arrEvents") or [])
    for label, movies in (("Current listings", current), ("Premiere listings", premiere)):
        print(f"\n{label} ({len(movies)})")
        for movie in movies:
            variants = ", ".join(f"{v['language']} {v['format']} {v['event_date']}" for v in movie["variants"])
            print(f"  {movie['title']} | {variants or 'No variants'}")
    with open("chennai_movies.json", "w", encoding="utf-8") as f:
        json.dump({"current": current, "premiere": premiere}, f, indent=2, ensure_ascii=False)
    print("\nSaved chennai_movies.json")


if __name__ == "__main__":
    main()
