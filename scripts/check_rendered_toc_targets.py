"""Supplementary rendered TOC target check, not a Word or release receipt.

Use: python -m scripts.check_rendered_toc_targets report.pdf --start 2 --end 2 --rows expected.json
Supply an independent ordered JSON array of [exact single-line label, physical
page] pairs, e.g. [["1. Введение", 3], ["1.1. Данные", 3]]. Never infer
expectations from the links being checked. An unresolved target means REVIEW.
"""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

import fitz

if __package__:
    from .check_rendered_toc_links import check as check_pages
else:
    from check_rendered_toc_links import check as check_pages


def _lines(page):
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"])
            yield " ".join(text.split()), fitz.Rect(line["bbox"]), line["dir"] == (1, 0)


def _touches(rect, link):
    box = fitz.Rect(link["from"])
    overlap = rect & box
    return overlap.width > 1 and overlap.height >= min(rect.height, box.height) * 0.5


def _points_to(link, number, bbox):
    point = link.get("to")
    if (link.get("kind") != fitz.LINK_GOTO or link.get("page") != number - 1
            or not isinstance(point, fitz.Point)
            or not all(math.isfinite(c) and c > 0 for c in point)):
        return False
    # Writer anchors can start just above/left of the glyph box. A page
    # destination alone, a different line or nearby blank space is not proof.
    return point in (bbox + (-1.5, -1.5, 1.5, 1.5))


def check_targets(path, start, end, rows):
    """Match every touching annotation to a unique exact heading and its coordinates."""
    if not isinstance(rows, list) or not rows or any(
        not isinstance(row, (list, tuple)) or len(row) != 2
        or not isinstance(row[0], str) or not row[0].strip()
        or type(row[1]) is not int or row[1] < 1 for row in rows
    ):
        raise ValueError("Expected a nonempty list of [label, physical page] pairs")
    path = Path(path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    baseline = check_pages(path, start, end, len(rows))
    issues = []
    observed = []
    if len({(" ".join(title.split()), number) for title, number in rows}) != len(rows):
        issues.append("duplicate_expected_target")
    if baseline["status"] != "PASS":
        issues.append("page_check")
    with fitz.open(path) as doc:
        for i in range(start - 1, end):
            page = doc[i]
            if page.rotation:
                issues.append("rotated_toc")
            links = page.get_links()
            uses = [0] * len(links)
            for text, rect, horizontal in sorted(_lines(page), key=lambda x: (x[1].y0, x[1].x0)):
                match = re.fullmatch(r"(.+?)[.\u2026]{2,}\s*(\d+)", text)
                if match:
                    hits = []
                    for n, link in enumerate(links):
                        if _touches(rect, link):
                            hits.append(link)
                            uses[n] += 1
                    observed.append((match[1].strip(), int(match[2]), horizontal, hits))
            if any(count != 1 for count in uses):
                issues.append("unassigned_or_spanning_annotation")
        if len(observed) != len(rows):
            issues.append("row_count")
        cache = {}
        for index, ((title, number), (label, printed, horizontal, hits)) in enumerate(
                zip(rows, observed), start=1):
            title = " ".join(title.split())
            if not horizontal or (label, printed) != (title, number):
                issues.append(f"{index}:unexpected_row")
                continue
            if number > len(doc) or start <= number <= end or doc[number - 1].rotation:
                issues.append(f"{index}:unsupported_target_page")
                continue
            if number not in cache:
                cache[number] = list(_lines(doc[number - 1]))
            matches = [(box, ok) for text, box, ok in cache[number] if text == title]
            if len(matches) != 1 or not matches[0][1]:
                issues.append(f"{index}:missing_or_ambiguous_heading")
            elif not hits or not all(_points_to(link, number, matches[0][0]) for link in hits):
                issues.append(f"{index}:target_position")
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        issues.append("render_changed")
    return {"scope": "single-line rendered headings; no native Word certification",
            "status": "REVIEW" if issues else "PASS", "render_sha256": digest,
            "page_status": baseline["status"], "expected": len(rows),
            "observed": len(observed), "issues": issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--rows", type=Path, required=True)
    args = parser.parse_args()
    rows = json.loads(args.rows.read_text(encoding="utf-8"))
    result = check_targets(args.pdf, args.start, args.end, rows)
    print(json.dumps(result, indent=2))
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
