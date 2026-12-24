const $ = id => document.getElementById(id);
const editor = $("text");
const scan = $("scan");
const say = message => $("status").textContent = message;
let report, controller;
let queue = [], completed = 0, elapsed = 0;
const colors = {Critical:"#c43346",High:"#db6526",Medium:"#d69c14",Low:"#14865f",Unknown:"#758497"};

function meter(value, severity) {
  $("score").textContent = value ?? "—";
  $("ring").style.setProperty("--amount", (value ?? 0)*10 + "%");
  $("ring").style.setProperty("--accent", colors[severity] || "#008671");
}

function coverage(n, total) {
  const ratio = total ? n / total : 0;
  $("progress").value = ratio;
  $("coverage").textContent = n.toLocaleString() + (total ? " / " + total.toLocaleString() : "") + " characters reviewed";
  $("percentage").textContent = Math.floor(ratio * 100) + "%";
}

function reset() {
  report = null;
  queue = [];
  completed = elapsed = 0;
  meter(null);
  $("caption").textContent = "Highest scored finding";
  coverage(0,0);
  $("clock").textContent = "00:00";
  $("stage").textContent = "Waiting for input";
  $("retry").hidden = true;
  $("scan").textContent = "Analyze policy →";
  $("status").className = "";
  for (const id of ["total","unknown","removed"]) $(id).textContent = "—";
  $("results").replaceChildren();
  $("export").hidden = true;
  $("summary").textContent = "Ready for review";
  $("progress").value = 0;
  $("count").textContent = Array.from(editor.value).length.toLocaleString() + " / 60,000 characters";
  say("Check the captured section before analyzing.");
}
editor.oninput = reset;

function capture() {
  const links = [];
  for (const a of document.links) {
    const label = (a.innerText || a.getAttribute("aria-label") || "").trim();
    if (!/privacy|terms|agreement|cookie policy/i.test(label + " " + a.pathname)) continue;
    if (!/^https?:$/.test(a.protocol) || a.username || a.password || links.some(l => l.url === a.href)) continue;
    links.push({label:label.slice(0,80),url:a.href});
    if (links.length === 10) break;
  }
  const selected = getSelection()?.toString().trim();
  const content = selected || (document.querySelector("main,article") || document.body).innerText;
  return {site:location.host, links, selected:!!selected, text:content.length <= 60000 ? content : ""};
}

async function load() {
  editor.disabled = scan.disabled = true;
  try {
    $("key").value = (await chrome.storage.session.get("key")).key || "";
    const [page] = await chrome.scripting.executeScript({
      target:{tabId:Number(location.hash.slice(1))}, func:capture
    });
    const data = page.result;
    $("site").textContent = data.site + (data.selected ? " · Selection" : " · Visible page text") +
      (data.links.length ? " · Open a policy below, then click Policy Lens on that tab." : "");
    for (const link of data.links) {
      const a = document.createElement("a");
      a.href = link.url;
      a.rel = "noopener noreferrer";
      a.target = "_blank";
      a.textContent = (link.label || "View policy") + " ↗ " + new URL(link.url).host;
      $("links").append(a);
    }
    editor.value = data.text;
    reset();
    if (!data.text) say("No text captured or page too large. Select a shorter passage or paste it.");
  } catch {
    $("site").textContent = "Page unavailable. Paste the policy below.";
    reset();
  } finally {
    editor.disabled = scan.disabled = false;
  }
}

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

function render() {
  const list = report.findings;
  list.sort((a,b) => (b.score ?? -1) - (a.score ?? -1));
  const top = list[0];
  meter(top?.score, top?.severity);
  coverage(report.covered, report.characters);
  $("summary").textContent = controller ? "Review in progress" :
    queue.length ? "Review paused" : report.partial ? "Partial review" :
    top?.score != null ? top.severity + " severity" : top ? "Severity unknown" : "No verified findings";
  $("caption").textContent = top?.score != null ? "Highest score so far · out of 10" :
    report.covered ? "No numeric score available" : "No sections completed yet";
  $("total").textContent = report.covered ? list.length : "—";
  $("unknown").textContent = report.covered ? list.filter(f => f.score === null).length : "—";
  $("removed").textContent = report.covered ? report.discarded : "—";
  $("results").replaceChildren();
  for (const f of list) {
    const card = node("article","");
    card.style.setProperty("--accent", colors[f.severity] || "#008671");
    const details = node("details","");
    details.append(node("summary","Why this rating?"),node("code",f.vector));
    const names = {I:"Impact", E:"Exposure", UC:"Control limits", R:"Irreversibility"};
    for (const [k,m] of Object.entries(f.metrics)) {
      details.append(node("p",names[k] + " · " + (m.points ?? "Unknown") + " — " +
        (m.evidence || "Insufficient evidence")));
    }
    card.append(node("h3",f.category.toUpperCase() + " · " + f.severity +
      (f.score === null ? "" : " " + f.score + "/10")),node("p",f.explanation),
      node("blockquote",f.quote),node("p",f.action),details);
    $("results").append(card);
  }
  $("export").hidden = !!controller;
}

// Preserve original character offsets when a failed job is subdivided.
function sections(chars) {
  const jobs = [];
  for (let start = 0; start < chars.length;) {
    let end = Math.min(chars.length, start + 1800);
    if (end < chars.length) {
      for (let i=end-1; i>start+1250; i--) {
        if (chars[i] === "\n" || /[.!?]/.test(chars[i]) && /\s/.test(chars[i+1])) {
          end=i+1;
          break;
        }
      }
    }
    jobs.push({start,end,depth:0});
    if (end === chars.length) break;
    start = end-200;
  }
  return jobs;
}

async function request(path, data, key) {
  let response;
  try {
    response = await fetch("http://127.0.0.1:8765/" + path, {
      method:"POST", redirect:"error", credentials:"omit", signal:controller.signal,
      headers:{"Content-Type":"application/json","X-Policy-Key":key},
      body:JSON.stringify(data)
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    throw new Error("Start the local server with start.cmd and enter the current code.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = new Error(response.status === 404 ? "Restart start.cmd to load the updated backend." :
      typeof body.detail === "string" ? body.detail : "Local service error " + response.status);
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function run(resume) {
  if (controller) return controller.abort();
  const chars = Array.from(editor.value.trim());
  const key = $("key").value.trim();
  if (!key) return say("Enter the code shown by start.cmd.");
  if (chars.length < 20 || chars.length > 60000) return say("Use 20–60,000 characters per review.");
  if (!resume) {
    reset();
    queue = sections(chars);
    report = {version:"PLSS draft 1.0",model:"qwen3:1.7b",date:new Date().toISOString(),
      source:$("site").textContent.split(" · ")[0],scope:"Editable submitted text only",
      characters:chars.length,covered:0,discarded:0,partial:true,limit:false,findings:[],message:""};
  }
  controller = new AbortController();
  const signal = controller.signal;
  editor.disabled = $("key").disabled = $("retry").hidden = true;
  $("status").className = "";
  scan.textContent = "Stop review";
  report.message = "";
  const started = Date.now();
  function tick() {
    const sec = Math.floor((elapsed + Date.now()-started)/1000);
    $("clock").textContent = [Math.floor(sec/60),sec%60].map(n=>String(n).padStart(2,"0")).join(":");
  }
  const timer = setInterval(tick,1000);
  try {
    render();
    $("stage").textContent = "Preparing local model";
    $("connection").textContent = "Connecting…";
    say("The first startup may take a minute. Your text is still in this tab.");
    await request("prepare",{},key);
    $("connection").textContent = "Qwen3 · Connected";
    await chrome.storage.session.set({key}).catch(()=>{});
    while (queue.length) {
      signal.throwIfAborted();
      const {start,end,depth} = queue[0];
      $("stage").textContent = "Section " + (completed+1) + " of " + (completed+queue.length);
      say(depth ? "Retrying a shorter passage. Completed sections are preserved." :
        "Checking clauses and supporting evidence. Progress updates after each section.");
      let chunk;
      try {
        chunk = await request("analyze",{text:chars.slice(start,end).join("")},key);
      } catch (err) {
        if (![502,504].includes(err.status) || depth >= 1 || end-start < 500) throw err;
        const mid = Math.floor((start+end)/2);
        queue.splice(0,1,{start,end:mid+80,depth:depth+1},{start:mid-80,end,depth:depth+1});
        continue;
      }
      signal.throwIfAborted();
      report.discarded += chunk.discarded;
      report.limit ||= chunk.limit;
      for (const f of chunk.findings) {
        if (!report.findings.some(old => old.category === f.category && old.quote === f.quote))
          report.findings.push(f);
      }
      report.covered = end;
      completed++;
      queue.shift();
      render();
    }
    report.partial = report.limit || report.discarded > 0;
    report.message = [report.limit && "A section hit the finding limit. Review smaller passages.",
      report.discarded && "Some quotes did not match and were removed."].filter(Boolean).join(" ") ||
      "All submitted sections processed. Check quotes and exceptions before deciding.";
  } catch (err) {
    report.partial = true;
    if (!signal.aborted) $("connection").textContent = "Request failed";
    report.message = signal.aborted ? "Stopped. The last local request may still be finishing." : err.message;
  } finally {
    clearInterval(timer);
    tick();
    elapsed += Date.now()-started;
    report.elapsedSeconds = Math.round(elapsed/1000);
    report.completedSections = completed;
    report.pendingSections = queue.length;
    controller = null;
    editor.disabled = $("key").disabled = false;
    scan.textContent = queue.length ? "Restart from beginning" : "Scan again";
    $("retry").hidden = !queue.length;
    $("stage").textContent = queue.length ? completed + " of " + (completed+queue.length) + " sections complete" :
      completed + " sections processed";
    $("status").className = report.partial ? "warn" : "";
    say(report.message);
    render();
  }
}

scan.onclick = () => run(false);
$("retry").onclick = () => run(true);

$("export").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  a.download = "policy-lens-report.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),3000);
};
load();
