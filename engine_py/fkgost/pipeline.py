"""Analyze, format and audit a DOCX entirely in memory."""
import hashlib
import re

from .analyze import analyze_package, paragraph_style, text
from .bibliography import PREFIX, apply_bibliography, bibliography_review, locate_entries, review_entry
from .fields import has_field
from .integrity import table_semantics, require_text, validate
from .objects import add_missing_chart_captions, add_missing_table_captions, comparison_table_titles, fit_captioned_pairs, apply_objects, object_spacing, round_table_values, rounded_table_number
from .opc import W, Package, PackageError, children, first
from .references import apply_references, map_references, number_display_equations, plain_paragraph, public_links
from .styles import apply_styles
from .title import add_title, add_blank_title, find_cover, format_existing_cover, normalize_institution, pagination, update_title_year
from .toc import add_toc, request_update, compact_layout_gaps, normalize_toc_runs, plain_native_toc_plan


def analyze(source, profile=None, *, package=None):
    package = package or Package(source)
    result = analyze_package(package)
    body = first(package.document.documentElement, W, "body")
    result["source_digest"] = hashlib.sha256(source).hexdigest()
    result["links"] = public_links(map_references(package, profile))
    result["bibliography"] = bibliography_review(package)
    cover = find_cover(body)
    from .analyze import protected_front, suspected_cover
    result["cover_state"] = "present" if cover else ("uncertain" if protected_front(body) or suspected_cover(body) else "absent")
    result["existing_cover"] = None if cover is None else {
        "last_block": cover[0], "city_line": text(cover[1]),
        "preview": [text(node)[:160] for node in children(body)[:cover[0] + 1]],
    }
    return result


def style_text_changes(paragraphs, expected, nodes, blocks, overrides):
    prefixes = {}
    for block, node in zip(blocks, nodes):
        if node not in expected:
            continue
        if overrides.get(str(block["id"]), {}).get("kind", block["kind"]) != "heading":
            continue
        original = expected[node]
        prefix = re.match(r"^\s*\d{1,3}(?:\.\d{1,3})*[.)]?\s+(?=\S)", original)
        if prefix and text(node) != original:
            expected[node] = original[prefix.end():]
            prefixes[node] = prefix.end()
    require_text(paragraphs, expected)
    return prefixes


def reference_text_changes(plan, expected):
    targets, references, _ = plan
    lookup = {(item.kind, item.old): item for item in targets if item.bookmark}
    edits = {}
    for item in lookup.values():
        edits.setdefault(item.node, []).append((item.start, item.end, item.number))
    for item in references:
        target = lookup.get((item.kind, item.old))
        if target:
            edits.setdefault(item.node, []).append((item.number_start, item.number_end, target.number))
    for node, changes in edits.items():
        original = expected[node]
        for start, end, number in sorted(changes, reverse=True):
            original = original[:start] + number + original[end:]
        expected[node] = original


def format_docx(source, profile, options=None, recognition=None, package=None, *, defer_figure_pairs=False):
    result, _ = format_checked(source, profile, options, recognition, package,
                               defer_figure_pairs=defer_figure_pairs)
    return result


def format_checked(source, profile, options=None, recognition=None, package=None, *, defer_figure_pairs=False):
    """Return the validated, re-opened output for the subsequent layout pass."""
    options = options or {}
    package = package or Package(source)
    digest = options.get("source_digest")
    if digest and digest != hashlib.sha256(source).hexdigest():
        raise PackageError("Документ изменился. Повторите анализ.")
    # Word proofing and cached page-break markers are disposable layout metadata.
    for tag in ("proofErr", "lastRenderedPageBreak"):
        for marker in list(package.document.getElementsByTagNameNS(W, tag)):
            marker.parentNode.removeChild(marker)
    body = first(package.document.documentElement, W, "body")
    nodes = children(body)
    native_cache = plain_native_toc_plan(package, body) if options.get("toc", True) else ()
    paragraphs = list(package.document.getElementsByTagNameNS(W, "p"))
    expected = {node: text(node) for node in paragraphs}
    analysis = recognition if recognition is not None else analyze_package(package)
    if (recognition is not None and recognition.get("source_digest") != hashlib.sha256(source).hexdigest()) or len(analysis["blocks"]) != len(nodes):
        raise PackageError("Карта структуры не соответствует документу.")
    analysis = dict(analysis, blocks=[dict(b) for b in analysis["blocks"]])
    references = map_references(package, profile)
    bibliography = locate_entries(package)
    for index in bibliography:
        analysis["blocks"][index]["kind"] = "bibliography"
    overrides = options.get("overrides", {})
    allowed_roles = {"heading", "paragraph", "list", "unnumbered_heading", "appendix"}
    for ident, override in overrides.items():
        if (not ident.isdecimal() or int(ident) >= len(nodes) or override.get("kind") not in allowed_roles
                or type(override.get("level", 1)) is not int or not 1 <= override.get("level", 1) <= 9
                or analysis["blocks"][int(ident)]["kind"] not in
                {"heading", "candidate_heading", "paragraph", "list", "unnumbered_heading", "appendix"}):
            raise PackageError("Произвольное изменение класса этого блока не поддерживается.")
    managed_figures = {
        n for n in nodes
        if n.localName == "p" and re.fullmatch(r"(?:FK_)*FKFigure", paragraph_style(n))
    }
    source_titles = comparison_table_titles(nodes, analysis['blocks'], overrides) if options.get('tables', True) else {}
    ids = apply_styles(package, profile, analysis, overrides, options.get("drawings", True))
    prefixes = style_text_changes(paragraphs, expected, nodes, analysis["blocks"], overrides)
    entries = set(bibliography.values())
    references[1][:] = [item for item in references[1] if item.node not in entries]
    for item in references[1]:
        shift = prefixes.get(item.node, 0)
        item.label_start -= shift
        item.number_start -= shift
        item.number_end -= shift
        item.end -= shift
    enabled = {kind for kind in ("tables", "drawings") if options.get(kind, True)}
    if "drawings" in enabled:
        expected.update(add_missing_chart_captions(package, ids, references, options.get("references", True)))
    if enabled:
        apply_objects(package, profile, ids, enabled, managed_figures=managed_figures)
    require_text(paragraphs, expected)
    if "tables" in enabled and options.get("round_table_values", True):
        permitted = {para: rounded_table_number(expected[para])
                     for cell in package.document.getElementsByTagNameNS(W, "tc")
                     for para in children(cell, W, "p") if para in expected and plain_paragraph(para)}
        permitted = {para: result for para, result in permitted.items() if expected[para] != result}
        if round_table_values(package, profile) != permitted:
            raise PackageError("Непредусмотренное изменение чисел таблиц.")
        expected.update(permitted)
        require_text(paragraphs, expected)
    expected_tables = table_semantics(package.document)
    if "tables" in enabled:
        expected.update(add_missing_table_captions(package, ids, references, options.get("references", True),
                                                   source_titles=source_titles,
                                                   placeholders=options.get('table_title_placeholders',False)))
    if options.get("references", True):
        apply_references(package, ids, references)
        reference_text_changes(references, expected)
        for node, suffix in number_display_equations(package, ids).items():
            expected[node] += suffix
    object_spacing(package, ids, enabled)
    require_text(paragraphs, expected)
    if options.get("bibliography", True):
        approvals = options.get("bibliography_approvals", {})
        for index, node in bibliography.items():
            if not plain_paragraph(node):
                continue
            original = expected[node]
            if str(index) in approvals:
                original = review_entry(original, approvals[str(index)])["proposed"]
            expected[node] = PREFIX.sub("", original, count=1)
        apply_bibliography(package, ids, bibliography, approvals, profile["first_line_twips"])
    require_text(paragraphs, expected)

    if options.get("legacy_title_placeholders",False):expected.update(normalize_institution(package))
    format_existing_cover(package, ids)
    web_contents = options.get("web_title_contract", False) and options.get("toc", True)
    cover = (add_blank_title(package, ids, page_break=not web_contents) if options.get("blank_title")
             else add_title(package, ids, options.get("title")))
    if options.get("title_year"):
        change = update_title_year(package, options["title_year"])
        if change:
            node, start, end = change
            expected[node] = expected[node][:start] + options["title_year"] + expected[node][end:]
    pagination(package, ids, cover, profile)
    require_text(paragraphs, expected)
    rebuilt_toc = False
    if options.get("toc", True):
        depth = options.get("toc_depth", profile["toc_depth"])
        if type(depth) is not int or depth not in {2, 3}:
            raise PackageError("Допустимая глубина содержания: 2 или 3 уровня.")
        header_changes = {}
        rebuilt_toc = add_toc(package, ids, depth, header_changes=header_changes, native_cache=native_cache,
                              show_empty_header=web_contents)
        expected.update(header_changes)
    else:
        request_update(package)
    if not rebuilt_toc:
        require_text(paragraphs, expected)
    normalize_toc_runs(package, ids, profile["object_width_twips"])
    compact_layout_gaps(package)
    if "drawings" in enabled and not defer_figure_pairs:
        fit_captioned_pairs(package, profile)
    output = package.write()
    checked = Package(output)
    audit = validate(source, checked, {"expected_text": text(package.document), "expected_tables": expected_tables, "rebuilt_toc": bool(rebuilt_toc)})
    if audit["status"] != "PASS":
        codes = ", ".join(item["rule_id"] for item in audit["checks"])
        raise PackageError("DOCX не прошёл контроль целостности (" + codes + ").")
    return {"bytes": output, "audit": audit, "warnings": list(dict.fromkeys(package.warnings)),
            "field_update_state": "pending_word", "has_toc": has_field(package.document, "TOC")}, checked
