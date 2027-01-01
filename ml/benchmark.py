"""Fit on training data, select the two-hint policy on validation, then report all test results."""
import argparse
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
from time import perf_counter

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
from scipy import sparse
from threadpoolctl import threadpool_limits

from clean import lines, SPLITS, TASKS
from train import fit, masks, truth, counts, stats, write_csv
from encode import identity
from backend import topics, embeddings

NAMES = sorted(topics.CUES)
FLOOR = .84
KINDS = ("classic", "lexical", "semantic", "hybrid")


def matrix(clean, out, split, base, vocab, digest):
    path = clean / f"{split}.jsonl"
    data = list(lines(path))
    code = identity(path, digest)
    dense = np.load(out / f"{split}-{code}.npy", allow_pickle=False)
    if dense.shape != (len(data), embeddings.WIDTH) or not np.allclose(np.linalg.norm(dense, axis=1), 1, atol=1e-5):
        raise ValueError("Missing or mismatched encoder output")
    words = [topics.features(row["text"], vocab, base["idf"]) for row in data]
    values, indices, ptr = [], [], [0]
    for row in words:
        values.extend(row.values())
        indices.extend(row)
        ptr.append(len(indices))
    x = sparse.csr_matrix((values, indices, ptr), shape=(len(data), len(vocab)))
    y = np.column_stack([truth(data, name) for name in NAMES])
    return data, words, x, dense.astype("float64"), y


def fit_profile(train, reference, kind, scale):
    rows, _, lexical, dense, labels = train
    if kind == "lexical":
        # Identical head parameters to the old baseline. Only threshold policy changes.
        return {"router":reference["router"], "heads":{k:dict(v) for k,v in reference["heads"].items()}}
    nwords = lexical.shape[1] if kind == "hybrid" else 0
    x = sparse.hstack([lexical, scale*dense], format="csr") if nwords else dense
    tasks = masks(rows)

    def head(x, y):
        _, raw = fit(x, y)
        return {"b":raw["b"], "w":raw["w"][:nwords],
                "dense":[value*scale for value in raw["w"][nwords:]]}

    profile = {"router":head(x, tasks["privacy"]), "heads":{}}
    for j, name in enumerate(NAMES):
        task = reference["heads"][name]["task"]
        ix = tasks[task]
        profile["heads"][name] = {**head(x[ix], labels[ix,j]), "task":task, "cut":None}
    return profile


def infer(split, model, kind):
    _, words, _, dense, labels = split
    scores = np.zeros(labels.shape)
    aligned = np.zeros_like(labels)
    pred = np.zeros_like(labels)
    for i, x in enumerate(words):
        vec = dense[i].tolist() if kind in ("semantic", "hybrid") else None
        _, cid, raw, chosen, _ = topics.predict(x, model, vec)
        enriched = model["clusters"][cid]["enriched"] if cid is not None else ()
        for j, name in enumerate(NAMES):
            scores[i,j] = raw.get(name, 0)
            aligned[i,j] = name in enriched
            pred[i,j] = name in chosen
    return scores, aligned, pred


def measure(y, pred):
    micro = stats(counts(y.ravel(), pred.ravel()))
    macro = np.mean([stats(counts(t, p))["f1"] for t,p in zip(y.T, pred.T)])
    return {**micro, "macro_f1":float(macro), "passages":len(y), "hinted":int(pred.any(axis=1).sum())}


def rank(scores, enriched, cuts):
    # Match topics.predict including the descending topic name tie-break.
    valid = scores >= cuts
    order = np.argsort(np.where(valid, scores - cuts + enriched*2, -10), axis=1, kind="stable")
    result = np.zeros_like(valid)
    np.put_along_axis(result, order[:, -2:], True, axis=1)
    return result & valid


def tune(validation, base, profile, kind):
    y = validation[-1]
    scores, aligned, _ = infer(validation, {**base, **profile}, kind)
    grid = np.arange(15, 100)/100
    # Explore F-beta and validation precision floors. Thin topics need evidence
    # from at least three correct suggestions, regardless of class prevalence.
    table = []
    for target, prob in zip(y.T, scores.T):
        mask = prob[:,None] >= grid
        tp = (mask & target[:,None]).sum(axis=0)
        fp = mask.sum(axis=0) - tp
        table.append((tp, fp, target.sum()-tp, tp/np.maximum(1,tp+fp)))
    choices = []
    for beta in (.5, .7, .9, 1., 1.25, 1.5, 2.):
        for minimum in (.55, .65, .75, .80, .85):
            thresholds = []
            for tp,fp,fn,prec in table:
                eligible = (tp>=3) & (prec>=minimum)
                f = (1+beta**2)*tp/np.maximum(1, (1+beta**2)*tp+fp+beta**2*fn)
                best = np.flatnonzero(eligible & (f == f[eligible].max())) if eligible.any() else []
                thresholds.append(float(grid[best[-1]]) if len(best) else 2.)
            pred = rank(scores, aligned, np.asarray(thresholds))
            summary = measure(y, pred)
            choices.append((summary, thresholds, beta, minimum))
    summary, thresholds, beta, minimum = max(choices, key=lambda v:selection(v[0]))
    for name, cut in zip(NAMES, thresholds):
        profile["heads"][name]["cut"] = None if cut > 1 else cut
    return {**summary, "beta":beta, "min_label_precision":minimum}


def selection(m):
    return (m["precision"] >= FLOOR, m["f1"], m["macro_f1"], m["precision"])


def select_default(metrics):
    fallback = max(("classic","lexical"), key=lambda k:selection(metrics[k]))
    # Use the simpler model unless validation gain merits another Ollama request.
    best = max(KINDS, key=lambda k:selection(metrics[k]))
    if metrics[best]["f1"] < metrics[fallback]["f1"] + .005:
        best = fallback
    return best, fallback


def run(clean, out, install):
    base, vocab = topics.load_model()
    digest = embeddings.digest()
    train = matrix(clean, out, "train", base, vocab, digest)
    val = matrix(clean, out, "validation", base, vocab, digest)
    val_stats = {"classic":measure(val[-1], infer(val, base, "classic")[-1])}
    profiles, attempts = {}, []
    for kind, scale in [("lexical",1.), ("semantic",1.), ("hybrid",.5), ("hybrid",1.), ("hybrid",2.)]:
        started = perf_counter()
        candidate = fit_profile(train, base, kind, scale)
        rec = tune(val, base, candidate, kind) | {"scale":scale}
        print(kind, "validation", rec, "seconds", round(perf_counter()-started,1), flush=True)
        attempts.append({"profile":kind, **rec})
        if kind not in profiles or selection(rec)>selection(val_stats[kind]):
            val_stats[kind], profiles[kind] = rec, candidate
    choice, fallback = select_default(val_stats)
    print("Validation choice", choice, "fallback", fallback, flush=True)
    bundle = {"version":topics.REVISION, "encoder":embeddings.TAG, "digest":digest,
              "base_sha256":sha256(topics.PATH.read_bytes()).hexdigest(),
              "default":choice, "fallback":fallback, "profiles":profiles}
    output = out / "topics-v2.json.gz"
    output.write_bytes(gzip.compress(json.dumps(bundle, allow_nan=False, separators=(",", ":")).encode(), mtime=0))
    # Make all selections and serialize the artifact before opening test labels.
    saved = json.loads(gzip.decompress(output.read_bytes()))
    test = matrix(clean, out, "test", base, vocab, digest)
    test_stats, results, by_topic = {}, {}, []
    for kind in KINDS:
        model = {**base, **saved["profiles"].get(kind, {})}
        raw_val = measure(val[-1], infer(val, model, kind)[-1])
        assert all(raw_val[key]==val_stats[kind][key] for key in raw_val)
        result = infer(test, model, kind)[-1]
        results[kind] = result
        test_stats[kind] = measure(test[-1], result)
        for j, label in enumerate(NAMES):
            by_topic.append({"profile":kind, "topic":label, "threshold":model["heads"][label]["cut"],
                             "support":int(test[-1][:,j].sum()), **stats(counts(test[-1][:,j],result[:,j]))})
    summary = {"default":choice, "fallback":fallback, "validation_precision_floor":FLOOR,
               "validation":val_stats, "test":test_stats, "candidates":attempts, "digest":digest,
               "weights_sha256":sha256(output.read_bytes()).hexdigest(), "base_sha256":bundle["base_sha256"],
               "inputs":{s:sha256((clean/f"{s}.jsonl").read_bytes()).hexdigest() for s in SPLITS}}
    (out / "metrics.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    write_csv(out / "test_topics.csv", by_topic)
    write_csv(out / "comparison.csv", [{"profile":k, **test_stats[k]} for k in KINDS])
    audit = []
    for i,r in enumerate(test[0]):
        predictions = {k:" | ".join(n for n,v in zip(NAMES,results[k][i]) if v) for k in KINDS}
        audit.append({"id":r["id"], "source":r["task"], "labels":" | ".join(r["labels"]), **predictions})
    write_csv(out / "predictions.csv", audit)
    print(json.dumps(test_stats, indent=2))
    if install:
        shutil.copyfile(output, topics.UPGRADE)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--clean", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--install", action="store_true")
    args = cli.parse_args()
    with threadpool_limits(limits=1):
        run(args.clean, args.out, args.install)
