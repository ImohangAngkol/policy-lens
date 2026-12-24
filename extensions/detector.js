// Shared by the page reader and the detached HTML reader. Never follow links here.
(() => {
  const LIMIT = 60000;
  const HIDDEN = '[hidden],[inert],[aria-hidden="true"],dialog:not([open]),template,noscript,script,style';
  const PRIVATE = '[contenteditable]:not([contenteditable="false"]),[role="textbox"],[role="grid"],' +
    '[data-private],input,textarea,select,option,iframe,object,embed';
  const SKIP = [HIDDEN, PRIVATE, 'nav,body > header,footer,aside,button,svg,canvas,video,audio,label',
    '[role="navigation"],[role="banner"],[role="contentinfo"],[role="button"],[role="menu"]'].join(',');
  const BLOCK = /^(?:H[1-6]|DIV|SECTION|ARTICLE|P|BR|LI|DD|DT|TR|TD|TH|BLOCKQUOTE|HR|PRE|SUMMARY)$/;
  const MODAL = 'dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"],' +
    '[id*="cookie" i][id*="banner" i],[id*="consent" i][id*="banner" i]';
  const clean = value => (value || '').replace(/\s+/g, ' ').trim();
  const normalize = value => clean(value).toLowerCase().replace(/[-_/]+/g, ' ').trim();

  function kindOf(value) {
    const label = normalize(value);
    if (/\bcookies?\s+(?:policy|notice|statement|declaration|consent)\b/.test(label) ||
        /^cookies?$/.test(label)) return 'cookies';
    if (/\b(?:privacy|data protection|personal data)\s+(?:policy|policies|statement|notice|terms|agreement)\b/.test(label) ||
        /^(?:your |our )?privacy$/.test(label)) return 'privacy';
    if (/\bterms (?:of (?:use|service|sale|purchase|access|business|agreement)|(?:and |& )?conditions)\b/.test(label) ||
        /^(?:.{1,55} )?(?:terms|tos|t&c)$/.test(label)) return 'terms';
    if (/\b(?:user|license|licence|service|subscriber|subscription|membership|customer) agreement\b|\beula\b/.test(label)) return 'agreement';
    return null;
  }

  function pathKind(url) {
    const parts = url.pathname.replace(/\.(?:html?|php|aspx?)$/i, '').split('/').filter(Boolean);
    return kindOf(parts.at(-1)) ||
      (/^(?:index|[a-z]{2}(?:-[a-z]{2})?)$/i.test(parts.at(-1)) && kindOf(parts.at(-2))) || null;
  }

  function hidden(el) {
    if (el.matches(HIDDEN)) return true;
    // Detached DOMParser documents have no associated window or layout.
    const style = el.ownerDocument.defaultView?.getComputedStyle(el) || el.style;
    return style?.display === 'none' || /^(hidden|collapse)$/.test(style?.visibility) ||
      style?.contentVisibility === 'hidden';
  }

  function visible(el) {
    for (let node = el; node; node = node.parentElement) {
      if (hidden(node)) return false;
    }
    return true;
  }

  function usable(url) {
    return /^https?:$/.test(url.protocol) && !url.username && !url.password &&
      !/\/(?:log[-_]?in|sign[-_]?in|sign[-_]?up|register|oauth|auth|logout|password|dashboard|checkout|settings|preferences|profile)(?:[/.]|$)/i.test(url.pathname) &&
      !/\.(?:pdf|docx?|zip|exe|png|jpe?g|json|xml|csv|xlsx?)(?:\/)?$/i.test(url.pathname) &&
      ![...url.searchParams.keys()].some(key => /token|session|passw|secret|email|auth|signature|api.?key|^code$|^sid$/i.test(key));
  }

  function discover(doc = document, url = location.href) {
    const found = new Map();
    const here = new URL(url);
    here.hash = '';
    let base = here;
    try { base = new URL(doc.querySelector('base[href]')?.getAttribute('href') || '', here); }
    catch { /* Ignore malformed base elements. */ }
    for (const a of doc.querySelectorAll('a[href]:not([download])')) {
      const href = a.getAttribute('href').trim();
      if (!href || href.startsWith('#') || href.length > 2048) continue;
      let target;
      try { target = new URL(href, base); } catch { continue; }
      const label = clean(a.getAttribute('aria-label')) || clean(a.textContent) || clean(a.title);
      const kind = pathKind(target) || (label.length < 100 && kindOf(label));
      if (!kind || !usable(target) || a.closest(PRIVATE) || !visible(a)) continue;
      // Multiple section anchors often point to a single document.
      if (!target.hash.startsWith('#/')) target.hash = '';
      if (target.href === here.href || found.has(target.href)) continue;
      found.set(target.href, {url: target.href, label: label.slice(0, 85) || target.pathname, kind});
      if (found.size === 8) break;
    }
    return Array.from(found.values());
  }

  function read(root, kind) {
    const parts = [];
    let length = 0;
    const walker = root.ownerDocument.createTreeWalker(root, 5, { // elements and text
      acceptNode(node) {
        if (node.nodeType === 3) return 1;
        if (node.matches(SKIP) || hidden(node)) return 2; // exclude the entire subtree
        if (node.matches('form') && node.querySelector('input:not([type="hidden"]),textarea,select')) return 2;
        if (node.matches('details:not([open]) > :not(summary)')) return 2;
        return 1;
      }
    });
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeType === 1) {
        if (BLOCK.test(node.tagName) && parts.length && parts.at(-1) !== '\n') parts.push('\n');
        continue;
      }
      const line = clean(node.nodeValue);
      if (!line) continue;
      if (parts.length && parts.at(-1) !== '\n' && !/^[.,:;!?)]/.test(line)) parts.push(' ');
      parts.push(line);
      length += line.length;
      if (length > LIMIT) break;
    }
    const text = parts.join('').trim();
    if (text.length < 100 || !/\b(?:we|you|our|your|users?|members?|customers?|information|personal data|cookies?|license|subscription|billing|arbitration)\b/i.test(text)) return null;
    return {text:text.slice(0, LIMIT), kind, truncated:text.length > LIMIT};
  }

  function extract(doc = document, url = location.href, kind = null) {
    if (!doc.body) return null;
    for (const dialog of doc.querySelectorAll(MODAL)) {
      if (!visible(dialog) || dialog.closest(PRIVATE)) continue;
      const heading = dialog.querySelector('h1,h2,h3,[role="heading"]');
      const label = clean(heading?.textContent || dialog.getAttribute('aria-label'));
      const nearby = clean(dialog.textContent.slice(0, 500));
      const modalKind = kindOf(label) || (/\b(?:we|site|website|partners) (?:may )?use cookies\b/i.test(nearby) ? 'cookies' : null);
      if (!modalKind) continue;
      const result = read(dialog, modalKind);
      if (result) return result;
    }
    const current = new URL(url);
    if (!usable(current) || /\/(?:account|inbox|spreadsheets|mail|editor|documents?|admin)(?:\/|$)/i.test(current.pathname)) return null;
    const root = doc.querySelector('main,[role="main"]') || doc.querySelector('article') || doc.body;
    if (!visible(root) || root.closest(PRIVATE) || root.querySelector('input[type="password"]')) return null;
    const heading = root.querySelector('h1,[role="heading"][aria-level="1"]') || doc.querySelector('h1');
    const headingKind = heading && visible(heading) && kindOf(heading.textContent);
    const routeKind = pathKind(current);
    const titleKind = kindOf(doc.title);
    // A link label alone is not proof that the fetched target really is a policy.
    const identified = headingKind || (routeKind && (titleKind || kind || !heading)) ||
      (!heading && titleKind);
    if (!identified) return null;
    const result = read(root, identified);
    if (!result) return null;
    if (!headingKind && !/\b(?:collect|share|sell|retain|process|disclose|store|cookies|agree|govern|accept|renew|license|privacy policy|terms of)\b/i.test(result.text)) return null;
    return result;
  }

  globalThis.PolicyDetector = Object.freeze({discover, extract});
})();
