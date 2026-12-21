import unittest

from build_movie_picker import build


def card(code, title, current=False):
    fields = [title, "U", "English, Tamil" if current else "Drama"]
    return {"styleId": "listings-movie-card-style" if current else "listings-event-card-style",
            "ctaUrl": f"https://in.bookmyshow.com/movies/chennai/example/{code}",
            "text": [{"components": [{"type": "text", "text": text}]} for text in fields],
            "image": {"url": "https://assets-in.bmscdn.com/events/tr:w-400/example.jpg"},
            "analytics": {"language": "english"}}


class MoviePickerTests(unittest.TestCase):
    def test_builds_both_categories_and_preserves_verified_date(self):
        snapshot = {"current": {"listings": [{"cards": [card("ET1", "Current", True)]}]},
                    "pages": [{"listings": [{"cards": [card("ET2", "Upcoming")]}]}]}
        previous = {"movies": [{"code": "ET2", "title": "Upcoming", "status": "upcoming",
                                "release_date": "2027-12-31", "release_date_source": "movie_details"}]}
        movies = {m["code"]: m for m in build(snapshot, {}, previous)["movies"]}
        self.assertEqual(movies["ET1"]["languages"], ["English", "Tamil"])
        self.assertEqual(movies["ET1"]["status"], "now_showing")
        self.assertEqual(movies["ET2"]["status"], "upcoming")
        self.assertEqual(movies["ET2"]["release_date"], "2027-12-31")
        self.assertIn("tr:w-300,h-450", movies["ET2"]["poster_url"])

    def test_missing_feed_keeps_previous_category(self):
        previous = {"movies": [{"code": "ET1", "title": "Current", "status": "now_showing"}]}
        self.assertEqual(build({}, {}, previous)["movies"], previous["movies"])
