import { readFileSync,readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { loadPyodide } from '../dist/runtime-0.27.0/pyodide.mjs';
const file=readdirSync('dist/assets').find(x=>x.startsWith('worker-')&&x.endsWith('.js'));
const bundle=readFileSync('dist/assets/'+file,'utf8');
// Packaged local bundle uses a JSON literal embedded at the beginning.
const marker='const R=';const start=bundle.indexOf(marker)+marker.length;
const end=bundle.indexOf(',I=',start);if(start<marker.length||end<0)throw Error('Missing embedded core map');
const mods=JSON.parse(bundle.slice(start,end));
const expected=readdirSync('engine_py/fkgost').filter(x=>x.endsWith('.py'));
if(Object.keys(mods).length!==expected.length)throw Error('Different module count');
for(const [path,content] of Object.entries(mods))if(readFileSync(path,'utf8')!==content)throw Error('Source mismatch '+path);
console.log('Packaged modules match source:',expected.length);
const py=await loadPyodide({indexURL:resolve('dist/runtime-0.27.0')+'/'});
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
