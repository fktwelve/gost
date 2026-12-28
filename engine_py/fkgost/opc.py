"""Validated, in-memory access to Office Open XML packages."""
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy
from dataclasses import dataclass
from io import BytesIO
import posixpath
import re
from urllib.parse import unquote, urlsplit
from xml.dom import minidom
from xml.parsers import expat
from zlib import error as ZlibError
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

MIB = 1024 * 1024
PKG = "http://schemas.openxmlformats.org/package/2006/"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
WORD_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


class PackageError(ValueError):
    """Invalid or unsupported input, safe to show to the user."""


@dataclass(frozen=True)
class Limits:
    archive: int = 20 * MIB
    expanded: int = 100 * MIB
    entries: int = 5000
    member: int = 40 * MIB
    xml: int = 20 * MIB
    ratio: int = 250
    depth: int = 128
    nodes: int = 300_000


def children(node, ns=None, name=None):
    return [child for child in node.childNodes if child.nodeType == child.ELEMENT_NODE
            and (ns is None or child.namespaceURI == ns)
            and (name is None or child.localName == name)]


def first(node, ns, name):
    if node is None:
        return None
    for child in node.childNodes:
        if child.nodeType == child.ELEMENT_NODE and (ns is None or child.namespaceURI == ns) and (name is None or child.localName == name):
            return child
    return None


_job_xml = ContextVar("fkgost_job_xml", default=None)
_job_parts = ContextVar("fkgost_job_parts", default=None)


@contextmanager
def xml_job():
    """Share immutable data only within a single synchronous analysis or export."""
    cache = {}
    token = _job_xml.set(cache)
    parts = {}
    parts_token = _job_parts.set(parts)
    try:
        yield
    finally:
        cache.clear()
        _job_xml.reset(token)
        parts.clear()
        _job_parts.reset(parts_token)


def xml_memo(data, limits, purpose, read):
    """Bounded, exact-byte memoization; never share DOMs, audits or failures."""
    cache = _job_xml.get()
    if (cache is None or type(data) is not bytes or type(limits) is not Limits
            or not 65536 <= len(data) <= MIB):
        return read()
    key = (data, limits, purpose)
    if key in cache:
        return cache[key]
    result = read()
    if len(cache) < 8:
        cache[key] = result
    return result


def _validate_xml(data, limits, check_fields=False):
    return xml_memo(data, limits, ("validate", check_fields),
                    lambda: _parse_checked_xml(data, limits, check_fields))


def _parse_checked_xml(data, limits, check_fields):
    """Validate untrusted XML without building a disposable DOM for unrelated parts."""
    if len(data) > limits.xml:
        raise PackageError("Слишком большой XML внутри документа.")
    parser = expat.ParserCreate(namespace_separator=" ")
    depth = count = 0
    fields=[]; instruction=None; instruction_depth=0
    def check(code):
        if ACTIVE_FIELD.match(code):
            raise PackageError("DOCX содержит поле Word с подключением к внешнему источнику.")
    def start(name, attributes):
        nonlocal depth, count, instruction, instruction_depth
        depth += 1
        count += 1 + len(attributes)
        if depth > limits.depth or count > limits.nodes:
            raise PackageError("Превышен лимит сложности XML.")
        if not check_fields or not name.startswith(W+' '):return
        local=name[len(W)+1:]
        if local in {'mailMerge','altChunk'}:
            raise PackageError("Документы с подключаемым содержимым Word не поддерживаются.")
        if local=='fldSimple':check(attributes.get(W+' instr',''))
        elif local=='fldChar':
            kind=attributes.get(W+' fldCharType','')
            if kind=='begin':fields.append([])
            elif kind in {'separate','end'} and fields:
                check(''.join(fields[-1]))
                if kind=='end':fields.pop()
                else:fields[-1].clear()
        elif local=='instrText':instruction=[];instruction_depth=depth
    def data_part(value):
        if instruction is not None:instruction.append(value)
    def end(name):
        nonlocal depth, instruction
        if check_fields and instruction is not None and depth==instruction_depth:
            code=''.join(instruction)
            if fields:fields[-1].append(code)
            else:check(code)
            instruction=None
        depth-=1
    def forbidden(*_args):
        raise PackageError("DTD и внешние сущности в XML не поддерживаются.")
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    if check_fields:parser.CharacterDataHandler=data_part
    parser.StartDoctypeDeclHandler = forbidden
    parser.EntityDeclHandler = forbidden
    parser.ExternalEntityRefHandler = forbidden
    try:
        parser.Parse(data, True)
        for partial in fields:check(''.join(partial))
    except expat.ExpatError as exc:
        raise PackageError("Одна из XML-частей документа повреждена.") from exc


def safe_xml(data, limits=Limits()):
    _validate_xml(data,limits)
    return minidom.parseString(data)


def file_name(name):
    decoded = unquote(name)
    if (not decoded or decoded.startswith("/") or "\\" in decoded or ":" in decoded
            or any(ord(char) < 32 for char in decoded)
            or any(piece in {"", ".", ".."} for piece in decoded.rstrip("/").split("/"))):
        raise PackageError("Недопустимый путь внутри DOCX.")
    return decoded


def rel_path(source):
    if not source:
        return "_rels/.rels"
    folder, base = posixpath.split(source)
    return posixpath.join(folder, "_rels", base + ".rels")


def rel_source(path):
    if path == "_rels/.rels":
        return ""
    folder, name = posixpath.split(path)
    if posixpath.basename(folder) != "_rels" or name == ".rels":
        raise PackageError("Некорректное расположение связей в DOCX.")
    return posixpath.join(posixpath.dirname(folder), name[:-5])


def target_path(source, target):
    try:
        uri = urlsplit(target)
    except ValueError as exc:
        raise PackageError("Некорректный адрес связи внутри DOCX.") from exc
    if uri.scheme or uri.netloc or uri.query:
        raise PackageError("Некорректный адрес внутренней связи DOCX.")
    path = unquote(uri.path)
    joined = path[1:] if path.startswith("/") else posixpath.join(posixpath.dirname(source), path)
    result = posixpath.normpath(joined) if path else source
    return file_name(result)


ACTIVE_FIELD = re.compile(r"^\s*(?:DDE(?:AUTO)?|INCLUDETEXT|INCLUDEPICTURE|LINK|DATABASE|IMPORT|RD)\b", re.I)


def reject_active_fields(dom):
    def check(instruction):
        if ACTIVE_FIELD.match(instruction):
            raise PackageError("DOCX содержит поле Word с подключением к внешнему источнику.")

    stack = []
    # In CPython/Pyodide minidom parses Element without populating its
    # localName slot. Each lookup then raises AttributeError internally and
    # re-splits its QName. Store exactly that public value once, sharing only
    # short names within this document and never reusing nodes across jobs.
    cache_names = "_localName" in getattr(minidom.Element, "__slots__", ())
    local_names = {}
    for node in dom.getElementsByTagNameNS(W, "*"):
        if cache_names and len(local_names) < 512 and len(node.tagName) <= 128:
            node._localName = local_names.setdefault(node.tagName, node.localName)
        if node.localName in {"mailMerge", "altChunk"}:
            raise PackageError("Документы с подключаемым содержимым Word не поддерживаются.")
        if node.localName == "fldSimple":
            check(node.getAttributeNS(W, "instr"))
        elif node.localName == "fldChar":
            kind = node.getAttributeNS(W, "fldCharType")
            if kind == "begin":
                stack.append([])
            elif kind in {"separate", "end"} and stack:
                check("".join(stack[-1]))
                if kind == "end":
                    stack.pop()
                else:
                    stack[-1].clear()
        elif node.localName == "instrText":
            fragment = "".join(child.data for child in node.childNodes if child.nodeType == child.TEXT_NODE)
            if stack:
                stack[-1].append(fragment)
            else:
                check(fragment)
    for partial in stack:
        check("".join(partial))


class Package:
    def __init__(self, source, limits=Limits()):
        if len(source) > limits.archive:
            raise PackageError("Размер DOCX превышает 20 МиБ.")
        self.parts = {}
        self.info = {}
        self.names = {}
        self.changed = {}
        self.xml = {}
        self.types = {}
        self.rels = {}
        self.warnings = []
        self.limits = limits
        self._zip(source)
        self._read_types()
        self._read_relationships()
        main = [target for kind, target, external in self.rels.get("", {}).values()
                if kind == REL + "officeDocument" and not external]
        if len(main) != 1 or self.content_type(main[0]) != WORD_MAIN:
            raise PackageError("Поддерживаются обычные документы Word .docx.")
        self.main = main[0]
        self.document = self.dom(self.main)
        root = self.document.documentElement
        if (root.namespaceURI, root.localName) != (W, "document") or first(root, W, "body") is None:
            raise PackageError("В документе Word отсутствует основной текст.")
        reject_active_fields(self.document)
        for path in self.parts:
            content_type = self.content_type(path)
            if path not in self.xml and (path.lower().endswith(".xml") or content_type.endswith("+xml")):
                _validate_xml(self.parts[path], limits, "wordprocessingml" in content_type)

    def _zip(self, source):
        total = 0
        names = set()
        try:
            with ZipFile(BytesIO(source)) as archive:
                if len(archive.infolist()) > self.limits.entries:
                    raise PackageError("Слишком много частей внутри DOCX.")
                self.comment = archive.comment
                for item in archive.infolist():
                    name = file_name(item.orig_filename)
                    key = name.casefold().rstrip("/")
                    if key in names:
                        raise PackageError("В DOCX есть дублирующиеся пути.")
                    names.add(key)
                    self.names[name] = item.filename
                    if item.flag_bits & 1 or item.compress_type not in {ZIP_DEFLATED, ZIP_STORED}:
                        raise PackageError("Шифрование или метод сжатия DOCX не поддерживаются.")
                    if item.file_size > self.limits.member or item.file_size > max(1, item.compress_size) * self.limits.ratio:
                        raise PackageError("Одна из частей DOCX превышает лимит распаковки.")
                    if total + item.file_size > self.limits.expanded:
                        raise PackageError("Исчерпан лимит распаковки DOCX.")
                    with archive.open(item) as stream:
                        payload = stream.read(item.file_size + 1)
                    if len(payload) != item.file_size:
                        raise PackageError("Неверный размер части DOCX.")
                    total += len(payload)
                    # Each archive is still read and CRC-checked. Keep only one copy
                    # of identical large parts across the independent audit passes.
                    shared = _job_parts.get()
                    if shared is not None and len(payload) >= 256 * 1024:
                        previous = shared.get(item.filename)
                        if previous == payload:
                            payload = previous
                        elif previous is None and sum(map(len, shared.values())) + len(payload) <= 20 * MIB:
                            shared[item.filename] = payload
                    self.parts[item.filename] = payload
                    self.info[item.filename] = item
        except (BadZipFile, EOFError, OSError, RuntimeError, ZlibError) as exc:
            raise PackageError("Не удалось прочитать ZIP-пакет DOCX.") from exc

    def dom(self, path):
        if path not in self.xml:
            self.xml[path] = safe_xml(self.parts[path], self.limits)
        return self.xml[path]

    def _read_types(self):
        manifest = "[Content_Types].xml"
        if manifest not in self.parts:
            raise PackageError("В DOCX отсутствует список типов частей.")
        root = self.dom(manifest).documentElement
        if (root.namespaceURI, root.localName) != (PKG + "content-types", "Types"):
            raise PackageError("Некорректный список типов частей DOCX.")
        defaults = {}
        overrides = {}
        for element in children(root, root.namespaceURI):
            if element.localName == "Default":
                key = element.getAttribute("Extension").lower()
                mapping = defaults
            elif element.localName == "Override":
                key = file_name(element.getAttribute("PartName").removeprefix("/"))
                mapping = overrides
            else:
                continue
            content_type = element.getAttribute("ContentType")
            if not key or not content_type or key in mapping:
                raise PackageError("Неоднозначный тип части в DOCX.")
            mapping[key] = content_type
        for path in self.parts:
            if path == manifest or path.endswith("/"):
                continue
            suffix = path.rsplit(".", 1)[-1].lower()
            content_type = overrides.get(unquote(path), defaults.get(suffix, ""))
            if not content_type:
                raise PackageError("В DOCX есть часть без объявленного типа.")
            if any(word in (path + " " + content_type).lower()
                   for word in ("macroenabled", "vbaproject", "digital-signature", "_xmlsignatures/")):
                raise PackageError("Подписанные DOCX и документы с макросами не обрабатываются.")
            self.types[path] = content_type

    def content_type(self, path):
        return self.types.get(path, "")

    def dormant_spreadsheet_link(self, source, ident, kind, uri):
        if (kind != REL + "oleObject" or uri.scheme.lower() != "file"
                or not unquote(uri.path).lower().endswith(".xlsx")
                or not self.content_type(source).endswith(".chart+xml")):
            return False
        root = self.dom(source).documentElement
        for data in children(root, C, "externalData"):
            if data.getAttributeNS(REL[:-1], "id") == ident:
                auto = first(data, C, "autoUpdate")
                return auto is not None and auto.getAttribute("val") in {"0", "false"}
        return False

    def _read_relationships(self):
        for path in self.parts:
            if not path.endswith(".rels"):
                continue
            source = rel_source(path)
            if source and source not in self.parts:
                raise PackageError("Связи относятся к отсутствующей части DOCX.")
            root = self.dom(path).documentElement
            if (root.namespaceURI, root.localName) != (PKG + "relationships", "Relationships"):
                raise PackageError("Некорректный файл связей DOCX.")
            links = self.rels[source] = {}
            for element in children(root, root.namespaceURI, "Relationship"):
                ident = element.getAttribute("Id")
                kind = element.getAttribute("Type")
                target = element.getAttribute("Target")
                mode = element.getAttribute("TargetMode")
                if not ident or not kind or not target or ident in links or mode not in {"", "Internal", "External"}:
                    raise PackageError("Некорректная или повторная связь внутри DOCX.")
                external = mode == "External"
                if external:
                    try:
                        uri = urlsplit(target)
                        scheme = uri.scheme.lower()
                    except ValueError as exc:
                        raise PackageError("Некорректная внешняя ссылка.") from exc
                    if kind == REL + "hyperlink" and scheme in {"https", "http", "mailto"}:
                        warning = "external_hyperlinks"
                    elif self.dormant_spreadsheet_link(source, ident, kind, uri):
                        warning = "linked_workbook_preserved"
                    else:
                        raise PackageError("DOCX содержит неподдерживаемые внешние связи.")
                    if warning not in self.warnings:
                        self.warnings.append(warning)
                else:
                    target = target_path(source, target)
                    target = self.names.get(target, target)
                    if target not in self.parts:
                        raise PackageError("Внутренняя связь указывает на отсутствующую часть DOCX.")
                links[ident] = (kind, target, external)

    def write(self):
        output = BytesIO()
        with ZipFile(output, "w", ZIP_DEFLATED) as archive:
            archive.comment = self.comment
            for path, data in self.parts.items():
                archive.writestr(copy(self.info[path]), self.changed[path].toxml(encoding="UTF-8") if path in self.changed else data, compresslevel=1)
            for path, data in self.changed.items():
                if path not in self.parts:
                    info = ZipInfo(path)
                    info.compress_type = ZIP_DEFLATED
                    archive.writestr(info, data.toxml(encoding="UTF-8"), compresslevel=1)
        return output.getvalue()


def roundtrip(source):
    return Package(source).write()
