import asyncio
import math
import re
import json
import sqlite3
from contextlib import suppress

import httpx
from loguru import logger

DIMENSION = 2560
MODEL_NAME = 'Qwen3-Embedding-4B'
COLLECTION_DESCRIPTION = 'xiaoyi user memory; Qwen3-Embedding-4B; last-token; normalized; chunks-1500-overlap-150; v1'


def split_text(text):
    return [text[start:start + 1500] for start in range(0, len(text), 1350) if text[start:start + 1500].strip()]


class MemoryStore:
    """Single-process consumer. Retrieved content is rechecked against SQLite ownership."""
    def __init__(self, sessions, milvus_url, embedding_url, collection, top_k=3, min_score=0.5,
                 milvus_transport=None, embedding_transport=None):
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,254}', collection):
            raise ValueError('Invalid Milvus collection name')
        if not 1 <= top_k <= 10 or not -1 <= min_score <= 1:
            raise ValueError('Invalid memory retrieval configuration')
        self.sessions = sessions
        self.collection = collection
        self.top_k = top_k
        self.min_score = min_score
        self.milvus = httpx.AsyncClient(base_url=milvus_url, timeout=30, trust_env=False, transport=milvus_transport)
        self.embedding = httpx.AsyncClient(base_url=embedding_url, timeout=60, trust_env=False, transport=embedding_transport)
        self.lock = asyncio.Lock()
        self.ready = False

    async def api(self, operation, payload=None):
        response = await self.milvus.post('/v2/vectordb/' + operation,
                                          json={'collectionName': self.collection, **(payload or {})})
        response.raise_for_status()
        result = response.json()
        if result.get('code') != 0:
            raise RuntimeError(f"Milvus {operation} failed: {result.get('message', result.get('code'))}")
        return result.get('data')

    async def initialize(self):
        health = await self.embedding.get('/health')
        health.raise_for_status()
        metadata = health.json()
        if metadata.get('dimension') != DIMENSION or metadata.get('model') != MODEL_NAME:
            raise RuntimeError('Embedding model/dimension does not match this memory collection')
        exists = await self.api('collections/has')
        if not exists['has']:
            await self.api('collections/create', {
                'description': COLLECTION_DESCRIPTION,
                'schema': {'autoID': False, 'enableDynamicField': False, 'fields': [
                    {'fieldName': 'id', 'dataType': 'VarChar', 'isPrimary': True, 'elementTypeParams': {'max_length': '64'}},
                    {'fieldName': 'user_id', 'dataType': 'Int64'},
                    {'fieldName': 'message_id', 'dataType': 'Int64'},
                    {'fieldName': 'session_id', 'dataType': 'VarChar', 'elementTypeParams': {'max_length': '256'}},
                    {'fieldName': 'chunk_index', 'dataType': 'Int64'},
                    {'fieldName': 'vector', 'dataType': 'FloatVector', 'elementTypeParams': {'dim': str(DIMENSION)}},
                ]},
                'indexParams': [{'fieldName': 'vector', 'indexName': 'vector_index', 'metricType': 'COSINE',
                                 'params': {'index_type': 'AUTOINDEX'}}],
                'params': {'consistencyLevel': 'Strong'},
            })
        description = await self.api('collections/describe')
        fields = {field['name']: field for field in description['fields']}
        vector = fields.get('vector', {})
        params = {p['key']: p['value'] for p in vector.get('params', [])}
        expected_types = {'id': 'VarChar', 'user_id': 'Int64', 'message_id': 'Int64', 'session_id': 'VarChar', 'chunk_index': 'Int64', 'vector': 'FloatVector'}
        if (description.get('description') != COLLECTION_DESCRIPTION
                or any(fields.get(name, {}).get('type') != kind for name, kind in expected_types.items())
                or int(params.get('dim', 0)) != DIMENSION):
            raise RuntimeError('Existing memory collection has an incompatible schema/model; no data was changed')
        await self.api('collections/load')
        self.ready = True
        logger.info(f'[MEMORY] Milvus collection ready: {self.collection}, dimension={DIMENSION}')

    async def embed(self, texts, mode):
        response = await self.embedding.post('/embed', json={'texts': texts, 'mode': mode})
        response.raise_for_status()
        data = response.json()
        vectors = data.get('embeddings', [])
        if data.get('dimension') != DIMENSION or data.get('model') != MODEL_NAME or len(vectors) != len(texts):
            raise RuntimeError('Invalid embedding response metadata')
        if any(len(vector) != DIMENSION or not all(math.isfinite(v) for v in vector) for vector in vectors):
            raise RuntimeError('Invalid embedding vector dimension/value')
        return vectors

    async def sync_once(self):
        async with self.lock:
            if not self.ready:
                await self.initialize()
            events = await asyncio.to_thread(self.sessions.pending_memories)
            for message_id, generation, source in events:
                # Delete before retry/upsert also clears obsolete chunks for this source.
                await self.api('entities/delete', {'filter': f'message_id == {int(message_id)}'})
                if source:
                    chunks = split_text(source['content'])
                    for start in range(0, len(chunks), 16):
                        vectors = await self.embed(chunks[start:start + 16], 'document')
                        rows = [{'id': f'{message_id}:{start + i}', 'message_id': message_id,
                                 'user_id': source['user_id'], 'session_id': source['session_id'],
                                 'chunk_index': start + i, 'vector': vector}
                                for i, vector in enumerate(vectors)]
                        await self.api('entities/upsert', {'data': rows})
                await asyncio.to_thread(self.sessions.acknowledge_memory, message_id, generation)
            return len(events)

    async def run(self):
        while True:
            try:
                count = await self.sync_once()
                await asyncio.sleep(0.1 if count == 10 else 2)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(f'[MEMORY] 同步失败，任务保留并稍后重试: {exc}')
                await asyncio.sleep(5)

    def recent_message_ids(self,user_id,session_id):
        if session_id is None:return set()
        with sqlite3.connect(self.sessions.db_path) as conn:
            rows=conn.execute("SELECT id,role FROM messages WHERE session_id=? AND EXISTS(SELECT 1 FROM session_owners s WHERE s.session_id=messages.session_id AND s.user_id=?) ORDER BY id DESC LIMIT ?",(session_id,user_id,self.sessions.max_history)).fetchall()
        return {row[0] for row in rows if row[1]=='user'}

    async def search(self, user_id, query, exclude_session_id=None, recent_session_id=None):
        if not self.ready:
            raise RuntimeError('Memory collection is not ready')
        vector = (await self.embed([query], 'query'))[0]
        recent_ids=self.recent_message_ids(user_id,recent_session_id)
        expression = f'user_id == {int(user_id)}'
        if recent_ids:expression+=' and message_id not in '+json.dumps(sorted(recent_ids))
        if exclude_session_id is not None:
            expression += ' and session_id != ' + json.dumps(exclude_session_id)
        results = await self.api('entities/search', {
            'data': [vector], 'annsField': 'vector', 'filter': expression,
            'limit': min(self.top_k * 5, 50), 'outputFields': ['message_id', 'user_id', 'chunk_index'],
            'searchParams': {'metricType': 'COSINE', 'params': {}}, 'consistencyLevel': 'Strong',
        })
        matches, seen = [], set()
        for hit in results:
            score = float(hit['distance'])
            message_id = int(hit['message_id'])
            chunk_index = int(hit['chunk_index'])
            if int(hit['user_id']) != int(user_id) or score < self.min_score or message_id in seen or message_id in recent_ids:
                continue
            source = await asyncio.to_thread(self.sessions.memory_source, message_id, user_id)
            if not source or source['session_id'] == exclude_session_id:
                continue
            chunks = split_text(source['content'])
            if not 0 <= chunk_index < len(chunks):
                continue
            seen.add(message_id)
            matches.append({'message_id': message_id, 'session_id': source['session_id'],
                            'created_at': source['created_at'], 'content': chunks[chunk_index], 'score': score})
            if len(matches) >= self.top_k:
                break
        return matches

    async def close(self, task):
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        await self.milvus.aclose()
        await self.embedding.aclose()
