"""Namespace-aware helpers for editing Word parts without rebuilding the package."""
import posixpath

from .opc import PKG, REL, W, children, first, rel_path, safe_xml

XMLNS = "http://www.w3.org/2000/xmlns/"
XML = "http://www.w3.org/XML/1998/namespace"
PREFIXES = {W: "w", REL[:-1]: "r"}

ORDERS = {
    "lvl": "start numFmt lvlRestart pStyle isLgl suff lvlText lvlPicBulletId legacy lvlJc pPr rPr",
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers "
           "pBdr shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE "
           "autoSpaceDN bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents "
           "suppressOverlap jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint "
           "noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u "
           "effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath rPrChange",
    "sectPr": "headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc pgBorders "
              "lnNumType pgNumType cols formProt vAlign noEndnote titlePg textDirection bidi "
              "rtlGutter docGrid printerSettings sectPrChange",
    "tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize "
             "tblW jc tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook "
             "tblCaption tblDescription tblPrChange",
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection "
            "tcFitText vAlign hideMark headers cellIns cellDel cellMerge tcPrChange",
    "style": "name aliases basedOn next link autoRedefine hidden uiPriority semiHidden unhideWhenUsed "
             "qFormat locked personal personalCompose personalReply rsid pPr rPr tblPr trPr tcPr tblStylePr",
}


def qualified(node, ns, name, prefix=None):
    if ns == XML:
        return "xml:" + name
    prefix = prefix or PREFIXES[ns]
    root = node.ownerDocument.documentElement
    base = prefix
    index = 1
    while root.hasAttribute("xmlns:" + prefix) and root.getAttribute("xmlns:" + prefix) != ns:
        prefix = base + str(index)
        index += 1
    if not root.hasAttribute("xmlns:" + prefix):
        root.setAttributeNS(XMLNS, "xmlns:" + prefix, ns)
    return prefix + ":" + name


def attr(node, name, value, ns=W, prefix=None):
    node.setAttributeNS(ns, qualified(node, ns, name, prefix), str(value))


def element(parent, name, attrs=None, *, ns=W, prefix=None):
    result = parent.ownerDocument.createElementNS(ns, qualified(parent, ns, name, prefix))
    for key, value in (attrs or {}).items():
        attr(result, key, value, ns, prefix)
    return result


def insert(parent, child):
    tag = child.localName
    if (parent.localName, tag) in {("p", "pPr"), ("r", "rPr"), ("tbl", "tblPr"), ("tc", "tcPr"),
                                 ("tr", "trPr")}:
        return parent.insertBefore(child, parent.firstChild)
    order = ORDERS.get(parent.localName, "").split()
    if tag in order:
        index = order.index(tag)
        for sibling in children(parent, child.namespaceURI):
            if sibling.localName in order and order.index(sibling.localName) > index:
                return parent.insertBefore(child, sibling)
    return parent.appendChild(child)


def ensure(parent, name, attrs=None):
    item = first(parent, W, name)
    if item is None:
        item = insert(parent, element(parent, name))
    for key, value in (attrs or {}).items():
        attr(item, key, value)
    return item


def remove(parent, *names):
    for item in children(parent, W):
        if item.localName in names:
            parent.removeChild(item).unlink()


def value(node, name="val"):
    return node.getAttributeNS(W, name) if node else ""


def rel_part(package, kind):
    return next((target for rel_kind, target, external in package.rels.get(package.main, {}).values()
                 if rel_kind == REL + kind and not external), None)


def numbered_paragraph_styles(package):
    """Map paragraph style IDs to inherited nonzero numIds, never guessed by name."""
    path = rel_part(package, "styles")
    if not path:
        return {}
    parents, resolved = {}, {}
    for style in children(package.dom(path).documentElement, W, "style"):
        ident = value(style, "styleId")
        if not ident or value(style, "type") != "paragraph":
            continue
        num = first(first(first(style, W, "pPr"), W, "numPr"), W, "numId")
        if num is not None:
            raw = value(num)
            resolved[ident] = raw.lstrip("0") if raw.isascii() and raw.isdecimal() else ""
        else:
            parents[ident] = value(first(style, W, "basedOn"))
    for origin in parents:
        chain, current = set(), origin
        while current in parents and current not in resolved and current not in chain:
            chain.add(current)
            current = parents[current]
        for ident in chain:
            resolved[ident] = resolved.get(current, "")
    return {k: num for k, num in resolved.items() if num}


def save(package, path, dom):
    package.xml[path] = dom
    package.changed[path] = dom


def related_xml(package, kind, mime, root_name, filename=None):
    path = rel_part(package, kind)
    if path:
        return path, package.dom(path)
    path, _ = add_related_xml(package, kind, mime, root_name, filename)
    return path, package.dom(path)


def add_related_xml(package, kind, mime, root_name, filename=None):
    folder = posixpath.dirname(package.main)
    base = filename or kind
    path = posixpath.join(folder, base + ".xml")
    index = 1
    while path in package.parts or path in package.changed:
        index += 1
        path = posixpath.join(folder, f"{base}{index}.xml")
    dom = safe_xml(f'<w:{root_name} xmlns:w="{W}"/>'.encode())
    save(package, path, dom)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml." + mime + "+xml"
    types = "[Content_Types].xml"
    manifest = package.dom(types)
    prefix = manifest.documentElement.prefix
    override = manifest.createElementNS(PKG + "content-types", f"{prefix}:Override" if prefix else "Override")
    override.setAttribute("PartName", "/" + path)
    override.setAttribute("ContentType", mime)
    manifest.documentElement.appendChild(override)
    save(package, types, manifest)

    links_path = rel_path(package.main)
    if links_path in package.parts or links_path in package.changed:
        links = package.dom(links_path)
    else:
        links = safe_xml(f'<Relationships xmlns="{PKG}relationships"/>'.encode())
    ids = package.rels.setdefault(package.main, {})
    index = 1
    while f"rId{index}" in ids:
        index += 1
    ident = f"rId{index}"
    prefix = links.documentElement.prefix
    relation = links.createElementNS(PKG + "relationships", f"{prefix}:Relationship" if prefix else "Relationship")
    relation.setAttribute("Id", ident)
    relation.setAttribute("Type", REL + kind)
    relation.setAttribute("Target", posixpath.relpath(path, folder or "."))
    links.documentElement.appendChild(relation)
    ids[ident] = (REL + kind, path, False)
    save(package, links_path, links)
    return path, ident
