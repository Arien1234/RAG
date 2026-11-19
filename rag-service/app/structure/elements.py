from dataclasses import dataclass, field


@dataclass
class Element:
    type: str
    text: str
    level: int = 0
    page: int | None = None
    order: int = 0
    confidence: float = 1.0
    parser: str = ""
    parent_id: str | None = None
    element_id: str = ""
    section_path: list[str] = field(default_factory=list)


def section_label(path: list[str]) -> str | None:
    cleaned = [part.strip() for part in path if part and part.strip()]
    return " / ".join(cleaned) if cleaned else None
