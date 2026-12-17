"""Named paragraph, character, table and multi-level list styles."""
from __future__ import annotations

from dataclasses import dataclass
import re

from .analyze import analyze_package, directly_bold_heading, text
from .opc import M, W, children, first
from .word import attr, element, ensure, insert, related_xml, remove, save, value


@dataclass(frozen=True)
class ParagraphStyle:
    name: str
    alignment: str
    indent: int = 0
    size: int = 28
    line: int = 240
    bold: bool = False
    outline: int | None = None
    keep_next: bool = False
    new_page: bool = False


def style_specs(profile):
    indent = profile["first_line_twips"]
    heading_line = profile.get("heading_line", 360)
    specs = {
        "Normal": ParagraphStyle("Обычный", "both", indent, line=profile.get("body_line", 240)),
        "FKNoIndent": ParagraphStyle("Текст без отступа", "both"),
        "FKCenter": ParagraphStyle("Текст по центру", "center"),
        "FKLeft": ParagraphStyle("Текст слева", "left"),
        "FKRight": ParagraphStyle("Текст справа", "right"),
        "FKUnnumbered": ParagraphStyle("Заголовок без номера", "center", line=heading_line, bold=True, outline=0, keep_next=True, new_page=True),
        "FKUnnumberedSub": ParagraphStyle("Подзаголовок без номера", "center", line=heading_line, bold=True, outline=1, keep_next=True),
        "FKTitleUniversity": ParagraphStyle("Титульник - университет", "center", size=32, line=360),
        "FKTitleWork": ParagraphStyle("Титульник - вид работы", "center", size=profile["font_half_points"], line=360, bold=True),
        "FKTitleTopic": ParagraphStyle("Титульник - тема", "center", size=profile["font_half_points"], line=360),
        "FKTitleMain": ParagraphStyle("Титульник - основной", "center", line=360),
        "FKTitlePerson": ParagraphStyle("Титульник - исполнитель", "right", line=360),
        "FKTitleCity": ParagraphStyle("Титульник - город и год", "center", line=360),
        "FKTitleSpacer": ParagraphStyle("Титульник - компактный интервал", "center", size=4, line=40),
        "FKTitleBlank": ParagraphStyle("Титульник - пустой абзац", "center", line=360),
        "FKTOCHeader": ParagraphStyle("Содержание - заголовок", "center", line=360, bold=True, keep_next=True),
        "FKCellText": ParagraphStyle("Таблица - текст", "center", size=profile["font_half_points"]),
        "FKCellNumber": ParagraphStyle("Таблица - числа", "center", size=profile["font_half_points"]),
        "FKCellHeader": ParagraphStyle("Таблица - шапка", "center", size=profile["font_half_points"]),
        "FKCellIndent": ParagraphStyle("Таблица - текст с отступом", "center", size=profile["font_half_points"]),
        "FKCellNoIndent": ParagraphStyle("Таблица - текст без отступа", "center", size=profile["font_half_points"]),
        "FKTableCaption": ParagraphStyle("Название таблицы", "left", keep_next=True),
        "FKFigure": ParagraphStyle("Рисунок", "center"),
        "FKFigureCaption": ParagraphStyle("Подпись рисунка", "center"),
        "FKEquation": ParagraphStyle("Формула", "left"),
        "FKEquationExplanation": ParagraphStyle("Пояснение к формуле", "both"),
        "FKBibliography": ParagraphStyle("Список литературы", "left", indent, line=360),
        "FKAppendix": ParagraphStyle("Приложение", "center", line=heading_line, bold=True, outline=0, keep_next=True, new_page=True),
        "FKPage": ParagraphStyle("Номер страницы", "center"),
        "FKBlank": ParagraphStyle("Пустой абзац", "left"),
    }
    for level in range(1, 10):
        specs[f"Heading{level}"] = ParagraphStyle(
            f"Заголовок {level}", "center", line=heading_line, bold=True, outline=level - 1, keep_next=True, new_page=level == 1
        )
    for level in range(1, 4):
        specs[f"TOC{level}"] = ParagraphStyle(f"Содержание {level}", "left", line=360)
    return specs


def formatting(props, font, size):
    fonts = ensure(props, "rFonts")
    for item in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme", "csTheme"):
        if fonts.hasAttributeNS(W, item):
            fonts.removeAttributeNS(W, item)
    for item in ("ascii", "hAnsi", "eastAsia", "cs"):
        attr(fonts, item, font)
    color = ensure(props, "color", {"val": "000000"})
    for item in ("themeColor", "themeTint", "themeShade"):
        if color.hasAttributeNS(W, item):
            color.removeAttributeNS(W, item)
    ensure(props, "sz", {"val": size})
    ensure(props, "szCs", {"val": size})


def para_props(props, spec):
    ensure(props, "jc", {"val": spec.alignment})
    spacing = ensure(props, "spacing", {"before": 0, "after": 0, "line": spec.line,
                                        "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
    for name in ("beforeLines", "afterLines"):
        if spacing.hasAttributeNS(W, name):
            spacing.removeAttributeNS(W, name)
    remove(props, "ind")
    ensure(props, "ind", {"left": 0, "right": 0, "firstLine": spec.indent})
    ensure(props, "contextualSpacing", {"val": 0})
    ensure(props, "keepNext", {"val": int(spec.keep_next)})
    ensure(props, "pageBreakBefore", {"val": int(spec.new_page)})
    if spec.outline is not None:
        ensure(props, "outlineLvl", {"val": spec.outline})
    else:
        remove(props, "outlineLvl")


def add_tab(props, position, alignment, leader=None):
    tabs = ensure(props, "tabs")
    existing = next((tab for tab in children(tabs, W, "tab") if value(tab, "pos") == str(position)), None)
    if existing is None:
        existing = element(tabs, "tab")
        tabs.appendChild(existing)
    attr(existing, "pos", position)
    attr(existing, "val", alignment)
    if leader:
        attr(existing, "leader", leader)


class StyleManager:
    def __init__(self, package, profile):
        self.package = package
        self.profile = profile
        self.path, self.dom = related_xml(package, "styles", "styles", "styles")
        self.root = self.dom.documentElement
        self.styles = {value(node, "styleId"): node for node in children(self.root, W, "style")}
        self.ids = {}
        from .analyze import protected_front
        self.protect_defaults = bool(protected_front(first(package.document.documentElement,W,"body")))

    def style(self, ident, kind, name):
        selected = ident
        if kind == "paragraph" and ident.startswith(("Heading", "TOC")):
            known_names = {name.casefold(), re.sub(r"(Heading|TOC)", r"\1 ", ident).lower()}
            recognized = next((key for key, node in self.styles.items()
                               if value(node, "type") == kind and
                               value(first(node, W, "name")).casefold() in known_names), None)
            selected = recognized or ident
        if self.protect_defaults:
            selected="FK_R6_"+ident
            name="fkgost – "+name
        while selected in self.styles and value(self.styles[selected], "type") != kind:
            selected = "FK_" + selected
        self.ids[ident] = selected
        style = self.styles.get(selected)
        if style is None:
            style = element(self.root, "style", {"type": kind, "styleId": selected})
            self.root.appendChild(style)
            self.styles[selected] = style
        ensure(style, "name", {"val": name})
        remove(style, "autoRedefine")
        return style

    def apply(self):
        font = self.profile["font"]
        defaults = first(self.root, W, "docDefaults")
        if defaults is None:
            defaults = self.root.insertBefore(element(self.root, "docDefaults"), self.root.firstChild)
        if not self.protect_defaults:
            formatting(ensure(ensure(defaults, "rPrDefault"), "rPr"), font, self.profile["font_half_points"])
            para_props(ensure(ensure(defaults, "pPrDefault"), "pPr"), ParagraphStyle("Обычный", "both", self.profile["first_line_twips"], line=self.profile.get("body_line", 360)))
        width = self.profile["object_width_twips"]
        for ident, spec in style_specs(self.profile).items():
            style = self.style(ident, "paragraph", spec.name)
            if ident == "Normal":
                if not self.protect_defaults: attr(style, "default", 1)
                remove(style, "basedOn")
            else:
                ensure(style, "basedOn", {"val": self.ids["Normal"]})
            ensure(style, "next", {"val": self.ids["Normal"]})
            ensure(style, "qFormat")
            ppr = ensure(style, "pPr")
            para_props(ppr, spec)
            remove(ppr, "tabs", "numPr")
            if ident == "FKTitleSpacer":
                ensure(ppr, "spacing", {"lineRule": "exact"})
            if ident.startswith("TOC"):
                if int(ident[-1]) > 1:
                    ensure(ppr, "ind", {"left": self.profile["first_line_twips"]})
                add_tab(ppr, width, "right", "dot")
            if ident in {"FKEquation", "FKTOCHeader"}:
                add_tab(ppr, width // 2, "center")
                add_tab(ppr, width, "right")
            rpr = ensure(style, "rPr")
            formatting(rpr, font, spec.size)
            ensure(rpr, "b", {"val": int(spec.bold)})
            ensure(rpr, "bCs", {"val": int(spec.bold)})
            if ident.startswith(("FKTitle", "TOC", "Heading")) or ident in {"FKTOCHeader", "FKUnnumbered", "FKUnnumberedSub", "FKAppendix", "FKPage", "FKBibliography"}:
                ensure(rpr, "i", {"val": 0})
                ensure(rpr, "iCs", {"val": 0})
        for ident, name, bold in [
            ("FKCaptionLabel", "Обозначение объекта", 1),
            ("FKFormulaRef", "Ссылка на формулу", 1),
            ("FKCrossRef", "Перекрёстная ссылка", 0),
            ("Hyperlink", "Гиперссылка", 0),
            ("FollowedHyperlink", "Посещённая гиперссылка", 0),
        ]:
            style = self.style(ident, "character", name)
            props = ensure(style, "rPr")
            ensure(props, "b", {"val": bold})
            ensure(props, "bCs", {"val": bold})
            ensure(props, "u", {"val": "none"})
            ensure(props, "i", {"val": 0})
            ensure(props, "iCs", {"val": 0})
            ensure(props, "color", {"val": "000000"})
        table = self.style("FKTable", "table", "Таблица fkgost")
        props = ensure(table, "tblPr")
        borders = ensure(props, "tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            ensure(borders, edge, {"val": "single", "sz": 4, "color": "000000"})
        ensure(props, "shd", {"val": "clear", "fill": "FFFFFF"})
        save(self.package, self.path, self.dom)
        return self.ids


def numbering(package, role, count, ids=None):
    path, dom = related_xml(package, "numbering", "numbering", "numbering")
    root = dom.documentElement
    defs = children(root, W, "abstractNum")
    concrete = children(root, W, "num")
    abstract = next((item for item in defs if value(first(item, W, "name")) == role), None)
    if abstract is None:
        index = max([int(value(item, "abstractNumId")) for item in defs
                     if value(item, "abstractNumId").isdigit()] + [-1]) + 1
        abstract = element(root, "abstractNum", {"abstractNumId": index})
        root.insertBefore(abstract, concrete[0] if concrete else None)
        ensure(abstract, "multiLevelType", {"val": "multilevel" if count > 1 else "singleLevel"})
        ensure(abstract, "name", {"val": role})
        for level in range(count):
            lvl = element(abstract, "lvl", {"ilvl": level})
            abstract.appendChild(lvl)
            ensure(lvl, "start", {"val": 1})
            ensure(lvl, "numFmt", {"val": "decimal"})
            if ids:
                ensure(lvl, "pStyle", {"val": ids[f"Heading{level + 1}"]})
            ensure(lvl, "suff", {"val": "space"})
            parts = ".".join(f"%{index}" for index in range(1, level + 2))
            ensure(lvl, "lvlText", {"val": parts + "."})
            ensure(lvl, "lvlJc", {"val": "center" if ids else "left"})
    abstract_id = value(abstract, "abstractNumId")
    number = next((item for item in concrete if value(first(item, W, "abstractNumId")) == abstract_id), None)
    if number is None:
        index = max([int(value(item, "numId")) for item in concrete
                     if value(item, "numId").isdigit()] + [0]) + 1
        number = element(root, "num", {"numId": index})
        root.appendChild(number)
        ensure(number, "abstractNumId", {"val": abstract_id})
    save(package, path, dom)
    return value(number, "numId")


def assign(node, style, *, keep_list=True, preserve_breaks=True, list_styles=()):
    props = ensure(node, "pPr")
    # Keep the original style and its level binding, rather than inventing a
    # direct numId/ilvl. A direct numId (including zero) takes precedence.
    if not (keep_list and value(first(props, W, "pStyle")) in list_styles and
            first(first(props, W, "numPr"), W, "numId") is None):
        ensure(props, "pStyle", {"val": style})
    remove(props, "jc", "spacing", "ind", "contextualSpacing", "outlineLvl")
    if not preserve_breaks:
        remove(props, "pageBreakBefore")
    if not keep_list:
        remove(props, "numPr")
    return props


def apply_number(props, ident, level=0):
    num = ensure(props, "numPr")
    ensure(num, "ilvl", {"val": level})
    ensure(num, "numId", {"val": ident})


def strip_simple_prefix(node, prefix):
    """Apply a confirmed textual numbering change across simple direct runs."""
    if any(item.localName not in {"pPr", "r"} or item.namespaceURI != W for item in children(node)):
        return False
    runs = children(node, W, "r")
    if any(item.localName not in {"rPr", "t", "lastRenderedPageBreak"} or item.namespaceURI != W
           for run in runs for item in children(run)):
        return False
    remainder = len(prefix)
    for segment in (item for run in runs for item in children(run, W, "t")):
        for child in segment.childNodes:
            if child.nodeType == child.TEXT_NODE:
                eaten = min(remainder, len(child.data))
                if eaten == len(child.data):
                    segment.removeChild(child).unlink()
                else:
                    child.data = child.data[eaten:]
                remainder -= eaten
                if remainder == 0:
                    return True
    return False


def apply_styles(package, profile, analysis=None, overrides=None, drawings=True):
    analysis = analysis or analyze_package(package)
    from .word import numbered_paragraph_styles
    list_styles = numbered_paragraph_styles(package)
    manager = StyleManager(package, profile)
    ids = manager.apply()
    defaults = [value(s, "styleId") for s in children(manager.root, W, "style")
                if value(s, "type") == "paragraph" and value(s, "default") not in {"", "0", "false", "off"}]
    body = first(package.document.documentElement, W, "body")
    blocks = children(body)
    heading_num = None
    heading_sequence = [0] * 9
    # When a previously unnumbered visual chapter is inferred before an
    # ordinary 1..N heading sequence, numbering the new chapter makes the
    # old literal numbers stale. Renumber only a strictly consecutive simple
    # series; gaps and nonstandard identifiers stay preserved for review.
    inferred_chapter = False
    simple_h1 = []
    for block in analysis["blocks"]:
        override = (overrides or {}).get(str(block["id"]), {})
        role = override.get("kind", block["kind"])
        level = override.get("level", block["level"]) or 1
        if role != "heading" or level != 1:
            continue
        node = blocks[block["id"]]
        if (node.namespaceURI, node.localName) != (W, "p"):
            continue
        match = re.match(r"^\s*(\d{1,3})[.)]?\s+(?=\S)", text(node))
        if match:
            simple_h1.append(int(match[1]))
        elif "visual_plus_chapter_and_explicit_page_break" in block.get("evidence", []):
            inferred_chapter = True
    renumber_inferred_chapter = bool(
        inferred_chapter and simple_h1
        and simple_h1 == list(range(1, len(simple_h1) + 1)))
    for block in analysis["blocks"]:
        node = blocks[block["id"]]
        override = (overrides or {}).get(str(block["id"]), {})
        role = override.get("kind", block["kind"])
        level = override.get("level", block["level"]) or 1
        if (node.namespaceURI, node.localName) != (W, "p") or not 1 <= level <= 9:
            continue
        if role == "heading":
            previous_is_toc = block["id"] > 0 and analysis["blocks"][block["id"] - 1]["kind"] == "toc"
            props = assign(node, ids[f"Heading{level}"], preserve_breaks=previous_is_toc)
            if level == 1:
                ensure(props, "pageBreakBefore", {"val": int(profile.get("chapter_new_page", True))})
            prefix = re.match(r"^(\s*(\d{1,3}(?:\.\d{1,3})*)[.)]?\s+)(?=\S)", text(node))
            next_sequence = list(heading_sequence)
            next_sequence[level-1] += 1
            next_sequence[level:] = [0] * (9-level)
            generated = ".".join(map(str,next_sequence[:level])) if all(next_sequence[:level]) else ""
            # Only replace an explicit number with the same rendered number.
            # Gaps / unusual hierarchy may be intentional cross-reference IDs.
            local_step = bool(prefix and generated and level==2 and "local_solution_step" in block.get("evidence", [])
                              and re.fullmatch(r'\s*\d{1,2}\)\s+',prefix[1]) and prefix[2]==generated.split('.')[-1])
            literal_number = False
            if prefix:
                mismatch = prefix[2] != generated and not local_step
                if mismatch:
                    if (renumber_inferred_chapter
                            and re.fullmatch(r'\s*\d{1,3}[.)]?\s+', prefix[1])
                            and strip_simple_prefix(node, prefix[1])):
                        package.warnings.append("heading_numbering_renumbered_review")
                    else:
                        literal_number = True
                elif not strip_simple_prefix(node, prefix[1]):
                    literal_number = True
            for run in children(node, W, "r"):
                remove(run, "lastRenderedPageBreak")
            if literal_number:
                # Direct numId 0 suppresses any inherited heading numbering.
                apply_number(props,"0",level-1)
                package.warnings.append("heading_numbering_preserved_review")
            else:
                if heading_num is None:
                    heading_num = numbering(package, "fkgost Headings", 9, ids)
                apply_number(props, heading_num, level - 1)
                heading_sequence = next_sequence
        elif role == "unnumbered_heading":
            props = assign(node, ids["FKUnnumbered"], keep_list=False)
            ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
        elif role == "unnumbered_subheading":
            assign(node, ids["FKUnnumberedSub"], keep_list=False, preserve_breaks=False)
        elif role == "table_label":
            assign(node, ids["FKTableCaption"], keep_list=False)
        elif role == "appendix":
            assign(node, ids["FKAppendix"], keep_list=False)
        elif role == "list":
            props = assign(node, ids["Normal"], keep_list=True, list_styles=list_styles)
            remove(props, "tabs", "ind")
            ensure(props, "ind", {"left": 0, "right": 0, "firstLine": profile["first_line_twips"]})
            ensure(props, "snapToGrid", {"val": 0})
            ensure(props, "adjustRightInd", {"val": 0})
            ensure(props, "spacing", {"before": 0, "after": 0, "line": profile.get("body_line", 360), "lineRule": "auto", "beforeAutospacing": 0, "afterAutospacing": 0})
            ensure(props, "jc", {"val": "both"})
        elif role in {"paragraph", "blank"}:
            assign(node, ids["Normal" if role == "paragraph" else "FKBlank"], list_styles=list_styles)
        elif (role == "candidate_heading" and ids["Normal"] == "Normal" and defaults == ["Normal"]
              and first(first(node, W, "pPr"), W, "pStyle") is None
              and directly_bold_heading(node, text(node).strip())):
            # A visual-only candidate loses direct bold on export. Make its
            # implicit default explicit now, as a second pass would. Do not
            # change recognition, promote a heading or replace authored styles.
            ensure(ensure(node, "pPr"), "pStyle", {"val": "Normal"})
        elif role == "math":
            assign(node, ids["FKEquation"])
            if node.getElementsByTagNameNS(M, "oMathPara"):
                # The math paragraph owns its own centering. Do not indent its Word container.
                assign(node, ids["FKCenter"])
        elif drawings and role in {"chart", "picture"}:
            assign(node, ids["Normal" if text(node).strip() else "FKFigure"])
        if role in {"heading", "unnumbered_heading", "unnumbered_subheading", "appendix"}:
            props = ensure(node, "pPr")
            ensure(props, "jc", {"val": "center"})
            ensure(props, "ind", {"left": 0, "right": 0, "firstLine": 0})
            ensure(props, "keepNext", {"val": 1})
            ensure(props, "keepLines", {"val": 1})
            ensure(props, "outlineLvl", {"val": level - 1 if role == "heading" else (1 if role == "unnumbered_subheading" else 0)})
            ensure(props, "pageBreakBefore", {"val": int(role in {"unnumbered_heading", "appendix"} or (level == 1 and profile.get("chapter_new_page", True)))})
            for run_props in [ensure(props, "rPr")] + [ensure(run, "rPr") for run in node.getElementsByTagNameNS(W, "r") if children(run, W, "t")]:
                formatting(run_props, profile["font"], 28)
                ensure(run_props, "b", {"val": 1})
                ensure(run_props, "bCs", {"val": 1})
                ensure(run_props, "i", {"val": 0})
                ensure(run_props, "iCs", {"val": 0})
        if role in {"paragraph", "heading", "unnumbered_heading", "appendix"}:
            for run in node.getElementsByTagNameNS(W, "r"):
                if not children(run, W, "t"):
                    continue
                props = first(run, W, "rPr")
                if props is not None:
                    remove(props, "rFonts", "color", "sz", "szCs")
    for index, block in enumerate(analysis["blocks"]):
        override = (overrides or {}).get(str(index), {})
        role = override.get("kind", block["kind"])
        level = override.get("level", block["level"]) or 1
        if role != "unnumbered_subheading" and not (role == "heading" and level > 1):
            continue
        node = blocks[index]
        # Compact algorithm-style subsection sequences (heading directly followed
        # by a numbered list) rather than pushing a few steps onto a new page.
        if (index and index + 1 < len(blocks) and
                analysis["blocks"][index - 1]["kind"] == "list" and
                analysis["blocks"][index + 1]["kind"] == "list"):
            continue
        prior = blocks[index - 1] if index else None
        if prior is not None and prior.namespaceURI == W and prior.localName == "p" and all(
            item.localName in {"pPr", "r"} for item in children(prior)
        ) and not text(prior).strip() and not any(
            prior.getElementsByTagNameNS(W, tag) for tag in ("br", "drawing", "sectPr", "fldChar")
        ):
            spacer = prior
        else:
            spacer = element(body, "p")
            body.insertBefore(spacer, node)
        props = assign(spacer, ids["FKBlank"], preserve_breaks=False)
        ensure(props, "keepNext", {"val": 1})
    if first(body, W, "sectPr") is None:
        ensure(body, "sectPr")
    from .analyze import protected_front
    front = protected_front(body)
    protected_sections = {x for n in front for x in n.getElementsByTagNameNS(W,"sectPr")}
    for section in package.document.getElementsByTagNameNS(W, "sectPr"):
        if section in protected_sections: continue
        size = ensure(section, "pgSz")
        if value(size, "orient") != "landscape":
            attr(size, "w", profile["page_twips"][0])
            attr(size, "h", profile["page_twips"][1])
            ensure(section, "pgMar", profile["margins_twips"])
    # Explicit list layout overrides Word numbering defaults, without changing counters or labels.
    from .word import rel_part
    path = rel_part(package, "numbering")
    if path:
        dom = package.dom(path); root = dom.documentElement
        nums = {value(n, "numId"): n for n in children(root, W, "num")}
        abstracts = {value(n, "abstractNumId"): n for n in children(root, W, "abstractNum")}
        for block, node in zip(analysis["blocks"], blocks):
            if block["kind"] != "list" or node.localName != "p": continue
            num = first(first(node,W,"pPr"),W,"numPr")
            concrete = nums.get(value(first(num,W,"numId")))
            if concrete is None: continue
            abstract = abstracts.get(value(first(concrete,W,"abstractNumId")))
            level = value(first(num,W,"ilvl")) or "0"
            levels = list(children(abstract,W,"lvl")) if abstract is not None else []
            for override in children(concrete,W,"lvlOverride"):
                if value(override,"ilvl")==level and first(override,W,"lvl") is not None:
                    levels.append(first(override,W,"lvl"))
            for lvl in levels:
                if value(lvl,"ilvl") != level: continue
                pp = ensure(lvl,"pPr"); remove(pp,"ind","tabs")
                ensure(pp,"ind",{"left":0,"right":0,"firstLine":profile["first_line_twips"]})
                suffix = ensure(lvl,"suff",{"val":"space"})
                # Older exports appended this after rPr, which invalidates
                # CT_Lvl in Word. Reposition that same marker, not the list.
                later = {'lvlText','lvlPicBulletId','legacy','lvlJc','pPr','rPr'}
                siblings = children(lvl, W)
                if any(c.localName in later for c in siblings[:siblings.index(suffix)]):
                    insert(lvl, suffix)
        save(package,path,dom)
    save(package, package.main, package.document)
    return ids
