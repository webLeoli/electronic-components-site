import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { trackAcceptedLead, rfqEntry } from '../src/lib/lead-analytics.js';
import { decodePartNumber, EXAMPLE_PARTS } from '../src/lib/fpga-part-decode.js';

test('lead events require accepted non-spam response and are deduplicated by receipt', () => {
  const events = [], store = new Map();
  global.window = { location: { pathname: '/rfq' }, gtag: (...a) => events.push(a), sessionStorage: {getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v)} };
  for (const r of [{}, {success:true,id:1}, {success:true,id:1,analyticsEligible:false}, {success:false,id:1,analyticsEligible:true}]) assert.equal(trackAcceptedLead(r),false);
  assert.equal(trackAcceptedLead({success:true,id:1,analyticsEligible:true},{lineCount:2,hasBom:true,entry:'decoder'}),true);
  assert.equal(trackAcceptedLead({success:true,id:1,analyticsEligible:true}),false);
  assert.equal(events.length,1);
  assert.deepEqual(events[0],['event','generate_lead',{method:'rfq_form',rfq_line_count:2,has_bom:true,rfq_entry:'decoder'}]);
  assert.equal(rfqEntry('customer@example.com'),'standard');
});
test('blocked storage and analytics errors do not break enquiry success', () => {
  global.window = {location:{pathname:'/rfq'},sessionStorage:{getItem(){throw Error('blocked');},setItem(){throw Error('blocked');}},gtag(){throw Error('blocked');}};
  assert.equal(trackAcceptedLead({success:true,id:2,analyticsEligible:true}),false);
  delete window.gtag;
  assert.equal(trackAcceptedLead({success:true,id:3,analyticsEligible:true}),true);
  assert.equal(window.dataLayer[0][1],'generate_lead');
  window.location.pathname='/admin/rfq';
  assert.equal(trackAcceptedLead({success:true,id:4,analyticsEligible:true}),false);
});
test('decoder preserves all shipped examples, normalization and unknown handling', () => {
  for (const example of EXAMPLE_PARTS) assert.ok(decodePartNumber(example),example);
  assert.equal(decodePartNumber(' xc7a35t-1cpg236c ').normalized,'XC7A35T-1CPG236C');
  assert.equal(decodePartNumber('unrecognized-part'),null);
  assert.equal(decodePartNumber('5CSEBA6U23I7').partial,false);
  assert.equal(decodePartNumber('ICE40HX4K-TQ144').partial,true);
});

// Execute the real route with only its I/O boundaries replaced. No production
// writes, emails, rate-limit consumption or Google requests occur in this suite.
const route = fs.readFileSync(new URL('../src/app/api/rfq/route.js',import.meta.url),'utf8').replace(/^import .*;\r?\n/gm,'').replace('export async function POST','async function POST');
function harness({dbFail=false,limited=false}={}) {
  const saved=[],emails=[],files=[];
  const deps={NextResponse:Response,writeFile:async(...a)=>files.push(a),mkdir:async()=>{},existsSync:()=>true,path,crypto,
    prisma:{rfqSubmission:{create:async({data})=>{if(dbFail)throw Error('fixture db failure'); saved.push(data);return {...data,id:100+saved.length};}}},
    sendRfqNotification:async r=>emails.push('admin'),sendRfqConfirmation:async r=>emails.push('customer'),rateLimit:async()=>!limited,getClientIp:()=> '127.0.0.1',enforceMaxBody:()=>null};
  const POST=new Function('deps',`const {${Object.keys(deps).join(',')}}=deps;\n${route}\nreturn POST;`)(deps);
  return {POST,saved,emails,files};
}
const valid={name:'Example Buyer',email:'buyer@example.org',parts:[{partNumber:'XC7A35T-1CPG236C',qty:2}],_loadTime:String(Date.now()-20000),_tracking:{utm_source:'bing',utm_medium:'organic',rfq_trigger:{trigger:'decoder'}}};
function request(body) {return new Request('http://localhost/api/rfq',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify(body)});}
test('JSON accepted lead is saved before eligibility; existing emails and attribution remain',async()=>{
  const h=harness(); const res=await h.POST(request(valid));const out=await res.json();
  assert.equal(res.status,200);assert.equal(out.analyticsEligible,true);assert.equal(out.success,true);assert.ok(out.id);
  assert.equal(h.saved[0].status,'new');assert.equal(h.saved[0].sourceChannel,'bing_organic');assert.equal(h.emails.length,2);
  assert.equal(out.email,undefined);
});
test('honeypot retains normal response but excludes spam from lead analytics and email',async()=>{
  const h=harness();const res=await h.POST(request({...valid,website:'spam'}));const out=await res.json();
  assert.equal(out.success,true);assert.equal(out.analyticsEligible,false);assert.equal(h.saved[0].status,'spam');assert.equal(h.emails.length,0);
});
test('soft review flags still deliver a buyer enquiry',async()=>{
  const h=harness();const out=await(await h.POST(request({...valid,_loadTime:String(Date.now())}))).json();
  assert.equal(out.analyticsEligible,true);assert.equal(h.saved[0].status,'new');assert.equal(h.emails.length,2);
});
test('multipart BOM remains accepted with preserved file and part values',async()=>{
  const h=harness(),f=new FormData();for(const [k,v] of Object.entries(valid))f.set(k,typeof v==='object'?JSON.stringify(v):v);
  f.set('bomFile',new Blob(['Part,Quantity\nXC7A35T-1CPG236C,2\n'],{type:'text/csv'}),'bom.csv');
  const res=await h.POST(new Request('http://localhost/api/rfq',{method:'POST',body:f}));const out=await res.json();
  assert.equal(out.analyticsEligible,true);assert.equal(h.files.length,1);assert.equal(h.saved[0].bomFileName,'bom.csv');
});
for(const [name,body] of [['missing name',{...valid,name:''}],['invalid email',{...valid,email:'bad'}],['empty parts',{...valid,parts:[]}],['bad parts JSON',{...valid,parts:'bad'}]]){
  test(name+' never saves or counts a lead',async()=>{const h=harness();const res=await h.POST(request(body));assert.equal(res.status,400);assert.equal(h.saved.length,0);assert.equal(h.emails.length,0);assert.notEqual((await res.json()).analyticsEligible,true);});
}
test('quota failure cannot count a lead',async()=>{const h=harness({limited:true});const res=await h.POST(request(valid));assert.equal(res.status,429);assert.equal(h.saved.length,0);});
test('database failure cannot count a lead or send mail',async()=>{const h=harness({dbFail:true});const original=console.error;console.error=()=>{};try{const res=await h.POST(request(valid));assert.equal(res.status,500);assert.notEqual((await res.json()).analyticsEligible,true);assert.equal(h.emails.length,0);}finally{console.error=original;}});
