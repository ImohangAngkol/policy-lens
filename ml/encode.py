"""Build a resumable offline research cache. Never call this for live scans."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

import numpy as np

from clean import lines, SPLITS
from backend import embeddings, topics


def identity(path, digest):
    return sha256(path.read_bytes() + digest.encode() +
                  Path(embeddings.__file__).read_bytes() +
                  topics.normalize.__code__.co_code).hexdigest()


def cache(clean, out):
    out.mkdir(exist_ok=True, parents=True)
    digest = embeddings.digest()
    print(embeddings.TAG, digest, flush=True)
    for split in SPLITS:
        file = clean / (split + ".jsonl")
        data = list(lines(file))
        key = identity(file, digest)
        base = out / (split + "-" + key)
        target = base.with_suffix(".npy")
        if target.exists():
            print(split, "already encoded")
            continue
        partial = base.with_suffix(".partial")
        meta = base.with_suffix(".json")
        start = json.loads(meta.read_text())["completed"] if partial.exists() and meta.exists() else 0
        values = np.lib.format.open_memmap(partial, mode="r+" if start else "w+",
                                           dtype=np.float32, shape=(len(data), embeddings.WIDTH))
        t = perf_counter()
        for i in range(start, len(data), 32):
            batch = [topics.normalize(r["text"]) for r in data[i:i+32]]
            try:
                vectors = embeddings.encode(batch, timeout=120)
            except (ValueError, OSError):
                vectors = [embeddings.encode([s], timeout=60)[0] for s in batch]
            end = i + len(vectors)
            values[i:end] = vectors
            if (i-start) % 512 == 0 or end == len(data):
                values.flush()
                meta.write_text(json.dumps(dict(digest=digest, identity=key, completed=end)))
                print(split, end, "/", len(data), round(perf_counter() - t, 1), "seconds", flush=True)
        del values
        if digest != embeddings.digest():
            raise ValueError("Encoder changed during the run")
        partial.replace(target)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--clean", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    cache(args.clean, args.out)
