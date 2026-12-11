from app.vision.status import (
    annotate_models,
    describe_model_roster,
    find_matching_model,
    model_name_matches,
)


def test_match_ignores_dash_underscore():
    assert model_name_matches("qwen2.5-vl:7b", "qwen2.5vl:7b")
    assert model_name_matches("qwen2.5vl:7b", "qwen2.5-vl:7b")
    assert find_matching_model(["qwen2.5-vl:7b"], "qwen2.5vl:7b") == "qwen2.5-vl:7b"


def test_match_tag_prefix():
    assert model_name_matches("qwen3.5:9b-q4_K_M", "qwen3.5:9b")
    assert find_matching_model(["bge-m3:latest"], "bge-m3") == "bge-m3:latest"


def test_roster_roles():
    installed = ["qwen3.5:9b", "bge-m3", "qwen2.5-vl:7b"]
    roster = describe_model_roster(
        installed,
        {"chat_model": "qwen3.5:9b", "embed_model": "bge-m3"},
    )
    assert roster["chat"]["available"]
    assert roster["embed"]["available"]
    assert roster["vision"]["available"]
    assert roster["vision"]["matched"] == "qwen2.5-vl:7b"

    annotated = annotate_models(
        [{"name": name} for name in installed],
        roster,
    )
    roles = {item["name"]: item["roles"] for item in annotated}
    assert "chat" in roles["qwen3.5:9b"]
    assert "embed" in roles["bge-m3"]
    assert "vision" in roles["qwen2.5-vl:7b"]
