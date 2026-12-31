"""Performing requests against the COUNTER API server."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .params import redact
from .spec import Operation

QUEUED_EXCEPTION = 1011


@dataclass
class FetchResult:
    url: str  # with secrets redacted
    status_code: int | None
    content_type: str | None
    headers: dict[str, str]
    body: bytes
    elapsed: float
    attempts: int
    error: str | None = None


def build_base_url(url: str, first_path: str = "/r51") -> str:
    """Normalise the base URL so that ``base + op.path`` is the endpoint URL.

    Accepts both ``https://host/prefix`` and ``https://host/prefix/r51``.
    """
    base = url.rstrip("/")
    prefix = "/" + first_path.strip("/").split("/", 1)[0]
    if base.endswith(prefix):
        base = base[: -len(prefix)]
    return base


def _is_queued(response: httpx.Response) -> bool:
    if response.status_code != 202:
        return False
    try:
        data = response.json()
    except ValueError:
        return True
    items = data if isinstance(data, list) else [data]
    return any(isinstance(i, dict) and i.get("Code") == QUEUED_EXCEPTION for i in items) or not items


class Client:
    def __init__(
        self,
        base_url: str,
        timeout: float = 60.0,
        retry_202: int = 3,
        retry_wait: float = 10.0,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        log: Callable[[str], None] | None = None,
    ):
        self.base_url = base_url
        self.retry_202 = retry_202
        self.retry_wait = retry_wait
        self.http = http or httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"Accept": "application/json", "User-Agent": "counter-openapi-check"},
        )
        self.sleep = sleep
        self.log = log or (lambda _msg: None)

    def close(self) -> None:
        self.http.close()

    def fetch(self, op: Operation, query: dict[str, str]) -> FetchResult:
        url = self.base_url + op.path
        shown_url = url + ("?" + urlencode(redact(query), safe="*|") if query else "")
        attempts = 0
        rate_limited_once = False
        start = time.monotonic()
        while True:
            attempts += 1
            try:
                response = self.http.request(op.method, url, params=query)
            except httpx.HTTPError as exc:
                return FetchResult(
                    url=shown_url,
                    status_code=None,
                    content_type=None,
                    headers={},
                    body=b"",
                    elapsed=time.monotonic() - start,
                    attempts=attempts,
                    error=f"{type(exc).__name__}: {exc}",
                )
            if _is_queued(response) and attempts <= self.retry_202:
                self.log(
                    f"{op.path}: report queued (202), retry {attempts}/{self.retry_202} "
                    f"in {self.retry_wait:g}s"
                )
                self.sleep(self.retry_wait)
                continue
            if response.status_code == 429 and not rate_limited_once:
                rate_limited_once = True
                wait = _retry_after(response, default=self.retry_wait)
                self.log(f"{op.path}: rate limited (429), retrying once in {wait:g}s")
                self.sleep(wait)
                continue
            return FetchResult(
                url=shown_url,
                status_code=response.status_code,
                content_type=response.headers.get("content-type"),
                headers=dict(response.headers),
                body=response.content,
                elapsed=time.monotonic() - start,
                attempts=attempts,
            )


def _retry_after(response: httpx.Response, default: float) -> float:
    value = response.headers.get("retry-after")
    try:
        return min(max(float(value), 0.0), 300.0) if value else default
    except ValueError:
        return default


def save_response(directory: Path, op: Operation, result: FetchResult) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stem = op.path.strip("/").replace("/", "_")
    body_path = directory / f"{stem}.json"
    body_path.write_bytes(result.body)
    meta = {
        "endpoint": op.path,
        "url": result.url,
        "status_code": result.status_code,
        "headers": result.headers,
        "attempts": result.attempts,
        "elapsed_seconds": round(result.elapsed, 3),
        "error": result.error,
    }
    (directory / f"{stem}.meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return body_path
