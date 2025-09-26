from __future__ import annotations
import importlib
import re
from enum import Enum
from typing import Dict, Type
from menu.interface import MenuInterface


class Menu(str, Enum):
    MAIN = "MainMenu"
    HOST = "HostMenu"
    CREATE_GAME = "CreateGameMenu"
    EXIT = "ExitMenu"


def _camel_to_snake(name: str) -> str:
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


def build_menu_class_registry() -> Dict[Menu, Type[MenuInterface]]:
    registry: Dict[Menu, Type[MenuInterface]] = {}
    for key in Menu:
        class_name = key.value
        module_name = _camel_to_snake(class_name)
        module = importlib.import_module(f"menu.{module_name}")
        cls = getattr(module, class_name)
        if not issubclass(cls, MenuInterface):
            raise TypeError(f"{class_name} is not a subclass of MenuInterface")
        registry[key] = cls
    return registry


def build_menu_instance_registry(api_registry) -> Dict[Menu, MenuInterface]:
    class_registry = build_menu_class_registry()
    return {key: cls(api_registry) for key, cls in class_registry.items()}
