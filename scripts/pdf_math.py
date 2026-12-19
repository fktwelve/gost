"""Conservative native OMML for explicitly encoded linear equations and ruled fractions.
No OCR, no inference of missing symbols; unsupported layouts remain images.
"""
import re
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
SUB=dict(zip('₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ','0123456789+-=()aehijklmnop rstuvx'.replace(' ','')))
SUP=dict(zip('⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾','0123456789+-=()'))

def el(name,*children):
    n=OxmlElement('m:'+name)
    for c in children:n.append(c)
    return n

def run(s):
    t=el('t');t.text=s;t.set('{http://www.w3.org/XML/1998/namespace}space','preserve')
    from docx.oxml import OxmlElement
    props=OxmlElement('w:rPr');fonts=OxmlElement('w:rFonts');fonts.set(qn('w:ascii'),'Cambria Math');fonts.set(qn('w:hAnsi'),'Cambria Math');props.append(fonts);size=OxmlElement('w:sz');size.set(qn('w:val'),'28');props.append(size)
    return el('r',props,t)

def group_end(s,i):
    assert s[i]=='('
    depth=0
    for j in range(i,len(s)):
        depth+=(s[j]=='(')-(s[j]==')')
        if depth==0:return j
    raise ValueError('unbalanced group')

def top_slash(s):
    depth=0;hits=[]
    for i,c in enumerate(s):
        if c=='(':depth+=1
        elif c==')':depth-=1
        elif c=='/' and depth==0:hits.append(i)
    if len(hits)!=1:return None
    # A slash inside a radical or exponent is not necessarily a full-width
    # fraction bar. In particular a+b/c != (a+b)/c and a/b*c != a/(b*c).
    # Group only explicit factors; otherwise preserve the linear expression.
    for side in (s[:hits[0]],s[hits[0]+1:]):
        side=side.strip()
        if not (re.fullmatch(r'[A-Za-zΑ-Ωα-ωА-Яа-яЁё0-9₀-₉⁰¹²³⁴⁵⁶⁷⁸⁹]+',side)
                or side.startswith('(') and group_end(side,0)==len(side)-1):
            return None
    return hits[0]

def unwrap(s):
    s=s.strip()
    return s[1:-1] if s.startswith('(') and group_end(s,0)==len(s)-1 else s

def fraction(a,b):return el('f',el('num',*linear(unwrap(a))),el('den',*linear(unwrap(b))))

def linear(s):
    # Conservative whitelist: reject unsupported glyphs or unknown layouts.
    if not s or len(s)>250 or re.search(r'[^\w\s.,=+−\-·×*/^√π()\[\]⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ]',s):raise ValueError('unsupported symbol')
    out=[];i=0
    while i<len(s):
        c=s[i]
        if c=='√':
            if i+1>=len(s) or s[i+1]!='(':raise ValueError('ambiguous radical')
            j=group_end(s,i+1);inside=s[i+2:j];slash=top_slash(inside)
            rad=el('radPr');hide=el('degHide');hide.set(qn('m:val'),'1');rad.append(hide)
            out.append(el('rad',rad,el('deg'),el('e',*( [fraction(inside[:slash],inside[slash+1:])] if slash is not None else linear(inside)))));i=j+1;continue
        if c in '0123456789':
            # A superscript belongs to the entire literal, not its final
            # character. Preserve leading zeros and the physical separator.
            literal=re.match(r'[0-9]+(?:[.,][0-9]+)*',s[i:])[0]
            j=i+len(literal)
            if j<len(s) and (s[j] in SUP or s[j] in SUB or s[j]=='^'):
                # Do not infer a base from a list, a grouped/thousands
                # separator, an adjacent identifier or a partial decimal.
                if (literal.count('.')+literal.count(',')>1
                        or ',' in literal and any(k in s[:i] for k in '([')
                        or re.search(r'[0-9.,]\s+$',s[:i])
                        or i and (s[i-1] in '.,_' or s[i-1].isalnum())):
                    raise ValueError('ambiguous numeric base')
            out.append(run(literal));i=j;continue
        if c in SUB or c in SUP or c=='^':
            if not out:raise ValueError('missing base')
            base=out.pop();j=i+1
            if base.tag.endswith('}r') and not s[i-1].isalnum():
                # Never raise a closing parenthesis or an operator alone.
                raise ValueError('unsupported script base')
            if c=='^':
                if j>=len(s) or s[j]!='(':raise ValueError('ambiguous exponent')
                end=group_end(s,j);exp=s[j+1:end];slash=top_slash(exp);items=[fraction(exp[:slash],exp[slash+1:])] if slash is not None else linear(exp);j=end+1;tag='sSup';part='sup'
            else:
                mp=SUB if c in SUB else SUP
                while j<len(s) and s[j] in mp:j+=1
                items=[run(''.join(mp[x] for x in s[i:j]))];tag='sSub' if c in SUB else 'sSup';part='sub' if c in SUB else 'sup'
            out.append(el(tag,el('e',base),el(part,*items)));i=j;continue
        if c.isalpha() and c not in SUB and c not in SUP:
            j=i+1
            def alphabet(ch):
                return ('latin' if re.fullmatch(r'[A-Za-z]',ch) else
                        'greek' if re.fullmatch(r'[Α-Ωα-ω]',ch) else 'other')
            # Keep mixed scripts as adjacent symbol runs. In πD² and ρv²
            # the explicit exponent applies to D/v, not to the Greek factor.
            while (j<len(s) and s[j].isalpha() and s[j] not in SUB and s[j] not in SUP
                   and {alphabet(c),alphabet(s[j])}!={'latin','greek'}):j+=1
            out.append(run(s[i:j]));i=j;continue
        out.append(run(c));i+=1
    return out

def reconstruct(lines,paths):
    """Lines are (x0,y0,x1,y1,text). Only explicit single-line or one ruled fraction."""
    lines=sorted(lines,key=lambda l:(l[1],l[0]));eq=[l for l in lines if '=' in l[4]]
    if len(eq)!=1:return None
    try:
        if len(lines)==1:
            expr=linear(lines[0][4].strip());return el('oMath',*expr)
        if len(lines)!=3:return None
        lhs=eq[0];others=[l for l in lines if l!=lhs];num,den=others
        if not lhs[4].strip().endswith('='):return None
        # A horizontal drawn bar must separate numerator and denominator and cover both.
        bars=[r for r in paths if abs(r[3]-r[1])<1.5 and r[2]-r[0]>5 and num[1]<r[1]<den[3] and num[3]-2<=r[1]<=den[1]+2 and r[0]<=min(num[0],den[0])+2 and r[2]>=max(num[2],den[2])-2 and lhs[2]<=r[0]+2]
        if len(bars)!=1:return None
        return el('oMath',*linear(lhs[4].strip()+' '),fraction(num[4],den[4]))
    except (ValueError,AssertionError,IndexError,KeyError):return None
