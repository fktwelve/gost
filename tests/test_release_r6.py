import json,os,unittest,hashlib,io,zipfile
from pathlib import Path
from engine_py.fkgost.autonomous import analyze,format_docx
from engine_py.fkgost.opc import Package,W,M,C,children,first
from engine_py.fkgost.word import value
from engine_py.fkgost.analyze import text
from engine_py.fkgost.integrity import fingerprint
from engine_py.fkgost.bibliography import locate_entries
PROFILE=json.loads((Path(__file__).resolve().parents[1]/'profiles/default.json').read_text())
ROOT=os.environ.get('FKGOST_PRIVATE_FIXTURES')
@unittest.skipUnless(ROOT,'Private test corpus is not distributed')
class RealCorpus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.results=[]
        for f in sorted(Path(ROOT).glob('*.docx')):
            raw=f.read_bytes(); a=analyze(raw,PROFILE)
            result=format_docx(raw,PROFILE,{'source_digest':a['source_digest']})
            cls.results.append((f,raw,result))
    def test_six_files(self):self.assertGreaterEqual(len(self.results),6)
    def test_valid_packages(self):
        for f,raw,r in self.results:
            with self.subTest(f=f.name):
                self.assertEqual(r['audit']['status'],'PASS'); self.assertEqual(r['field_update_state'],'estimated')
                self.assertIsNone(zipfile.ZipFile(io.BytesIO(r['bytes'])).testzip())
    def test_protected_objects(self):
        for f,raw,r in self.results:
            with self.subTest(f=f.name):
                a,b=Package(raw),Package(r['bytes'])
                for key,data in a.parts.items():
                    if '/media/' in key or '/embeddings/' in key:self.assertEqual(data,b.parts[key])
                for ns,t in [(M,'oMath'),(W,'drawing'),(C,'chart')]:
                    self.assertEqual(len(a.document.getElementsByTagNameNS(ns,t)),len(b.document.getElementsByTagNameNS(ns,t)))
                self.assertEqual(list(map(fingerprint,a.document.getElementsByTagNameNS(M,'oMath'))),list(map(fingerprint,b.document.getElementsByTagNameNS(M,'oMath'))))
    def test_bibliography(self):
        for f,raw,r in self.results:
            p=Package(r['bytes'])
            for n in locate_entries(p).values():
                with self.subTest(f=f.name,entry=text(n)[:40]):
                    pr=first(n,W,'pPr');self.assertEqual(value(first(pr,W,'spacing'),'line'),'360');self.assertEqual(value(first(pr,W,'ind'),'firstLine'),'709')
