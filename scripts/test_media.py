import json
from pathlib import Path
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from media import Metadata
from build import build_catalogs, read_json, write_json

class CatalogTest(unittest.TestCase):
    def test_native_pages(self):
        def fetch(url):
            if url == "https://kinogo.online/":
                return '<a href="/films/">Фильмы</a><a href="/series/">Сериалы</a>'
            section = url.split("/")[3]
            if not url.endswith(".html"):
                return f'<a href="/{section}/1-test.html">Test</a>'
            tracks = [{"audioTrack": voice, "height": h, "contentUrl": f"https://example.org/{voice}{h}.mp4"}
                      for voice, h in [("A", 720), ("A", 1080), ("B", 480)]]
            movie = {"@type": "Movie", "video": tracks, "trailer": {"contentUrl":"https://example.org/trailer.mp4"}}
            series = {"@type":"TVSeries", "containsSeason":{"@type":"TVSeason", "seasonNumber":2,
                      "episode":{"@type":"TVEpisode", "episodeNumber":3, "video":tracks}}}
            return '<script type="application/ld+json">' + json.dumps(movie if section == "films" else series) + '</script>'
        with tempfile.TemporaryDirectory() as root:
            base = "https://example.org"
            def follow(item):
                self.assertTrue(item["action"].startswith("content:" + base))
                return read_json(root + item["action"][len("content:" + base):])["items"]
            for offline in (False, True):
                build_catalogs(root, base, offline, fetch, read_json, write_json)
                for section in ("films","series"):
                    cards = read_json(root + "/data/" + section + ".json")["items"]
                    cards = [c for c in cards if c["title"] == "Test"]
                    self.assertEqual(len(cards), 2)
                    for card in cards:
                        options = follow(card)
                        if section == "films":
                            self.assertEqual(options.pop(0)["title"], "Трейлер")
                        else:
                            self.assertEqual(options[0]["title"], "2 сезон")
                            episodes = follow(options[0])
                            self.assertEqual(episodes[0]["title"], "3 серия")
                            options = follow(episodes[0])
                        self.assertEqual([o["action"] for o in options],
                            ["video:https://example.org/A1080.mp4", "video:https://example.org/B480.mp4"])
            for p in Path(root, "data").rglob("*.json"):
                self.assertNotIn("link:https://kinogo.online", p.read_text())
                self.assertNotIn("link:https://hdrezka.sh", p.read_text())

    def test_pagination_and_resume(self):
        from catalog import refresh
        first = 'https://kinogo.online/filmy/'
        cache = {}
        visited = []
        def fetch(url):
            visited.append(url)
            if url.endswith('.html'):
                key = url.split('/')[-1].split('-')[0]
                return f'<li data-src="https://api.datavex.ws/embed/movie/{key}">Плеер 1</li>'
            n = 1 if url == first else int(url.rstrip('/').split('/')[-1])
            target = f"/filmy/{n}-film.html"
            return (f'<h2><a href="{target}">Movie {n} (2026)</a></h2>'
                    f'<a href="{target}"><img data-src="/a{n}.webp" alt="Poster"></a>'
                    '<a href="/serialy/15-sidetext.html">Side Bar</a>'
                    f'<a href="/filmy/page/{n+1}/">Next</a>' if n < 4 else
                    f'<h2><a href="{target}">Last</a></h2>')
        def update(fn):
            refresh(cache, first, "kinogo.online", "films", fn, 2, float('inf'))
        update(fetch)
        self.assertEqual(cache["next"], first+'page/3/')
        self.assertEqual(cache["items"][0]["title"], "Movie 1 (2026)")
        self.assertEqual(cache["items"][0]["image"], "https://kinogo.online/a1.webp")
        def stop(url):
            if url.endswith('3-film.html'):
                raise HTTPError(url, 403, 'Denied', {}, None)
            return fetch(url)
        with self.assertRaises(HTTPError):
            update(stop)
        self.assertEqual(len(cache["items"]), 2)
        update(fetch)
        update(fetch)
        self.assertIsNone(cache["next"])
        self.assertEqual([x["embed"] for x in cache["items"]], ["1","2","3","4"])
        self.assertEqual(visited.count(first+'1-film.html'), 1)
        self.assertFalse(any('sidetext' in x for x in visited))

    def test_denied(self):
        calls = []
        def denied(url):
            calls.append(urlsplit(url).hostname)
            raise HTTPError(url, 403, "Forbidden", {}, None)
        with tempfile.TemporaryDirectory() as root:
            base = "https://example.org"
            build_catalogs(root, base, False, denied, read_json, write_json)
            self.assertEqual(calls, ["kinogo.online", "hdrezka.sh"])
            for slug in ("films", "series"):
                cards = read_json(root + "/data/" + slug + ".json")["items"]
                self.assertTrue(cards)
                for card in cards:
                    self.assertRegex(card["action"], r"^link:https://example\.org/player\.html\?v=3#[0-9]+$")
                for path in Path(root, "data", slug).rglob("index.json"):
                    self.assertNotIn("system:tizen:launch", path.read_text())
                    self.assertNotIn("С пульта", path.read_text())

    def test_embed(self):
        for addr, expected in (("https://api.datavex.ws/embed/movie/95027","95027"),
                               ("https://api.datavex.ws/embed/movie/123?token=x", None),
                               ("https://example.org/embed/movie/123", None)):
            parser = Metadata("https://kinogo.online/filmy/1-test.html", False)
            parser.feed(f'<iframe src="{addr}"></iframe>')
            self.assertEqual(parser.result.get("embed"), expected)


if __name__ == "__main__":
    unittest.main()
