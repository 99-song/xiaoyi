from datetime import datetime, timedelta
from typing import Literal, Optional
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from loguru import logger


def create_analytics_router(auth_manager, analytics, auth_dependencies):
    router = APIRouter(tags=["情绪统计"])

    async def statistics(
        user_id,
        start: Optional[datetime], end: Optional[datetime],
        interval: str, role: str,
    ):
        tz = ZoneInfo("Asia/Shanghai")
        end = end or datetime.now(tz)
        if end.tzinfo is None:
            end = end.replace(tzinfo=tz)
        start = start or end - timedelta(days=7)
        if start.tzinfo is None:
            start = start.replace(tzinfo=tz)
        if start >= end or end - start > timedelta(days=366):
            raise HTTPException(400, "时间范围必须大于零且不超过 366 天")
        if interval == "hour" and end - start > timedelta(days=31):
            raise HTTPException(400, "按小时统计的时间范围不能超过 31 天")
        try:
            return await analytics.statistics(user_id, start, end, interval, role)
        except (httpx.HTTPError, RuntimeError) as exc:
            logger.warning(f"[EMOTION] ES 统计查询失败: {exc}")
            raise HTTPException(503, "情绪统计服务暂不可用，请稍后重试") from exc

    @router.get("/api/emotions/statistics")
    async def own_statistics(
        start: Optional[datetime] = Query(None), end: Optional[datetime] = Query(None),
        interval: Literal["hour", "day", "week", "month"] = "day",
        user: dict = Depends(auth_dependencies.require_chat_user),
    ):
        return await statistics(user["id"], start, end, interval, "user")

    @router.post('/admin/emotions/rebuild')
    async def rebuild(admin: dict = Depends(auth_dependencies.require_admin)):
        import sqlite3
        with sqlite3.connect(analytics.sessions.db_path) as conn:
            conn.execute('INSERT INTO emotion_outbox (message_id) SELECT id FROM messages WHERE 1 ON CONFLICT(message_id) DO UPDATE SET generation=generation+1')
        return {'message': '已安排重建情绪索引'}

    return router
