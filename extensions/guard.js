// Isolated top-frame reader. Page scripts have no access to extension storage or pairing.
(() => {
  if (globalThis.policyLens || window.top !== window) return;
  const demo = location.origin === "http://127.0.0.1:8765";
  if (location.hostname === "127.0.0.1" && !demo) return;
  const labels = {privacy:"Privacy policy",terms:"Terms of service",cookies:"Cookie notice",agreement:"User agreement"};
  const random = () => crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
  let id = random(), href = location.href, choices = [], lastLink;
  let host, observer, timer, watching = false, activated = false, dismissed = false;

  function hide() {
    host?.remove();
    host = null;
  }
  function leave() {
    chrome.runtime.sendMessage({target:"service",action:"leave",id}).catch(() => {});
    id = random();
    choices = [];
    lastLink = null;
    activated = dismissed = false;
    hide();
  }
  function onNavigation() {
    if (href === location.href) return;
    leave();
    href = location.href;
  }

  function selectedPassage() {
    const privateFields = "input,textarea,select,[contenteditable],[role=textbox],[data-private]";
    const selection = getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount !== 1 ||
        document.activeElement?.closest(privateFields)) return "";
    const range = selection.getRangeAt(0);
    const node = range.commonAncestorContainer;
    const root = node.nodeType === 1 ? node : node.parentElement;
    if (!root || root.closest(privateFields)) return "";
    for (const field of root.querySelectorAll(privateFields)) {
      if (range.intersectsNode(field)) return "";
    }
    return selection.toString().trim();
  }

  function detect(includeSelection) {
    const items = [];
    const add = choice => items.push({...choice,id:random()});
    if (includeSelection) {
      const text = selectedPassage();
      const length = Array.from(text).length;
      if (length >= 20 && length <= 60000) add({title:"Selected passage", text,
        detail:length.toLocaleString() + " selected characters"});
    }
    const local = PolicyDetector.extract();
    if (local) add({title:labels[local.kind] + " · On this page", text:local.text,
      truncated:local.truncated, detail:local.truncated ? "Only the first 60,000 characters will be scanned." :
        Array.from(local.text).length.toLocaleString() + " characters on this page"});
    for (const link of PolicyDetector.discover()) {
      const url = new URL(link.url);
      const external = url.origin !== location.origin || url.hash.startsWith("#/");
      if (location.protocol === "https:" && url.protocol !== "https:") continue;
      add({title:link.label,kind:link.kind,url:link.url,external,
        detail:external ? "Open " + url.host + " in a new tab to scan it there." : "Public policy on " + url.host});
    }
    return items;
  }

  function show() {
    if (host?.isConnected || dismissed || !chrome.runtime?.id) return;
    host = document.createElement("div");
    const style = {all:"initial",position:"fixed",top:"14px",right:"14px",
      width:"min(350px, calc(100vw - 28px))","z-index":"2147483647",display:"block",
      "color-scheme":"dark",direction:"ltr"};
    for (const [name,value] of Object.entries(style)) host.style.setProperty(name,value,"important");
    LensCard.mount(host, () => {dismissed = true; hide();});
    document.documentElement.append(host);
  }

  // The URL comes only from the discovered selection, never from an incoming fetch request.
  async function read(choice) {
    const source = {site:location.host, label:choice.title, truncated:Boolean(choice.truncated)};
    if (!choice.url) return {...source,text:choice.text || ""};
    const target = new URL(choice.url);
    if (target.origin !== location.origin || target.username || target.password) throw Error("Different site");
    try {
      const response = await fetch(target.href,{mode:"same-origin",credentials:"omit",
        referrerPolicy:"no-referrer",redirect:"error",signal:AbortSignal.timeout(12000)});
      if (!response.ok || !/^text\/html\b/i.test(response.headers.get("content-type") || ""))
        throw Error("Not HTML");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let bytes = 0, html = "";
      while (true) {
        const {done,value} = await reader.read();
        if (done) break;
        bytes += value.byteLength;
        if (bytes > 2000000) {
          await reader.cancel();
          throw Error("Too large");
        }
        html += decoder.decode(value,{stream:true});
      }
      return {...source,html:html+decoder.decode(),url:choice.url,kind:choice.kind};
    } catch {
      return {...source,url:choice.url,kind:choice.kind};
    }
  }

  chrome.runtime.onMessage.addListener((msg,sender,respond) => {
    if (sender.id !== chrome.runtime.id) return;
    onNavigation();
    if (msg.type === "lens:read") {
      if (sender.tab || (sender.url && sender.url !== chrome.runtime.getURL("background.js"))) return;
      const choice = choices.find(item => item.id === msg.choice);
      if (id !== msg.id || !choice || choice.external) return respond({error:true});
      lastLink = choice.url ? choice : null;
      read(choice).then(data => respond(msg.id === id ? data : {error:true}), () => respond({error:true}));
      return true;
    }
    if (sender.url !== chrome.runtime.getURL("toolbar.html")) return;
    if (msg.type === "lens:state") {
      activated = dismissed = true;
      hide();
      choices = detect(true);
      respond({id,site:location.host,choices:choices.map(({id,title,detail,external}) =>
        ({id,title,detail,external}))});
    } else if (msg.type === "lens:open-link") {
      const choice = choices.find(item => item.id === msg.choice) ||
        (lastLink?.id === msg.choice && lastLink);
      if (id !== msg.id || !choice?.url) return respond({error:true});
      // Return only a discovered URL on an explicit Open policy click.
      respond({url:choice.url});
    } else if (msg.type === "lens:watch") {
      if (msg.enable) watch();
      else stop();
      respond({ok:true});
    }
  });

  function inspect() {
    onNavigation();
    if (!watching || dismissed || host || document.hidden || !chrome.runtime?.id) return;
    if (detect(false).length) show();
  }
  function schedule() {
    if (!watching || timer || (href === location.href && (host || dismissed))) return;
    timer = setTimeout(() => {timer = null; inspect();},700);
  }
  function watch() {
    if (watching || (!demo && location.protocol !== "https:")) return;
    watching = true;
    observer = new MutationObserver(schedule);
    observer.observe(document.documentElement,{subtree:true,childList:true,attributes:true,
      attributeFilter:["href","open","aria-hidden"]});
    schedule();
  }
  function stop() {
    if (demo) return;
    watching = false;
    observer?.disconnect();
    hide();
  }
  chrome.storage.onChanged.addListener((changes,area) => {
    if (area === "local" && changes.visitsEnabled?.newValue === false) stop();
  });
  window.addEventListener("pagehide", () => { if (chrome.runtime?.id) leave(); });
  for (const event of ["popstate","hashchange","pageshow"]) window.addEventListener(event,schedule);
  document.addEventListener("visibilitychange",schedule);
  window.addEventListener("keydown",e => {
    if (host && e.isTrusted && e.key === "Escape") { dismissed = true; hide(); }
  });
  window.addEventListener("click",e => {
    if (!chrome.runtime?.id || !e.isTrusted || !e.cancelable || !(e.target instanceof Element) ||
        e.target === host || !(activated || watching)) return;
    const button = e.target.closest('button,input[type="submit"],[role="button"]');
    const label = (button?.innerText || button?.value || button?.getAttribute("aria-label") || "").trim();
    if (!/^(i agree|agree|accept|accept all|accept terms|agree and continue)$/i.test(label)) return;
    onNavigation();
    if (!demo && !detect(false).length) return;
    if (!confirm("Policy Lens · Agreement detected\n\nCancel to review the policy. OK continues your click.")) {
      e.preventDefault();
      e.stopImmediatePropagation();
      dismissed = false;
      show();
    }
  },true);
  globalThis.policyLens = {watch};
})();
