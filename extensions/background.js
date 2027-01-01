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

const popup = chrome.runtime.getURL("toolbar.html");
const engine = chrome.runtime.getURL("offscreen.html");
let creating;

async function ensureEngine() {
  const contexts = await chrome.runtime.getContexts({
    contextTypes:["OFFSCREEN_DOCUMENT"], documentUrls:[engine]
  });
  if (contexts.length) return;
  if (!creating) {
    creating = chrome.offscreen.createDocument({
      url:"offscreen.html", reasons:["DOM_PARSER","WORKERS"],
      justification:"Parse a selected policy and run its local scan while the toolbar popup is closed."
    }).finally(() => { creating = null; });
  }
  await creating;
}

function sendEngine(message) {
  return chrome.runtime.sendMessage({...message, target:"engine"});
}

// The page only supplies a user-selected source. Pairing and results stay in extension contexts.
async function handle(message, sender) {
  if (sender.id !== chrome.runtime.id) return;
  const {action, id, tabId} = message;
  if (sender.url === popup) {
    if (action === "sync") return {enabled:await refresh()};
    if (!Number.isInteger(tabId) || !id) return;
    if (action === "status") {
      const saved = await chrome.storage.session.get("key");
      const current = await sendEngine({action, tabId, id}).catch(() => null);
      return {paired:Boolean(saved.key), state:current?.state};
    }
    if (action === "start" || action === "resume") {
      const key = message.key?.trim() || (await chrome.storage.session.get("key")).key;
      if (!key) return {error:"Enter the pairing code from start.cmd."};
      await ensureEngine();
      return sendEngine({action, tabId, id, key, choice:message.choice, mode:message.mode, topicPolicy:message.topicPolicy});
    }
    if (action === "stop" || action === "clear") return sendEngine({action, tabId, id});
    return;
  }
  if (sender.url === engine) {
    if (action === "read") {
      return chrome.tabs.sendMessage(tabId, {type:"lens:read", id, choice:message.choice}, {frameId:0});
    }
    if (action === "paired") {
      await chrome.storage.session.set({key:message.key});
      await chrome.storage.local.set({scanMode:message.mode,topicPolicy:message.topicPolicy || "auto"});
    } else if (action === "expired") {
      if ((await chrome.storage.session.get("key")).key === message.key) {
        await chrome.storage.session.remove("key");
      }
    }
    return {ok:true};
  }
  if (!sender.tab || sender.frameId !== 0 || !/^https?:/.test(sender.url)) return;
  if (action === "open") {
    if (!sender.tab.active || !chrome.action.openPopup) return {error:true};
    await chrome.action.openPopup({windowId:sender.tab.windowId});
    return {ok:true};
  }
  if (action === "leave") {
    await sendEngine({action:"clear",tabId:sender.tab.id,id}).catch(() => {});
    return {ok:true};
  }
}

chrome.runtime.onMessage.addListener((msg, sender, respond) => {
  if (msg?.target !== "service") return;
  handle(msg, sender).then(respond, () => respond({error:"Refresh the page and open Policy Lens again."}));
  return true;
});

chrome.tabs.onRemoved.addListener(tabId => {
  sendEngine({action:"clear",tabId}).catch(() => {});
});
