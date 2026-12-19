import assert from 'node:assert/strict';
import {detectGrids,assignGrid,gridHasUnexplainedInk} from '../src/pdf/grid.ts';
const w=400,h=300, pixels=new Uint8ClampedArray(w*h*4).fill(255);
const set=(x,y)=>{const i=(y*w+x)*4;pixels[i]=pixels[i+1]=pixels[i+2]=0;};
function table(x,y){for(let j=0;j<3;j++){for(let a=x;a<=x+100;a++)set(a,y+j*25);for(let b=y;b<=y+50;b++)set(x+j*50,b);}}
table(20,30);table(220,30);
const g=detectGrids(pixels,w,h,1);assert.equal(g.length,2);
const boxes=[{x0:25,y0:35,x1:50,y1:45,baselinePt:43,text:'Name',id:0},{x0:75,y0:35,x1:100,y1:45,baselinePt:43,text:'Value',id:1},{x0:25,y0:60,x1:50,y1:70,baselinePt:68,text:'A',id:2},{x0:75,y0:60,x1:110,y1:70,baselinePt:68,text:'0,000012',id:3}];
assert.deepEqual(assignGrid(g[0],boxes).rows,[['Name','Value'],['A','0,000012']]);
assert.throws(()=>assignGrid(g[0],[...boxes,{x0:55,y0:35,x1:85,y1:45,baselinePt:43,text:'cross',id:4}]));
assert.equal(gridHasUnexplainedInk(g[0],boxes,pixels,w,h,1),false);
for(let x=28;x<67;x++)set(x,52-(x%4));
assert.equal(gridHasUnexplainedInk(g[0],boxes,pixels,w,h,1),true);
assert.throws(()=>assignGrid(g[1],[]));
const split=[...boxes.slice(0,3),{x0:75,y0:60,x1:95,y1:70,baselinePt:68,text:'0,000',id:3},{x0:95,y0:60,x1:110,y1:70,baselinePt:68,text:'012',id:4}];
assert.equal(assignGrid(g[0],split).rows[1][1],'0,000012');
const signed=[...boxes.slice(0,3),
  {x0:79,y0:56,x1:110,y1:70,baselinePt:68,text:'245.89',id:4},
  {x0:75,y0:61,x1:79,y1:69,baselinePt:68,text:'-',id:3}];
assert.equal(assignGrid(g[0],signed).rows[1][1],'-245.89');
const single=new Uint8ClampedArray(w*h*4).fill(255);
const dot=(x,y)=>{const j=(y*w+x)*4;single[j]=single[j+1]=single[j+2]=0;};
for(let x=20;x<=120;x++){dot(x,30);dot(x,55);}for(let y=30;y<=55;y++){dot(20,y);dot(70,y);dot(120,y);}
const one=detectGrids(single,w,h,1);assert.equal(one.length,1);assert.deepEqual(assignGrid(one[0],boxes.slice(0,2)).rows,[['Name','Value']]);
console.log('PASS: independent tables, original number, crossing rejected, no silent graph ink, empty grid rejected');

const sparse={x0:20,x1:170,y0:30,y1:105,xs:[20,70,120,170],ys:[30,55,80,105]};
const anchors=boxes.map((b,i)=>({...b,x0:b.x0+(i%2)*50,x1:b.x1+(i%2)*50,y0:b.y0+(i>=2?25:0),y1:b.y1+(i>=2?25:0)}));
assert.deepEqual(assignGrid(sparse,anchors).rows,[['Name','','Value'],['','',''],['A','','0,000012']]);
assert.throws(()=>assignGrid(sparse,anchors.slice(0,3)));
assert.throws(()=>assignGrid(sparse,anchors.map(b=>({...b,text:'label'}))));
