"""Remove superfluous landscape geometry only when a simple table fits portrait."""
import re
from .analyze import find_cover, protected_front, visible_text
from .opc import W, children, first
from .objects import positive, scaled_widths
from .word import attr, save, value

# No drawing/forms, vertically written or merged cells, nested/floating tables,
# manual column breaks, tracked changes, or hard row heights.
_COMPLEX = frozenset({
    'drawing','object','pict','sdt','ins','del','moveFrom','moveTo','fldChar',
    'fldSimple','altChunk','tblpPr','textDirection','gridSpan','vMerge','hMerge',
    'gridBefore','gridAfter','noWrap','tcFitText','trHeight','tblGridChange',
    'tcPrChange','sectPrChange','cellIns','cellDel','cellMerge','numPr',
})
_GEOMETRY_EXCEPTIONS = ('headerReference','titlePg','pgNumType','paperSrc',
                        'pgBorders','lnNumType','formProt','bidi','rtlGutter','sectPrChange')

def _compact_table(table, width, half_points):
    nested = table.getElementsByTagNameNS(W,'tbl')
    cols = children(first(table,W,'tblGrid'),W,'gridCol')
    sizes = [positive(value(col,'w')) for col in cols]
    rows = children(table,W,'tr')
    if nested or not 1<=len(cols)<=5 or not 1<=len(rows)<=12 or not all(sizes):
        return False
    if sum(sizes)>width or min(sizes)<900:
        return False
    explicit = first(first(table,W,'tblPr'),W,'tblW')
    if value(explicit,'type') not in ('','auto','dxa'):
        return False
    if value(explicit,'type')=='dxa' and (positive(value(explicit,'w')) or 0)>width:
        return False
    for row in rows:
        cells = children(row,W,'tc')
        if len(cells)!=len(sizes):return False
        for cell,cell_width in zip(cells,scaled_widths(sizes,width)):
            if len(children(cell,W,'p'))>3:return False
            t=visible_text(cell)
            if len(t)>240:return False
            # Reserve margins; avoid narrow columns with unbreakable tokens.
            if any(len(part)*half_points*7 > cell_width-240
                   for part in re.findall(r'[^\s\-–]+',t)):
                return False
    return True


def prefer_portrait_for_narrow_insert(pkg, profile):
    """Retain section boundaries, footer links, page fields and authored content."""
    body=first(pkg.document.documentElement,W,'body')
    blocks=children(body)
    protected=protected_front(body)
    cover=find_cover(body)
    if cover:protected.update(blocks[:cover[0]+1])
    sections=[];start=0
    for i,block in enumerate(blocks):
        section=(block if block.localName=='sectPr' else
                 first(first(block,W,'pPr'),W,'sectPr') if block.localName=='p' else None)
        if section is not None:
            sections.append((section,blocks[start:i+(block.localName!='sectPr')]))
            start=i+1
    w,h=map(str,profile['page_twips'])
    margin=profile['margins_twips']
    width=int(w)-margin['left']-margin['right']
    def geometry(section):
        sz=first(section,W,'pgSz')
        return (value(sz,'w'),value(sz,'h'),value(sz,'orient'))
    changes=0
    for i,(section,nodes) in enumerate(sections):
        if not 0<i<len(sections)-1 or geometry(section)!=(h,w,'landscape'):
            continue
        if not all(geometry(sections[j][0]) in ((w,h,''),(w,h,'portrait')) for j in (i-1,i+1)):
            continue
        if not nodes or len(nodes)>18 or protected.intersection(nodes):
            continue
        if any(first(section,W,k) is not None for k in _GEOMETRY_EXCEPTIONS):
            continue
        if value(first(section,W,'type')) not in ('','nextPage') or value(first(section,W,'cols'),'num') not in ('','1'):
            continue
        if any(n.namespaceURI!=W or n.localName not in ('p','tbl') for n in nodes):
            continue
        if any(x.localName in _COMPLEX or (x.localName=='br' and value(x,'type')=='column')
               for n in nodes for x in n.getElementsByTagNameNS(W,'*')):
            continue
        tables=[n for n in nodes if n.localName=='tbl']
        if len(tables)!=1 or not _compact_table(tables[0],width,profile['font_half_points']):
            continue
        sz=first(section,W,'pgSz')
        sz.removeAttributeNS(W,'orient')
        attr(sz,'w',w)
        attr(sz,'h',h)
        changes+=1
    if changes:save(pkg,pkg.main,pkg.document)
    return changes
