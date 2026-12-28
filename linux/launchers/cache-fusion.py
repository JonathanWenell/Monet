"""Prepare source-checked X11 modules for Fusion's isolated Python helper."""
import importlib.util
from pathlib import Path
import py_compile
import sys


def prepare(directory):
    # Atomic checkouts reset source timestamps. Keep the RPMs intact and
    # give only Monet's own worker a cache independent of those timestamps.
    spec = importlib.util.find_spec("Xlib")
    if not spec or not spec.origin or not spec.submodule_search_locations:
        return  # Portable installs can lack python-xlib.
    sources = sorted(Path(spec.origin).parent.rglob("*.py"))
    six = importlib.util.find_spec("six")
    if six and six.origin and six.origin.endswith(".py"):
        sources.append(Path(six.origin))
    prefix = directory / "__pycache__" / "window" / sys.implementation.cache_tag
    for source in sources:
        if source.is_symlink() or not source.is_file():
            continue
        # Match Python's pycache_prefix layout without loading anything
        # from the destination while installing.
        name = Path(importlib.util.cache_from_source(str(source))).name
        dest = prefix / source.parent.relative_to(source.anchor) / name
        py_compile.compile(str(source), cfile=str(dest), doraise=True,
                           invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]))
