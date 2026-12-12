"""Format engineering objects while retaining source data and editability."""
import re

from .analyze import text
from .opc import A, C, REL, W, WP, children, first
from .styles import assign
from .word import attr, element, ensure, remove, save, value

PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
NUMBER = re.compile(r"^[−+–-]?\s*(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:\s*[%°]|\s*[eе][−+–-]?\d+)?$")


def positive(raw):
    return int(raw) if raw.isascii() and raw.isdecimal() and len(raw) < 12 and int(raw) > 0 else None


def section_width(section, default):
    if section is None:
        return default
    size = first(section, W, "pgSz")
    if value(size, "orient") == "landscape":
        margins = first(section, W, "pgMar")
        width = positive(value(size, "w"))
        if width:
            return max(1, width - sum(positive(value(margins, side)) or 0
                                      for side in ("left", "right", "gutter")))
    return default


def block_widths(body, default):
    active = default
    blocks = children(body)
    widths = {}
    for block in reversed(blocks):
        section = block if block.localName == "sectPr" else None
        if block.namespaceURI == W and block.localName == "p":
            props = first(block, W, "pPr")
            if props is not None:
                section = first(props, W, "sectPr")
        if section is not None:
            active = section_width(section, default)
        widths[block] = active
    return widths


def scaled_widths(widths, total):
    denominator = sum(widths)
    boundaries = [0]
    for width in widths:
        boundaries.append(boundaries[-1] + width)
    edges = [(boundary * total + denominator // 2) // denominator for boundary in boundaries]
    return [right - left for left, right in zip(edges, edges[1:])]


def cell_shift(row_props, key):
    raw = value(first(row_props, W, key)) if row_props is not None else ""
    return positive(raw) or 0


def table_cells(table, column_count):
    for row in children(table, W, "tr"):
        properties = first(row, W, "trPr")
        start = cell_shift(properties, "gridBefore")
        for cell in children(row, W, "tc"):
            props = first(cell, W, "tcPr")
            span = first(props, W, "gridSpan") if props is not None else None
            end = start + (positive(value(span)) or 1)
            if end > column_count:
                raise ValueError("table_grid")
            yield row, cell, start, end
            start = end
        if start + cell_shift(properties, "gridAfter") != column_count:
            raise ValueError("table_grid")


def format_table(table, width, ids, warnings=None):
    grid = first(table, W, "tblGrid")
    columns = children(grid, W, "gridCol") if grid else []
    widths = [positive(value(column, "w")) for column in columns]
    if not widths or any(item is None for item in widths):
        return False
    if len(children(table, W, "tr")) != len(table.getElementsByTagNameNS(W, "tr")):
        return False
    if first(table, W, "tblPr") is not None and first(first(table, W, "tblPr"), W, "tblpPr") is not None:
        return False
    try:
        cells = list(table_cells(table, len(widths)))
    except ValueError:
        return False
    sizes = scaled_widths(widths, width)
    if min(sizes) < 60 or not cells:
        return False

    props = ensure(table, "tblPr")
    ensure(props, "tblStyle", {"val": ids["FKTable"]})
    ensure(props, "tblW", {"type": "dxa", "w": width})
    ensure(props, "jc", {"val": "center"})
    ensure(props, "tblInd", {"type": "dxa", "w": 0})
    ensure(props, "tblLayout", {"type": "fixed"})
    borders = ensure(props, "tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        ensure(borders, edge, {"val": "single", "sz": 4, "color": "000000"})
    remove(props, "shd")
    ensure(props, "shd", {"val": "clear", "fill": "FFFFFF"})
    for column, size in zip(columns, sizes):
        attr(column, "w", size)
    first_row = cells[0][0]
    top_cells = [cell for row, cell, *_ in cells if row is first_row]
    has_body_number = any(row is not first_row and NUMBER.fullmatch(text(cell).strip())
                          for row, cell, *_ in cells)
    explicit = first(first_row, W, "trPr")
    existing_header = first(explicit, W, "tblHeader") if explicit is not None else None
    if (existing_header is None and len(top_cells) > 1 and has_body_number
            and all(text(cell).strip() and not NUMBER.fullmatch(text(cell).strip()) for cell in top_cells)):
        ensure(ensure(first_row, "trPr"), "tblHeader", {"val": 1})
    heights = {}
    for row, cell, start, end in cells:
        capacity = max(4, sum(sizes[start:end]) // 140)
        paragraphs = children(cell, W, "p")
        lines = sum(max(1, (len(text(para)) + capacity - 1) // capacity) for para in paragraphs)
        heights[row] = max(heights.get(row, 0), 300 * max(1, lines) + 140)
    keep_table = sum(heights.values()) < 11200 and not table.getElementsByTagNameNS(W, "drawing")
    if not keep_table and warnings is not None:
        warnings.append("table_continuation_review")
    last_row = cells[-1][0]
    for row in heights:
        ensure(ensure(row, "trPr"), "cantSplit", {"val": 1})
    for row, cell, start, end in cells:
        props = ensure(cell, "tcPr")
        ensure(props, "tcW", {"type": "dxa", "w": sum(sizes[start:end])})
        remove(props, "shd")
        ensure(props, "shd", {"val": "clear", "fill": "FFFFFF"})
        ensure(props, "vAlign", {"val": "center"})
        for run in cell.getElementsByTagNameNS(W, "r"):
            if not children(run, W, "t"):
                continue
            formatting = ensure(run, "rPr")
            remove(formatting, "shd", "highlight")
            ensure(formatting, "b", {"val": 0})
            ensure(formatting, "bCs", {"val": 0})
            ensure(formatting, "sz", {"val": 24})
            ensure(formatting, "szCs", {"val": 24})
        for row_shading in children(ensure(row, "trPr"), W, "shd"):
            row_shading.parentNode.removeChild(row_shading).unlink()
        row_props = first(row, W, "trPr")
        header = first(row_props, W, "tblHeader") if row_props is not None else None
        header = header is not None and value(header) not in {"0", "false", "off"}
        for para in children(cell, W, "p"):
            if para.getElementsByTagNameNS(W, "drawing"):
                continue
            if header:
                style = "FKCellHeader"
            elif NUMBER.fullmatch(text(para).strip()):
                style = "FKCellNumber"
            else:
                style = "FKCellText"
            props = assign(para, ids[style])
            ensure(props, "jc", {"val": "center"})
            if keep_table:
                ensure(props, "keepNext", {"val": int(row is not last_row)})
                ensure(props, "keepLines", {"val": 1})
    return True


def foreign(parent, ns, prefix, name, before=()):
    node = first(parent, ns, name)
    if node is not None:
        return node
    node = element(parent, name, ns=ns, prefix=prefix)
    anchor = next((child for child in children(parent, ns) if child.localName in before), None)
    parent.insertBefore(node, anchor)
    return node


def solid(parent, color):
    for item in children(parent, A):
        if item.localName in {"noFill", "solidFill", "gradFill", "blipFill", "pattFill", "grpFill"}:
            parent.removeChild(item).unlink()
    line = foreign(parent, A, "a", "solidFill", ("ln", "prstDash", "effectLst", "effectDag", "scene3d", "sp3d", "extLst"))
    fill = foreign(line, A, "a", "srgbClr")
    fill.setAttribute("val", color)


def border(shape):
    line = foreign(shape, A, "a", "ln", ("effectLst", "effectDag", "scene3d", "sp3d", "extLst"))
    for item in children(line, A):
        if item.localName in {"noFill", "solidFill", "gradFill", "pattFill"}:
            line.removeChild(item).unlink()
    foreign(line, A, "a", "noFill", ("prstDash", "custDash", "round", "bevel", "miter", "headEnd", "tailEnd", "extLst"))


def format_chart(package, path):
    dom = package.dom(path)
    root = dom.documentElement
    chart = first(root, C, "chart")
    plot = first(chart, C, "plotArea") if chart is not None else None
    if plot is None:
        return False
    space = foreign(root, C, "c", "spPr", ("txPr", "externalData", "printSettings", "userShapes", "extLst"))
    solid(space, "FFFFFF")
    border(space)
    area = foreign(plot, C, "c", "spPr", ("extLst",))
    solid(area, "FFFFFF")
    save(package, path, dom)
    return True


def extent_size(node):
    if node is None:
        return None
    width, height = (positive(node.getAttribute(key)) for key in ("cx", "cy"))
    return (width, height) if width and height else None


def set_size(node, width, height):
    node.setAttribute("cx", str(width))
    node.setAttribute("cy", str(height))


def format_drawing(package, inline, width):
    extent = first(inline, WP, "extent")
    size = extent_size(extent)
    if not size:
        return False
    charts = inline.getElementsByTagNameNS(C, "chart")
    pictures = inline.getElementsByTagNameNS(PIC, "pic")
    if len(charts) == 1:
        ident = charts[0].getAttributeNS(REL[:-1], "id")
        relation = package.rels.get(package.main, {}).get(ident)
        if not relation or relation[0] != REL + "chart" or relation[2] or not format_chart(package, relation[1]):
            return False
    elif len(pictures) == 1:
        if size[0] < width * 0.8:
            return True
        shape = first(pictures[0], PIC, "spPr")
        transform = first(shape, A, "xfrm") if shape is not None else None
        bounds = first(transform, A, "ext") if transform is not None else None
        if not extent_size(bounds) or transform.hasAttribute("rot"):
            return False
        set_size(bounds, width, size[1] * width // size[0])
        border(shape)
    else:
        return False
    set_size(extent, width, size[1] * width // size[0])
    return True


def apply_objects(package, profile, ids, enabled=None):
    enabled = enabled if enabled is not None else {"tables", "drawings"}
    body = first(package.document.documentElement, W, "body")
    for block, width in block_widths(body, profile["object_width_twips"]).items():
        if block.namespaceURI != W:
            continue
        if block.localName == "tbl" and "tables" in enabled:
            if not format_table(block, width, ids, package.warnings):
                package.warnings.append("complex_table_preserved")
            prior = block.previousSibling
            while prior is not None and (prior.nodeType != prior.ELEMENT_NODE or (prior.localName == "p" and not text(prior).strip())):
                prior = prior.previousSibling
            if prior is None or prior.localName != "p" or not re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+(?:[А-ЯA-Z]\.)?\d+", text(prior), re.I):
                package.warnings.append("table_caption_missing")
        elif block.localName == "p" and "drawings" in enabled:
            drawings = block.getElementsByTagNameNS(W, "drawing")
            for drawing in drawings:
                inline = first(drawing, WP, "inline")
                anchor = first(drawing, WP, "anchor")
                if inline is None and anchor is not None and len(anchor.getElementsByTagNameNS(PIC, "pic")) == 1:
                    inline = anchor
                emu = profile["object_width_emu"] if width == profile["object_width_twips"] else width * 635
                if inline is None or not format_drawing(package, inline, emu):
                    package.warnings.append("unsupported_drawing_preserved")
    save(package, package.main, package.document)


def object_spacing(package, ids, enabled):
    from .fields import has_field, text_run
    from .references import plain_paragraph, replace_range
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    captions = {}
    gap_after = set()
    for index, node in enumerate(blocks):
        if node.namespaceURI != W:
            continue
        if node.localName == "tbl" and "tables" in enabled:
            gap_after.add(node)
        if node.localName != "p":
            continue
        label = text(node)
        caption = re.match(r"^\s*(Таблица|Рисунок)\s+(?:[А-ЯA-Z]\.)?\d+\b", label, re.I)
        if caption:
            table = caption.group(1).lower() == "таблица"
            if ("tables" if table else "drawings") not in enabled:
                continue
            captions[node] = table, caption.end()
        if "drawings" in enabled and node.getElementsByTagNameNS(W, "drawing"):
            markers = node.getElementsByTagNameNS(WP, "docPr")
            if markers and all(marker.getAttribute("name").startswith("PDF page ") for marker in markers):
                continue
            following = blocks[index + 1:index + 3]
            attached = next((candidate for candidate in following if
                             re.match(r"^\s*Рисунок\s+", text(candidate), re.I)), None)
            if attached is not None and len(following) > 1 and following[1] is attached:
                blank = following[0]
                if (blank.localName == "p" and not text(blank).strip()
                        and not any(blank.getElementsByTagNameNS(W, tag)
                                    for tag in ("drawing", "sectPr", "br", "fldChar", "object"))):
                    body.removeChild(blank)
                    body.insertBefore(blank, attached.nextSibling)
            gap_after.add(attached or node)
    for node, (table, prefix_end) in captions.items():
        props = assign(node, ids["FKTableCaption" if table else "FKFigureCaption"], keep_list=False)
        ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto"})
        ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
        if table and not has_field(node, "SEQ") and plain_paragraph(node):
            label = text(node)[:prefix_end]
            replace_range(node, 0, prefix_end, [text_run(node, label, ids["FKCaptionLabel"])])
        for run in node.getElementsByTagNameNS(W, "r"):
            if not children(run, W, "t"):
                continue
            formatting = ensure(run, "rPr")
            if value(first(formatting, W, "rStyle")) == ids["FKCaptionLabel"]:
                continue
            ensure(formatting, "b", {"val": 0})
            ensure(formatting, "bCs", {"val": 0})
    for node in blocks:
        if node not in gap_after:
            continue
        following = node.nextSibling
        while following is not None and following.nodeType != following.ELEMENT_NODE:
            following = following.nextSibling
        if (following is not None and (following.namespaceURI, following.localName) == (W, "p")
                and not text(following).strip() and not any(
                    following.getElementsByTagNameNS(W, tag)
                    for tag in ("drawing", "sectPr", "br", "fldChar", "object")
                ) and not following.getElementsByTagNameNS("http://schemas.openxmlformats.org/officeDocument/2006/math", "oMath")):
            gap = following
        else:
            gap = body.insertBefore(element(body, "p"), following)
        props = assign(gap, ids["FKBlank"], preserve_breaks=True)
        ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto"})
    save(package, package.main, package.document)

def round_table_values(package):
    from decimal import Decimal, ROUND_HALF_UP, localcontext
    from .fields import text_run
    from .references import plain_paragraph, replace_range

    changed = {}
    seen = set()
    for cell in package.document.getElementsByTagNameNS(W, "tc"):
        for paragraph in children(cell, W, "p"):
            original = text(paragraph)
            match = re.fullmatch(r"(\s*)([+−-]?[0-9]{1,24})([,.])([0-9]{4,24})(\s*)", original)
            if not match or not plain_paragraph(paragraph) or paragraph in seen:
                continue
            before, integer, separator, fraction, after = match.groups()
            with localcontext() as context:
                context.prec = 52
                number = Decimal(integer.replace("−", "-") + "." + fraction)
                rounded = number.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            result = before + format(rounded, "f").replace(".", separator) + after
            if result != original:
                run = text_run(paragraph, result)
                props = ensure(run, "rPr")
                for name, val in (("sz", 24), ("szCs", 24), ("b", 0), ("bCs", 0)):
                    ensure(props, name, {"val": val})
                replace_range(paragraph, 0, len(original), [run])
                changed[paragraph] = result
            seen.add(paragraph)
    return changed
