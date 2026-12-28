"""Optional title page and continuous pagination."""
from datetime import date
import re

from .analyze import CITY, BLANK_COVER_YEAR, find_cover, text, visible_text, paragraph_style, protected_front, suspected_cover
from .fields import append_field, has_field, text_run
from .opc import REL, W, PackageError, children, first
from .styles import assign
from .word import add_related_xml, attr, element, ensure, insert, remove, save, value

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


ACADEMIC_FIELDS=("Факультет: [название факультета]", "Кафедра: [название кафедры]", "Дисциплина: [название дисциплины]")


def blank_title_rows():
    from .cover_contract import GUBKIN_LINES, MINISTRY_LINES
    u="FKTitleUniversity"; b=("FKTitleBlank","")
    # Keep the existing editable template layout and legacy prefix intact.
    return tuple((u,line) for line in MINISTRY_LINES)+(
        (u," ".join(GUBKIN_LINES)),b,*(("FKTitleMain",label) for label in ACADEMIC_FIELDS),
        b,("FKTitleWork","[Вид и номер работы]"),("FKTitleTopic","[Тема работы]"),
        ("FKTitleMain","Вариант: [номер варианта]"),
        b,("FKTitlePerson","Выполнил:"),("FKTitlePerson","Группа: [номер группы]"),
        ("FKTitlePerson","[ФИО студента]"),("FKTitlePerson","Проверил:"),
        ("FKTitlePerson","[Должность и учёная степень]"),
        ("FKTitlePerson","[ФИО проверяющего]"),b,("FKTitleCity",BLANK_COVER_YEAR))


def blank_title_prefix(body):
    """Exact editable template, not a bypass for arbitrary added cover text."""
    prefix=children(body)[:len(blank_title_rows())]
    if len(prefix)!=len(blank_title_rows()):return None
    blocked=('drawing','object','ins','del','sectPr','fldChar','fldSimple','hyperlink','sdt','footnoteReference')
    for n,(style,content) in zip(prefix,blank_title_rows()):
        if (n.namespaceURI!=W or n.localName!='p' or not paragraph_style(n).endswith(style)
            or visible_text(n).strip()!=content or any(n.getElementsByTagNameNS(W,k) for k in blocked)):
            return None
    return len(prefix)-1


def add_blank_title(package,ids, *, page_break=True):
    body=first(package.document.documentElement,W,"body")
    if find_cover(body) or protected_front(body) or has_generated_cover(body,ids):
        return True
    if suspected_cover(body):
        package.warnings.append("source_cover_ambiguous")
        return False
    _insert_title_rows(body,ids,blank_title_rows(),page_break=page_break)
    package.warnings.append("blank_title_template_added")
    return True


def _insert_title_rows(body,ids,rows, *, page_break=True):
    anchor=body.firstChild
    following=next(iter(children(body)),None)
    for style,content in rows:
        para=element(body,"p")
        body.insertBefore(para,anchor)
        assign(para,ids[style])
        if content:para.appendChild(text_run(para,content))
    if not page_break:
        return
    if following is None or following.localName!="p":
        following=element(body,"p")
        body.insertBefore(following,next((n for n in children(body) if n.localName!="p"),None))
    ensure(ensure(following,"pPr"),"pageBreakBefore",{"val":1})


def add_title(package, ids, data):
    body = first(package.document.documentElement, W, "body")
    cover = find_cover(body)
    if protected_front(body):
        if data: package.warnings.append("existing_cover_preserved")
        return True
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
    university = ("FKTitleUniversity", "МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ"), ("FKTitleUniversity", "РОССИЙСКОЙ ФЕДЕРАЦИИ"), ("FKTitleUniversity", UNIVERSITY)
    blank = ("FKTitleBlank", "")
    main = [
        clean["faculty"], clean["department"], f'Курс: «{clean["course"]}»',
        "", clean["work"], f'«{clean["topic"]}»',
    ]
    if clean["detail"]:
        main.append(f'({clean["detail"]})')
    people = ["Выполнил:", "студент группы " + clean["group"], clean["student"], "Проверил:", clean["reviewer"]]
    for key in ("faculty", "department"):
        if clean[key].isupper():
            clean[key] = clean[key][:1] + clean[key][1:].lower()
    main[:2] = [clean["faculty"], clean["department"]]
    rows = [*university, blank, *(("FKTitleWork" if index == 4 else "FKTitleMain", item)
                                   for index, item in enumerate(main)), *[blank] * 3,
            *(("FKTitlePerson", item) for item in people), *[blank] * 3, ("FKTitleCity", "Москва, " + year)]
    _insert_title_rows(body,ids,rows)
    return True


def normalize_institution(package):
    """Expand well-known cover boilerplate without copying data from a template."""
    from .references import plain_paragraph, replace_range
    body = first(package.document.documentElement, W, "body")
    cover = find_cover(body)
    if not cover or protected_front(body):
        return {}
    opening = children(body)[:3]
    if len(opening) != 3 or any(node.localName != "p" for node in opening):
        return {}
    ministry, university, continuation = map(text, opening)
    patch = {}
    for node in children(body)[2:cover[0]]:
        label = text(node).strip()
        if re.match(r"^(ФАКУЛЬТЕТ|КАФЕДРА)\b", label) and label.isupper() and plain_paragraph(node):
            patch[node] = label[:1] + label[1:].lower()
    if (re.fullmatch(r"МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РФ", ministry.strip(), re.I)
            and plain_paragraph(opening[0])):
        patch[opening[0]] = MINISTRY
    combined = " ".join((university + " " + continuation).upper().split())
    if (combined.startswith("РОССИЙСКИЙ ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ НЕФТИ И ГАЗА")
            and "НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ УНИВЕРСИТЕТ" in combined and "ГУБКИНА" in combined
            and all(plain_paragraph(node) for node in opening[1:])):
        patch[opening[1]] = UNIVERSITY
        patch[opening[2]] = ""
    for node, content in patch.items():
        replace_range(node, 0, len(text(node)), [text_run(node, content)] if content else [])
    return patch


def format_existing_cover(package, ids):
    body = first(package.document.documentElement, W, "body")
    cover = find_cover(body)
    if not cover or protected_front(body):
        return
    blocks = children(body)[:cover[0] + 1]
    if blocks and (text(blocks[0]) == MINISTRY or (len(blocks)>1 and text(blocks[0])+" "+text(blocks[1])==MINISTRY)):
        props = first(blocks[0], W, "pPr")
        if props is not None and value(first(props, W, "pStyle")) == ids["FKTitleUniversity"]:
            return
    blank_run = 0
    for index, node in enumerate(blocks):
        if (node.namespaceURI, node.localName) != (W, "p"):
            continue
        para = text(node).strip()
        props = first(node, W, "pPr")
        alignment = value(first(props, W, "jc")) if props is not None else ""
        existing = value(first(props, W, "pStyle")) if props is not None else ""
        if existing.startswith("FKTitle") and existing not in {ids["FKTitleBlank"], ids["FKTitleSpacer"]}:
            blank_run = 0
            continue
        if index == cover[0]:
            key = "FKTitleCity"
        elif not para and not any(child.localName not in {"pPr", "r"} for child in children(node)):
            blank_run += 1
            key = "FKTitleBlank" if blank_run <= (1 if index < 12 else 3) else "FKTitleSpacer"
        elif alignment == "right":
            key = "FKTitlePerson"
        elif index < 3 and para.upper() == para:
            key = "FKTitleUniversity"
        elif re.match(r"^(?:домашнее задание|расч[её]тное задание|лабораторная работа|практическая работа|курсовая работа)\b", para, re.I):
            key = "FKTitleWork"
        else:
            key = "FKTitleMain"
        if para:
            blank_run = 0
        props = assign(node, ids[key], keep_list=False, preserve_breaks=False)
        remove(props, "tabs", "rPr")
        for run in children(node, W, "r"):
            rpr = first(run, W, "rPr")
            if rpr is not None:
                remove(rpr, "rFonts", "sz", "szCs", "color", "b", "bCs", "i", "iCs")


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
    matched=CITY.fullmatch(content)
    if not matched:return None
    start,end=matched.span(1)
    replace_range(node, start, end, [text_run(node, year)])
    return node, start, end


def _lift_floating_page_number(footer, style):
    """Replace only a dual-format floating box containing one pure live PAGE."""
    mc = 'http://schemas.openxmlformats.org/markup-compatibility/2006'
    body = footer.documentElement
    top = children(body)
    if len(top) != 1 or (top[0].namespaceURI, top[0].localName) != (W, 'p'):
        return False
    para = top[0]
    runs = [n for n in children(para) if (n.namespaceURI, n.localName) != (W, 'pPr')]
    if len(runs) != 1 or (runs[0].namespaceURI, runs[0].localName) != (W, 'r'):
        return False
    entries = [n for n in children(runs[0]) if (n.namespaceURI, n.localName) != (W, 'rPr')]
    if len(entries) != 1 or (entries[0].namespaceURI, entries[0].localName) != (mc, 'AlternateContent'):
        return False
    branches = children(entries[0])
    if [(n.namespaceURI, n.localName) for n in branches] != [(mc, 'Choice'), (mc, 'Fallback')]:
        return False
    for branch, drawing_tag in zip(branches, ('drawing', 'pict')):
        declared = children(branch)
        if len(declared) != 1 or (declared[0].namespaceURI, declared[0].localName) != (W, drawing_tag):
            return False
        boxes = branch.getElementsByTagNameNS(W, 'txbxContent')
        if len(boxes)!=1 or len(children(boxes[0])) != 1:
            return False
        inside = children(boxes[0])[0]
        if (inside.namespaceURI, inside.localName) != (W, 'p'):
            return False
        if any(n.localName in {'blip','imagedata','hyperlink','oleObject','binData','commentRangeStart',
                               'bookmarkStart','fldSimple','object','AlternateContent'}
               or any(a.namespaceURI == REL[:-1] for a in n.attributes.values())
               for n in branch.getElementsByTagNameNS('*', '*')):
            return False
        payload=[]
        for n in children(inside):
            if (n.namespaceURI,n.localName)==(W,'pPr'):
                continue
            if (n.namespaceURI,n.localName)!=(W,'r'):
                return False
            payload.extend(c for c in children(n) if (c.namespaceURI,c.localName)!=(W,'rPr'))
        if [(c.namespaceURI,c.localName) for c in payload] != [
                (W,'fldChar'),(W,'instrText'),(W,'fldChar'),(W,'t'),(W,'fldChar')]:
            return False
        x,code,y,num,z=payload
        if [value(n,'fldCharType') for n in (x,y,z)] != ['begin','separate','end']:
            return False
        literal=lambda n: ''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE)
        if literal(code).strip().upper()!='PAGE' or not re.fullmatch(r'[0-9]+',literal(num).strip()):
            return False
        if len(branch.getElementsByTagNameNS(W,'p'))!=1 or len(branch.getElementsByTagNameNS(W,'t'))!=1:
            return False
    plain = element(body, 'p')
    assign(plain, style, keep_list=False, preserve_breaks=False)
    append_field(plain,'PAGE')
    body.replaceChild(plain,para)
    return True


def pagination(package, ids, cover, profile):
    sections = package.document.getElementsByTagNameNS(W, "sectPr")
    if not sections:
        return
    inherited = None
    body = first(package.document.documentElement,W,"body")
    protected_sections = {x for n in protected_front(body) for x in n.getElementsByTagNameNS(W,"sectPr")}
    for index, section in enumerate(sections):
        if section in protected_sections: continue
        # 0.7 cm from physical bottom, body margins unchanged.
        ensure(section, "pgMar", {"footer": 397})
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
        _lift_floating_page_number(footer, ids["FKPage"])
        if not has_field(footer, "PAGE"):
            para = element(footer.documentElement, "p")
            footer.documentElement.appendChild(para)
            assign(para, ids["FKPage"])
            append_field(para, "PAGE")
            save(package, inherited, footer)
        # Normalize the actual existing PAGE paragraph, not only new footers.
        for para in children(footer.documentElement, W, "p"):
            if has_field(para, "PAGE"):
                # Strip plain decorative page-number prefixes, not other fields.
                for run in list(children(para,W,'r')):
                    if re.fullmatch(r'\s*(?:стр\.?|страница|лист\s*/?)\s*',text(run),re.I) and all(c.localName in {'rPr','t'} for c in children(run)):
                        para.removeChild(run)
                props = assign(para, ids["FKPage"], keep_list=False, preserve_breaks=False)
                remove(props, "tabs", "rPr")
                ensure(props, "jc", {"val": "center"})
                ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
                ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto"})
                for run in para.getElementsByTagNameNS(W, "r"):
                    rpr = ensure(run, "rPr")
                    remove(rpr, "rStyle", "sz", "szCs", "rFonts", "color")
                    ensure(rpr, "i", {"val": 0})
                    ensure(rpr, "b", {"val": 0})
            elif not text(para).strip() and not any(para.getElementsByTagNameNS(W, tag) for tag in ("drawing", "object", "fldChar", "fldSimple", "bookmarkStart", "bookmarkEnd", "br")) and not any(first(r, W, "tab") is not None for r in para.getElementsByTagNameNS(W, "r")):
                footer.documentElement.removeChild(para)
        save(package, inherited, footer)
        # Lower only a plain PAGE footer. Authored footer content stays at its baseline position.
        only = children(footer.documentElement)
        if (len(only) == 1 and only[0].localName == "p" and has_field(only[0], "PAGE")
                and re.fullmatch(r"\s*[0-9]*\s*", text(only[0]))
                and not any(only[0].getElementsByTagNameNS(W, tag)
                            for tag in ("drawing", "object", "hyperlink", "tbl"))):
            ensure(section, "pgMar", {"footer": profile.get("simple_footer_twips", 397)})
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
            body = first(package.document.documentElement, W, "body")
            city = find_cover(body)
            if city and not protected_front(body):
                props = ensure(city[1], "pPr")
                ensure(props, "spacing", {"before": 850, "after": 0, "line": 240, "lineRule": "auto"})
    save(package, package.main, package.document)
