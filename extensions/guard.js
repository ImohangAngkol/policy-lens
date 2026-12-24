(() => {
  if (window.policyLensGuard || (location.hostname === "127.0.0.1" && location.port !== "8765")) return;
  window.policyLensGuard = true;
  window.addEventListener("click", event => {
    if (!event.isTrusted || !event.cancelable) return;
    const button = event.target.closest?.('button,input[type="submit"],[role="button"]');
    if (!button) return;
    const label = (button.innerText || button.value || button.getAttribute("aria-label") || "").trim();
    if (!/^(i agree|agree|accept|accept all|accept terms|agree and continue)$/i.test(label)) return;
    const proceed = window.confirm("Policy Lens • Agreement detected\n\nCancel to review the terms using the Policy Lens toolbar icon. Choose OK only if you want to continue with this click.");
    if (!proceed) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
})();
