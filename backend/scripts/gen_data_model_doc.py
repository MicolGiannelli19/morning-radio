"""Regenerate the generated part of docs/data-model.md from the code.

Every Pydantic model in `app.models` is listed, in the order it is defined:
its docstring, its fields with their types and constraints, the models it
contains or extends, and the API routes that accept or return it. Two blocks
are generated: the class diagram, which sits with the API model decisions,
and the per-model reference at the end. The hand-written sections of the doc
sit outside the markers and are kept.

    uv run python -m scripts.gen_data_model_doc           # rewrite the doc
    uv run python -m scripts.gen_data_model_doc --check   # exit 1 if stale

`tests/test_data_model_doc.py` runs the check, so `uv run pytest` fails
whenever a model or route changes and the doc was not regenerated.
"""

import inspect
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated, Any, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel

from app import models
from app.main import app

DOC = Path(__file__).resolve().parents[2] / "docs" / "data-model.md"
DIAGRAM_BEGIN = (
    "<!-- BEGIN GENERATED DIAGRAM: uv run python -m scripts.gen_data_model_doc -->"
)
DIAGRAM_END = "<!-- END GENERATED DIAGRAM -->"
BEGIN = "<!-- BEGIN GENERATED: uv run python -m scripts.gen_data_model_doc -->"
END = "<!-- END GENERATED -->"
NOTE = (
    "_Generated from `backend/app/models.py` and the FastAPI routes. "
    "Do not edit by hand; edit the code and rerun "
    "`uv run python -m scripts.gen_data_model_doc`._"
)

# JSON-schema keywords worth showing, and how to phrase them.
CONSTRAINTS = {
    "minLength": "min length {}",
    "maxLength": "max length {}",
    "minItems": "min {} items",
    "maxItems": "max {} items",
    "minimum": "≥ {}",
    "maximum": "≤ {}",
    "pattern": "matches `{}`",
}


def app_models() -> list[type[BaseModel]]:
    """Every model defined in `app.models`, in definition order."""
    return [
        obj
        for obj in vars(models).values()
        if inspect.isclass(obj)
        and issubclass(obj, BaseModel)
        and obj.__module__ == models.__name__
    ]


def parent_model(model: type[BaseModel]) -> type[BaseModel] | None:
    base = model.__bases__[0]
    return base if base in app_models() else None


def own_fields(model: type[BaseModel]) -> list[str]:
    parent = parent_model(model)
    inherited = parent.model_fields if parent else {}
    return [name for name in model.model_fields if name not in inherited]


def type_name(tp: Any, generic: tuple[str, str] = ("[", "]")) -> str:
    """A short, readable name for a type annotation."""
    origin, args = get_origin(tp), get_args(tp)
    if origin is Annotated:
        return type_name(args[0], generic)
    if origin in (Union, types.UnionType):
        return " | ".join(type_name(a, generic) for a in args)
    if origin is not None:
        inner = ", ".join(type_name(a, generic) for a in args)
        return f"{origin.__name__}{generic[0]}{inner}{generic[1]}"
    if tp is type(None):
        return "None"
    return tp.__name__ if isinstance(tp, type) else str(tp)


def referenced_models(tp: Any) -> Iterator[type[BaseModel]]:
    if inspect.isclass(tp) and tp in app_models():
        yield tp
    for arg in get_args(tp):
        yield from referenced_models(arg)


def constraints(model: type[BaseModel], field: str) -> str:
    schema = model.model_json_schema()["properties"][field]
    parts = [
        text.format(schema[key]) for key, text in CONSTRAINTS.items() if key in schema
    ]
    items = schema.get("items", {})
    each = [
        text.format(items[key]) for key, text in CONSTRAINTS.items() if key in items
    ]
    if each:
        parts.append("each " + ", ".join(each))
    return "; ".join(parts)


def schema_refs(schema: Any) -> Iterator[str]:
    """Names of the component schemas `schema` points at directly."""
    if isinstance(schema, dict):
        if ref := schema.get("$ref"):
            yield ref.rsplit("/", 1)[-1]
        for value in schema.values():
            yield from schema_refs(value)
    elif isinstance(schema, list):
        for value in schema:
            yield from schema_refs(value)


def routes_using(model: type[BaseModel]) -> list[str]:
    """`METHOD path (role)` for every route whose body or response is `model`.

    Read from the OpenAPI schema, the public record of the routes.
    """
    uses = []
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            endpoint = f"`{method.upper()} {path}`"
            body = operation.get("requestBody", {}).get("content", {})
            if model.__name__ in schema_refs(body):
                uses.append(f"{endpoint} (request)")
            for code, response in operation.get("responses", {}).items():
                if model.__name__ in schema_refs(response.get("content", {})):
                    role = "response" if code.startswith("2") else f"{code} error"
                    uses.append(f"{endpoint} ({role})")
    return uses


def returned_models(model: type[BaseModel]) -> Iterator[tuple[str, type[BaseModel]]]:
    """Public methods defined on `model` that return another app model."""
    for name, func in vars(model).items():
        if name.startswith("_") or not inspect.isfunction(func):
            continue
        returned = get_type_hints(func).get("return")
        for target in referenced_models(returned):
            yield name, target


def escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def mermaid() -> list[str]:
    lines = ["```mermaid", "classDiagram"]
    relations = []
    for model in app_models():
        lines.append(f"    class {model.__name__} {{")
        for name in own_fields(model):
            tp = model.model_fields[name].annotation
            lines.append(f"        +{type_name(tp, ('~', '~'))} {name}")
            relations += [
                f"    {model.__name__} *-- {target.__name__} : {name}"
                for target in referenced_models(tp)
            ]
        lines.append("    }")
        if parent := parent_model(model):
            relations.append(f"    {parent.__name__} <|-- {model.__name__}")
        relations += [
            f"    {model.__name__} ..> {target.__name__} : {method}()"
            for method, target in returned_models(model)
        ]
    return [*lines, *relations, "```"]


def model_section(model: type[BaseModel]) -> list[str]:
    lines = [f"### {model.__name__}", "", inspect.getdoc(model) or "", ""]
    if parent := parent_model(model):
        lines += [f"Extends **{parent.__name__}** and adds the fields below.", ""]
    containers = [
        f"**{other.__name__}**.`{name}`"
        for other in app_models()
        for name in own_fields(other)
        if model in referenced_models(other.model_fields[name].annotation)
    ]
    if containers:
        lines += [f"Nested in: {', '.join(containers)}.", ""]
    uses = routes_using(model)
    lines += [f"Used by: {', '.join(uses) if uses else 'no route directly'}.", ""]
    fields = own_fields(model)
    if not fields:
        return lines
    lines += [
        "| Field | Type | Required | Constraints | Description |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in fields:
        info = model.model_fields[name]
        lines.append(
            f"| `{name}` | `{escape(type_name(info.annotation))}` "
            f"| {'yes' if info.is_required() else 'no'} "
            f"| {escape(constraints(model, name))} "
            f"| {escape(info.description or '')} |"
        )
    return [*lines, ""]


def generated_diagram() -> str:
    """The text that belongs between the diagram markers."""
    return "\n".join(["", NOTE, "", *mermaid(), ""])


def generated() -> str:
    """The text that belongs between the reference markers."""
    lines = ["", NOTE, ""]
    for model in app_models():
        lines += model_section(model)
    return "\n".join(lines)


def replace_block(doc: str, begin: str, end: str, body: str) -> str:
    head, found, rest = doc.partition(begin)
    _, found_end, tail = rest.partition(end)
    if not (found and found_end):
        raise ValueError(f"{DOC} must contain the markers {begin!r} and {end!r}")
    return f"{head}{begin}\n{body}{end}{tail}"


def render(doc: str) -> str:
    """`doc` with both generated blocks replaced."""
    doc = replace_block(doc, DIAGRAM_BEGIN, DIAGRAM_END, generated_diagram())
    return replace_block(doc, BEGIN, END, generated())


def main(argv: list[str]) -> int:
    current = DOC.read_text(encoding="utf-8")
    updated = render(current)
    if "--check" in argv:
        if current != updated:
            print(f"{DOC} is stale: run `uv run python -m scripts.gen_data_model_doc`")  # noqa: T201
            return 1
        return 0
    DOC.write_text(updated, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
