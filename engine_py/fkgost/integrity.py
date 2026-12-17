"""Compare the exported Word package independently of its formatter."""
from collections import Counter
import re

from .analyze import text
from .fields import field_instructions
from .opc import A, C, M, PKG, REL, W, Package, PackageError, children, first
from .word import XMLNS, value


def fingerprint(node, exclude=None):
    if node.nodeType == node.ELEMENT_NODE:
        if exclude and exclude(node):
            return None
        attrs = tuple(sorted((item.namespaceURI or "", item.localName, item.value)
                             for item in node.attributes.values() if item.namespaceURI != XMLNS))
        content = tuple(item for child in node.childNodes if (item := fingerprint(child, exclude)) is not None)
        return node.namespaceURI, node.localName, attrs, content
    if node.nodeType in {node.TEXT_NODE, node.CDATA_SECTION_NODE}:
        if node.data.strip() or node.parentNode.localName in {"t", "v", "f", "instrText"}:
            return node.data
    return None


CHART_PAINT = {"solidFill", "ln", "noFill", "gradFill", "blipFill", "pattFill", "grpFill"}


def chart_styling(node):
    parent = node.parentNode
    if ((node.namespaceURI, node.localName) == (C, "spPr")
            and parent.namespaceURI == C and parent.localName in {"plotArea", "chartSpace"}):
        return not any(attr.namespaceURI != XMLNS for attr in node.attributes.values()) and all(
            child.namespaceURI == A and child.localName in CHART_PAINT for child in children(node)
        )
    return (node.namespaceURI == A and node.localName in CHART_PAINT
            and parent.localName == "spPr" and parent.namespaceURI == C
            and parent.parentNode.localName in {"plotArea", "chartSpace"})


def table_semantics(dom):
    tables = []
    for table in dom.getElementsByTagNameNS(W, "tbl"):
        rows = []
        for row in children(table, W, "tr"):
            cells = []
            for cell in children(row, W, "tc"):
                props = first(cell, W, "tcPr")
                fields = tuple(fingerprint(item) for item in children(props, W)
                               if item.localName in {"gridSpan", "vMerge", "hMerge"}) if props else ()
                cells.append((text(cell), fields))
            rows.append(tuple(cells))
        tables.append(tuple(rows))
    return tables


def field_errors(dom):
    depth = []
    errors = []
    for node in dom.getElementsByTagNameNS(W, "fldChar"):
        kind = value(node, "fldCharType")
        if kind == "begin":
            depth.append(False)
        elif kind == "separate" and depth and not depth[-1]:
            depth[-1] = True
        elif kind == "end" and depth:
            depth.pop()
        else:
            errors.append("field_structure")
    if depth:
        errors.append("field_structure")
    starts = dom.getElementsByTagNameNS(W, "bookmarkStart")
    ends = dom.getElementsByTagNameNS(W, "bookmarkEnd")
    start_ids = Counter(value(node, "id") for node in starts)
    end_ids = Counter(value(node, "id") for node in ends)
    names = {value(node, "name").casefold() for node in starts}
    if start_ids != end_ids or any(count != 1 for count in start_ids.values()) or len(names) != len(starts):
        errors.append("bookmark_structure")
    for code in field_instructions(dom):
        target = re.match(r"^\s*REF\s+(fk_\w+)\b", code, re.I)
        if target and target.group(1).casefold() not in names:
            errors.append("missing_bookmark")
    return errors


def relationship_references(package, path, dom):
    known = package.rels.get(path, {})
    for node in dom.getElementsByTagName("*"):
        for item in node.attributes.values():
            if item.namespaceURI == REL[:-1] and item.localName in {"id", "embed", "link"}:
                if item.value not in known:
                    return False
    return True


def validate(before, after, plan=None):
    source = before if isinstance(before, Package) else Package(before)
    out = after if isinstance(after, Package) else Package(after)
    plan = plan or {}
    failures = set()
    allowed = {source.main, "[Content_Types].xml"}
    for kind, path, external in source.rels.get(source.main, {}).values():
        if not external and kind.removeprefix(REL) in {"styles", "numbering", "settings", "footer", "chart"}:
            allowed.add(path)
    for path in source.parts:
        if path not in out.parts:
            failures.add("removed_part")
        elif source.content_type(path) != out.content_type(path):
            failures.add("changed_content_type")
        elif (path not in allowed and not path.endswith(".rels")
              and source.parts[path] != out.parts[path]):
            failures.add("changed_protected_part")
    for container, links in source.rels.items():
        new = out.rels.get(container, {})
        if any(new.get(ident) != relation for ident, relation in links.items()):
            failures.add("changed_relationship")
    before_doc = source.document
    after_doc = out.document
    expected_tables = plan["expected_tables"] if "expected_tables" in plan else table_semantics(before_doc)
    if expected_tables != table_semantics(after_doc):
        failures.add("changed_table_data")
    for ns, tag in [(M, "oMath"), (W, "drawing"), (W, "object"), (W, "footnoteReference"),
                    (W, "endnoteReference"), (W, "commentReference"), (W, "hyperlink")]:
        old = before_doc.getElementsByTagNameNS(ns, tag)
        new = after_doc.getElementsByTagNameNS(ns, tag)
        if (ns, tag) == (W, "hyperlink"):
            from .toc import native_toc_block
            def old_toc_link(node):
                ancestor = node.parentNode
                while ancestor is not None and ancestor.nodeType == ancestor.ELEMENT_NODE:
                    if ancestor.localName == "sdt" and native_toc_block(ancestor):
                        return True
                    ancestor = ancestor.parentNode
                return False
            old_links = [node for node in old if not value(node, "anchor").startswith("fk_toc_")
                         and not (plan.get("rebuilt_toc") and old_toc_link(node))]
            new_links = [node for node in new if not value(node, "anchor").startswith("fk_toc_")]
        else:
            old_links, new_links = old, new
        if len(old_links) != len(new_links):
            failures.add("changed_object_count")
        if ns == M and list(map(fingerprint, old)) != list(map(fingerprint, new)):
            failures.add("changed_math")
        if (ns, tag) == (W, "hyperlink"):
            link_attrs = lambda element: (element.getAttributeNS(REL[:-1], "id"), value(element, "anchor"))
            if list(map(link_attrs, old_links)) != list(map(link_attrs, new_links)):
                failures.add("changed_hyperlink")
    for path in source.parts:
        if source.content_type(path).endswith(".chart+xml") and path in out.parts:
            if fingerprint(source.dom(path).documentElement, chart_styling) != fingerprint(out.dom(path).documentElement, chart_styling):
                failures.add("changed_chart_data")
    if "expected_text" in plan and text(after_doc) != plan["expected_text"]:
        failures.add("changed_export_text")
    if not relationship_references(out, out.main, after_doc):
        failures.add("missing_relationship")
    failures.update(field_errors(after_doc))
    for kind, path, external in out.rels.get(out.main, {}).values():
        if not external and kind == REL + "footer":
            failures.update(field_errors(out.dom(path)))
    return {"status": "FAIL" if failures else "PASS",
            "checks": [{"rule_id": failure, "status": "FAIL", "severity": "P0"}
                       for failure in sorted(failures)],
            "verified": ["OPC", "binary_parts", "relationships", "tables", "math", "charts", "fields"],
            "word_layout": "UNVERIFIED"}


def require_text(paragraphs, expected):
    for node in paragraphs:
        if node.parentNode is None or text(node) != expected[node]:
            raise PackageError("Проверка целостности обнаружила непредусмотренное изменение текста.")
