"""Dynamic model router: keyword task selection, priority/round-robin, and fallback chains."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

import yaml

from app.schemas import RouterConfigSchema, RoutingRuleSchema


@dataclass
class RouteDecision:
    model: str
    task_type: str | None = None
    reason: str = "default"
    fallback_used: bool = False
    matched_keywords: list[str] = field(default_factory=list)


def load_router_config(path: str, fallback_default: str = "llama3.2") -> RouterConfigSchema:
    config_path = Path(path)
    if not config_path.exists():
        return RouterConfigSchema(enabled=True, default_model=fallback_default)
    data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    return RouterConfigSchema.model_validate(data)


def _available_lookup(available_models: set[str]) -> dict[str, str]:
    """Map exact tags and base names (e.g. 'llama3.2' -> 'llama3.2:latest') to actual tag names."""
    lookup: dict[str, str] = {}
    for name in sorted(available_models):
        lookup[name] = name
        base = name.split(":", 1)[0]
        lookup.setdefault(base, name)
    return lookup


def _match_keyword(text: str, keyword: str) -> bool:
    escaped = re.escape(keyword.lower())
    pattern = rf"(?<!\w){escaped}(?!\w)"
    return re.search(pattern, text) is not None


class ModelRouter:
    def __init__(self, config: RouterConfigSchema) -> None:
        self._config = config
        self._lock = Lock()
        self._rr_counters: dict[str, int] = {}

    @property
    def config(self) -> RouterConfigSchema:
        return self._config

    def update_config(self, new_config: RouterConfigSchema) -> None:
        with self._lock:
            self._config = new_config
            self._rr_counters.clear()

    def select(
        self,
        prompt: str,
        requested_model: str = "auto",
        available_models: set[str] | None = None,
    ) -> RouteDecision:
        if requested_model and requested_model.lower() != "auto":
            return RouteDecision(model=requested_model, reason="explicit")

        if not self._config.enabled:
            return RouteDecision(model=self._config.default_model, reason="router_disabled")

        lookup = _available_lookup(available_models or set())
        rule, matched = self._match_rule(prompt)

        if rule is not None:
            candidates = [lookup[m] for m in rule.models if m in lookup]
            if candidates:
                selected = self._pick_candidate(rule.task_type, candidates)
                return RouteDecision(
                    model=selected,
                    task_type=rule.task_type,
                    reason=f"matched_{rule.task_type}",
                    matched_keywords=matched,
                )

        # Fallback chain -> default model -> first available -> unverified default
        return self._select_fallback(lookup, rule.task_type if rule else None, matched)

    def _match_rule(self, prompt: str) -> tuple[RoutingRuleSchema | None, list[str]]:
        text = prompt.lower()
        best_rule: RoutingRuleSchema | None = None
        best_keywords: list[str] = []

        for rule in self._config.rules:
            hits = [kw for kw in rule.keywords if _match_keyword(text, kw)]
            if len(hits) > len(best_keywords):
                best_rule = rule
                best_keywords = hits

        return best_rule, best_keywords

    def _pick_candidate(self, task_type: str, candidates: list[str]) -> str:
        if self._config.strategy == "round-robin":
            with self._lock:
                idx = self._rr_counters.get(task_type, 0)
                self._rr_counters[task_type] = idx + 1
            return candidates[idx % len(candidates)]
        return candidates[0]

    def _select_fallback(
        self,
        lookup: dict[str, str],
        task_type: str | None,
        matched: list[str],
    ) -> RouteDecision:
        if self._config.default_model in lookup and task_type is None:
            return RouteDecision(model=lookup[self._config.default_model], reason="default_model")

        for candidate in self._config.fallback_chain:
            if candidate in lookup:
                return RouteDecision(
                    model=lookup[candidate],
                    task_type=task_type,
                    reason="fallback_chain",
                    fallback_used=True,
                    matched_keywords=matched,
                )

        if self._config.default_model in lookup:
            return RouteDecision(
                model=lookup[self._config.default_model],
                task_type=task_type,
                reason="default_model",
                fallback_used=task_type is not None,
                matched_keywords=matched,
            )

        if lookup:
            first_model = next(iter(sorted(set(lookup.values()))))
            return RouteDecision(
                model=first_model,
                task_type=task_type,
                reason="first_available",
                fallback_used=True,
                matched_keywords=matched,
            )

        return RouteDecision(
            model=self._config.default_model,
            task_type=task_type,
            reason="default_unverified",
            fallback_used=task_type is not None,
            matched_keywords=matched,
        )
