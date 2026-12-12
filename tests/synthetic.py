"""Generate a small synthetic report and compare unpacked parts."""
from io import BytesIO
from pathlib import Path
from random import Random
import sys
from zipfile import ZIP_DEFLATED, ZipFile

PKG = "http://schemas.openxmlformats.org/package/2006/"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def package(parts, relationships):
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        types = "".join(f'<Override PartName="/{name}" ContentType="{kind}"/>' for name, (_, kind) in parts.items())
        archive.writestr("[Content_Types].xml",
                         f'<Types xmlns="{PKG}content-types"><Default Extension="rels" '
                         f'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>{types}</Types>')
        for name, (payload, _) in parts.items():
            archive.writestr(name, payload)
        for name, links in relationships.items():
            records = "".join(f'<Relationship Id="rId{i}" Type="{REL}{kind}" Target="{target}"/>'
                              for i, (kind, target) in enumerate(links, 1))
            archive.writestr(name, f'<Relationships xmlns="{PKG}relationships">{records}</Relationships>')
    return data.getvalue()


def sample(extra_bytes=0):
    mime = "application/vnd.openxmlformats-officedocument."
    sheet = (f'<worksheet xmlns="{S}"><sheetData><row r="1">'
             '<c r="A1"><v>12.5</v></c></row></sheetData></worksheet>')
    xlsx = package({
        "xl/workbook.xml": (f'<workbook xmlns="{S}" xmlns:r="{REL[:-1]}"><sheets>'
                            '<sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>',
                            mime + "spreadsheetml.sheet.main+xml"),
        "xl/worksheets/sheet1.xml": (sheet, mime + "spreadsheetml.worksheet+xml"),
    }, {
        "_rels/.rels": [("officeDocument", "xl/workbook.xml")],
        "xl/_rels/workbook.xml.rels": [("worksheet", "worksheets/sheet1.xml")],
    })
    document = f'''<w:document xmlns:w="{W}" xmlns:m="{M}" xmlns:wp="{WP}" xmlns:a="{A}" xmlns:c="{C}" xmlns:r="{REL[:-1]}">
<w:body><w:p><w:r><w:t>Испытание 12,5 кПа</w:t></w:r></w:p>
<w:p><m:oMath><m:r><m:t>x=12.5</m:t></m:r></m:oMath></w:p>
<w:tbl><w:tblPr/><w:tblGrid><w:gridCol w:w="2000"/></w:tblGrid>
<w:tr><w:tc><w:p><w:r><w:t>12,5</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
<w:p><w:r><w:drawing><wp:inline><wp:extent cx="3600000" cy="1800000"/>
<wp:docPr id="1" name="Synthetic chart"/><a:graphic><a:graphicData uri="{C}">
<c:chart r:id="rId1"/></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>
<w:sectPr/></w:body></w:document>'''
    chart = f'''<c:chartSpace xmlns:c="{C}" xmlns:r="{REL[:-1]}">
<c:chart><c:plotArea><c:layout/><c:barChart><c:barDir val="col"/><c:grouping val="clustered"/>
<c:ser><c:idx val="0"/><c:order val="0"/><c:val><c:numRef><c:f>Data!$A$1</c:f>
<c:numCache><c:formatCode>General</c:formatCode><c:ptCount val="1"/><c:pt idx="0"><c:v>12.5</c:v></c:pt>
</c:numCache></c:numRef></c:val></c:ser><c:axId val="1"/><c:axId val="2"/></c:barChart>
<c:catAx><c:axId val="1"/><c:scaling><c:orientation val="minMax"/></c:scaling><c:axPos val="b"/>
<c:crossAx val="2"/><c:crosses val="autoZero"/></c:catAx><c:valAx><c:axId val="2"/>
<c:scaling><c:orientation val="minMax"/></c:scaling><c:axPos val="l"/><c:crossAx val="1"/>
<c:crosses val="autoZero"/></c:valAx></c:plotArea></c:chart>
<c:externalData r:id="rId1"><c:autoUpdate val="0"/></c:externalData></c:chartSpace>'''
    parts = {
        "word/document.xml": (document, mime + "wordprocessingml.document.main+xml"),
        "word/charts/chart1.xml": (chart, mime + "drawingml.chart+xml"),
        "word/embeddings/data.xlsx": (xlsx, mime + "spreadsheetml.sheet"),
    }
    if extra_bytes:
        parts["fkgost-synthetic.bin"] = (Random(12).randbytes(extra_bytes), "application/octet-stream")
    return package(parts, {
        "_rels/.rels": [("officeDocument", "word/document.xml")],
        "word/_rels/document.xml.rels": [("chart", "charts/chart1.xml")],
        "word/charts/_rels/chart1.xml.rels": [("package", "../embeddings/data.xlsx")],
    })


def parts(path):
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError("CRC mismatch")
        return {name: archive.read(name) for name in archive.namelist()}


if __name__ == "__main__":
    if sys.argv[1] == "--validate-rounded":
        import json
        from engine_py.fkgost.integrity import validate

        source, output = (Path(path).read_bytes() for path in sys.argv[2:])
        audit = validate(source, output, {"expected_tables": [((("12,500", ()),),)]})
        print(json.dumps(audit, ensure_ascii=False))
        raise SystemExit(0 if audit["status"] == "PASS" else 1)
    if sys.argv[1] == "--semantic":
        from engine_py.fkgost.integrity import fingerprint
        from engine_py.fkgost.opc import safe_xml
        left, right = parts(sys.argv[2]), parts(sys.argv[3])
        if left.keys() != right.keys():
            raise SystemExit("Package part names differ")
        for path in left:
            if left[path] == right[path]:
                continue
            if (not path.endswith((".xml", ".rels"))
                    or fingerprint(safe_xml(left[path]).documentElement)
                    != fingerprint(safe_xml(right[path]).documentElement)):
                raise SystemExit(f"Parts differ: {path}")
    elif sys.argv[1] == "--large":
        Path(sys.argv[2]).write_bytes(sample(5 * 1024 * 1024))
    elif len(sys.argv) == 2:
        Path(sys.argv[1]).write_bytes(sample())
    else:
        if parts(sys.argv[1]) != parts(sys.argv[2]):
            raise SystemExit("Unpacked parts differ")
