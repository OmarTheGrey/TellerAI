"""The local embedding and reranker models (contracts section 9).

They run on ONNX Runtime through fastembed, from files the dev image downloads when it is built
(`docker/dev.Dockerfile`, into `/opt/models`; `TELLER_MODEL_DIR` overrides). Loading never touches
the network: fastembed is called with `local_files_only=True` and the Hugging Face hub is switched
to offline mode first. A missing model is an error that says how to get it, never a download.

`python -m teller.knowledge.models fetch --dir DIR NAME...` downloads models into DIR. Only the
image build and the offline tuning of decision 141 use it.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

import numpy as np

DEFAULT_DIR = "/opt/models"


class ModelMissing(RuntimeError):
    pass


def model_dir() -> Path:
    return Path(os.environ.get("TELLER_MODEL_DIR") or DEFAULT_DIR)


def _offline() -> None:
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def _missing(kind: str, name: str, err: Exception) -> ModelMissing:
    return ModelMissing(
        f"the {kind} model {name!r} is not in {model_dir()} ({type(err).__name__}: {err}). "
        "It is baked into the dev image: rebuild it with `make setup`. Nothing is downloaded at "
        "run time."
    )


class FastEmbedder:
    def __init__(self, name: str, folder: Path | None = None) -> None:
        _offline()
        from fastembed import TextEmbedding

        self.name = name
        try:
            self.model = TextEmbedding(
                name, cache_dir=str(folder or model_dir()), local_files_only=True
            )
        except Exception as e:  # fastembed raises several types for a missing file
            raise _missing("embedding", name, e) from e

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        return np.asarray(list(self.model.passage_embed(list(texts), batch_size=32)), np.float32)

    def query(self, text: str) -> np.ndarray:
        return np.asarray(next(iter(self.model.query_embed([text]))), dtype=np.float32)


class FastReranker:
    def __init__(self, name: str, folder: Path | None = None) -> None:
        _offline()
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.name = name
        try:
            self.model = TextCrossEncoder(
                name, cache_dir=str(folder or model_dir()), local_files_only=True
            )
        except Exception as e:
            raise _missing("reranker", name, e) from e

    def scores(self, query: str, texts: Sequence[str]) -> list[float]:
        return [float(s) for s in self.model.rerank(query, list(texts), batch_size=16)]


@lru_cache(maxsize=4)
def embedder(name: str) -> FastEmbedder:
    if not name:
        raise ModelMissing("no embedding model is configured (limits.yaml retrieval.dense_model)")
    return FastEmbedder(name)


@lru_cache(maxsize=4)
def reranker(name: str) -> FastReranker:
    if not name:
        raise ModelMissing("no reranker model is configured (limits.yaml retrieval.rerank_model)")
    return FastReranker(name)


def fetch(names: Sequence[str], folder: Path) -> None:
    """Download models (build time and offline tuning only)."""
    from fastembed import TextEmbedding
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    rerankers = {m["model"] for m in TextCrossEncoder.list_supported_models()}
    folder.mkdir(parents=True, exist_ok=True)
    for n in names:
        if n in rerankers:
            TextCrossEncoder(n, cache_dir=str(folder))
        else:
            TextEmbedding(n, cache_dir=str(folder))
        print(f"models: {n} in {folder}")


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) >= 3 and args[0] == "fetch" and args[1] == "--dir":
        fetch(args[3:], Path(args[2]))
        return 0
    print("usage: python -m teller.knowledge.models fetch --dir DIR NAME...")
    return 2


if __name__ == "__main__":
    sys.exit(main())
