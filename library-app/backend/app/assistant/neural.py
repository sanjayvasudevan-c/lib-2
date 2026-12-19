"""Fine-tuned small-transformer path, served with onnxruntime + tokenizers + numpy (no torch, no transformers at serve time).

Artifacts (written by backend/scripts/assistant/*, never committed) live in one folder:
  model.int8.onnx   encoder: input_ids, attention_mask -> L2-normalised mean-pooled embedding (dim 384)
  tokenizer.json    HF fast tokenizer file
  intent_head.npz   W (16 x dim), b, T (temperature), classes
  doc_vectors.npz   ids, hashes, vecs (float16) of the published docs at build time; new docs are embedded on demand (capped)
  meta.json         base model, sizes, training and eval numbers
If any file is missing or fails to load, `neural_factory` returns None and the service uses BM25 + the pure-Python baseline.
A tiny deterministic `StubEncoder` exercises the same code in unit tests.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
import zlib
from pathlib import Path

try:  # optional extra (requirements-model.txt): without it the service runs the BM25 + intent-classifier baseline
    import numpy as np
except ImportError:  # pragma: no cover - exercised by tests/test_v9_no_model_deps.py
    np = None  # type: ignore[assignment]

from .corpus import Corpus, Doc
from .intents import INTENTS
from .lexicon import Lexicon
from .model import LocalModel
from .passages import passage_hash, passage_text
from .retrieve import Bm25Retriever, Hit, RRF_K, cap_per_title

log = logging.getLogger("assistant")
DEFAULT_DIR = Path(__file__).resolve().parents[2] / "models" / "assistant-v1"
FILES = ("model.int8.onnx", "tokenizer.json", "intent_head.npz", "meta.json")
MAX_RUNTIME_EMBED = 400  # docs embedded at index build when absent from doc_vectors.npz (cold-start bound)
MAX_LEN = 64


class OnnxEncoder:
    name = "minilm-ft-int8"

    def __init__(self, folder: Path, threads: int = 2) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        so = ort.SessionOptions()
        so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(folder / "model.int8.onnx"), so, providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tok.enable_truncation(MAX_LEN)
        self.tok.enable_padding(length=None)
        self.names = {i.name for i in self.sess.get_inputs()}
        self.dim = int(self.sess.get_outputs()[0].shape[-1])

    def encode(self, texts: list[str], batch: int = 64) -> np.ndarray:
        out = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i:i + batch])
            ids = np.array([e.ids for e in enc], dtype=np.int64)
            mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.names:
                feed["token_type_ids"] = np.zeros_like(ids)
            out.append(self.sess.run(None, feed)[0])
        return np.concatenate(out).astype(np.float32) if out else np.zeros((0, self.dim), np.float32)


class StubEncoder:
    """Deterministic hashed bag-of-words encoder (64-d, L2-normalised) for unit tests."""
    name = "stub"
    dim = 64

    def encode(self, texts: list[str], batch: int = 64) -> np.ndarray:
        m = np.zeros((len(texts), self.dim), np.float32)
        for r, t in enumerate(texts):
            for w in re.findall(r"[a-z0-9]+", t.lower()):
                m[r, zlib.crc32(w.encode()) % self.dim] += 1.0
        n = np.linalg.norm(m, axis=1, keepdims=True)
        return m / np.where(n == 0, 1, n)


class IntentHead:
    def __init__(self, W: np.ndarray, b: np.ndarray, T: float, classes: list[str]) -> None:
        self.W, self.b, self.T, self.classes = W.astype(np.float32), b.astype(np.float32), float(T), list(classes)

    @classmethod
    def load(cls, path: Path) -> "IntentHead":
        z = np.load(path, allow_pickle=False)
        return cls(z["W"], z["b"], float(z["T"]), [str(c) for c in z["classes"]])

    def probs(self, emb: np.ndarray) -> np.ndarray:
        z = (emb @ self.W.T + self.b) / self.T
        z = z - z.max(axis=1, keepdims=True)
        e = np.exp(z)
        return e / e.sum(axis=1, keepdims=True)


class NeuralScorer:
    """IntentScorer over masked text: encoder + head."""

    def __init__(self, enc, head: IntentHead) -> None:
        self.enc, self.head = enc, head

    def predict(self, text: str) -> list[tuple[str, float]]:
        p = self.head.probs(self.enc.encode([text]))[0]
        return sorted(zip(self.head.classes, map(float, p)), key=lambda x: (-x[1], x[0]))


class DenseHybridRetriever:
    """BM25 + dense cosine fused with reciprocal rank fusion (k=60). Docs with no vector are reachable through BM25 only."""

    def __init__(self, bm25: Bm25Retriever, enc, vectors: np.ndarray, has_vec: np.ndarray) -> None:
        self.bm25, self.enc = bm25, enc
        self.docs = bm25.docs
        self.V, self.has = vectors, has_vec
        self.kind_idx: dict[str, np.ndarray] = {}
        kinds = np.array([d.kind for d in self.docs])
        for k in set(kinds.tolist()):
            self.kind_idx[k] = (kinds == k) & has_vec

    def dense_rank(self, query: str, kinds: set[str] | None, n: int = 50) -> list[tuple[int, float]]:
        qv = self.enc.encode([query])[0]
        sims = self.V @ qv
        if kinds:
            mask = np.zeros(len(self.docs), bool)
            for k in kinds:
                if k in self.kind_idx:
                    mask |= self.kind_idx[k]
        else:
            mask = self.has
        sims = np.where(mask, sims, -1.0)
        top = np.argpartition(-sims, min(n, len(sims) - 1))[:n]
        top = top[np.argsort(-sims[top])]
        return [(int(i), float(sims[i])) for i in top if sims[i] > 0.15]

    def search(self, query: str, k: int = 8, kinds: set[str] | None = None) -> list[Hit]:
        lex = sorted(self.bm25.score_all(query, kinds).items(), key=lambda kv: -kv[1])[:50]
        vec = self.dense_rank(query, kinds)
        fused: dict[int, float] = {}
        for ranking in (lex, vec):
            for rank, (i, _) in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (RRF_K + rank + 1)
        ranked = sorted(fused.items(), key=lambda kv: (-kv[1], self.docs[kv[0]].id))
        return cap_per_title([Hit(self.docs[i], s) for i, s in ranked], k)


def doc_matrix(docs: list[Doc], enc, cache_path: Path | None, budget: int = MAX_RUNTIME_EMBED) -> tuple[np.ndarray, np.ndarray, dict]:
    """Vectors from the build-time cache where (id, text hash) match; embed the rest up to `budget`."""
    texts = [passage_text(d) for d in docs]
    hashes = [passage_hash(t) for t in texts]
    V = np.zeros((len(docs), enc.dim), np.float32)
    has = np.zeros(len(docs), bool)
    cached = 0
    if cache_path is not None and cache_path.exists():
        z = np.load(cache_path, allow_pickle=False)
        ids, hs, vecs = z["ids"].tolist(), z["hashes"].tolist(), z["vecs"]  # read each npz member once (it is decompressed per access)
        if vecs.shape[1] == enc.dim:
            pos = {(i, h): n for n, (i, h) in enumerate(zip(ids, hs))}
            for n, d in enumerate(docs):
                j = pos.get((d.id, hashes[n]))
                if j is not None:
                    V[n], has[n] = vecs[j], True
                    cached += 1
    missing = [n for n in range(len(docs)) if not has[n]]
    todo = missing[:budget]
    if todo:
        V[todo] = enc.encode([texts[n] for n in todo])
        has[todo] = True
    return V, has, {"docs": len(docs), "cached": cached, "embeddedAtBuild": len(todo), "withoutVector": len(missing) - len(todo)}


def build_neural(enc, head: IntentHead, corpus: Corpus, bm25: Bm25Retriever, cache_path: Path | None, name: str):
    t0 = time.perf_counter()
    V, has, st = doc_matrix(bm25.docs, enc, cache_path)
    retr = DenseHybridRetriever(bm25, enc, V, has)
    stats = {**st, "model": name, "encoder": enc.name, "denseMs": int((time.perf_counter() - t0) * 1000)}
    return LocalModel(NeuralScorer(enc, head), name), retr, stats


def _train_stub_head(corpus: Corpus, lex: Lexicon, enc: StubEncoder) -> IntentHead:
    from .synth import generate

    rows = generate(corpus, lex)
    X = enc.encode([t for t, _ in rows])
    y = np.array([INTENTS.index(i) for _, i in rows])
    W = np.zeros((len(INTENTS), enc.dim), np.float32)
    b = np.zeros(len(INTENTS), np.float32)
    Y = np.eye(len(INTENTS), dtype=np.float32)[y]
    for _ in range(150):
        z = X @ W.T + b
        z -= z.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        g = (p - Y) / len(X)
        W -= 8.0 * (g.T @ X)
        b -= 8.0 * g.sum(axis=0)
    return IntentHead(W, b, 1.0, list(INTENTS))


def neural_factory(env=None):
    """Returns a build_index `neural` factory, or None when the fine-tuned model is not available."""
    if np is None:
        return None
    env = os.environ if env is None else env
    mode = env.get("ASSISTANT_NEURAL", "auto")
    if mode == "0":
        return None
    if mode == "stub":
        def stub(corpus, lex, bm25):
            enc = StubEncoder()
            return build_neural(enc, _train_stub_head(corpus, lex, enc), corpus, bm25, None, "local-stub")
        return stub
    folder = Path(env.get("ASSISTANT_MODEL_DIR") or DEFAULT_DIR)
    if not all((folder / f).exists() for f in FILES):
        return None

    def real(corpus, lex, bm25):
        enc = OnnxEncoder(folder)  # raises on a broken file; build_index then falls back to the baseline
        head = IntentHead.load(folder / "intent_head.npz")
        return build_neural(enc, head, corpus, bm25, folder / "doc_vectors.npz", "local-ft-1")
    return real
