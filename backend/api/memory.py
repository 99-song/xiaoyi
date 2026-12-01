import asyncio

import httpx
from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field


class MemorySearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=4096)


def create_memory_router(auth_manager, memory_store, auth_dependencies):
    router = APIRouter(tags=['长期记忆'])

    async def search(user_id, payload):
        if not payload.query.strip():
            raise HTTPException(400, '检索内容不能为空')
        if memory_store is None:
            raise HTTPException(503, '长期记忆功能未启用')
        try:
            matches = await asyncio.wait_for(memory_store.search(user_id, payload.query), timeout=10)
            pending = await asyncio.to_thread(memory_store.sessions.pending_memory_count)
            return {'matches': matches, 'pending_sync': pending}
        except (httpx.HTTPError, RuntimeError, asyncio.TimeoutError) as exc:
            logger.warning(f'[MEMORY] 检索失败: {type(exc).__name__}')
            raise HTTPException(503, '长期记忆服务暂不可用，请稍后重试') from exc

    @router.post('/api/memories/search')
    async def own_memory(payload: MemorySearchRequest, user: dict = Depends(auth_dependencies.require_chat_user)):
        return await search(user['id'], payload)

    class UpdateRequest(BaseModel):
        content: str = Field(..., min_length=1, max_length=2000)
        category: str

    @router.get('/api/memories')
    async def list_memories(category: str = None, user: dict = Depends(auth_dependencies.require_chat_user)):
        if memory_store is None:
            raise HTTPException(503, '长期记忆未启用')
        return {'memories': memory_store.list(user['id'], category)}

    @router.patch('/api/memories/{memory_id}')
    async def update_memory(memory_id: str, payload: UpdateRequest, user: dict = Depends(auth_dependencies.require_chat_user)):
        if memory_store is None:
            raise HTTPException(503, '长期记忆未启用')
        try:
            found = memory_store.mutate(user['id'], memory_id, payload.content, payload.category)
        except (ValueError, __import__('sqlite3').IntegrityError) as exc:
            raise HTTPException(400, '内容无效或与已有记忆重复') from exc
        if not found:
            raise HTTPException(404, '记忆不存在')
        return {'message':'记忆已更新，向量将在后台更新'}

    @router.delete('/api/memories/{memory_id}')
    async def delete_memory(memory_id: str, user: dict = Depends(auth_dependencies.require_chat_user)):
        if memory_store is None or not memory_store.mutate(user['id'], memory_id):
            raise HTTPException(404, '记忆不存在')
        return {'message':'记忆已删除'}

    @router.delete('/api/memories')
    async def clear_memories(user: dict = Depends(auth_dependencies.require_chat_user)):
        if memory_store is None:
            raise HTTPException(503, '长期记忆未启用')
        memory_store.mutate(user['id'], clear=True)
        return {'message':'个人长期记忆已清空'}

    return router
