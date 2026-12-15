"""Vector store wrapper is optional and imported only when a store is supplied."""

__all__ = ['VectorStoreWrapper']


def __getattr__(name):
    if name == 'VectorStoreWrapper':
        from .vector_store import VectorStoreWrapper
        return VectorStoreWrapper
    raise AttributeError(name)
