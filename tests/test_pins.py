from importlib.metadata import distribution, version

PINS = {
    "langgraph": "1.3.4",
    "langgraph-checkpoint-postgres": "3.3.0",
    "mcp": "2.3.0",
    "deepeval": "4.3.7",
    "gepa": "0.1.4",
    "traceloop-sdk": "0.64.1",
    "presidio-analyzer": "2.2.366",
    "scipy": "1.18.1",
    "hypothesis": "6.177.1",
}
COMMIT = "d92229001ad574251e4696545abcae1e74c3edaf"
BENCHMARK_DIST = "tau2"  # the name in the pinned repo's pyproject.toml


def test_pinned_versions() -> None:
    for name, want in PINS.items():
        assert version(name) == want, name


def test_benchmark_installed_from_the_pinned_commit() -> None:
    assert COMMIT in (distribution(BENCHMARK_DIST).read_text("direct_url.json") or "")


def test_bm25_extra_present() -> None:
    import rank_bm25  # noqa: F401
