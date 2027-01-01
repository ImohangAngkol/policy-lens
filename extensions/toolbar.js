const $ = id => document.getElementById(id);
const origins = ["https://*/*"];
const hidden = (id,value) => { $(id).hidden = Boolean(value); };
const label = (id,text) => { $(id).textContent = text; };
const error = message => label("error",message);
const node = (tag,text) => {
  const item = document.createElement(tag);
  item.textContent = text;
  return item;
};
const modeLabel = mode => mode === "dual" ? "Cross-check" : mode === "deep" ? "Deep Scan" : "Fast Scan";
let tab, page, current, paired = false;
const selected = () => page.choices[$("picker").selectedIndex] || page.choices[0];

async function service(action, extra = {}) {
  const reply = await chrome.runtime.sendMessage({
    target:"service", action, tabId:tab?.id, id:page?.id, ...extra
  });
  if (!reply || reply.error) throw Error(reply?.error || "The scan was interrupted. Reopen Policy Lens.");
  return reply;
}
async function call(type,extra = {}) {
  const reply = await chrome.tabs.sendMessage(tab.id,{type,id:page?.id,...extra},{frameId:0});
  if (!reply || reply.error) throw Error("The page changed. Reopen Policy Lens.");
  return reply;
}

// Only built-in public law pages can become links. Never navigate to the model output.
const referencePages = new Set([
  "https://privacy.gov.ph/data-privacy-act/",
  "https://privacy.gov.ph/implementing-rules-regulations-data-privacy-act-2012/",
  "https://privacy.gov.ph/wp-content/uploads/2023/11/NPC-Circular-No.-2023-04_Guidelines-on-Consent_07Nov2023.pdf",
  "https://privacy.gov.ph/wp-content/uploads/2024/01/NPC-Circular-No.-2023-07_Guidelines-on-Legitimate-Interest_13-December-2023.pdf",
  "https://lawphil.net/statutes/repacts/ra1992/ra_7394_1992.html",
  "https://lawphil.net/statutes/repacts/ra2023/ra_11967_2023.html"
]);

function addReference(parent, ref) {
  if (!ref || !referencePages.has(ref.url)) return;
  const card = node("section");
  card.className = "ph";
  const link = node("a",ref.authority + " · " + ref.section + " ↗");
  link.href = ref.url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.referrerPolicy = "no-referrer";
  const source = ref.question_source === "local_ai" ? "AI review question" : "Review question";
  card.append(node("small","PHILIPPINE REFERENCE"),node("h3",ref.title),link,
    node("p",ref.summary),node("small",source),node("p",ref.question),
    node("p",ref.scope),node("small","Source checked " + ref.reviewed));
  parent.append(card);
}

const reviewLabels = {
  supported:"The 4B model also found support for this category. Check the evidence for each score.",
  denied:"The 4B model read this as a denial. Check for exceptions.",
  wrong_topic:"The 4B model read this as a different topic. Check the original wording.",
  unclear:"The 4B model found the wording unclear. Read the surrounding terms.",
  unavailable:"The 4B review was unavailable. Only the first model reviewed this finding."
};

function showVerification(report) {
  const check = report.verification;
  const active = report.mode === "dual" && check;
  hidden("verifySummary",!active);
  if (!active) return;
  const lines = [];
  if (check.supported) lines.push("Both models support " + check.supported +
    (check.supported === 1 ? " finding." : " findings."));
  if (check.disputed) lines.push("Check " + check.disputed +
    (check.disputed === 1 ? " disputed finding. Rating withheld." : " disputed findings. Ratings withheld."));
  if (check.failedSections) lines.push("Some second reviews failed. First-pass results remain visible.");
  $("verifySummary").dataset.warning = String(Boolean(check.failedSections || check.disputed));
  label("verifySummary",lines.join(" ") || "No finding needed a second review.");
}

function renderFindings(report) {
  const top = report.findings[0];
  const hasScore = top?.score != null;
  const unknown = report.findings.filter(f => f.score == null).length;
  $("ring").parentElement.dataset.level = top?.severity || "Unknown";
  $("ring").style.setProperty("--percent", (top?.score ?? 0)*10 + "%");
  label("score",hasScore ? top.score + "/10" : "—");
  label("severity",hasScore ? top.severity : top ? "Unscored" : "No findings");
  label("counts",report.findings.length + (report.findings.length === 1 ? " finding" : " findings") +
    " · " + unknown + " unscored");
  showVerification(report);
  const cited = report.findings.filter(f => referencePages.has(f.ph_reference?.url)).length;
  hidden("phSummary",!cited);
  label("phSummary",cited ? "PH references in " + cited + (cited === 1 ? " finding" : " findings") +
    ". Open a finding to check the source. These references do not establish a violation." : "");
  const metrics = {I:"Impact", E:"Exposure", UC:"Control limits", R:"Irreversibility"};
  const evidence = {in_quote:"in quote",nearby:"nearby text",distant:"outside clause",
    conflict:"conflicting statements",missing:"missing evidence",unmatched:"no source match",unknown:"not established",insufficient:"no clear support for this metric"};
  const cards = report.findings.map(f => {
    const item = document.createElement("details");
    item.dataset.level = f.severity;
    const summary = node("summary",f.category.charAt(0).toUpperCase() + f.category.slice(1));
    const decision = f.verification?.decision;
    const disputed = f.conflicting_quote || ["denied","wrong_topic","unclear"].includes(decision);
    const rating = node("span",disputed ? "Check wording" : f.score == null ? "Unknown" : f.severity + " · " + f.score);
    rating.className = "rating";
    summary.prepend(rating);
    const why = document.createElement("details");
    why.append(node("summary",disputed ? "First-pass evidence" : "Why this rating?"),node("code",f.vector));
    if (f.assessment === "source_rules") {
      why.append(node("p","Points use wording in the original passage. Ambiguous or missing terms stay unknown."));
    }
    for (const [key,value] of Object.entries(f.metrics)) {
      why.append(node("p",metrics[key] + " · " + (value.points ?? "Unknown") + " — " +
        (value.evidence || "Insufficient evidence") + " (" + (evidence[value.status] || "unverified") + ")"));
    }
    item.append(summary);
    if (Object.hasOwn(reviewLabels,decision) && (!f.conflicting_quote || decision === "unavailable")) {
      const note = node("p",f.verification.qualification ?
        "The second reader found a denial, but the quote includes a qualification. Check what the exception allows." :
        reviewLabels[decision]);
      note.className = "verdict";
      note.dataset.warning = String(decision !== "supported");
      item.append(note);
    }
    if (f.conflicting_quote) {
      const note = node("p","These statements may conflict. Rating withheld.");
      note.className = "verdict";
      note.dataset.warning = "true";
      item.append(note,node("blockquote",f.quote),node("blockquote",f.conflicting_quote),node("p",f.action));
    } else {
      item.append(node("p",(disputed ? "Initial interpretation · " : "") + f.explanation),
        node("blockquote",f.quote),node("p",f.action));
    }
    addReference(item, f.ph_reference);
    item.append(why);
    return item;
  });
  $("findings").replaceChildren(...cards);
  const t = report.timing;
  const hints = report.guidance;
  const profiles = {classic:"Original TF-IDF", lexical:"Tuned TF-IDF", semantic:"MiniLM", hybrid:"TF-IDF + MiniLM",selective:"Original and hybrid agree"};
  const engines = (hints?.profiles ?? []).filter(p=>Object.hasOwn(profiles,p)).map(p=>profiles[p]);
  const sectionCount = n => n + (n === 1 ? " section" : " sections");
  const lines = [
    report.source,
    report.model ? modeLabel(report.mode) + " · " + report.model : "Model pending",
    report.mode === "dual" && report.verification?.model &&
      "Second reader · " + report.verification.model + " · " + (report.verification.ms/1000).toFixed(1) + " s",
    report.mode === "dual" && "Only high, unscored or qualified findings get a category check. Agreement cannot verify a PLSS rating.",
    report.fallback && modeLabel(report.requestedMode) + " unavailable. Using " + modeLabel(report.mode) + ".",
    sectionCount(report.completedSections) + " completed · " + report.discarded + " unmatched quotes removed",
    report.denialsRemoved && "Unconditional protections excluded (" + report.denialsRemoved + ").",
    report.ph?.unavailable && "Philippine reference lookup was unavailable for part of this scan.",
    report.ph?.off && "Philippine reference lookup was disabled.",
    report.ph?.matched && "PH reference lookup and questions · " + (report.ph.ms/1000).toFixed(1) + " s",
    report.filtered && "Duplicate or unsupported findings removed (" + report.filtered + ").",
    hints && !hints.enabled && "Topic hints were unavailable or disabled. Qwen reviewed the submitted text directly.",
    engines.length && "Topic model · " + engines.join(", "),
    hints?.fallbackSections && "Used a backup topic model in " + sectionCount(hints.fallbackSections) + ".",
    hints?.enabled && "ML topics help Qwen check the text. They do not indicate risk.",
    hints?.enabled && (hints.suggestedSections ?
      "Topics suggested in " + sectionCount(hints.suggestedSections) + " · " + hints.topics.join(", ") :
      "No topics suggested."),
    hints?.alignedSections && "Clustering matched a suggestion in " + sectionCount(hints.alignedSections) + ".",
    "Startup " + (t.warmupMs/1000).toFixed(1) + " s · Active time " + report.elapsedSeconds + " s",
    report.completedSections && (t.requestMs/1000/report.completedSections).toFixed(1) +
      " s for initial analysis per section" + (t.tokensPerSecond ? " · " + t.tokensPerSecond + " tokens/s" : ""),
    "PLSS draft 1.0 · Missing evidence leaves a finding unscored."
  ];
  $("stats").replaceChildren(...lines.filter(Boolean).map(line => node("p",line)));
}

function showChoice() {
  const choice = selected();
  const link = Boolean(choice.external);
  label("detail",choice.detail);
  hidden("modes",link);
  hidden("topicChoice",link);
  showPair(!link && !paired);
  label("scan",link ? "Open policy ↗" : choice.title === "Selected passage" ? "Scan passage" : "Scan policy");
}
function showPair(needed) {
  hidden("pair",!needed);
  $("key").required = needed;
  $("key").disabled = !needed;
}

function render(state) {
  current = state;
  error("");
  const {phase,report,stage,needsKey} = state || {};
  const paused = phase === "paused";
  const active = phase === "running" || phase === "preparing";
  const hasChoices = Boolean(page?.choices.length);
  hidden("source",state);
  hidden("form",state ? !paused : !hasChoices);
  hidden("reset",!state || active || phase === "reading");
  hidden("stop",!active);
  hidden("open",!state?.link);
  hidden("export",active || !report?.covered);
  hidden("progress",!report);
  hidden("report",active || !report || (!report.covered && paused));
  $("scan").disabled = false;
  $("stop").disabled = false;
  $("info").className = "";
  showPair(false);
  if (!state) {
    if (!hasChoices) {
      label("title",page ? "No policy detected" : "Page unavailable");
      label("info",page ? "Open the site’s terms or privacy policy, or highlight a passage of at least 20 characters. Then click Policy Lens again." :
        "Chrome can’t share this page. Open a website’s terms or privacy policy, then click Policy Lens there.");
      return;
    }
    label("title","Before you agree");
    label("info","");
    const choices = page.choices;
    label("single",choices[0].title);
    hidden("single",choices.length > 1);
    hidden("picker",choices.length === 1);
    $("picker").replaceChildren(...choices.map(c => new Option(c.title,c.id)));
    showChoice();
    return;
  }
  label("title",active ? "Scanning policy" : stage);
  if (!report) {
    label("info",state.message || "Looking for the policy text…");
    return;
  }
  if (report.mode) paired = true;
  if (paused) {
    if (needsKey) paired = false;
    showPair(!paired);
    label("scan","Resume");
  }
  let info = phase === "done" && !report.partial ? "" : report.message;
  if (active) info = "You can close this popup. Reopen it on this page to check progress.";
  if (report.fallback) info = modeLabel(report.requestedMode) + " unavailable. Using " + modeLabel(report.mode) + ". " + info;
  if (report.truncated && phase !== "done") info += " Only the first 60,000 characters are included.";
  label("info",info);
  if (report.partial && !active) $("info").className = "warning";
  const percent = Math.floor(100 * report.covered / report.characters);
  label("stage",active ? stage : report.completedSections + (report.completedSections === 1 ? " section" : " sections") + " processed");
  label("percent",percent + "%");
  $("meter").value = percent;
  label("coverage",report.covered.toLocaleString() + " / " + report.characters.toLocaleString() +
    " characters · " + modeLabel(report.mode || report.requestedMode));
  if (!active) renderFindings(report);
}

function showTopicHelp() {
  const copy = {
    auto:"Looks for more topics using wording and meaning.",
    selective:"Suggests fewer topics by checking both models for agreement.",
    classic:"Uses the original word-based classifier without MiniLM."
  };
  label("topicHelp",copy[$("topicPolicy").value]);
}

async function refresh() {
  page = await call("lens:state");
  label("site",page.site);
  const {scanMode,topicPolicy} = await chrome.storage.local.get(["scanMode","topicPolicy"]);
  $("topicPolicy").value = ["classic","selective"].includes(topicPolicy) ? topicPolicy : "auto";
  showTopicHelp();
  $("form").elements.mode.value = ["deep","dual"].includes(scanMode) ? scanMode : "fast";
  const result = await service("status");
  paired = result.paired;
  render(result.state);
}

async function openPolicy(choice) {
  const {url} = await call("lens:open-link",{choice});
  const target = new URL(url);
  if (!/^https?:$/.test(target.protocol) || target.username || target.password ||
      (tab.url?.startsWith("https:") && target.protocol !== "https:")) throw Error("Unsupported link.");
  // Only explicit navigation opens a site. Scans never replace an in-progress signup.
  await chrome.tabs.create({url:target.href,openerTabId:tab.id,windowId:tab.windowId});
  window.close();
}

$("close").onclick = () => window.close();
$("picker").onchange = showChoice;
$("topicPolicy").onchange = showTopicHelp;
$("visits").onchange = async event => {
  const toggle = event.target;
  toggle.disabled = true;
  try {
    if (toggle.checked) await chrome.permissions.request({origins});
    else await chrome.permissions.remove({origins});
    const {enabled} = await service("sync");
    toggle.checked = enabled;
    if (page && tab.url?.startsWith("https:")) await call("lens:watch",{enable:enabled});
  } catch {
    toggle.checked = await chrome.permissions.contains({origins});
    error("Check site access in Chrome and refresh the site.");
  } finally { toggle.disabled = false; }
};
$("form").onsubmit = async event => {
  event.preventDefault();
  error("");
  $("scan").disabled = true;
  try {
    const key = $("key").disabled ? "" : $("key").value.trim();
    if (!paired && !$("key").disabled && !key) throw Error("Enter the code from start.cmd.");
    if (!current && selected().external) return await openPolicy(selected().id);
    const result = current ? await service("resume",{key}) :
      await service("start",{choice:selected().id,mode:$("form").elements.mode.value,topicPolicy:$("topicPolicy").value,key});
    $("key").value = "";
    if (result.state) render(result.state);
  } catch (err) {
    error(err.message);
    $("scan").disabled = false;
  }
};
$("stop").onclick = async () => {
  $("stop").disabled = true;
  try { await service("stop"); }
  catch (err) { error(err.message); $("stop").disabled = false; }
};
$("reset").onclick = async () => {
  try {
    await service("clear");
    $("key").value = "";
    await refresh();
    window.scrollTo(0,0);
  } catch (err) { error(err.message); }
};
$("open").onclick = () => openPolicy(current.link).catch(err => error(err.message));
$("export").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(current.report,null,2)],{type:"application/json"}));
  a.download = "policy-lens-report.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href),3000);
};

chrome.runtime.onMessage.addListener((msg,sender) => {
  if (msg?.target !== "popup" || sender.url !== chrome.runtime.getURL("offscreen.html") ||
      msg.tabId !== tab?.id || msg.id !== page?.id) return;
  render(msg.state);
});

async function start() {
  $("visits").checked = await chrome.permissions.contains({origins});
  [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  try {
    if (!/^https?:/.test(tab?.url)) throw Error("Restricted");
    await chrome.scripting.executeScript({
      target:{tabId:tab.id},files:["detector.js","card.js","guard.js"]
    });
    await refresh();
  } catch {
    page = null;
    render(null);
  }
}
start();
