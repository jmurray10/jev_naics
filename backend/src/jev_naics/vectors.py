"""Local dense vectors for Jev off's dense retriever (docs/CLASSICAL_AGENTS_PEAS.md, "The dense retriever").

Model2Vec's potion-retrieval-32M (minishlab, MIT): static embeddings, a token table and averaging, so a description's
vector is a lookup, deterministic, on the CPU, with no model call. The files are pinned to one revision and read from
a local directory (NAICS_VECTORS_DIR, else backend/models/potion-retrieval-32M; the API image fetches them at build).
Nothing is downloaded at run time: when the directory is missing, VectorsUnavailable is raised and the flow holds
(gates fail closed). Fetch them for a source checkout with `python -m jev_naics.vectors`.

Each industry is embedded once from its Census text (the title twice, the description, the index entries), as the
spike measured (experiments/classical/vectors.py).
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from jev_naics.env import repo_root
from jev_naics.search_data import load_search_data

MODEL_ID = "minishlab/potion-retrieval-32M"
REVISION = "6fc8051fab2a1e0ee76689cf08c853792ac285e7"  # pinned; changing it means re-measuring (CALIBRATION.md)
FILES = ("config.json", "model.safetensors", "modules.json", "tokenizer.json", "tokenizer_config.json",
         "special_tokens_map.json", "vocab.txt", "README.md")


class VectorsUnavailable(LookupError):
    """The pinned vectors are not installed (or cannot be read): the dense retriever cannot run."""


def vectors_dir() -> Path:
    return Path(os.environ.get("NAICS_VECTORS_DIR") or repo_root() / "models" / "potion-retrieval-32M")


Embedder = Callable[[list[str]], "object"]  # texts -> a unit-normalised float32 matrix (numpy), one row per text


@lru_cache(maxsize=1)
def load_embedder() -> Embedder:
    path = vectors_dir()
    if not (path / "model.safetensors").is_file():
        raise VectorsUnavailable(f"no vectors at {path}; run python -m jev_naics.vectors")
    try:
        import numpy as np
        from model2vec import StaticModel

        model = StaticModel.from_pretrained(str(path))
    except Exception as exc:  # noqa: BLE001 - any failure to load is the same fact: the retriever cannot run
        raise VectorsUnavailable(f"the vectors at {path} could not be loaded: {type(exc).__name__}") from exc

    def embed(texts: list[str]):
        v = np.asarray(model.encode(texts), dtype=np.float32)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-9)

    return embed


def industry_text(code: str) -> str:
    i = load_search_data().industries[code]
    return " ".join((i.title, i.title, i.description, *i.index_entries))


@lru_cache(maxsize=1)
def industry_matrix() -> tuple[tuple[str, ...], object]:
    """(codes, their unit vectors), every industry in code order; built once per process."""
    codes = tuple(sorted(load_search_data().industries))
    return codes, load_embedder()([industry_text(c) for c in codes])


def fetch(dest: Path | None = None) -> Path:
    """Download the pinned revision's files into `dest` (the default vectors directory)."""
    from huggingface_hub import hf_hub_download

    dest = dest or vectors_dir()
    dest.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        hf_hub_download(MODEL_ID, name, revision=REVISION, local_dir=dest)
    return dest


if __name__ == "__main__":
    print(f"{MODEL_ID}@{REVISION[:12]} -> {fetch()}")
