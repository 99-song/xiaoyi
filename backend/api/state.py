import httpx
from fastapi import APIRouter,Depends,HTTPException,Query
from pydantic import BaseModel,Field
from loguru import logger

def create_state_router(service,dependencies):
    router=APIRouter(tags=['心情回顾'])
    async def run(user,session_id,force):
        try:
            if not force:
                saved=service.read(user['id'],session_id)
                if saved['analysis']:return saved
            return await service.refresh(user['id'],session_id,force=force)
        except LookupError as exc:raise HTTPException(404,'会话不存在') from exc
        except (httpx.HTTPError,RuntimeError,ValueError) as exc:
            logger.warning(f'[STATE] 分析暂不可用: {type(exc).__name__}')
            try:saved=service.read(user['id'],session_id)
            except LookupError as missing:raise HTTPException(404,'会话不存在') from missing
            if saved['analysis']:return {**saved,'refresh_failed':True}
            raise HTTPException(503,'心情回顾暂时无法更新，请稍后重试') from exc
    @router.get('/api/emotions/state')
    async def get_state(session_id:str|None=Query(None,min_length=1,max_length=256),user:dict=Depends(dependencies.require_chat_user)):
        return await run(user,session_id,False)
    @router.post('/api/emotions/state/refresh')
    async def refresh(session_id:str|None=Query(None,min_length=1,max_length=256),user:dict=Depends(dependencies.require_chat_user)):
        return await run(user,session_id,True)
    class Settings(BaseModel):
        interval_seconds:int=Field(...,ge=60,le=604800)
    @router.get('/admin/analysis-settings')
    async def settings(admin:dict=Depends(dependencies.require_admin)):return service.settings()
    @router.put('/admin/analysis-settings')
    async def update(payload:Settings,admin:dict=Depends(dependencies.require_admin)):return service.configure(payload.interval_seconds)
    return router
