"""One module per protocol family. Add a provider here to enable it."""
from .compx import CompxProvider
from .hyperx import HyperXProvider
from .razer import RazerProvider
from .vaxee import VaxeeProvider

PROVIDERS = (CompxProvider, RazerProvider, VaxeeProvider, HyperXProvider)
