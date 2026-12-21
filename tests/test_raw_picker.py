import shutil
import subprocess
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("node"), "Node.js is required for picker checks")
class RawPickerTests(unittest.TestCase):
    def test_extracts_current_and_all_upcoming_pages(self):
        html = (Path(__file__).resolve().parents[1] / "docs/rules.html").read_text(encoding="utf-8")
        source = html[html.index("function rawPickerCatalog("):html.index("async function loadMovieCatalog()")]
        checks = """
const assert = require("node:assert/strict");
const card = (code, title, current = false) => ({
  ctaUrl: "/movies/chennai/example/" + code,
  styleId: current ? "listings-movie-card-style" : "upcoming",
  text: [{components: [{type: "text", text: title}]}, {}, {components: [{type: "text", text: "Tamil, English"}]}],
  analytics: {language: "tamil"}
});
const page = cards => ({listings: [{cards}], filters: [{queryParam: "languages", items: [{label: "Tamil"}, {label: "English"}]}]});
const result = rawPickerCatalog({current: page([card("ET001", "Current", true)]),
  pages: [page([card("ET002", "One")]), page([card("ET003", "Two"), card("ET002", "One")])]});
assert.equal(result.movies.length, 3);
assert.equal(result.movies.filter(m => m.status === "upcoming").length, 2);
assert.deepEqual(result.movies[0].languages, ["Tamil", "English"]);
assert.deepEqual(result.options.upcoming, ["English", "Tamil"]);
assert.deepEqual(result.movies.filter(m => m.status === "upcoming").map(m => [m.title, m.page_index]),
  [["One", 0], ["Two", 1]]);
const maa = card("ET00403679", "Maa Kaali");
maa.analytics.language = "hindi";
const indexed = rawPickerCatalog({
  pages: [{listings: [{cards: [maa]}], filters: [{queryParam: "languages",
    items: [{code: "hindi", label: "Hindi"}, {code: "bengali", label: "Bengali"}]}]}],
  upcoming_language_index: {bengali: ["ET00403679"], hindi: ["ET00403679"]}
});
assert.deepEqual(indexed.movies[0].languages, ["Hindi", "Bengali"]);
"""
        subprocess.run(["node"], input=source + checks, encoding="utf-8", check=True)
