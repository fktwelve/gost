"""Native Word TOC with a navigable initial cache and honest pagination."""
import re
from .analyze import named_roles, paragraph_style, text, protected_front, contents_heading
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
        if not level or level > depth or not label or re.fullmatch(r'.+?[.\u2026 ]{3,}\d+\s*',label) or toc_header_label(label):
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
    if any(text(p).strip() and not p.getElementsByTagNameNS(W, "hyperlink") and not contents_heading(text(p)) for p in block.getElementsByTagNameNS(W, "p")):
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
    ensure(props, "jc", {"val": "center"})
    ensure(props, "pageBreakBefore", {"val": int(bool(cover))})
    ensure(props, "outlineLvl", {"val": 9})
    ensure(props, "keepNext", {"val": 1})
    ensure(props, "keepLines", {"val": 1})
    ensure(props, "spacing", {"before": 0, "after": 0, "line": 360, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
    remove(props, "tabs", "rPr")
    for child in list(children(header)):
        if child.localName == "r":
            header.removeChild(child)
    from .styles import formatting
    for item in (text_run(header, "Содержание"),):
        header.appendChild(item)
        rp=ensure(item,'rPr');formatting(rp,'Times New Roman',28)
        for k,v in [('b',1),('bCs',1),('i',0),('iCs',0)]:ensure(rp,k,{'val':v})


def toc_header_label(label):
    return contents_heading(label)

def manual_toc_region(body):
    """Early, corroborated manual list; never infer headings from a lone word.

    Return header, editable entries and first following block. A spelling
    variant is accepted only with at least two adjacent leader/page rows.
    """
    from .analyze import visible_text
    blocks=children(body);cover=find_cover(body);start=cover[0]+1 if cover else 0
    def leader(n):
        if n.localName!='p' or any(n.getElementsByTagNameNS(W,k) for k in ('drawing','object','fldChar','fldSimple','hyperlink','sectPr','bookmarkStart','bookmarkEnd','footnoteReference','commentRangeStart')) or n.getElementsByTagNameNS(M,'oMath'):return None
        return re.fullmatch(r'(.+?)(?:[.\u2026 ]{3,}|\t+)\d+\s*',visible_text(n).strip(),re.S)
    def distance_one(a,b):
        if len(a)==len(b):return sum(x!=y for x,y in zip(a,b))<=1
        if len(a)>len(b):a,b=b,a
        return len(b)==len(a)+1 and any(b[:i]+b[i+1:]==a for i in range(len(b)))
    for i in range(start,min(start+30,len(blocks))):
        n=blocks[i]
        if n.localName!='p':continue
        key=' '.join(visible_text(n).strip().casefold().split()).rstrip('.')
        if not (toc_header_label(key) or key=='оглавление' or distance_one(key,'содержание')):continue
        if not all(c.localName=='pPr' or (c.localName=='r' and all(x.localName in {'rPr','t','tab'} for x in children(c))) for c in children(n)):continue
        if n.getElementsByTagNameNS(W,'sectPr'):continue
        rows=[];j=i+1
        while j<len(blocks):
            x=blocks[j];m=leader(x)
            if m:rows.append((x,m[1].strip()));j+=1
            elif compact_blank(x):j+=1
            else:break
        if len(rows)>=2:return n,rows,j
    return None

def safe_toc_header(node):
    return (node.localName == "p" and toc_header_label(text(node)) and
            not has_field(node, "TOC") and
            all(c.localName == "pPr" or (c.localName == "r" and
                all(x.localName in {"rPr", "t", "tab"} for x in children(c)))
                for c in children(node)) and
            not node.getElementsByTagNameNS(W, "sectPr"))

def _footer_cover_break(package, blocks, header):
    """Keep a supplied native TOC break only behind a verified legacy cover."""
    from .cover_contract import _first_footer_city
    marker = first(first(header, W, "pPr"), W, "pageBreakBefore")
    if marker is None or value(marker) in {"0", "false", "off"}:
        return False
    prefix = blocks[:blocks.index(header)]
    return (bool(prefix) and paragraph_style(prefix[0]).endswith("FKTitleUniversity")
            and any(paragraph_style(n).endswith(("FKTitlePerson", "FKTitleWork")) for n in prefix)
            and all(n.localName == "p" and re.fullmatch(r"(?:FK_)*FKTitle[A-Za-z]+", paragraph_style(n))
                    and not n.getElementsByTagNameNS(W, "sectPr") for n in prefix)
            and _first_footer_city(package))


def _single_page_break(node, ids):
    """A plain empty FKBlank with its own page break needs no second one."""
    if paragraph_style(node) != ids["FKBlank"] or node.getElementsByTagNameNS(W, "sectPr"):
        return False
    runs = [n for n in children(node) if n.localName != "pPr"]
    if len(runs) != 1 or (runs[0].namespaceURI, runs[0].localName) != (W, "r"):
        return False
    payload = [n for n in children(runs[0]) if n.localName != "rPr"]
    return (len(payload) == 1 and (payload[0].namespaceURI, payload[0].localName) == (W, "br")
            and value(payload[0], "type") == "page")


def plain_native_toc_plan(package, body):
    """Prove an inline, one-level native TOC cache has a unique exact target per row."""
    from .analyze import bibliography_heading
    from .fields import instruction_groups
    blocks = children(body)
    instructions = [(code, tags) for code, tags in instruction_groups(package.document)
                    if re.match(r"^\s*TOC\b", code, re.I)]
    if len(instructions) != 1:
        return ()
    code, tags = instructions[0]
    # Do not reinterpret custom field switches, suppression, held fields or ranges.
    if not re.fullmatch(r'\s*TOC\s+\\o\s+"1-1"\s+\\h\s+\\z\s+\\u\s*', code, re.I):
        return ()
    head = tags[0].parentNode.parentNode
    if head not in blocks or paragraph_style(head) != "TOC1":
        return ()
    offset = blocks.index(head)
    prior = offset - 1
    while prior >= 0 and compact_blank(blocks[prior]):
        prior -= 1
    if prior < 0 or not safe_toc_header(blocks[prior]):
        return ()
    end = offset
    while end < len(blocks) and paragraph_style(blocks[end]) == "TOC1":
        end += 1
    if not 2 <= end - offset <= 200 or any(paragraph_style(n) == "TOC1" for n in blocks[end:]):
        return ()
    if any(n.getElementsByTagNameNS(W, "fldSimple") and has_field(n, "TOC")
           for n in blocks if n is not head):
        return ()
    plan = []
    for i, row in enumerate(blocks[offset:end]):
        if (row.namespaceURI, row.localName) != (W, "p") or row.getElementsByTagNameNS(W, "sectPr"):
            return ()
        if any(n.namespaceURI != W or n.localName not in {"pPr", "r"} for n in children(row)):
            return ()
        runs = children(row, W, "r")
        spans = [[n for n in children(r) if (n.namespaceURI, n.localName) != (W, "rPr")] for r in runs]
        before = ["fldChar"] + ["instrText"] * len(tags) + ["fldChar"] if i == 0 else []
        after = ["fldChar"] if i == end - offset - 1 else []
        expected = [[s] for s in before] + [["t", "tab", "t"]] + [[s] for s in after]
        if [[n.localName for n in span] for span in spans] != expected or any(n.namespaceURI != W for span in spans for n in span):
            return ()
        if i == 0 and ([value(spans[0][0], "fldCharType"), value(spans[len(before)-1][0], "fldCharType")] != ["begin", "separate"]
                       or tuple(span[0] for span in spans[1:len(before)-1]) != tags or
                       value(spans[0][0], "fldLock") not in {"", "0", "false", "off"}):
            return ()
        if after and value(spans[-1][0], "fldCharType") != "end":
            return ()
        label, _, page = spans[len(before)]
        # analyzer text() walks descendant runs; w:t itself has only text content.
        label_text = "".join(n.data for n in label.childNodes if n.nodeType == n.TEXT_NODE)
        page_text = "".join(n.data for n in page.childNodes if n.nodeType == n.TEXT_NODE)
        if not label_text.strip() or not re.fullmatch(r"[1-9][0-9]{0,3}", page_text):
            return ()
        plan.append((row, runs[len(before)], label_text, page_text))
    roles = named_roles(package)
    if roles.get("Heading1") != 1:
        return ()
    targets = [n for n in body.getElementsByTagNameNS(W, "p")
               if roles.get(paragraph_style(n)) == 1 or value(first(first(n, W, "pPr"), W, "outlineLvl")) == "0"]
    if len(targets) != len(plan) or any(n not in blocks[end:] or paragraph_style(n) != "Heading1" for n in targets):
        return ()
    def key(label):
        return "Список литературы" if bibliography_heading(label) else " ".join(label.split())
    labels = [key(p[2]) for p in plan]
    if len(set(labels)) != len(labels) or labels != [key(text(n)) for n in targets]:
        return ()
    return tuple((*item, target) for item, target in zip(plan, targets))


def revive_plain_native_cache(package, body, plan):
    """Modify only proved result runs; retain the outer field's exact instruction."""
    from .analyze import bibliography_heading
    roles = named_roles(package)
    if not plan or any(row.parentNode is not body or run.parentNode is not row or
                       target.parentNode is not body or roles.get(paragraph_style(target)) != 1
                       for row, run, _, _, target in plan):
        return False
    bookmarks = package.document.getElementsByTagNameNS(W, "bookmarkStart")
    names = {value(item, "name").casefold() for item in bookmarks}
    used = [int(value(item, "id")) for tag in ("bookmarkStart", "bookmarkEnd")
            for item in package.document.getElementsByTagNameNS(W, tag) if value(item, "id").isdigit()]
    index = max(used, default=-1) + 1
    for row, run, label, page, target in plan:
        while f"fk_toc_{index}" in names:
            index += 1
        name = f"fk_toc_{index}"
        before = next((n for n in children(target) if n.localName != "pPr"), None)
        target.insertBefore(element(target, "bookmarkStart", {"id": index, "name": name}), before)
        target.appendChild(element(target, "bookmarkEnd", {"id": index}))
        link = element(row, "hyperlink", {"anchor": name, "history": 1})
        rendered = "Список литературы" if bibliography_heading(label) and text(target).strip() == "Список литературы" else label
        label_run = text_run(link, rendered)
        props = first(run, W, "rPr")
        if props is not None:
            label_run.insertBefore(props.cloneNode(True), label_run.firstChild)
        link.appendChild(label_run)
        row.insertBefore(link, run)
        row.insertBefore(tab_run(row), run)
        for segment in field_runs(row, f"PAGEREF {name} \\h", page):
            row.insertBefore(segment, run)
        row.removeChild(run)
        index += 1
    return True


def add_toc(package, ids, depth, header_changes=None, native_cache=()):
    doc = package.document
    body = first(doc.documentElement, W, "body")
    blocks = children(body)
    cover = find_cover(body)
    front=protected_front(body)
    start = max(cover[0] + 1 if cover else 0,len(front))
    existing = [node for node in blocks[start:] if node.localName == "p"
                and toc_header_label(text(node))]
    old = next((node for node in blocks if native_toc_block(node)), None)
    if has_field(doc, "TOC") and old is None:
        for header in blocks:
            if safe_toc_header(header):
                format_toc_header(header, ids, cover or front or _footer_cover_break(package, blocks, header))
                if header_changes is not None: header_changes[header] = "Содержание"
        rebuilt = revive_plain_native_cache(package, body, native_cache)
        normalize_toc_runs(package, ids)
        request_update(package)
        return rebuilt
    if existing and old is None:
        for header in existing:
            if safe_toc_header(header):
                format_toc_header(header, ids, cover or front)
                if header_changes is not None: header_changes[header] = "Содержание"
        package.warnings.append("manual_toc_preserved")
        normalize_toc_runs(package, ids)
        request_update(package)
        return
    if old is not None:
        anchor = old
        # Preserve the existing header when safe; replace only the field cache.
        header = existing[0] if existing else None
        if header is not None and not safe_toc_header(header):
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
            if header_changes is not None: header_changes[header] = "Содержание"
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
            if ((text(anchor).strip() or first(first(anchor,W,"pPr"),W,"sectPr") is None)
                    and not (cover and old is None and _single_page_break(anchor, ids))):
                ensure(ensure(anchor, "pPr"), "pageBreakBefore", {"val": 1})
        elif anchor is not None and anchor.localName != "sectPr":
            start_page = element(body, "p")
            body.insertBefore(start_page, anchor)
            ensure(ensure(start_page, "pPr"), "pageBreakBefore", {"val": 1})
    normalize_toc_runs(package, ids)
    save(package, package.main, doc)
    request_update(package)
    return old is not None and bool(entries)


# CT_Settings is an ordered sequence, unlike most property collections.
# Only move the direct w:updateFields; preserve unrelated author settings.
_AFTER_UPDATE_FIELDS = {
    W: frozenset((
        "hdrShapeDefaults footnotePr endnotePr compat docVars rsids uiCompat97To2003 "
        "attachedSchema themeFontLang clrSchemeMapping doNotIncludeSubdocsInStats "
        "doNotAutoCompressPictures forceUpgrade captions readModeInkLockDown smartTagType "
        "shapeDefaults doNotEmbedSmartTags decimalSymbol listSeparator"
    ).split()),
    M: {"mathPr"},
    "http://schemas.openxmlformats.org/schemaLibrary/2006/main": {"schemaLibrary"},
    "http://schemas.microsoft.com/office/word/2010/wordml": {
        "docId", "discardImageEditingData", "defaultImageDpi", "conflictMode"},
    "http://schemas.microsoft.com/office/word/2012/wordml": {"chartTrackingRefBased", "docId"},
}


def _disable_field_updates(root):
    marker = ensure(root, "updateFields", {"val": 0})
    for duplicate in children(root, W, "updateFields")[1:]:
        root.removeChild(duplicate).unlink()
    following = next((node for node in children(root)
                      if node.localName in _AFTER_UPDATE_FIELDS.get(node.namespaceURI, ())), None)
    root.insertBefore(marker, following)


def request_update(package):
    settings_path, settings = related_xml(package, "settings", "settings", "settings")
    _disable_field_updates(settings.documentElement)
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
