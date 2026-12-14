"""Offline bibliographic templates using confirmed source metadata."""
from datetime import datetime
import re
from urllib.parse import urlsplit

from .analyze import classify, named_roles, text, bibliography_heading, BIBLIO_HEADINGS
from .fields import text_run
from .opc import PackageError, W, children, first
from .references import plain_paragraph, replace_range
from .styles import apply_number, assign, numbering
from .word import ensure, remove, save, value

HEADINGS = BIBLIO_HEADINGS
PREFIX = re.compile(r"^\s*(?:\d{1,4}[.)]|\[\d{1,4}\])\s+")
BOOK = ("title", "place", "publisher", "year")
REQUIRED = {
    "book": BOOK, "article": ("title", "journal", "year", "pages"),
    "conference": ("title", "journal", "year", "pages"),
    "thesis": ("title", "place", "year", "extent"),
    "standard": ("title", "designation", "year"),
    "act": ("title", "designation", "date"),
    "report": ("title", "year"),
    "web": ("title", "url", "accessed_at"),
    "foreign": BOOK,
}
FIELDS = {"authors", "title", "responsibility", "edition", "publisher", "place", "year", "extent",
          "journal", "volume", "issue", "pages", "doi", "url", "accessed_at", "designation",
          "date", "medium", "kind", "raw"}


def clean_fields(data):
    values = {}
    for key in FIELDS:
        item = data.get(key, "")
        if not isinstance(item, str) or len(item) > 4000 or any(ord(char) < 32 for char in item):
            raise PackageError("Поле библиографической записи имеет недопустимое значение.")
        values[key] = item.strip()
    return values


def locate_entries(package):
    body = first(package.document.documentElement, W, "body")
    roles = named_roles(package)
    entries = {}
    section = []
    active = False

    def marked(node):
        num = first(first(first(node, W, "pPr"), W, "numPr"), W, "numId")
        return bool(PREFIX.match(text(node)) or value(num) not in ("", "0"))

    def flush():
        # A numbered list may contain unnumbered continuation paragraphs (for
        # example, an author name wrapped into a separate PDF-imported block).
        # Never end the section there, nor invent a new source number for it.
        numbered = any(marked(node) for _, node in section)
        entries.update((i, node) for i, node in section if not numbered or marked(node))
        section.clear()

    for index, node in enumerate(children(body)):
        if (node.namespaceURI, node.localName) != (W, "p"):
            if node.localName != "sectPr":
                flush()
                active = False
            continue
        name = " ".join(text(node).casefold().split())
        if bibliography_heading(name):
            flush()
            active = True
        elif active:
            kind, _, _ = classify(node, roles)
            if kind in {"heading", "unnumbered_heading", "appendix", "toc"}:
                flush()
                active = False
            elif name:
                section.append((index, node))
    flush()
    return entries


def infer(raw):
    value = PREFIX.sub("", raw, count=1)
    if re.match(r"^ГОСТ\b", value, re.I):
        return "standard"
    if re.search(r"https?://", value, re.I):
        return "web"
    if "//" in value:
        return "article"
    return "unknown"


def review_entry(raw, metadata=None):
    if metadata is None:
        kind = infer(raw)
        return {"raw": raw, "type": kind, "proposed": raw, "confidence": "review",
                "missing": list(REQUIRED.get(kind, ("title",))), "provenance": {}}
    fields = clean_fields(metadata)
    kind = fields["kind"]
    if kind not in REQUIRED:
        raise PackageError("Выберите поддерживаемый тип библиографической записи.")
    absent = [key for key in REQUIRED[kind] if not fields[key]]
    if fields["url"]:
        try:
            url = urlsplit(fields["url"])
            if url.scheme not in {"https", "http"} or not url.netloc:
                absent.append("url")
        except ValueError:
            absent.append("url")
    if fields["accessed_at"]:
        try:
            datetime.strptime(fields["accessed_at"], "%d.%m.%Y")
        except ValueError:
            absent.append("accessed_at")
    if fields["doi"] and not re.fullmatch(r"10\.\d{4,9}/\S+", fields["doi"], re.I):
        absent.append("doi")
    if fields["year"] and not re.fullmatch(r"\d{4}", fields["year"]):
        absent.append("year")
    proposal = raw if absent else render_entry(kind, fields)
    return {"raw": raw, "type": kind, "proposed": proposal, "confidence": "verified_fields" if not absent else "review",
            "missing": list(dict.fromkeys(absent)), "provenance": {key: "user" for key, val in fields.items()
                                                                  if val and key not in {"raw", "kind"}}}


def render_entry(kind, fields):
    author, title = fields["authors"], fields["title"]
    head = (author.rstrip(".") + ". " if author else "") + title
    if fields["responsibility"]:
        head += " / " + fields["responsibility"]
    if kind in {"standard", "act"}:
        head = fields["designation"] + ". " + head
    segments = [head]
    if fields["medium"]:
        segments.append("Текст : " + fields["medium"])
    if kind in {"article", "conference"}:
        segments[-1] += " // " + fields["journal"]
    if fields["edition"]:
        segments.append(fields["edition"])
    if fields["date"]:
        segments.append(fields["date"])
    publisher = " : ".join(part for part in (fields["place"], fields["publisher"]) if part)
    publication = ", ".join(part for part in (publisher, fields["year"]) if part)
    if publication:
        segments.append(publication)
    for field, label in [
        ("volume", "Т. "), ("issue", "№ "), ("pages", "С. "), ("extent", ""),
        ("doi", "DOI: "),
    ]:
        if fields[field]:
            segments.append(label + fields[field])
    if fields["url"]:
        url = "URL: " + fields["url"]
        if fields["accessed_at"]:
            url += " (дата обращения: " + fields["accessed_at"] + ")"
        segments.append(url)
    return " — ".join(segments).rstrip(".") + "."


def bibliography_review(package, entries=None):
    entries = locate_entries(package) if entries is None else entries
    result = []
    raw_entries = [text(node) for node in entries.values()]
    normalized = [PREFIX.sub("", item).strip().casefold() for item in raw_entries]
    from collections import Counter
    duplicates = Counter(normalized)
    for (index, _node), raw, key in zip(entries.items(), raw_entries, normalized):
        item = review_entry(raw)
        result.append({"id": index, "possible_duplicate": duplicates[key] > 1, **item})
    return result


def apply_bibliography(package, ids, entries, approvals, indent=709):
    if not entries:
        return
    num = None
    for index, node in entries.items():
        raw = text(node)
        simple = plain_paragraph(node)
        props = assign(node, ids["FKBibliography"], keep_list=False, preserve_breaks=False)
        remove(props, "tabs", "rPr")
        ensure(props, "jc", {"val": "both"})
        ensure(props, "spacing", {"before": 0, "after": 0, "line": 360, "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
        ensure(props, "keepNext", {"val": 0})
        ensure(props, "pageBreakBefore", {"val": 0})
        approved = approvals.get(str(index))
        if approved and simple:
            proposed = review_entry(raw, approved)
            if proposed["missing"]:
                package.warnings.append("bibliography_missing_data")
            elif proposed["proposed"] != raw:
                replace_range(node, 0, len(raw), [text_run(node, proposed["proposed"])])
                raw = proposed["proposed"]
        prefix = PREFIX.match(raw)
        if prefix and simple:
            replace_range(node, 0, prefix.end(), [])
        elif prefix:
            # Keep an explicit complex label rather than producing a duplicate.
            package.warnings.append("bibliography_complex_number_preserved")
            ensure(props, "ind", {"left": 0, "right": 0, "firstLine": indent})
            continue
        if num is None:
            num = numbering(package, "fkgost Bibliography", 1)
        apply_number(props, num)
        ensure(props, "ind", {"left": 0, "right": 0, "firstLine": indent})
        for run in node.getElementsByTagNameNS(W, "r"):
            rpr = ensure(run, "rPr")
            remove(rpr, "rFonts", "sz", "szCs", "color")
    save(package, package.main, package.document)
