"""Small helpers for explicit OpenAPI contracts on function-based API views."""
from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer


def schema_serializer(name, fields, *, many=False):
    """Build a named serializer for a response shape that is assembled by a view."""
    return inline_serializer(name=name, fields=fields, many=many)


def documented(*, description, operation_id=None, request=None, responses=None, parameters=None):
    """Attach an explicit operation contract to a function-based DRF view."""
    options = {
        "description": description,
        "request": request,
        "responses": responses,
        "parameters": parameters,
    }
    if operation_id:
        options["operation_id"] = operation_id
    return extend_schema(**options)


def documented_methods(**methods):
    """Attach method-specific contracts to a multi-method @api_view."""
    return extend_schema_view(**{
        method: extend_schema(**config)
        for method, config in methods.items()
    })
