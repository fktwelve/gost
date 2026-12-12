import { readFileSync,readdirSync,writeFileSync } from 'node:fs';
import { join,resolve } from 'node:path';
import { loadPyodide } from '../dist/runtime-0.27.0/pyodide.mjs';
const py=await loadPyodide({indexURL:resolve('dist/runtime-0.27.0')+'/'});
py.FS.mkdirTree('/home/pyodide/fkgost');
for(const f of readdirSync('engine_py/fkgost').filter(f=>f.endsWith('.py')))py.FS.writeFile('/home/pyodide/fkgost/'+f,readFileSync('engine_py/fkgost/'+f,'utf8'));
py.runPython(`import json
from fkgost.autonomous import analyze,format_docx
def run(data,profile):
    p=json.loads(profile); b=bytes(data); a=analyze(b,p)
    r=format_docx(b,p,{'source_digest':a['source_digest']}); result=r.pop('bytes'); return json.dumps(r),result
`);
const fn=py.globals.get('run');const profile=readFileSync('profiles/default.json','utf8');
for(const input of process.argv.slice(2)){
 const raw=py.toPy(new Uint8Array(readFileSync(input)));const result=fn(raw,profile);const info=JSON.parse(result.get(0));const data=result.get(1);const output=data.toJs();writeFileSync(input+".wasm-result.docx",output);console.log(input,info.audit.status,JSON.stringify(info.layout),output.length);data.destroy();result.destroy();raw.destroy?.();
}
fn.destroy();
