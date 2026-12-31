"""Fit two topic tasks with a genre router, and unsupervised document clusters."""
import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil

for key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "BLIS_NUM_THREADS"):
    os.environ[key] = "1"

import numpy as np
import sklearn
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer, ENGLISH_STOP_WORDS
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import silhouette_score
from threadpoolctl import threadpool_limits

from clean import prepare, lines, TASKS, SPLITS
from backend import topics

SEED = 185


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def counts(actual, predicted):
    return Counter(tp=int(sum(actual & predicted)), fp=int(sum(~actual & predicted)),
                   fn=int(sum(actual & ~predicted)))


def stats(c):
    tp, fp, fn = (c[k] for k in ("tp", "fp", "fn"))
    return dict(tp=tp, fp=fp, fn=fn, precision=tp / max(1, tp + fp), recall=tp / max(1, tp + fn),
                f1=2 * tp / max(1, 2 * tp + fp + fn))


def fit(x, y):
    clf = LogisticRegression(solver="lbfgs", class_weight="balanced", random_state=SEED,
                             alpha=0.25, max_iter=500).fit(x, y)
    return clf, {"w":clf.coef_[0].round(9).tolist(), "b":float(clf.intercept_[0])}


def select_threshold(y, scores):
    # Use validation only. Prefer precision over recall in the F0.5 objective.
    choices = []
    for i in range(20, 100):
        cut = i / 100
        s = stats(counts(y, scores >= cut))
        if s["tp"] >= 5 and s["precision"] >= .70:
            f05 = 5 * s["tp"] / (5 * s["tp"] + s["fn"] + 4 * s["fp"])
            choices.append((f05, cut))
    return max(choices)[1] if choices else None


def masks(rows):
    return {t:np.array([r["task"] == t for r in rows]) for t in TASKS}


def truth(rows, label):
    return np.array([label in r["labels"] for r in rows])


def cluster(tx, vx, rows, names, out):
    # This stage receives no task or topic targets during fitting and k selection.
    x = tx[tx.getnnz(axis=1) > 0]
    v = vx[vx.getnnz(axis=1) > 0]
    sample = v[np.random.default_rng(SEED).choice(v.shape[0], min(v.shape[0], 1500), replace=False)]
    trials = {}
    best = None
    for k in (8, 14, 20):
        est = KMeans(n_clusters=k, n_init=4, max_iter=100, random_state=SEED).fit(x)
        score = float(silhouette_score(sample, est.predict(sample), metric="cosine"))
        print("k =", k, "validation cosine silhouette", round(score, 4), flush=True)
        trials[k] = score
        if best is None or score > max(trials[j] for j in trials if j != k):
            best = est
    ids = best.predict(tx)
    valid = tx.getnnz(axis=1) > 0
    # Interpret clusters only after k is fixed. Compute within-genre training frequencies.
    task = masks(rows)
    data = []
    report = []
    for i, center in enumerate(best.cluster_centers_):
        here = (ids == i) & valid
        enriched = []
        for t, subset in task.items():
            local = here & subset
            n = int(local.sum())
            if n < 8:
                continue
            for label in topics.CUES:
                positives = truth(rows, label)
                support = int((local & positives).sum())
                if support >= 4 and support / n >= max(.10, 1.5 * positives[subset].mean()):
                    enriched.append(label)
        keywords = [names[j] for j in np.argsort(-center) if center[j] > 0 and
                    names[j] not in ENGLISH_STOP_WORDS and names[j].isalpha() and
                    not names[j].endswith("token")][:8]
        data.append(dict(w=center.round(9).tolist(), norm2=float(center @ center), enriched=enriched))
        report.append(dict(cluster=i, train_rows=int(here.sum()), keywords=", ".join(keywords),
                           associated_labels=" | ".join(enriched)))
    write_csv(out / "clusters.csv", report)
    return best, data, trials


def evaluate(model, vec, x, rows, out):
    # Score exactly the exported Python runtime, including abstentions and wrong routes.
    records = []
    for i, r in enumerate(rows):
        features = topics.features(r["text"], vec.vocabulary_, model["idf"])
        if i < 100:
            sx = x.getrow(i) if hasattr(x, "getrow") else x[i:i+1]
            expected = dict(zip(sx.indices, sx.data))
            assert features.keys() == expected.keys()
            assert all(abs(expected[j] - v) < 1e-8 for j, v in features.items())
        task, cid, scores, chosen, aligned = topics.predict(features, model)
        raw = [name for name, score in scores.items() if score >= .50]
        gated = [name for name, score in scores.items() if model["heads"][name]["cut"] is not None
                 and score >= model["heads"][name]["cut"]]
        gated.sort(key=lambda n: (scores[n] - model["heads"][n]["cut"], n), reverse=True)
        records.append({"id":r["id"], "task":r["task"], "route":task, "actual":r["labels"],
                        "cluster":cid, "baseline":raw, "without_cluster":gated[:2],
                        "hints":chosen, "aligned":aligned})
    with (out / "test_predictions.jsonl").open("w", encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    result = {"test_rows":len(rows),
              "correct_routes":sum(r["task"] == r["route"] for r in records),
              "no_route":sum(r["route"] is None for r in records),
              "hinted_rows":sum(bool(r["hints"]) for r in records),
              "cluster_aligned_rows":sum(bool(r["aligned"]) for r in records),
              "cluster_reordered_rows":sum(r["hints"] != r["without_cluster"] for r in records)}
    table = []
    for field in ("baseline", "without_cluster", "hints"):
        totals = {}
        for label, head in model["heads"].items():
            actual = truth(rows, label)
            pred = np.array([label in r[field] for r in records])
            totals[label] = counts(actual, pred)
            if field == "hints":
                table.append({"topic":label, "task":head["task"], "threshold":head["cut"],
                              "support":int(actual.sum()), **stats(totals[label])})
        result[field] = {"micro":stats(sum(totals.values(), Counter())),
                         "macro_f1":sum(stats(c)["f1"] for c in totals.values()) / len(totals)}
        for t in TASKS:
            result[field][t] = stats(sum((v for k,v in totals.items() if model["heads"][k]["task"] == t),
                                         Counter()))
    write_csv(out / "test_topics.csv", table)
    return result


def train(out, audit, install):
    train, val, test = [list(lines(out / "clean" / f"{s}.jsonl")) for s in SPLITS]
    assert [len(train), len(val), len(test)] == [sum(audit["splits"][s].values()) for s in SPLITS]
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=3, max_features=12000,
                          token_pattern=topics.TOKEN.pattern)
    tx = vec.fit_transform([r["text"] for r in train])
    vx = vec.transform([r["text"] for r in val])
    vocab = vec.get_feature_names_out().tolist()
    km, centers, curve = cluster(tx, vx, train, vocab, out)
    tr = masks(train)
    router, params = fit(tx, tr["privacy"])
    privacy_route = router.predict(vx)
    heads, thresholds = {}, []
    for task in TASKS:
        subset = tr[task]
        labels = sorted({lab for r in train if r["task"] == task for lab in r["labels"]} & topics.CUES.keys())
        for name in labels:
            clf, weights = fit(tx[subset], truth(train, name)[subset])
            valid = (privacy_route == (task == "privacy")) & (vx.getnnz(axis=1) >= 3)
            scores = np.where(valid, clf.predict_proba(vx)[:, 1], 0.)
            y = truth(val, name)
            cut = select_threshold(y, scores)
            heads[name] = weights | {"task":task, "cut":cut}
            thresholds.append({"topic":name, "train_support":int(truth(train, name).sum()),
                               "validation_support":int(y.sum()), "threshold":cut,
                               **stats(counts(y, scores >= (cut or 2)))})
    assert set(heads) == set(topics.CUES)
    write_csv(out / "validation_topics.csv", thresholds)
    model = {"version":topics.VERSION, "features":vocab, "idf":vec.idf_.tolist(),
             "router":params, "heads":heads, "clusters":centers}
    dest = out / "topics.json.gz"
    encoded = json.dumps(model, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    dest.write_bytes(gzip.compress(encoded, compresslevel=6, mtime=0))
    frozen = json.loads(gzip.decompress(dest.read_bytes()))
    # No test inputs were used to fit text features, select k, or set thresholds.
    test_x = vec.transform([r["text"] for r in test])
    nonzero = test_x[test_x.getnnz(axis=1) > 0]
    result = evaluate(frozen, vec, test_x, test, out)
    result.update({"model":topics.VERSION, "sklearn":sklearn.__version__, "seed":SEED,
                   "sha256":sha256(dest.read_bytes()).hexdigest(), "features":len(vocab),
                   "enabled":[k for k, v in heads.items() if v["cut"] is not None],
                   "inactive":[k for k, v in heads.items() if v["cut"] is None],
                   "silhouette_validation":curve, "k":km.n_clusters,
                   "silhouette_test":float(silhouette_score(nonzero, km.predict(nonzero), metric="cosine"))})
    (out / "metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if install:
        topics.PATH.parent.mkdir(exist_ok=True)
        shutil.copyfile(dest, topics.PATH)
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--corpus", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--install", action="store_true", help="install local weights into backend/models")
    args = cli.parse_args()
    audit = prepare(args.corpus, args.out)
    print("Cleaned", audit["kept"], "labelled rows", flush=True)
    with threadpool_limits(limits=1):
        print(json.dumps(train(args.out, audit, args.install), indent=2))
