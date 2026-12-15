"""Action exports resolved on demand to avoid importing every provider/report module."""

__all__ = [
    "get_retriever", "get_retrievers", "get_search_results",
    "plan_research_outline", "extract_json_with_regex", "scrape_urls",
    "write_conclusion", "summarize_url", "generate_draft_section_titles",
    "generate_report", "write_report_introduction", "extract_headers",
    "extract_sections", "table_of_contents", "add_references",
    "stream_output", "choose_agent",
]

_MODULES = {
    "get_retriever": (".retriever", "get_retriever"),
    "get_retrievers": (".retriever", "get_retrievers"),
    "get_search_results": (".query_processing", "get_search_results"),
    "plan_research_outline": (".query_processing", "plan_research_outline"),
    "extract_json_with_regex": (".agent_creator", "extract_json_with_regex"),
    "choose_agent": (".agent_creator", "choose_agent"),
    "scrape_urls": (".web_scraping", "scrape_urls"),
    "write_conclusion": (".report_generation", "write_conclusion"),
    "summarize_url": (".report_generation", "summarize_url"),
    "generate_draft_section_titles": (".report_generation", "generate_draft_section_titles"),
    "generate_report": (".report_generation", "generate_report"),
    "write_report_introduction": (".report_generation", "write_report_introduction"),
    "extract_headers": (".markdown_processing", "extract_headers"),
    "extract_sections": (".markdown_processing", "extract_sections"),
    "table_of_contents": (".markdown_processing", "table_of_contents"),
    "add_references": (".markdown_processing", "add_references"),
    "stream_output": (".utils", "stream_output"),
}


def __getattr__(name):
    target = _MODULES.get(name)
    if target is None:
        raise AttributeError(name)
    from importlib import import_module
    module_name, attr = target
    value = getattr(import_module(module_name, __name__), attr)
    globals()[name] = value
    return value
