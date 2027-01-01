// Offline contract test for the popup -> service -> engine -> worker -> API path.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const read = f => fs.readFileSync(path.join(__dirname, "../extensions", f), "utf8");
const event = {addListener() {}};
const stub = () => ({value:"", dataset:{}, parentElement:{dataset:{}}, style:{setProperty(){}},
  replaceChildren(...items){this.children=items;}, append(){}, prepend(){}});
const fields = {};
for(const tag of read("toolbar.html").matchAll(/id="([^"]+)"/g)) fields[tag[1]]=stub();
fields.form.elements={mode:{value:"fast"}};
const document={getElementById:n=>fields[n],createElement:stub};
const run = (file,env) => {
  const ctx=vm.createContext(env);
  vm.runInContext(read(file),ctx);
  return ctx;
};

async function test(policy, profile, mode="fast") {
  let sent, posted, done, picked, saved;
  const runtime = {id:"test",onInstalled:event,onStartup:event,onMessage:event,
    getURL:name=>"chrome-extension://test/"+name, getContexts:async()=>[{}],
    sendMessage:async msg=>{sent=msg;return {ok:true};}};
  const chrome={runtime,permissions:{onRemoved:event,onAdded:event,contains:async()=>false},
    scripting:{executeScript:async()=>{}},tabs:{onRemoved:event,query:async()=>[]},
    storage:{session:{set:async()=>{},get:async()=>({key:"test"})},local:{set:async v=>{saved=v;}}}};
  const popup=run("toolbar.js",{chrome,document,window:{},Option:class{}});
  await new Promise(resolve=>setImmediate(resolve));
  vm.runInContext('page={id:"id",choices:[{id:"choice",title:"Terms"}]}; tab={id:5}; current=null; paired=true;',popup);
  fields.form.elements.mode.value=mode;
  fields.topicPolicy.value=policy;
  fields.topicPolicy.onchange();
  assert.ok(fields.topicHelp.textContent);
  fields.key.value="test";
  await fields.form.onsubmit({preventDefault(){}});
  assert.equal(sent.topicPolicy,policy);
  assert.equal(sent.mode,mode);
  const sw=run("background.js",{chrome});
  await sw.handle(sent,{id:"test",url:runtime.getURL("toolbar.html")});
  const message=sent;
  assert.equal(message.target,"engine");
  const engine=run("offscreen.js",{chrome, Worker:class {postMessage(data){posted=data;}}});
  runtime.sendMessage=async msg=>msg.action==="read"?{text:"We collect email addresses for signing in.",site:"demo",label:"policy"}:{};
  engine.handle(message);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(posted.topicPolicy,policy);
  assert.equal(posted.mode,mode);
  const worker=run("scanner.js",{
    AbortController, performance, self:{postMessage(v){done=v;}},
    fetch:async (url,opts)=>{
      const payload=JSON.parse(opts.body);
      assert.equal(payload.mode,mode);
      if(url.endsWith("analyze")) picked=payload.topic_policy;
      return {ok:true,json:async()=>({model:"fake",mode,verification:mode==="dual"?{status:"skipped",ms:0,model:"4B"}:null,warmup_ms:1,discarded:0,limit:false,
        timing:{generated_tokens:5,generation_ms:5,request_ms:10}, findings:[],
        guidance:{enabled:true,topics:["data collection and use"],aligned:[],profile,fallback:false}})};
    }});
  worker.self.onmessage({data:posted});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(picked,policy);
  assert.equal(done.phase,"done");
  assert.equal(done.report.guidance.profiles[0],profile);
  assert.equal(done.report.findings.length,0);
  assert.equal(done.report.topicPolicy,policy);
  popup.renderFindings(done.report);
  assert.ok(fields.stats.children.some(el=>el.textContent.includes("Topic model")));
  assert.equal(fields.phSummary.hidden,true);
  assert.equal(fields.verifySummary.hidden,mode!=="dual");
  if (mode==="dual") assert.match(fields.verifySummary.textContent,/No finding needed/);
  const sources=JSON.parse(fs.readFileSync(path.join(__dirname,"../backend/ph_references.json"),"utf8")).sources;
  const holder={append(v){this.card=v;}};
  const originalCreate=document.createElement;
  document.createElement=tag=>({...stub(),tag,append(...items){this.children=items;}});
  for (const url of ["javascript:alert(1)",sources.dpa[1]+"?spoof", "https://privacy.gov.ph.invalid/"]) {
    popup.addReference(holder,{url});
    assert.equal(holder.card,undefined);
  }
  const ref={authority:"Test source",section:"Sec. 16",title:"<img onerror=test>",
    question:"Who receives this information?",question_source:"local_ai",summary:"Example",scope:"Test",reviewed:"2027-01-01"};
  for (const [,url] of Object.values(sources)) {
    popup.addReference(holder,{...ref,url});
    const [,title,link,,label]=holder.card.children;
    assert.equal(title.textContent,ref.title);
    assert.equal(link.tag,"a");
    assert.equal(link.href,url);
    assert.equal(link.rel,"noopener noreferrer");
    assert.equal(link.referrerPolicy,"no-referrer");
    assert.equal(link.target,"_blank");
    assert.equal(label.textContent,"AI review question");
  }
  document.createElement=originalCreate;
  const finding={category:"sale",metrics:{},severity:"Unknown",quote:"We sell your email address.",
    score:null,quote_start:0,quote_end:27};
  const section={model:"fake",mode,verification:{model:"4B",ms:12,status:"complete"},timing:{generated_tokens:1,generation_ms:1,request_ms:1},
    discarded:0,limit:false,ph_ms:12};
  assert.equal(worker.merge({...section,findings:[{...finding,ph_reference:{...ref,url:sources.dpa[1]}}]},0,27),true);
  assert.equal(worker.merge({...section,findings:[{...finding,score:5,severity:"Medium"}]},0,27),true);
  const savedReport=JSON.parse(JSON.stringify(done.report));
  assert.equal(savedReport.findings.length,1);
  assert.equal(savedReport.findings[0].score,5);
  assert.equal(savedReport.findings[0].ph_reference.url,sources.dpa[1]);
  assert.equal(savedReport.ph.matched,1);
  assert.equal(savedReport.ph.ms,24);
  popup.renderFindings(savedReport);
  assert.equal(fields.phSummary.hidden,false);
  assert.match(fields.phSummary.textContent,/1 finding/);
  if (mode==="dual") {
    const contested={...finding,verification:{decision:"unclear",initial_score:9}};
    const confirmed={...finding,score:9,verification:{decision:"supported"},ph_reference:{...ref,url:sources.dpa[1]}};
    for (const match of [contested,confirmed]) worker.merge({...section,findings:[match]},0,27);
    popup.renderFindings(done.report);
    assert.equal(done.report.verification.disputed,1);
    assert.equal(done.report.findings[0].score,null);
    assert.equal(done.report.ph.matched,0);
    assert.equal(fields.phSummary.hidden,true);
    assert.match(fields.verifySummary.textContent,/disputed finding/);
    const missed={...finding,verification:{decision:"unavailable"}};
    worker.merge({...section,verification:{status:"unavailable",ms:15},findings:[missed]},100,127);
    const copy=JSON.parse(JSON.stringify(done.report));
    popup.renderFindings(copy);
    assert.equal(copy.verification.unavailable,1);
    assert.equal(copy.verification.failedSections,1);
    assert.equal(copy.verification.ms,63);
    assert.match(fields.verifySummary.textContent,/second reviews failed/);
  }
  await sw.handle({action:"paired",key:"test",mode,topicPolicy:policy},{id:"test",url:runtime.getURL("offscreen.html")});
  assert.equal(saved.topicPolicy,policy);
  assert.equal(saved.scanMode,mode);
}
(async()=>{
  for(const pair of [["auto","hybrid"],["selective","selective"],["classic","classic"]]) await test(...pair);
  assert.match(read("toolbar.html"),/name="mode" value="dual"/);
  await test("auto","hybrid","dual");
  await test("auto","hybrid","deep");
  console.log("Popup, all scan modes, topic settings, PH links and cross-check merging passed offline.");
})().catch(error=>{console.error(error);process.exitCode=1;});
