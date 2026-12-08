from knowledge_hub.security import MetricsRegistry, SlidingWindowLimiter, actor_digest


def test_sliding_window_limits_and_expires_events() -> None:
    limiter = SlidingWindowLimiter(limit=2, window_seconds=10)

    assert limiter.allow("actor", now=100.0)
    assert limiter.allow("actor", now=101.0)
    assert not limiter.allow("actor", now=102.0)
    assert limiter.allow("actor", now=111.0)


def test_actor_digest_is_stable_without_exposing_identity() -> None:
    digest = actor_digest("alice@example.com")

    assert digest is not None
    assert len(digest) == 16
    assert "alice" not in digest
    assert actor_digest(None) is None


def test_metrics_registry_renders_prometheus_counters() -> None:
    registry = MetricsRegistry()

    registry.increment("note_write_total")
    registry.increment("note_write_total")
    registry.increment("ai_rate_limited_total")

    rendered = registry.render_prometheus()
    assert "# TYPE mkh_events_total counter" in rendered
    assert 'mkh_events_total{event="note_write_total"} 2' in rendered
    assert 'mkh_events_total{event="ai_rate_limited_total"} 1' in rendered
