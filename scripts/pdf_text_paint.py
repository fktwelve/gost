"""One-way visibility veto for offline PDF import; not a layout certificate."""
from math import isfinite

import fitz


def _image_extent(page, area):
    # get_bboxlog() can include a nonpainted strip below a clipped chart.
    # Only use a smaller box with the project's *pixel-proved* caption
    # clipping path. Reconstruct the text directly, not from import hints.
    if (area.width*3+2)*(area.height*3+2) > 1_800_000:
        return area
    try:
        from .pdf_picture_clip import _bottom
    except ImportError:
        from pdf_picture_clip import _bottom
    image = {'box': list(area)}
    raw = page.get_text('dict', flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES)
    paragraphs = [{'box': line['bbox'], 'kind': 'paragraph',
                   'text': ''.join(s['text'] for s in line['spans'])}
                  for b in raw['blocks'] for line in b.get('lines', [])]
    end = _bottom(page, image, [image, *paragraphs])
    return fitz.Rect(area.x0, area.y0, area.x1, end) if end is not None else area


def unverified_text_paint(page, traces=None):
    """A later painted region can hide an otherwise extractable sign or digit.

    Inspect original PDF operation order, before table recovery or OMML. A
    background drawn first is not an overlay. Intersections are conservative:
    a complex path, mask or clipped image can have a larger extent than its ink.
    No characters, colors or values are guessed. Absence of a hit says nothing
    about clipping, blends, outlines, white-on-white text or overall layout.
    """
    try:
        log = page.get_bboxlog()
        paints = []
        for i, (op, bounds) in enumerate(log):
            if op not in ('fill-path', 'fill-image', 'fill-shade'):
                continue
            if len(paints) >= 4096 or not all(map(isfinite, bounds)):
                return True
            paints.append((i, fitz.Rect(bounds)))
        if not paints:
            return False

        # Use MuPDF's display-list indices, not PDF block / reading order.
        # Avoid an unbounded glyph x graphic cross-product on dense files.
        budget = 1_000_000
        checked_images = {}
        for span in page.get_texttrace() if traces is None else traces:
            seq = span['seqno']
            if (not 0 <= seq < len(log)
                    or log[seq][0] not in ('fill-text', 'stroke-text', 'ignore-text')):
                return True
            if seq > paints[-1][0]:
                continue
            if not all(map(isfinite, span['bbox'])):
                return True
            line = fitz.Rect(span['bbox'])
            for index, area in reversed(paints):
                if index <= seq:
                    break
                budget -= 1
                if budget < 0:
                    return True
                if not area.intersects(line):
                    continue
                if log[index][0] == 'fill-image':
                    if index not in checked_images:
                        if len(checked_images) >= 10:
                            return True
                        checked_images[index] = _image_extent(page, area)
                    area = checked_images[index]
                    if not area.intersects(line):
                        continue
                budget -= len(span['chars'])
                if budget < 0:
                    return True
                for code, _, _, box in span['chars']:
                    if not chr(code).isspace() and (
                            not all(map(isfinite, box)) or area.intersects(fitz.Rect(box))):
                        return True
        return False
    except (AttributeError, IndexError, KeyError, TypeError, RuntimeError, OverflowError, ValueError):
        # No delivery when the display list cannot be correlated with glyphs.
        return True
