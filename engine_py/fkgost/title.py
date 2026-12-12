"""Optional title page and continuous pagination."""
from datetime import date
import re

from .analyze import CITY, find_cover, text
from .fields import append_field, has_field, text_run
from .opc import REL, W, PackageError, children, first
from .styles import assign
from .word import add_related_xml, attr, element, ensure, insert, save, value

MINISTRY = "МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ"
UNIVERSITY = (
    "ФЕДЕРАЛЬНОЕ ГОСУДАРСТВЕННОЕ АВТОНОМНОЕ ОБРАЗОВАТЕЛЬНОЕ УЧРЕЖДЕНИЕ ВЫСШЕГО "
    "ОБРАЗОВАНИЯ «РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И ГАЗА "
    "(НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ УНИВЕРСИТЕТ) ИМЕНИ И.М. ГУБКИНА»"
)
TITLE_KEYS = ("faculty", "department", "course", "work", "topic", "detail", "group", "student", "reviewer")
def has_generated_cover(body, ids):
    paragraphs = children(body, W, "p")
    if not paragraphs:
        return False
    style = first(first(paragraphs[0], W, "pPr"), W, "pStyle") if first(paragraphs[0], W, "pPr") else None
    return value(style) == ids["FKTitleUniversity"] or text(paragraphs[0]) == MINISTRY


def add_title(package, ids, data):
    body = first(package.document.documentElement, W, "body")
    cover = find_cover(body)
    if not data:
        return cover is not None
    if cover or has_generated_cover(body, ids):
        package.warnings.append("existing_cover_preserved")
        return True

    clean = {}
    for key in TITLE_KEYS:
        item = data.get(key, "")
        if not isinstance(item, str) or any(ord(char) < 32 for char in item) or len(item) > 400:
            raise PackageError("Поле титульного листа имеет недопустимое значение.")
        clean[key] = item.strip()
    if any(not clean[key] for key in TITLE_KEYS if key != "detail"):
        raise PackageError("Заполните обязательные поля титульного листа.")
    year = str(data.get("year", date.today().year))
    if not re.fullmatch(r"(?:19|20|21)\d{2}", year):
        raise PackageError("Год должен содержать четыре цифры.")
    university = ("FKTitleUniversity", MINISTRY), ("FKTitleUniversity", UNIVERSITY)
    blank = ("FKTitleBlank", "")
    main = [
        clean["faculty"], clean["department"], f'Курс: «{clean["course"]}»',
        "", clean["work"], f'«{clean["topic"]}»',
    ]
    if clean["detail"]:
        main.append(f'({clean["detail"]})')
    people = ["Выполнил:", "студент группы " + clean["group"], clean["student"], "Проверил:", clean["reviewer"]]
    rows = [*university, blank, *(("FKTitleMain", item) for item in main), *[blank] * 3,
            *(("FKTitlePerson", item) for item in people), *[blank] * 3, ("FKTitleCity", "Москва, " + year)]
    anchor = body.firstChild
    following = next(iter(children(body)), None)
    for style, content in rows:
        para = element(body, "p")
        body.insertBefore(para, anchor)
        assign(para, ids[style])
        if content:
            para.appendChild(text_run(para, content))
    if following is None or following.localName != "p":
        following = element(body, "p")
        body.insertBefore(following, next((node for node in children(body) if node.localName != "p"), None))
    ensure(ensure(following, "pPr"), "pageBreakBefore", {"val": 1})
    return True


def update_title_year(package, year):
    body = first(package.document.documentElement, W, "body")
    cover = find_cover(body)
    if cover is None or not isinstance(year, str) or not re.fullmatch(r"(?:19|20|21)\d{2}", year):
        raise PackageError("Проверьте год и исходный титульный лист.")
    from .references import plain_paragraph, replace_range
    node = cover[1]
    if not plain_paragraph(node):
        package.warnings.append("existing_cover_preserved")
        return None
    content = text(node)
    start, end = CITY.fullmatch(content).span(1)
    replace_range(node, start, end, [text_run(node, year)])
    return node, start, end


def pagination(package, ids, cover):
    sections = package.document.getElementsByTagNameNS(W, "sectPr")
    if not sections:
        return
    inherited = None
    for index, section in enumerate(sections):
        current = next((node for node in children(section, W, "footerReference")
                        if value(node, "type") == "default"), None)
        if current is None and inherited is None:
            path, ident = add_related_xml(package, "footer", "footer", "ftr", "footerFkgost")
            current = element(section, "footerReference", {"type": "default"})
            attr(current, "id", ident, REL[:-1])
            insert(section, current)
        if current is not None:
            ident = current.getAttributeNS(REL[:-1], "id")
            relation = package.rels.get(package.main, {}).get(ident)
            if not relation or relation[0] != REL + "footer" or relation[2]:
                raise PackageError("Повреждена ссылка на колонтитул.")
            inherited = relation[1]
        footer = package.dom(inherited)
        if not has_field(footer, "PAGE"):
            para = element(footer.documentElement, "p")
            footer.documentElement.appendChild(para)
            assign(para, ids["FKPage"])
            append_field(para, "PAGE", dirty=True)
            save(package, inherited, footer)
        count = first(section, W, "pgNumType")
        if count is not None and count.hasAttributeNS(W, "start"):
            count.removeAttributeNS(W, "start")
        if index == 0 and cover:
            ensure(section, "titlePg", {"val": 1})
            first_footer = next((node for node in children(section, W, "footerReference")
                                 if value(node, "type") == "first"), None)
            if first_footer is None:
                path, ident = add_related_xml(package, "footer", "footer", "ftr", "footerTitleFkgost")
                first_footer = element(section, "footerReference", {"type": "first"})
                attr(first_footer, "id", ident, REL[:-1])
                insert(section, first_footer)
                empty = package.dom(path)
                empty.documentElement.appendChild(element(empty.documentElement, "p"))
                save(package, path, empty)
            else:
                first_ident = first_footer.getAttributeNS(REL[:-1], "id")
                first_path = package.rels[package.main].get(first_ident, ("", ""))[1]
                if not first_path or has_field(package.dom(first_path), "PAGE"):
                    package.warnings.append("first_footer_requires_review")
    save(package, package.main, package.document)
