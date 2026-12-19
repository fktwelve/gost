"""Experimental DOCX page estimator, pure Python (also suitable for Pyodide).
All dimensions are twips; drawing extents are converted from EMU. No document edits.
This is a heuristic model, not an implementation of Word's rendering engine.
"""
from dataclasses import dataclass
import math
from functools import lru_cache
import re
import unicodedata
from .opc import W, WP, M, REL, children, first
from .word import value
from .analyze import figure_prose, text, paragraph_style
from .objects import extent_size, table_cells
from .font_metrics import REGULAR, BOLD


def protected_table(node):
    return any(node.getElementsByTagNameNS(ns,tag) for ns,tag in ((W,'drawing'),(W,'object'),(W,'sectPr'),(W,'tblpPr')))


def number(v, default=0):
    try: return int(v)
    except (ValueError, TypeError): return default


def enabled(node):
    return node is not None and value(node) not in ('0','false','off')


def glyph_em(c):
    # Approximate serif glyph advances, deliberately not dependent on installed fonts.
    if unicodedata.combining(c): return 0
    if c.isspace(): return .25
    if c in 'ilI!|.,:;\'`': return .28
    if c in 'fjrt()[]': return .35
    if c in 'mwMWШЩЖЮшщжюЫыФф': return .86
    if c in 'АБВГДЕЁЗИЙКЛМНОПРСТУХЦЧЭЯABCDEFGHIJKLMNOPQRSTUVWXYZ': return .69
    if c.isdigit(): return .50
    if unicodedata.east_asian_width(c) in ('W','F'): return 1.0
    if c in '–-': return .40
    if c in '—': return 1.0
    return .52


@lru_cache(maxsize=16384)
def _advance_em(s, bold):
    metrics=BOLD if bold else REGULAR
    return sum(metrics[c] if c in metrics else glyph_em(c)*(1.045 if bold else 1) for c in s)

def advance(s, em, bold=False):
    return _advance_em(s, bold)*em


def wrap(s, width, em, first_indent=0, bold=False):
    """Greedy word wrapping, including explicit line breaks and long tokens."""
    width=max(1,width); cap=max(1,width-first_indent); used=0; lines=1
    for token in re.findall(r'\n|[^\S\n]+|[^\s]+',s):
        if token=='\n': lines+=1;cap=width;used=0;continue
        w=advance(token,em,bold)
        if token.isspace():
            if used: used+=w
            continue
        if used and used+w>cap: lines+=1;cap=width;used=0
        if w<=cap: used+=w;continue
        for c in token:
            a=advance(c,em,bold)
            if used and used+a>cap: lines+=1;cap=width;used=0
            used+=a
    return lines


@dataclass(frozen=True)
class Geometry:
    width:int
    height:int


@dataclass
class Block:
    node:object
    kind:str
    height:int
    forced:bool=False
    keep:bool=False
    lines:int=1
    row_heights:tuple=()
    safe_boundaries:tuple=()
    header_count:int=0
    keep_table:bool=False
    image_height:int=0
    image_width:int=0
    image_overhead:int=0


class Model:
    def __init__(self, package, profile, safety=1.0, precise_inline=False):
        self.p=package;self.profile=profile;self.safety=safety;self.precise_inline=precise_inline;self.warnings=set()
        self.styles={};self.default_style="";self.doc_defaults=None;self._inherited={}
        for kind,target,external in package.rels.get(package.main,{}).values():
            if kind==REL+'styles' and not external:
                root=package.dom(target).documentElement
                self.styles={value(s,'styleId'):s for s in children(root,W,'style')}
                self.default_style=next((ident for ident,st in self.styles.items() if value(st,'type')=='paragraph' and value(st,'default') in ('1','true')),'')
                self.doc_defaults=first(root,W,'docDefaults')
        self.body=first(package.document.documentElement,W,'body')
        self.blocks=children(self.body)
        self.geometries=self.section_geometries()
        self.section_starts,self.column_sections=self.section_flow()

    def section_geometries(self):
        p=self.profile; m=p['margins_twips']; size=p['page_twips']
        g=Geometry(size[0]-m['left']-m['right'],size[1]-m['top']-m['bottom']); result={}
        for n in reversed(self.blocks):
            sec=n if n.localName=='sectPr' else first(first(n,W,'pPr'),W,'sectPr')
            if sec is not None:
                s=first(sec,W,'pgSz');a=first(sec,W,'pgMar')
                g=Geometry(max(1,number(value(s,'w'),size[0])-sum(number(value(a,k),m[k]) for k in ('left','right'))-number(value(a,'gutter'))),max(1,number(value(s,'h'),size[1])-sum(number(value(a,k),m[k]) for k in ('top','bottom'))))
                if number(value(first(sec,W,'cols'),'num'),1)>1:self.warnings.add('multi_column_section')
            result[n]=g
        return result

    def section_flow(self):
        # sectPr belongs to the section ending at its paragraph. The type
        # of the FOLLOWING section specifies how that section begins.
        starts={}; columns=set(); begin=0
        for i,n in enumerate(self.blocks):
            sec=n if n.localName=='sectPr' else first(first(n,W,'pPr'),W,'sectPr')
            if sec is None:continue
            group=self.blocks[begin:i+1]
            if begin and group:
                starts[group[0]]=value(first(sec,W,'type')) or 'nextPage'
            if number(value(first(sec,W,'cols'),'num'),1)>1:
                columns.update(group)
            begin=i+1
        return starts,columns

    def explicit_column_groups(self):
        """Estimate short continuous column sections with explicit leading breaks.

        Columns occupy parallel vertical space, not consecutive full-width lines.
        Leave complex, overflowing or implicit column layouts on the conservative
        path. This is diagnostic only and never modifies section XML.
        """
        groups={};begin=0
        for i,n in enumerate(self.blocks):
            sec=n if n.localName=='sectPr' else first(first(n,W,'pPr'),W,'sectPr')
            if sec is None:continue
            group=self.blocks[begin:i+1];begin=i+1
            cols=first(sec,W,'cols');count=number(value(cols,'num'),1)
            if count<2 or count>6 or not group or value(first(sec,W,'type'))!='continuous':continue
            if any(x.localName!='p' for x in group):continue
            g=self.geometries[n]
            # Custom widths may exceed the new printable area after margins
            # were normalized. Scale them proportionally for measurement only.
            if value(cols,'equalWidth') in ('0','false','off'):
                definitions=children(cols,W,'col')
                widths=[number(value(c,'w')) for c in definitions]
                gaps=sum(number(value(c,'space')) for c in definitions[:-1])
                if len(widths)!=count or min(widths)<=0 or gaps>=g.width:continue
                ratio=min(1,(g.width-gaps)/sum(widths));widths=[max(1,int(w*ratio)) for w in widths]
            else:
                gap=number(value(cols,'space'),720)
                widths=[(g.width-gap*(count-1))//count]*count
            if min(widths)<=0:continue
            col=0;heights=[0]*count;parts=[];valid=True
            for para in group:
                # Only leading explicit breaks are supported. A mid-paragraph
                # break would need real shaping and separate fragment heights.
                breaks=0;has_content=False
                for el in para.getElementsByTagName('*'):
                    if el.namespaceURI==W and el.localName=='br' and value(el,'type')=='column':
                        if has_content:valid=False;break
                        breaks+=1
                    elif (el.namespaceURI==W and el.localName in ('t','drawing','object','pict')) or el.namespaceURI==M:
                        has_content=True
                col+=breaks
                if not valid or col>=count:valid=False;break
                b=self.para(para,widths[col])
                # A non-wrapping decorative line does not consume flow height.
                anchors=para.getElementsByTagNameNS(WP,'anchor')
                if b.forced or b.keep or b.kind=='image' or any(first(a,WP,'wrapNone') is None or (extent_size(first(a,WP,'extent')) or (0,10**9))[1]>635*280 for a in anchors):valid=False;break
                heights[col]+=b.height;parts.append(b)
            if valid and col==count-1 and max(heights)<=g.height*.5:
                groups[group[0]]=(parts,max(heights))
        return groups

    def prop_chain(self,p,kind):
        direct=first(first(p,W,'pPr'),W,'rPr') if kind=='rPr' else first(p,W,kind)
        if direct is not None:yield direct
        ident=paragraph_style(p) or self.default_style
        key=(ident,kind)
        if key not in self._inherited:
            seen=set(); chain=[]
            while ident in self.styles and ident not in seen:
                seen.add(ident);st=self.styles[ident];pr=first(st,W,kind)
                if pr is not None:chain.append(pr)
                ident=value(first(st,W,'basedOn'))
            if self.default_style not in seen and self.default_style in self.styles:
                pr=first(self.styles[self.default_style],W,kind)
                if pr is not None:chain.append(pr)
            pr=first(first(self.doc_defaults,W,kind+'Default'),W,kind)
            if pr is not None:chain.append(pr)
            self._inherited[key]=tuple(chain)
        yield from self._inherited[key]

    def prop(self,p,tag,kind='pPr'):
        return next((v for pr in self.prop_chain(p,kind) if (v:=first(pr,W,tag)) is not None),None)

    def para(self,p,width):
        em=number(value(self.prop(p,'sz','rPr')),self.profile['font_half_points'])*10
        # A larger run may raise line height; superscripts and subscript runs do not.
        for r in p.getElementsByTagNameNS(W,'r'):
            rp=first(r,W,'rPr')
            if value(first(rp,W,'vertAlign')) not in ('superscript','subscript'):
                em=max(em,number(value(first(rp,W,'sz')))*10)
        sp=self.prop(p,'spacing');ind=self.prop(p,'ind')
        line=number(value(sp,'line'),self.profile.get('body_line',360));rule=value(sp,'lineRule')
        natural=em*1.14*self.safety
        lh=line if rule=='exact' else max(line,natural) if rule=='atLeast' else natural*line/240
        before=number(value(sp,'before'));after=number(value(sp,'after'))
        wi=max(1,width-number(value(ind,'left'))-number(value(ind,'right')))
        fi=number(value(ind,'firstLine'))-number(value(ind,'hanging'))
        bits=[]
        for n in p.getElementsByTagName('*'):
            if n.namespaceURI!=W:continue
            if n.localName=='t':bits.append(''.join(c.data for c in n.childNodes if c.nodeType==c.TEXT_NODE))
            elif n.localName in ('br','cr') and value(n,'type') not in ('page','column'):bits.append('\n')
            elif n.localName=='tab':bits.append(' ')
        s=''.join(bits)
        if first(first(p,W,'pPr'),W,'numPr') is not None and (s.strip() or not self.precise_inline):s='10. '+s
        if any(value(h,'anchor').startswith('fk_toc_') for h in p.getElementsByTagNameNS(W,'hyperlink')):wi=max(1,wi-450)
        bold=enabled(self.prop(p,'b','rPr'));lines=wrap(s,wi,em,fi,bold)
        forced=enabled(self.prop(p,'pageBreakBefore')) or any(value(b,'type')=='page' for b in p.getElementsByTagNameNS(W,'br'))
        keep=enabled(self.prop(p,'keepNext'))
        h=math.ceil(lines*lh+before+after);kind='text' if s.strip() else 'blank'
        inlines=p.getElementsByTagNameNS(WP,'inline');anchors=p.getElementsByTagNameNS(WP,'anchor')
        if anchors:self.warnings.add('floating_objects_not_measured')
        sizes=[extent_size(first(x,WP,'extent')) for x in inlines];sizes=[x for x in sizes if x]
        if sizes:
            ih=math.ceil(sum(x[1]/635 for x in sizes));iw=math.ceil(max(x[0]/635 for x in sizes))
            # A single inline image on an otherwise empty single-spaced line
            # occupies the larger of its own height and the text line, not
            # its height plus a second arbitrary font-descent allowance.
            if self.precise_inline and len(sizes)==1 and not s.strip() and not anchors and line==240 and rule in ('auto',''):
                overhead=math.ceil(max(0,lh-ih)+before+after)
            else:
                overhead=math.ceil(em*.25+before+after+ (lines*lh if s.strip() else 0))
            return Block(p,'image',ih+overhead,forced,keep,lines,image_height=ih,image_width=iw,image_overhead=overhead)
        if p.getElementsByTagNameNS(M,'oMath'):
            self.warnings.add('math_height_approximate')
            # A linear OMML expression is not two full lines high; stacked fractions and matrices are.
            stacked=any(p.getElementsByTagNameNS(M,tag) for tag in ('f','m','eqArr','nary','limLow','limUpp'))
            h=max(h,math.ceil(lh*((1.8 if stacked else 1.18) if self.precise_inline else (2 if stacked else 1.30))));kind='math'
        if re.match(r'^\s*Рисунок\s+\d',s,re.I) and not figure_prose(s):kind='figure_caption'
        if re.match(r'^\s*(?:Таблица|Продолжение таблицы)\s+\d',s,re.I):kind='table_caption'
        return Block(p,kind,h,forced,keep,lines)

    def table(self,t,width):
        rows=children(t,W,'tr');grid=first(t,W,'tblGrid')
        cols=[number(value(c,'w')) for c in children(grid,W,'gridCol')] if grid is not None else []
        heights=[0]*len(rows);bounds=[0];header=0;pr=first(t,W,'tblPr');tm=first(pr,W,'tblCellMar')
        if not cols or not all(c>0 for c in cols):self.warnings.add('missing_table_grid')
        for i,r in enumerate(rows):
            rp=first(r,W,'trPr'); cs=children(r,W,'tc')
            if i==header and enabled(first(rp,W,'tblHeader')):header+=1
            if i and not any(value(m)!='restart' for m in r.getElementsByTagNameNS(W,'vMerge')):bounds.append(i)
            for c in cs:
                cp=first(c,W,'tcPr'); cw=first(cp,W,'tcW'); w=number(value(cw,'w'),width//max(1,len(cs)))
                if value(cw,'type')=='pct':w=width*w//5000
                if w<=0:w=width//max(1,len(cs))
                cm=first(cp,W,'tcMar')
                def pad(k,default):return number(value(first(cm,W,k),'w'),number(value(first(tm,W,k),'w'),default))
                cw=max(1,w-pad('left',108)-pad('right',108))
                h=sum(self.para(p,cw).height for p in children(c,W,'p'))+pad('top',0)+pad('bottom',0)+12
                if children(c,W,'tbl'):self.warnings.add('nested_table_not_measured')
                heights[i]=max(heights[i],h)
                if first(cp,W,'vMerge') is not None:self.warnings.add('vertical_merge_height_approximate')
            trh=first(rp,W,'trHeight');heights[i]=max(heights[i],number(value(trh)))
        bounds.append(len(rows))
        kept=bool(len(rows)>1 and all(all(enabled(self.prop(p,'keepNext')) for cell in children(row,W,'tc') for p in children(cell,W,'p')) for row in rows[:-1]))
        return Block(t,'table',sum(heights),row_heights=tuple(heights),safe_boundaries=tuple(bounds),header_count=header,keep_table=kept)

    def plan(self,min_scale=.82):
        """Return page estimates, proposed image sizes, and conservative table breaks.
        The plan is diagnostic only; it does not change document or cached TOC.
        """
        pg=1;used=0;capacity=0;result=[];page_free={};bookmarks={};items=[];suggestions=[];page_has_content=False
        column_groups=self.explicit_column_groups() if self.precise_inline else {};skip_until=0
        for n in self.blocks:
            g=self.geometries[n]
            if n.localName=='p':items.append((self.para(n,g.width),g))
            elif n.localName=='tbl':items.append((self.table(n,g.width),g))
            elif n.localName!='sectPr':self.warnings.add('unsupported_body_block:'+n.localName)
        def newpage():
            nonlocal pg,used,page_has_content
            page_free[pg]=max(0,capacity-used);pg+=1;used=0;page_has_content=False
        def marks(n):
            for b in n.getElementsByTagNameNS(W,'bookmarkStart'):bookmarks[value(b,'name')]=pg
        def linked_height(i):
            # Word can keep a chain of a blank separator, heading, caption and
            # the entire short table together, not just the immediately next block.
            reserve=0
            while i+1<len(items) and items[i][0].keep:
                current,geometry=items[i];nxt,ng=items[i+1]
                if nxt.forced or ng!=geometry or self.section_starts.get(nxt.node) in ('nextPage','oddPage','evenPage'):break
                if nxt.kind=='table':
                    reserve+=nxt.height if nxt.keep_table or nxt.height<=ng.height*.60 else sum(nxt.row_heights[:max(2,nxt.header_count+1)])
                    break
                # Keep-with-next on a heading does not make the entire next
                # splittable paragraph indivisible. Reserve its first two lines.
                if (self.precise_inline and nxt.kind=='text' and not nxt.keep
                        and nxt.lines>3 and not enabled(self.prop(nxt.node,'keepLines'))):
                    reserve+=math.ceil(nxt.height*2/nxt.lines);break
                reserve+=nxt.height;i+=1
            return reserve
        for i,(b,g) in enumerate(items):
            if i<skip_until:continue
            section_type=self.section_starts.get(b.node)
            # A blank section terminator that spilled onto a fresh page
            # shares that page with the following next-page section in Word/LO.
            previous=items[i-1][0] if i else None
            carrier_only=(self.precise_inline and not page_has_content and previous is not None
                          and previous.kind=='blank' and first(first(previous.node,W,'pPr'),W,'sectPr') is not None
                          and section_type=='nextPage')
            if capacity and (capacity!=g.height or section_type in ('nextPage','oddPage','evenPage')) and used and not carrier_only:newpage()
            if carrier_only:used=0
            capacity=g.height
            if section_type in ('oddPage','evenPage'):
                parity=1 if section_type=='oddPage' else 0
                if pg%2!=parity:newpage()
            if b.forced and used:newpage()
            group=column_groups.get(b.node)
            if group:
                parts,height=group
                # If the whole group fits, use parallel flow. Otherwise retain
                # the ordinary estimate rather than inventing a column split.
                if height<=capacity-used:
                    for j,part in enumerate(parts):
                        marks(part.node)
                        result.append({'block':i+j,'kind':part.kind,'page':pg,'end_page':pg,'height_twips':part.height,'lines':part.lines,'text':text(part.node)[:100]})
                        if part.kind!='blank':page_has_content=True
                    used+=height;skip_until=i+len(parts);continue
            following=items[i+1][0] if i+1<len(items) else None
            rem=capacity-used;h=b.height
            # Image plus caption must fit together. Never crop, never enlarge.
            if b.kind=='image':
                cap=following.height if following and following.kind=='figure_caption' else 0
                # Include the single required blank paragraph after the caption.
                if cap and i+2<len(items) and items[i+2][0].kind=='blank' and not items[i+2][0].forced:cap+=items[i+2][0].height
                target=rem-cap-b.image_overhead-80
                from .objects import PIC
                scalable = len(b.node.getElementsByTagNameNS(WP,'inline'))==1 and len(b.node.getElementsByTagNameNS(PIC,'pic'))==1 and not text(b.node).strip()
                if scalable and b.node not in self.column_sections and target<b.image_height and used and target>=b.image_height*min_scale and b.image_width*target/b.image_height>=5100:
                    scale=target/b.image_height;h=target+b.image_overhead
                    suggestions.append({'block':i,'kind':'scale_image','scale':round(scale,4),'page':pg,'height_twips':target,'width_twips':int(b.image_width*scale)})
                elif h+cap>rem and used:newpage()
                if h+cap>capacity:self.warnings.add('oversize_image_group')
            elif b.kind=='table':
                rh=b.row_heights;bounds=b.safe_boundaries
                # Never place just a repeated header before a page break.
                if b.header_count and len(rh)>b.header_count:
                    bounds=tuple(x for x in bounds if x==0 or x>b.header_count)
                if used and h>rem and h<=capacity and (b.keep_table or (h<=capacity*.60 and len(rh)<=12)) and not protected_table(b.node):newpage()
                start_page=pg;start_used=used;segments=[];start=0
                for a,z in zip(bounds,bounds[1:]):
                    group=sum(rh[a:z]);header=sum(rh[:b.header_count]) if a else 0
                    if used and group>capacity-used:
                        if a>start:segments.append({'page':pg,'first_row':start,'end_row_exclusive':a})
                        newpage();start=a;used+=header
                    if group+used>capacity:self.warnings.add('oversize_or_merged_table_rows')
                    for row in children(b.node,W,'tr')[a:z]:marks(row)
                    used+=group
                segments.append({'page':pg,'first_row':start,'end_row_exclusive':len(rh)})
                page_has_content=True
                result.append({'block':i,'kind':b.kind,'page':segments[0]['page'],'end_page':pg,'height_twips':h,'segments':segments,'text':text(b.node)[:100]})
                if len(segments)>1:suggestions.append({'block':i,'kind':'table_continuation_review','segments':segments})
                continue
            else:
                # Look ahead at a linked heading/title, including a small table.
                reserve=linked_height(i)
                if h+reserve<=capacity and h+reserve>rem and used:newpage()
                elif h>rem and (b.lines<=3 or enabled(self.prop(b.node,'keepLines'))) and used:newpage()
            start=pg;marks(b.node)
            # Paragraphs may span pages; never assume one paragraph fits a page.
            while h>capacity-used and h>0:
                room=max(0,capacity-used)
                if b.kind=='image':self.warnings.add('oversize_image_group');break
                h-=room;newpage()
            used+=h
            if b.kind!='blank':page_has_content=True
            result.append({'block':i,'kind':b.kind,'page':start,'end_page':pg,'height_twips':b.height,'lines':b.lines,'text':text(b.node)[:100]})
        page_free[pg]=max(0,capacity-used)
        return {'status':'estimate_only','pages':pg,'free_twips':page_free,'blocks':result,'bookmarks':bookmarks,'suggestions':suggestions,'warnings':sorted(self.warnings)}


def estimate(source,profile,**kwargs):
    from .opc import Package
    return Model(Package(source),profile,precise_inline=True).plan(**kwargs)


def apply_image_plan(package, plan, min_scale=.72, minimum_width_twips=5100):
    """Apply only verified, proportional inline-picture geometry proposals.
    Caller must regenerate/validate the plan on the resulting package before export.
    Does not modify picture bytes, charts, paragraph formatting or table contents.
    """
    from .opc import A, C
    from .objects import PIC, set_size
    from .word import save
    body=first(package.document.documentElement,W,'body')
    blocks=[n for n in children(body) if n.localName in ('p','tbl')]
    applied=[]
    for item in plan['suggestions']:
        if item['kind']!='scale_image':continue
        idx=item['block']
        if not 0<=idx<len(blocks):continue
        para=blocks[idx]
        if para.localName!='p' or text(para).strip():continue
        inlines=para.getElementsByTagNameNS(WP,'inline')
        if len(inlines)!=1:continue
        inline=inlines[0];pictures=inline.getElementsByTagNameNS(PIC,'pic')
        if len(pictures)!=1 or inline.getElementsByTagNameNS(C,'chart'):continue
        e=first(inline,WP,'extent');es=extent_size(e)
        xf=first(first(pictures[0],PIC,'spPr'),A,'xfrm'); f=first(xf,A,'ext');fs=extent_size(f)
        if not es or not fs or (xf is not None and xf.hasAttribute('rot')):continue
        scale=min(1,item['height_twips']*635/es[1])
        if not min_scale<=scale<1 or es[0]*scale<minimum_width_twips*635:continue
        for node,(w,h) in ((e,es),(f,fs)):set_size(node,max(1,int(w*scale)),max(1,int(h*scale)))
        applied.append({'block':idx,'scale':round(scale,4),'width_mm':round(es[0]*scale/36000,2),'height_mm':round(es[1]*scale/36000,2)})
    save(package,package.main,package.document)
    return applied
