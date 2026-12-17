import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import { createHash } from 'node:crypto';
import path from 'node:path';
import { chromium } from 'playwright';

const out=path.resolve(process.argv[2]??'android-qa');
await fs.mkdir(out,{recursive:true});
const pkg='com.android.chrome';
const adb=(...a)=>execFileSync('adb',a,{encoding:'utf8',timeout:20_000});
const py=(...a)=>execFileSync('python3',a,{encoding:'utf8',timeout:120_000});
const name='fkgost-android-qa.docx';
const src=path.join(out,name);
py('-c','from pathlib import Path; import sys; from tests.test_references import report; Path(sys.argv[1]).write_bytes(report())', src);
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const app='http://127.0.0.1:4173/gost/';
const listing=adb('shell','pm','path',pkg);
assert.match(listing,/^package:.*\.apk/m,'Official Android emulator must actually have Chrome installed');
const version=adb('shell','dumpsys','package',pkg).match(/versionName=([^\s]+)/)?.[1];
assert.ok(version,'Chrome package version missing');
const serial=adb('get-serialno').trim();
assert.match(serial,/^emulator-\d+$/,'Run only on a disposable Android emulator');
const platformRelease=adb('shell','getprop','ro.build.version.release').trim();
const sdk=adb('shell','getprop','ro.build.version.sdk').trim();
const fingerprint=adb('shell','getprop','ro.build.fingerprint').trim();
assert.equal(sdk,'35','Expected Android SDK 35');
assert.equal((await fetch('http://127.0.0.1:4173/gost/')).status,200,'Expected running local candidate');
// Android's 10.0.2.2 alias isn't a trustworthy origin. Keep the candidate
// on genuine loopback, without allowing insecure downloads or changing Chrome.
adb('reverse','--no-rebind','tcp:4173','tcp:4173');
process.once('exit',()=>adb('reverse','--remove','tcp:4173'));
adb('shell','mkdir','-p','/sdcard/Download');
adb('push',src,'/sdcard/Download/'+name);
adb('shell','am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE','-d','file:///sdcard/Download/'+name);
const launch=()=>adb('shell','am','start','-W','-a','android.intent.action.VIEW','-d',app,'-p',pkg);
console.log(launch());
const debugPort=adb('forward','tcp:0','localabstract:chrome_devtools_remote').trim();
assert.match(debugPort,/^\d+$/);
const cdp='http://127.0.0.1:'+debugPort;
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let protocol;
const tryProtocol=async ()=> {
 try {
  const response=await fetch(cdp+'/json/version',{signal:AbortSignal.timeout(1000)});
  if(response.ok)return await response.json();
 } catch {}
};
for (let i=0;i<10&&!protocol;i++) { protocol=await tryProtocol(); if(!protocol)await sleep(500); }
if(!protocol){
 // Real fresh emulator only; dismiss optional account prompts using stock UI.
 // Do not change Chrome flags, permissions, or consent to terms.
 try { execFileSync('python3',['scripts/android-documents-picker.py','--chrome-first-run'],{stdio:'inherit',timeout:120_000}); } catch(e) { console.log('Optional first-run dismissals unavailable:',e.message); }
 // The first-run flow can already have opened our tab. A second VIEW may
 // create a duplicate and leave Playwright controlling a background page.
 for(let i=0;i<8&&!protocol;i++){protocol=await tryProtocol();if(!protocol)await sleep(500);}
 if(!protocol)console.log(launch());
}
for (let i=0;i<55&&!protocol;i++) {protocol=await tryProtocol();if(!protocol)await sleep(800);}
if(!protocol){
 for(const cmd of [['shell','pidof',pkg],['shell','dumpsys','activity','activities'],['forward','--list']]){
  try{const s=adb(...cmd);console.log(String(s).split(/\r?\n/).filter(x=>cmd.length!==4||/topResumedActivity|mResumedActivity|com\.android\.chrome/.test(x)).slice(0,12).join('\n'));}catch{}
 }
}
assert.ok(protocol,'Native Chrome DevTools not available after the official activity launch and optional dismissals.');
const browser=await chromium.connectOverCDP(cdp,{noDefaults:true,isLocal:false,timeout:30_000});
try{
 const [context]=browser.contexts();
 assert.ok(context,'Expected genuine Chrome app context');
 const visibility=async p=>p.evaluate(()=>document.visibilityState).catch(()=>'detached');
 const tabs=await Promise.all(context.pages().map(async p=>({p,visible:await visibility(p),candidate:p.url().startsWith(app)})));
 console.log('Android tab states',tabs.map(({visible,candidate})=>({visible,candidate})));
 const page=tabs.find(t=>t.candidate&&t.visible==='visible')?.p??tabs.find(t=>t.visible==='visible')?.p??tabs.at(-1)?.p;
 assert.ok(page,'No native Chrome tab. First-run UI may be blocking the test.');
 if(await visibility(page)!=='visible')await page.bringToFront();
 await page.waitForFunction(()=>document.visibilityState==='visible',null,{polling:200,timeout:15_000});
 const ua=await page.evaluate(()=>navigator.userAgent);
 assert.match(ua,/Android/); assert.match(ua,/Chrome\//);
 assert.equal(ua.includes('; wv)'),false,'Android WebView is not Chrome');
 const unexpected=[],errors=[];
 context.on('request',req=>{
  if(!req.url().startsWith(app)||req.method()!=='GET'||req.postData()||req.url().includes(name))unexpected.push(req.url());
 });
 page.on('pageerror',err=>errors.push(err.message));
 await page.goto(app,{waitUntil:'domcontentloaded'});
 assert.equal(await page.evaluate(()=>window.isSecureContext),true,'Expected Android loopback secure context');
 assert.equal(page.url(),app,'Expected exact Android candidate URL');
 assert.equal(await visibility(page),'visible','Android tab must be in the foreground');
 // Native system picker on Android; no File() injection or Playwright uploads in this positive path.
 const choose=page.getByRole('button',{name:'Выбрать файл'});
 const input=page.getByLabel('Исходный документ');
 // pick() resets the file input synchronously for same-name retries. Observe the
 // original trusted change, retaining the chosen File before React clears it.
 const observed=await input.evaluateHandle(el=>{
  const record={file:null,trusted:false};
  el.addEventListener('change',ev=>{
   record.trusted=ev.isTrusted && ev.target===el;
   record.file=el.files?.[0]??null;
  },{once:true,capture:true,passive:true});
  return record;
 });
 await choose.click({noWaitAfter:true});
 const picker=spawn('python3',['scripts/android-documents-picker.py',name],{stdio:'inherit'});
 await new Promise((resolve,reject)=>{
  picker.on('error',reject); picker.on('exit',(c)=>c===0?resolve():reject(new Error('Android file picker failed')));
 });
 await page.waitForFunction(rec=>rec.file!==null,observed,{timeout:20_000});
 const expectedHash=hash(await fs.readFile(src));
 const nativeFixture=await observed.evaluate(async ({file,trusted})=>({
  name:file.name,trusted,bytes:Array.from(new Uint8Array(await file.arrayBuffer()))
 }));
 await observed.dispose();
 assert.equal(nativeFixture.trusted,true,'Expected a trusted native selection event');
 assert.equal(nativeFixture.name,name);assert.equal(hash(Buffer.from(nativeFixture.bytes)),expectedHash);
 assert.equal(await page.getByRole('button',{name:'Оформить документ'}).count(),0);
 const link=page.getByRole('link',{name:'Скачать DOCX'});
 console.log('Android native picker delivered the expected fixture bytes.');
 try {
  await link.waitFor({timeout:100_000});
 } catch (error) {
  console.error('Android formatting state:', {
   status: await page.getByRole('status').allTextContents(),
   pageErrors: errors,
   visibility: await visibility(page),
  });
  throw error;
 }
 const claimed=await link.getAttribute('download');
 assert.match(claimed??'',/^fkgost-android-qa[\w.-]*\.docx$/i);
 assert.notEqual(claimed,name);
 const devicePath='/sdcard/Download/'+claimed;
 const files=()=>adb('shell','ls','-1','/sdcard/Download').replace(/\r/g,'').split('\n').filter(Boolean);
 assert.equal(files().includes(claimed),false,'Stale device output');
 console.log('Expected Android download:',claimed);
 await link.click();
 let previous='',inspected=false;
 const start=Date.now();
 for(;;){
  const names=files();
  const current=names.includes(claimed)?adb('shell','stat','-c','%s',devicePath).trim():'';
  if(current&&current===previous&&Number(current)>0)break;
  if(!inspected&&!current&&Date.now()-start>3000){
   inspected=true;
   execFileSync('python3',['scripts/android-documents-picker.py','--download',claimed],{stdio:'inherit',timeout:45_000});
  }
  if(Date.now()-start>60_000){
   console.log('Android synthetic download entries:',names.filter(n=>n.startsWith('fkgost-android-qa')));
   throw Error('No completed native Chrome download in Android shared Downloads');
  }
  previous=current;await sleep(1200);
 }
 const downloaded=path.join(out,'android-output.docx');
 adb('pull',devicePath,downloaded);
 const expected=path.join(out,'reference.docx');
 py('-m','scripts.process',src,expected,'--backend','estimate','--blank-title');
 py('-m','tests.synthetic','--semantic',downloaded,expected);
 const independentlyVerified=JSON.parse(py('-m','engine_py.fkgost.cli','validate',src,downloaded));
 assert.equal(independentlyVerified.status,'PASS','Independent DOCX validator did not pass');
 // Negative only: inject a real valid synthetic PDF to exercise the app's defensive boundary,
 // even though the native picker normally filters this file type.
 await page.goto(app+'#pdf-demo');
 assert.equal(await page.getByText('Попробовать PDF',{exact:true}).count(),0);
 assert.doesNotMatch(await input.getAttribute('accept')??'',/pdf/i);
 const width=await page.evaluate(()=>({inner:innerWidth,scroll:document.documentElement.scrollWidth}));
 assert.equal(width.inner,width.scroll,'Native Android viewport has horizontal overflow');
 const {PDFDocument}=await import('pdf-lib');
 const pdf=await PDFDocument.create(); pdf.addPage();
 await input.setInputFiles({name:'forbidden.pdf',mimeType:'application/pdf',buffer:Buffer.from(await pdf.save())});
 await page.getByRole('status').filter({hasText:'только DOCX'}).waitFor();
 assert.equal(await page.getByRole('link',{name:'Скачать DOCX'}).count(),0);
 assert.equal(await page.getByRole('button',{name:'Оформить документ'}).count(),0);
 assert.equal(await page.locator('.status .progress').count(),0);
 await page.goto(app);
 const drop=await page.evaluateHandle(bytes=>{
   const transfer=new DataTransfer();
   transfer.items.add(new File([Uint8Array.from(bytes)],'drop.pdf',{type:'application/pdf'}));
   return transfer;
 },Array.from(await pdf.save()));
 await page.locator('.dropzone').dispatchEvent('drop',{dataTransfer:drop});
 await page.getByRole('status').filter({hasText:'только DOCX'}).waitFor();
 assert.equal(await page.getByRole('link',{name:'Скачать DOCX'}).count(),0);
 await drop.dispose();
 assert.deepEqual(unexpected,[]); assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(out,'android-proof.json'),JSON.stringify({
  status:'PASS',platform:'Android emulator, not physical hardware',sdk,platformRelease,fingerprint,
  browserPackage:pkg,version,userAgent:ua,browserImplementation:protocol.Browser,
  verification:['native DocumentsUI selection','bytes verified from Chrome file input','native Chrome artifact pulled from Android Downloads','CPython semantic parity','DOCX structural audit','PDF off hash and actual PDF guard through picker and drop zone','native Android viewport without horizontal overflow','no page/context network exceptions or page JS errors'],
  inputSha256:expectedHash,downloadSha256:hash(await fs.readFile(downloaded)),
 },null,2)+'\n');
}finally{
 // Browser is an ephemeral hosted runner; no user Chrome/profile is connected.
 await browser.close().catch(()=>{});
}
