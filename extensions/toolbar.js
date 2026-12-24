const origins = ["https://*/*"];
let tab, ready = false;

async function call(message) {
  const reply = await chrome.tabs.sendMessage(tab.id, message, {frameId:0});
  if (!reply || reply.error) throw Error("Page changed");
  return reply;
}

async function settings(enable) {
  // Call permissions.request directly in the checkbox gesture.
  if (enable) {
    if (!await chrome.permissions.request({origins})) return false;
  } else await chrome.permissions.remove({origins});
  const result = await chrome.runtime.sendMessage({type:"lens:sync"});
  if (result.error) throw Error(result.error);
  if (ready && tab.url.startsWith("https:")) {
    await call({type:"lens:watch",enable:result.enabled}).catch(()=>{});
  }
  return result.enabled;
}

async function start() {
  [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  const enabled = await chrome.permissions.contains({origins});
  const close = () => window.close();
  const ui = LensCard.mount(document.getElementById("panel"),{
    close,settings,enabled,
    async pick(id,mode) {
      if (ready) await call({type:"lens:pick",id,mode});
      else await chrome.tabs.create({url:chrome.runtime.getURL("popup.html")});
      close();
    },
    async focus() { await call({type:"lens:focus"}); close(); },
    async reset() { ui.render(await call({type:"lens:reset"})); }
  });
  try {
    if (!/^https?:/.test(tab?.url)) throw Error("Restricted");
    await chrome.scripting.executeScript({
      target:{tabId:tab.id},files:["detector.js","card.js","guard.js"]
    });
    const state = await call({type:"lens:state"});
    state.mode = (await chrome.storage.local.get("scanMode")).scanMode;
    ready = true;
    ui.render(state);
  } catch {
    ui.render({site:"Manual review",choices:[]});
  }
}
start();
