from .detector import (
    extract_dependencies,
    analyze_dependencies
)

from .classifier import classify_dependencies

__all__ = [
    "extract_dependencies",
    "classify_dependencies",
    "analyze_dependencies"
]