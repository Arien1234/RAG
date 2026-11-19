from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx

from app.web.guard import ensure_public_url

USER_AGENT = "web-rag/0.1"
MAX_BYTES = 1_500_000
REDIRECTS = {301, 302, 303, 307, 308}


def fetch_html(url: str) -> tuple[str, str]:
    current = ensure_public_url(url)
    timeout = httpx.Timeout(15.0)
    with httpx.Client(timeout=timeout, follow_redirects=False, headers={"User-Agent": USER_AGENT}) as client:
        if not _robots_allow(client, current):
            raise ValueError("这个网站的 robots.txt 不允许采集该地址。可以把网页另存为 HTML 再上传。")
        for _ in range(4):
            current = ensure_public_url(current)
            response = client.get(current)
            if response.status_code in REDIRECTS:
                location = response.headers.get("location")
                if not location:
                    break
                current = urljoin(current, location)
                continue
            if response.status_code >= 400:
                raise ValueError(f"网页返回 {response.status_code}")
            content_type = response.headers.get("content-type", "")
            if content_type and not any(kind in content_type for kind in ("html", "xml", "text/plain")):
                raise ValueError("这不是网页正文，请上传文件而不是下载链接")
            raw = response.content
            if len(raw) > MAX_BYTES:
                raise ValueError("网页超过 1.5MB，没有整页入库")
            encoding = response.encoding or "utf-8"
            return raw.decode(encoding, errors="replace"), str(response.url)
    raise ValueError("网页跳转次数过多")


def _robots_allow(client: httpx.Client, url: str) -> bool:
    parsed = httpx.URL(url)
    robots_url = f"{parsed.scheme}://{parsed.host}/robots.txt"
    try:
        response = client.get(robots_url)
    except httpx.HTTPError:
        return True
    if response.status_code != 200 or not response.text.strip():
        return True
    parser = RobotFileParser()
    parser.parse(response.text.splitlines())
    return parser.can_fetch(USER_AGENT, url)
