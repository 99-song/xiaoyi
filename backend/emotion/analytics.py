import asyncio
import os
from contextlib import suppress

import httpx
from loguru import logger


class EmotionAnalytics:
    """Single-process outbox consumer; SQLite remains the source of truth."""

    def __init__(self, session_manager, url, index, transport=None):
        self.sessions = session_manager
        self.index = index
        self.client = httpx.AsyncClient(base_url=url, timeout=10, trust_env=False, transport=transport)
        self.lock = asyncio.Lock()

    async def sync_once(self):
        async with self.lock:
            events = await asyncio.to_thread(self.sessions.pending_emotions)
            for message_id, generation, document in events:
                path = f"/{self.index}/_doc/{message_id}"
                if document is None or document.get('role') != 'user':
                    response = await self.client.delete(path)
                    if response.status_code != 404:
                        response.raise_for_status()
                else:
                    response = await self.client.put(path, json=document)
                    response.raise_for_status()
                await asyncio.to_thread(self.sessions.acknowledge_emotion, message_id, generation)
            return len(events)

    async def run(self):
        while True:
            try:
                count = await self.sync_once()
                await asyncio.sleep(0.1 if count == 100 else 2)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f"[EMOTION] ES 同步失败，任务保留并稍后重试: {exc}")
                await asyncio.sleep(5)

    async def close(self, task):
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await self.client.aclose()

    async def statistics(self, user_id, start, end, interval, role, session_id=None, source="voice"):
        field="text_emotion" if source=="text" else "emotion"
        filters = [
            {"term": {"user_id": user_id}},
            {"range": {"created_at": {"gte": start.isoformat(), "lt": end.isoformat()}}},
            {"exists": {"field": field}},
        ]
        if session_id is not None:
            filters.append({"term": {"session_id": session_id}})
        if role != "all":
            filters.append({"term": {"role": role}})
        response = await self.client.post(f"/{self.index}/_search", json={
            "size": 0, "track_total_hits": True,
            "query": {"bool": {"filter": filters, "must_not": [{"terms": {field: ["", "未知", "未明确"]}}]}},
            "aggs": {
                "quality": {"filters": {"filters": {
                    "unknown_emotion": {"term": {"emotion": "未知"}},
                    "low_confidence": {"range": {"confidence": {"lt": float(os.getenv("EMOTION_MIN_CONFIDENCE", "0.5"))}}},
                    "missing_confidence": {"bool": {"must_not": [{"exists": {"field": "confidence"}}]}}
                }}},
                "emotions": {"terms": {"field": field, "size": 100}},
                "trend": {
                    "date_histogram": {
                        "field": "created_at", "calendar_interval": interval,
                        "time_zone": "Asia/Shanghai", "min_doc_count": 0,
                        "extended_bounds": {"min": int(start.timestamp() * 1000), "max": int(end.timestamp() * 1000) - 1},
                    },
                    "aggs": {"emotions": {"terms": {"field": field, "size": 100}}},
                },
            },
        })
        response.raise_for_status()
        data = response.json()
        if data.get("timed_out") or data.get("_shards", {}).get("failed", 0):
            raise RuntimeError("Elasticsearch returned incomplete statistics")

        def distribution(buckets):
            return [{"emotion": bucket["key"], "count": bucket["doc_count"], "ratio": bucket["doc_count"] / max(1, data["hits"]["total"]["value"])} for bucket in buckets]

        return {
            "source":source,
            "quality": data["aggregations"].get("quality", {}).get("buckets", {}),
            "user_id": user_id, "role": role, "start": start.isoformat(), "end": end.isoformat(),
            "interval": interval, "time_zone": "Asia/Shanghai",
            "total": data["hits"]["total"]["value"],
            "distribution": distribution(data["aggregations"]["emotions"]["buckets"]),
            "trend": [
                {"time": bucket["key_as_string"], "count": bucket["doc_count"],
                 "distribution": distribution(bucket["emotions"]["buckets"])}
                for bucket in data["aggregations"]["trend"]["buckets"]
            ],
            "pending_sync": await asyncio.to_thread(self.sessions.pending_emotion_count),
        }
