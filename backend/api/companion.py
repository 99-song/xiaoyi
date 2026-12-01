import asyncio
import json
import httpx

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Literal
from redis.exceptions import RedisError


class RemarkRequest(BaseModel):
    remark:str=Field(...,max_length=40)


class ContactRequest(BaseModel):
    kind: Literal['phone', 'video', 'visit', 'message']
    note: str = Field('', max_length=160)

    class Config:
        extra = 'forbid'


class FeedbackRequest(BaseModel):
    message_id: int = Field(..., gt=0)
    rating: str = Field(..., pattern='^(helpful|unhelpful)$')


def create_companion_router(companion, family, dependencies):
    router = APIRouter(tags=['陪伴与家庭'])

    @router.get('/api/companion/preferences')
    async def preferences(user=Depends(dependencies.require_chat_user)):
        return {'preferences': companion.preferences(user['id'])}

    @router.delete('/api/companion/preferences/{preference_id}')
    async def forget(preference_id: int, user=Depends(dependencies.require_chat_user)):
        if not companion.forget(user['id'], preference_id):
            raise HTTPException(404, '偏好不存在')
        return {'message': '已忘记这条偏好'}

    @router.get('/api/companion/latest')
    async def latest(session_id: str = Query(..., min_length=1, max_length=256), user=Depends(dependencies.require_chat_user)):
        try:
            return companion.latest(user['id'], session_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post('/api/companion/feedback')
    async def feedback(payload: FeedbackRequest, user=Depends(dependencies.require_chat_user)):
        try:
            companion.feedback(user['id'], payload.message_id, payload.rating)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        return {'message': '已记下，下次交流会参考你的反馈'}

    @router.get('/api/family/links')
    async def links(user=Depends(dependencies.get_current_user)):
        if user['is_admin']:
            raise HTTPException(403, '管理员不能建立家庭绑定')
        return {'links': family.links(user['id'], user.get('account_type', 'parent'))}

    @router.put('/api/family/links/{binding_id}/remark')
    async def update_remark(binding_id:int,payload:RemarkRequest,user=Depends(dependencies.require_family)):
        try:return family.update_remark(user['id'],binding_id,payload.remark)
        except LookupError as exc:raise HTTPException(404,str(exc)) from exc
        except ValueError as exc:raise HTTPException(400,str(exc)) from exc

    @router.post('/api/family/links/{binding_id}/contacts', status_code=201)
    async def add_contact(binding_id: int, payload: ContactRequest, user=Depends(dependencies.require_family)):
        try:
            return family.add_contact(user['id'], binding_id, payload.kind, payload.note)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.delete('/api/family/links/{binding_id}/contacts/{contact_id}')
    async def delete_contact(binding_id: int, contact_id: int, user=Depends(dependencies.require_family)):
        try:
            return family.delete_contact(user['id'], binding_id, contact_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    def authorize_updates(user,token,binding_id):
        current=dependencies.auth_manager.authenticate(token,refresh=False)
        if not current or current['id']!=user['id']:raise HTTPException(401,'登录已过期，请重新登录')
        try:
            with family.connect() as conn:return family.contact_binding(conn,user['id'],binding_id)['parent_id']
        except LookupError as exc:raise HTTPException(404,str(exc)) from exc
        except PermissionError as exc:raise HTTPException(403,str(exc)) from exc

    @router.get('/api/family/links/{binding_id}/updates')
    async def updates(binding_id:int,response:Response,before_id:int|None=Query(None,gt=0),limit:int=Query(10,ge=1,le=20),user=Depends(dependencies.require_family),token=Depends(dependencies.get_token)):
        response.headers['Cache-Control']='no-store'
        authorize_updates(user,token,binding_id)
        try:return family.updates(user['id'],binding_id,before_id,limit)
        except LookupError as exc:raise HTTPException(404,str(exc)) from exc
        except PermissionError as exc:raise HTTPException(403,str(exc)) from exc

    @router.post('/api/family/links/{binding_id}/updates/refresh')
    async def refresh_updates(binding_id:int,response:Response,user=Depends(dependencies.require_family),token=Depends(dependencies.get_token)):
        response.headers['Cache-Control']='no-store'
        parent=authorize_updates(user,token,binding_id)
        try:result=await family.refresh(parent,force=True)
        except (httpx.HTTPError,ValueError,RuntimeError):result={'updated':False,'refresh_failed':True,'message':'暂时无法整理，已保留之前的近况。'}
        if authorize_updates(user,token,binding_id)!=parent:raise HTTPException(404,'家人关系已变化')
        try:history=family.updates(user['id'],binding_id)
        except LookupError as exc:raise HTTPException(404,str(exc)) from exc
        except PermissionError as exc:raise HTTPException(403,str(exc)) from exc
        return {**(result or {}),**history}

    @router.get('/api/family/dashboard')
    async def dashboard(response: Response, user=Depends(dependencies.require_family)):
        response.headers['Cache-Control'] = 'no-store'
        return family.dashboard(user['id'])

    @router.get('/api/family/stream')
    async def stream(request: Request, token=Depends(dependencies.get_token), user=Depends(dependencies.require_family)):
        async def events():
            previous = None
            while not await request.is_disconnected():
                try:
                    current = await asyncio.to_thread(dependencies.auth_manager.authenticate, token, refresh=False)
                    if not current or current['is_admin'] or current.get('account_type') != 'family':
                        yield 'event: expired\ndata: {}\n\n'
                        return
                    data = await asyncio.to_thread(family.dashboard, current['id'])
                except (RedisError, PermissionError):
                    yield 'event: expired\ndata: {}\n\n'
                    return
                payload = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
                if payload != previous:
                    yield 'event: update\ndata: ' + payload + '\n\n'
                    previous = payload
                else:
                    yield ': heartbeat\n\n'
                await asyncio.sleep(3)
        return StreamingResponse(events(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    return router
