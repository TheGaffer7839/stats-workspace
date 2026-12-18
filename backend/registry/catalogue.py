from registry import METHODS
from registry.preprocessing import support


def roles(method):
    return {
        name: "binary"
        if name in method.binary_roles
        else "categorical"
        if name == "group" or name in method.categorical_roles
        else "numeric"
        for name in method.required_roles
    }


def parameters(model):
    schema = model.model_json_schema()
    result = {}
    for name, field in schema["properties"].items():
        kind = next(x for x in field.get("anyOf", [field]) if x["type"] != "null")
        result[name] = {
            "type": kind["type"],
            "default": field.get("default"),
            "required": name in schema.get("required", []),
            "min": kind.get("minimum", kind.get("exclusiveMinimum")),
            "max": kind.get("maximum", kind.get("exclusiveMaximum")),
            "exclusive_min": "exclusiveMinimum" in kind,
            "exclusive_max": "exclusiveMaximum" in kind,
            "choices": kind.get("enum"),
            "step": kind.get("multipleOf"),
            "editable": not field.get("readOnly", False),
        }
    return result


def catalogue():
    return [
        {
            "id": m.id,
            "category": m.category,
            "inferential": m.inferential,
            "required_roles": roles(m),
            "compatible_designs": sorted(m.compatible_designs),
            "params_schema": parameters(m.params_schema),
            "preprocessing_support": support(m.id),
            "description": m.__doc__,
        }
        for m in METHODS.values()
    ]
