"""Каталоги MSX с независимым кешем для каждого сайта и раздела."""
import os
from media import Metadata, detail
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

SECTIONS = (
    ("films", "Фильмы", "movie", "films", "фильмы"),
    ("series", "Сериалы", "tv", "series", "сериалы"),
)
KINO = "https://kinogo.online/"


class Links(HTMLParser):
    def __init__(self, base, source):
        super().__init__()
        self.base = base
        self.source = source
        self.links = {}
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a":
            self.current = None
            url = urljoin(self.base, a.get("href") or "").split("#")[0]
            parts = urlsplit(url)
            if parts.scheme in ("http", "https") and parts.netloc in (self.source, "www." + self.source):
                self.current = self.links.setdefault(url, {})
                self.label(a.get("title"), "hint")
        elif tag == "img" and self.current is not None:
            self.label(a.get("alt"), "alt")
            for key in ("data-src", "data-original", "data-lazy-src", "src"):
                if a.get(key):
                    image = urljoin(self.base, a[key])
                    if urlsplit(image).scheme in ("http", "https"):
                        self.current["image"] = image
                        break

    def label(self, value, key):
        if value:
            self.current[key] = " ".join(value.split())

    def handle_data(self, data):
        if self.current is not None and data.strip():
            self.current.setdefault("text", []).append(data.strip())

    def handle_endtag(self, tag):
        if tag == "a":
            self.current = None


def parse(fetch, url, source):
    parser = Links(url, source)
    parser.feed(fetch(url))
    parser.close()
    return parser.links


def cards(links, source, section):
    result = []
    for url, info in links.items():
        path = urlsplit(url).path
        if not re.search(r"/\d+[-_][^/]+\.html?$", path, re.I):
            continue
        if source == "hdrezka.sh" and not path.startswith("/" + section + "/"):
            continue
        title = info.get("alt") or " ".join(info.get("text", [])) or info.get("hint")
        if not title:
            continue
        item = {"title": title, "titleFooter": source, "url": url}
        if info.get("image"):
            item["image"] = info["image"]
        result.append(item)
    return result


def build_catalogs(root, base, offline, fetch, read, write):
    menu = []
    home = None
    samples = read(os.path.join(os.path.dirname(__file__), "kinogo.json"), [])
    blocked = set()
    for slug, title, icon, section, category in SECTIONS:
        items = []
        for source, url in (("kinogo.online", KINO),
                            ("hdrezka.sh", f"https://hdrezka.sh/{section}/?filter=watching")):
            path = os.path.join(root, "cache", f"{slug}-{source}.json")
            cached = read(path, {})
            if not offline and source not in blocked:
                try:
                    if source == "kinogo.online":
                        if home is None:
                            home = parse(fetch, KINO, source)
                        url = next((href for href, a in home.items()
                                    if " ".join(a.get("text", [])).lower() in
                                    (category, "все " + category, category + " онлайн")
                                    and href != KINO), cached.get("url"))
                        if not url:
                            raise ValueError("раздел не найден")
                    entries = cards(parse(fetch, url, source), source, section)
                    if not entries:
                        raise ValueError("карточки не найдены")
                    old = {i.get("url"): i for i in cached.get("items", [])}
                    for entry in entries:
                        parser = Metadata(entry["url"], slug == "series")
                        try:
                            parser.feed(fetch(entry["url"]))
                            parser.close()
                            entry.update(parser.result)
                        except (RuntimeError, ValueError, OSError) as exc:
                            if getattr(exc, "code", None) == 403:
                                raise
                            print(f"  ! {entry['title']}: {exc}")
                            entry.update(old.get(entry["url"], {}))
                    cached = {"url": url, "items": entries}
                    write(path, cached)
                except (RuntimeError, ValueError, OSError) as exc:
                    if getattr(exc, "code", None) == 403:
                        blocked.add(source)
                    print(f"  ! {title}, {source}: {exc}")
            entries_out = {}
            if source == "kinogo.online":
                for name, key, poster, player, voices in samples:
                    if key.startswith("serialy/") != (slug == "series"):
                        continue
                    target = KINO + key + ".html"
                    entries_out[target] = dict(title=name, url=target, titleFooter=source,
                        image=KINO + "uploads/mini/fullstory/" + poster + ".webp",
                        embed=player, voices=voices)
            for entry in cached.get("items", []):
                if "url" not in entry:
                    entry["url"] = entry.pop("action").split(":", 1)[1]
                if entry.get("tracks") or entry.get("embed") or entry.get("trailer") or entry["url"] in entries_out:
                    entries_out.setdefault(entry["url"], {}).update(entry)
            for entry in entries_out.values():
                poster = f"img/posters/{entry.get('embed')}.webp"
                if os.path.isfile(os.path.join(root, poster)):
                    entry["image"] = f"{base}/{poster}"
                card = detail(root, base, slug, entry, write)
                card.pop("titleFooter", None)
                items.append(card)
        if not items:
            items.append({"title": "Каталог пока недоступен",
                          "titleFooter": "Нет данных от Kinogo и HDRezka", "layout": "0,0,12,2"})
        write(os.path.join(root, "data", slug + ".json"), {
            "type": "pages", "headline": title,
            "template": {"type": "separate", "layout": "0,0,3,5", "color": "msx-glass",
                         "imageFiller": "contain", "round": True},
            "items": items,
        })
        menu.append({"icon": icon, "label": title, "data": f"{base}/data/{slug}.json"})
    return menu
