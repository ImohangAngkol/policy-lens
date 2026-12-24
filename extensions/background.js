chrome.action.onClicked.addListener(async tab => {
  if (/^https?:/.test(tab.url || "")) {
    try {
      await chrome.scripting.executeScript({target:{tabId:tab.id},files:["guard.js"]});
    } catch { /* Restricted pages still support paste. */ }
  }
  await chrome.tabs.create({url:chrome.runtime.getURL("popup.html") + "#" + tab.id});
});
