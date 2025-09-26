from __future__ import annotations
import importlib
import re
from enum import Enum
from typing import Dict, Type
from api.interface import APIInterface


class API(str, Enum):
    ADMIN = "AdminAPI"
    GAME = "GameAPI"


def _camel_to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def build_api_class_registry() -> Dict[API, Type[APIInterface]]:
    registry: Dict[API, Type[APIInterface]] = {}
    for key in API:
        class_name = key.value
        module_name = _camel_to_snake(class_name)
        module = importlib.import_module(f"api.{module_name}")
        cls = getattr(module, class_name)
        if not issubclass(cls, APIInterface):
            raise TypeError(f"{class_name} is not a subclass of APIInterface")
        registry[key] = cls
    return registry


def build_api_instance_registry() -> Dict[API, APIInterface]:
    class_registry = build_api_class_registry()
    return {key: cls() for key, cls in class_registry.items()}
