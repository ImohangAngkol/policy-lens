// Keep long Ollama requests in the report tab, outside the MV3 worker lifetime.
const reportPage = chrome.runtime.getURL("popup.html");
const matches = ["https://*/*"];
const scriptId = "lens-visit";

async function syncVisits() {
  const allowed = await chrome.permissions.contains({origins: matches});
  const current = await chrome.scripting.getRegisteredContentScripts({ids: [scriptId]});
  if (allowed) {
    const config = {id: scriptId, matches, runAt:"document_idle", persistAcrossSessions:true,
      js:["detector.js","card.js","guard.js","visit.js"]};
    if (current.length) await chrome.scripting.updateContentScripts([config]);
    else await chrome.scripting.registerContentScripts([config]);
  } else if (current.length) {
    await chrome.scripting.unregisterContentScripts({ids:[scriptId]});
  }
  await chrome.storage.local.set({visitsEnabled:allowed});
  return allowed;
}

let sync = Promise.resolve();
function refresh() {
  sync = sync.catch(() => {}).then(syncVisits);
  return sync;
}
chrome.runtime.onInstalled.addListener(() => { refresh(); });
chrome.runtime.onStartup.addListener(() => { refresh(); });
chrome.permissions.onRemoved.addListener(() => { refresh(); });
chrome.permissions.onAdded.addListener(() => { refresh(); });

function address(tabId, job) {
  return reportPage + "#" + tabId + "/" + job;
}

async function handle(message, sender) {
  if (message.type === "lens:sync" && sender.url === chrome.runtime.getURL("toolbar.html")) {
    return {enabled:await refresh()};
  }
  const source = sender.tab?.id;
  if (!source || sender.frameId !== 0 || !/^https?:/.test(sender.url)) return {error:"Invalid source"};
  if (message.type === "lens:link") {
    const destination = new URL(message.url);
    if (!/^https?:$/.test(destination.protocol) || destination.username || destination.password ||
        (sender.url.startsWith("https:") && destination.protocol !== "https:")) throw Error("Invalid destination");
    await chrome.tabs.create({url:destination.href,windowId:sender.tab.windowId});
    return {ok:true};
  }
  if (!/^[a-f0-9]{32}$/.test(message.job)) return {error:"Invalid job"};
  const url = address(source, message.job);
  const paired = Boolean((await chrome.storage.session.get("key")).key);
  const tab = await chrome.tabs.create({
    url, active:!paired || message.preview, openerTabId:source, windowId:sender.tab.windowId
  });
  return {tabId:tab.id};
}

chrome.runtime.onMessage.addListener((message,sender,respond) => {
  if (!["lens:open","lens:sync","lens:link"].includes(message?.type)) return;
  handle(message,sender).then(respond, () => respond({error:"Unable to open report."}));
  return true;
});
