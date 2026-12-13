"""Independent check of simple numeric table rows in actual PDF rendering.

This detects missing/clipped rows that XML integrity alone cannot detect.
Only single-line, numeric, unmerged body-table rows with >=3 numeric cells
are candidates. A miss is a review signal (wrapping/glyph extraction may
also explain it), not proof of deleted source content. No data are published.
"""
import argparse
import collections
import json
import re
import unicodedata
from pathlib import Path

NUMERIC = re.compile(r'[+−-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)(?:[eE][+−-]?\d+)?\Z')

def token(value):
    value = unicodedata.normalize('NFKC', value).strip().replace('−', '-').replace(',', '.')
    return value if NUMERIC.fullmatch(value) else None


def expected_rows(path):
    from engine_py.fkgost.opc import Package, W, children, first
    from engine_py.fkgost.analyze import text
    p = Package(Path(path).read_bytes()); body = first(p.document.documentElement,W,'body')
    result=collections.Counter(); skipped=0
    for table in children(body,W,'tbl'):
        for row in children(table,W,'tr'):
            cells=children(row,W,'tc')
            if any(cell.getElementsByTagNameNS(W,k) for cell in cells for k in ('vMerge','gridSpan','drawing','object','tbl','br')):
                skipped+=1;continue
            values=[text(cell).strip() for cell in cells]
            if any(len([p for p in children(c,W,'p') if text(p).strip()])>1 for c in cells):
                skipped+=1;continue
            values=[v for v in values if v]
            sig=tuple(token(v) for v in values)
            if len(sig)>=3 and all(sig):result[sig]+=1
            else:skipped+=1
    return result,skipped


def observed_rows(path):
    import fitz
    result=collections.Counter()
    with fitz.open(path) as document:
        for page in document:
            words=sorted(page.get_text('words'),key=lambda w:((w[1]+w[3])/2,w[0]))
            groups=[]
            for w in words:
                y=(w[1]+w[3])/2
                if y<30 or y>page.rect.height-30:continue
                if not groups or abs(y-groups[-1][0])>2:
                    groups.append((y,[w]))
                else:groups[-1][1].append(w)
            for _,items in groups:
                vals=tuple(token(w[4]) for w in sorted(items,key=lambda w:w[0]))
                if len(vals)>=3 and all(vals):result[vals]+=1
    return result


def measure(docx,pdf):
    expected,skipped=expected_rows(docx);observed=observed_rows(pdf)
    missing=expected-observed
    return {'id':Path(docx).stem,'eligible_rows':sum(expected.values()),'matched_rows':sum((expected&observed).values()),'unmatched_rows':sum(missing.values()),'other_rows_not_checked':skipped}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('docx_dir',type=Path);p.add_argument('pdf_dir',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
    root=Path(__file__).resolve().parents[1];out=a.output.resolve()
    if root==out or root in out.parents:p.error('Write private audit outside project')
    files=sorted(a.docx_dir.glob('*.docx'))
    if not files:p.error('No DOCX inputs')
    missing=[f.stem for f in files if not (a.pdf_dir/(f.stem+'.pdf')).is_file()]
    if missing:p.error('Missing PDF render(s): '+', '.join(missing))
    rows=[measure(f,a.pdf_dir/(f.stem+'.pdf')) for f in files]
    out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps(rows,ensure_ascii=False,indent=2));return int(any(x['unmatched_rows'] for x in rows))

if __name__=='__main__':raise SystemExit(main())
