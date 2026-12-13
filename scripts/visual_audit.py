"""Independent diagnostic of rendered PDFs, never mutates the reports.

Usage: python scripts/visual_audit.py PRIVATE_RENDER_DIR PRIVATE_JSON
This tool identifies candidates for human review, not a proof of good layout.
Requires optional PyMuPDF. Keep the report outside the public repository.
"""
import argparse
import json
import re
from pathlib import Path


CITY = re.compile(r'^Москва\s*[,–-]?\s*(?:19|20|21)\d{2}\s*(?:г\.?)?$', re.I)


def measure(path):
    import fitz
    record = {'id': path.stem, 'pages': 0, 'very_sparse_pages': [],
              'blank_pages': [], 'city_only_pages': []}
    with fitz.open(path) as document:
        record['pages'] = len(document)
        for index, page in enumerate(document, 1):
            boxes, lines = [], []
            top, bottom = 30, page.rect.height - 30
            for block in page.get_text('dict')['blocks']:
                if block['type'] == 0:
                    for line in block['lines']:
                        text = ''.join(s['text'] for s in line['spans']).strip()
                        rect = fitz.Rect(line['bbox'])
                        if text and rect.y0 > top and rect.y1 < bottom:
                            boxes.append(rect)
                            lines.append(text)
                elif block['type'] == 1:
                    rect = fitz.Rect(block['bbox'])
                    if rect.y0 > top and rect.y1 < bottom:
                        boxes.append(rect)
            visual_count = len(boxes) - len(lines)
            for drawing in page.get_drawings():
                rect = drawing['rect']
                if rect.y0 > top and rect.y1 < bottom and rect.width > 2 and rect.height > 2:
                    boxes.append(rect)
                    visual_count += 1
            if not boxes:
                record['blank_pages'].append(index)
            elif max(r.y1 for r in boxes) - min(r.y0 for r in boxes) < .22 * (bottom - top):
                record['very_sparse_pages'].append(index)
            if visual_count == 0 and CITY.fullmatch(' '.join(lines)):
                record['city_only_pages'].append(index)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('inputs', type=Path)
    p.add_argument('output', type=Path)
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    output = a.output.resolve()
    if root == output or root in output.parents:
        p.error('Write private audit outside the project')
    files = sorted(a.inputs.glob('*.pdf'))
    if not files:
        p.error('No rendered PDFs')
    rows = [measure(path) for path in files]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(f'{len(rows)} PDFs / {sum(r["pages"] for r in rows)} pages; sparse pages are review candidates, not errors.')
    return int(any(r['blank_pages'] or any(p != 1 for p in r['city_only_pages']) for r in rows))


if __name__ == '__main__':
    raise SystemExit(main())
