"""Check the dashboard entry point offline. Browser behaviour needs separate checks."""

import unittest
from html.parser import HTMLParser
from pathlib import Path


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "script" and "src" in values:
            self.paths.add(values["src"])
        if tag == "link" and values.get("rel") == "stylesheet":
            self.paths.add(values["href"])


class Dashboard(unittest.TestCase):
    def test_local_scripts_and_styles(self):
        web = Path(__file__).resolve().parents[1] / "apps/web"
        assets = Assets()
        assets.feed((web / "index.html").read_text(encoding="utf-8"))
        self.assertTrue({"app.js", "style.css", "leaflet/leaflet.js", "leaflet/leaflet.css"} <= assets.paths)
        for path in assets.paths:
            self.assertTrue((web / path).stat().st_size, path)
