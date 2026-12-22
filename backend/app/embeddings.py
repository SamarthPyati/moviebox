"""Local text embeddings. Titles and the mood/taste anchors use the same text format so they compare well.

The model takes about 200 MB and is only needed when titles are added, so it runs in a helper process that
exits when done. Unloading it inside the server does not work: the memory is not handed back to the system.
"""
import hashlib
import json
import subprocess
import sys
from functools import lru_cache

import numpy as np

from .config import BACKEND_DIR

MODEL = "BAAI/bge-small-en-v1.5"
MODEL_DIR = BACKEND_DIR / ".models"

# Set by short-lived programs that embed repeatedly (the importer, the tests), to load the model just once.
IN_PROCESS = False


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL, cache_dir=str(MODEL_DIR))


def _embed_here(texts: list[str]) -> np.ndarray:
    vectors = np.array(list(_model().embed(texts, batch_size=8)), dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def embed(texts: list[str]) -> np.ndarray:
    """Unit-length vectors, one row per text."""
    if IN_PROCESS:
        return _embed_here(texts)
    helper = subprocess.run(
        [sys.executable, "-m", "app.embeddings"], input=json.dumps(texts).encode(), stdout=subprocess.PIPE, cwd=BACKEND_DIR, check=True)
    return np.frombuffer(helper.stdout, dtype=np.float32).reshape(len(texts), -1)


def embed_cached(texts: list[str]) -> np.ndarray:
    """As embed, but kept on disk. For texts fixed in the code, so that starting up does not need the model."""
    key = hashlib.sha256("\n".join([MODEL, *texts]).encode()).hexdigest()[:16]
    path = MODEL_DIR / f"anchors-{key}.npy"
    if not path.exists():
        vectors = embed(texts)
        MODEL_DIR.mkdir(exist_ok=True)
        np.save(path, vectors)
    return np.load(path)


def movie_text(genres: list[str], keywords: list[str], overview: str) -> str:
    # The title is left out on purpose: it matches on words ("The Fall") rather than on what the film is like.
    return f"Genres: {', '.join(genres)}. Themes: {', '.join(keywords[:20])}. {overview}"


if __name__ == "__main__":
    sys.stdout.buffer.write(_embed_here(json.load(sys.stdin)).tobytes())
