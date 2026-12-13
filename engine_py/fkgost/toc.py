"""Native Word TOC with a navigable initial cache and honest pagination."""
import re
from .analyze import named_roles, paragraph_style, text, protected_front
from .fields import field_runs, has_field, text_run, field_instructions
from .opc import W, M, REL, children, first
from .styles import assign
from .title import find_cover
from .word import element, ensure, related_xml, save, value, remove


def tab_run(parent):
    run = element(parent, "r")
    run.appendChild(element(run, "tab"))
    return run


def cached_entries(package, blocks, depth):
    doc = package.document
    roles = named_roles(package)
    existing = doc.getElementsByTagNameNS(W, "bookmarkStart")
    names = {value(item, "name").casefold() for item in existing}
    index = max([int(value(item, "id")) for item in existing if value(item, "id").isdigit()] + [-1]) + 1
    entries = []
    counters = {}
    for node in blocks:
        if (node.namespaceURI, node.localName) != (W, "p"):
            continue
        level = roles.get(paragraph_style(node))
        label = text(node).strip()
        if not level or level > depth or not label:
            continue
        props = first(node, W, "pPr")
        number = first(props, W, "numPr") if props is not None else None
        ident = value(first(number, W, "numId")) if number is not None else ""
        if ident and ident != "0":
            sequence = counters.setdefault(ident, [0] * depth)
            sequence[level - 1] += 1
            sequence[level:] = [0] * (depth - level)
            if all(sequence[:level]):
                label = ".".join(map(str, sequence[:level])) + ". " + label
        while f"fk_toc_{index}" in names:
            index += 1
        name = f"fk_toc_{index}"
        marker = element(node, "bookmarkStart", {"id": index, "name": name})
        anchor = next((child for child in children(node) if child.localName != "pPr"), None)
        node.insertBefore(marker, anchor)
        node.appendChild(element(node, "bookmarkEnd", {"id": index}))
        entries.append((level, label, name))
        index += 1
    return entries


def native_toc_block(block):
    """Only a standalone Word-generated TOC SDT, never arbitrary content controls."""
    if block.localName != "sdt" or not has_field(block, "TOC"):
        return False
    if any(not re.match(r"^\s*(TOC|PAGEREF)\b", code, re.I) for code in field_instructions(block)):
        return False
    if any(block.getElementsByTagNameNS(W, tag) for tag in ("drawing", "tbl", "object", "bookmarkStart", "bookmarkEnd", "footnoteReference", "commentRangeStart")) or block.getElementsByTagNameNS(M, "oMath"):
        return False
    if any(text(p).strip() and not p.getElementsByTagNameNS(W, "hyperlink") and text(p).strip().lower() != "содержание" for p in block.getElementsByTagNameNS(W, "p")):
        return False
    return all(value(link, "anchor").startswith(("_Toc", "fk_toc_")) and not link.getAttributeNS(REL[:-1], "id")
               for link in block.getElementsByTagNameNS(W, "hyperlink"))


def compact_blank(node):
    return (node.localName == "p" and not text(node).strip() and
            all(c.localName in {"pPr", "r"} for c in children(node)) and
            not any(node.getElementsByTagNameNS(W, tag) for tag in ("drawing", "br", "sectPr", "fldChar", "object", "bookmarkStart", "bookmarkEnd", "tab", "footnoteReference")) and
            not node.getElementsByTagNameNS(M, "oMath") and
            not any(c.localName not in {"rPr", "t", "lastRenderedPageBreak"} for r in children(node, W, "r") for c in children(r)) and
            (first(first(node, W, "pPr"), W, "pageBreakBefore") is None or value(first(first(node, W, "pPr"), W, "pageBreakBefore")) in {"0", "false", "off"}))


def format_toc_header(header, ids, cover):
    props = assign(header, ids["FKTOCHeader"], keep_list=False, preserve_breaks=False)
    ensure(props, "jc", {"val": "left"})
    ensure(props, "pageBreakBefore", {"val": int(bool(cover))})
    ensure(props, "outlineLvl", {"val": 9})
    ensure(props, "keepNext", {"val": 1})
    ensure(props, "keepLines", {"val": 1})
    ensure(props, "spacing", {"before": 0, "after": 0, "line": 360, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
    remove(props, "tabs", "rPr")
    for child in list(children(header)):
        if child.localName == "r":
            header.removeChild(child)
    for item in (tab_run(header), text_run(header, "Содержание"), tab_run(header), text_run(header, "стр.")):
        header.appendChild(item)


def add_toc(package, ids, depth):
    doc = package.document
    body = first(doc.documentElement, W, "body")
    blocks = children(body)
    cover = find_cover(body)
    front=protected_front(body)
    start = max(cover[0] + 1 if cover else 0,len(front))
    existing = [node for node in blocks[start:] if node.localName == "p"
                and text(node).strip().lower() == "содержание"]
    old = next((node for node in blocks if native_toc_block(node)), None)
    if has_field(doc, "TOC") and old is None:
        normalize_toc_runs(package, ids)
        request_update(package)
        return
    if existing and old is None:
        package.warnings.append("manual_toc_preserved")
        normalize_toc_runs(package, ids)
        request_update(package)
        return
    if old is not None:
        anchor = old
        # Preserve the existing header when safe; replace only the field cache.
        header = existing[0] if existing else None
        if header is not None and not all(c.localName in {"pPr", "r"} for c in children(header)):
            package.warnings.append("complex_toc_preserved")
            request_update(package)
            return
        entries = cached_entries(package, blocks[blocks.index(old)+1:], depth)
        if not entries:
            package.warnings.append("toc_no_headings")
            request_update(package)
            return
        if header is not None:
            format_toc_header(header, ids, cover or front)
            for node in blocks[start:blocks.index(header)]:
                if compact_blank(node):
                    body.removeChild(node)
    else:
        entries = cached_entries(package, blocks[start:], depth)
        anchor = blocks[start] if start < len(blocks) else None
        header = None
    if not entries:
        package.warnings.append("toc_no_headings")
        # Retain a field for later editing without dedicating a page to an empty list.
        field = element(body, "p")
        body.insertBefore(field, anchor)
        assign(field, ids["TOC1"], keep_list=False)
        for run in field_runs(field, f'TOC \\o "1-{depth}" \\h \\z \\u'):
            field.appendChild(run)
    else:
        if header is None:
            header = element(body, "p")
            body.insertBefore(header, anchor)
            format_toc_header(header, ids, cover or front)
        rows = []
        for level, label, name in entries:
            row = element(body, "p")
            body.insertBefore(row, anchor)
            props = assign(row, ids[f"TOC{level}"], keep_list=False)
            ensure(props, "ind", {"left": 0 if level == 1 else 709, "right": 0, "firstLine": 0})
            ensure(props, "pageBreakBefore", {"val": 0})
            ensure(props, "keepNext", {"val": 0})
            ensure(props, "keepLines", {"val": 1})
            ensure(props, "spacing", {"before": 0, "after": 0, "line": 360, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
            ensure(props, "outlineLvl", {"val": 9})
            link = element(row, "hyperlink", {"anchor": name, "history": 1})
            link.appendChild(text_run(link, label, ids["FKCrossRef"]))
            row.appendChild(link)
            row.appendChild(tab_run(row))
            for run in field_runs(row, f"PAGEREF {name}" + r" \h"):
                row.appendChild(run)
            rows.append(row)
        start_runs = field_runs(rows[0], f'TOC \\o "1-{depth}" \\h \\z \\u')
        first_link = first(rows[0], W, "hyperlink")
        for run in start_runs[:-1]:
            rows[0].insertBefore(run, first_link)
        rows[-1].appendChild(start_runs[-1])
        if old is not None:
            following = old.nextSibling
            body.removeChild(old)
            while following is not None and following.nodeType == following.ELEMENT_NODE and compact_blank(following):
                empty, following = following, following.nextSibling
                body.removeChild(empty)
            anchor = following
        if anchor is not None and (anchor.namespaceURI, anchor.localName) == (W, "p"):
            # An empty section terminator is not the next chapter. Its
            # own section transition already establishes page flow.
            if text(anchor).strip() or first(first(anchor,W,'pPr'),W,'sectPr') is None:
                ensure(ensure(anchor, "pPr"), "pageBreakBefore", {"val": 1})
        elif anchor is not None and anchor.localName != "sectPr":
            start_page = element(body, "p")
            body.insertBefore(start_page, anchor)
            ensure(ensure(start_page, "pPr"), "pageBreakBefore", {"val": 1})
    normalize_toc_runs(package, ids)
    save(package, package.main, doc)
    request_update(package)
    return old is not None and bool(entries)


def request_update(package):
    settings_path, settings = related_xml(package, "settings", "settings", "settings")
    ensure(settings.documentElement, "updateFields", {"val": 0})
    for document in (package.document, *(dom for path, dom in package.xml.items()
                                        if package.content_type(path).endswith(".footer+xml")
                                        or path.startswith("word/footer"))):
        for field in document.getElementsByTagNameNS(W, "fldChar"):
            if field.hasAttributeNS(W, "dirty"):
                field.removeAttributeNS(W, "dirty")
        for field in document.getElementsByTagNameNS(W, "fldSimple"):
            if field.hasAttributeNS(W, "dirty"):
                field.removeAttributeNS(W, "dirty")
    save(package, package.main, package.document)
    for path, dom in list(package.xml.items()):
        if path.startswith("word/footer"):
            save(package, path, dom)
    save(package, settings_path, settings)


def compact_layout_gaps(package):
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    cover = find_cover(body)
    front = protected_front(body)
    # When a protected practice form ends with empty vertical filler, a forced
    # page break on the next heading must not leave a separate blank page.
    if front:
        boundary = next((i for i,n in enumerate(blocks) if n not in front), len(blocks))
        if boundary < len(blocks):
            marker = first(first(blocks[boundary], W, "pPr"), W, "pageBreakBefore")
            if marker is not None and value(marker) not in {"0", "false", "off"}:
                i = boundary - 1
                while i >= 0 and compact_blank(blocks[i]):
                    body.removeChild(blocks[i]); i -= 1
                blocks = children(body)
                front = protected_front(body)
                cover = find_cover(body)
    start = max(cover[0] + 1 if cover else 0, len(front))
    i = start
    while i < len(blocks):
        if not compact_blank(blocks[i]):
            i += 1
            continue
        j = i + 1
        while j < len(blocks) and compact_blank(blocks[j]):
            j += 1
        prior = blocks[i-1] if i else None
        following = blocks[j] if j < len(blocks) else None
        prior_props = first(prior, W, "pPr")
        next_props = first(following, W, "pPr")
        prior_heading = value(first(prior_props, W, "outlineLvl")) in {str(k) for k in range(9)}
        next_break = first(next_props, W, "pageBreakBefore")
        new_page = next_break is not None and value(next_break) not in {"0", "false", "off"}
        next_caption = following is not None and re.match(r"^\s*Рисунок\s+", text(following), re.I)
        picture = prior is not None and prior.getElementsByTagNameNS(W, "drawing")
        table_caption = prior is not None and re.match(r"^\s*Таблица\s+", text(prior), re.I)
        remove_all = (prior_heading or new_page or (picture and next_caption) or
                      (table_caption and following is not None and following.localName == "tbl"))
        for node in blocks[i if remove_all else i+1:j]:
            body.removeChild(node)
        i = j
    save(package, package.main, package.document)


def normalize_toc_runs(package, ids, width=None):
    """Upright text and a shared absolute right tab on all TOC levels."""
    styles = {ids[f"TOC{level}"] for level in range(1, 4)}
    for p in package.document.getElementsByTagNameNS(W, "p"):
        if paragraph_style(p) not in styles:
            continue
        if width is not None:
            # OOXML tab positions are relative to the page text margin, not
            # to the paragraph's left indent. Never subtract the level indent.
            pp = ensure(p, "pPr")
            remove(pp, "tabs")
            ensure(pp, "tabs").appendChild(element(pp, "tab", {"val": "right", "pos": width, "leader": "dot"}))
            ensure(pp, "ind", {"right": 0, "firstLine": 0})
        for props in [ensure(ensure(p, "pPr"), "rPr")] + [ensure(r, "rPr") for r in p.getElementsByTagNameNS(W, "r")]:
            ensure(props, "i", {"val": 0})
            ensure(props, "iCs", {"val": 0})
            ensure(props, "b", {"val": 0})
            ensure(props, "bCs", {"val": 0})
            ensure(props, "u", {"val": "none"})
