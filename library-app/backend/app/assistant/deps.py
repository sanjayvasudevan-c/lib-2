"""Process-wide assistant (one per API instance; the API runs at max 1 instance). Tests override `get_assistant`."""
from __future__ import annotations

import os
import threading

from fastapi import Depends

from app.cms.deps import get_pack_storage, get_store

from .index import IndexHolder, StorePackReader
from .service import Assistant

_lock = threading.Lock()
_assistant: Assistant | None = None


def load_neural_factory(env=None):
    """The optional model path, or None: numpy/onnxruntime/tokenizers not installed, weights absent or switched off."""
    try:
        from .neural import neural_factory  # numpy is an optional extra
    except ImportError:
        return None
    return neural_factory(os.environ if env is None else env)


def get_assistant(store=Depends(get_store), storage=Depends(get_pack_storage)) -> Assistant:
    global _assistant
    with _lock:
        if _assistant is None:
            _assistant = Assistant(IndexHolder(StorePackReader(store, storage), neural=load_neural_factory()))
        return _assistant
