"""Optional local text classifiers. This module needs only the standard library."""
from collections import Counter
from functools import lru_cache
import gzip
import html
from hashlib import sha256
from time import monotonic

from backend import embeddings
import json
import logging
from math import exp, log, sqrt
import os
from pathlib import Path
import re
import unicodedata

PATH = Path(__file__).with_name("models") / "topics.json.gz"
VERSION = "policy-topics-1"
UPGRADE = PATH.with_name("topics-v2.json.gz")
REVISION = "policy-topics-2"
_retry_at = 0.0
TOKEN = re.compile(r"(?u)\b\w\w+\b")
# Only these phrases may enter the system prompt. No learned words or user input.
CUES = {
    "Limitation of liability": "liability limits",
    "Unilateral termination": "termination conditions",
    "Unilateral change": "changes to terms",
    "Content removal": "content removal",
    "Contract by using": "consent through use",
    "Choice of law": "choice of law",
    "Jurisdiction": "dispute venue",
    "Arbitration": "arbitration and opt-outs",
    "Data Retention": "retention periods",
    "Data Security": "data safeguards",
    "Do Not Track": "tracking preferences",
    "First Party Collection/Use": "data collection and use",
    "International and Specific Audiences": "audience or region limits",
    "Policy Change": "privacy notice changes",
    "Third Party Sharing/Collection": "third-party data practices",
    "User Access, Edit and Deletion": "access and deletion",
    "User Choice/Control": "user choices and opt-outs",
}
TAG = re.compile(r"</?(?:blockquote|body|html|br|p|li|div|ul|ol|b|i|u|a|strong|em|span|h[1-6]|table|tr|td|font)\b[^>]*>", re.I)


def normalize(text):
    """Canonical copy for features only. Never use this copy as quote evidence."""
    text = unicodedata.normalize("NFKC", html.unescape(TAG.sub(" ", text)))
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", text)
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", text)
    text = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.\w+\b", " emailtoken ", text)
    text = re.sub(r"(?i)\b(?:https?://|www\.)[^\s<>]+", " urltoken ", text)
    text = re.sub(r"(?<!\w)\+?\d[\d .()-]{8,}\d(?!\w)",
                  lambda m: " phonetoken " if len(re.findall(r"\d", m[0])) >= 10 else m[0], text)
    return " ".join(text.split())


def features(text, vocabulary, idf):
    words = TOKEN.findall(normalize(text).lower())
    counts = Counter(vocabulary[t] for t in words if t in vocabulary)
    counts.update(vocabulary[t] for t in map(" ".join, zip(words, words[1:])) if t in vocabulary)
    weights = {i: (1 + log(n)) * idf[i] for i, n in counts.items()}
    norm = sqrt(sum(v * v for v in weights.values()))
    return {i: v / norm for i, v in weights.items()}


def dot(x, weights):
    return sum(v * weights[i] for i, v in x.items())


def decision(x, vector, item):
    value = item["b"]
    if item["w"]:
        value += dot(x, item["w"])
    if item.get("dense"):
        if vector is None or len(vector) != len(item["dense"]):
            raise ValueError("Missing semantic features")
        value += sum(v*w for v, w in zip(vector, item["dense"]))
    return value


def predict(x, model, vector=None):
    """Route a passage to its likely annotation task. K-means prioritizes already qualified topics."""
    if len(x) < 3:
        return None, None, {}, [], []
    task = "privacy" if decision(x, vector, model["router"]) >= 0 else "terms"
    centers = model["clusters"]
    cid = min(range(len(centers)), key=lambda i: centers[i]["norm2"] - 2 * dot(x, centers[i]["w"]))
    enriched = centers[cid]["enriched"]
    scores = {}
    ranked = []
    for name, item in model["heads"].items():
        if item["task"] != task or name not in CUES:
            continue
        z = decision(x, vector, item)
        scores[name] = 1 / (1 + exp(-max(-60, z)))
        if item["cut"] is not None and scores[name] >= item["cut"]:
            ranked.append(name)
    ranked.sort(key=lambda n: (n in enriched, scores[n] - model["heads"][n]["cut"], n), reverse=True)
    chosen = ranked[:2]
    return task, cid, scores, chosen, [n for n in chosen if n in enriched]


@lru_cache(maxsize=1)
def load_model():
    if not PATH.is_file():
        return None
    with gzip.open(PATH, "rt", encoding="utf-8") as f:
        model = json.load(f)
    vocabulary = {word: index for index, word in enumerate(model["features"])}
    if (model["version"] != VERSION or not model["clusters"] or not model["heads"]
            or len(vocabulary) != len(model["idf"])
            or any(len(m["w"]) != len(vocabulary) for m in
                   [model["router"], *model["clusters"], *model["heads"].values()])):
        raise ValueError("Topic model format mismatch")
    return model, vocabulary


@lru_cache(maxsize=1)
def load_upgrade():
    if not UPGRADE.is_file():
        return None
    with gzip.open(UPGRADE, "rt", encoding="utf-8") as f:
        bundle = json.load(f)
    if (bundle["version"] != REVISION or bundle["encoder"] != embeddings.TAG
            or bundle["base_sha256"] != sha256(PATH.read_bytes()).hexdigest()):
        return None
    return bundle


def local_vector(text, expected):
    global _retry_at
    if monotonic() < _retry_at:
        return None
    try:
        if embeddings.digest() != expected:
            raise ValueError("Encoder mismatch")
        return embeddings.encode([normalize(text)])[0]
    except Exception as exc:
        # Avoid a repeated delay on every section if the encoder is missing or busy.
        _retry_at = monotonic() + 60
        logging.getLogger("uvicorn.error").warning("Using lexical topics (%s)", type(exc).__name__)
        return None


def choose_model(text, x, base, bundle, preference):
    """Fall back to a validated lexical profile when local MiniLM is unavailable."""
    name = preference if preference in ("classic", "lexical", "hybrid", "semantic") else bundle["default"]
    if name == "classic":
        return base, None, name, False
    vector = None
    if name in ("hybrid", "semantic") and len(x) >= 3:
        vector = local_vector(text, bundle["digest"])
        if vector is None:
            fallback = bundle["fallback"]
            chosen = base if fallback == "classic" else {**base, **bundle["profiles"][fallback]}
            return chosen, None, fallback, True
    return {**base, **bundle["profiles"][name]}, vector, name, False


def agreement(chosen, aligned, original):
    common = [name for name in chosen if name in original]
    return common, [name for name in aligned if name in common]


def guidance(text, policy="auto"):
    off = {"enabled": False, "topics": [], "aligned": [], "cluster": None}
    if os.getenv("POLICY_LENS_ML") == "0":
        return off
    try:
        loaded = load_model()
        if loaded is None:
            return off
        model, vocabulary = loaded
        x = features(text, vocabulary, model["idf"])
        name, fallback = "classic", False
        preference = os.getenv("POLICY_LENS_TOPICS", "auto").lower() if policy == "auto" else policy
        try:
            upgrade = load_upgrade() if preference != "classic" and "version" in model else None
            active, vector = model, None
            if upgrade:
                active, vector, name, fallback = choose_model(
                    text, x, model, upgrade, "hybrid" if preference == "selective" else preference)
                if preference == "selective" and fallback:
                    active, vector, name = model, None, "classic"
            elif preference not in ("auto", "classic"):
                fallback = True
            _, cid, _, chosen, aligned = predict(x, active, vector)
            if preference == "selective" and name == "hybrid":
                chosen, aligned = agreement(chosen, aligned, predict(x, model)[3])
                name = "selective"
        except Exception as exc:
            logging.getLogger("uvicorn.error").warning("Using classic topics (%s)", type(exc).__name__)
            name, fallback = "classic", True
            _, cid, _, chosen, aligned = predict(x, model)
        return {"enabled": True, "version": VERSION if name == "classic" else REVISION,
                "profile":name, "fallback":fallback, "cluster": cid,
                "topics": [CUES[n] for n in chosen], "aligned": [CUES[n] for n in aligned]}
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("Skipping topic hints (%s)", type(exc).__name__)
        return off


def with_hints(prompt, info):
    names = [name for name in info["topics"] if name in CUES.values()][:2]
    if not names:
        return prompt
    return (prompt + "\nOptional topics to check: " + ", ".join(names)
            + ". Topics alone provide no evidence or points. Check for denials and exceptions."
            " Review the entire text and omit unsupported concerns.")
