"""Conservative, source-only checks for the experimental PLSS metric meanings.

This layer never creates a finding. Inputs are a category and a verified quote span.
When rules cannot assign one value, keep that metric unknown. This is deliberately
a small English grammar. It is not a legal or general semantic classifier.
"""
import re

ANCHOR = {
    "sale": r"\b(?:sell(?:s|ing)?|sold|sale of)\b",
    "sharing": r"\b(?:shar(?:e[ds]?|ing)|disclos(?:e[ds]?|ure|ing)|transfer(?:red|ring|s)?)\b",
    "renewal": (r"\b(?:renew(?:s|ed|ing|als?)?|auto[- ]renew(?:s|al)?|subscription|"
                r"charge[ds]? (?:your|the) (?:credit |debit )?card|recurring (?:payment|charge)s?)\b"),
    "arbitration": r"\b(?:arbitrat(?:e|ion|or)|jury trial|right to sue)\b",
}
# Break on sentence and paragraph boundaries. A partial sentence at the margin
# is never treated as a complete condition.
BREAK = re.compile(r"(?<=[.!?;])\s+|\n\s*\n")
QUALIFIERS = {
    "sale": r"(?:(?:once|after) (?:sold|the sale),? |(?:the )?(?:copies|data|information) (?:already )?(?:sold |transferred )?)",
    "sharing": r"(?:(?:once|after) (?:shared|disclosed),? |(?:the )?(?:copies|data|information) (?:already )?(?:shared |disclosed )?)",
    "renewal": r"(?:(?:to avoid (?:a |the )?charge,? )?(?:you (?:must |can )?)?cancel\b|(?:all |these |the |your )?(?:renewal )?(?:charges?|fees?|payments?|refunds?|billing|renewals?)\b|no refunds?\b)",
    "arbitration": r"(?:(?:you |members? )?(?:waive|must waive)|(?:the |this )?(?:ruling|decision|award) )",
}
CONTROL = (r"(?:(?:(?:all |every )?(?:users?|members?|customers?|subscribers?|accounts?)(?: are included and)?|you) "
           r"(?:can(?:not|'t| not)?|may(?: not)?|must) opt[ -]out|there is no opt[ -]out|no opt[ -]out)")
SENSITIVE = (r"\b(?:(?:precise|exact|real[- ]time|fine[- ]grained) (?:gps |location )?(?:location|gps|geolocation|coordinates|history)"
             r"(?: history| data)?|gps (?:history|coordinates)|biometric (?:data|identifiers)|medical (?:records|history)|health data)\b")
SCOPE = (r"\b(?:(?:all|every|each) (?:users?|members?|accounts?|customers?|subscribers?|disputes?|visitors?)"
         r"|(?:every|each|per) (?:day|week|month|year)|daily|weekly|monthly|annually|yearly|recurring)\b")
MANDATORY = (r"\b(?:cannot opt[ -]out|can not opt[ -]out|can't opt[ -]out|may not opt[ -]out|"
             r"no opt[ -]out(?: is available)?|opt[ -]out is (?:not available|unavailable)|"
             r"must (?:be (?:resolved|settled)|resolve|submit|arbitrate)|mandatory arbitration)\b")
DEADLINE = (r"\b(?:cancel(?:lation)?|opt[ -]out)\b[^.;!?\n]{0,60}?\b(?:at least )?"
            r"(?:\d+|one|two|three|seven|thirty) (?:business )?(?:hours?|days?|weeks?)"
            r"(?: (?:before|prior to) (?:your |the )?(?:next )?(?:renewal|billing|charge))?\b")
REVERSAL = {
    "renewal": {
        0:r"\b(?:fully refundable|full refund(?: is available| on request)?|refunded in full)\b",
        1:r"\b(?:partial refunds?|partially refundable|partially refunded)\b",
        2:r"\b(?:non[- ]?refundable|not refundable|no refunds?|cannot be refunded)\b",
    },
    "arbitration": {2:r"\b(?:no right (?:of|to) appeal|cannot be appealed|no appeals? (?:are |is )?allowed)\b"},
    "disclosure": {
        2:(r"\b(?:(?:copies|records|data|information)(?: already (?:sold|shared))? (?:can(?:not|'t)|will never) be "
           r"(?:recalled|retrieved|erased|deleted|recovered)(?: or (?:deleted|erased|retrieved|recalled))?|"
           r"(?:sale|sharing|disclosure|transfer) (?:is irreversible|cannot be (?:undone|reversed)))\b"),
        0:r"\b(?:all (?:shared |sold )?copies (?:can|will) be (?:fully )?(?:deleted|recalled|erased) on request)\b",
    },
}
# Denials or exceptions require a reader. Never turn a substring of one into a score.
AMBIGUOUS = (r"\b(?:unless|except|however|but|only if|depending on|subject to|may be|might|"
             r"do(?:es)? not|don['’]t|never|will not|not all|not every|not always|not fully|not mandatory|"
             r"not required|not non[- ]?refundable|not refundable only|not irreversible|not binding|not only|not sell|not share|not disclose|not renew|not eligible|no full refund|not entitled|"
             r"if|provided that|excluding|without a|not a|not automatically|doesn['’]t|won['’]t|"
             r"no longer|not renewed|not charged|excepting|depending upon)\b")


def _sentences(text, left, right):
    start = 0
    for boundary in BREAK.finditer(text):
        if start >= left and boundary.start() <= right and boundary.start() > start:
            yield start, boundary.start(), text[start:boundary.start()]
        start = boundary.end()
    if start >= left and len(text) <= right and start < len(text):
        yield start, len(text), text[start:]


# Look for closely comparable statements in this section. A denial about email
# must never negate a disclosure about GPS history. Ask a reader to resolve scope.
DISCLOSURE = re.compile(
    r"\bwe\s+(?:(?:(?P<negative>never|do not|will not|don['’]t|won['’]t)|may|will|can)\s+)?"
    r"(?P<verb>sell|share|disclose)\s+(?:(?:your|any|our users['’])\s+)?"
    r"(?P<object>(?:(?:personal|account|customer|contact|user) )?(?:data|information|details)|"
    r"email addresses|email address|phone numbers?|(?:precise )?(?:location|gps) history)\b", re.I)


def conflicting_statement(category, text, span):
    if category not in ("sale", "sharing"):
        return None
    claims = []
    for start, end, body in _sentences(text, 0, len(text)):
        match = DISCLOSURE.match(body)
        if not match or re.search(r"\b(?:except|unless|if|however|but|only|subject to)\b", body, re.I):
            continue
        verb = match["verb"].lower()
        if (category == "sale") != (verb == "sell"):
            continue
        key = (verb, match["object"].lower())
        in_quote = start < span[1] and end > span[0]
        claims.append((key, bool(match["negative"]), in_quote, body))
    for key, negative, included, body in claims:
        if included:
            for other, denied, _, wording in claims:
                if key == other and negative != denied:
                    return wording
    return None


def _select(text, category, span, bounds):
    """Use one practice plus at most three contiguous matching qualifications."""
    sentences = list(_sentences(text, *bounds))
    start, end = span
    possible = []
    for i, (a, b, body) in enumerate(sentences):
        if category in ("sale", "sharing") and re.match(QUALIFIERS[category], body, re.I):
            continue
        if not re.search(ANCHOR[category], body, re.I):
            continue
        if category == "renewal" and re.match(r"(?:cancel|all renewal charges|renewal charges)", body, re.I):
            continue
        # Reject a sentence combining separate practices or billing items.
        if any(re.search(p, body, re.I) for k, p in ANCHOR.items() if k != category):
            continue
        block = [(a, b, body)]
        for x, y, follow in sentences[i+1:i+4]:
            if not re.match(r"(?:" + CONTROL + "|" + QUALIFIERS[category] + ")", follow, re.I):
                break
            if re.search(r"\b(?:separate|different|other|shipping|delivery|setup|registration|installation|unrelated|newsletter|cookies?|storage)\b", follow, re.I):
                break
            if any(re.search(p, follow, re.I) for k, p in ANCHOR.items() if k != category):
                break
            if category in ("sharing", "sale") and re.search(r"\b(?:sell|share|disclose|selling|sharing)\b", follow, re.I):
                break
            block.append((x, y, follow))
        if a < end and block[-1][1] > start:
            possible.append(block)
    if len(possible) != 1:
        return []
    return possible[0]


def _unknown():
    return {"points":None, "evidence":"", "status":"insufficient"}


# Only a complete, positive currency amount can bypass the general evidence length
# rule. Mixing amounts, free offers, ranges and incidental charges needs a reader.
CURRENCY = r"(?:(?<!\w)(?:PHP|USD|EUR|GBP)|[₱$€£])"
MONEY = re.compile(
    CURRENCY + r"[ \t\u00a0\u202f]*(?P<amount>(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?)"
    r"(?![\w%]|[.,][0-9])", re.I)
PRICE_QUALIFIER = re.compile(
    r"\b(?:up to|as low as|starting (?:at|from)|at least|between|from|discount(?:ed)?|"
    r"save|savings?|account credit|rebate|cashback|deposit|shipping|delivery|setup|activation|"
    r"installation|registration|penalt(?:y|ies)|cancellation fee|late fee|"
    r"no charge|free of charge|no cost|waived|one[- ]time)\b", re.I)


def _price(body, offset, span):
    match = MONEY.search(body)
    if (not match or len(re.findall(CURRENCY, body, re.I)) != 1
            or not re.search(r"[1-9]", match["amount"]) or PRICE_QUALIFIER.search(body)
            or re.search(r"[-−–—]\s*$", body[:match.start()])
            or re.match(r"\s*(?:[%+−–—-]|off\b|to\s+\d|or\s+\d|[.,]?\s*\d)", body[match.end():], re.I)):
        return _unknown()
    inside = span[0] <= offset + match.start() and offset + match.end() <= span[1]
    return {"points": 2, "evidence": match.group(), "status": "in_quote" if inside else "nearby"}


def _point(sentences, rules, span):
    matches = []
    for start, _, body in sentences:
        for value, pattern in rules.items():
            found = re.search(pattern, body, re.I)
            if found and len(found.group()) >= 5:
                inside = start + found.start() >= span[0] and start + found.end() <= span[1]
                matches.append({"points":value, "evidence":found.group(),
                                "status":"in_quote" if inside else "nearby"})
    return matches[0] if len({m["points"] for m in matches}) == 1 else _unknown()


def calibrate(category, text, span, bounds, verified):
    """Vet model points independently. No score or evidence comes from an ML topic."""
    if category not in ANCHOR:
        # On other topics keep the model's grounded assessments, but withhold R
        # for a control statement or a scope statement with no recovery wording.
        reversal = verified["R"]
        if reversal["points"] is not None and not re.search(
                r"\b(?:revers\w*|irrevers\w*|recover\w*|restor\w*|undo\w*|undone|refund\w*|"
                r"permanent\w*|delet\w*|eras\w*|recall\w*|appeal\w*|retriev\w*|revok\w*|revoc\w*)\b",
                reversal["evidence"], re.I):
            return {**verified, "R":_unknown()}
        return verified
    empty = {k:_unknown() for k in verified}
    block = _select(text, category, span, bounds)
    if re.search(r"\n\s*\n", text[span[0]:span[1]]):
        return empty
    if not block or re.search(AMBIGUOUS, " ".join(sent[2] for sent in block), re.I):
        return empty
    main = block[:1]
    if category == "arbitration":
        impact = {3:r"\b(?:waiv(?:e|es|ing) (?:your |the |their )?right to (?:sue|a jury trial)(?: in court)?|binding arbitration)\b"}
    elif category == "renewal":
        impact = None
    else:
        impact = {4:SENSITIVE}
        if not re.search(SENSITIVE, main[0][2], re.I):
            impact = {2:r"\b(?:email address(?:es)?|phone number|contact details)\b"}
    control_rules = {2:MANDATORY, 1:DEADLINE, 0:r"\b(?:can|may) opt[ -]out (?:before|prior to) (?:sharing|sale|disclosure|renewal)\b"}
    recovery = REVERSAL.get(category, REVERSAL["disclosure"])
    result = {
        "I":_price(main[0][2], main[0][0], span) if impact is None else _point(main, impact, span),
        "E":_point([main[0], *(row for row in block[1:] if re.match(CONTROL, row[2], re.I))],
                   {2:SCOPE, 1:r"\b(?:some|selected|certain) (?:members|users|accounts)\b",
                    0:r"\b(?:one[- ]time only|a single (?:transaction|instance))\b"}, span),
        "UC":_point(block, control_rules, span),
        "R":_point(block, recovery, span),
    }
    return result


def trial_without_charge(text):
    """Suppress automatic-renewal confusion only when the entire section rules it out."""
    return bool(re.fullmatch(
        r"(?:(?:your|the) (?:free )?trial (?:ends|expires) (?:automatically )?(?:after|in) "
        r"(?:\d+|one|two|three|seven|thirty) (?:days?|weeks?|months?)\. )?"
        r"(?:you will not be charged|we (?:will not|won't) charge you|no payment will be taken)"
        r"(?: unless you (?:choose to )?(?:buy|purchase|subscribe|upgrade)(?: (?:a |the )?(?:new |paid )?(?:pass|plan|subscription))?)?\.?",
        " ".join(text.split()), re.I))


FULL_REFUND = re.compile(
    r"(?:(?:all|your|the) )?(?:renewal |subscription )?(?:payments|fees|charges) "
    r"(?:are fully refundable|will be refunded in full)(?: on request)?\.?", re.I)
RECURRING = re.compile(
    r"\b(?:renew\w*|recurr\w*|rolls? over|auto[- ]?(?:pay|bill\w*|charg\w*)|"
    r"daily|weekly|monthly|yearly|annual\w*|each (?:month|year|week)|"
    r"every (?:month|year|week)|until (?:you )?cancel\w*|cancel\w*|"
    r"(?:trial|plan) (?:converts?|becomes?)|automat\w* (?:charg\w*|bill\w*))\b", re.I)


def repeated_billing_clause(item, matched):
    """A renewal price can be mislabeled as a second, unrelated sale of data."""
    quote = item["quote"]
    if not re.search(r"\brenew(?:s|ed|ing|als?)?\b", quote, re.I):
        return False
    if not re.search(r"\b(?:subscriptions?|memberships?|plans?)\b", quote, re.I):
        return False
    if re.search(r"\b(?:sell\w*|sold|sales?|data|information|identifiers?|histories|history|"
                 r"location|email|contacts?|profiles?|records?|advertisers?|brokers?)\b", quote, re.I):
        return False
    return any(other["category"] == "renewal"
               and other["quote_start"] <= item["quote_start"]
               and other["quote_end"] >= item["quote_end"] for other in matched)


def supported_findings(matched, text):
    """Reject duplicate spans, unsupported trial renewals and standalone refund promises."""
    seen, kept = set(), []
    trial = trial_without_charge(text) or (
        re.search(r"\btrial\b", text, re.I) and not RECURRING.search(text)
        and re.search(r"\b(?:no (?:money|payment|charge|fee)|without (?:charge|payment)|"
                      r"(?:not|never) (?:be )?(?:billed|charged))\b", text, re.I))
    for item in matched:
        cat = item["category"]
        ident = (cat, item["quote_start"], item["quote_end"])
        if ident in seen or (cat == "renewal" and trial):
            continue
        if cat == "sale" and repeated_billing_clause(item, matched):
            continue
        if cat == "fees" and trial_without_charge(text):
            continue
        if cat == "refund" and FULL_REFUND.fullmatch(" ".join(item["quote"].split())):
            # Only drop a complete, unconditional sentence. A partial quote
            # could conceal a deadline, exclusion, or exception.
            after = text[item["quote_end"]:].lstrip()
            prior = text[:item["quote_start"]].rstrip()
            if (not prior or prior[-1] in ".!?") and (
                    not after or item["quote"].endswith(".") or after.startswith(".")):
                if not re.search(AMBIGUOUS, after[:160], re.I):
                    continue
        seen.add(ident)
        kept.append(item)
    return kept
