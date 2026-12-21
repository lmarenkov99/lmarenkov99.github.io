#!/usr/bin/env python3
"""
Сборщик меню для Media Station X.

1. Для каждого шоу из shows.json забирает список серий с сайта
   (сейчас поддерживается u-tv.ru — официальный сайт канала «Ю»).
2. Хранит найденное в cache/<slug>.json, чтобы при недоступности сайта
   меню всё равно собиралось из последних известных данных.
3. Генерирует JSON-файлы MSX: start.json, menu.json, data/<slug>/*.json.
   Видео играет встроенный плеер MSX напрямую из HLS-потока (m3u8),
   поэтому никакой рекламы и всплывающих окон сайта нет.

Запуск:
  python3 scripts/build.py                     # обновить с сайта и собрать
  python3 scripts/build.py --offline           # только собрать из cache/
  python3 scripts/build.py --base https://user.github.io/msx
Без --base адрес берётся из переменной GITHUB_REPOSITORY (в GitHub Actions).
"""
from catalog import build_catalogs

import argparse
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")


# ---------------------------------------------------------------- утилиты

def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept-Language": "ru-RU,ru;q=0.9"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404, 429):
                raise
            last = e
            time.sleep(2 * (i + 1))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"не удалось загрузить {url}: {last}")


def strip_tags(s):
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")


# убираем рекламные вставки, которые сайт кладёт в описание серий
AD_PATTERNS = [
    re.compile(r"В сети кафе-пекарен Цех85.*?Erid:\s*\S+\s*", re.S),
    re.compile(r"Официальная визуальная новелла.*?Erid:\s*\S+\s*", re.S),
    re.compile(r"\s*Реклама\.\s*Рекламодатель.*?Erid:\s*\S+\s*", re.S),
]


def clean_desc(s):
    for p in AD_PATTERNS:
        s = p.sub("", s)
    return s.strip()


def name_from_alt(alt):
    # "Мама в 16. 6 сезон, 12 серия. Лилия, Новокузнецк (коммерческий)"
    parts = [p.strip() for p in alt.split(". ")]
    name = ". ".join(parts[2:]) if len(parts) > 2 else ""
    return re.sub(r"\s*\((коммерция|коммерческий)\)\s*$", "", name).strip()


# ---------------------------------------------------------------- u-tv.ru

def scrape_utv(show, known):
    page = fetch(show["url"])
    base = re.match(r"https?://[^/]+", show["url"]).group(0)
    episodes = []
    chunks = page.split('data-season="')[1:]
    for chunk in chunks:
        m = re.match(r"(\d+)", chunk)
        if not m:
            continue
        season = int(m.group(1))
        total = re.search(r'data-total="(\d+)"', chunk[:400])
        cut = chunk.find('defaultTabs__item')  # конец блока сезона
        block = chunk if cut < 0 else chunk[:cut]
        found = 0
        for a in block.split('data-entity-id="')[1:]:
            ep_id = re.match(r"(\d+)", a).group(1)
            anchor = a[:a.find("</a>")] if "</a>" in a else a
            text = strip_tags(anchor)
            num = re.search(r"(\d+)\s*серия", text)
            if not num:
                continue
            found += 1
            mins = re.search(r"(\d+)\s*мин", text)
            img = re.search(r'(https://img\.u-tv\.ru/[^"\s,]+@1200x[^"\s,]+)', anchor) \
                or re.search(r'<img[^>]+src="([^"]+)"', anchor)
            alt = re.search(r'alt="([^"]*)"', anchor)
            href = re.search(r'href="([^"]+)"', a[:300])
            episodes.append({
                "s": season, "ep": int(num.group(1)), "id": ep_id,
                "img": img.group(1) if img else "",
                "min": int(mins.group(1)) if mins else None,
                "name": name_from_alt(html.unescape(alt.group(1))) if alt else "",
                "url": href.group(1) if href else f"{show['url']}episodes/{ep_id}/",
            })
        if total and found < int(total.group(1)):
            print(f"  ! сезон {season}: на странице {found} из {total.group(1)} серий",
                  file=sys.stderr)

    if not episodes:
        raise RuntimeError("на странице шоу не найдено ни одной серии")

    known_by_id = {e["id"]: e for e in known}
    for e in episodes:
        old = known_by_id.get(e["id"])
        if old and old.get("vid"):
            for k in ("vid", "desc", "date"):
                e[k] = old.get(k, "")
            continue
        url = e["url"] if e["url"].startswith("http") else base + e["url"]
        print(f"  + новая серия {e['s']}x{e['ep']} ({e['id']})")
        p = fetch(url)
        # на странице серии ровно одна ссылка на видеоплатформу канала
        vid = re.search(r"media\.u-tv\.ru/videos/([A-Za-z0-9_]+)", p)
        desc = re.search(r'project__info-descr">(.*?)</div>', p, re.S)
        date = re.search(r'project__control-date">([^<]+)<', p)
        e["vid"] = vid.group(1) if vid else ""
        e["desc"] = clean_desc(strip_tags(desc.group(1))) if desc else ""
        e["date"] = date.group(1).strip() if date else ""
        time.sleep(0.5)
    for e in episodes:
        e.pop("url", None)
        if e["img"] and not e["img"].startswith("http"):
            e["img"] = base + "/" + e["img"].lstrip("/")
    episodes.sort(key=lambda e: (e["s"], e["ep"]))
    return episodes


def utv_stream(vid):
    return f"https://media.u-tv.ru/videos/{vid}/master.m3u8"


SOURCES = {"u-tv": (scrape_utv, utv_stream)}


# ---------------------------------------------------------------- MSX JSON

def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


ACCENT = "#e6007e"          # фирменный розовый канала «Ю»
NEW_DAYS = 21                # сколько дней серия считается новой
THUMB = (640, 360)           # плитки
BACK = (1280, 720)           # фон при наведении и картинка в плеере


def parse_date(d):
    try:
        return datetime.datetime.strptime(d, "%d.%m.%Y").date()
    except (TypeError, ValueError):
        return None


class Images:
    """Скачивает картинки сайта (WebP) и хранит их у себя в JPEG:
    телевизоры Samsung часто не показывают WebP."""

    def __init__(self, base, offline):
        self.base, self.offline = base, offline
        try:
            from PIL import Image  # noqa: F401
            self.ok = True
        except ImportError:
            self.ok = False
            print("  ! Pillow не установлен — картинки останутся как на сайте",
                  file=sys.stderr)

    def get(self, slug, key, url):
        """Возвращает (плитка, фон). Если не вышло — исходную ссылку."""
        if not url:
            return None, None
        folder = os.path.join(ROOT, "img", slug)
        t = os.path.join(folder, f"{key}-t.jpg")
        b = os.path.join(folder, f"{key}-b.jpg")
        if not (os.path.exists(t) and os.path.exists(b)):
            if self.offline or not self.ok:
                return url, url
            try:
                self._convert(url, t, b)
            except Exception as e:  # noqa: BLE001
                print(f"  ! картинка {key}: {e}", file=sys.stderr)
                return url, url
        rel = f"{self.base}/img/{slug}/{key}"
        return f"{rel}-t.jpg", f"{rel}-b.jpg"

    @staticmethod
    def _convert(url, t, b):
        import io
        from PIL import Image
        import ssl
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        ctx = None
        if urllib.parse.urlsplit(url).hostname == "img.u-tv.ru":
            # у сервера картинок сертификат, которому не доверяют стандартные
            # системы (и телевизоры); картинки публичные, поэтому проверку
            # отключаем только для него и храним их у себя в JPEG
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
            im = Image.open(io.BytesIO(r.read())).convert("RGB")
        os.makedirs(os.path.dirname(t), exist_ok=True)
        for path, size, q in ((t, THUMB, 82), (b, BACK, 80)):
            w, h = im.size
            scale = max(size[0] / w, size[1] / h)
            r2 = im.resize((max(size[0], round(w * scale)), max(size[1], round(h * scale))),
                           Image.LANCZOS)
            x = (r2.width - size[0]) // 2
            y = (r2.height - size[1]) // 2
            r2.crop((x, y, x + size[0], y + size[1])).save(
                path, "JPEG", quality=q, optimize=True, progressive=True)
        time.sleep(0.2)


def episode_item(show, e, images, stream, today, compact_season=False):
    title = show["title"]
    thumb, back = images.get(show["slug"], e["id"], e.get("img"))
    name = e.get("name") or ""
    ep_label = f"{e['ep']} серия"
    head = f"{e['s']} сезон, {ep_label}" if compact_season else ep_label
    full = f"{title} · {e['s']} сезон, {ep_label}" + (f" — {name}" if name else "")
    d = parse_date(e.get("date"))
    is_new = bool(d and (today - d).days <= NEW_DAYS)
    foot = " · ".join(x for x in (f"{e['min']} мин" if e.get("min") else "", e.get("date", "")) if x)
    props = {
        "control:type": "extended",
        "info:headline": full,
        "info:text": e.get("desc", ""),
        "info:image": back or "",
        "resume:key": "url",
        "trigger:background": "player:eject",
        "trigger:back": "player:eject",
        "progress:color": ACCENT,
    }
    item = {
        "id": f"{show['slug']}-{e['id']}",
        "image": thumb,
        "titleHeader": head,
        "title": name or title,
        "titleFooter": foot,
        "badge": "НОВАЯ" if is_new else None,
        "badgeColor": ACCENT if is_new else None,
        "playerLabel": full,
        "action": "video:" + stream(e["vid"]),
        "properties": {k: v for k, v in props.items() if v},
        "selection": {"headline": full, "background": back} if back else {"headline": full},
    }
    return {k: v for k, v in item.items() if v}


TILE = {
    "type": "default",
    "layout": "0,0,3,2",
    "color": "msx-glass",
    "imageFiller": "cover",
    "imageOverlay": 1,
    "round": True,
    "progressColor": ACCENT,
}


def build_show(show, episodes, base, images, today, latest):
    _, stream = SOURCES[show["source"]]
    slug, title = show["slug"], show["title"]
    out = os.path.join(ROOT, "data", slug)
    seasons = sorted({e["s"] for e in episodes})
    show_back = None

    tiles = []
    for s in seasons:
        eps = [e for e in episodes if e["s"] == s and e.get("vid")]
        if not eps:
            continue
        items = [episode_item(show, e, images, stream, today) for e in eps]
        for e in eps:
            latest.append((parse_date(e.get("date")) or datetime.date.min, e, show))
        cover = eps[-1]
        c_thumb, c_back = images.get(slug, cover["id"], cover.get("img"))
        show_back = c_back or show_back
        write_json(os.path.join(out, f"s{s}.json"), {
            "type": "pages",
            "headline": f"{title} · {s} сезон",
            "background": c_back,
            "flag": f"{slug}-s{s}",
            "refocus": 1,
            "template": TILE,
            "items": items,
        })
        n = len(eps)
        years = sorted({d.year for d in (parse_date(e.get("date")) for e in eps) if d})
        yr = (f"{years[0]}" if len(years) == 1 else f"{years[0]}–{years[-1]}") if years else ""
        has_new = any(i.get("badge") for i in items)
        tile = {
            "type": "teaser",
            "image": c_thumb,
            "titleHeader": title,
            "title": f"{s} сезон",
            "titleFooter": " · ".join(x for x in (f"{n} {plural(n, 'серия', 'серии', 'серий')}", yr) if x),
            "badge": "НОВЫЕ СЕРИИ" if has_new else None,
            "badgeColor": ACCENT if has_new else None,
            "action": f"content:{base}/data/{slug}/s{s}.json",
            "selection": {"headline": f"{s} сезон", "background": c_back},
        }
        tiles.append({k: v for k, v in tile.items() if v})

    write_json(os.path.join(out, "index.json"), {
        "type": "pages",
        "headline": title,
        "background": show_back,
        "template": TILE,
        "items": tiles,
    })
    return f"{base}/data/{slug}/index.json", show_back


def build_latest(latest, base, images, today):
    latest.sort(key=lambda x: x[0], reverse=True)
    items = []
    for _, e, show in latest[:12]:
        _, stream = SOURCES[show["source"]]
        items.append(episode_item(show, e, images, stream, today, compact_season=True))
    write_json(os.path.join(ROOT, "data", "latest.json"), {
        "type": "pages",
        "headline": "Новые серии",
        "background": items[0].get("selection", {}).get("background") if items else None,
        "template": TILE,
        "items": items,
    })
    return f"{base}/data/latest.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="адрес сайта, напр. https://user.github.io/msx")
    ap.add_argument("--offline", action="store_true", help="не ходить на сайты")
    ap.add_argument("--browser", action="store_true", help="прочитать каталог в Chromium")
    args = ap.parse_args()

    base = args.base
    if not base:
        repo = os.environ.get("GITHUB_REPOSITORY", "")
        if "/" not in repo:
            sys.exit("укажите --base https://<имя>.github.io/<репозиторий>")
        owner, name = repo.split("/", 1)
        base = f"https://{owner.lower()}.github.io" + (
            "" if name.lower() == f"{owner.lower()}.github.io" else f"/{name}")
    base = base.rstrip("/")

    cfg = read_json(os.path.join(ROOT, "shows.json"))
    images = Images(base, args.offline)
    today = datetime.date.today()
    latest = []
    if args.browser and not args.offline:
        from browser_catalog import CatalogBrowser
        with CatalogBrowser(fetch) as browser:
            menu = build_catalogs(ROOT, base, False, browser, read_json, write_json, seconds=160)
    else:
        menu = build_catalogs(ROOT, base, args.offline, fetch, read_json, write_json)
    launch = f"link:{base}/index.html?msx=1&v=8"
    last_cat = None
    failures = 0
    for show in cfg["shows"]:
        print(f"• {show['title']}")
        cache_path = os.path.join(ROOT, "cache", f"{show['slug']}.json")
        episodes = read_json(cache_path, [])
        if not args.offline:
            try:
                scrape, _ = SOURCES[show["source"]]
                episodes = scrape(show, episodes)
                write_json(cache_path, episodes)
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"  ! сайт недоступен, беру сохранённые данные: {e}",
                      file=sys.stderr)
        if not episodes:
            print("  ! нет данных, пропускаю", file=sys.stderr)
            continue
        print(f"  серий: {len(episodes)}")
        url, cover = build_show(show, episodes, base, images, today, latest)
        art = f"img/{show['slug']}/cover.webp"
        if os.path.isfile(os.path.join(ROOT, art)):
            cover = f"{base}/{art}"
        playable = [e for e in episodes if e.get("vid")]
        seasons = len({e["s"] for e in playable})
        count = len(playable)
        summary = (f"{seasons} {plural(seasons, 'сезон', 'сезона', 'сезонов')} · "
                   f"{count} {plural(count, 'серия', 'серии', 'серий')}")
        cat = show.get("category")
        if cat and cat != last_cat:
            menu.append({"type": "separator", "label": cat})
            last_cat = cat
        menu.append({"icon": show.get("icon", "tv"), "label": show["title"], "data": url,
                     "cover": cover, "summary": summary})

    write_json(os.path.join(ROOT, "menu.json"), {
        "headline": cfg.get("title", "Media Station X"),
        "background": f"{base}/img/aurora.jpg",
        "action": launch,
        "menu": [{
            "icon": "home", "label": "Кинотеатр",
            "data": {"type": "pages", "items": [{
                "type": "control", "layout": "3,2,6,1", "icon": "play-arrow",
                "label": "Открыть кинотеатр", "action": launch, "round": True,
            }]},
        }] + menu,
    })
    start = {
        "name": cfg.get("title", "Media Station X"),
        "version": "1.0.0",
        "parameter": f"menu:{base}/menu.json",
    }
    write_json(os.path.join(ROOT, "start.json"), start)
    # MSX по короткому адресу «host» ищет файл host/msx/start.json
    write_json(os.path.join(ROOT, "msx", "start.json"), start)
    print(f"готово: {base}")
    if failures and failures == len(cfg["shows"]):
        print("  (все сайты недоступны — опубликованы последние сохранённые данные)",
              file=sys.stderr)


if __name__ == "__main__":
    main()
