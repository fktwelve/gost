"""Classify body blocks without editing the source package."""
from collections import Counter
import hashlib
import re

from .opc import C, M, REL, W, WP, Package, children, first


def text(node):
    return "".join(child.data for run in node.getElementsByTagNameNS(W, "t")
                   for child in run.childNodes if child.nodeType == child.TEXT_NODE)


def paragraph_style(node):
    props = first(node, W, "pPr")
    style = first(props, W, "pStyle") if props is not None else None
    return style.getAttributeNS(W, "val") if style is not None else ""


CITY = re.compile(r"^\s*Москва\s*[,–-]?\s*(19\d{2}|20\d{2}|21\d{2})\s*(?:г\.?)?\s*$", re.I)


def find_cover(body):
    for index, node in enumerate(children(body)[:90]):
        if node.namespaceURI == W and node.localName == "p" and CITY.fullmatch(text(node)):
            return index, node
    return None


def protected_front(body):
    blocks = children(body)
    assignment = next((i for i,n in enumerate(blocks[:100]) if n.localName == 'p' and text(n).strip().casefold() == 'задание на практику'), None)
    if assignment is not None:
        intro = next((i for i,n in enumerate(blocks) if i > assignment and n.localName == 'p' and text(n).strip().casefold() == 'введение'), None)
        if intro is not None:
            return set(blocks[:intro])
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
        styles = package.dom(target).documentElement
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
    if normalized == "содержание":
        return "toc", None, 1
    if re.fullmatch(r"приложение(?:\s+[а-яa-z0-9]+)?", normalized):
        return "appendix", 1, 1
    if normalized in {"введение", "заключение", "вывод", "выводы", "список использованной литературы",
                      "список литературы", "библиографический список"}:
        return "unnumbered_heading", 1, 1
    if re.match(r"^(?:\d+\.\s+)?(таблица|рисунок)\s+(?:[ivxlcdm]+[-–.]|[а-яa-z]\.)?\d+\b", normalized):
        return "caption", None, 0.9
    props = first(node, W, "pPr")
    direct_level = first(props, W, "outlineLvl") if props else None
    explicit = re.match(r"^\s*(\d{1,3}(?:\.\d{1,3})*)\.?\s+(?=\S)",value)
    if explicit and (style in roles or direct_level is not None or re.fullmatch(r"Heading[1-9]",style,re.I)):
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


def analyze_package(package):
    roles = named_roles(package)
    body = first(package.document.documentElement, W, "body")
    blocks = []
    cover = find_cover(body)
    blocks_in_document = children(body)
    chapter = False
    front = protected_front(body)
    for index, node in enumerate(blocks_in_document):
        role, level, confidence = classify(node, roles)
        if node in front:
            role, level, confidence = "protected_front", None, 1
        elif cover and index <= cover[0] and (node.namespaceURI, node.localName) == (W, "p"):
            role, level, confidence = "title", None, 1
        elif role == "heading" and level == 1:
            chapter = True
        elif (role == "paragraph" and chapter and directly_bold_heading(node, text(node).strip(), False)
              and index + 1 < len(blocks_in_document)
              and classify(blocks_in_document[index + 1], roles)[0] == "list"):
            role, level, confidence = "heading", 2, 0.9
        elif role == "display_heading":
            next_block = blocks_in_document[index + 1] if index + 1 < len(blocks_in_document) else None
            if next_block is not None and (next_block.namespaceURI, next_block.localName) == (W, "tbl"):
                role, level = "table_label", None
            else:
                role, level = "heading", 2 if chapter else 1
                if level == 1:
                    chapter = True
        blocks.append({"id": index, "kind": role, "level": level, "confidence": confidence,
                       "preview": text(node).strip()[:140]})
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
