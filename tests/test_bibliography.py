from io import BytesIO
import unittest

from engine_py.fkgost.analyze import text
from engine_py.fkgost.bibliography import apply_bibliography, bibliography_review, locate_entries, review_entry
from engine_py.fkgost.opc import W, Package
from engine_py.fkgost.styles import apply_styles
from tests.synthetic import parts
from tests.test_styles import PROFILE, input_with_paragraphs

BOOK = {"title": "Свойства образцов", "place": "Москва", "publisher": "Учебная печать", "year": "2024"}
ARTICLE = {"title": "Расчёт", "journal": "Сборник испытаний", "year": "2021", "pages": "3–9"}
WEB = {"title": "Методика", "url": "https://example.test/test", "accessed_at": "01.12.2026"}


class BibliographyTests(unittest.TestCase):
    def test_templates_and_missing_data(self):
        templates = [
            ("book", BOOK, "Свойства образцов — Москва : Учебная печать, 2024."),
            ("article", ARTICLE, "Расчёт // Сборник испытаний — 2021 — С. 3–9."),
            ("conference", ARTICLE, "Расчёт // Сборник испытаний — 2021 — С. 3–9."),
            ("thesis", {"title": "Измерения", "place": "Москва", "year": "2019", "extent": "80 с."},
             "Измерения — Москва, 2019 — 80 с."),
            ("standard", {"designation": "ГОСТ 0000", "title": "Синтетический стандарт", "year": "2000"},
             "ГОСТ 0000. Синтетический стандарт — 2000."),
            ("act", {"designation": "№ 00", "title": "Синтетический акт", "date": "15.02.2020"},
             "№ 00. Синтетический акт — 15.02.2020."),
            ("report", {"title": "Отчёт испытаний", "year": "2025"}, "Отчёт испытаний — 2025."),
            ("web", WEB, "Методика — URL: https://example.test/test (дата обращения: 01.12.2026)."),
            ("foreign", {**BOOK, "title": "Tests", "place": "London", "publisher": "Example"},
             "Tests — London : Example, 2024."),
        ]
        for kind, fields, golden in templates:
            with self.subTest(kind=kind):
                ready = review_entry("Исходная запись", {"kind": kind, **fields})
                self.assertEqual(ready["proposed"], golden)
                missing = review_entry("Исходная запись", {"kind": kind, **fields, "title": ""})
                self.assertEqual(missing["proposed"], "Исходная запись")
                self.assertIn("title", missing["missing"])
                self.assertEqual(ready["provenance"]["title"], "user")
        bad = review_entry("Ресурс", {"kind": "web", **WEB, "accessed_at": "31.11.2026"})
        self.assertIn("accessed_at", bad["missing"])

    def test_numbering_duplicate_review_and_interval(self):
        source = input_with_paragraphs('''
<w:p><w:r><w:t>Диапазон [0;1], ссылка [1].</w:t></w:r></w:p>
<w:p><w:r><w:t>Список использованной литературы</w:t></w:r></w:p>
<w:p><w:r><w:t>1. Запись</w:t></w:r></w:p>
<w:p><w:r><w:t>2. Запись</w:t></w:r></w:p>
<w:p><w:r><w:t>Приложение А</w:t></w:r></w:p>
''')
        package = Package(source)
        entries = locate_entries(package)
        review = bibliography_review(package, entries)
        self.assertEqual([item["possible_duplicate"] for item in review], [True, True])
        ids = apply_styles(package, PROFILE)
        apply_bibliography(package, ids, entries, {"2": {"kind": "book", **BOOK}})
        output = package.write()
        result = Package(output)
        self.assertIn("Диапазон [0;1], ссылка [1].", text(result.document))
        self.assertIn("Москва : Учебная печать, 2024.", text(result.document))
        self.assertEqual(len(result.document.getElementsByTagNameNS(W, "numPr")), 2)
        entries = locate_entries(result)
        apply_bibliography(result, apply_styles(result, PROFILE), entries, {})
        self.assertEqual(parts(BytesIO(result.write())), parts(BytesIO(output)))

    def test_native_list_does_not_number_trailing_prose_on_repeat(self):
        source = input_with_paragraphs('''
<w:p><w:r><w:t>Список литературы</w:t></w:r></w:p>
<w:p><w:r><w:t>1. Учебная работа.</w:t></w:r></w:p>
<w:p><w:r><w:t>2. Методические указания.</w:t></w:r></w:p>
<w:p><w:r><w:t>Примечание: записи приведены в неполном виде.</w:t></w:r></w:p>
''')
        p = Package(source)
        apply_bibliography(p, apply_styles(p, PROFILE), locate_entries(p), {})
        once = p.write()
        p = Package(once)
        self.assertEqual(len(locate_entries(p)), 2)
        apply_bibliography(p, apply_styles(p, PROFILE), locate_entries(p), {})
        self.assertEqual(parts(BytesIO(p.write())), parts(BytesIO(once)))
