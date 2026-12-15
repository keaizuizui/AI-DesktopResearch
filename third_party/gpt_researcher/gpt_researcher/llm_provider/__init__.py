"""LLM provider exports; optional image providers load only on access."""

from .generic import GenericLLMProvider

__all__ = [
    "GenericLLMProvider",
    "ImageGeneratorProvider",
]


def __getattr__(name):
    if name == "ImageGeneratorProvider":
        from .image import ImageGeneratorProvider
        return ImageGeneratorProvider
    raise AttributeError(name)
