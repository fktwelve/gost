"""Constrained, explicit author edits to unresolved top-level table captions."""
from hashlib import sha256
import re
import unicodedata

from .analyze import paragraph_style, visible_text
from .fields import text_run
from .opc import Package, PackageError, W, children, first
from .word import save

SLOT = '[Название таблицы]'
LABEL = re.compile(r'(Таблица\s+((?:[А-ЯЁA-Z]\.)?[0-9]{1,5}(?:[.-][0-9]{1,5})*[А-ЯЁа-яёA-Za-z]?))(\s*[–—.:-])?(\s*\[Название таблицы\])?')
LIMIT = 50
STALE = 'Документ или параметры изменились. Оформите документ заново, затем добавьте названия таблиц.'
INVALID = 'Название таблицы должно быть одной строкой до 250 символов. Не добавляйте номер или заглушку.'


def _slots(doc):
    blocks = children(first(doc.document.documentElement, W, 'body'))
    for i, p in enumerate(blocks[:-1]):
        if not (p.namespaceURI == W and p.localName == 'p'
                and paragraph_style(p).endswith('FKTableCaption')):
            continue
        label = LABEL.fullmatch(visible_text(p).strip())
        if not label:
            continue
        table = blocks[i+1]
        if (table.namespaceURI, table.localName) != (W, 'tbl'):
            continue
        # Do not edit complex/nested caption XML, or touch numbers, fields,
        # bookmarked spans, hidden text or characters spread across runs.
        runs = children(p, W, 'r')
        if not runs or any(n.namespaceURI != W or n.localName not in
                           {'pPr', 'r', 'bookmarkStart', 'bookmarkEnd'} for n in children(p)):
            continue
        if any(c.namespaceURI != W or c.localName not in
               {'rPr', 't', 'fldChar', 'instrText'} for r in runs for c in children(r)):
            continue
        if any(p.getElementsByTagNameNS(W, tag) for tag in ('vanish', 'webHidden', 'delText')):
            continue
        last = children(p)[-1]
        target = None
        if label[4]:
            ts = children(last, W, 't') if last == runs[-1] else []
            if (len(ts) != 1 or len(ts[0].childNodes) != 1
                    or ts[0].firstChild.nodeType != ts[0].TEXT_NODE
                    or not ts[0].firstChild.data.endswith(SLOT)):
                continue
            target = ts[0].firstChild
        row = first(table, W, 'tr')
        preview = ' · '.join(' '.join(visible_text(cell).split())[:45]
                             for cell in children(row, W, 'tc')[:3]) if row is not None else ''
        yield i, p, label, target, preview


def pending(data):
    doc = Package(data)
    slots = list(_slots(doc))[:LIMIT]
    return ({'digest': sha256(data).hexdigest(),
             'slots': [{'id': i, 'number': label[2], 'preview': preview}
                       for i, _, label, _, preview in slots]} if slots else None)


def apply(data, request):
    if (type(request) is not dict or request.get('digest') != sha256(data).hexdigest()
            or type(request.get('titles')) is not dict or not 1 <= len(request['titles']) <= LIMIT):
        raise PackageError(STALE)
    doc = Package(data)
    slots = {str(i): (p, label, target) for i, p, label, target, _ in list(_slots(doc))[:LIMIT]}
    approved = {}
    undo = []
    baseline = doc.document.toxml()
    for key, title in request['titles'].items():
        if key not in slots:
            raise PackageError(STALE)
        if (type(title) is not str or len(title) > 250 or not title.strip()
                or not any(c.isalnum() for c in title)
                or any(unicodedata.category(c) in {'Cc','Cf','Cs','Zl','Zp'} for c in title)
                or SLOT.casefold() in title.casefold()
                or re.match(r'^таблица\s+[0-9]', title.strip(), re.I)):
            raise PackageError(INVALID)
        title = ' '.join(title.split()).replace('—','–')
        p, label, target = slots[key]
        if target is not None:
            undo.append((target, target.data))
            target.data = target.data[:-len(SLOT)] + title
        else:
            rhs = (' ' if label[3] else ' – ') + title
            run = text_run(p, rhs)
            p.appendChild(run)
            undo.append((run, None))
        approved[int(key)] = (label[2], visible_text(p).strip())
    save(doc, doc.main, doc.document)
    edited = doc.write()
    audited = Package(edited)
    # Verify the exported ZIP, then independently undo the exact approved
    # suffixes in its XML. No other word/field/drawing or part may change.
    original = Package(data)
    if {k:v for k,v in original.parts.items() if k != original.main} != {
            k:v for k,v in audited.parts.items() if k != audited.main}:
        raise PackageError('Проверка правок подписей не прошла. Исходный файл не изменён.')
    final_blocks = children(first(audited.document.documentElement, W, 'body'))
    for (i, (_, expected)), (entry, old) in zip(approved.items(), undo):
        final = final_blocks[i]
        if visible_text(final).strip() != expected:
            raise PackageError('Не удалось подтвердить название таблицы в готовом файле.')
        last_run = children(final, W, 'r')[-1]
        if old is None:
            if entry.toxml() != last_run.toxml():
                raise PackageError('Не удалось подтвердить формат названия таблицы.')
            final.removeChild(last_run)
        else:
            leaf = first(last_run, W, 't').firstChild
            if leaf.data != entry.data:
                raise PackageError('Не удалось подтвердить точный текст названия таблицы.')
            leaf.data = old
    if audited.document.toxml() != baseline:
        raise PackageError('Проверка правок подписей не прошла. Исходный файл не изменён.')
    return edited, approved
