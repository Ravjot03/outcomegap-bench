"""Every request and raw response is appended to results/raw/*.jsonl.

A request already there is never sent again, so runs resume without repeat
charges, and the tables can be rebuilt from a fresh clone with no API key.
"""

import hashlib
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from outcomegap.config import PRICES
from outcomegap.runner.budget import Budget

RAW_DIR = Path("results/raw")


class CacheMiss(RuntimeError):
    pass


def cache_key(provider: str, request: dict, repeat: int) -> str:
    blob = json.dumps([provider, request, repeat], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest()


def cost_of(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1e6


def send_anthropic() -> Callable[[dict], dict]:
    import anthropic

    client = anthropic.Anthropic(max_retries=6)

    def send(request: dict) -> dict:
        return client.messages.create(**request).model_dump(mode="json")

    return send


def send_openrouter() -> Callable[[dict], dict]:
    import httpx

    client = httpx.Client(timeout=120, headers={
        "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})

    def send(request: dict) -> dict:
        for attempt in range(6):
            r = client.post("https://openrouter.ai/api/v1/decisions", json=request)
            if r.status_code != 429 and r.status_code < 500:
                break
            time.sleep(2 ** attempt)
        if r.is_error:
            raise RuntimeError(f"OpenRouter {r.status_code}: {r.text[:500]}")
        return r.json()

    return send


class Caller:
    def __init__(self, directory: Path = RAW_DIR, budget: Budget | None = None,
                 senders: dict[str, Callable] | None = None, offline: bool = False):
        self.directory, self.offline = Path(directory), offline
        self.records: dict[str, dict] = {}
        paid = 0.0  # over every line, so a request once sent twice still counts twice
        for path in sorted(self.directory.glob("*.jsonl")):
            for line in path.read_text().splitlines():
                record = json.loads(line)
                self.records[record["key"]] = record
                paid += record["cost_usd"]
        self.budget = budget or Budget(spent=paid)
        self._senders = dict(senders or {})
        self._lock = threading.Lock()
        self._in_flight: dict[str, threading.Lock] = {}

    def _sender(self, provider: str) -> Callable:
        with self._lock:
            if provider not in self._senders:
                factory = {"anthropic": send_anthropic, "openrouter": send_openrouter}[provider]
                self._senders[provider] = factory()
            return self._senders[provider]

    def call(self, provider: str, request: dict, repeat: int) -> dict[str, Any]:
        key = cache_key(provider, request, repeat)
        with self._lock:
            once = self._in_flight.setdefault(key, threading.Lock())
        with once:  # an identical parallel request waits, then reads the cache
            return self._call(key, provider, request, repeat)

    def _call(self, key: str, provider: str, request: dict, repeat: int) -> dict[str, Any]:
        if key in self.records:
            return self.records[key]
        if self.offline:
            raise CacheMiss(key)
        model = request["model"]
        # Worst case: ~3 characters per input token and the whole output budget.
        worst = cost_of(model, len(json.dumps(request)) // 3, request.get("max_tokens", 0))
        send = self._sender(provider)
        self.budget.reserve(worst)
        actual = 0.0
        try:
            started = time.perf_counter()
            response = send(request)
            latency = (time.perf_counter() - started) * 1000
            usage = response.get("usage") or {}
            input_tokens = usage.get("input_tokens") or usage.get("prompt_tokens") or 0
            output_tokens = usage.get("output_tokens") or usage.get("completion_tokens") or 0
            if provider == "openrouter":
                actual = float(usage.get("cost") or 0.0)
            else:
                actual = cost_of(model, input_tokens, output_tokens)
        finally:
            self.budget.settle(worst, actual)
        record = {
            "key": key, "provider": provider, "repeat": repeat,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "request": request, "response": response,
            "input_tokens": input_tokens, "output_tokens": output_tokens,
            "cost_usd": actual, "latency_ms": round(latency, 1),
        }
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            name = model.split("/")[-1]
            with (self.directory / f"{name}.jsonl").open("a") as f:
                f.write(json.dumps(record) + "\n")
            self.records[key] = record
        return record
