"""Fill cached TOC page numbers with pagination from local Microsoft Word."""
from pathlib import Path
import re
import math
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4

from engine_py.fkgost.analyze import find_cover, paragraph_style, text
from engine_py.fkgost.fields import field_instructions, has_field, instruction_groups, text_run
from engine_py.fkgost.autonomous import native_numeric_page_targets
from engine_py.fkgost.integrity import fingerprint, table_semantics, validate
from engine_py.fkgost.opc import Package, A, M, REL, W, WP, children, first
from engine_py.fkgost.objects import PIC, extent_size, set_size, text_height_budget
from engine_py.fkgost.word import element, ensure, save, value


def native_toc_context(node, anchor):
    """Require a real TOC row and matching internal link, not a body REF."""
    while node is not None and node.nodeType == node.ELEMENT_NODE:
        if node.namespaceURI == W and node.localName == 'hyperlink':
            if value(node, 'anchor') != anchor or node.getAttributeNS(REL[:-1], 'id'):
                return False
        if node.namespaceURI == W and node.localName == 'p':
            return bool(re.fullmatch(r'(?:FK_)*TOC[1-9]', paragraph_style(node), re.I))
        node = node.parentNode
    return False


def generated_fields(document):
    native_toc = has_field(document, 'TOC')
    for code, fragments in instruction_groups(document):
        instruction = fragments[-1]
        if any(n.parentNode.parentNode is not instruction.parentNode.parentNode for n in fragments):
            continue
        match = re.fullmatch(r"\s*PAGEREF\s+(fk_toc_\d+|_Toc[0-9A-Za-z_]+)(?:\s+\\h)?\s*", code, re.I)
        if match:
            if match[1].lower().startswith('_toc') and not (native_toc and native_toc_context(instruction, match[1])):
                continue
            run = instruction.parentNode
            yield run.parentNode, run, match[1]


def native_simple_page_targets(package):
    if not has_field(package.document, 'TOC'):
        return
    for field in package.document.getElementsByTagNameNS(W, 'fldSimple'):
        match = re.fullmatch(r"\s*PAGEREF\s+(_Toc[0-9A-Za-z_]+)(?:\s+\\h)?\s*", value(field, 'instr'), re.I)
        if not match or not native_toc_context(field, match[1]):
            continue
        runs = children(field, W, 'r')
        if len(runs) != 1 or len(children(field)) != 1 or any(n.localName not in {'rPr', 't'} for n in children(runs[0], W)):
            continue
        targets = children(runs[0], W, 't')
        if len(targets) == 1 and re.fullmatch(r'[1-9][0-9]*', text(field)):
            yield match[1], targets[0]


def cached_page_number(instruction_run):
    """Read only the PAGEREF field result, never digits from the heading."""
    separated=False;depth=0;parts=[];n=instruction_run.nextSibling
    while n is not None:
        if n.nodeType==n.ELEMENT_NODE:
            kind=value(first(n,W,'fldChar'),'fldCharType')
            if kind=='begin':depth+=1
            elif kind=='end':
                if depth==0:
                    result=''.join(parts).strip()
                    return result if separated and result.isdecimal() else None
                depth-=1
            elif kind=='separate' and depth==0:separated=True
            elif separated and depth==0:parts.extend(''.join(c.data for c in t.childNodes if c.nodeType==c.TEXT_NODE) for t in children(n,W,'t'))
        n=n.nextSibling
    return None


def empty_layout_paragraph(node):
    return node is not None and node.localName == "p" and all(
        child.localName in {"pPr", "r"} for child in children(node)
    ) and not text(node).strip() and not any(
        node.getElementsByTagNameNS(W, tag)
        for tag in ("sectPr", "br", "drawing", "object", "fldChar", "footnoteReference", "endnoteReference")
    )


def tidy_cover_and_contents(package, body):
    # City/year are body content. Never transfer them into a footer.
    for block in children(body, W, "sdt"):
        if not any(code.strip().startswith("TOC ") for code in field_instructions(block)):
            continue
        after = block.nextSibling
        while empty_layout_paragraph(after):
            node, after = after, after.nextSibling
            body.removeChild(node)
        if after is not None and after.localName == "p":
            ensure(ensure(after, "pPr"), "pageBreakBefore", {"val": 1})


def arrange_equations(body):
    """Use separate cells so a number never wraps below its equation."""
    for paragraph in children(body, W, "p"):
        expressions = children(paragraph, M, "oMath")
        if not expressions:
            continue
        nodes = children(paragraph)
        tail = nodes[nodes.index(expressions[-1]) + 1:]
        if not any(code.strip().startswith("SEQ FKEquation") for code in field_instructions(paragraph)):
            continue
        if not text(paragraph).strip().startswith("("):
            continue
        table = element(body, "tbl")
        props = ensure(table, "tblPr")
        ensure(props, "tblW", {"type": "pct", "w": 5000})
        ensure(props, "tblLayout", {"type": "fixed"})
        ensure(props, "tblCaption", {"val": "Формула fkgost"})
        borders = ensure(props, "tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            ensure(borders, edge, {"val": "nil"})
        margins = ensure(props, "tblCellMar")
        for edge in ("top", "left", "bottom", "right"):
            ensure(margins, edge, {"w": 0, "type": "dxa"})
        section = first(body, W, "sectPr")
        size = first(section, W, "pgSz") if section is not None else None
        margin = first(section, W, "pgMar") if section is not None else None
        width = int(value(size, "w") or 11906) - int(value(margin, "left") or 1417) - int(value(margin, "right") or 850)
        side = 1050 if len(text(paragraph)) < 12 else 1550
        widths = (side, width - 2 * side, side)
        grid = element(table, "tblGrid")
        table.appendChild(grid)
        for column in widths:
            grid.appendChild(element(grid, "gridCol", {"w": column}))
        row = element(table, "tr")
        table.appendChild(row)
        ensure(ensure(row, "trPr"), "cantSplit", {"val": "on"})
        cells = []
        for column in widths:
            cell = element(row, "tc")
            row.appendChild(cell)
            cell_props = ensure(cell, "tcPr")
            ensure(cell_props, "tcW", {"type": "dxa", "w": column})
            ensure(cell_props, "vAlign", {"val": "top"})
            cells.append(cell)
        for run in children(paragraph, W, "r"):
            if first(run, W, "tab") is not None:
                paragraph.removeChild(run)
        body.insertBefore(table, paragraph)
        cells[0].appendChild(element(cells[0], "p"))
        cells[1].appendChild(paragraph)
        para_props = ensure(paragraph, "pPr")
        ensure(para_props, "jc", {"val": "center"})
        label = element(cells[2], "p")
        cells[2].appendChild(label)
        label_props = ensure(label, "pPr")
        style = first(para_props, W, "pStyle")
        if style is not None:
            ensure(label_props, "pStyle", {"val": value(style)})
        ensure(label_props, "jc", {"val": "right"})
        for node in tail:
            if node.parentNode is paragraph:
                label.appendChild(node)


def mark_rows(body, document):
    ids = [int(value(mark, "id")) for mark in document.getElementsByTagNameNS(W, "bookmarkStart")
           if value(mark, "id").isdigit()]
    identifier = max(ids, default=-1) + 1
    tables = []
    markers = []
    for table in children(body, W, "tbl"):
        rows = children(table, W, "tr")
        props = first(table, W, "tblPr")
        style = value(first(props, W, "tblStyle")) if props is not None else ""
        if len(rows) < 2 or not re.fullmatch(r"(?:FK_)*FKTable", style):
            tables.append((table, rows, {}))
            continue
        names = {}
        previous = table.previousSibling
        while previous is not None and (previous.nodeType != previous.ELEMENT_NODE or empty_layout_paragraph(previous)):
            previous = previous.previousSibling
        caption = previous if previous is not None and previous.localName == "p" and re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+", text(previous), re.I) else None
        paragraphs = [(-1, caption)] if caption is not None else []
        for index, row in enumerate(rows):
            cell = first(row, W, "tc")
            paragraph = first(cell, W, "p") if cell is not None else None
            if paragraph is not None:
                paragraphs.append((index, paragraph))
        for index, paragraph in paragraphs:
            name = f"fk_row_{identifier}"
            start = element(paragraph, "bookmarkStart", {"id": identifier, "name": name})
            end = element(paragraph, "bookmarkEnd", {"id": identifier})
            anchor = next((child for child in children(paragraph) if child.localName != "pPr"), None)
            paragraph.insertBefore(start, anchor)
            paragraph.insertBefore(end, anchor)
            markers.extend((start, end))
            names[index] = name
            identifier += 1
        tables.append((table, rows, names))
    return tables, markers


def continue_tables(body, tables, pages):
    changed = False
    for table, rows, names in tables:
        props = first(table, W, "tblPr")
        if props is not None and value(first(props, W, "tblCaption")) == "Формула fkgost":
            continue
        previous = table.previousSibling
        while previous is not None and (previous.nodeType != previous.ELEMENT_NODE or
                                        (previous.localName == "p" and not text(previous).strip())):
            previous = previous.previousSibling
        caption = re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+((?:[А-ЯЁA-Z]\.)?\d+)", text(previous) if previous is not None else "", re.I)
        if caption is None:
            continue
        label = caption[1]
        if names.get(-1) in pages and names.get(0) in pages and pages[names[-1]] != pages[names[0]]:
            pp = ensure(previous, "pPr")
            if value(first(pp, W, "pageBreakBefore")) == "1":
                raise LayoutError("Название таблицы " + label + " отделилось от первой строки.")
            ensure(pp, "pageBreakBefore", {"val": 1})
            ensure(pp, "keepNext", {"val": 1})
            changed = True
            continue
        header_rows = []
        for row in rows:
            marker = first(first(row, W, "trPr"), W, "tblHeader")
            if marker is None or value(marker) in {"0", "false", "off"}:
                break
            header_rows.append(row)
        if any(row.getElementsByTagNameNS(W, tag) for row in header_rows
               for tag in ("bookmarkStart", "bookmarkEnd", "fldChar", "fldSimple", "drawing", "object", "hyperlink", "commentRangeStart", "commentReference", "footnoteReference", "endnoteReference")) or any(row.getElementsByTagNameNS(M, "oMath") for row in header_rows):
            header_rows = []  # never clone fields, links or other unique objects
        if any(row.getElementsByTagNameNS(W, "vMerge") for row in header_rows):
            header_rows = []
        if len(header_rows) == len(rows):
            continue
        original_rows = [(row, fingerprint(row)) for row in rows]
        fragments = [table]
        repeated = set()
        split_at = []
        for index in range(1, len(rows)):
            current, prior = pages.get(names.get(index)), pages.get(names.get(index - 1))
            if not current or not prior or current == prior:
                continue
            # Move the split before an entire vertical merge group.
            boundary = index
            while boundary > 0 and any(value(merge) != "restart" for merge in rows[boundary].getElementsByTagNameNS(W, "vMerge")):
                boundary -= 1
            if boundary <= len(header_rows):
                # Avoid a page containing only the title/header.
                pp = ensure(previous, "pPr")
                if value(first(pp, W, "pageBreakBefore")) != "1":
                    ensure(pp, "pageBreakBefore", {"val": 1})
                    changed = True
                    split_at = []
                    break
                if boundary == 0 or boundary <= len(header_rows):
                    raise LayoutError("Таблица " + label + " не помещается с шапкой или вертикально объединёнными строками.")
            if boundary not in split_at:
                split_at.append(boundary)
        # Prefer an intact short table to a fragment containing just a data row.
        if split_at and -1 in names and len(rows) <= 12 and (split_at[0] <= max(1, len(header_rows)+1) or len(rows)-split_at[-1] == 1):
            pp = ensure(previous, "pPr")
            if value(first(pp, W, "pageBreakBefore")) != "1":
                ensure(pp, "pageBreakBefore", {"val": 1})
                changed = True
                continue
        anchor = table.nextSibling
        for start, end in zip(split_at, split_at[1:] + [len(rows)]):
            caption = element(body, "p")
            props = ensure(caption, "pPr")
            ensure(props, "pageBreakBefore", {"val": 1})
            ensure(props, "keepNext", {"val": 1})
            ensure(props, "jc", {"val": "left"})
            ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto"})
            ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
            ensure(props, "pStyle", {"val": "FKTableCaption"})
            designation = text_run(caption, f"Продолжение таблицы {label}")
            ensure(ensure(designation, "rPr"), "b", {"val": 1})
            caption.appendChild(designation)
            body.insertBefore(caption, anchor)
            fragment = table.cloneNode(False)
            for name in ("tblPr", "tblGrid"):
                part = first(table, W, name)
                if part is not None:
                    fragment.appendChild(part.cloneNode(True))
            for header in header_rows:
                clone = header.cloneNode(True)
                for node in [clone, *clone.getElementsByTagName("*")]:
                    for key in list(node.attributes.values()):
                        if key.localName in {"paraId", "textId"}:
                            node.removeAttributeNode(key)
                repeated.add(clone)
                fragment.appendChild(clone)
            for row in rows[start:end]:
                fragment.appendChild(row)
            body.insertBefore(fragment, anchor)
            fragments.append(fragment)
            changed = True
        retained = [(row, fingerprint(row)) for fragment in fragments for row in children(fragment, W, "tr") if row not in repeated]
        if retained != original_rows:
            raise ValueError("Table data changed while adding continuation captions")
        if len(fragments) > 1:
            for frag in fragments:
                rr = children(frag,W,"tr")
                for row, edge in ((rr[0],"top"),(rr[-1],"bottom")):
                    for cell in children(row,W,"tc"):
                        if text(cell).strip():
                            ensure(ensure(ensure(cell,"tcPr"),"tcBorders"),edge,{"val":"single","sz":4,"color":"000000"})
    return changed


def measure(package):
    script = Path(__file__).with_name("word-pages.applescript")
    with TemporaryDirectory(prefix="fkgost-word-") as directory:
        path = Path(directory) / f"fkgost-pagination-{uuid4().hex}.docx"
        save(package, package.main, package.document)
        path.write_bytes(package.write())
        print("fkgost: проверка страниц в Microsoft Word…", file=sys.stderr, flush=True)
        result = subprocess.run(
            ["/usr/bin/osascript", str(script), str(path), path.name],
            capture_output=True, text=True, check=True, timeout=40,
        )
    return dict(re.findall(r"^((?:fk_(?:toc|row|layout)_\d+|_Toc[0-9A-Za-z_]+))\t([1-9]\d*)$", result.stdout, re.M))



class LayoutError(ValueError):
    """An actionable page-layout failure, safe to show in the UI."""


def mark_layout(body, document):
    """Measure the actual page of short TOCs and image/heading/caption groups."""
    used_ids = [int(value(mark, "id")) for mark in document.getElementsByTagNameNS(W, "bookmarkStart")
                if value(mark, "id").isdigit()]
    used_names = {value(mark, "name").casefold() for mark in document.getElementsByTagNameNS(W, "bookmarkStart")}
    identifier = max(used_ids, default=-1) + 1
    markers = []
    names = {}
    def mark(paragraph):
        nonlocal identifier
        if paragraph in names:
            return names[paragraph]
        while f"fk_layout_{identifier}" in used_names:
            identifier += 1
        name = f"fk_layout_{identifier}"
        start = element(paragraph, "bookmarkStart", {"id": identifier, "name": name})
        end = element(paragraph, "bookmarkEnd", {"id": identifier})
        anchor = next((child for child in children(paragraph) if child.localName != "pPr"), None)
        paragraph.insertBefore(start, anchor)
        paragraph.appendChild(end)
        markers.extend((start, end))
        names[paragraph] = name
        identifier += 1
        return name

    groups = []
    blocks = children(body)
    for i, block in enumerate(blocks):
        if block.localName != "p":
            continue
        if text(block).strip().replace("\t", "").lower() in {"содержаниестр.", "содержание"}:
            rows = []
            for row in blocks[i+1:]:
                if row.localName != "p" or not any(value(link, "anchor").startswith("fk_toc_") for link in row.getElementsByTagNameNS(W, "hyperlink")):
                    break
                rows.append(row)
            if rows:
                group = [mark(block), mark(rows[0])]
                # Short TOCs that should fit on a single page must actually do so.
                # Approximate TNR 14, 1.5 spacing and right-tab page numbers.
                # Short contents should not be split by inherited page breaks.
                estimated_lines = sum(max(1, math.ceil((len(text(row)) + 6) / 68)) for row in rows)
                budget = 800 + estimated_lines * 500
                if budget <= 14500:
                    group.append(mark(rows[-1]))
                groups.append(("toc", tuple(group), None))
        inlines = block.getElementsByTagNameNS(WP, "inline")
        if text(block).strip() or len(inlines) != 1 or len(inlines[0].getElementsByTagNameNS(PIC, "pic")) != 1:
            continue
        prior = next((p for p in reversed(blocks[:i]) if not empty_layout_paragraph(p)), None)
        following = next((p for p in blocks[i+1:] if not empty_layout_paragraph(p)), None)
        heading = prior is not None and prior.localName == "p" and value(first(first(prior, W, "pPr"), W, "outlineLvl")) in {str(n) for n in range(9)}
        caption = following is not None and following.localName == "p" and re.match(r"^\s*Рисунок\s+", text(following), re.I)
        if heading or caption:
            group = ([mark(prior)] if heading else []) + [mark(block)] + ([mark(following)] if caption else [])
            groups.append(("picture", tuple(group), inlines[0]))
    return groups, markers


def shrink_inline_picture(inline):
    extent = first(inline, WP, "extent")
    size = extent_size(extent)
    pic = inline.getElementsByTagNameNS(PIC, "pic")[0]
    transform = first(first(pic, PIC, "spPr"), A, "xfrm")
    bounds = first(transform, A, "ext")
    if not size or not extent_size(bounds) or transform.hasAttribute("rot"):
        raise LayoutError("Не удалось безопасно уменьшить изображение. Проверьте его расположение в Word.")
    # Never crop or resample original raster data; only scale display geometry.
    for node in (extent, bounds):
        w, h = extent_size(node)
        set_size(node, max(1, w * 88 // 100), max(1, h * 88 // 100))


def verify_layout(package, groups, pages, measure_pages=None):
    measure_pages = measure_pages or measure
    for attempt in range(4):
        retry = []
        for kind, names, inline in groups:
            if any(name not in pages for name in names):
                raise LayoutError("Word не вернул все контрольные номера страниц. Проверьте разрешение на управление Word.")
            if len({pages[name] for name in names}) == 1:
                continue
            if kind == "toc":
                raise LayoutError("Содержание разорвано между страницами. Проверьте глубину содержания и размер страницы.")
            retry.append(inline)
        if not retry:
            return pages
        if attempt == 3:
            break
        for inline in retry:
            shrink_inline_picture(inline)
        pages = measure_pages(package)
    raise LayoutError("Word не смог разместить заголовок, изображение и подпись вместе. Экспорт остановлен.")

def write_page_fields(fields, pages):
    if any(name not in pages for _, _, name in fields):
        raise LayoutError("Word не вернул все номера страниц содержания.")
    for parent, code, name in fields:
        run = code.nextSibling
        result_text = []
        separated = False
        while run is not None:
            if run.nodeType == run.ELEMENT_NODE:
                kind = value(first(run, W, "fldChar"), "fldCharType")
                if kind == "end":
                    if result_text:
                        for index, node in enumerate(result_text):
                            while node.firstChild:
                                node.removeChild(node.firstChild)
                            if index == 0:
                                node.appendChild(node.ownerDocument.createTextNode(pages[name]))
                    else:
                        parent.insertBefore(text_run(parent, pages[name]), run)
                    break
                if separated:
                    result_text.extend(children(run, W, "t"))
                separated |= kind == "separate"
            run = run.nextSibling
        else:
            raise ValueError("Unclosed PAGEREF field")


def fill_pages(source, measure_pages=None, optimize=True):
    measure_pages = measure_pages or measure
    package = Package(source)
    body = first(package.document.documentElement, W, "body")
    tidy_cover_and_contents(package, body)
    # The formatter already positions display equations with native tabs.
    # Wrapping OMML in an invented table here changes the source table
    # inventory and separates its label from the equation. Keep the native
    # paragraph, and treat long/wrapping formulas as a visual-review issue.
    fields = list(generated_fields(package.document))
    native_targets = list(native_numeric_page_targets(package)) + list(native_simple_page_targets(package))
    required_names = [name for _, _, name in fields] + [name for name, _ in native_targets]
    groups, layout_markers = mark_layout(body, package.document)
    # Word startup/open + bookmark queries dominate latency. Update cached
    # page numbers in the same pass that plans table changes; a subsequent
    # measurement verifies both the table layout and TOC, not two extra passes.
    if optimize and measure_pages is not measure:
        from .optimizer import optimize_figures
        optimize_figures(package, body, measure_pages)
    previous_field_pages = None
    for attempt in range(7):
        tables, markers = mark_rows(body, package.document)
        pages = measure_pages(package) if markers or required_names or groups else {}
        for marker in markers:
            marker.parentNode.removeChild(marker)
        if any(name not in pages for _, _, names in tables for name in names.values()):
            raise LayoutError("Word не вернул номера страниц строк таблиц.")
        changed = bool(markers and continue_tables(body, tables, pages))
        # If layout changed, the next pass will measure the new geometry.
        checked = pages if changed else verify_layout(package, groups, pages, measure_pages)
        if any(name not in checked for name in required_names):
            raise LayoutError("Word не вернул все номера страниц содержания.")
        field_pages = tuple(checked[name] for name in required_names)
        if not changed and checked is pages and (not required_names or field_pages == previous_field_pages):
            break
        write_page_fields(fields, checked)
        for name,target in native_targets:
            while target.firstChild:target.removeChild(target.firstChild)
            target.appendChild(package.document.createTextNode(str(checked[name])))
        previous_field_pages = field_pages
    else:
        raise LayoutError("Переносы таблиц и номера страниц не стабилизировались. Проверьте объединённые строки.")
    for marker in layout_markers:
        marker.parentNode.removeChild(marker)
    save(package, package.main, package.document)
    output = package.write()
    audit = validate(source, output, {"expected_tables": table_semantics(package.document),
                                      "expected_text": text(package.document)})
    if audit["status"] != "PASS":
        raise ValueError("Post-pagination integrity audit failed: " + str(audit["checks"]))
    # The structural audit above checks serialization against the in-memory
    # document. Independently compare with the real input to catch mutations
    # before serialization, including scientific indices and table cells.
    from engine_py.fkgost.acceptance import compare
    independent = compare(source, output)
    if independent["status"] == "FAIL":
        codes = sorted({item["code"] for item in independent["issues"] if item["severity"]=="error"})
        raise ValueError("Post-pagination changed protected content: " + ", ".join(codes))
    return output


if __name__ == "__main__":
    sys.stdout.buffer.write(fill_pages(sys.stdin.buffer.read(21 * 1024 * 1024 + 1)))
