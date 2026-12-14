import { readFileSync } from 'node:fs';
import {loadLocalPyodide} from './node_pyodide_probe.mjs';
import {embeddedCore} from './embedded_core.mjs';
const mods=embeddedCore();
console.log('Packaged modules match source:',Object.keys(mods).length);
const py=await loadLocalPyodide();
py.FS.mkdirTree('/home/pyodide/fkgost');for(const [path,content] of Object.entries(mods))py.FS.writeFile('/home/pyodide/fkgost/'+path.split('/').pop(),content);
py.runPython(`import json, io, zipfile
from fkgost.autonomous import analyze, format_docx
def check(data,profile):
    p=json.loads(profile); b=bytes(data); a=analyze(b,p)
    r=format_docx(b,p,{'source_digest':a['source_digest']}); assert r['audit']['status']=='PASS'
    assert zipfile.ZipFile(io.BytesIO(r['bytes'])).testzip() is None
    return json.dumps(r['layout'])`);
const check=py.globals.get('check'),profile=readFileSync('profiles/default.json','utf8');
for(const f of process.argv.slice(2)){const b=py.toPy(new Uint8Array(readFileSync(f)));console.log(f.split('/').pop(),check(b,profile));b.destroy?.();}check.destroy();
