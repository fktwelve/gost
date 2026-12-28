"""Native Word TOC with a navigable initial cache and honest pagination."""
import re
from .analyze import figure_prose, named_roles, paragraph_style, text, protected_front, contents_heading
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
    ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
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


def add_toc(package, ids, depth, header_changes=None, native_cache=(), *, show_empty_header=False):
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
        if show_empty_header and not existing:
            field = next((node for node in blocks[start:] if has_field(node, "TOC")), None)
            if field is not None:
                header = element(body, "p")
                body.insertBefore(header, field)
                format_toc_header(header, ids, cover or front)
        for header in blocks:
            if safe_toc_header(header):
                format_toc_header(header, ids, cover or front or _footer_cover_break(package, blocks, header))
                if header_changes is not None: header_changes[header] = "Содержание"
        rebuilt = revive_plain_native_cache(package, body, native_cache)
        normalize_toc_runs(package, ids)
        request_update(package)
        return rebuilt
    empty_header = None
    if len(existing) == 1 and old is None and safe_toc_header(existing[0]):
        header_index = blocks.index(existing[0])
        following = next((node for node in blocks[header_index + 1:] if not compact_blank(node)), None)
        if (all(compact_blank(node) for node in blocks[start:header_index])
                and following is not None
                and named_roles(package).get(paragraph_style(following)) in range(1, depth + 1)):
            empty_header = existing[0]
    if existing and old is None and empty_header is None:
        manual = manual_toc_region(body)
        if manual is not None and manual[0] in existing:
            for row, _ in manual[1]:
                props = ensure(row, "pPr")
                remove(props, "ind")
                ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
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
            if show_empty_header:
                if header is None:
                    header = element(body, "p")
                    body.insertBefore(header, anchor)
                elif header_changes is not None:
                    header_changes[header] = "Содержание"
                format_toc_header(header, ids, cover or front)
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
        entry_start = blocks.index(empty_header) + 1 if empty_header is not None else start
        entries = cached_entries(package, blocks[entry_start:], depth)
        anchor = blocks[entry_start] if entry_start < len(blocks) else None
        header = empty_header
        if header is not None:
            format_toc_header(header, ids, cover or front)
            if header_changes is not None:
                header_changes[header] = "Содержание"
    if header is None and (entries or show_empty_header):
        header = element(body, "p")
        body.insertBefore(header, anchor)
        format_toc_header(header, ids, cover or front)
    if not entries:
        package.warnings.append("toc_no_headings")
        # An empty Word field remains available for headings added later.
        field = element(body, "p")
        body.insertBefore(field, anchor)
        assign(field, ids["TOC1"], keep_list=False)
        for run in field_runs(field, f'TOC \\o "1-{depth}" \\h \\z \\u'):
            field.appendChild(run)
    else:
        rows = []
        for level, label, name in entries:
            row = element(body, "p")
            body.insertBefore(row, anchor)
            props = assign(row, ids[f"TOC{level}"], keep_list=False)
            ensure(props, "pageBreakBefore", {"val": 0})
            ensure(props, "keepNext", {"val": 0})
            ensure(props, "keepLines", {"val": 1})
            ensure(props, "spacing", {"before": 0, "after": 0, "line": 360, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
            ensure(props, "outlineLvl", {"val": 9})
            link = element(row, "hyperlink", {"anchor": name, "history": 1})
            link.appendChild(text_run(link, label, ids["FKCrossRef"]))
            row.appendChild(link)
            link.appendChild(tab_run(row))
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
    # Word otherwise stretches each manual line break across the full text width.
    if any(value(br,'type') in ('','textWrapping') for br in package.document.getElementsByTagNameNS(W,'br')):
        compat = ensure(settings.documentElement, 'compat')
        flag = ensure(compat, 'doNotExpandShiftReturn', {'val':1})
        setting = first(compat,W,'compatSetting')
        if setting is not None:
            compat.insertBefore(flag,setting)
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
        next_caption = following is not None and not figure_prose(text(following)) and re.match(r"^\s*Рисунок\s+", text(following), re.I)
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
        style = paragraph_style(p)
        if style not in styles:
            continue
        pp = ensure(p, "pPr")
        ensure(pp, "jc", {"val": "left"})
        for old in list(children(pp, W, "ind")):
            pp.removeChild(old)
        ensure(pp, "ind", {"left": 0, "right": 0, "firstLine": 0})
        if width is not None:
            # OOXML tab positions are relative to the page text margin.
            remove(pp, "tabs")
            ensure(pp, "tabs").appendChild(element(pp, "tab", {"val": "right", "pos": width, "leader": "dot"}))
        for props in [ensure(ensure(p, "pPr"), "rPr")] + [ensure(r, "rPr") for r in p.getElementsByTagNameNS(W, "r")]:
            ensure(props, "i", {"val": 0})
            ensure(props, "iCs", {"val": 0})
            ensure(props, "b", {"val": 0})
            ensure(props, "bCs", {"val": 0})
            ensure(props, "u", {"val": "none"})


def _two_decimal_sequences(package, groups):
    """Only plain 1., 2., ... counters, unique to the TOC and the headings."""
    from .word import rel_part
    part = rel_part(package, "numbering")
    if not part:
        return False
    root = package.dom(part).documentElement
    for series in groups:
        if not series:
            return False
        ids = {value(first(n, W, "numId")) for n in series}
        if len(ids) != 1 or any(value(first(n, W, "ilvl")) != "0" or len(children(n)) != 2 for n in series):
            return False
        ident = ids.pop()
        if (not re.fullmatch(r"[1-9][0-9]*", ident) or
                set(series) != {n for n in package.document.getElementsByTagNameNS(W, "numPr")
                                if value(first(n, W, "numId")) == ident
                                and not re.fullmatch(r"[1-8]", value(first(n, W, "ilvl")))}):
            return False
        nums = [n for n in children(root, W, "num") if value(n, "numId") == ident]
        if len(nums) != 1 or len(children(nums[0])) != 1:
            return False
        abstract = value(first(nums[0], W, "abstractNumId"))
        defs = [n for n in children(root, W, "abstractNum") if value(n, "abstractNumId") == abstract]
        if len(defs) != 1:
            return False
        levels = [n for n in children(defs[0], W, "lvl") if value(n, "ilvl") == "0"]
        if len(levels) != 1 or any(value(first(levels[0], W, k)) != v for k, v in
                                    (("start", "1"), ("numFmt", "decimal"), ("lvlText", "%1."))):
            return False
    return True


def revive_linked_static_toc(package, body, depth):
    """Restore a fieldless TOC gallery with exact internal heading links.

    Some exporters wrap one logical heading into two paragraphs twice:
    once in the static TOC and once at its actual bookmark. A shared anchor
    alone is insufficient: each fragment must match its corresponding body
    paragraph. Check every row before touching the document.
    """
    from .analyze import visible_text, classify
    blocks = children(body)
    galleries = [n for n in blocks if n.localName == "sdt" and
                 value(first(first(first(n, W, "sdtPr"), W, "docPartObj"), W, "docPartGallery")) == "Table of Contents"]
    if len(galleries) != 1 or has_field(package.document, "TOC"):
        return False
    gallery = galleries[0]
    pos = blocks.index(gallery)
    if not pos or not safe_toc_header(blocks[pos-1]) or gallery in protected_front(body):
        return False

    def plain(n, permitted):
        return n is not None and all(c.namespaceURI == W and c.localName in permitted for c in children(n))

    def number(n):
        return first(first(n, W, "pPr"), W, "numPr")

    props = first(gallery, W, "sdtPr")
    content = first(gallery, W, "sdtContent")
    if (not plain(gallery, {"sdtPr", "sdtEndPr", "sdtContent"}) or len(children(gallery, W, "sdtContent")) != 1
            or not plain(props, {"docPartObj", "id"}) or not plain(content, {"p"})
            or not 2 <= len(children(content)) <= 200):
        return False
    anchors = {}
    markers = package.document.getElementsByTagNameNS(W, "bookmarkStart")
    for marker in markers:
        anchors.setdefault(value(marker, "name"), []).append(marker.parentNode)
    locations = {n: i for i, n in enumerate(blocks)}
    groups = []
    for row in children(content):
        links = children(row, W, "hyperlink")
        if (not plain(row, {"pPr", "hyperlink"}) or len(links) != 1
                or not re.fullmatch(r"TOC[1-3]", paragraph_style(row))
                or not plain(first(row, W, "pPr"), {"pStyle", "numPr", "tabs", "spacing", "ind", "jc", "rPr"})
                or not plain(links[0], {"r"}) or links[0].hasAttributeNS(REL[:-1], "id")
                or any(not plain(r, {"rPr", "t", "tab"}) for r in children(links[0]))):
            return False
        anchor = value(links[0], "anchor")
        if not anchor or len(anchors.get(anchor, ())) != 1:
            return False
        if not groups or groups[-1][0] != anchor:
            groups.append((anchor, []))
        groups[-1][1].append((row, visible_text(links[0]).strip()))

    roles = named_roles(package)
    sequence, headings, plan = [], [], []
    cursor = pos
    for anchor, parts in groups:
        target = anchors[anchor][0]
        index = locations.get(target, -1)
        if not 1 <= len(parts) <= 2 or index <= cursor or index + len(parts) > len(blocks):
            return False
        last = re.fullmatch(r"(.+?)\t+([1-9][0-9]{0,3})", parts[-1][1])
        if not last:
            return False
        parts[-1] = (parts[-1][0], last[1])
        for offset, (row, label) in enumerate(parts):
            node = blocks[index + offset]
            permitted = {"pPr", "r"} if offset else {"pPr", "r", "bookmarkStart", "bookmarkEnd"}
            if (node.localName != "p" or paragraph_style(node) != "Heading1"
                    or not plain(node, permitted) or any(not plain(r, {"rPr", "t"}) for r in children(node, W, "r"))
                    or not plain(first(node, W, "pPr"), {"pStyle", "numPr", "tabs", "spacing", "ind", "jc", "rPr"})
                    or not label or " ".join(label.split()) != " ".join(text(node).split())
                    or re.match(r"\s*\d", label)
                    or (offset and (number(row) is not None or number(node) is not None))):
                return False
        role = classify(target, roles)[0]
        if number(parts[0][0]) is not None and number(target) is not None and role == "heading":
            sequence.append(number(parts[0][0]))
            headings.append(number(target))
            prefix = f"{len(sequence)}. "
        elif number(parts[0][0]) is None and number(target) is None and role == "unnumbered_heading":
            prefix = ""
        else:
            return False
        cursor = index + len(parts) - 1
        plan.append((target, blocks[cursor] if index < cursor else None, prefix, last[2]))
    verified = {node for entry in plan for node in entry[:2]}
    if (len(plan) < 2 or not _two_decimal_sequences(package, (sequence, headings))
            or any(classify(n, roles)[0] in {"heading", "unnumbered_heading", "appendix"}
                   and n not in verified for n in blocks[pos+1:])):
        return False

    # Keep authored bookmarks intact for other links, and use managed
    # bookmarks for the page cache. Retain the section terminator in place.
    names = {name.casefold() for name in anchors}
    index = max([int(value(m, "id")) for m in markers if value(m, "id").isdecimal()] + [-1]) + 1
    for i, (target, continuation, prefix, page) in enumerate(plan):
        if continuation is not None:
            target.appendChild(text_run(target, " "))
            for run in children(continuation, W, "r"):
                target.appendChild(run)
            body.removeChild(continuation)
        ensure(ensure(target, "pPr"), "outlineLvl", {"val": 0})
        while f"fk_toc_{index}" in names:
            index += 1
        name = f"fk_toc_{index}"
        before = next((n for n in children(target) if n.localName != "pPr"), None)
        target.insertBefore(element(target, "bookmarkStart", {"id": index, "name": name}), before)
        target.appendChild(element(target, "bookmarkEnd", {"id": index}))
        index += 1
        row = element(body, "p")
        body.insertBefore(row, gallery)
        pp = assign(row, "TOC1", keep_list=False)
        for key, flag in (("keepNext", 0), ("keepLines", 1), ("pageBreakBefore", 0), ("outlineLvl", 9)):
            ensure(pp, key, {"val": flag})
        if not i:
            outer = field_runs(row, f'TOC \\o "1-{depth}" \\h \\z \\u')
            for run in outer[:-1]:
                row.appendChild(run)
        link = element(row, "hyperlink", {"anchor": name, "history": 1})
        link.appendChild(text_run(link, prefix + text(target).strip()))
        row.appendChild(link)
        row.appendChild(tab_run(row))
        for run in field_runs(row, f"PAGEREF {name} \\h", page):
            row.appendChild(run)
    row.appendChild(outer[-1])
    body.removeChild(gallery)
    return True


def repair_managed_duplicate_heading_number(package, body):
    """Repair a legacy self-generated TOC when a literal M.1) became chapter M+1.

    A plain label is not sufficient. Require a complete, ordered managed TOC
    with one matching link and page field per target, and reconstruct the
    exact old decimal counter from our own numbering definition first.
    """
    from .analyze import visible_text
    from .references import replace_range, run_segment
    from .word import rel_part

    nodes = children(body)
    if not any(re.fullmatch(r'\d{1,3}\.1\) .+', text(n)) for n in nodes
               if n.localName == "p" and paragraph_style(n) == "Heading1"):
        return False
    codes = [x for x in field_instructions(package.document) if re.match(r'^\s*TOC\b', x, re.I)]
    if len(codes) != 1 or not re.fullmatch(r'\s*TOC\s+\\o\s+"1-[23]"\s+\\h\s+\\z\s+\\u\s*', codes[0]):
        return False
    start = next((i for i, n in enumerate(nodes) if n.localName == "p" and has_field(n, "TOC")), -1)
    cover = find_cover(body)
    if start <= 0 or (cover is not None and start <= cover[0]) or not safe_toc_header(nodes[start-1]):
        return False
    end = start
    while end < len(nodes) and re.fullmatch(r"TOC[12]", paragraph_style(nodes[end])):
        end += 1
    if end == start:
        return False

    outline = [n for n in nodes[end:] if n.localName == "p" and re.fullmatch(
        r"Heading[12]|FKUnnumbered|FKAppendix", paragraph_style(n))]
    if len(outline) != end-start or protected_front(body) & set(outline):
        return False
    if any(n.localName == "p" and re.fullmatch(r"Heading[3-9]", paragraph_style(n)) for n in nodes[end:]):
        return False

    anchors = {}
    for mark in package.document.getElementsByTagNameNS(W, "bookmarkStart"):
        anchors.setdefault(value(mark, "name"), []).append(mark)
    rows, numbered, first_chapter, child_count = [], [], 0, 0
    suspect = None
    for row, target in zip(nodes[start:end], outline):
        link_list = children(row, W, "hyperlink")
        if (len(link_list) != 1 or len(row.getElementsByTagNameNS(W, "hyperlink")) != 1
                or row.getElementsByTagNameNS(W, "sectPr") or
                len(row.getElementsByTagNameNS(W, "fldChar")) != (3 + 2*(row is nodes[start]) + (row is nodes[end-1]))):
            return False
        link = link_list[0]
        anchor = value(link, "anchor")
        if (not re.fullmatch(r"fk_toc_[0-9]+", anchor) or link.hasAttributeNS(REL[:-1], "id")
                or len(anchors.get(anchor, ())) != 1 or anchors[anchor][0].parentNode is not target
                or any(run_segment(r) is None for r in children(link))
                or not any(re.fullmatch(r'\s*PAGEREF\s+'+anchor+r'\s+\\h\s*', code)
                           for code in field_instructions(row))):
            return False
        level = 0
        target_props = first(target, W, "pPr")
        number = first(target_props, W, "numPr")
        label = visible_text(target).strip()
        match = re.fullmatch(r"Heading([12])", paragraph_style(target))
        if match:
            level = int(match[1])
            if (value(first(target_props, W, "outlineLvl")) != str(level-1)
                    or value(first(number, W, "ilvl")) != str(level-1)):
                return False
            numbered.append(number)
            literal = re.fullmatch(r"(\d{1,3})\.1\) (\D.+)", label)
            if literal:
                if suspect is not None or level != 1 or not first_chapter or child_count or literal[1] != str(first_chapter):
                    return False
                # Preserve the existing bookmark and the title runs. Allow
                # only direct text with the exact literal prefix at the start.
                if (text(target) != visible_text(target) or text(target) != label
                        or any(n.namespaceURI != W or (n.localName not in {"pPr", "bookmarkStart", "bookmarkEnd"}
                                                       and run_segment(n) is None) for n in children(target))):
                    return False
                prefix = literal[0][:-len(literal[2])]
                suspect = (target, prefix, literal[2])
            elif re.match(r"\d", label):
                return False
            if level == 1:
                first_chapter += 1
                child_count = 0
                expected = f"{first_chapter}. {label}"
            else:
                child_count += 1
                expected = f"{first_chapter}.{child_count}. {label}"
        else:
            if value(first(number, W, "numId")) not in {"", "0"}:
                return False
            expected = label
        if paragraph_style(row) != ("TOC2" if level == 2 else "TOC1") or text(link).strip() != expected:
            return False
        rows.append((row, link, target, level, label))

    if not suspect or not numbered:
        return False
    # Require a following sibling section under the wrongly created chapter.
    target, prefix, label = suspect
    changed = outline.index(target)
    if changed+1 >= len(rows) or rows[changed+1][3] != 2:
        return False
    part = rel_part(package, "numbering")
    if part is None:
        return False
    root = package.dom(part).documentElement
    ids = {value(first(n, W, "numId")) for n in numbered}
    if len(ids) != 1:
        return False
    ident = ids.pop()
    if set(numbered) != {n for n in package.document.getElementsByTagNameNS(W, "numPr")
                         if value(first(n, W, "numId")) == ident}:
        return False
    series = [n for n in children(root, W, "num") if value(n, "numId") == ident]
    if len(series) != 1 or len(children(series[0])) != 1:
        return False
    abstract = value(first(series[0], W, "abstractNumId"))
    definitions = [n for n in children(root, W, "abstractNum") if value(n, "abstractNumId") == abstract]
    if (len(definitions) != 1 or value(first(definitions[0], W, "name")) != "fkgost Headings"
            or value(first(definitions[0], W, "multiLevelType")) != "multilevel"):
        return False
    levels = children(definitions[0], W, "lvl")
    for i, fmt in ((0, "%1."), (1, "%1.%2.")):
        level = [n for n in levels if value(n, "ilvl") == str(i)]
        if len(level) != 1 or first(level[0], W, "lvlRestart") is not None or any(
                value(first(level[0], W, k)) != v for k, v in
                (("start", "1"), ("numFmt", "decimal"), ("lvlText", fmt), ("pStyle", f"Heading{i+1}"))):
            return False

    if not replace_range(target, 0, len(prefix), []):
        return False
    props = first(target, W, "pPr")
    ensure(props, "pStyle", {"val": "Heading2"})
    ensure(props, "outlineLvl", {"val": 1})
    ensure(first(props, W, "numPr"), "ilvl", {"val": 1})
    chapter, subsection = 0, 0
    for row, link, heading, level, title in rows:
        if heading is target:
            level, title = 2, label
            ensure(first(row, W, "pPr"), "pStyle", {"val": "TOC2"})
        if level == 1:
            chapter += 1
            subsection = 0
            desired = f"{chapter}. {title}"
        elif level == 2:
            subsection += 1
            desired = f"{chapter}.{subsection}. {title}"
        else:
            continue
        if text(link) != desired:
            for run in children(link, W, "r"):
                link.removeChild(run)
            link.appendChild(text_run(link, desired))
    return True
