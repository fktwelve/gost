// Local-only DOCX repair of e46+ worker. This is not a Vite build.
// Pass source/ of the pristine e46+ archive. Verify all baseline modules before touching bytes.
import { readFileSync, writeFileSync, readdirSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';
const base=process.argv[2];if(!base)throw Error('Supply pristine e46+ source directory');
import { createHash } from 'node:crypto';
import ts from 'typescript';
const assets='dist/assets/';
const only=(re)=>{const a=readdirSync(assets).filter(x=>re.test(x));if(a.length!==1)throw Error('Unexpected assets: '+a);return a[0];};
const worker=only(/^worker-.*\.js$/), index=only(/^index-.*\.js$/);
const js=readFileSync(assets+worker,'utf8');
const sf=ts.createSourceFile(worker,js,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS);
const literal=n=>ts.isStringLiteral(n)||ts.isNoSubstitutionTemplateLiteral(n);
const path=n=>n.replace(/^(?:\.\.\/)+/,'');
const maps=[];
function visit(n){if(ts.isObjectLiteralExpression(n)&&n.properties.length>1&&n.properties.every(p=>ts.isPropertyAssignment(p)&&ts.isStringLiteral(p.name)&&/^engine_py\/fkgost\/[a-z_]+\.py$/.test(path(p.name.text))))maps.push(n);ts.forEachChild(n,visit);}
visit(sf);if(maps.length!==1)throw Error('Expected one module map');
const map=maps[0];let scope=map.parent;while(scope&&!ts.isBlock(scope)&&!ts.isSourceFile(scope))scope=scope.parent;
const bindings=new Map();for(const st of scope.statements){if(!ts.isVariableStatement(st))continue;for(const d of st.declarationList.declarations)if(ts.isIdentifier(d.name)&&d.initializer&&literal(d.initializer))bindings.set(d.name.text,d.initializer.text);}
const mods={},changes=[];for(const p of map.properties){const file=path(p.name.text);const old=literal(p.initializer)?p.initializer.text:bindings.get(p.initializer.text);const baseline=readFileSync(join(base,file),'utf8');if(old!==baseline)throw Error('Original embedded module differs: '+file);mods[p.name.text]=readFileSync(file,'utf8');if(old!==mods[p.name.text])changes.push(file);}
const expected=['engine_py/fkgost/autonomous.py','engine_py/fkgost/fields.py'];if(JSON.stringify(changes.sort())!==JSON.stringify(expected))throw Error('Unexpected module changes: '+changes);
const patched=js.slice(0,map.getStart(sf))+JSON.stringify(mods)+js.slice(map.end);
const parsed=ts.createSourceFile('patched.js',patched,ts.ScriptTarget.Latest,true,ts.ScriptKind.JS);if(parsed.parseDiagnostics.length)throw Error('Patched syntax invalid');
const hash=s=>createHash('sha256').update(s).digest('hex').slice(0,12);
const newWorker='worker-'+hash(patched)+'.js';
const replace=(s,a,b)=>{if(s.split(a).length!==2)throw Error('Expected exactly one reference: '+a);return s.replace(a,b);};
const indexJS=replace(readFileSync(assets+index,'utf8'),worker,newWorker);
const newIndex='index-'+hash(indexJS)+'.js';const html=replace(readFileSync('dist/index.html','utf8'),index,newIndex);
writeFileSync(assets+newWorker,patched);writeFileSync(assets+newIndex,indexJS);writeFileSync('dist/index.html',html);unlinkSync(assets+worker);unlinkSync(assets+index);
console.log(JSON.stringify({mode:'local preview only; NOT Vite',baselineModules:Object.keys(mods).length,changes,worker:newWorker,index:newIndex}));
