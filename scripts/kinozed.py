"""Public listings only. No cookies, iframe URLs or player tokens go into Pages."""
import argparse
import html
import json
import re
import time
from pathlib import Path
from urllib.request import Request, urlopen

OUT = Path(__file__).resolve().parents[1] / 'data' / 'kinozed'
HOST = 'https://hd.kinozed.org/'
SEASON = re.compile(r'\s*\(([\d., –-]+|все сезоны)\s*(?:[сc]езон(?:а|ов)?\s*)+\)$', re.I)


def clean(text):
    return ' '.join(html.unescape(re.sub('<[^>]*>', ' ', text)).split())


def page_count(page, series):
    prefix = '(?:xfsearch/)?tvseries/' if series else ''
    pages = re.findall(r'href="(?:https://hd\.kinozed\.org)?/' + prefix + r'page/(\d+)/"', page)
    if not pages:
        raise ValueError('Не найдена навигация Kinozed')
    return max(map(int, pages))


def parse(page, series=False):
    """Use only the main result cards, skipping carousels and recommendations."""
    cards = []
    for block in page.split('class="short clearfix with-mask newshort"')[1:]:
        def value(pattern):
            match = re.search(pattern, block, re.S)
            return clean(match[1]) if match else ''
        key = value(r'id="likes-id-(\d+)"')
        title = value(r'class="short-title" href="(?:https://hd\.kinozed\.org)?/movie/[^"]+">(.*?)</a>')
        if not title or not key:
            raise ValueError('Нет названия или идентификатора Kinozed')
        match = SEASON.search(title)
        season = match[1].replace(' ', '').replace('.', ',') if match else ''
        if season.lower() == 'всесезоны':
            season = 'Все сезоны'
        title = SEASON.sub('', title)
        if title == '-' and '/movie/igra-sudby-2021-1-sezon/' in block:
            title = 'Игра судьбы'
        fields = {k: clean(v) for k, v in re.findall(r'class="padshort"><span>([^:]+):</span>(.*?)</div>', block, re.S)}
        image = value(r'<img [^>]*data-src="(/uploads/[^"]+)"')
        if not re.fullmatch(r'/uploads/[\w./%-]+\.(?:png|webp|jpe?g)', image, re.I) or '..' in image:
            image = ''
        summary = value(r'class="sd-text">(.*?)</div>')
        row = [int(key), title, fields.get('Год', ''), season, image]
        details = [fields.get('Страна', ''), fields.get('Жанр', ''), summary]
        cards.append(('series' if series or season else 'films', row, details))
    if not cards or len(cards) != page.count('class="short-title"'):
        raise ValueError('Изменилась разметка Kinozed')
    return cards


def write(path, data):
    text = json.dumps(data, ensure_ascii=False, separators=(',', ':')) + '\n'
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        path.write_text(text, encoding='utf-8')


def publish(cards, folder=OUT, incremental=False):
    folder.mkdir(exist_ok=True, parents=True)
    by_id, info = {}, {}
    if incremental:
        for section in ('films', 'series'):
            for row in json.loads((folder / (section + '.json')).read_text(encoding='utf-8')):
                by_id[row[0]] = (section, row)
        for path in folder.glob('info-*.json'):
            info.update(json.loads(path.read_text(encoding='utf-8')))
    fresh = {}
    for kind, row, detail in cards:
        key = row[0]
        if (fresh.get(key) or by_id.get(key) or [None])[0] == 'series':
            kind = 'series'
        fresh[key] = (kind, row)
        info[str(key)] = detail
    # Keep the existing order when revisiting old pages. Put new arrivals first.
    combined = {k: v for k, v in fresh.items() if k not in by_id}
    combined.update(by_id)
    combined.update(fresh)
    chunks = {}
    for key in sorted(combined):
        chunks.setdefault(key % 100, {})[str(key)] = info[str(key)]
    for index, chunk in chunks.items():
        write(folder / f'info-{index}.json', chunk)
    for section in ('films', 'series'):
        rows = [row for kind, row in combined.values() if kind == section]
        write(folder / (section + '.json'), rows)
        print('Kinozed', section, len(rows))


def collect(directory=None):
    cards = []
    for series in (False, True):
        def read(n):
            if directory:
                return (directory / (('s' if series else '') + str(n))).read_text(encoding='utf-8')
            section = ('tvseries/' if n == 1 else 'xfsearch/tvseries/') if series else ''
            url = HOST + section + (f'page/{n}/' if n > 1 else '')
            time.sleep(0.7)
            with urlopen(Request(url, headers={'Accept-Language': 'ru'}), timeout=12) as res:
                return res.read().decode('utf-8')
        first = read(1)
        last = page_count(first, series)
        if directory:
            pages = range(1, last + 1)
        else:
            # Four runs per day. Recheck new items and rotate through the archive.
            batch = 8 if series else 44
            slot = int(time.time() // 21600)
            start = 1 + (slot * batch) % last
            pages = sorted({1, 2, last, *(1 + (start - 1 + n) % last for n in range(batch))})
        for i in pages:
            cards.extend(parse(first if i == 1 else read(i), series))
        print('Kinozed', 'series' if series else 'all', len(pages), '/', last)
    return cards


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pages', type=Path, help='Complete locally saved index pages')
    args = parser.parse_args()
    try:
        publish(collect(args.pages), incremental=not args.pages)
    except (OSError, ValueError) as error:
        if args.pages:
            raise
        print('::warning::Kinozed: обновление пропущено, сохранён предыдущий каталог.', error)
