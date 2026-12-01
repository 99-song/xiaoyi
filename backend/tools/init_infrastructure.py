"""Initialize infrastructure without installing SDKs or altering existing records.

Run from the project root (backend must be running):
    docker compose exec backend python -m tools.init_infrastructure
"""

import json
import os
import re
import socket
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler


EMOTION_PROPERTIES = {
    "record_id": {"type": "keyword"},
    "timestamp": {"type": "date"},
    "user_id": {"type": "long"},
    "session_id": {"type": "keyword"},
    "message_id": {"type": "long"},
    "role": {"type": "keyword"},
    "emotion": {"type": "keyword"},
    "text_emotion": {"type": "keyword"},
    "score": {"type": "float"},
    "confidence": {"type": "float"},
    "created_at": {"type": "date", "format": "strict_date_optional_time||epoch_millis"},
}


def request_json(method, url, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
    # These endpoints are on the private Compose network, never a system HTTP proxy.
    with build_opener(ProxyHandler({})).open(request, timeout=30) as response:
        body = response.read()
        return json.loads(body) if body else {}


def check_redis(url):
    parsed = urlsplit(url)
    with socket.create_connection((parsed.hostname, parsed.port or 6379), timeout=10) as connection:
        connection.sendall(b"*1\r\n$4\r\nPING\r\n")
        with connection.makefile("rb") as response:
            if response.readline() != b"+PONG\r\n":
                raise RuntimeError("Redis PING failed")
    print("Redis: PONG; no schema or test login token created.")


def init_elasticsearch(url, index):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,254}", index):
        raise ValueError("Invalid Elasticsearch index name")
    url = url.rstrip("/")
    try:
        request_json("GET", f"{url}/{index}")
    except HTTPError as error:
        if error.code != 404:
            raise
        request_json("PUT", f"{url}/{index}", {
            "settings": {"number_of_shards": 1, "number_of_replicas": 0},
            "mappings": {"dynamic": "strict", "properties": EMOTION_PROPERTIES},
        })
        print(f"Elasticsearch: created {index}.")
    else:
        print(f"Elasticsearch: {index} already exists; preserving data.")

    request_json("PUT", f"{url}/{index}/_mapping", {"properties": EMOTION_PROPERTIES})
    mapping = request_json("GET", f"{url}/{index}/_mapping")
    properties = mapping[index]["mappings"].get("properties", {})
    for field, expected in EMOTION_PROPERTIES.items():
        actual = dict(properties.get(field, {}))
        # Elasticsearch omits an explicitly configured format when it equals its default.
        if actual.get("type") == "date":
            actual.setdefault("format", "strict_date_optional_time||epoch_millis")
        if any(actual.get(key) != value for key, value in expected.items()):
            raise RuntimeError(f"Elasticsearch mapping mismatch: {field}; existing index was not modified")
    print("Elasticsearch: emotion mapping verified.")


def check_milvus(url):
    result = request_json("POST", f"{url.rstrip('/')}/v2/vectordb/collections/list", {"dbName": "default"})
    if result.get("code") != 0:
        raise RuntimeError(f"Milvus API failed: {result}")
    print(f"Milvus: connected; existing collections: {result.get('data', [])}.")
    print("Milvus: collection schemas are managed by the backend memory integration.")


def main():
    check_redis(os.getenv("REDIS_URL", "redis://redis:6379/0"))
    init_elasticsearch(
        os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200"),
        os.getenv("ELASTICSEARCH_EMOTION_INDEX", "xiaoyi-emotions-v1"),
    )
    check_milvus(os.getenv("MILVUS_URI", "http://milvus:19530"))
    print("Infrastructure initialization complete. No Milvus collection was created.")


if __name__ == "__main__":
    main()
