"""Generate synthetic Writer regression inputs; never reads any user file."""
from pathlib import Path
import shutil
import subprocess
import sys
import fitz
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

out=Path(sys.argv[1]).resolve();out.mkdir(parents=True,exist_ok=True)
writer=shutil.which("soffice") or shutil.which("libreoffice")
assert writer, "PDF Writer regression requires LibreOffice Writer and Liberation Serif"
widths=[Cm(3.3),Cm(4.5),Cm(5.4)]
entries=[["Номер","Температура","Градиент"]]+[[f'C-{v:03d}',f'{250+v},{v+2:03d}',f'−00{v},{9+v:03d}']for v in range(1,43)]

def table(d,values):
    t=d.add_table(len(values),len(widths),style="Table Grid")
    t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
    for c,w in zip(t.columns,widths,strict=True):c.width=w
    for row,data in zip(t.rows,values,strict=True):
        for c,w,val in zip(row.cells,widths,data,strict=True):c.width=w;c.text=val
    repeat=OxmlElement("w:tblHeader");repeat.set(qn("w:val"),"1");t.rows[0]._tr.get_or_add_trPr().append(repeat)
    return t

def make(kind):
    d=Document();s=d.sections[0]
    s.page_width=Cm(21);s.page_height=Cm(29.7);s.left_margin=Cm(2.5);s.right_margin=Cm(1.5);s.top_margin=s.bottom_margin=Cm(2)
    s=d.styles["Normal"];s.font.name="Liberation Serif";s.font.size=Pt(14)
    s.paragraph_format.line_spacing=1.5;s.paragraph_format.space_before=s.paragraph_format.space_after=Pt(0)
    d.add_paragraph("Скважина 000018. Контрольная запись 000412.")
    d.add_paragraph("Таблица 1 – Суточные наблюдения")
    t=table(d,entries)
    if kind=="missing":
        t.rows[31].cells[1].text=""
    d.add_paragraph("Завершено. Поправка −004,070 МПа; лист 0412.")
    if kind=="two":
        d.add_page_break()
        d.add_paragraph("Таблица 2 – Независимые измерения")
        table(d,[entries[0],*[ [f'I-{v:03d}',f'{v},001',f'−{v},012']for v in range(1,9)]])
        d.add_paragraph("Отдельное испытание завершено.")
    target=out/(kind+".docx");d.save(target);return target

files=[make(x)for x in ["normal","two","missing"]]
opt='pdf:writer_pdf_Export:{"UseTaggedPDF":{"type":"boolean","value":"true"},"SelectPdfVersion":{"type":"long","value":"17"}}'
p=subprocess.run([writer,"-env:UserInstallation="+(out/"profile").as_uri(),"--headless","--norestore","--convert-to",opt,"--outdir",str(out),*map(str,files)],capture_output=True,timeout=80,check=True)
for path in files:
    file=path.with_suffix(".pdf")
    assert file.is_file(),(path,p.stdout,p.stderr)
    raw=file.read_bytes()
    assert raw.startswith(b'%PDF-1.7\n'), "Writer fixture must use supported classic PDF"
    with fitz.open(file)as pdf:
        assert len(pdf)>1 and "/StructTreeRoot"in pdf.xref_object(pdf.pdf_catalog()), "Writer fixture must be tagged and span pages"
        assert pdf[1].get_text().splitlines()[:3]==entries[0], "Writer must actually repeat the physical header"
