from abc import ABC, abstractmethod
from typing import Any, Dict


class APIInterface(ABC):
    @abstractmethod
    def connect(self, *args: Any, **kwargs: Any) -> int: ...
