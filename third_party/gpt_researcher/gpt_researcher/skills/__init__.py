"""Skill exports with lazy loading to keep service startup lightweight."""

__all__ = [
    'ResearchConductor',
    'ReportGenerator',
    'ContextManager',
    'BrowserManager',
    'SourceCurator',
    'ImageGenerator',
]

_MODULES = {
    'ContextManager': '.context_manager',
    'ResearchConductor': '.researcher',
    'ReportGenerator': '.writer',
    'BrowserManager': '.browser',
    'SourceCurator': '.curator',
    'ImageGenerator': '.image_generator',
}


def __getattr__(name):
    module_name = _MODULES.get(name)
    if module_name is None:
        raise AttributeError(name)
    from importlib import import_module
    value = getattr(import_module(module_name, __name__), name)
    globals()[name] = value
    return value
