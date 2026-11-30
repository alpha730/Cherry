"""Pydantic model -> provider structured-output schemas."""
import copy
from typing import Any

from pydantic import BaseModel


def _inline(schema: dict) -> dict:
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(copy.deepcopy(defs[name]))
            return {k: walk(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(schema)


def openai_strict_schema(model: type[BaseModel]) -> dict:
    """OpenAI/Groq strict json_schema: every object closed, every property required."""
    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            node = {k: walk(v) for k, v in node.items() if k not in ("default", "title")}
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            return node
        if isinstance(node, list):
            return [walk(v) for v in node]
        return node

    return walk(_inline(model.model_json_schema()))


_GEMINI_TYPES = {"string": "STRING", "integer": "INTEGER", "number": "NUMBER", "boolean": "BOOLEAN",
                 "array": "ARRAY", "object": "OBJECT"}


def gemini_schema(model: type[BaseModel]) -> dict:
    """Gemini responseSchema (OpenAPI subset): upper-case types, nullable instead of anyOf-null,
    no additionalProperties/title/default."""
    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(v) for v in node]
        if not isinstance(node, dict):
            return node
        if "anyOf" in node:
            options = [o for o in node["anyOf"] if o.get("type") != "null"]
            nullable = len(options) < len(node["anyOf"])
            out = walk(options[0]) if len(options) == 1 else {"anyOf": [walk(o) for o in options]}
            if nullable:
                out["nullable"] = True
            if "description" in node:
                out["description"] = node["description"]
            return out
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k in ("additionalProperties", "title", "default", "$defs"):
                continue
            if k == "type":
                out["type"] = _GEMINI_TYPES.get(v, v)
            elif k == "properties":
                out["properties"] = {pk: walk(pv) for pk, pv in v.items()}
            elif k == "items":
                out["items"] = walk(v)
            elif k == "const":
                out["enum"] = [v]
            else:
                out[k] = v
        if out.get("type") == "OBJECT" and "properties" in out:
            out["required"] = list(out["properties"].keys())
            out["propertyOrdering"] = list(out["properties"].keys())
        return out

    return walk(_inline(model.model_json_schema()))
