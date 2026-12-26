"""The SDK's version, read from its installed distribution: pyproject.toml is its one source."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("suprsonic")
except PackageNotFoundError:  # a source checkout that was never installed
    __version__ = "0.0.0"
