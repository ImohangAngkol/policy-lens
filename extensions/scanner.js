// One review per worker. Keep source text and credentials out of progress messages.
"use strict";

let job;
let controller;

// Array.from keeps offsets aligned with Python's Unicode code points.
function sections(chars) {
  const queue = [];
  for (let start = 0; start < chars.length;) {
    let end = Math.min(chars.length, start + 1800);
    if (end < chars.length) {
      for (let i = end - 1; i > start + 1250; i--) {
        if (chars[i] === "\n" || (/[.!?]/.test(chars[i]) && /\s/.test(chars[i + 1]))) {
          end = i + 1;
          break;
        }
      }
    }
    queue.push({start, end, depth:0});
    if (end === chars.length) break;
    start = end - 200;
  }
  return queue;
}

function createJob(data) {
  const chars = Array.from(data.text.trim());
  return {
    id:data.id, chars, queue:sections(chars), elapsed:0,
    report:{
      version:"PLSS draft 1.0", requestedMode:["deep","dual"].includes(data.mode) ? data.mode : "fast",
      topicPolicy:["classic","selective"].includes(data.topicPolicy) ? data.topicPolicy : "auto",
      mode:null, model:null, fallback:false, date:new Date().toISOString(),
      source:data.source, scope:"Submitted text only", truncated:Boolean(data.truncated),
      timing:{warmupMs:0, generatedTokens:0, generationMs:0, requestMs:0, tokensPerSecond:null},
      guidance:{enabled:false, topics:[], suggestedSections:0, alignedSections:0, profiles:[], fallbackSections:0},
      verification:{model:null,ms:0,skippedSections:0,failedSections:0,supported:0,disputed:0,unavailable:0},
      ph:{matched:0,off:0,unavailable:0,ms:0},
      characters:chars.length, covered:0, completedSections:0, pendingSections:0,
      elapsedSeconds:0, discarded:0, denialsRemoved:0, filtered:0, partial:true, limit:false, findings:[], message:""
    }
  };
}

function publish(phase, stage, message, needsKey = false) {
  const {id, report, queue} = job;
  report.message = message;
  report.pendingSections = queue.length;
  report.elapsedSeconds = Math.round((job.elapsed + performance.now() - job.started) / 1000);
  const t = report.timing;
  t.tokensPerSecond = t.generationMs ? Number((1000 * t.generatedTokens / t.generationMs).toFixed(1)) : null;
  report.findings.sort((a, b) => (b.score ?? -1) - (a.score ?? -1));
  self.postMessage({id, phase, report, stage, needsKey});
}

const errors = {
  400:"Select a passage containing policy text.",
  401:"Enter the current pairing code from start.cmd.",
  403:"Pair again using the current terminal code.",
  404:"Restart start.cmd to load the updated backend.",
  413:"This passage is too large. Select a shorter passage.",
  422:"The local server rejected this passage. Check the backend version.",
  429:"Another local request is finishing. Wait a moment and resume.",
  500:"The local review failed. Check the backend terminal.",
  502:"The AI returned an incomplete assessment. Resume or try a shorter passage.",
  503:"Check that Ollama is running and the selected model is installed.",
  504:"Ollama timed out. Resume when the model is ready."
};

async function request(path, payload, key, signal) {
  const response = await fetch("http://127.0.0.1:8765/" + path, {
    method:"POST", redirect:"error", credentials:"omit", signal,
    headers:{"Content-Type":"application/json", "X-Policy-Key":key},
    body:JSON.stringify(payload)
  });
  // Never echo a response body or a network exception into a saved report.
  if (!response.ok) throw Object.assign(new Error(), {status:response.status});
  return response.json();
}

const disputed = f => ["denied","wrong_topic","unclear"].includes(f.verification?.decision);

function merge(chunk, start, end) {
  const {report} = job;
  if (chunk.model !== report.model || chunk.mode !== report.mode) return false;
  report.timing.generatedTokens += chunk.timing.generated_tokens;
  report.timing.generationMs += chunk.timing.generation_ms;
  report.timing.requestMs += chunk.timing.request_ms;
  report.discarded += chunk.discarded;
  report.denialsRemoved += chunk.denials_removed ?? 0;
  report.filtered += chunk.filtered ?? 0;
  report.limit ||= chunk.limit;
  const check = report.verification;
  if (report.mode === "dual") {
    const audit = chunk.verification;
    if (audit?.model) check.model = audit.model;
    if (Number.isFinite(audit?.ms)) check.ms += audit.ms;
    if (audit?.status === "skipped") check.skippedSections++;
    else if (audit?.status !== "complete") check.failedSections++;
  }
  if (chunk.ph_status === "unavailable") report.ph.unavailable++;
  if (chunk.ph_status === "off") report.ph.off++;
  if (Number.isFinite(chunk.ph_ms)) report.ph.ms += chunk.ph_ms;
  for (const finding of chunk.findings) {
    finding.quote_start += start;
    finding.quote_end += start;
    const index = report.findings.findIndex(old =>
      old.category === finding.category && old.quote_start === finding.quote_start &&
      old.quote_end === finding.quote_end);
    if (index < 0) report.findings.push(finding);
    else {
      const old = report.findings[index];
      // A repeated span cannot restore a withheld rating or its legal reference.
      if (old.conflicting_quote) continue;
      if (finding.conflicting_quote) {
        report.findings[index] = finding;
        continue;
      }
      if (disputed(old)) continue;
      if (disputed(finding)) {
        report.findings[index] = finding;
        continue;
      }
      if ((old.score === null && finding.score != null) ||
          (old.score === finding.score && finding.verification?.decision === "supported" &&
           old.verification?.decision !== "supported")) {
        if (!finding.ph_reference && old.ph_reference) finding.ph_reference = old.ph_reference;
        report.findings[index] = finding;
      } else if (!old.ph_reference && finding.ph_reference) old.ph_reference = finding.ph_reference;
    }
  }
  check.disputed = report.findings.filter(disputed).length;
  check.supported = report.findings.filter(f => f.verification?.decision === "supported").length;
  check.unavailable = report.findings.filter(f => f.verification?.decision === "unavailable").length;
  report.ph.matched = report.findings.filter(f => f.ph_reference).length;
  // Count a section once, even when it has two suggestions or repeats a topic.
  const hints = chunk.guidance;
  if (hints?.enabled === true && Array.isArray(hints.topics)) {
    const summary = report.guidance;
    summary.enabled = true;
    if (["classic","lexical","semantic","hybrid","selective"].includes(hints.profile) &&
        !summary.profiles.includes(hints.profile)) summary.profiles.push(hints.profile);
    if (hints.fallback === true) summary.fallbackSections++;
    const topics = hints.topics.filter(topic => typeof topic === "string" && topic.trim());
    if (topics.length) {
      summary.suggestedSections++;
      summary.topics = [...new Set([...summary.topics, ...topics])];
      if (Array.isArray(hints.aligned) && topics.some(topic => hints.aligned.includes(topic))) {
        summary.alignedSections++;
      }
    }
  }
  report.covered = end;
  report.completedSections++;
  job.queue.shift();
  return true;
}

async function scan(key) {
  const {chars, queue, report} = job;
  controller = new AbortController();
  const {signal} = controller;
  job.started = performance.now();
  try {
    publish("preparing", "Preparing local model", "Startup may take a minute.");
    if (!key) return publish("paused", "Pairing required", errors[401], true);
    const prepared = await request("prepare", {
      mode:report.mode || report.requestedMode, allow_fallback:!report.mode
    }, key, signal);
    signal.throwIfAborted();
    if (!["fast","deep","dual"].includes(prepared.mode) || !prepared.model) {
      return publish("paused", "Update required", errors[404]);
    }
    if (report.mode && (prepared.mode !== report.mode || prepared.model !== report.model)) {
      return publish("paused", "Model changed", "Start a new review to avoid mixing results.");
    }
    report.mode = prepared.mode;
    report.model = prepared.model;
    report.fallback = prepared.mode !== report.requestedMode;
    report.timing.warmupMs += prepared.warmup_ms;

    while (queue.length) {
      signal.throwIfAborted();
      const {start, end, depth} = queue[0];
      const done = report.completedSections;
      publish("running", "Section " + (done + 1) + " of " + (done + queue.length),
        depth ? "Retrying a shorter passage." : report.mode === "dual" ?
          "Scanning and checking selected findings with the second model." : "Checking clauses and supporting evidence.");
      let chunk;
      try {
        chunk = await request("analyze", {mode:report.mode, topic_policy:report.topicPolicy, text:chars.slice(start, end).join("")}, key, signal);
      } catch (error) {
        if (signal.aborted || ![502,504].includes(error.status) || depth || end - start < 500) throw error;
        const mid = Math.floor((start + end) / 2);
        queue.splice(0, 1, {start, end:mid+80, depth:1}, {start:mid-80, end, depth:1});
        continue;
      }
      signal.throwIfAborted();
      if (!merge(chunk, start, end)) {
        return publish("paused", "Unexpected model", "This section was excluded. Resume with the original model.");
      }
    }
    report.partial = report.truncated || report.limit || report.discarded > 0;
    const warnings = [
      report.truncated && "Only part of the document was submitted. Review the remaining text separately.",
      report.limit && "A section returned the maximum of 4 findings. Scan shorter passages to check for more.",
      report.discarded && "Unmatched quotes were removed."
    ];
    publish("done", report.partial ? "Partial review" : "Review complete",
      warnings.filter(Boolean).join(" ") || "All submitted sections processed. Check the original terms before deciding.");
    job.chars = [];
  } catch (error) {
    const needsKey = [401,403].includes(error.status);
    const message = signal.aborted ? "Stopped. The last local request may still be finishing." :
      errors[error.status] || "Could not reach Policy Lens. Check start.cmd, then resume.";
    publish("paused", needsKey ? "Pairing required" : "Review paused", message, needsKey);
  } finally {
    job.elapsed += performance.now() - job.started;
    controller = null;
  }
}

self.onmessage = ({data}) => {
  if (data.type === "stop" && data.id === job?.id) {
    controller?.abort();
    return;
  }
  if (controller) return;
  if (data.type === "run" && !job) {
    job = createJob(data);
    if (job.chars.length < 20 || job.chars.length > 60000) {
      job.started = performance.now();
      job.queue = [];
      job.chars = [];
      return publish("done", "Invalid passage", "Use 20–60,000 characters per review.");
    }
  } else if (data.type !== "resume" || !job || data.id !== job.id || !job.queue.length) {
    return;
  }
  scan(data.key?.trim());
};
