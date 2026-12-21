"""Каталоги MSX с независимым кешем для каждого сайта и раздела."""
import os
import time
from urllib.error import HTTPError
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
        self.heading = False
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h2":
            self.heading = True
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
            if self.heading:
                self.current["heading"] = data.strip()

    def handle_endtag(self, tag):
        if tag == "h2":
            self.heading = False
        if tag == "a":
            self.current = None


def parse(fetch, url, source):
    parser = Links(url, source)
    parser.feed(fetch(url))
    parser.close()
    return parser.links


def cards(links, source, section):
    result = []
    headings = source == "kinogo.online" and any(v.get("heading") and ".html" in k for k,v in links.items())
    for url, info in links.items():
        if headings and not info.get("heading"):
            continue
        path = urlsplit(url).path
        if not re.search(r"/\d+[-_][^/]+\.html?$", path, re.I):
            continue
        if source == "hdrezka.sh" and not path.startswith("/" + section + "/"):
            continue
        title = info.get("heading") or info.get("alt") or " ".join(info.get("text", [])) or info.get("hint")
        if not title:
            continue
        item = {"title": title, "titleFooter": source, "url": url}
        if info.get("image"):
            item["image"] = info["image"]
        result.append(item)
    return result


def section_url(url, source):
    parts = urlsplit(url or "")
    return parts.scheme == "https" and parts.netloc in (source, "www." + source)


def next_page(links, first, current):
    # Only follow the next consecutive page of this category, never ads or sorting links.
    prefix = urlsplit(first).path.rstrip("/") + "/page/"
    path = urlsplit(current).path
    number = int(path[len(prefix):].strip("/")) if path.startswith(prefix) else 1
    for url in links:
        if urlsplit(url).path.rstrip("/") == prefix + str(number + 1):
            if section_url(url, urlsplit(first).hostname):
                return url
    return None


def refresh(cache, first, source, section, fetch, page_limit, deadline):
    old = {item["url"]: item for item in cache.get("items", [])}
    cache.update(url=first)
    resume = cache.get("next")
    if resume and not (section_url(resume, source) and re.fullmatch(
            re.escape(urlsplit(first).path.rstrip("/")) + r"/page/\d+/?", urlsplit(resume).path)):
        resume = None
    current = first
    seen = set()
    try:
        # Refresh the first page every time, then continue where the last run stopped.
        for _ in range(max(2, page_limit)):
            if not current or current in seen or time.monotonic() >= deadline:
                break
            seen.add(current)
            links = parse(fetch, current, source)
            rows = cards(links, source, section)
            if not rows:
                raise ValueError("карточки не найдены")
            following = next_page(links, first, current)
            if current != first:
                cache["next"] = current
            for row in rows:
                url = row["url"]
                if not section_url(url, source):
                    continue
                prev = old.get(url, {})
                if prev.get("embed") and prev.get("title") == row["title"]:
                    continue
                if time.monotonic() >= deadline:
                    return
                parser = Metadata(url, section == "series")
                try:
                    parser.feed(fetch(url))
                    parser.close()
                except HTTPError as exc:
                    if exc.code in (404, 410):
                        continue
                    raise
                except (ValueError, RuntimeError, OSError) as exc:
                    print(f"  ! {row['title']}: {exc}")
                    continue
                result = parser.result
                if result.get("embed"):
                    # The player obtains fresh tracks when the card opens.
                    result.pop("description", None)
                if result.get("embed") or result.get("tracks") or result.get("trailer"):
                    old[url] = {**row, **result}
            current = (resume or following) if current == first else following
            cache["next"] = current
    finally:
        cache["items"] = list(old.values())


def build_catalogs(root, base, offline, fetch, read, write, page_limit=12, seconds=240):
    menu = []
    home = None
    samples = read(os.path.join(os.path.dirname(__file__), "kinogo.json"), [])
    blocked = set()
    players = {}
    for slug, title, icon, section, category in SECTIONS:
        items = []
        used = set()
        for source, url in (("kinogo.online", KINO),
                            ("hdrezka.sh", f"https://hdrezka.sh/{section}/?filter=watching")):
            path = os.path.join(root, "cache", f"{slug}-{source}.json")
            cached = read(path, {})
            for row in cached.get("items", []):
                if "url" not in row:
                    row["url"] = row.pop("action").split(":", 1)[1]
            if not offline and source not in blocked:
                try:
                    if source == "kinogo.online":
                        if home is None:
                            home = parse(fetch, KINO, source)
                        url = next((href for href, a in home.items()
                                    if " ".join(a.get("text", [])).lower() in
                                    (category, "все " + category, category + " онлайн")
                                    and href != KINO), cached.get("url"))
                        if not section_url(url, source):
                            raise ValueError("раздел не найден")
                    refresh(cached, url, source, section, fetch, page_limit, time.monotonic()+seconds)
                except (RuntimeError, ValueError, OSError) as exc:
                    if getattr(exc, "code", None) in (401, 403, 429):
                        blocked.add(source)
                    print(f"  ! {title}, {source}: {exc}")
                if cached.get("items"):
                    write(path, cached)
                    print(f"  {title}, {source}: {len(cached['items'])}, далее {cached.get('next')}")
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
                if entry.get("tracks") or entry.get("embed") or entry.get("trailer") or entry["url"] in entries_out:
                    entries_out.setdefault(entry["url"], {}).update(entry)
            for entry in entries_out.values():
                poster = f"img/posters/{entry.get('embed')}.webp"
                if os.path.isfile(os.path.join(root, poster)):
                    entry["image"] = f"{base}/{poster}"
                embed = entry.get("embed")
                if embed:
                    if embed in used:
                        continue
                    used.add(embed)
                    players[embed] = [entry["title"], slug, entry.get("image", "")]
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
    # A player loads only one small metadata file, including for direct MSX links.
    buckets = {}
    for key, value in players.items():
        buckets.setdefault(key[-2:], {})[key] = value
    for key, values in buckets.items():
        write(os.path.join(root, "data", "players", key + ".json"), values)
    return menu
