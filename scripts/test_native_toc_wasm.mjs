// Real packaged Python engine under bundled Pyodide, not a Vite/DOM test.
// Generate fixture with: python -c "from tests.test_release_native_toc_cache import fixture;open('/tmp/native-toc.docx','wb').write(fixture())"
import {readFileSync} from 'node:fs';
if(process.argv.length!==3)throw Error('Supply generated native TOC fixture');
import {loadLocalPyodide} from './node_pyodide_probe.mjs';
import {embeddedCore} from './embedded_core.mjs';
const mods=embeddedCore();
const py=await loadLocalPyodide();
py.FS.mkdirTree('/home/pyodide/fkgost');for(const [path,content] of Object.entries(mods)){
 if(readFileSync(path,'utf8')!==content)throw Error('Source mismatch '+path);
 py.FS.writeFile('/home/pyodide/fkgost/'+path.split('/').pop(),content);
}
py.runPython(`import json
from fkgost.autonomous import format_docx
from fkgost.opc import Package,W
from fkgost.analyze import text
from fkgost.word import value
def check(data,profile):
    p=json.loads(profile); b=bytes(data)
    for _ in range(2):
        r=format_docx(b,p); b=r['bytes']; pkg=Package(b)
        links=[text(h) for h in pkg.document.getElementsByTagNameNS(W,'hyperlink') if value(h,'anchor')=='_Toc123']
        assert links==['Раздел','2'],links
        assert r['field_update_state']=='estimated'
    return 'PASS: native TOC 99 -> 2, repeat stable; cached numbers estimated'`);
const fn=py.globals.get('check'),data=py.toPy(new Uint8Array(readFileSync(process.argv[2])));
console.log(fn(data,readFileSync('profiles/default.json','utf8')));fn.destroy();data.destroy();
