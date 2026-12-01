"""Derived cross-conversation reports for explicitly authorized family members; no raw chat."""
import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from loguru import logger


def create_family_reports_router(family, profile_service, state_service, dependencies):
    def no_store(response: Response):
        response.headers['Cache-Control'] = 'no-store'

    router = APIRouter(dependencies=[Depends(no_store)], prefix='/api/family/parents/{parent_id}', tags=['家属交流报告'])

    def authorize(user, parent_id, token):
        current = dependencies.auth_manager.authenticate(token, refresh=False)
        if not current or current['id'] != user['id']:
            raise HTTPException(401, '登录已过期，请重新登录', headers={'WWW-Authenticate':'Bearer'})
        try:
            family.require_report_access(user['id'], parent_id)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    def profile_view(data):
        profile = data.get('profile')
        return {'scope':'user', 'profile': {'dimensions': profile.get('dimensions', {})} if profile else None,
                'updated_at': data.get('updated_at'), 'needs_update': data.get('needs_update', False), 'message_count': data.get('message_count', 0)}

    def state_view(data):
        analysis = data.get('analysis')
        if not analysis:
            return {'analysis': None}
        return {'needs_update': data.get('needs_update', False), 'analysis': {
            'scope':'user', 'updated_at': analysis['updated_at'],
            'report_fields': {key: analysis.get('report_fields', {}).get(key, '') for key in ('overview', 'distribution', 'dominant', 'trend', 'advice')},
            'statistics': {key: analysis['statistics'].get(key) for key in ('total', 'distribution', 'trend', 'interval', 'time_zone', 'source')},
        }}

    async def read_report(kind, user, parent_id, refresh, token):
        authorize(user, parent_id, token)
        service = profile_service if kind == 'profile' else state_service
        project = profile_view if kind == 'profile' else state_view
        saved_key = 'profile' if kind == 'profile' else 'analysis'
        try:
            if refresh:
                data = await profile_service.generate(parent_id) if kind == 'profile' else await state_service.refresh(parent_id, force=True)
            else:
                data = service.read(parent_id)
            authorize(user, parent_id, token)
            return project(data)
        except LookupError as exc:
            raise HTTPException(404, '家人不存在或绑定已解除') from exc
        except (httpx.HTTPError, ValueError, RuntimeError) as exc:
            logger.warning(f'[FAMILY REPORT] 更新暂不可用: {type(exc).__name__}')
            authorize(user, parent_id, token)
            try:
                saved = service.read(parent_id)
            except LookupError as missing:
                raise HTTPException(404, '家人不存在或绑定已解除') from missing
            if saved.get(saved_key):
                return {**project(saved), 'refresh_failed': True}
            raise HTTPException(503, '交流报告暂时无法更新，请稍后重试') from exc

    @router.get('/profile')
    async def profile(parent_id: int, user=Depends(dependencies.require_family), token=Depends(dependencies.get_token)):
        return await read_report('profile', user, parent_id, False, token)

    @router.post('/profile/analyze')
    async def analyze_profile(parent_id: int, user=Depends(dependencies.require_family), token=Depends(dependencies.get_token)):
        return await read_report('profile', user, parent_id, True, token)

    @router.get('/state')
    async def state(parent_id: int, user=Depends(dependencies.require_family), token=Depends(dependencies.get_token)):
        return await read_report('state', user, parent_id, False, token)

    @router.post('/state/refresh')
    async def refresh_state(parent_id: int, user=Depends(dependencies.require_family), token=Depends(dependencies.get_token)):
        return await read_report('state', user, parent_id, True, token)

    return router
