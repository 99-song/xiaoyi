from api.avatars import create_avatar_router
from companion.groups import FamilyGroups, create_groups_router
from admin.scenario_prompts import ScenarioPrompts, create_scenario_prompts_router
import os
import asyncio
from contextlib import asynccontextmanager

import uvicorn
from redis import Redis
from redis.exceptions import RedisError
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from admin import AuthManager, create_admin_router
from admin.prompt_manager import PromptManager
from admin.voice_prompt_manager import VoicePromptManager
from api import ApiContext, AuthDependencies, create_api_router
from asr.asr import ASRService
from emotion.emotion import EmotionService
from emotion.analytics import EmotionAnalytics
from emotion.state import SessionEmotionState
from api.state import create_state_router
from api.analytics import create_analytics_router
from api.memory import create_memory_router
from memory.curated import CuratedMemory
from memory.profile import UserProfileService
from api.profile import create_profile_router
from companion.service import CompanionService
from companion.family import FamilyService
from api.companion import create_companion_router
from api.family_reports import create_family_reports_router
from llm.llm import LLMService
from llm.session import SessionManager
from tools.common import AppConfig, init_logger
from tools.init_infrastructure import init_elasticsearch
from tts.tts import TTSService


AUDIO_DIR = "./db_data/wavs"
DB_PATH = "./db_data/sessions.db"


def create_app() -> FastAPI:
    os.makedirs(AUDIO_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    init_logger()

    config = AppConfig()
    config.llm_url = os.getenv("LLM_URL", config.llm_url)
    session_manager = SessionManager(DB_PATH, AUDIO_DIR)
    redis_client = Redis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        socket_connect_timeout=3, socket_timeout=3, decode_responses=True,
    )
    auth_manager = AuthManager(
        DB_PATH, redis_client=redis_client,
        key_prefix=os.getenv("REDIS_KEY_PREFIX", "xiaoyi:auth:"),
        token_expire_minutes=int(os.getenv("AUTH_TOKEN_EXPIRE_MINUTES", "5")),
    )
    if auth_manager.token_expire_minutes <= 0:
        raise ValueError("AUTH_TOKEN_EXPIRE_MINUTES 必须大于零")
    es_url = os.getenv("ELASTICSEARCH_URL", "http://localhost:9200")
    es_index = os.getenv("ELASTICSEARCH_EMOTION_INDEX", "xiaoyi-emotions-v1")
    analytics = EmotionAnalytics(session_manager, es_url, es_index)
    scenario_prompts = ScenarioPrompts(DB_PATH)
    state_service = SessionEmotionState(analytics, config.llm_url, scenario_prompts)
    companion_service = CompanionService(session_manager)
    family_service = FamilyService(session_manager, analytics.client, config.llm_url, scenario_prompts)
    memory = None
    if os.getenv("MEMORY_ENABLED", "false").lower() == "true":
        memory = CuratedMemory(
            session_manager,
            os.getenv("MILVUS_URI", "http://milvus:19530"),
            os.getenv("EMBEDDING_URL", "http://embedding:8005"),
            os.getenv("MILVUS_COLLECTION", "xiaoyi_memory_qwen3_4b_2560_v1"),
            llm_url=config.llm_url,
            prompts=scenario_prompts,
            top_k=int(os.getenv("MEMORY_TOP_K", "5")),
            min_score=float(os.getenv("MEMORY_MIN_SCORE", "0.5")),
        )
    family_service.memory_store = memory
    state_service.memory_store = memory
    profile_service = UserProfileService(session_manager, analytics.client, config.llm_url, scenario_prompts, memory_store=memory)
    system_admin = auth_manager.ensure_system_admin()
    if system_admin["created"]:
        logger.warning(
            "[AUTH] 已初始化系统管理员，请登录后立即修改账号信息 | "
            f"account_number={system_admin['account_number']} | password={system_admin['initial_password']}"
        )

    prompt_manager = PromptManager(DB_PATH, "./llm/llm_prompt.jsonl")
    voice_prompt_manager = VoicePromptManager(DB_PATH, "./db_data/voice_prompts")
    asr_service = ASRService(config=config)
    tts_service = TTSService(config=config)
    emotion_service = EmotionService(config=config)
    llm_service = LLMService(
        session_manager, config=config, prompt_manager=prompt_manager, memory_store=memory, profile_service=profile_service, companion_service=companion_service, client=analytics.client, state_service=state_service
    )

    context = ApiContext(
        audio_dir=AUDIO_DIR,
        auth_manager=auth_manager,
        session_manager=session_manager,
        voice_prompt_manager=voice_prompt_manager,
        asr_service=asr_service,
        tts_service=tts_service,
        emotion_service=emotion_service,
        llm_service=llm_service,
        companion_service=companion_service,
    )
    auth_dependencies = AuthDependencies(auth_manager)
    companion_service.prompts = scenario_prompts
    family_groups = FamilyGroups(family_service)

    @asynccontextmanager
    async def lifespan(app):
        task = None
        memory_task = None
        state_task = None
        family_task = None
        try:
            await asyncio.to_thread(redis_client.ping)
            try:
                await asyncio.to_thread(init_elasticsearch, es_url, es_index)
            except Exception as exc:
                logger.warning(f"[EMOTION] ES 初始化失败，保留同步队列: {exc}")
            task = asyncio.create_task(analytics.run())
            state_task = asyncio.create_task(state_service.run())
            family_task = asyncio.create_task(family_service.run())
            if memory is not None:
                memory_task = asyncio.create_task(memory.run())
            yield
        finally:
            if family_task is not None:
                family_task.cancel()
                try:await family_task
                except asyncio.CancelledError:pass
            if state_task is not None:
                state_task.cancel()
                try:await state_task
                except asyncio.CancelledError:pass
            if memory is not None:
                await memory.close(memory_task)
            if task is not None:
                await analytics.close(task)
            else:
                await analytics.client.aclose()
            await asyncio.to_thread(redis_client.close)

    app = FastAPI(title="AI Assistant", description="AI 心灵引航员", lifespan=lifespan)
    app.state.config = config
    app.state.analytics = analytics
    app.state.companion = companion_service
    app.state.family = family_service
    app.include_router(create_companion_router(companion_service, family_service, auth_dependencies))
    app.include_router(create_avatar_router(auth_manager, auth_dependencies))
    app.include_router(create_groups_router(family_groups, auth_dependencies))
    app.include_router(create_scenario_prompts_router(scenario_prompts, auth_dependencies))
    app.include_router(create_family_reports_router(family_service, profile_service, state_service, auth_dependencies))
    app.include_router(create_state_router(state_service, auth_dependencies))
    app.state.memory = memory
    app.include_router(create_profile_router(profile_service, auth_dependencies))

    @app.get('/health', tags=['服务状态'])
    async def health():
        await asyncio.to_thread(redis_client.ping)
        return {'status':'ready'}

    @app.exception_handler(RedisError)
    async def redis_unavailable(request, exc):
        logger.error(f"[AUTH] Redis 服务不可用: {type(exc).__name__}")
        return JSONResponse(status_code=503, content={"detail": "登录认证服务暂不可用，请稍后重试"})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(create_api_router(context, auth_dependencies))
    app.include_router(create_analytics_router(auth_manager, analytics, auth_dependencies))
    app.include_router(create_memory_router(auth_manager, memory, auth_dependencies))
    app.include_router(
        create_admin_router(
            auth_manager,
            session_manager,
            prompt_manager,
            voice_prompt_manager,
            asr_service,
            config,
            auth_dependencies.require_admin,
        )
    )
    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=app.state.config.backend_port)
