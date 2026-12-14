"""Offline extended PDF → formatted DOCX with an explicit review-copy mode."""
import argparse
import json
import os
from pathlib import Path
import tempfile


def deliver_new(dst, payload):
    """Make the complete download visible once, without overwriting anything."""
    part = None
    try:
        with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as file:
            part = Path(file.name)
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.link(part, dst)
    finally:
        if part is not None:
            part.unlink(missing_ok=True)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--review-copy', action='store_true',
                     help='Save an explicitly unverified copy for manual source comparison.')
    a = cli.parse_args(argv)
    if a.source.suffix.lower() != '.pdf' or a.output.suffix.lower() != '.docx':
        cli.error('На входе нужен .pdf, на выходе .docx.')
    try:
        if os.path.lexists(a.output):
            raise FileExistsError
        from .pdf_import import MAX_INPUT, convert
        from .pdf_audit_next import import_evidence
        from .process import process
        with a.source.open('rb') as f:
            source = f.read(MAX_INPUT + 1)
        if not source.startswith(b'%PDF-'):
            raise ValueError('Файл не является PDF.')
        native, spans = convert(source,delivery=True)
        proof = import_evidence(source, native, spans)
        result = {k: proof[k] for k in ('review_pages', 'raster_pages', 'pages')}
        if proof.get('attachments_not_transferred'):
            result.update(attachments_not_transferred=proof['attachments_not_transferred'],
                          attachment_warning='Вложения PDF не переносятся в Word. Сохраните исходный PDF.')
        links=[{'page':p['page'],'count':p['internal_links_unverified']}
               for p in spans if p.get('internal_links_unverified')]
        if links:
            result.update(internal_links_unverified=links,
                          link_warning='Проверьте внутренние ссылки: в Word переходы PDF могут отсутствовать или измениться.')
        margins=[p['page'] for p in spans if p.get('preserved_footer_candidate')]
        if margins:
            result.update(unverified_margin_numbers=margins,
                          margin_warning='Нижние числа сохранены в тексте. Сверьте с исходником: это могут быть номера страниц.')
        result.update(layout_verified=False, output_written=False)
        if proof['raster_pages']:
            result.update(status='UNSUPPORTED', message='Есть страницы без надёжного редактируемого содержимого. DOCX не создан.')
        elif proof['status']=='REVIEW' and not a.review_copy:
            what='Проверьте перечисленные страницы.' if proof['review_pages'] else 'Проверьте вложения PDF.'
            result.update(status='REVIEW_REQUIRED', message=what+' Для сверки можно создать черновик с --review-copy.')
        else:
            formatted, warnings = process(native, blank_title=True)
            if margins:
                from .pdf_margin_proof import require_stable_draft
                require_stable_draft(source,native,spans,formatted)
                result['margin_render']='LibreOffice: unchanged existing page pixels at 144 dpi'
            deliver_new(a.output, formatted)
            result.update(status='REVIEW_COPY' if proof['status']=='REVIEW' else 'TEXT_MATCH_LAYOUT_UNVERIFIED',
                          output_written=True, format_warnings=warnings)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result['output_written'] else 2
    except FileExistsError:
        cli.exit(2, 'Выходной файл уже существует. Ничего не перезаписано.\n')
    except ModuleNotFoundError as e:
        if e.name not in ('fitz','docx','pymupdf','PIL'):raise
        cli.exit(2, 'Не установлены модули для PDF. Выполните «Включить импорт PDF.command».\n')
    except OSError:
        cli.exit(2, 'Не удалось прочитать PDF или сохранить DOCX в выбранную папку.\n')
    except (ValueError, RuntimeError) as e:
        cli.exit(2, f'Не удалось сформировать DOCX: {e.args[0] if type(e) is ValueError and e.args else "содержимое PDF не поддерживается"}.\n')


if __name__ == '__main__':
    raise SystemExit(main())
