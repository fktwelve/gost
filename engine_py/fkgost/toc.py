"""Native Word TOC with a navigable initial cache and honest pagination."""
from .analyze import named_roles, paragraph_style, text
from .fields import field_runs, has_field, text_run
from .opc import W, children, first
from .styles import assign
from .title import find_cover
from .word import element, ensure, related_xml, save, value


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


def add_toc(package, ids, depth):
    doc = package.document
    body = first(doc.documentElement, W, "body")
    if has_field(doc, "TOC"):
        request_update(package)
        return
    blocks = children(body)
    cover = find_cover(body)
    start = cover[0] + 1 if cover else 0
    existing = [node for node in blocks[start:] if node.localName == "p"
                and text(node).strip().lower() == "содержание"]
    if existing:
        package.warnings.append("manual_toc_preserved")
        request_update(package)
        return

    entries = cached_entries(package, blocks[start:], depth)
    anchor = blocks[start] if start < len(blocks) else None
    if not entries:
        package.warnings.append("toc_no_headings")
        # Retain a field for later editing without dedicating a page to an empty list.
        field = element(body, "p")
        body.insertBefore(field, anchor)
        assign(field, ids["TOC1"], keep_list=False)
        for run in field_runs(field, f'TOC \\o "1-{depth}" \\h \\z \\u'):
            field.appendChild(run)
    else:
        header = element(body, "p")
        body.insertBefore(header, anchor)
        props = assign(header, ids["FKTOCHeader"], keep_list=False)
        if cover:
            ensure(props, "pageBreakBefore", {"val": 1})
        for item in (tab_run(header), text_run(header, "Содержание"), tab_run(header), text_run(header, "стр.")):
            header.appendChild(item)
        rows = []
        for level, label, name in entries:
            row = element(body, "p")
            body.insertBefore(row, anchor)
            props = assign(row, ids[f"TOC{level}"], keep_list=False)
            ensure(props, "ind", {"left": 0 if level == 1 else 709, "right": 0, "firstLine": 0})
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
        if anchor is not None and (anchor.namespaceURI, anchor.localName) == (W, "p"):
            ensure(ensure(anchor, "pPr"), "pageBreakBefore", {"val": 1})
        elif anchor is not None and anchor.localName != "sectPr":
            start_page = element(body, "p")
            body.insertBefore(start_page, anchor)
            ensure(ensure(start_page, "pPr"), "pageBreakBefore", {"val": 1})
    save(package, package.main, doc)
    request_update(package)


def request_update(package):
    path, settings = related_xml(package, "settings", "settings", "settings")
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
    save(package, path, settings)
