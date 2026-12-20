"""Public video metadata and native Media Station X detail pages."""
import hashlib
import json
import os
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qs


def many(value):
    return value if isinstance(value, list) else [value] if value else []


def video(url, trailer=False):
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username:
        return None
    if trailer and parts.hostname in ("youtu.be", "youtube.com", "www.youtube.com",
                                      "www.youtube-nocookie.com", "m.youtube.com"):
        key = parse_qs(parts.query).get("v", [parts.path.split("/")[-1]])[0]
        if re.fullmatch(r"[\w-]{11}", key):
            return "video:plugin:https://msx.benzac.de/plugins/youtube.html?id=" + key
    # Public static pages must not contain signed playback credentials.
    if not parts.query and parts.path.lower().endswith((".mp4", ".m3u8", ".webm")):
        return "video:" + url


class Metadata(HTMLParser):
    def __init__(self, url, series):
        super().__init__()
        self.url = url
        self.series = series
        self.script = None
        self.result = {"tracks": []}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "iframe" and urlsplit(self.url).hostname in ("kinogo.online", "www.kinogo.online"):
            match = re.fullmatch(r"https://api\.datavex\.ws/embed/movie/(\d{1,10})", a.get("src") or "")
            if match:
                self.result["embed"] = match[1]
        if tag == "script" and a.get("type") == "application/ld+json":
            self.script = []
        if tag == "meta" and a.get("property") == "og:description" and a.get("content"):
            self.result["description"] = a["content"]
        if tag in ("iframe", "a") and "trailer" in str(attrs).lower():
            self.trailer(a.get("src") or a.get("href"))

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.script is not None:
            raw, self.script = "".join(self.script), None
            try:
                self.extract(json.loads(raw))
            except (ValueError, TypeError, RecursionError):
                return

    def trailer(self, url):
        if isinstance(url, str):
            action = video(urljoin(self.url, url), True)
            if action:
                self.result["trailer"] = action

    def extract(self, nodes, season=None, episode=None):
        for obj in many(nodes):
            if not isinstance(obj, dict):
                continue
            self.extract(obj.get("@graph"))
            kind = many(obj.get("@type"))
            if not any(t in kind for t in ("Movie", "TVSeries", "TVSeason", "TVEpisode")):
                continue
            for t in many(obj.get("trailer")):
                if isinstance(t, dict):
                    for key in ("contentUrl", "embedUrl", "url"):
                        self.trailer(t.get(key))
                else:
                    self.trailer(t)
            if ("TVSeries" in kind or "Movie" in kind) and isinstance(obj.get("description"), str):
                self.result["description"] = obj["description"]
            s, e = obj.get("seasonNumber", season), obj.get("episodeNumber", episode)
            parent = obj.get("partOfSeason")
            if isinstance(parent, dict):
                s = parent.get("seasonNumber", s)
            for key in ("containsSeason", "season", "episode"):
                self.extract(obj.get(key), s, e)
            if self.series and not (str(s).isdigit() and str(e).isdigit()):
                continue
            if not self.series and "Movie" not in kind:
                continue
            for clip in many(obj.get("video")) + many(obj.get("encoding")) + [obj]:
                if not isinstance(clip, dict) or re.search("trailer|трейлер", str(clip.get("name", "")), re.I):
                    continue
                action = video(clip.get("contentUrl"))
                if not action or action == self.result.get("trailer"):
                    continue
                voice = clip.get("audioTrack") or clip.get("inLanguage") or "Основная"
                if isinstance(voice, dict):
                    voice = voice.get("name") or "Основная"
                height = re.search(r"\d+", str(clip.get("height") or clip.get("videoQuality", "")))
                self.result["tracks"].append([int(s or 0), int(e or 0), str(voice),
                                              int(height[0]) if height else 0, action])


def detail(root, base, slug, item, write):
    ident = hashlib.sha256(item["url"].encode()).hexdigest()[:20]
    folder = f"data/{slug}/{ident}"
    title = item["title"]

    def page(name, headline, buttons):
        path = f"{folder}/{name}.json"
        write(os.path.join(root, path), {
            "type": "pages", "headline": headline,
            "template": {"type": "default", "layout": "0,0,4,2", "color": "msx-glass", "round": True},
            "items": buttons})
        return f"content:{base}/{path}"

    def button(label, action, footer=""):
        return {"title": label, "titleFooter": footer, "action": action,
                "playerLabel": title + " · " + label}

    buttons = []
    if item.get("trailer"):
        buttons.append(button("Трейлер", item["trailer"]))
    seasons = {}
    for season, episode, voice, height, action in item.get("tracks", []):
        voices = seasons.setdefault(season, {}).setdefault(episode, {})
        if voice not in voices or voices[voice][0] < height:
            voices[voice] = (height, action)
    for season, episodes in sorted(seasons.items()):
        series = []
        for episode, voices in sorted(episodes.items()):
            options = []
            for voice, (height, action) in voices.items():
                option = button("Смотреть", action, voice + (f" · {height}p" if height else ""))
                if slug == "series":
                    option["playerLabel"] = f"{title} · {season} сезон · {episode} серия · {voice}"
                options.append(option)
            if slug == "films":
                buttons.extend(options)
            else:
                series.append(button(f"{episode} серия", page(f"s{season}e{episode}",
                    f"{title} · {season} сезон · {episode} серия · Озвучка", options)))
        if series:
            buttons.append(button(f"{season} сезон", page(f"s{season}", f"{title} · {season} сезон", series)))
    embed = item.get("embed", "")
    if re.fullmatch(r"[0-9]{1,10}", embed):
        hint = "Сезон, серия и озвучка в плеере" if slug == "series" else "Выбор озвучки в плеере"
        buttons.insert(0, button("Смотреть", f"link:{base}/player.html#{embed}", hint))
        buttons.insert(1, {
            "title": "С пульта",
            "titleFooter": "Браузер Samsung · Стрелки и OK",
            "action": "system:tizen:launch:org.tizen.browser",
            "data": {
                "operation": "http://tizen.org/appcontrol/operation/view",
                "uri": f"{base}/player.html?tv={embed}",
            },
        })
        if item.get("voices"):
            buttons.append({"type": "teaser", "layout": "0,0,12,2", "title": "Озвучки",
                            "text": " · ".join(item["voices"])})
    elif not seasons:
        buttons.append({"title": "Видео недоступно", "titleFooter": "Источник не предоставил поток"})
    if item.get("description"):
        buttons.insert(0, {"type": "teaser", "layout": "0,0,12,2", "title": title,
                           "text": item["description"][:320], "image": item.get("image", "")})
    card = {k: item[k] for k in ("title", "titleFooter", "image") if k in item}
    card["action"] = page("index", title, buttons)
    return card
