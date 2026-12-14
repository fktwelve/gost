"""Independent PDF render check: compare visible numeric internal links with destinations.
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
            for l in p.get_links():
                if l.get('kind')!=fitz.LINK_GOTO or l.get('page',-1)<0:continue
                raw=p.get_textbox(l['from']).strip();m=re.fullmatch(r'\d+',raw)
                if m:found.append({'toc_page':i+1,'displayed':int(raw),'destination':l['page']+1})
    return {'status':'PASS' if len(found)==expected and all(x['displayed']==x['destination'] for x in found) else 'REVIEW','expected_numeric_links':expected,'observed':len(found),'rows':found,'scope':'LibreOffice PDF physical destinations; not Microsoft Word'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('pdf');p.add_argument('--start',type=int,required=True);p.add_argument('--end',type=int,required=True);p.add_argument('--expected',type=int,required=True);a=p.parse_args()
    r=check(a.pdf,a.start,a.end,a.expected);print(json.dumps(r,ensure_ascii=False,indent=2));return int(r['status']!='PASS')
if __name__=='__main__':raise SystemExit(main())
