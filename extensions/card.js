// This reminder never handles a pairing code, policy report or model request.
(() => {
  function mount(host, close) {
    const root = host.attachShadow({mode:"closed"});
    const style = new CSSStyleSheet();
    style.replaceSync(`
      section {font:14px/1.45 "Segoe UI",system-ui,sans-serif; padding:17px 19px;
        color:#f3f8ff;background:linear-gradient(130deg,#143556,#0a1d34 65%);
        border:1px solid #385871;border-radius:17px;box-shadow:0 12px 44px #00142750}
      header {display:flex;align-items:center;justify-content:space-between;font-size:15px;color:#70ebc9}
      p {color:#d0e1ef;margin:8px 0 14px;overflow-wrap:anywhere}
      button {font:inherit;font-weight:650;cursor:pointer;border:none;color:#082738;background:#65e4c1;
        border-radius:10px;padding:10px 14px;width:100%}
      button:hover {filter:brightness(1.1)}
      header button {width:28px;padding:0;background:#ffffff12;color:white;font-size:19px}
      button:focus-visible {outline:3px solid #acf2ff;outline-offset:3px}
    `);
    root.adoptedStyleSheets = [style];
    const panel = document.createElement("section");
    const header = document.createElement("header");
    const brand = document.createElement("strong");
    brand.textContent = "Policy Lens";
    const dismiss = document.createElement("button");
    dismiss.textContent = "×";
    dismiss.setAttribute("aria-label","Dismiss Policy Lens");
    dismiss.onclick = event => { if (event.isTrusted) close(); };
    header.append(brand,dismiss);
    const text = document.createElement("p");
    text.textContent = "Policy found on " + location.host + ". Review it before you agree.";
    const open = document.createElement("button");
    open.textContent = "Open Policy Lens";
    open.onclick = async event => {
      if (!event.isTrusted) return;
      const reply = await chrome.runtime.sendMessage({target:"service", action:"open"}).catch(() => null);
      if (reply?.ok) close();
      else text.textContent = "Click the Policy Lens icon in your browser toolbar to scan this page.";
    };
    panel.append(header,text,open);
    root.append(panel);
  }
  globalThis.LensCard = {mount};
})();
