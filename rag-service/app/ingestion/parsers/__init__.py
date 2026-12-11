"""Parser adapters — re-export current parsers until Phase 2 migration."""

from app.parsers import parse_file, recognize_url

__all__ = ["parse_file", "recognize_url"]
