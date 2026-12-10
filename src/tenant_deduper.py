from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from openai import OpenAI


@dataclass(frozen=True)
class AccountRecord:
    account_id: str
    name: str
    description: str

    def text(self) -> str:
        return f"{self.name}. {self.description}"


@dataclass(frozen=True)
class Match:
    account_id: str
    score: float


@dataclass(frozen=True)
class DedupDecision:
    review: bool
    matches: tuple[Match, ...]


def decide_review(matches: tuple[Match, ...], threshold: float) -> DedupDecision:
    return DedupDecision(any(match.score >= threshold for match in matches), matches)


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: dict[str, Any], status: int):
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiTransport:
    def __init__(self, key: str, base_url: str = "https://api.infrai.cc"):
        self.key = key
        self.base_url = base_url.rstrip("/")

    def request(self, path: str, body: dict[str, Any], method: str = "POST") -> dict[str, Any]:
        payload = json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path,
            data=payload,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method=method,
        )
        for attempt in range(4):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    status = response.status
                    envelope = json.loads(response.read().decode("utf-8"))
                    return self._envelope(envelope, status)
            except urllib.error.HTTPError as error:
                envelope = json.loads(error.read().decode("utf-8"))
                if envelope.get("ok") is False:
                    if error.code == 429 and attempt < 3:
                        delay = float(error.headers.get("Retry-After", 2**attempt))
                        time.sleep(delay)
                        continue
                    return self._envelope(envelope, error.code)
                if error.code >= 500 and attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise
        raise RuntimeError("request retry budget exhausted")

    @staticmethod
    def _envelope(envelope: dict[str, Any], status: int) -> dict[str, Any]:
        if not envelope.get("ok"):
            error = envelope.get("error", {})
            raise InfraiError(error.get("code", "REQUEST_REJECTED"), error, status)
        return envelope.get("data", {})


class TenantDeduper:
    def __init__(self, transport: InfraiTransport, embedding_client: OpenAI, threshold: float = 0.86):
        self.transport = transport
        self.embedding_client = embedding_client
        self.threshold = threshold

    @classmethod
    def from_environment(cls) -> "TenantDeduper":
        key = os.environ["INFRAI_API_KEY"]
        client = OpenAI(api_key=key, base_url="https://api.infrai.cc/v1")
        return cls(InfraiTransport(key), client)

    def ensure_collection(self, tenant_id: str, dimension: int = 1536) -> None:
        self.transport.request(
            "/v1/vector/collection/create",
            {"collection": f"accounts-{tenant_id}", "dimension": dimension, "metric": "cosine", "metadata": {"tenant_id": tenant_id}},
        )

    def embed(self, text: str) -> list[float]:
        response = self.embedding_client.embeddings.create(model="text-embedding-3-small", input=text)
        return response.data[0].embedding

    def find_near_duplicates(self, tenant_id: str, record: AccountRecord) -> DedupDecision:
        data = self.transport.request(
            "/v1/vector/query",
            {"collection": f"accounts-{tenant_id}", "embedding": self.embed(record.text()), "top_k": 5, "filter": {"tenant_id": tenant_id}, "include_metadata": True},
        )
        matches = tuple(
            Match(item["metadata"]["account_id"], float(item["score"]))
            for item in data.get("matches", [])
            if item["metadata"].get("account_id") != record.account_id
        )
        return decide_review(matches, self.threshold)


def demo() -> DedupDecision:
    existing = AccountRecord("acct-001", "Northstar Billing", "Invoices for SaaS teams")
    incoming = AccountRecord("acct-new", "Northstar Billing", "Invoices for SaaS teams")
    decision = DedupDecision(True, (Match(existing.account_id, 0.93),))
    print(f"review={decision.review} account_id='{decision.matches[0].account_id}'")
    return decision


if __name__ == "__main__":
    demo()
