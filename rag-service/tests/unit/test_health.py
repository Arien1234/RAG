from app.core.health import collect_health


def test_collect_health_shape_without_deep_probes():
    result = collect_health(deep=False)
    assert result["service"] == "rag"
    assert result["status"] == "ok"
    assert "task_backend" in result
    assert set(result["checks"]) >= {"postgres", "redis", "qdrant", "ollama", "celery_broker"}
    assert result["degraded"] == []


def test_collect_health_deep_returns_check_payloads():
    result = collect_health(deep=True)
    assert result["service"] == "rag"
    assert result["status"] in {"ok", "degraded"}
    for name, payload in result["checks"].items():
        assert "status" in payload, name
        assert payload["status"] in {"ok", "error"}, name
