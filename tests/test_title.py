from io import BytesIO
import unittest

from engine_py.fkgost.analyze import text
from engine_py.fkgost.fields import has_field
from engine_py.fkgost.opc import REL, W, Package, children, first
from engine_py.fkgost.styles import apply_styles
from engine_py.fkgost.title import MINISTRY, add_title, find_cover, pagination
from engine_py.fkgost.word import value
from tests.synthetic import parts, sample
from tests.test_styles import PROFILE, input_with_paragraphs

TITLE = {"faculty": "Факультет испытаний", "department": "Кафедра моделей",
         "course": "Численные методы", "work": "Работа № 1", "topic": "Тестовый образец",
         "group": "ТЕСТ-01", "student": "Исполнитель", "reviewer": "Проверяющий", "year": 2040}


def formatted(source):
    package = Package(source)
    styles = apply_styles(package, PROFILE)
    pagination(package, styles, add_title(package, styles, TITLE), PROFILE)
    return package.write()


class TitleTests(unittest.TestCase):
    def test_title_footer_and_repeat(self):
        output = formatted(sample())
        package = Package(output)
        body = first(package.document.documentElement, W, "body")
        self.assertEqual([text(n) for n in children(body, W, "p")[:2]], ["МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ", "РОССИЙСКОЙ ФЕДЕРАЦИИ"])
        index, cover = find_cover(body)
        self.assertEqual(text(cover), "Москва, 2040")
        next_paragraph = children(body)[index + 1]
        self.assertEqual(value(first(first(next_paragraph, W, "pPr"), W, "pageBreakBefore")), "1")
        section = first(body, W, "sectPr")
        self.assertEqual(value(first(section, W, "titlePg")), "1")
        refs = {value(ref, "type"): package.rels[package.main][ref.getAttributeNS(REL[:-1], "id")][1]
                for ref in children(section, W, "footerReference")}
        self.assertTrue(has_field(package.dom(refs["default"]), "PAGE"))
        self.assertFalse(has_field(package.dom(refs["first"]), "PAGE"))
        self.assertEqual(parts(BytesIO(output)), parts(BytesIO(formatted(output))))

    def test_preserve_existing_cover(self):
        package = Package(formatted(input_with_paragraphs('<w:p><w:r><w:t>Москва, 2021</w:t></w:r></w:p>')))
        self.assertIn("Москва, 2021", text(package.document))
        self.assertNotIn(MINISTRY, text(package.document))
