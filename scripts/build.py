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
import argparse
import html
import json
import os
import re
import sys
import time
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


def build_show(show, episodes, base):
    _, stream = SOURCES[show["source"]]
    slug, title = show["slug"], show["title"]
    out = os.path.join(ROOT, "data", slug)
    seasons = sorted({e["s"] for e in episodes})

    tiles = []
    for s in seasons:
        eps = [e for e in episodes if e["s"] == s and e.get("vid")]
        if not eps:
            continue
        items = []
        for e in eps:
            head = f"{e['ep']} серия" + (f" — {e['name']}" if e.get("name") else "")
            items.append({
                "headline": head,
                "text": e.get("desc", ""),
                "image": e.get("img") or None,
                "stamp": f"{e['min']} мин" if e.get("min") else None,
                "titleFooter": e.get("date") or None,
                "playerLabel": f"{title} · {s} сезон, {head}",
                "action": "video:" + stream(e["vid"]),
            })
        items = [{k: v for k, v in it.items() if v} for it in items]
        write_json(os.path.join(out, f"s{s}.json"), {
            "type": "list",
            "headline": f"{title} · {s} сезон",
            "template": {
                "type": "separate",
                "layout": "0,0,12,2",
                "color": "msx-glass",
                "imageFiller": "cover",
                "imageWidth": 3.2,
                "truncation": "text",
            },
            "items": items,
        })
        n = len(eps)
        tiles.append({
            "title": f"{s} сезон",
            "titleFooter": f"{n} {plural(n, 'серия', 'серии', 'серий')}",
            "image": eps[-1].get("img") or None,
            "action": f"content:{base}/data/{slug}/s{s}.json",
        })

    tiles = [{k: v for k, v in t.items() if v} for t in tiles]
    write_json(os.path.join(out, "index.json"), {
        "type": "pages",
        "headline": title,
        "template": {
            "type": "separate",
            "layout": "0,0,4,3",
            "color": "msx-glass",
            "imageFiller": "cover",
            "imageOverlay": 4,
        },
        "items": tiles,
    })
    return f"{base}/data/{slug}/index.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="адрес сайта, напр. https://user.github.io/msx")
    ap.add_argument("--offline", action="store_true", help="не ходить на сайты")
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
    menu = []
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
        url = build_show(show, episodes, base)
        cat = show.get("category")
        if cat and cat != last_cat:
            menu.append({"type": "separator", "label": cat})
            last_cat = cat
        menu.append({"icon": show.get("icon", "tv"), "label": show["title"], "data": url})

    write_json(os.path.join(ROOT, "menu.json"), {
        "headline": cfg.get("title", "Media Station X"),
        "menu": menu,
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
