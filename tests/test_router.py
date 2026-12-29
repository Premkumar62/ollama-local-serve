from app.router import ModelRouter
from app.schemas import RouterConfigSchema, RoutingRuleSchema


def _make_router(strategy: str = "priority") -> ModelRouter:
    return ModelRouter(
        RouterConfigSchema(
            enabled=True,
            default_model="llama3.2",
            fallback_chain=["llama3.2", "mistral"],
            strategy=strategy,
            rules=[
                RoutingRuleSchema(
                    task_type="code",
                    models=["qwen2.5-coder", "codellama"],
                    keywords=["python", "api", "bug"],
                ),
                RoutingRuleSchema(
                    task_type="reasoning",
                    models=["deepseek-r1"],
                    keywords=["proof", "solve"],
                ),
            ],
        )
    )


def test_explicit_model_passthrough():
    router = _make_router()
    decision = router.select("write python api", requested_model="gemma2:latest", available_models=set())
    assert decision.model == "gemma2:latest"
    assert decision.reason == "explicit"
    assert decision.fallback_used is False


def test_keyword_word_boundary_matching():
    router = _make_router()
    # "capital" contains "api" as a substring and must NOT trigger the code rule
    decision = router.select(
        "What is the capital of France?",
        requested_model="auto",
        available_models={"qwen2.5-coder:latest", "llama3.2:latest"},
    )
    assert decision.model == "llama3.2:latest"
    assert decision.reason == "default_model"


def test_priority_and_base_tag_resolution():
    router = _make_router("priority")
    available = {"qwen2.5-coder:7b", "codellama:latest", "llama3.2:latest"}
    first = router.select("fix this python bug", "auto", available)
    second = router.select("debug the api", "auto", available)
    assert first.model == "qwen2.5-coder:7b"
    assert second.model == "qwen2.5-coder:7b"
    assert first.task_type == "code"
    assert first.fallback_used is False


def test_round_robin_rotates_candidates():
    router = _make_router("round-robin")
    available = {"qwen2.5-coder:latest", "codellama:latest"}
    picks = [
        router.select("python bug", "auto", available).model,
        router.select("python bug", "auto", available).model,
        router.select("python bug", "auto", available).model,
    ]
    assert picks == ["qwen2.5-coder:latest", "codellama:latest", "qwen2.5-coder:latest"]


def test_fallback_chain_when_rule_models_missing():
    router = _make_router()
    decision = router.select("solve this proof", "auto", available_models={"mistral:latest"})
    assert decision.model == "mistral:latest"
    assert decision.reason == "fallback_chain"
    assert decision.fallback_used is True


def test_default_unverified_when_ollama_has_no_models():
    router = _make_router()
    decision = router.select("python bug", "auto", available_models=set())
    assert decision.model == "llama3.2"
    assert decision.reason == "default_unverified"
    assert decision.fallback_used is True
