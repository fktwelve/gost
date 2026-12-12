"""Real Word contents field and update settings."""
from .analyze import text
from .fields import append_field, has_field, text_run
from .opc import W, children, first
from .styles import assign
from .title import find_cover
from .word import element, ensure, related_xml, save


def tab_run(parent):
    run = element(parent, "r")
    run.appendChild(element(run, "tab"))
    return run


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

    anchor = blocks[start] if start < len(blocks) else None
    header = element(body, "p")
    body.insertBefore(header, anchor)
    props = assign(header, ids["FKTOCHeader"], keep_list=False)
    if cover:
        ensure(props, "pageBreakBefore", {"val": 1})
    for item in (tab_run(header), text_run(header, "Содержание"), tab_run(header), text_run(header, "стр.")):
        header.appendChild(item)
    toc = element(body, "p")
    body.insertBefore(toc, anchor)
    assign(toc, ids["TOC1"], keep_list=False)
    append_field(toc, f'TOC \\o "1-{depth}" \\h \\z \\u', dirty=True)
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
    ensure(settings.documentElement, "updateFields", {"val": 1})
    save(package, path, settings)
