"""Renders PlantUML to SVG through a PlantUML server.

The local server (Docker, see infra/docker-compose.yml) is preferred. If it is
unreachable and the fallback is enabled, the public plantuml.com server is used.
Syntax errors come back as HTTP 400 with X-PlantUML-Diagram-Error(-Line) headers.
"""

from __future__ import annotations

import hashlib
import zlib
from collections import OrderedDict
from dataclasses import dataclass

import httpx

PUBLIC_SERVER = "https://www.plantuml.com/plantuml"
_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
_CACHE_SIZE = 256


@dataclass
class RenderResult:
    svg: str | None
    error: str | None = None
    error_line: int | None = None
    server: str = ""

    @property
    def ok(self) -> bool:
        return self.svg is not None and self.error is None


class PlantUMLRenderer:
    def __init__(self, url: str, public_fallback: bool = True):
        self.url = url
        self.public_fallback = public_fallback
        self._cache: OrderedDict[str, RenderResult] = OrderedDict()

    async def health(self) -> dict:
        try:
            async with httpx.AsyncClient(timeout=1.5) as client:
                response = await client.get(f"{self.url}/")
            local = response.status_code < 500
        except httpx.HTTPError:
            local = False
        return {"local": local, "url": self.url, "public_fallback": self.public_fallback}

    async def render(self, source: str) -> RenderResult:
        key = hashlib.sha256(source.encode()).hexdigest()
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]

        servers = [self.url] + ([PUBLIC_SERVER] if self.public_fallback else [])
        problem = "no server configured"
        async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=2)) as client:
            for base in servers:
                try:
                    if base == PUBLIC_SERVER:
                        response = await client.get(f"{base}/svg/{encode(source)}")
                    else:
                        response = await client.post(f"{base}/svg", content=source.encode())
                except httpx.HTTPError as e:
                    problem = f"{base} unreachable ({type(e).__name__})"
                    continue
                error = response.headers.get("X-PlantUML-Diagram-Error")
                is_svg = "svg" in response.headers.get("Content-Type", "")
                if response.status_code == 400 and is_svg and not error:
                    error = "PlantUML did not recognise the diagram"
                if response.status_code == 200 or error:
                    line = response.headers.get("X-PlantUML-Diagram-Error-Line")
                    result = RenderResult(
                        svg=response.text, error=error,
                        error_line=int(line) if line and line.isdigit() else None, server=base,
                    )
                    self._remember(key, result)
                    return result
                problem = f"{base} answered HTTP {response.status_code}"
        return RenderResult(svg=None, error=f"No PlantUML server available: {problem}")

    def _remember(self, key: str, result: RenderResult) -> None:
        self._cache[key] = result
        if len(self._cache) > _CACHE_SIZE:
            self._cache.popitem(last=False)


def encode(source: str) -> str:
    """PlantUML URL encoding: raw deflate, then PlantUML's base64 alphabet."""
    data = zlib.compress(source.encode("utf-8"))[2:-4]
    chars = []
    for i in range(0, len(data), 3):
        b1 = data[i]
        b2 = data[i + 1] if i + 1 < len(data) else 0
        b3 = data[i + 2] if i + 2 < len(data) else 0
        chars.append(_ALPHABET[b1 >> 2])
        chars.append(_ALPHABET[((b1 & 0x3) << 4) | (b2 >> 4)])
        chars.append(_ALPHABET[((b2 & 0xF) << 2) | (b3 >> 6)])
        chars.append(_ALPHABET[b3 & 0x3F])
    return "".join(chars)
