from typing import Callable

from .base import ResolverInput, ResolverOutput
from .go import resolve_go
from .jvm import resolve_java
from .node import resolve_node
from .python import resolve_python


# Runtime family -> resolver. Register new languages here.
RESOLVERS: dict[str, Callable[[ResolverInput], ResolverOutput]] = {
    "python": resolve_python,
    "node": resolve_node,
    "java": resolve_java,
    "go": resolve_go,
}

__all__ = ["RESOLVERS", "ResolverInput", "ResolverOutput"]
