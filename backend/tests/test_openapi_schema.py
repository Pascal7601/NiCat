import logging
import re

from django.test import TestCase
from django.urls import URLPattern, URLResolver, get_resolver
from drf_spectacular.generators import SchemaGenerator


def _api_operations(patterns, prefix=""):
    """Yield OpenAPI path/method pairs for routable versioned DRF endpoints."""
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _api_operations(pattern.url_patterns, route)
            continue
        if not isinstance(pattern, URLPattern) or not route.startswith("api/v1/"):
            continue
        if route in {"api/v1/schema/", "api/v1/docs/"}:
            continue

        callback = pattern.callback
        view_class = getattr(callback, "cls", None)
        if view_class is None:
            continue
        allowed = set(getattr(view_class, "http_method_names", ()))
        for method in ("get", "post", "put", "patch", "delete"):
            if method in allowed and callable(getattr(view_class, method, None)):
                openapi_path = re.sub(r"<(?:[^>:]+:)?([^>]+)>", r"{\\1}", route)
                yield "/" + openapi_path.lstrip("/"), method


class _SchemaLogCapture(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.records = []

    def emit(self, record):
        self.records.append(record)


class OpenAPISchemaContractTests(TestCase):
    def test_all_versioned_api_routes_are_described_without_inference_errors(self):
        capture = _SchemaLogCapture()
        root_logger = logging.getLogger()
        previous_level = root_logger.level
        root_logger.addHandler(capture)
        root_logger.setLevel(logging.WARNING)
        try:
            schema = SchemaGenerator().get_schema(request=None, public=True)
        finally:
            root_logger.removeHandler(capture)
            root_logger.setLevel(previous_level)

        paths = schema.get("paths", {})
        missing = [
            f"{method.upper()} {path}"
            for path, method in _api_operations(get_resolver().url_patterns)
            if path not in paths or method not in paths[path]
        ]
        self.assertEqual([], missing, "Every versioned API route must appear in the OpenAPI schema.")

        operation_ids = []
        for path, path_item in paths.items():
            for method, operation in path_item.items():
                if method not in {"get", "post", "put", "patch", "delete"}:
                    continue
                operation_id = operation.get("operationId")
                self.assertTrue(operation_id, f"{method.upper()} {path} is missing an operationId.")
                operation_ids.append(operation_id)
        self.assertEqual(
            len(operation_ids),
            len(set(operation_ids)),
            "OpenAPI operationIds must be unique across all operations.",
        )

        known_diagnostics = [
            record.getMessage()
            for record in capture.records
            if "unable to guess serializer" in record.getMessage()
            or "has collisions" in record.getMessage()
        ]
        self.assertEqual(
            [],
            known_diagnostics,
            "Schema generation must not silently skip APIViews or resolve duplicate operationIds.",
        )
