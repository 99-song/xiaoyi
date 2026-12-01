import httpx
from fastapi import APIRouter,Depends,HTTPException,Query
from loguru import logger


def create_profile_router(service,dependencies):
    router=APIRouter(tags=['对话印象'])
    def require_service():
        if service is None:raise HTTPException(503,'对话印象服务未启用')
    def authorize(user,session_id):
        require_service()
        try:service.require_session(user['id'],session_id)
        except LookupError as exc:raise HTTPException(404,'会话不存在') from exc
    @router.get('/api/profile')
    async def get_profile(session_id:str|None=Query(None,min_length=1,max_length=256),user:dict=Depends(dependencies.require_chat_user)):
        authorize(user,session_id);return service.read(user['id'],session_id)
    @router.post('/api/profile/analyze')
    async def analyze(session_id:str|None=Query(None,min_length=1,max_length=256),user:dict=Depends(dependencies.require_chat_user)):
        authorize(user,session_id)
        try:return await service.generate(user['id'],session_id)
        except LookupError as exc:raise HTTPException(404,'会话不存在') from exc
        except (httpx.HTTPError,RuntimeError,ValueError) as exc:
            logger.warning(f'[PROFILE] 分析失败: {type(exc).__name__}')
            raise HTTPException(503,'对话印象暂未整理完成，请稍后重试；已保存的报告仍可查看') from exc
    @router.delete('/api/profile')
    async def clear(session_id:str|None=Query(None,min_length=1,max_length=256),user:dict=Depends(dependencies.require_chat_user)):
        authorize(user,session_id);service.clear(user['id'],session_id);return {'message':'对话印象报告已清空'}
    return router
