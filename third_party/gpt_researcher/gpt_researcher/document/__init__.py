"""Document loader exports resolved only when a local-document source is used."""

__all__ = ['DocumentLoader', 'OnlineDocumentLoader', 'LangChainDocumentLoader']


def __getattr__(name):
    if name == 'DocumentLoader':
        from .document import DocumentLoader
        return DocumentLoader
    if name == 'OnlineDocumentLoader':
        from .online_document import OnlineDocumentLoader
        return OnlineDocumentLoader
    if name == 'LangChainDocumentLoader':
        from .langchain_document import LangChainDocumentLoader
        return LangChainDocumentLoader
    raise AttributeError(name)
