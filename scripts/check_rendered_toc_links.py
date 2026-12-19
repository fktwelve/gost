"""Independent PDF render check: compare visible TOC numbers with link destinations.
Requires PyMuPDF. Specify physical TOC page range (1-indexed); no inferred offset.
This does not certify Word pagination or the nonlinked rows; expected count is mandatory.
"""
import argparse,json,re
import fitz

def check(path,start,end,expected):
    found=[]
    with fitz.open(path) as d:
        if start<1 or end<start or end>len(d):raise ValueError('Invalid TOC pages')
        for i in range(start-1,end):
            p=d[i]
            links=[l for l in p.get_links() if l.get('kind')==fitz.LINK_GOTO and l.get('page',-1)>=0]
            for b in p.get_text('dict')['blocks']:
                for line in b.get('lines',[]):
                    raw=''.join(s['text'] for s in line['spans']).strip()
                    # Dot-leader rows identify the visible page label. The
                    # hyperlink may cover the heading, number, or both.
                    m=re.fullmatch(r'(.+?)[.\u2026]{2,}\s*(\d+)',raw)
                    if not m:continue
                    r=fitz.Rect(line['bbox']);dest=set()
                    for l in links:
                        q=fitz.Rect(l['from']); overlap=r & q
                        if overlap.height>=min(r.height,q.height)*.5 and overlap.width>1:
                            dest.add(l['page']+1)
                    found.append({'toc_page':i+1,'displayed':int(m[2]),'destination':next(iter(dest)) if len(dest)==1 else None,'link_destinations':sorted(dest)})
    return {'status':'PASS' if len(found)==expected and all(x['displayed']==x['destination'] for x in found) else 'REVIEW','expected_numeric_links':expected,'observed':len(found),'rows':found,'scope':'LibreOffice PDF physical destinations; single-line leader rows; not Microsoft Word'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf');p.add_argument('--start',type=int,required=True);p.add_argument('--end',type=int,required=True);p.add_argument('--expected',type=int,required=True);a=p.parse_args()
    r=check(a.pdf,a.start,a.end,a.expected);print(json.dumps(r,ensure_ascii=False,indent=2));return int(r['status']!='PASS')
if __name__=='__main__':raise SystemExit(main())
