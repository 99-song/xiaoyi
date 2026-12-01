from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
import re
from pydantic import BaseModel, Field


class DisplayNameRequest(BaseModel):
    display_name: str = Field(...,max_length=40)
    class Config:
        extra='forbid'


class PasswordChangeRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)

    class Config:
        extra = 'forbid'


class AuthRequest(BaseModel):
    username: str = Field("", max_length=50)
    account_number: str = Field("",max_length=10)
    password: str = Field(..., max_length=128)


def create_auth_router(auth_manager, auth_dependencies) -> APIRouter:
    router = APIRouter(prefix="/auth", tags=["认证"])

    @router.post("/login")
    async def login(payload: AuthRequest, request: Request):
        number=payload.account_number or payload.username
        if not re.fullmatch(r'[0-9]{10}',number):raise HTTPException(400,'请输入10位数字账号')
        result = auth_manager.login(number, payload.password, strict_account=True)
        if not result:
            logger.warning(
                f"[AUTH] 登录失败 | account={number} | "
                f"ip={request.client.host if request.client else 'unknown'} | reason=账号或密码错误"
            )
            raise HTTPException(status_code=401, detail="账号或密码错误")
        logger.info(
            f"[AUTH] 登录成功 | username={result['user']['username']} | "
            f"user_id={result['user']['id']} | "
            f"role={'admin' if result['user']['is_admin'] else 'user'} | "
            f"ip={request.client.host if request.client else 'unknown'}"
        )
        return result

    @router.post("/logout")
    async def logout(
        request: Request,
        token: str = Depends(auth_dependencies.get_token),
        user: dict = Depends(auth_dependencies.get_current_user),
    ):
        auth_manager.logout(token)
        logger.info(
            f"[AUTH] 退出登录 | username={user['username']} | user_id={user['id']} | "
            f"ip={request.client.host if request.client else 'unknown'}"
        )
        return {"message": "已退出登录"}

    @router.get("/me")
    async def auth_me(user: dict = Depends(auth_dependencies.get_current_user)):
        return {"user": user, "expires_in": auth_manager.token_expire_minutes * 60}

    @router.put('/me/profile')
    async def update_profile(payload:DisplayNameRequest,user:dict=Depends(auth_dependencies.get_current_user)):
        try:name=auth_manager.update_display_name(user['id'],payload.display_name)
        except ValueError as exc:raise HTTPException(400,str(exc)) from exc
        return {'user':{**user,'display_name':name,'username':name or user['username']}}

    @router.put('/me/password')
    async def change_password(payload: PasswordChangeRequest, user: dict = Depends(auth_dependencies.get_current_user)):
        try:
            auth_manager.change_password(user['id'], payload.current_password, payload.new_password)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        except LookupError as exc:
            raise HTTPException(401, '登录已过期，请重新登录') from exc
        return {'message': '密码已修改，请重新登录', 'reauthenticate': True}

    return router
