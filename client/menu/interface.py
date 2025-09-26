from __future__ import annotations
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Dict

if TYPE_CHECKING:
    from menu.registry import Menu
    from api.registry import API
    from api.interface import APIInterface

    APIRegistry = Dict["API", "APIInterface"]


class MenuInterface(ABC):
    def __init__(self, api_registry: APIRegistry) -> None:
        self.api = api_registry

    @abstractmethod
    def draw(self, canvas) -> None: ...

    @abstractmethod
    def route(self, key: int) -> "Menu": ...
