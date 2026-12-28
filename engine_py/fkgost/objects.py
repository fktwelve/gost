"""Format engineering objects while retaining source data and editability."""
import re
import math

from .analyze import figure_prose, protected_front, text
from .opc import A, C, REL, W, WP, children, first
from .styles import assign, formatting
from .word import attr, element, ensure, remove, save, value

PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
NUMBER = re.compile(r"^[−+–-]?\s*(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:\s*[%°]|\s*[eе][−+–-]?\d+)?$")


def starts_figure_caption(node):
    s = text(node)
    return re.match(r"^\s*Рисунок\s+", s, re.I) and not figure_prose(s)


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


def block_heights(body, profile):
    default = profile["page_twips"][1] - profile["margins_twips"]["top"] - profile["margins_twips"]["bottom"]
    active = default
    heights = {}
    for block in reversed(children(body)):
        section = block if block.localName == "sectPr" else first(first(block, W, "pPr"), W, "sectPr")
        if section is not None:
            size, margins = first(section, W, "pgSz"), first(section, W, "pgMar")
            h = positive(value(size, "h")) or profile["page_twips"][1]
            active = max(1, h - sum(positive(value(margins, side)) or profile["margins_twips"][side] for side in ("top", "bottom")))
        heights[block] = active
    return heights


def text_height_budget(paragraph, width, font_half_points, line):
    """Conservative twip budget; real layout is checked by Word later."""
    if paragraph is None:
        return 0
    # Assume relatively wide glyphs (0.65 em), allow for numbering and Word font metrics.
    em = font_half_points * 10
    chars = max(1, int(width / (em * .65)))
    lines = sum(max(1, math.ceil(len(part) / chars)) for part in text(paragraph).split("\n"))
    lines += len(paragraph.getElementsByTagNameNS(W, "br"))
    return math.ceil(lines * em * 1.25 * line / 240) + 160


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


def trim_invisible_right_grid(table, *, proven=False):
    """Discard only a common right-side phantom grid: omitted cells or empty
    explicitly borderless padding cells, never content, merges or objects."""
    grid = first(table, W, "tblGrid")
    cols = children(grid, W, "gridCol")
    rows = children(table, W, "tr")
    if not cols or not rows:
        return False
    if proven:
        # Only Word's physically omitted, common trailing grid may be
        # recovered. Keep floating, nested, bidi and revision-bearing tables.
        props = first(table, W, "tblPr")
        if (len(rows) != len(table.getElementsByTagNameNS(W, "tr"))
                or any(first(props, W, k) is not None
                       for k in ("tblpPr", "bidiVisual", "tblPrChange"))
                or any(table.getElementsByTagNameNS(W, k)
                       for k in ("tblGridChange", "trPrChange", "tcPrChange", "cellIns",
                                 "cellDel", "cellMerge"))
                or any(first(first(r, W, "trPr"), W, "gridBefore") is not None for r in rows)):
            return False
    try:
        cells = list(table_cells(table, len(cols)))
    except ValueError:
        return False
    def invisible(cell):
        pr = first(cell, W, "tcPr")
        borders = first(pr, W, "tcBorders")
        if not all(value(first(borders, W, edge)) in {"nil", "none"} for edge in ("top", "bottom", "left", "right")):
            return False
        if text(cell).strip() or any(first(pr, W, k) is not None for k in ("vMerge", "hMerge", "gridSpan")):
            return False
        if proven:
            if any(k.localName not in {"tcW", "tcBorders", "shd", "noWrap", "vAlign", "hideMark"}
                   or k.namespaceURI != W for k in children(pr)):
                return False
            if (any(k.localName not in {"top", "bottom", "left", "right"}
                    or k.namespaceURI != W for k in children(borders))
                    or len(children(borders)) != 4):
                return False
            shade = first(pr, W, "shd")
            if shade is not None and (value(shade) not in ("clear", "nil")
                    or value(shade, "fill").lower() not in ("", "auto")
                    or value(shade, "themeFill")):
                return False
        return all(n.namespaceURI == W and n.localName in {"p", "pPr", "r", "rPr", "t", "rFonts", "lang", "sz", "szCs", "b", "bCs", "i", "iCs", "color", "spacing", "jc", "ind", "pStyle", "proofErr", "noProof"} for n in cell.getElementsByTagName("*") if not _in_cell_properties(n, cell))
    active = []
    for row in rows:
        row_cells = [(c,a,b) for r,c,a,b in cells if r is row]
        visible = [b for c,a,b in row_cells if not invisible(c)]
        if not visible:
            return False
        active.append(max(visible))
    if len(set(active)) != 1 or active[0] == len(cols):
        return False
    end = active[0]
    if any(a < end < b or (a >= end and not invisible(c)) for _,c,a,b in cells):
        return False
    tail = len(cols) - end
    omitted = [cell_shift(first(r,W,"trPr"), "gridAfter") for r in rows]
    if not any(omitted) or (proven and (tail not in omitted or any(x not in (0,tail) for x in omitted))):
        return False
    if proven:
        # A borderless empty cell can still be intentional. Require the
        # omitted geometry and physical padding cells to agree explicitly.
        widths = [positive(value(col, "w")) for col in cols[end:]]
        if any(w is None for w in widths):
            return False
        for row, gap in zip(rows, omitted):
            if gap:
                width = first(first(row, W, "trPr"), W, "wAfter")
                if value(width, "type") != "dxa" or positive(value(width, "w")) != sum(widths):
                    return False
        for _, cell, start, _ in cells:
            if start >= end:
                props = first(cell, W, "tcPr")
                hidden = first(props, W, "hideMark")
                width = first(props, W, "tcW")
                if (hidden is None or value(hidden) not in ("", "1", "true", "on")
                        or value(width, "type") != "dxa"
                        or positive(value(width, "w")) != widths[start - end]):
                    return False
    for _, c, a, _ in cells:
        if a >= end:
            c.parentNode.removeChild(c)
    for row in rows:
        pr = first(row, W, "trPr")
        if pr is not None:
            remove(pr, "gridAfter", "wAfter")
    for col in cols[end:]:
        grid.removeChild(col)
    return True


def _in_cell_properties(node, cell):
    while node is not None and node is not cell:
        if node.localName == "tcPr":
            return True
        node = node.parentNode
    return False


def format_table(table, width, ids, profile=None, *, list_styles=()):
    profile = profile or {"font_half_points": 28}
    trim_invisible_right_grid(table, proven=profile.get("preserve_table_grid", False))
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
    # Make room for whole words in narrow headers when other columns can spare it.
    # Keep the original proportions for tables where all minima cannot be satisfied.
    from .page_model import advance
    minima=[0]*len(sizes);numeric_minima=[0]*len(sizes)
    for _,cell,start,end in cells:
        if end-start!=1:continue
        content=text(cell).strip()
        words=re.findall(r"\S+",content)
        # A grouped integer is one value, not several unrelated words.
        if re.fullmatch(r"[+−-]?\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[,.]\d+)?",content):
            words=[content]
        if words:
            need=int(max(advance(w,profile["font_half_points"]*10) for w in words)+280)
            minima[start]=max(minima[start],min(need,int(width*.48)))
            if NUMBER.fullmatch(content) or re.fullmatch(r"[+−-]?\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[,.]\d+)?",content):
                numeric_minima[start]=max(numeric_minima[start],need)
    # Header wording can wrap; a numeric token should not. If the combined
    # header minima are impossible, preserve whole numeric values first and
    # retain as much of the original proportions as the remaining space allows.
    if sum(minima)>width and sum(numeric_minima)<=width:
        minima=[max(n, min(m, s)) for n,m,s in zip(numeric_minima,minima,sizes)]
        if sum(minima)>width:
            minima=[max(60,n) for n in numeric_minima]
    if sum(minima)<=width and any(a>b for a,b in zip(minima,sizes)):
        excess=sum(max(0,a-b) for a,b in zip(minima,sizes))
        slack=[max(0,b-a) for a,b in zip(minima,sizes)]
        if sum(slack)>=excess:
            remaining=excess
            for i,a in enumerate(minima):
                if a>sizes[i]:sizes[i]=a
            for i in sorted(range(len(slack)),key=lambda i:slack[i],reverse=True):
                cut=min(remaining,slack[i]);sizes[i]-=cut;remaining-=cut
                if not remaining:break
    if min(sizes) < 1 or not cells or any(sum(sizes[start:end]) < 60 for _, _, start, end in cells):
        return False

    props = ensure(table, "tblPr")
    ensure(props, "tblStyle", {"val": ids["FKTable"]})
    ensure(props, "tblW", {"type": "dxa", "w": width})
    ensure(props, "jc", {"val": "center"})
    ensure(props, "tblInd", {"type": "dxa", "w": 0})
    ensure(props, "tblLayout", {"type": "fixed"})
    if min(sizes) >= 1000:
        margins = ensure(props, "tblCellMar")
        for side in ("left", "right"):
            if not positive(value(first(margins,W,side),"w")):
                ensure(margins, side, {"type":"dxa","w":108})
    borders = ensure(props, "tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        ensure(borders, edge, {"val": "single", "sz": 4, "color": "000000"})
    remove(props, "shd", "tblCellSpacing")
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
        ensure(ensure(first_row, "trPr"), "tblHeader", {"val": "on"})
    for row in children(table, W, "tr"):
        row_props = ensure(row, "trPr")
        ensure(row_props, "cantSplit", {"val": "on"})
        # Some earlier DOCX exports used numeric on/off for this property;
        # use its Word schema enumeration without changing the flag.
        row_header = first(row_props, W, "tblHeader")
        if value(row_header) in {"0", "1"}:
            ensure(row_props, "tblHeader", {"val": "on" if value(row_header) == "1" else "off"})
        # Content normally sets the row height. For vertical text Writer can
        # collapse the whole row. Retain only a bounded explicit minimum.
        props = first(row, W, "trPr")
        heights = children(props, W, "trHeight")
        if not (len(heights) == 1 and value(heights[0], "hRule") == "atLeast"
                and 0 < (positive(value(heights[0])) or 0) <= 6000
                and any(value(first(first(cell, W, "tcPr"), W, "textDirection")) in ("btLr", "tbRl")
                        and text(cell).strip() for cell in children(row, W, "tc"))):
            remove(props, "trHeight")
        remove(props, "tblCellSpacing")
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
            ensure(formatting, "sz", {"val": profile["font_half_points"]})
            ensure(formatting, "szCs", {"val": profile["font_half_points"]})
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
            props = assign(para, ids[style], list_styles=list_styles)
            ensure(props, "jc", {"val": "center"})
            ensure(props, "keepNext", {"val": int(header and row is not children(table, W, "tr")[-1])})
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


def format_drawing(package, inline, width, max_height=None, allow_picture_enlarge=True):
    extent = first(inline, WP, "extent")
    size = extent_size(extent)
    if not size:
        return False
    if max_height is not None:
        width = min(width, max(1, max_height * size[0] // size[1]))
    charts = inline.getElementsByTagNameNS(C, "chart")
    pictures = inline.getElementsByTagNameNS(PIC, "pic")
    if len(charts) == 1:
        ident = charts[0].getAttributeNS(REL[:-1], "id")
        relation = package.rels.get(package.main, {}).get(ident)
        if not relation or relation[0] != REL + "chart" or relation[2] or not format_chart(package, relation[1]):
            return False
    elif len(pictures) == 1:
        # Small images remain small. A tall image must still shrink, even if it is narrow.
        if not allow_picture_enlarge:
            width = min(width, size[0])
        elif size[0] < width * 0.8:
            width = size[0]
        shape = first(pictures[0], PIC, "spPr")
        transform = first(shape, A, "xfrm") if shape is not None else None
        bounds = first(transform, A, "ext") if transform is not None else None
        if not extent_size(bounds) or transform.hasAttribute("rot"):
            return False
        bw, bh = extent_size(bounds)
        set_size(bounds, max(1, bw * width // size[0]), max(1, bh * width // size[0]))
        border(shape)
    else:
        return False
    set_size(extent, width, size[1] * width // size[0])
    return True


def apply_objects(package, profile, ids, enabled=None, *, managed_figures=()):
    enabled = enabled if enabled is not None else {"tables", "drawings"}
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    heights = block_heights(body, profile)
    widths = block_widths(body, profile["object_width_twips"])
    front = protected_front(body)
    list_styles = None
    for index, block in enumerate(blocks):
        if block in front: continue
        width = widths[block]
        if block.namespaceURI != W:
            continue
        if block.localName == "tbl" and "tables" in enabled:
            if list_styles is None:
                from .word import numbered_paragraph_styles
                list_styles = numbered_paragraph_styles(package)
            if not format_table(block, width, ids, profile, list_styles=list_styles):
                package.warnings.append("complex_table_preserved")
            prior = block.previousSibling
            while prior is not None and (prior.nodeType != prior.ELEMENT_NODE or (prior.localName == "p" and not text(prior).strip())):
                prior = prior.previousSibling
            if prior is None or prior.localName != "p" or not re.match(r"^\s*(?:\d+\.\s+)?(?:Таблица|Продолжение таблицы)\s+(?:[IVXLCDM]+[-–.]|[А-ЯA-Z]\.)?\d+", text(prior), re.I):
                package.warnings.append("table_caption_missing")
        elif block.localName == "p" and "drawings" in enabled:
            drawings = block.getElementsByTagNameNS(W, "drawing")
            if not drawings:
                continue
            prior = next((p for p in reversed(blocks[:index]) if text(p).strip() or p.getElementsByTagNameNS(W, "drawing") or p.localName != "p"), None)
            following = next((p for p in blocks[index+1:] if text(p).strip() or p.getElementsByTagNameNS(W, "drawing") or p.localName != "p"), None)
            caption = following is not None and starts_figure_caption(following)
            heading = prior is not None and prior.localName == "p" and value(first(first(prior, W, "pPr"), W, "outlineLvl")) in {str(n) for n in range(9)}
            # Keep safety room for line baseline, paragraph marks and differences in font metrics.
            reserve = 1150
            if heading:
                reserve += text_height_budget(prior, width, profile["font_half_points"], profile.get("heading_line", 360))
            if caption:
                reserve += text_height_budget(following, width, profile["font_half_points"], 240)
            max_height = max(635, (heights[block] - reserve) * 635 // len(drawings))
            props = ensure(block, "pPr")
            if not text(block).strip():
                ensure(props, "jc", {"val": "center"})
                ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
                ensure(props, "keepNext", {"val": int(bool(caption))})
                ensure(props, "keepLines", {"val": 1})
                ensure(props, "snapToGrid", {"val": 0})
                ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
            for drawing in drawings:
                inline = first(drawing, WP, "inline")
                anchor = first(drawing, WP, "anchor")
                if inline is None and anchor is not None and len(anchor.getElementsByTagNameNS(PIC, "pic")) == 1:
                    inline = anchor
                emu = profile["object_width_emu"] if width == profile["object_width_twips"] else width * 635
                if inline is None or not format_drawing(package, inline, emu, max_height, allow_picture_enlarge=block not in managed_figures):
                    package.warnings.append("unsupported_drawing_preserved")
                elif (inline.localName == "inline" and len(drawings) == 1 and not text(block).strip()
                      and inline.getElementsByTagNameNS(PIC, "pic")
                      and first(inline, WP, "extent").getAttribute("cx") == str(emu)):
                    # Writer defaults omitted side distances to 9 pt, shifting a full-width picture.
                    inline.setAttribute("distL", "0")
                    inline.setAttribute("distR", "0")
    save(package, package.main, package.document)



def fit_captioned_pairs(package, profile):
    """Keep consecutive captioned figures on one page when only a modest shrink is needed.

    Never combine full-page scans or cross an explicit page/section break.
    Operates on raster display extents, not original bytes or chart data.
    """
    from .toc import compact_blank
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    widths = block_widths(body, profile["object_width_twips"])
    heights = block_heights(body, profile)

    def no_break(p):
        prop = first(p, W, "pPr")
        br = first(prop, W, "pageBreakBefore")
        return (first(prop, W, "sectPr") is None and
                (br is None or value(br) in {"0", "false", "off"}) and
                not any(value(b, "type") in {"page", "column"} for b in p.getElementsByTagNameNS(W, "br")))

    def figure_at(i):
        if i >= len(blocks) or blocks[i].localName != "p" or text(blocks[i]).strip() or not no_break(blocks[i]):
            return None
        p = blocks[i]
        inline = p.getElementsByTagNameNS(WP, "inline")
        if len(inline) != 1 or len(inline[0].getElementsByTagNameNS(PIC, "pic")) != 1:
            return None
        inline = inline[0]
        extent = extent_size(first(inline, WP, "extent"))
        shape = first(inline.getElementsByTagNameNS(PIC, "pic")[0], PIC, "spPr")
        transform = first(shape, A, "xfrm")
        if not extent or not extent_size(first(transform, A, "ext")) or transform.hasAttribute("rot"):
            return None
        j = i + 1
        while j < len(blocks) and compact_blank(blocks[j]):
            j += 1
        if j >= len(blocks) or not starts_figure_caption(blocks[j]) or not no_break(blocks[j]):
            return None
        return inline, extent, j

    i = 0
    while i < len(blocks):
        a = figure_at(i)
        if a is None:
            i += 1
            continue
        j = a[2] + 1
        while j < len(blocks) and compact_blank(blocks[j]):
            j += 1
        b = figure_at(j)
        if b is None or widths[blocks[i]] != widths[blocks[j]] or heights[blocks[i]] != heights[blocks[j]]:
            i = a[2] + 1
            continue
        # First image of an appendix may have a preceding heading: do not group it with another figure.
        prior = next((p for p in reversed(blocks[:i]) if not compact_blank(p)), None)
        if prior is not None and value(first(first(prior, W, "pPr"), W, "outlineLvl")) in {str(n) for n in range(9)}:
            i = a[2] + 1
            continue
        width = widths[blocks[i]]
        reserve = 1300 + 420 * (j-a[2]-1) + sum(text_height_budget(blocks[k], width, profile["font_half_points"], 240) for k in (a[2], b[2]))
        available = max(1, heights[blocks[i]] - reserve) * 635
        total = a[1][1] + b[1][1]
        scale = min(1.0, available / total)
        if scale < .85:
            i = a[2] + 1
            continue
        for inline, size, _ in (a, b):
            if scale < 1:
                format_drawing(package, inline, max(1, int(size[0] * scale)))
        # Exactly one pair, not an unbounded keepNext chain through all figures.
        for k in range(i, b[2]):
            if blocks[k].localName == "p":
                ensure(ensure(blocks[k], "pPr"), "keepNext", {"val": 1})
        i = b[2] + 1
    save(package, package.main, package.document)

def object_spacing(package, ids, enabled):
    from .references import LITERAL_ID, run_segment, trimmed_run
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    captions = {}
    gap_after = set()
    front = protected_front(body)
    for index, node in enumerate(blocks):
        if node in front: continue
        if node.namespaceURI != W:
            continue
        if node.localName == "tbl" and "tables" in enabled:
            gap_after.add(node)
        if node.localName != "p":
            continue
        label = text(node)
        caption = re.match(r"^\s*(?:\d+\.\s+)?(Таблица|Рисунок)\s+" + LITERAL_ID + r"\b", label, re.I)
        if caption and not figure_prose(label):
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
                             starts_figure_caption(candidate)), None)
            if attached is not None and len(following) > 1 and following[1] is attached:
                blank = following[0]
                if (blank.localName == "p" and not text(blank).strip()
                        and not any(blank.getElementsByTagNameNS(W, tag)
                                    for tag in ("drawing", "sectPr", "br", "fldChar", "object"))):
                    body.removeChild(blank)
                    body.insertBefore(blank, attached.nextSibling)
            if attached is not None:
                gap_after.add(attached)
    for node, (table, prefix_end) in captions.items():
        props = assign(node, ids["FKTableCaption" if table else "FKFigureCaption"], keep_list=False)
        ensure(props, "spacing", {"before": 0, "after": 0, "line": 240, "lineRule": "auto"})
        ensure(props, "pageBreakBefore", {"val": 0})
        ensure(props, "outlineLvl", {"val": 9})
        ensure(props, "keepNext", {"val": int(table)})
        ensure(props, "keepLines", {"val": 1})
        ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
        offset = 0
        for run in list(node.getElementsByTagNameNS(W, "r")):
            content = text(run)
            if not content:
                continue
            remaining = prefix_end - offset
            offset += len(content)
            if 0 < remaining < len(content) and run_segment(run) is not None:
                parent = run.parentNode
                prefix = trimmed_run(run, content[:remaining])
                suffix = trimmed_run(run, content[remaining:])
                parent.insertBefore(prefix, run)
                parent.insertBefore(suffix, run)
                parent.removeChild(run)
                ensure(ensure(suffix, "rPr"), "b", {"val": 0})
                ensure(ensure(suffix, "rPr"), "bCs", {"val": 0})
                remove(ensure(suffix,"rPr"),"rStyle")
                formatting(ensure(suffix,"rPr"),"Times New Roman",28)
                run = prefix
            rpr = ensure(run, "rPr")
            remove(rpr,"rStyle")
            formatting(rpr,"Times New Roman",28)
            ensure(rpr,"i",{"val":0});ensure(rpr,"iCs",{"val":0})
            ensure(rpr,"b",{"val":int(remaining>0)})
            ensure(rpr,"bCs",{"val":int(remaining>0)})
            if remaining > 0: ensure(rpr,"rStyle",{"val":ids["FKCaptionLabel"]})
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

def rounded_table_number(original):
    """At most three significant fractional digits, never round the integer part
    except on carry. Retain exponent notation, decimal separator and sign."""
    from decimal import Decimal, ROUND_HALF_UP, localcontext
    match = re.fullmatch(r"(\s*)([+−-]?[0-9]{1,24})([,.])([0-9]{1,24})([eEеЕ][+−-]?[0-9]{1,4})?(\s*)", original)
    if not match:
        return original
    before, integer, separator, fraction, exponent, after = match.groups()
    if len(integer.lstrip("+−-")) > 1 and integer.lstrip("+−-").startswith("0"):
        return original  # ambiguous identifier, not a conventional decimal
    leading = len(fraction) - len(fraction.lstrip("0"))
    places = leading + 3 if leading < len(fraction) else 3
    with localcontext() as context:
        context.prec = 64
        number = Decimal(integer.replace("−", "-") + "." + fraction)
        rounded = number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
        result = format(rounded, "f").rstrip("0").rstrip(".")
    if rounded == 0:
        result = "0"
    elif integer.startswith("+"):
        result = "+" + result
    elif integer.startswith("−"):
        result = result.replace("-", "−", 1)
    return before + result.replace(".", separator) + (exponent or "") + after


def round_table_values(package, profile=None):
    size = (profile or {}).get("font_half_points", 28)
    from .fields import text_run
    from .references import plain_paragraph, replace_range
    changed = {}
    for cell in package.document.getElementsByTagNameNS(W, "tc"):
        for paragraph in children(cell, W, "p"):
            if not plain_paragraph(paragraph) or paragraph in changed:
                continue
            original = text(paragraph)
            result = rounded_table_number(original)
            if result != original:
                run = text_run(paragraph, result)
                props = ensure(run, "rPr")
                for name, val in (("sz", size), ("szCs", size), ("b", 0), ("bCs", 0)):
                    ensure(props, name, {"val": val})
                replace_range(paragraph, 0, len(original), [run])
                changed[paragraph] = result
    return changed


def add_missing_chart_captions(package, ids, plan, renumber=True):
    """Caption only standalone native Word charts, never infer image semantics.

    Use a real embedded chart title where present. Existing captions and all
    numerical chart data remain untouched; ambiguity is flagged for review.
    """
    from .fields import text_run
    from .references import CAPTION, Target
    from .analyze import find_cover
    from .strict import empty
    body = first(package.document.documentElement, W, 'body')
    front = protected_front(body)
    cover = find_cover(body)
    if cover:
        front.update(children(body)[:cover[0]+1])
    targets, refs, blocked = plan
    labels = set()
    for p in children(body, W, 'p'):
        m = CAPTION.match(text(p))
        if m and m[1].casefold() == 'рисунок' and not figure_prose(text(p)):
            labels.add(m[2].upper())
    existing = [t for t in targets if t.kind == 'figure']
    safe = (renumber and 'figure' not in blocked and len(existing) == len(labels)
            and len({t.old for t in existing}) == len(existing)
            and all(r.old in labels for r in refs if r.kind == 'figure'))
    # Never accidentally satisfy an unresolved reference with a newly guessed number.
    reserved = labels | {r.old for r in refs if r.kind == 'figure'}
    number = max((int(n.rsplit('.',1)[-1]) for n in reserved if n.rsplit('.',1)[-1].isdecimal()), default=0)
    added = {}
    def adjacent(p, direction):
        x = p.nextSibling if direction == 1 else p.previousSibling
        while x is not None and (x.nodeType != x.ELEMENT_NODE or empty(x)):
            x = x.nextSibling if direction == 1 else x.previousSibling
        return x
    def figure_caption(n):
        return n is not None and n.localName == 'p' and not figure_prose(text(n)) and bool(re.match(r'^\s*(?:рисунок|рис\.)\s*(?:№\s*)?\d',text(n),re.I))
    for p in list(children(body,W,'p')):
        if p in front or text(p).strip():
            continue
        drawings = p.getElementsByTagNameNS(W,'drawing')
        charts = p.getElementsByTagNameNS(C,'chart')
        if len(drawings)!=1 or len(charts)!=1 or len(p.getElementsByTagNameNS(WP,'inline'))!=1:
            continue
        following = adjacent(p,1)
        if figure_caption(following):
            continue
        # A detached existing caption may be above. Do not duplicate it.
        previous = adjacent(p,-1)
        if figure_caption(previous) and not (adjacent(previous,-1) is not None and adjacent(previous,-1).getElementsByTagNameNS(W,'drawing')):
            package.warnings.append('detached_chart_caption_review')
            continue
        rid = charts[0].getAttributeNS(REL[:-1],'id')
        relation = package.rels.get(package.main,{}).get(rid)
        if not relation or relation[0]!=REL+'chart' or relation[2]:
            continue
        chart = first(package.dom(relation[1]).documentElement,C,'chart')
        title_node = first(chart,C,'title')
        title = ''
        if title_node is not None:
            fragments = title_node.getElementsByTagNameNS(A,'t') or title_node.getElementsByTagNameNS(C,'v')
            title = ' '.join(''.join(q.data for q in t.childNodes if q.nodeType==q.TEXT_NODE) for t in fragments)
            title = ' '.join(title.split())
        if not title or len(title)>220:
            title = 'Диаграмма'
            package.warnings.append('chart_caption_generated_review_title')
        number += 1
        label = f'Рисунок {number}'
        caption = element(body,'p')
        body.insertBefore(caption,p.nextSibling)
        pp=assign(caption,ids['FKFigureCaption'],keep_list=False,preserve_breaks=False)
        ensure(pp,'jc',{'val':'center'});ensure(pp,'ind',{'left':0,'right':0,'firstLine':0})
        ensure(ensure(p,'pPr'),'keepNext',{'val':1})
        caption.appendChild(text_run(caption,label+' – '+title))
        if safe:
            targets.append(Target(caption,'figure',str(number),len('Рисунок '),len(label),'',0))
        added[caption]=text(caption)
    if added and safe:
        order={node:i for i,node in enumerate(children(body))}
        targets.sort(key=lambda t:order.get(t.node,0))
    return added


def comparison_table_titles(nodes, blocks, overrides):
    """Freeze source evidence before styles manufacture repeating table headers.

    A bold title alone is not evidence. Require both named subjects of an
    explicit comparison, in order, as separate columns in a real header.
    Never copy names from cells, replace words, or consume a heading.
    """
    from .references import plain_paragraph

    def genitive(noun):
        # A few unambiguous forms only. Never accept arbitrary common stems.
        if noun.endswith('ость'):
            return noun[:-1] + 'и'
        if noun.endswith('ие'):
            return noun[:-1] + 'я'
        if re.fullmatch(r'[а-яё]{3,}[бвгджзклмнпрстфхцчшщ]', noun):
            return noun + 'а'
        return None

    matches = {}
    for i, table in enumerate(nodes):
        if not i or (table.namespaceURI, table.localName) != (W, 'tbl'):
            continue
        label = nodes[i - 1]
        if ((label.namespaceURI, label.localName) != (W, 'p') or blocks[i]['kind'] != 'table'
                or blocks[i - 1]['kind'] not in {'paragraph', 'table_label'}
                or str(i - 1) in overrides or not plain_paragraph(label)):
            continue
        title = text(label)
        hit = re.fullmatch(r'(сравнение|сопоставление|отличия|различия) ([а-яё]+) (от|и) ([а-яё]+):',
                           title.casefold())
        if not hit or (hit[3] == 'от') != (hit[1] == 'отличия') or hit[2] == hit[4]:
            continue
        if any(label.getElementsByTagNameNS(W, tag) for tag in
               ('sectPr', 'pageBreakBefore', 'numPr', 'outlineLvl', 'vertAlign', 'vanish', 'strike')):
            continue
        words = [r for r in children(label, W, 'r') if text(r).strip(' :')]
        bold = [first(first(r, W, 'rPr'), W, 'b') for r in words]
        if not bold or any(b is None or value(b) not in ('', '1', 'true', 'on') for b in bold):
            continue
        grid = first(table, W, 'tblGrid')
        if grid is None or len(children(grid, W, 'gridCol')) != 3:
            continue
        rows = children(table, W, 'tr')
        if len(rows) < 3 or any(table.getElementsByTagNameNS(W, tag) for tag in
                                ('tblCaption', 'tblDescription', 'tbl', 'gridBefore', 'gridAfter',
                                 'gridSpan', 'hMerge', 'vMerge', 'bidiVisual')):
            continue
        header = first(first(rows[0], W, 'trPr'), W, 'tblHeader')
        if header is None or value(header) not in ('', '1', 'true', 'on'):
            continue
        cells = children(rows[0], W, 'tc')
        if len(cells) != 3 or any(len(children(r, W, 'tc')) != 3 for r in rows):
            continue
        if any(len(children(c, W, 'p')) != 1 or not plain_paragraph(first(c, W, 'p')) for c in cells):
            continue
        if any(rows[0].getElementsByTagNameNS(W, tag) for tag in ('vanish', 'strike', 'vertAlign', 'sdt')):
            continue
        columns = [text(c).strip().casefold() for c in cells]
        if (not columns[0] or len(set(columns)) != 3
                or [genitive(c) for c in columns[1:]] != [hit[2], hit[4]]):
            continue
        matches[table] = (label, title)
    return matches


def add_missing_table_captions(package, ids, plan, renumber=True, *, source_titles=None, placeholders=False):
    """Caption each formatted top-level data table; do not guess a scientific title.

    If the entire numbering/reference map is unambiguous, allocate a temporary
    unique label and let the existing SEQ/REF pass renumber in document order.
    Otherwise preserve existing labels and allocate an unused integer.
    """
    from .fields import text_run
    from .references import CAPTION, Target
    body = first(package.document.documentElement, W, 'body')
    targets, refs, blocked = plan
    labels = set()
    for p in children(body, W, 'p'):
        m = CAPTION.match(text(p))
        if m and m[1].casefold() == 'таблица':
            labels.add(m[2].upper())
    existing = [t for t in targets if t.kind == 'table']
    safe = (renumber and 'table' not in blocked and len(existing) == len(labels)
            and len({t.old for t in existing}) == len(existing)
            and all(r.old in labels for r in refs if r.kind == 'table'))
    number = max((int(n) for n in labels if n.isdecimal()), default=0)
    # A missing target must not acquire a made-up caption on this pass
    # and then become an apparently resolved REF on the next upload.
    # Reserve only plain integer table citations from the source plan.
    reserved = {int(r.old) for r in refs if r.kind == 'table' and r.old.isdecimal()}
    reserved.update(int(n) for n in labels if n.isdecimal())
    reserved.discard(0)
    added = {}
    for table in children(body, W, 'tbl'):
        props = first(table, W, 'tblPr')
        if value(first(props, W, 'tblStyle')) != ids['FKTable']:
            continue
        prev = table.previousSibling
        while prev is not None and (prev.nodeType != prev.ELEMENT_NODE or
                (prev.localName == 'p' and not text(prev).strip() and not prev.getElementsByTagNameNS(W, 'drawing'))):
            prev = prev.previousSibling
        if prev is not None and prev.localName == 'p' and re.match(r'^\s*(?:\d+\.\s+)?(?:Таблица|Продолжение таблицы)\s+(?:[IVXLCDM]+[-–.]|[А-ЯЁA-Z]\.)?\d+', text(prev), re.I):
            continue
        # Stay inside NUMBER's five-digit grammar. A full namespace is
        # reviewable, not permission to invent a sixth digit or reuse an ID.
        if (prev is not None and prev.localName == 'p' and text(prev).strip() == '[Название таблицы]'
                and value(first(first(prev, W, 'pPr'), W, 'pStyle')).endswith('FKTableCaption')):
            continue
        if len(reserved) >= 99999:
            p = element(body, 'p')
            body.insertBefore(p, table)
            assign(p, ids['FKTableCaption'], keep_list=False, preserve_breaks=False)
            p.appendChild(text_run(p, '[Название таблицы]'))
            package.warnings.append('table_caption_missing')
            added[p] = text(p)
            continue
        number = number % 99999 + 1
        while number in reserved:
            number = number % 99999 + 1
        reserved.add(number)
        original = (source_titles or {}).get(table)
        reuse = original is not None and original[0] is prev and text(prev) == original[1]
        if reuse:
            p = prev
        else:
            p = element(body, 'p')
            body.insertBefore(p, table)
        pp = assign(p, ids['FKTableCaption'], keep_list=False, preserve_breaks=False)
        ensure(pp, 'keepNext', {'val': 1})
        ensure(pp, 'ind', {'left': 0, 'right': 0, 'firstLine': 0})
        ensure(pp, 'jc', {'val': 'left'})
        label = f'Таблица {number}'
        if reuse:
            # Add only the canonical prefix. The author's runs, including
            # terminal punctuation, stay in the same source paragraph.
            p.insertBefore(text_run(p, label + ' – '), first(p, W, 'r'))
        else:
            title = 'Расчётные данные' if any(NUMBER.fullmatch(text(c).strip()) for c in table.getElementsByTagNameNS(W, 'tc')) else 'Данные'
            if placeholders:
                title='[Название таблицы]'
                # Reuse an explicit data heading only for a matching parameter/value grid.
                if prev is not None and prev.localName=='p' and value(first(first(prev,W,'pPr'), W, 'pStyle')) == ids.get('Heading1'):
                    heading = re.fullmatch(r'(?:\d+\. +)?(Исходные данные(?: +\([Вв]ариант +№ *\d+\))?)',text(prev).strip())
                    rows = [children(row,W,'tc') for row in children(table,W,'tr')]
                    if (heading and len(rows)>=2 and all(len(row)==2 for row in rows)
                            and all(text(row[0]).strip() and text(row[1]).strip() for row in rows)
                            and any(re.match(r'^[+-]?\d',text(row[1]).strip()) for row in rows)):
                        title=heading[1]
            if safe:
                p.appendChild(text_run(p, label + ' – ' + title))
            else:
                p.appendChild(text_run(p, label, ids['FKCaptionLabel']))
                p.appendChild(text_run(p, ' – ' + title))
            if not placeholders:
                package.warnings.append('table_caption_generated_review_title')
        if safe:
            targets.append(Target(p, 'table', str(number), len('Таблица '), len(label), '', 0))
        added[p] = text(p)
    if added:
        # Only retain the old warning if a table still lacks a caption.
        remaining = []
        for table in children(body, W, "tbl"):
            prev = table.previousSibling
            while prev is not None and (prev.nodeType != prev.ELEMENT_NODE or (prev.localName == "p" and not text(prev).strip())):
                prev = prev.previousSibling
            if prev is None or prev.localName != "p" or not re.match(r"^\s*(?:Таблица|Продолжение таблицы)\s+", text(prev), re.I):
                remaining.append(table)
        if not remaining:
            package.warnings[:] = [w for w in package.warnings if w != "table_caption_missing"]
    if added and safe:
        order = {node: i for i, node in enumerate(children(body))}
        targets.sort(key=lambda t: order.get(t.node, 0))
    return added
