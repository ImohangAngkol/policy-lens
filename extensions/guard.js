// Isolated top-frame reader. Page scripts have no access to extension storage or pairing.
(() => {
  if (globalThis.policyLens || window.top !== window) return;
  const demo = location.origin === "http://127.0.0.1:8765";
  if (location.hostname === "127.0.0.1" && !demo) return;
  const labels = {privacy:"Privacy policy",terms:"Terms of service",cookies:"Cookie notice",agreement:"User agreement"};
  let preferred = "fast";
  let host, ui, job, snapshot, timer, observer, href = location.href;
  let dismissed = false, watching = false, manual = false, toolbarOwnsPreview = false;
  const random = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
    n=>n.toString(16).padStart(2,"0")).join("");

  function hide() {
    host?.remove();
    host = ui = null;
  }
  function close() {
    dismissed = true;
    hide();
  }
  function onNavigation() {
    if (location.href === href) return;
    href = location.href;
    hide();
    snapshot = job = null;
    dismissed = toolbarOwnsPreview = false;
  }
  function detect(includeSelection) {
    const choices = [];
    const add = item => choices.push({...item,id:random()});
    const selection = includeSelection && getSelection()?.toString().trim();
    if (selection && selection.length >= 20 && selection.length <= 60000) {
      add({title:"Selected text",detail:"Check the highlighted passage before scanning.",
           text:selection,preview:true});
    }
    const local = PolicyDetector.extract();
    if (local) {
      add({title:labels[local.kind] + " · On this page",text:local.text,preview:local.truncated,
        detail:local.truncated ? "Long document. Choose a shorter section in the preview." :
        local.text.length.toLocaleString() + " characters · Visible policy text"});
    }
    for (const link of PolicyDetector.discover()) {
      const url = new URL(link.url);
      const external = url.origin !== location.origin || url.hash.startsWith("#/");
      if (location.protocol === "https:" && url.protocol !== "https:") continue;
      add({title:link.label,kind:link.kind,url:link.url,external,detail:external ?
        "Opens " + url.host + " · Review on that page" : "Read from " + url.host + " without sign-in cookies"});
    }
    return {choices, href:location.href};
  }

  function state() {
    return {site:location.host,mode:preferred,progress:job?.progress,
      choices:(snapshot?.choices || []).map(({id,title,detail,external,preview}) =>
        ({id,title,detail,external,preview}))};
  }
  function show() {
    if (dismissed || !chrome.runtime?.id) return;
    if (!host?.isConnected) {
      host = document.createElement("div");
      const style = {all:"initial",position:"fixed",top:"14px",right:"14px",
        width:"min(370px, calc(100vw - 28px))","z-index":"2147483647",display:"block",
        "color-scheme":"dark",direction:"ltr"};
      for (const [name,value] of Object.entries(style)) host.style.setProperty(name,value,"important");
      ui = LensCard.mount(host,{close,pick,focus:focusReport,reset});
      document.documentElement.append(host);
    }
    ui.render(state());
  }
  function reset() {
    job = null;
    snapshot = detect(false);
    if (host) show();
    return state();
  }
  async function focusReport() {
    if (!job) return;
    if (!job.port) return;
    try { job.port.postMessage({type:"focus"}); }
    catch {
      reset();
      ui?.error("The report tab was closed. Start a new review.");
    }
  }
  async function pick(id,mode = preferred) {
    onNavigation();
    if (job) return focusReport();
    const choice = id === "manual" ? {preview:true,title:"Manual review"} :
      snapshot?.choices.find(item=>item.id === id);
    if (!choice) throw Error("Source changed");
    if (choice.external) {
      const result = await chrome.runtime.sendMessage({type:"lens:link",url:choice.url});
      if (result?.error) throw Error("Link not available");
      return;
    }
    preferred = mode === "deep" ? "deep" : "fast";
    const current = {id:random(),choice,mode:preferred,progress:{title:"Preparing review",info:"Opening the local report…"}};
    job = current;
    dismissed = toolbarOwnsPreview = false;
    show();
    try {
      const reply = await chrome.runtime.sendMessage({type:"lens:open",job:current.id,preview:Boolean(choice.preview)});
      if (!reply?.tabId) throw Error("No report");
    } catch (err) {
      if (job === current) reset();
      throw err;
    }
  }

  // The URL comes only from the discovered selection, never from an incoming fetch request.
  async function read(current) {
    const choice = current.choice;
    const source = {mode:current.mode,site:location.host,label:choice.title,preview:Boolean(choice.preview)};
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
      return {...source,url:choice.url,preview:true,unavailable:true};
    }
  }

  chrome.runtime.onConnect.addListener(port => {
    const current = job;
    if (!current || port.name !== "lens:" + current.id ||
        port.sender?.url?.split("#")[0] !== chrome.runtime.getURL("popup.html")) return;
    if (current.port) return port.disconnect();
    current.port = port;
    port.onMessage.addListener(progress => {
      if (job !== current || href !== location.href) return;
      current.progress = progress;
      show();
    });
    port.onDisconnect.addListener(() => {
      if (job !== current) return;
      reset();
    });
    read(current).then(result => {
      if (job !== current || href !== location.href) return port.disconnect();
      port.postMessage(result);
      current.choice = null;
    }).catch(()=>port.disconnect());
  });

  chrome.runtime.onMessage.addListener((message,sender,respond) => {
    if (sender.url !== chrome.runtime.getURL("toolbar.html")) return;
    onNavigation();
    if (message.type === "lens:state") {
      manual = true;
      toolbarOwnsPreview = true;
      if (!job) {
        snapshot = detect(true);
        hide();
      }
      respond(state());
    } else if (message.type === "lens:watch") {
      if (message.enable) {
        toolbarOwnsPreview = false;
        watch();
        schedule();
      } else stop();
      respond({ok:true});
    } else if (message.type === "lens:reset") {
      respond(reset());
    } else if (message.type === "lens:focus" || message.type === "lens:pick") {
      const action = message.type === "lens:focus" ? focusReport() : pick(message.id,message.mode);
      action.then(()=>respond({ok:true}),()=>respond({error:true}));
      return true;
    }
  });

  function inspect() {
    onNavigation();
    if (!chrome.runtime?.id || !watching || dismissed || toolbarOwnsPreview || job || host || document.hidden) return;
    snapshot = detect(false);
    if (snapshot.choices.length) show();
  }
  function schedule() {
    if (!watching || timer || (href === location.href && (host || toolbarOwnsPreview || dismissed || job))) return;
    timer = setTimeout(()=>{timer = null; inspect();},700);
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
    watching = manual = false;
    observer?.disconnect();
    if (!job) { hide(); snapshot = null; }
  }
  chrome.storage.local.get("scanMode").then(({scanMode})=>{
    if (!snapshot && scanMode === "deep") preferred = "deep";
  }).catch(()=>{});
  chrome.storage.onChanged.addListener((changes,area)=>{
    if (area === "local" && changes.scanMode) preferred = changes.scanMode.newValue;
    if (area === "local" && changes.visitsEnabled?.newValue === false) stop();
  });
  for (const event of ["popstate","hashchange","pageshow"]) window.addEventListener(event,schedule);
  document.addEventListener("visibilitychange",schedule);
  window.addEventListener("keydown",e=>{
    if (host && e.isTrusted && e.key === "Escape") close();
  });
  window.addEventListener("click", e => {
    if (!chrome.runtime?.id || !e.isTrusted || !e.cancelable || !(e.target instanceof Element) ||
        e.target === host || !(manual || watching)) return;
    const button = e.target.closest('button,input[type="submit"],[role="button"]');
    const label = (button?.innerText || button?.value || button?.getAttribute("aria-label") || "").trim();
    if (!/^(i agree|agree|accept|accept all|accept terms|agree and continue)$/i.test(label)) return;
    onNavigation();
    if (!demo && !job && !snapshot?.choices.length) snapshot = detect(false);
    if (!demo && !job && !snapshot?.choices.length) return;
    if (!confirm("Policy Lens · Agreement detected\n\nCancel to see the review panel. OK continues your click.")) {
      e.preventDefault();
      e.stopImmediatePropagation();
      dismissed = false;
      if (!job) snapshot = detect(false);
      show();
    }
  },true);
  globalThis.policyLens = {watch};
})();
