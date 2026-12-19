"""OOXML chapter starts and real, single-spaced subsection separators."""
from .analyze import find_cover, named_roles, paragraph_style, protected_front, visible_text
from .fields import has_field
from .opc import W, children, first
from .strict import direct_run_format, empty
from .word import element, ensure, rel_part, remove, save, value


def _previous_element(node):
    previous = node.previousSibling
    while previous is not None and previous.nodeType != previous.ELEMENT_NODE:
        previous = previous.previousSibling
    return previous

def _manual_break(node):
    return any(value(n, 'type') in {'page', 'column'} for n in node.getElementsByTagNameNS(W, 'br'))


def _plain_separator(node):
    return (node.namespaceURI, node.localName) == (W, 'p') and empty(node) and not _manual_break(node)


def enforce_chapter_flow(pkg, profile):
    body = first(pkg.document.documentElement, W, 'body')
    blocks = children(body)
    front = protected_front(body)
    cover = find_cover(body)
    if cover:
        front.update(blocks[:cover[0]+1])
    roles = named_roles(pkg)
    styles_part = rel_part(pkg, 'styles')
    styles = pkg.dom(styles_part).documentElement if styles_part else None
    blank_ids = [value(s, 'styleId') for s in children(styles, W, 'style')
                 if value(s, 'type') == 'paragraph' and value(s, 'styleId').endswith('FKBlank')
                 and value(first(s, W, 'name')) in {'Пустой абзац', 'fkgost – Пустой абзац'}] if styles else []
    prefix = 'FK_R6_' if protected_front(body) else ''
    blank_id = next((sid for sid in blank_ids if sid == prefix+'FKBlank'
                     or (prefix and sid.endswith(prefix+'FKBlank'))),
                    blank_ids[0] if blank_ids else 'FKBlank')
    for node in blocks:
        if node in front or (node.namespaceURI, node.localName) != (W, 'p'):
            continue
        style = paragraph_style(node)
        level = roles.get(style)
        if not level or not visible_text(node).strip() or has_field(node, 'TOC') or has_field(node, 'PAGEREF'):
            continue
        pp = ensure(node, 'pPr')
        ensure(pp, 'pageBreakBefore', {'val': int(level == 1)})
        if level == 1:
            continue
        gap = _previous_element(node)
        if level == 2:
            # A chapter heading and its first, directly adjacent subsection
            # form one heading block. Empty lines alone are not intervening
            # content; deliberate page/column breaks and section anchors are.
            spacers = []
            prior = gap
            while prior is not None and prior not in front and _plain_separator(prior):
                spacers.append(prior)
                prior = _previous_element(prior)
            if (prior is not None and prior not in front
                    and (prior.namespaceURI, prior.localName) == (W, 'p')
                    and roles.get(paragraph_style(prior)) == 1
                    and visible_text(prior).strip()
                    and not has_field(prior, 'TOC') and not has_field(prior, 'PAGEREF')):
                for spacer in spacers:
                    body.removeChild(spacer)
                continue
        has_manual_break = gap is not None and _manual_break(gap)
        if gap is None or gap in front or not empty(gap) or has_manual_break:
            gap = element(body, 'p')
            body.insertBefore(gap, node)
        props = ensure(gap, 'pPr')
        remove(props, 'spacing', 'ind', 'contextualSpacing', 'numPr', 'outlineLvl', 'tabs')
        ensure(props, 'pStyle', {'val': blank_id})
        ensure(props, 'spacing', {'before': 0, 'after': 0, 'line': 240, 'lineRule': 'auto',
                                  'beforeAutospacing': 0, 'afterAutospacing': 0})
        ensure(props, 'ind', {'left': 0, 'right': 0, 'firstLine': 0})
        for name,val in (('keepNext', 1), ('keepLines', 0), ('pageBreakBefore', 0),
                         ('widowControl', 0), ('adjustRightInd', 0), ('snapToGrid', 0), ('contextualSpacing', 0)):
            ensure(props, name, {'val': val})
        direct_run_format(ensure(props, 'rPr'), profile)
    save(pkg, pkg.main, pkg.document)
