"""DT-OCR public API. No model, GPU or server is loaded at import time."""

__version__ = "1.0.0"
__all__ = ["DTOCR", "HPSClient", "DTOCRConfig", "Document", "Page", "Block"]


def __getattr__(name):
    if name == "HPSClient":
        from dtocr_speed.client import HPSClient

        return HPSClient
    if name == "DTOCR":
        from .client import DTOCR

        return DTOCR
    if name == "DTOCRConfig":
        from .config import DTOCRConfig

        return DTOCRConfig
    if name in {"Document", "Page", "Block"}:
        from . import schema

        return getattr(schema, name)
    raise AttributeError(name)
