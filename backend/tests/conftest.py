"""Shared test setup.

The API refuses to start without service keys (SECURITY.md). The existing API tests exercise
classification, not auth, so every test starts with the local-test opt-out on a loopback host and
no keys. The auth tests (test_auth.py) set their own environment over this."""

import pytest
from fastapi.testclient import TestClient

_REAL_INIT = TestClient.__init__


def _loopback_init(self, app, base_url="http://127.0.0.1", *args, client=("127.0.0.1", 50000), **kwargs):
    """The opt-out is honoured only when the connection's server and client are both loopback.
    Starlette's TestClient defaults to the names "testserver" and "testclient", which are not
    addresses, so present the in-process client as a local developer's would be: 127.0.0.1 on
    both ends. A test can still pass its own base_url or client (test_auth.py does)."""
    _REAL_INIT(self, app, base_url, *args, client=client, **kwargs)


@pytest.fixture(autouse=True)
def _local_auth_opt_out(monkeypatch):
    for name in ("NAICS_API_KEYS", "NAICS_REQUIRE_AUTH", "NAICS_HOST"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NAICS_AUTH_DISABLED", "1")
    monkeypatch.setattr(TestClient, "__init__", _loopback_init)


def _hashed_embedder(texts):
    """A deterministic stand-in for the pinned vectors: a hashed bag of words, unit-normalised. Tests check the
    dense retriever's mechanics, not its quality (measured: experiments/classical/vectors.py); no download."""
    import re
    import zlib

    import numpy as np

    out = np.zeros((len(texts), 64), dtype=np.float32)
    for i, text in enumerate(texts):
        for word in re.findall(r"[a-z]+", text.lower()):
            out[i, zlib.crc32(word.encode()) % 64] += 1.0
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


@pytest.fixture(autouse=True)
def _stand_in_vectors(monkeypatch):
    """Every test sees the hashed stand-in for the dense retriever's vectors, unless it replaces load_embedder."""
    from jev_naics import vectors

    monkeypatch.setattr(vectors, "load_embedder", lambda: _hashed_embedder)
    vectors.industry_matrix.cache_clear()
    yield
    vectors.industry_matrix.cache_clear()
