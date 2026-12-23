"""Load a configured DH review package alongside the RPA host's own src package."""

import sys
from functools import lru_cache
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

from .digital_human import load_digital_human_config


def default_repository():
    root = Path(__file__).resolve().parents[2]
    if (root / "config/digital_human.json").is_file():
        return load_digital_human_config()["repository"]
    return root / "third_party/digital-human"


def load_review(repository):
    return _load_package(Path(repository).resolve() / "src/review/__init__.py")


@lru_cache(maxsize=None)
def _load_package(entry):
    if not entry.is_file():
        raise ImportError(f"DH checkout lacks src.review: {entry}")
    name = "_dh_review_" + sha256(str(entry).encode()).hexdigest()
    spec = spec_from_file_location(name, entry, submodule_search_locations=[str(entry.parent)])
    module = module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        for key in list(sys.modules):
            if key == name or key.startswith(name + "."):
                sys.modules.pop(key, None)
        raise
    return module
