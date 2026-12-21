"""One module per protocol family. Add a provider here to enable it."""
from .vaxee import VaxeeProvider

PROVIDERS = (VaxeeProvider,)
