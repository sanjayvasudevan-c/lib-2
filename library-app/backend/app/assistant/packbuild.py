"""The `assistant` pack: the intent classifier's trained weights (plus the intent list and a hash of the seed utterances), published
like any other pack. The app asks the API and does not run the model itself.
Rows are base64 of little-endian uint16 bucket ids and int8 weights (16 per bucket).
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct

from app.packs import content as C

from .classifier import BUCKETS
from .corpus import build_corpus
from .intents import INTENTS, SEED_PATH
from .lexicon import Lexicon
from .model import train_baseline

MODEL_NAME = "local-1"
SOURCE_PACKS = ("catalog", "content", "chapters", "topics", "hub", "reels", "roadmaps")
MAX_WEEKLY = 8


def seed_hash() -> str:
    return hashlib.sha256(SEED_PATH.read_bytes()).hexdigest()[:16]


def source_packs(store) -> dict[str, dict]:
    """The packs the assistant reads, built in memory from the same documents the publisher uses."""
    from app.packs.rebuild import build_named_pack

    packs = {n: build_named_pack(n, store) for n in SOURCE_PACKS}
    weeks = sorted(str(w.get("id") or w.get("week") or "") for w in store.list("weeklyIssues") if w.get("status") == "published")
    for wk in [w for w in weeks if w][-MAX_WEEKLY:]:
        packs[f"weekly-{wk}"] = build_named_pack(f"weekly-{wk}", store)
    return packs


def quantize(clf) -> dict:
    """Sparse int8 form of a trained SoftmaxLR: per-class scale, buckets with any non-zero weight in ascending order."""
    k = len(clf.classes)
    ids = sorted(h for h, row in clf.w.items() if any(abs(x) > 0 for x in row))
    scales = []
    for c in range(k):
        m = max((abs(clf.w[h][c]) for h in ids), default=0.0)
        scales.append(m / 127.0 if m > 0 else 1.0)
    q = bytearray()
    for h in ids:
        for c in range(k):
            v = int(round(clf.w[h][c] / scales[c]))
            q += struct.pack("b", max(-127, min(127, v)))
    return {"ids": base64.b64encode(struct.pack(f"<{len(ids)}H", *ids)).decode("ascii"),
            "q": base64.b64encode(bytes(q)).decode("ascii"),
            "scales": [float(f"{s:.9g}") for s in scales], "bias": [round(b, 6) for b in clf.b], "n": len(ids)}


def dequantize(row: dict) -> dict[int, list[float]]:
    """Inverse of quantize (what the device computes): bucket id -> 16 float weights."""
    n, k = row["n"], len(row["intents"])
    ids = struct.unpack(f"<{n}H", base64.b64decode(row["ids"]))
    q = base64.b64decode(row["q"])
    return {h: [struct.unpack_from("b", q, i * k + c)[0] * row["scales"][c] for c in range(k)] for i, h in enumerate(ids)}


def build_assistant_pack(packs: dict[str, dict]) -> dict:
    corpus = build_corpus(packs)
    lex = Lexicon(corpus)
    clf, stats = train_baseline(corpus, lex)
    row = {"model": MODEL_NAME, "intents": list(INTENTS), "buckets": BUCKETS, "seedHash": seed_hash(),
           "weightsHash": stats["weightsHash"], "trainRows": stats["rows"], "trainAcc": stats["trainAcc"], **quantize(clf)}
    return C.build_pack("assistant", [row])


def predict_quantized(row: dict, features: dict[int, float]) -> list[tuple[str, float]]:
    """Python reference for the device's inference (dequantized weights): ranked (intent, probability)."""
    import math

    w = dequantize(row)
    z = list(row["bias"])
    for h, v in features.items():
        r = w.get(h)
        if r:
            for c in range(len(z)):
                z[c] += r[c] * v
    m = max(z)
    e = [math.exp(x - m) for x in z]
    s = sum(e)
    return sorted(zip(row["intents"], [x / s for x in e]), key=lambda x: (-x[1], x[0]))
