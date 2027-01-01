// Only this extension document owns the workers. Closing the popup leaves them running.
const jobs = new Map();
const service = data => chrome.runtime.sendMessage({...data, target:"service"});

function discard(tabId) {
  const job = jobs.get(tabId);
  job?.worker?.terminate();
  jobs.delete(tabId);
}

function publish(job, state) {
  if (jobs.get(job.tabId) !== job) return;
  job.state = state;
  chrome.runtime.sendMessage({target:"popup",tabId:job.tabId,id:job.id,state}).catch(() => {});
}

function fail(job, message, link = false) {
  job.pendingKey = null;
  job.worker?.terminate();
  job.worker = null;
  publish(job, {phase:"error", stage:"Couldn’t read this policy", message,
    link:link ? job.choice : null});
}

async function start(job, key) {
  const {tabId,id,choice,mode} = job;
  const source = await service({action:"read", tabId, id, choice});
  if (jobs.get(tabId) !== job) return;
  if (!source || source.error) return fail(job,"The page changed. Check for policies again.");
  let {text,truncated} = source;
  if (source.url) {
    // Keep the fetched HTML detached from both the website and the popup.
    const doc = source.html && new DOMParser().parseFromString(source.html, "text/html");
    const result = doc && PolicyDetector.extract(doc, source.url, source.kind);
    if (result?.kind !== source.kind) {
      return fail(job,"Open the policy on its website, then click Policy Lens there.", true);
    }
    ({text,truncated} = result);
  }
  if (!text?.trim()) return fail(job,"Select a passage on the website and try again.");
  const worker = new Worker("scanner.js");
  job.worker = worker;
  worker.onerror = () => fail(job,"The local scan stopped. Reload the extension and try again.");
  worker.onmessage = ({data}) => {
    if (jobs.get(tabId) !== job) return;
    if (data.phase === "running" && job.pendingKey) {
      service({action:"paired", key:job.pendingKey, mode, topicPolicy:job.topicPolicy}).catch(() => {});
      job.pendingKey = null;
    } else if (data.needsKey) {
      service({action:"expired", key:job.pendingKey}).catch(() => {});
    }
    if (data.phase === "done" || data.phase === "paused") job.pendingKey = null;
    if (data.phase === "done") {
      worker.terminate();
      job.worker = null;
    }
    publish(job, data);
  };
  worker.postMessage({type:"run",id,key,mode,topicPolicy:job.topicPolicy,text,truncated,source:source.site + " · " + source.label});
}

function handle(msg) {
  const {tabId,id,action,key,choice,mode} = msg;
  let job = jobs.get(tabId);
  if (action === "clear") {
    if (!id || id === job?.id) discard(tabId);
    return {ok:true};
  }
  if (action === "status") {
    return {state:job?.id === id ? job.state : null};
  }
  if (action === "start") {
    if (job?.id === id) return {state:job.state};
    discard(tabId);
    job = {id,tabId,choice,mode,topicPolicy:msg.topicPolicy,pendingKey:key};
    jobs.set(tabId,job);
    publish(job, {phase:"reading",stage:"Reading policy"});
    start(job,key).catch(() => fail(job,"Refresh the website and scan again."));
  } else if (!job || job.id !== id || !job.worker) {
    return {error:"The scan is no longer available. Start a new scan."};
  } else if (action === "resume" && job.state.phase === "paused") {
    job.pendingKey = key;
    job.worker.postMessage({type:"resume", id, key});
  } else if (action === "stop") {
    job.worker.postMessage({type:"stop",id});
  }
  return {ok:true};
}

chrome.runtime.onMessage.addListener((msg,sender,respond) => {
  if (msg?.target !== "engine" || sender.id !== chrome.runtime.id || sender.tab ||
      (sender.url && sender.url !== chrome.runtime.getURL("background.js"))) return;
  respond(handle(msg));
});
