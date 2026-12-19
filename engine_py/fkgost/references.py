"""Map supported numbered objects before editing and generate SEQ/REF fields."""
from collections import Counter
from dataclasses import dataclass
import re

from .analyze import classify, figure_prose, named_roles, paragraph_style, text
from .fields import field_runs, has_field, text_run
from .opc import M, W, children, first
from .styles import assign
from .word import element, ensure, save, value

NUMBER = r"(?:[А-ЯЁA-Z]\.)?\d{1,5}"
# Literal identifiers can be richer than Word's integer SEQ. Never take
# only the first component as a target or turn its suffix into a title.
LITERAL_ID = r"(?:[А-ЯЁA-Z]\.|[IVXLCDM]+[-–.])?\d+(?:[.-]\d+)*(?:[А-ЯЁA-Z]\b)?"
COMPOUND_MENTION = re.compile(
    r"(?<!\w)(таблиц(?:а|е|у|ы|ей)|рисун(?:ок|ке|ка|ку|ком))\s+"
    r"(?:№\s*)?\(?(?:[А-ЯЁA-Z]\.)?\d+(?:[.-]\d|[А-ЯЁA-Z]\b)", re.I)
CAPTION = re.compile(r"^\s*(Таблица|Рисунок)\s+(" + NUMBER + r")(?![.-]\d)(?=\s|[-–—.:]|$)", re.I)
EQUATION = re.compile(r"^\s*\((" + NUMBER + r")\)\s*$", re.I)
REFERENCE = re.compile(
    r"(?<!\w)(таблиц(?:а|е|у|ы|ей)|рисун(?:ок|ке|ка|ку|ком)|формул(?:а|е|у|ы|ой))"
    r"([ \u00a0]+)(?:\((" + NUMBER + r")\)|(" + NUMBER + r")(?![.-]\d))(?!\w)", re.I
)
APPENDIX = re.compile(r"^\s*Приложение\s+([А-ЯЁA-Z])\s*$", re.I)
SECTION = {"table": "Table", "figure": "Figure", "equation": "Equation"}


def family(word):
    normalized = word.casefold()
    if normalized.startswith("таблиц"):
        return "table"
    if normalized.startswith("рисун"):
        return "figure"
    return "equation"


@dataclass
class Target:
    node: object
    kind: str
    old: str
    start: int
    end: int
    scope: str
    label_start: int
    number: str = ""
    bookmark: str = ""
    sequence: str = ""


@dataclass
class Reference:
    node: object
    kind: str
    old: str
    label_start: int
    number_start: int
    number_end: int
    end: int


def run_segment(run):
    if (run.namespaceURI, run.localName) != (W, "r"):
        return None
    content = children(run, W, "t")
    if len(content) != 1 or any((item.namespaceURI, item.localName) not in {(W, "rPr"), (W, "t")}
                                for item in children(run)):
        return None
    return content[0]


def plain_paragraph(node, formula=False):
    for item in children(node):
        kind = (item.namespaceURI, item.localName)
        if kind == (W, "pPr"):
            continue
        if formula and kind in {(M, "oMath"), (M, "oMathPara")}:
            continue
        if run_segment(item) is None:
            return False
    return True


def segment_text(segment):
    return "".join(item.data for item in segment.childNodes if item.nodeType == item.TEXT_NODE)


def trimmed_run(run, content):
    clone = run.cloneNode(True)
    segment = run_segment(clone)
    for child in list(segment.childNodes):
        segment.removeChild(child).unlink()
    segment.appendChild(clone.ownerDocument.createTextNode(content))
    from .word import XML, attr
    if content != content.strip():
        attr(segment, "space", "preserve", XML)
    return clone


def replace_range(node, start, end, new_runs):
    matches = []
    position = 0
    for run in children(node, W, "r"):
        segment = run_segment(run)
        if segment is None:
            continue
        content = segment_text(segment)
        next_position = position + len(content)
        if position < end and start < next_position:
            matches.append((run, content[max(0, start - position):max(0, end - position)],
                            content[:max(0, start - position)], content[max(0, end - position):]))
        position = next_position
    if not matches or sum(len(match[1]) for match in matches) != end - start:
        return False
    first_run, _, prefix, _ = matches[0]
    last_run, _, _, suffix = matches[-1]
    if prefix:
        node.insertBefore(trimmed_run(first_run, prefix), first_run)
    for run in new_runs:
        node.insertBefore(run, first_run)
    if suffix:
        node.insertBefore(trimmed_run(last_run, suffix), last_run.nextSibling)
    for run, *_ in matches:
        node.removeChild(run).unlink()
    return True


def map_references(package, profile=None):
    from .toc import compact_blank
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    roles = named_roles(package)
    kinds = [classify(node, roles)[0] for node in blocks]
    targets = []
    references = []
    blocked = set()
    provisional_tables = set()
    scope = ""
    for index, (node, kind) in enumerate(zip(blocks, kinds)):
        if (node.namespaceURI, node.localName) != (W, "p"):
            continue
        content = text(node)
        appendix = APPENDIX.fullmatch(content)
        if appendix:
            scope = appendix.group(1).upper()
        # No automatic sequence for a family with chapter-scoped labels,
        # ranges or letter suffixes. Other object families stay independent.
        for mention in COMPOUND_MENTION.finditer(content):
            blocked.add(family(mention[1]))
        if (caption := CAPTION.match(content)) is not None and not figure_prose(content):
            category = family(caption.group(1))
            # Previously exported placeholders can already carry a number
            # mentioned in the source. Never turn that coincidence into a REF.
            if category == "table" and re.fullmatch(r"\s*[–—-]\s*\[Название таблицы\]\s*", content[caption.end():]):
                provisional_tables.add(caption.group(2).upper())
            step = 1 if category == "table" else -1
            near = index + step
            # Several empty layout paragraphs are harmless; an explicit
            # page/section break, a field or an anchored paragraph is not.
            while 0 <= near < len(kinds) and kinds[near] == "blank" and compact_blank(blocks[near]):
                near += step
            expected = {"table"} if category == "table" else {"picture", "chart"}
            if (not has_field(node, "SEQ") and 0 <= near < len(kinds) and kinds[near] in expected
                    and plain_paragraph(node)):
                targets.append(Target(node, category, caption.group(2).upper(), *caption.span(2), scope, caption.start(1)))
            else:
                blocked.add(category)
            continue
        if re.fullmatch(r'\s*—\s+\d{1,5}\s*', content) and node.getElementsByTagNameNS(M, 'oMath'):
            # No proof that this is a label: do not renumber other expressions across it.
            blocked.add("equation")
        if kind == "math":
            match = EQUATION.fullmatch(content)
            if match and not has_field(node, "SEQ"):
                if plain_paragraph(node, formula=True):
                    targets.append(Target(node, "equation", match.group(1).upper(), *match.span(1), scope, match.start(1)))
                else:
                    blocked.add("equation")
            elif has_field(node, "SEQ"):
                blocked.add("equation")
            continue
        # Never turn the exact layout label we just generated into a
        # cross-reference on a later pass. Author paragraphs keep their path.
        if content.startswith("Продолжение таблицы "):
            from .continuations import generated_continuation
            if generated_continuation(blocks, index, profile):
                continue
        for match in REFERENCE.finditer(content):
            category = family(match.group(1))
            group = 3 if match.group(3) is not None else 4
            if plain_paragraph(node):
                references.append(Reference(node, category, match.group(group).upper(),
                                            match.start(1), *match.span(group), match.end()))
            elif not has_field(node, "REF"):
                blocked.add(category)
    if any(r.kind == "table" and r.old in provisional_tables for r in references):
        blocked.add("table")
    # A layout break may have prevented SEQ on first export and then been
    # compacted. Do not change a managed, continuous 1..n series to А.1 on
    # reimport when the appendix figure already has a literal body reference.
    figures = [t for t in targets if t.kind == 'figure']
    mentioned = {r.old for r in references if r.kind == 'figure'}
    if (len(figures) > 1 and not any(t.scope for t in figures[:-1]) and figures[-1].scope
            and figures[-1].old in mentioned
            and all(t.old == str(i) and paragraph_style(t.node).endswith('FKFigureCaption')
                    for i, t in enumerate(figures, 1))):
        blocked.add('figure')
    return targets, references, blocked


def append_bookmarked(parent, target, bookmark_id):
    start = element(parent, "bookmarkStart", {"id": bookmark_id, "name": target.bookmark})
    end = element(parent, "bookmarkEnd", {"id": bookmark_id})
    prefix, dot, integer = target.number.rpartition(".")
    content = [start]
    if dot:
        content.append(text_run(parent, prefix + dot))
    content.extend(field_runs(parent, "SEQ " + target.sequence + r" \* ARABIC", integer))
    content.append(end)
    return content


def formula_tabs(node):
    inline_math = first(node, M, "oMath")
    if not inline_math:
        return
    before = element(node, "r")
    before.appendChild(element(before, "tab"))
    node.insertBefore(before, inline_math)
    run = element(node, "r")
    run.appendChild(element(run, "tab"))
    node.insertBefore(run, inline_math.nextSibling)


def main_sequence_count(field_codes):
    return sum(code.split()[:2] == ['SEQ', 'FKEquation'] for code in field_codes)


def main_equation_offsets(package):
    # Explicit targets are processed before automatic unnumbered displays.
    # Account for the intervening fields now so stored results agree with
    # their eventual document-order SEQ and REF values, even before Word opens.
    from .fields import field_instructions
    body = first(package.document.documentElement, W, "body")
    offsets = {}
    count = 0
    for node in children(body, W, "p"):
        offsets[node] = count
        if has_field(node, "SEQ"):
            count += main_sequence_count(field_instructions(node))
        elif not text(node).strip() and plain_paragraph(node, formula=True):
            count += len(children(node, M, "oMath"))
            count += sum(len(children(wrapper, M, "oMath")) for wrapper in children(node, M, "oMathPara"))
    return offsets


def number_display_equations(package, ids):
    """Add right-aligned native fields to standalone OMML only."""
    from .fields import field_instructions
    body = first(package.document.documentElement, W, "body")
    changes = {}
    number = 0
    existing = [int(value(node, "id")) for node in package.document.getElementsByTagNameNS(W, "bookmarkStart")
                if value(node, "id").isdigit()]
    bookmark_id = max(existing, default=-1) + 1
    for node in children(body, W, "p"):
        expressions = children(node, M, "oMath")
        wrappers = children(node, M, "oMathPara")
        if not expressions and not wrappers:
            continue
        if has_field(node, "SEQ"):
            number += main_sequence_count(field_instructions(node))
            continue
        if text(node).strip() or not plain_paragraph(node, formula=True):
            continue
        for wrapper in wrappers:
            for expression in children(wrapper, M, "oMath"):
                node.insertBefore(expression, wrapper)
            node.removeChild(wrapper)
        expressions = children(node, M, "oMath")
        if not expressions:
            continue
        formula_tabs(node)
        # With more than one inline expression the right tab follows the last expression.
        if len(expressions) > 1:
            tab = expressions[0].nextSibling
            node.insertBefore(tab, expressions[-1].nextSibling)
        assign(node, ids["FKEquation"], keep_list=False)
        node.appendChild(text_run(node, "("))
        values = []
        for index in range(len(expressions)):
            if index:
                node.appendChild(text_run(node, ", "))
            number += 1
            values.append(str(number))
            target = Target(node, "equation", "", 0, 0, "", 0, str(number),
                            f"fk_display_{bookmark_id}", "FKEquation")
            for run in append_bookmarked(node, target, bookmark_id):
                node.appendChild(run)
            bookmark_id += 1
        node.appendChild(text_run(node, ")"))
        changes[node] = "(" + ", ".join(values) + ")"
    return changes


def apply_references(package, ids, plan):
    targets, references, blocked = plan
    blocked = set(blocked)
    key_counts = Counter((target.kind, target.old) for target in targets)
    missing = {reference.kind for reference in references if key_counts[reference.kind, reference.old] != 1}
    duplicated = {kind for (kind, _number), count in key_counts.items() if count > 1}
    if missing or duplicated or any(target.kind in blocked for target in targets):
        package.warnings.append("ambiguous_references_preserved")
    blocked |= missing | duplicated
    contexts = {}
    next_id = max([int(value(node, "id")) for node in package.document.getElementsByTagNameNS(W, "bookmarkStart")
                   if value(node, "id").isdigit()] + [-1]) + 1
    names = {value(node, "name").casefold() for node in package.document.getElementsByTagNameNS(W, "bookmarkStart")}
    counters = Counter()
    offsets = main_equation_offsets(package) if any(t.kind == "equation" and not t.scope for t in targets) else {}
    for target in targets:
        if target.kind in blocked:
            continue
        key = (target.kind, target.scope)
        counters[key] += 1
        sequence = "FK" + SECTION[target.kind]
        if target.scope:
            sequence += "App" + str(ord(target.scope))
        target.sequence = sequence
        offset = offsets.get(target.node, 0) if target.kind == "equation" and not target.scope else 0
        target.number = (target.scope + "." if target.scope else "") + str(counters[key] + offset)
        while f"fk_{sequence}_{next_id}".casefold() in names:
            next_id += 1
        target.bookmark = f"fk_{sequence}_{next_id}"
        original = text(target.node)
        if target.kind == "equation":
            replacement = append_bookmarked(target.node, target, next_id)
            replace_range(target.node, target.start, target.end, replacement)
            formula_tabs(target.node)
            assign(target.node, ids["FKEquation"], keep_list=False)
        else:
            replacement = [text_run(target.node, original[target.label_start:target.start], ids["FKCaptionLabel"])]
            number = append_bookmarked(target.node, target, next_id)
            for run in number:
                if run.localName == "r":
                    ensure(ensure(run, "rPr"), "rStyle", {"val": ids["FKCaptionLabel"]})
            replace_range(target.node, target.label_start, target.end, replacement + number)
            style = "FKTableCaption" if target.kind == "table" else "FKFigureCaption"
            assign(target.node, ids[style], keep_list=False)
        names.add(target.bookmark.casefold())
        next_id += 1
        contexts[target.kind, target.old] = target

    for reference in reversed(references):
        target = contexts.get((reference.kind, reference.old))
        original = text(reference.node)
        style = ids["FKFormulaRef" if reference.kind == "equation" else
                    "FKCaptionLabel" if reference.kind == "table" else "FKCrossRef"]
        start = reference.label_start
        if not target:
            if reference.kind in {"equation", "table"}:
                replace_range(reference.node, start, reference.end,
                              [text_run(reference.node, original[start:reference.end], style)])
            continue
        before = text_run(reference.node, original[start:reference.number_start], style)
        fields = field_runs(reference.node, f"REF {target.bookmark}" + r" \h \* CHARFORMAT", target.number, style=style)
        suffix = original[reference.number_end:reference.end]
        result = [before, *fields, *([text_run(reference.node, suffix, style)] if suffix else [])]
        replace_range(reference.node, start, reference.end, result)
    save(package, package.main, package.document)
    return len(contexts)


def public_links(plan):
    targets, references, blocked = plan
    counts = Counter((target.kind, target.old) for target in targets)
    return [{"kind": item.kind, "number": item.old,
             "state": "mapped" if counts[item.kind, item.old] == 1 and item.kind not in blocked else "review"}
            for item in references]
