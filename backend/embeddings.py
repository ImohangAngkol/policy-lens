"""Use the local Ollama MiniLM encoder. Never follow redirects or use system proxies."""
import http.client
import json
import math

TAG = "all-minilm:22m"
WIDTH = 384
WINDOW = 1100


def _call(path, body=None, timeout=5):
    conn = http.client.HTTPConnection("127.0.0.1", 11434, timeout=timeout)
    try:
        conn.request("GET" if body is None else "POST", "/api/" + path,
                     None if body is None else json.dumps(body).encode(),
                     {"Content-Type":"application/json"})
        result = conn.getresponse()
        if result.status != 200:
            raise ValueError(f"Local embedding service returned {result.status}")
        return json.loads(result.read(4_000_000))
    finally:
        conn.close()


def digest():
    for item in _call("tags", timeout=2)["models"]:
        if item.get("model") == TAG and item.get("digest"):
            return item["digest"]
    raise ValueError("MiniLM is not installed")


def pieces(text):
    while len(text) > WINDOW:
        cut = text.rfind(" ", WINDOW // 2, WINDOW + 1)
        if cut == -1:
            cut = WINDOW
        yield text[:cut]
        text = text[cut:].lstrip()
    if text:
        yield text


def unit(vector):
    if len(vector) != WIDTH or not all(math.isfinite(x) for x in vector):
        raise ValueError("Unexpected MiniLM vector")
    norm = math.sqrt(sum(v*v for v in vector))
    if not math.isfinite(norm) or norm <= 1e-9:
        raise ValueError("Empty or invalid MiniLM vector")
    return [v/norm for v in vector]


def encode(texts, timeout=6):
    segments = [list(pieces(text)) for text in texts]
    if not all(segments):
        raise ValueError("Empty encoder input")
    flat = [s for group in segments for s in group]
    response = _call("embed", {"model":TAG, "input":flat, "truncate":False,
                               "keep_alive":"10m"}, timeout)
    vectors = response["embeddings"]
    if len(vectors) != len(flat):
        raise ValueError("Unexpected number of embeddings")
    outputs = []
    cursor = 0
    for group in segments:
        pool = [unit(row) for row in vectors[cursor:cursor+len(group)]]
        cursor += len(group)
        outputs.append(pool[0] if len(pool) == 1 else unit([sum(col) for col in zip(*pool)]))
    return outputs
