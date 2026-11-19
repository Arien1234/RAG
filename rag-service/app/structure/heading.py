import re

CHAPTER = re.compile(r"^第[0-9０-９一二三四五六七八九十百千]+[章节篇部]")
SECTION = re.compile(r"^第[0-9０-９一二三四五六七八九十百千]+节")
NUMBERED = re.compile(r"^(\d+(?:\.\d+){0,5})(?:[\s、.．]|$)")
CN_ITEM = re.compile(r"^[一二三四五六七八九十]+、")
FORMULA = re.compile(r"^[\d\s.．,，()（）\[\]{}=+\-*/×÷%]+$")


def style_level(style_name: str) -> int | None:
    name = style_name.strip().lower().replace("　", " ")
    if name in {"title", "标题"}:
        return 1
    for level in range(1, 7):
        if name in {f"heading {level}", f"标题 {level}"}:
            return level
    return None


def heading_level(text: str) -> int | None:
    line = " ".join(text.split())
    if not line or len(line) > 80 or FORMULA.match(line):
        return None
    if SECTION.match(line):
        return 2
    if CHAPTER.match(line):
        return 1
    numbered = NUMBERED.match(line)
    if numbered and len(line) > len(numbered.group(1)):
        return min(numbered.group(1).count(".") + 1, 6)
    if CN_ITEM.match(line):
        return 1
    return None


def font_level(size: float, body_size: float) -> int:
    if body_size <= 0:
        return 2
    if size >= body_size * 1.45:
        return 1
    if size >= body_size * 1.2:
        return 2
    return 3
