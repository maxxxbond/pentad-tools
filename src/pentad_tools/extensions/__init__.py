"""Tools made by others. The format is docs/EXTENSIONS.md.

Nothing here is loaded for the host library: a desktop shell that imports
`pentad_tools.catalog` or `FileSession` sees the built-in operations only.
"""

from ..catalog import TOOLS


def refresh():
    """Put the extensions that are switched on into the catalog. Returns all that are installed."""
    from . import store
    from .manifest import ExtensionError, parse, read

    found = store.installed()
    for key in [key for key in TOOLS if "/" in key]:
        del TOOLS[key]
    for item in found:
        if item.on:
            TOOLS.update((tool.id, tool) for tool in item.extension.tools)
    # A chain may use other extensions. What it takes and makes is known once all are here.
    for item in found:
        if item.on and any("/" in name and not name.startswith(item.id + "/")
                           for tool in item.extension.tools for name, _ in tool.steps):
            try:
                item.extension = parse(read(item.folder))
                TOOLS.update((tool.id, tool) for tool in item.extension.tools)
            except ExtensionError as error:
                for tool in item.extension.tools:
                    TOOLS.pop(tool.id, None)
                item.on, item.error = False, str(error)
    return found
