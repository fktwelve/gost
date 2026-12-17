"""Classify body blocks without editing the source package."""
from collections import Counter
import hashlib
import re

from .opc import C, M, REL, W, WP, Package, children, first, xml_memo


def text(node):
    return "".join(child.data for run in node.getElementsByTagNameNS(W, "t")
                   for child in run.childNodes if child.nodeType == child.TEXT_NODE)


def visible_text(node):
    """Text with semantic run separators; unlike text(), never glues tabs/breaks."""
    def walk(n):
        if n.nodeType != n.ELEMENT_NODE and n.nodeType != n.DOCUMENT_NODE:
            return ''
        if n.namespaceURI == W:
            if n.localName == 't':
                return ''.join(c.data for c in n.childNodes if c.nodeType == c.TEXT_NODE)
            if n.localName in ('tab', 'br', 'cr'):
                return '\t' if n.localName == 'tab' else '\n'
        return ''.join(walk(c) for c in n.childNodes)
    return walk(node)


def paragraph_style(node):
    props = first(node, W, "pPr")
    style = first(props, W, "pStyle") if props is not None else None
    return style.getAttributeNS(W, "val") if style is not None else ""


# Whole-paragraph labels only; never substring replacements in body text.
BIBLIO_HEADINGS = {"нормативные источники", "список литературы", "список используемой литературы", "список использованной литературы", "список источников", "список использованных источников", "список используемых источников", "библиографический список", "список использованных источников и литературы", "список источников и литературы"}
BIBLIO_HEADINGS.update({"литература", "использованная литература", "источники", "использованные источники",
                       "список нормативных документов"})

def bibliography_heading(label):
    label = " ".join(label.casefold().strip().split()).rstrip(".:")
    label = re.sub(r"^\d{1,3}[.)]?\s+", "", label)
    return label in BIBLIO_HEADINGS


def contents_heading(label):
    return bool(re.fullmatch(r"(?:содержание|оглавление)(?:\s*стр\.?)?", " ".join(label.strip().split()).rstrip(":."), re.I))


CITY = re.compile(r"^\s*Москва\s*[,–-]?\s*(19\d{2}|20\d{2}|21\d{2})\s*(?:г\.?)?\s*$", re.I)


BLANK_COVER_YEAR = "Москва, [год]"


def find_cover(body):
    opening = children(body)
    for index, node in enumerate(opening[:90]):
        if node.namespaceURI != W or node.localName != "p":continue
        if CITY.fullmatch(text(node)):
            return index,node
        if (index<35 and text(node).strip()==BLANK_COVER_YEAR
                and paragraph_style(node).endswith('FKTitleCity') and opening
                and paragraph_style(opening[0]).endswith('FKTitleUniversity')):
            return index,node
    return None


def suspected_cover(body):
    """Do not add another title in front of recognizably nonstandard covers."""
    lines=[]
    for n in children(body)[:30]:
        if n.namespaceURI!=W or n.localName!='p':break
        line=' '.join(visible_text(n).split()).casefold()
        if re.match(r'^(?:\d+(?:\.\d+)*[.)]? )?(?:введение|содержание|оглавление)\b',line):break
        if line:lines.append(line)
    if not lines:return False
    if re.fullmatch(r'титульный лист[.:]?',lines[0]):return True
    institutional=any(re.search(r'^министерство\b|\b(?:университет|институт|академия)\b',line) for line in lines[:4])
    work=any(re.match(r'^(?:отч[её]т\b|(?:расч[её]тно[-–]графическая|курсовая|лабораторная|контрольная|практическая|дипломная) работа|домашнее задание|выпускная квалификационная работа)',line) for line in lines)
    people=any(re.match(r'^(?:выполнил[аи]?|проверил[аи]?|исполнитель|студент(?:ка)? группы)\s*[:\-–]?',line) for line in lines)
    return (institutional and (work or people)) or (work and people)


def protected_front(body):
    blocks = children(body)
    assignment = next((i for i,n in enumerate(blocks[:100]) if n.localName == 'p' and text(n).strip().casefold() == 'задание на практику'), None)
    if assignment is not None:
        intro = next((i for i,n in enumerate(blocks) if i > assignment and n.localName == 'p' and text(n).strip().casefold() == 'введение'), None)
        if intro is not None:
            # A generated TOC is after the protected forms, not part of them.
            boundary=next((i for i in range(assignment+1,intro) if blocks[i].localName=='p' and (paragraph_style(blocks[i]).endswith('FKTOCHeader') or contents_heading(visible_text(blocks[i])))),intro)
            return set(blocks[:boundary])
    cover=find_cover(body)
    if cover:
        front=blocks[:cover[0]+1]
        if any(n.getElementsByTagNameNS(W,'drawing') or n.localName=='tbl' for n in front) or any('оценка:' in text(n).casefold() and 'рейтинг' in text(n).casefold() for n in front):
            return set(front)
    return set()


def named_roles(package):
    roles = {}
    for kind, target, external in package.rels.get(package.main, {}).values():
        if kind != REL + "styles" or external:
            continue
        # Preserve live edits and the footer DOM inventory used by request_update,
        # even if a nonstandard package also links a footer as its style sheet.
        if (target in package.xml or target.startswith("word/footer")
                or package.content_type(target).endswith(".footer+xml")):
            roles.update(_style_roles(package.dom(target).documentElement))
        else:
            roles.update(xml_memo(package.parts[target], package.limits, "outline",
                                  lambda: _style_roles(package.dom(target).documentElement)))
    return roles


def _style_roles(styles):
    roles = {}
    for style in children(styles, W, "style"):
        props = first(style, W, "pPr")
        level = first(props, W, "outlineLvl") if props else None
        if level is not None:
            value = level.getAttributeNS(W, "val")
            if value.isascii() and value.isdecimal() and int(value) in range(9):
                roles[style.getAttributeNS(W, "styleId")] = int(value) + 1
    return roles


def directly_bold_heading(node, content, require_center=True):
    if not content or len(content) > 160 or content.endswith((".", "!", "?")):
        return False
    props = first(node, W, "pPr")
    center = first(props, W, "jc") if props is not None else None
    if require_center and (center is None or center.getAttributeNS(W, "val") != "center"):
        return False
    runs = [run for run in children(node, W, "r") if text(run).strip()]
    if not runs:
        return False
    for run in runs:
        props = first(run, W, "rPr")
        flag = first(props, W, "b") if props is not None else None
        if flag is None or flag.getAttributeNS(W, "val") in {"0", "false", "off"}:
            return False
    return True


def figure_prose(s):
    """A leading reference plus a finite verb is not a caption, even beside a picture."""
    return re.match(r'^\s*рис(?:унок|\.)\s*№?\s*(?:[а-яёa-z]\.)?\d+(?:[.-]\d+)*\s+'
                    r'(?:показывает|иллюстрирует|отражает|демонстрирует|содержит)\b', s, re.I)


def classify(node, roles):
    if node.namespaceURI != W:
        return "unknown", None, 1
    if node.localName != "p":
        return {"tbl": "table", "sectPr": "section"}.get(node.localName, "unknown"), None, 1
    if node.getElementsByTagNameNS(C, "chart"):
        return "chart", None, 1
    if node.getElementsByTagNameNS(WP, "inline") or node.getElementsByTagNameNS(WP, "anchor"):
        return "picture", None, 1
    if node.getElementsByTagNameNS(M, "oMath"):
        return ("math" if not text(node).strip() or re.fullmatch(r"\s*\([А-ЯЁA-Z.0-9, ]+\)\s*", text(node), re.I)
                else "paragraph"), None, 1
    style = paragraph_style(node)
    from .fields import has_field
    if has_field(node, "PAGEREF") and any(
        link.getAttributeNS(W, "anchor").startswith(("_Toc", "fk_toc_"))
        for link in node.getElementsByTagNameNS(W, "hyperlink")
    ):
        return "toc", None, 1
    if style.startswith("FKTitle") or style.startswith("FK_FKTitle"):
        return "title", None, 1
    if style in {"FKTOCHeader", "FK_FKTOCHeader"} or re.fullmatch(r"(?:FK_)*TOC[1-9]", style):
        return "toc", None, 1
    if style.startswith("FKTableCaption"):
        return ("caption" if re.match(r"^\s*Таблица\s+\d", text(node), re.I) else "table_label"), None, 1
    if style.startswith("FKUnnumberedSub"):
        return "unnumbered_subheading", 2, 1
    if style.startswith("FKUnnumbered"):
        return "unnumbered_heading", 1, 1
    if style in {"FKBibliography", "FK_FKBibliography"}:
        return "bibliography", None, 1
    value = text(node).strip()
    if not value:
        return "blank", None, 1
    normalized = " ".join(value.casefold().split())
    if contents_heading(visible_text(node)):
        return "toc", None, 1
    if re.fullmatch(r"приложение(?:\s+[а-яa-z0-9]+)?", normalized):
        return "appendix", 1, 1
    normalized = re.sub(r'^\d{1,3}[.)]\s+(?=(?:список|библиографический список)\b)', '', normalized)
    if bibliography_heading(normalized) or normalized == "общий вывод":
        return "unnumbered_heading", 1, 1
    if normalized in {"введение", "заключение", "вывод", "выводы"}:
        # A previous pass moves a confirmed textual section prefix into a
        # Word numbering field. Do not lose that original section number
        # merely because w:t now contains only its heading label.
        props = first(node, W, "pPr")
        number = first(first(props, W, "numPr"), W, "numId")
        outline = first(props, W, "outlineLvl")
        from .word import value as attr
        num_id, level = attr(number), attr(outline)
        role_level = (int(level)+1) if level.isdecimal() and 0 <= int(level) < 9 else roles.get(style)
        if num_id.isdecimal() and int(num_id)>0 and role_level is not None:
            return "heading", role_level, 1
        return "unnumbered_heading", 1, 1
    if figure_prose(value):
        return "paragraph", None, 1
    if re.match(r"^(?:\d+\.\s+)?(таблица|рисунок)\s+(?:[ivxlcdm]+[-–.]|[а-яa-z]\.)?\d+\b", normalized):
        return "caption", None, 0.9
    props = first(node, W, "pPr")
    direct_level = first(props, W, "outlineLvl") if props else None
    explicit = re.match(r"^\s*(\d{1,3}(?:\.\d{1,3})*)\.?\s+(?=\S)",value)
    outline_value=direct_level.getAttributeNS(W,"val") if direct_level is not None else ""
    heading_outline=outline_value.isdecimal() and 0 <= int(outline_value) < 9
    if (re.match(r"^кейс\s+\d{1,3}\.\s+\S", normalized)
            and (roles.get(style) == 1 or style.casefold() == "heading1" or outline_value == "0")):
        return "unnumbered_heading", 1, 1
    if explicit and (style in roles or heading_outline or re.fullmatch(r"Heading[1-9]",style,re.I)):
        return "heading", min(9,explicit.group(1).count(".")+1),1
    if direct_level is not None:
        raw = direct_level.getAttributeNS(W, "val")
        if raw.isdecimal() and 0 <= int(raw) < 9:
            return "heading", int(raw) + 1, 1
    if style in roles:
        return "heading", roles[style], 1
    if match := re.fullmatch(r"Heading([1-9])", style, re.I):
        return "heading", int(match.group(1)), 1
    props = first(node, W, "pPr")
    if props is not None and first(props, W, "numPr") is not None:
        return "list", None, 1
    if directly_bold_heading(node, value):
        prefix = re.match(r"^(\d{1,3}(?:\.\d{1,3})*)\.?(?=\s)", value)
        return ("heading", prefix.group(1).count(".") + 1, 0.95) if prefix else ("display_heading", None, 0.9)
    if re.match(r"^\d+(?:\.\d+)+\.?\s+\S", value):
        return "candidate_heading", None, 0.6
    return "paragraph", None, 1



def assignment_solution_roles(blocks, start=0):
    """Recognize a paired assignment/solution report without guessing titles.

    Promote only a repeated, separately numbered and fully underlined series
    of solution prompts. The assignment's own list remains an ordinary list.
    """
    def label(n):
        if n.localName != "p" or n.getElementsByTagNameNS(W, "drawing"):
            return ""
        return " ".join(text(n).casefold().strip().rstrip(":.").split())
    assignments = [i for i in range(start,len(blocks)) if label(blocks[i]) == "задание"]
    solutions = [i for i in range(start,len(blocks)) if label(blocks[i]) == "решение"]
    if len(assignments)!=1 or len(solutions)!=1 or assignments[0]>=solutions[0]:
        return {}
    a,b=assignments[0],solutions[0]
    result={a:("heading",1,1),b:("heading",1,1)}
    stop=next((i for i in range(b+1,len(blocks)) if label(blocks[i]) in {
        "вывод", "выводы", "заключение"} | BIBLIO_HEADINGS),len(blocks))
    groups={}
    literal=[]
    for i in range(b+1,stop):
        n=blocks[i]
        if n.localName!="p" or n.getElementsByTagNameNS(M,"oMath") or n.getElementsByTagNameNS(W,"drawing"):
            continue
        pp=first(n,W,"pPr"); np=first(pp,W,"numPr") if pp is not None else None
        num=first(np,W,"numId") if np is not None else None
        if num is None:
            match=re.match(r'^\s*(\d{1,2})\)\s+\S',text(n))
            if match and directly_bold_heading(n,text(n).strip().rstrip('.:!?'),False):literal.append((i,int(match[1])))
            continue
        ident=num.getAttributeNS(W,"val")
        lvl=first(np,W,"ilvl"); level=lvl.getAttributeNS(W,"val") if lvl is not None else "0"
        runs=[r for r in children(n,W,"r") if text(r).strip()]
        if not runs or not ident or ident=="0":continue
        def underlined(r):
            rp=first(r,W,"rPr"); u=first(rp,W,"u") if rp is not None else None
            return u is not None and u.getAttributeNS(W,"val") not in {"none","0","false","off"}
        if all(underlined(r) for r in runs):groups.setdefault((ident,level),[]).append(i)
    def substantive_between(i,j):
        return any(blocks[k].localName=="tbl" or text(blocks[k]).strip() or
                   blocks[k].getElementsByTagNameNS(W,"drawing") or
                   blocks[k].getElementsByTagNameNS(M,"oMath")
                   for k in range(i+1,j))
    for indexes in groups.values():
        if len(indexes)<2:continue
        # Consecutive list items are not a chapter hierarchy.
        if not any(substantive_between(i,j) for i,j in zip(indexes,indexes[1:])):continue
        for i in indexes:result[i]=( "heading",2,0.95 )
    if len(literal)>=2 and [v for _,v in literal]==list(range(1,len(literal)+1)) and all(substantive_between(i,j) for (i,_),(j,_) in zip(literal,literal[1:])):
        for i,_ in literal:result[i]=('heading',2,.95)
    return result


def named_part_roles(blocks, start):
    """Only a repeated, fully bold series of explicit named parts."""
    candidates=[]
    for i,n in enumerate(blocks[start:],start):
        if n.localName!='p' or n.getElementsByTagNameNS(W,'drawing') or n.getElementsByTagNameNS(M,'oMath'):continue
        t=text(n).strip();m=re.fullmatch(r'Часть\s+([А-ЯЁA-Z0-9]+)[.:]\s+(.+)',t,re.I)
        if m and directly_bold_heading(n,t.rstrip('.:!?'),False):candidates.append((i,m[1].casefold()))
    if len(candidates)<2 or len({label for _,label in candidates})!=len(candidates):return {}
    return {i:('heading',1,.95) for i,_ in candidates}


def repeated_display_roles(blocks, roles, structure, start):
    """Corroborate sibling headings by a repeated structural pattern in one chapter.

    A single centered bold paragraph is not sufficient. Recognize distinct
    headings introducing separately numbered lists, or distinct captions with
    an actual table. Stop at explicit chapter/front/back-matter boundaries.
    """
    from .toc import compact_blank
    kinds = [structure.get(i) or classify(n, roles) for i, n in enumerate(blocks)]
    # In Word a paragraph's sectPr ends the section AFTER that paragraph.
    # It may be attached to a nonempty item, label or caption, not only a blank.
    ends = {i for i, n in enumerate(blocks)
            if first(first(n, W, 'pPr'), W, 'sectPr') is not None}
    groups = {}
    chapter = None
    def following(i):
        if i in ends:
            return None
        j = i + 1
        while j < len(blocks) and kinds[j][0] == 'blank':
            if not compact_blank(blocks[j]):
                return None
            j += 1
        return j if j < len(blocks) else None
    for i in range(start, len(blocks)):
        if i - 1 in ends:
            chapter = None
        kind, level, _ = kinds[i]
        break_flag = first(first(blocks[i], W, 'pPr'), W, 'pageBreakBefore')
        page_break = bool(break_flag is not None
                          and break_flag.getAttributeNS(W, 'val') not in {'0', 'false', 'off'})
        if kind == 'heading' and level == 1:
            chapter = i
        elif kind == 'display_heading' and page_break and chapter is None:
            # A centred bold title at the very start of the body with an
            # explicit page break is promoted to chapter 1 in the final pass.
            # Treat it as the chapter boundary here so the following object
            # headings can be corroborated as its sibling subsections.
            nxt = following(i)
            if nxt is not None and kinds[nxt][0] != 'table':
                chapter = i
        elif kind in ('unnumbered_heading', 'appendix', 'section', 'toc'):
            chapter = None
        if chapter is None or kind != 'display_heading':
            continue
        label = ' '.join(text(blocks[i]).strip().casefold().split())
        if label.endswith(':'):
            continue
        j = following(i)
        if j is None:
            continue
        if kinds[j][0] == 'list':
            num = first(first(first(blocks[j], W, 'pPr'), W, 'numPr'), W, 'numId')
            ident = num.getAttributeNS(W, 'val') if num is not None else ''
            if ident and ident != '0':
                groups.setdefault((chapter, 'list'), []).append((i, label, ident))
        elif kinds[j][0] == 'caption':
            match = re.match(r'^\s*таблица\s+(\d+)\b', text(blocks[j]), re.I)
            k = following(j)
            if match and k is not None and kinds[k][0] == 'table':
                groups.setdefault((chapter, 'table'), []).append((i, label, match[1]))
        elif kinds[j][0] in {'table', 'math'}:
            groups.setdefault((chapter, 'object'), []).append((i, label, None))
    result = {}
    for key, group in groups.items():
        if (len(group) >= 2 and len({label for _, label, _ in group}) == len(group)
                and (key[1] == 'object'
                     or len({ident for _, _, ident in group}) == len(group))):
            result.update({i: ('heading', 2, .95) for i, _, _ in group})
    return result


def analyze_package(package):
    roles = named_roles(package)
    body = first(package.document.documentElement, W, "body")
    blocks = []
    cover = find_cover(body)
    blocks_in_document = children(body)
    chapter = False
    front = protected_front(body)
    start=cover[0]+1 if cover else 0
    assignment_structure = assignment_solution_roles(blocks_in_document, start)
    local_solution_steps = {i for i,(_,level,_) in assignment_structure.items()
                            if level==2 and re.match(r'^\s*\d{1,2}\)\s+\S',text(blocks_in_document[i]))}
    structure = dict(assignment_structure)
    structure.update(named_part_roles(blocks_in_document,start))
    structure.update(repeated_display_roles(blocks_in_document, roles, structure, start))
    # Repeated labels introducing lists are not sibling chapters of the
    # numbered sections that contain them. Explicit heading styles prevail.
    leadins=Counter(text(n).strip().casefold() for i,n in enumerate(blocks_in_document[:-1])
                    if n.localName=='p' and re.fullmatch(r'[^:]{1,60}:',text(n).strip()) and
                    classify(blocks_in_document[i+1],roles)[0]=='list')
    for index, node in enumerate(blocks_in_document):
        role, level, confidence = classify(node, roles)
        if node in front:
            role, level, confidence = "protected_front", None, 1
        elif cover and index <= cover[0] and (node.namespaceURI, node.localName) == (W, "p"):
            role, level, confidence = "title", None, 1
        elif index in structure:
            role, level, confidence = structure[index]
            if level == 1: chapter = True
        elif role == "heading" and level == 1:
            chapter = True
        elif (role == "paragraph" and chapter and leadins[text(node).strip().casefold()]<2 and directly_bold_heading(node, text(node).strip(), False)
              and index + 1 < len(blocks_in_document)
              and classify(blocks_in_document[index + 1], roles)[0] == "list"):
            role, level, confidence = "heading", 2, 0.9
        elif role == "display_heading":
            next_block = blocks_in_document[index + 1] if index + 1 < len(blocks_in_document) else None
            break_flag = first(first(node, W, 'pPr'), W, 'pageBreakBefore')
            page_break = bool(break_flag is not None
                              and break_flag.getAttributeNS(W, 'val') not in ('0', 'false', 'off'))
            next_is_table = bool(next_block is not None
                                 and (next_block.namespaceURI, next_block.localName) == (W, "tbl"))
            if not chapter and page_break and not next_is_table:
                role, level, confidence = "heading", 1, 0.9
                chapter = True
            elif chapter and page_break:
                role, level, confidence = "heading", 2, 0.85
            elif next_is_table:
                role, level = "table_label", None
            else:
                role, level, confidence = "candidate_heading", None, 0.45
        initial, _, _ = classify(node, roles)
        evidence = []
        if node in front: evidence.append('protected_front')
        elif cover and index <= cover[0]: evidence.append('cover_boundary')
        elif index in structure: evidence.append('corroborated_series')
        elif paragraph_style(node) in roles: evidence.append('style_outline')
        elif first(first(node,W,'pPr'),W,'outlineLvl') is not None: evidence.append('direct_outline')
        elif role == 'candidate_heading': evidence.append('ambiguous_visual_or_numbered_label')
        elif initial == 'display_heading': evidence.append('visual_and_adjacent_table' if role=='table_label' else 'visual_plus_chapter_and_explicit_page_break')
        elif initial == 'heading' and confidence < 1: evidence.append('numbered_centered_bold')
        else: evidence.append('structural_or_lexical_rule:'+initial)
        if index in local_solution_steps and index not in front:
            evidence.append('local_solution_step')
        blocks.append({"id": index, "kind": role, "level": level, "confidence": confidence,
                       "evidence": evidence, "review_required": role == 'candidate_heading',
                       "preview": visible_text(node).strip()[:140]})
    dom = package.document
    inventory = {name: len(dom.getElementsByTagNameNS(ns, tag)) for name, ns, tag in [
        ("tables", W, "tbl"), ("formulas", M, "oMath"),
        ("charts", C, "chart"), ("drawings", W, "drawing"),
        ("fields", W, "instrText"), ("hyperlinks", W, "hyperlink"),
    ]}
    inventory["parts"] = len(package.parts)
    inventory["embeddings"] = sum("/embeddings/" in path for path in package.parts)
    return {"inventory": inventory, "blocks": blocks, "links": [],
            "counts": dict(Counter(block["kind"] for block in blocks)),
            "warnings": package.warnings}


def analyze(source, profile=None):
    result = analyze_package(Package(source))
    result["source_digest"] = hashlib.sha256(source).hexdigest()
    return result
