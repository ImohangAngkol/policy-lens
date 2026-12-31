"""Optional local text classifiers. This module needs only the standard library."""
from collections import Counter
from functools import lru_cache
import gzip
import html
import json
import logging
from math import exp, log, sqrt
import os
from pathlib import Path
import re
import unicodedata

PATH = Path(__file__).with_name("models") / "topics.json.gz"
VERSION = "policy-topics-1"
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


def predict(x, model):
    """Route a passage to its likely annotation task. K-means prioritizes already qualified topics."""
    if len(x) < 3:
        return None, None, {}, [], []
    task = "privacy" if dot(x, model["router"]["w"]) + model["router"]["b"] >= 0 else "terms"
    centers = model["clusters"]
    cid = min(range(len(centers)), key=lambda i: centers[i]["norm2"] - 2 * dot(x, centers[i]["w"]))
    enriched = centers[cid]["enriched"]
    scores = {}
    ranked = []
    for name, item in model["heads"].items():
        if item["task"] != task or name not in CUES:
            continue
        z = dot(x, item["w"]) + item["b"]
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


def guidance(text):
    off = {"enabled": False, "topics": [], "aligned": [], "cluster": None}
    if os.getenv("POLICY_LENS_ML") == "0":
        return off
    try:
        loaded = load_model()
        if loaded is None:
            return off
        model, vocabulary = loaded
        x = features(text, vocabulary, model["idf"])
        _, cid, _, chosen, aligned = predict(x, model)
        return {"enabled": True, "version": VERSION, "cluster": cid,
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
