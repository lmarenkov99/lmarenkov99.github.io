import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kinozed import page_count, parse, publish


def sample(key, title):
    return f'''<div class="short clearfix with-mask newshort">
    <img data-src="/uploads/{key}.jpg">
    <a class="short-title" href="https://hd.kinozed.org/movie/test-{key}/">{title}</a>
    <div class="padshort"><span>Год:</span> 2020</div>
    <div class="sd-text">Описание</div><span id="likes-id-{key}">12</span></div>'''


class KinozedTest(unittest.TestCase):
    def test_sections(self):
        page = '<a href="https://hd.kinozed.org/xfsearch/tvseries/page/289/">289</a><a href="/page/1658/">1658</a>'
        self.assertEqual(page_count(page, True), 289)
        self.assertEqual(page_count(page, False), 1658)
        self.assertEqual(parse(sample(3, 'Сериал (1-2 cезон)'))[0][1][1:4], ['Сериал', '2020', '1-2'])
        self.assertEqual(parse(sample(1, 'Фильм &amp; кино'))[0][1][1], 'Фильм & кино')
        with self.assertRaises(ValueError):
            parse('<title>Ошибка</title>')

    def test_merge_and_refresh(self):
        first = parse(sample(123, 'Сериал') + sample(456, 'Фильм'))
        also = parse(sample(123, 'Сериал'), True)
        with TemporaryDirectory() as name:
            folder = Path(name)
            publish(first + also, folder)
            publish(parse(sample(123, 'Сериал') + sample(789, 'Новинка')), folder, True)
            def ids(section):
                return [r[0] for r in json.loads((folder / (section+'.json')).read_text())]
            self.assertEqual(ids('series'), [123])
            self.assertEqual(ids('films'), [789, 456])
            self.assertEqual(json.loads((folder / 'info-23.json').read_text())['123'][2], 'Описание')


if __name__ == '__main__':
    unittest.main()
