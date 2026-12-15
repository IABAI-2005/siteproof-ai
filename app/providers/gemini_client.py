"""Lazy Google Gemini adapter."""

import copy
import json
from typing import Any

from .llm_base import with_retries

UNSUPPORTED_SCHEMA_KEYWORDS = frozenset({
    "additionalProperties",
    "additional_properties",
    "$schema",
    "$id",
    "$comment",
    "$vocabulary",
    "$anchor",
    "default",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "uniqueItems",
    "patternProperties",
    "propertyNames",
    "unevaluatedProperties",
    "unevaluatedItems",
    "dependentRequired",
    "dependentSchemas",
    "not",
    "oneOf",
    "allOf",
    "if",
    "then",
    "else",
    "examples",
    "readOnly",
    "writeOnly",
    "deprecated",
    "contentEncoding",
    "contentMediaType",
})


def _sanitize_schema_node(
    node: Any,
    defs: dict[str, Any],
    path: tuple[str, ...],
    map_paths: list[tuple[str, ...]],
    seen_refs: frozenset[str],
) -> Any:
    """Recursively strip unsupported Gemini schema keywords and normalize map objects."""
    if isinstance(node, list):
        return [_sanitize_schema_node(item, defs, path, map_paths, seen_refs) for item in node]
    if not isinstance(node, dict):
        return node

    if "$ref" in node:
        ref_name = str(node["$ref"]).rsplit("/", 1)[-1]
        if ref_name in defs and ref_name not in seen_refs:
            merged = copy.deepcopy(defs[ref_name])
            for key, value in node.items():
                if key != "$ref" and key not in UNSUPPORTED_SCHEMA_KEYWORDS:
                    merged[key] = value
            return _sanitize_schema_node(merged, defs, path, map_paths, seen_refs | {ref_name})

    raw_additional = node.get("additionalProperties", node.get("additional_properties"))
    if (
        str(node.get("type", "")).lower() == "object"
        and not node.get("properties")
        and (isinstance(raw_additional, dict) or raw_additional is True)
    ):
        value_schema = (
            _sanitize_schema_node(raw_additional, defs, path, map_paths, seen_refs)
            if isinstance(raw_additional, dict)
            else {"type": "string"}
        )
        if not value_schema:
            value_schema = {"type": "string"}
        map_paths.append(path)
        converted: dict[str, Any] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "value": value_schema,
                },
                "required": ["key", "value"],
            },
        }
        for meta_key in ("title", "description"):
            if meta_key in node:
                converted[meta_key] = node[meta_key]
        return converted

    cleaned: dict[str, Any] = {}
    for key, value in node.items():
        if key == "$defs" or key in UNSUPPORTED_SCHEMA_KEYWORDS:
            continue
        if key == "properties" and isinstance(value, dict):
            cleaned[key] = {
                prop_name: _sanitize_schema_node(
                    prop_schema, defs, (*path, prop_name), map_paths, seen_refs,
                )
                for prop_name, prop_schema in value.items()
            }
        elif key == "items":
            cleaned[key] = _sanitize_schema_node(value, defs, (*path, "*"), map_paths, seen_refs)
        else:
            cleaned[key] = _sanitize_schema_node(value, defs, path, map_paths, seen_refs)
    return cleaned


def sanitize_gemini_schema(schema: type[Any] | dict[str, Any]) -> tuple[dict[str, Any], list[tuple[str, ...]]]:
    """Return a Gemini Developer API compatible schema dict and paths of converted map fields."""
    raw_schema = copy.deepcopy(schema) if isinstance(schema, dict) else schema.model_json_schema()
    defs = raw_schema.get("$defs", {}) if isinstance(raw_schema, dict) else {}
    map_paths: list[tuple[str, ...]] = []
    cleaned = _sanitize_schema_node(raw_schema, defs, (), map_paths, frozenset())
    return cleaned, map_paths


def _restore_at_path(node: Any, path: tuple[str, ...]) -> Any:
    if not path:
        if isinstance(node, list) and all(
            isinstance(entry, dict) and "key" in entry and "value" in entry
            for entry in node
        ):
            return {str(entry["key"]): entry["value"] for entry in node}
        return node
    head, *tail = path
    if head == "*" and isinstance(node, list):
        return [_restore_at_path(item, tuple(tail)) for item in node]
    if isinstance(node, dict) and head in node:
        node[head] = _restore_at_path(node[head], tuple(tail))
    return node


def _restore_map_fields(payload: Any, map_paths: list[tuple[str, ...]]) -> Any:
    if not map_paths:
        return payload
    restored = copy.deepcopy(payload)
    for path in map_paths:
        restored = _restore_at_path(restored, path)
    return restored


class GeminiClient:
    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise ValueError("Gemini API key is required")
        if not model or not model.strip():
            raise ValueError("Gemini model name is required; set LLM_MODEL in .env (see .env.example).")
        try:
            from google import genai
        except ImportError as error:
            raise RuntimeError("Install google-genai to use GeminiClient") from error
        self.model = model.strip()
        self._client = genai.Client(api_key=api_key)

    def generate_text(self, prompt: str) -> str:
        response = with_retries(lambda: self._client.models.generate_content(model=self.model, contents=prompt))
        return response.text or ""

    def generate_structured(self, prompt: str, schema: type[Any]) -> Any:
        sanitized_schema, map_paths = sanitize_gemini_schema(schema)
        response = with_retries(lambda: self._client.models.generate_content(
            model=self.model,
            contents=prompt,
            config={"response_mime_type": "application/json", "response_schema": sanitized_schema},
        ))
        parsed = getattr(response, "parsed", None)
        if parsed is not None:
            if isinstance(parsed, schema):
                return parsed
            return schema.model_validate(_restore_map_fields(parsed, map_paths))
        if not map_paths:
            return schema.model_validate_json(response.text)
        return schema.model_validate(_restore_map_fields(json.loads(response.text), map_paths))
