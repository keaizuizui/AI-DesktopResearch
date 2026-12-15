"""Scraper classes loaded on demand; ``Scraper`` remains a compatible export."""

__all__ = [
    "BeautifulSoupScraper",
    "WebBaseLoaderScraper",
    "ArxivScraper",
    "PdfPlumberScraper",
    "BrowserScraper",
    "NoDriverScraper",
    "Scraper",
    "FireCrawl",
]

_MODULES = {
    "BeautifulSoupScraper": (".beautiful_soup.beautiful_soup", "BeautifulSoupScraper"),
    "WebBaseLoaderScraper": (".web_base_loader.web_base_loader", "WebBaseLoaderScraper"),
    "ArxivScraper": (".arxiv.arxiv", "ArxivScraper"),
    "PdfPlumberScraper": (".pdfplumber.pdfplumber", "PdfPlumberScraper"),
    "BrowserScraper": (".browser.browser", "BrowserScraper"),
    "NoDriverScraper": (".browser.nodriver_scraper", "NoDriverScraper"),
    "FireCrawl": (".firecrawl.firecrawl", "FireCrawl"),
    "Scraper": (".scraper", "Scraper"),
}


def __getattr__(name):
    target = _MODULES.get(name)
    if target is None:
        raise AttributeError(name)
    from importlib import import_module
    module_name, class_name = target
    value = getattr(import_module(module_name, __name__), class_name)
    globals()[name] = value
    return value
