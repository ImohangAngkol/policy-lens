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

async function test(policy, profile) {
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
  fields.topicPolicy.value=policy;
  fields.topicPolicy.onchange();
  assert.ok(fields.topicHelp.textContent);
  fields.key.value="test";
  await fields.form.onsubmit({preventDefault(){}});
  assert.equal(sent.topicPolicy,policy);
  const sw=run("background.js",{chrome});
  await sw.handle(sent,{id:"test",url:runtime.getURL("toolbar.html")});
  const message=sent;
  assert.equal(message.target,"engine");
  const engine=run("offscreen.js",{chrome, Worker:class {postMessage(data){posted=data;}}});
  runtime.sendMessage=async msg=>msg.action==="read"?{text:"We collect email addresses for signing in.",site:"demo",label:"policy"}:{};
  engine.handle(message);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(posted.topicPolicy,policy);
  const worker=run("scanner.js",{
    AbortController, performance, self:{postMessage(v){done=v;}},
    fetch:async (url,opts)=>{
      const payload=JSON.parse(opts.body);
      if(url.endsWith("analyze")) picked=payload.topic_policy;
      return {ok:true,json:async()=>({model:"fake",mode:"fast",warmup_ms:1,discarded:0,limit:false,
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
  await sw.handle({action:"paired",key:"test",mode:"fast",topicPolicy:policy},{id:"test",url:runtime.getURL("offscreen.html")});
  assert.equal(saved.topicPolicy,policy);
}
(async()=>{
  for(const pair of [["auto","hybrid"],["selective","selective"],["classic","classic"]]) await test(...pair);
  console.log("Three topic policies passed the offline extension integration check.");
})().catch(error=>{console.error(error);process.exitCode=1;});
