// The toolbar and the isolated visit panel share one compact view.
(() => {
  const css = `
    :host {all:initial}
    * {box-sizing:border-box}
    .lens {color-scheme:dark;background:radial-gradient(ellipse at 90% 0%,#154160 0%,transparent 46%),#091d36;color:#f6fafc;font:14px/1.48 "Segoe UI",system-ui,sans-serif;letter-spacing:normal;text-align:left;direction:ltr;padding:20px 21px 16px;overflow:auto;max-height:min(590px,calc(100vh - 28px));overscroll-behavior:contain;border-radius:18px;border:1px solid #31506b;box-shadow:0 14px 48px #00172e40}
    .native {max-height:580px;border:0;border-radius:0;box-shadow:none}
    header,.brand,.linkrow,.prefs,.action,.score {display:flex;align-items:center;gap:10px}
    header,.linkrow,.prefs,.score {justify-content:space-between}
    .brand {font-size:17px;letter-spacing:-.45px;font-weight:700}
    .logo {width:29px;height:29px;border:2px solid #47e4bc;border-radius:48% 48% 48% 12%;display:grid;place-items:center;transform:rotate(-45deg);background:#15daab15}
    .logo:after {content:"";width:11px;height:11px;border:3px solid #47e4bc;border-radius:50%}
    button,select {font:inherit;cursor:pointer;color:inherit;max-width:100%;background:none;border:0;padding:0}
    button:focus-visible,select:focus-visible,input:focus-visible {outline:3px solid #7ddffc;outline-offset:2px}
    button:disabled {cursor:wait;opacity:.6}
    .close {border-radius:50%;background:#ffffff12;color:#cde0ee;width:29px;height:29px;font:21px/1 system-ui}
    .domain {margin:21px 0 4px;color:#56e6c3;font-weight:600;font-size:13px;overflow-wrap:anywhere}
    h2 {margin:0 0 8px;font-weight:700;font-size:24px;line-height:1.2;letter-spacing:-.65px}
    p {margin:0 0 15px;color:#bfd0df;overflow-wrap:anywhere}
    .box,select {display:block;border-radius:11px;background:#142e4b;color:white;padding:12px 14px;width:100%;border:1px solid #334e69;font-size:14px;font-weight:600;overflow-wrap:anywhere}
    .mode {display:block;margin-top:12px;color:#c7d9eb;font-size:12px}
    .mode[hidden] {display:none}
    .mode select {padding:9px 12px;margin-top:4px;background:#0b243e}
    .detail {font-size:12px;margin:6px 0 0;color:#a8c0d3}
    .action {justify-content:center;background:#47e4bc;color:#042c34;width:100%;font-weight:700;border-radius:11px;padding:12px;margin:17px 0 10px;font-size:15px}
    .action:hover {background:#78f0d2}
    .linkrow {font-size:12px;color:#bbd4e5;flex-wrap:wrap}
    .linkrow button {font-size:13px;font-weight:600;color:#e5eff7;padding:4px 0}
    .linkrow button:hover {text-decoration:underline}
    .prefs {padding:13px 0 0;margin-top:12px;border-top:1px solid #ffffff24;font-weight:600;font-size:13px;cursor:pointer}
    input {appearance:none;margin:0;background:#536783;border:0;border-radius:15px;width:37px;height:22px;cursor:pointer;padding:3px}
    input:after {display:block;content:"";width:16px;height:16px;border-radius:50%;background:#fff}
    input:checked {background:#20b491}
    input:checked:after {transform:translateX(15px)}
    .err {color:#ffca87;margin:8px 0;font-size:13px}
    .score {margin:15px 0 8px;padding:12px;background:#ffffff0c;border-radius:11px}
    .score b {font-size:21px;color:#ffce8f}
    progress {display:block;width:100%;height:7px;accent-color:#47e4bc}
  `;
  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function mount(host, actions) {
    const root = host.attachShadow({mode:"closed"});
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    root.adoptedStyleSheets = [sheet];
    const panel = node("section", "", actions.settings ? "lens native" : "lens");
    panel.setAttribute("aria-label","Policy Lens review");
    const header = node("header"), brand = node("div","","brand");
    brand.append(node("i","","logo"),node("span","Policy Lens"));
    const close = node("button","×","close");
    close.setAttribute("aria-label","Close Policy Lens");
    close.onclick = e => { if (e.isTrusted) actions.close(); };
    header.append(brand,close);
    const body = node("div"), problem = node("div","","err");
    problem.setAttribute("role","alert");
    const error = message => problem.textContent = message;
    panel.append(header,body,problem);
    root.append(panel);
    panel.onkeydown = e => { if (e.key === "Escape") actions.close(); };
    if (actions.settings) {
      const toggle = node("input");
      toggle.type = "checkbox";
      toggle.checked = actions.enabled;
      const label = node("label","Show on visits","prefs");
      label.append(toggle);
      panel.append(label,node("p","Detect policies on HTTPS sites. AI review starts only when you choose it.","detail"));
      toggle.onchange = async e => {
        if (!e.isTrusted) return;
        toggle.disabled = true;
        error("");
        try { toggle.checked = await actions.settings(toggle.checked); }
        catch { toggle.checked = !toggle.checked; error("Permission unchanged. Check site access in Chrome."); }
        finally { toggle.disabled = false; }
      };
    }
    function button(title,fn,cls) {
      const btn = node("button",title,cls);
      btn.onclick = async e => {
        if (!e.isTrusted) return;
        btn.disabled = true;
        error("");
        try { await fn(); } catch { error("Reopen Policy Lens or refresh this page to try again."); }
        finally { btn.disabled = false; }
      };
      return btn;
    }
    function render(state) {
      const {site,choices,progress} = state;
      body.replaceChildren(node("div",site,"domain"));
      const row = node("div","","linkrow");
      if (progress && !progress.done) body.setAttribute("aria-live","polite");
      const mode = node("select");
      const modeLabel = node("label","Scan mode","mode");
      for (const [id,name] of [["fast","Fast Scan · Qwen3 1.7B"],["deep","Deep Scan · Qwen3 4B"]]) {
        const option = node("option",name);
        option.value = id;
        mode.append(option);
      }
      mode.value = state.mode === "deep" ? "deep" : "fast";
      modeLabel.append(mode);
      const manual = () => actions.pick("manual",mode.value);
      if (progress) {
        body.append(node("h2",progress.title),node("p",progress.info));
        if (progress.score != null) {
          const score = node("div","","score");
          score.append(node("span","Highest PLSS · " + progress.severity),node("b",progress.score + "/10"));
          body.append(score);
        }
        if (progress.percent != null) {
          const bar = node("progress");
          bar.max = 100;
          bar.value = progress.percent;
          bar.setAttribute("aria-label","Review progress");
          body.append(bar,node("p",progress.percent + "% of submitted text processed","detail"));
        }
        body.append(button(progress.button || "View full report ↗",actions.focus,"action"));
        if (progress.done) row.append(button("Choose another policy",actions.reset));
        row.append(node("span",progress.engine || "Local AI · PLSS 1.0"));
      } else if (choices.length) {
        body.append(node("h2","Before you agree"),node("p","Check how your data is shared, what you may pay and which rights are affected."));
        const picker = node(choices.length > 1 ? "select" : "div","","box");
        picker.setAttribute("aria-label","Choose a policy");
        if (choices.length === 1) picker.textContent = choices[0].title;
        else for (const choice of choices) {
          const option = node("option",choice.title);
          option.value = choice.id;
          picker.append(option);
        }
        const selected = () => choices[picker.selectedIndex] || choices[0];
        const detail = node("p","","detail");
        const go = button("",() => actions.pick(selected().id,mode.value),"action");
        function update() {
          const choice = selected();
          modeLabel.hidden = Boolean(choice.external);
          detail.textContent = choice.detail;
          go.textContent = choice.external ? "Open policy ↗" : choice.preview ? "Preview passage →" : "Analyze policy →";
        }
        picker.onchange = update;
        update();
        body.append(picker,detail,modeLabel,go);
        row.append(button("Manual review",manual),node("span","Local AI review"));
      } else {
        body.append(node("h2","No policy detected"),node("p","Open the site's terms, select a passage, or paste text into a manual review."),
          button("Open manual review →",manual,"action"));
      }
      body.append(row);
    }
    return {render,error};
  }
  globalThis.LensCard = {mount};
})();
