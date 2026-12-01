"""Text-only GGUF runtime retaining the application's /chat protocol."""
import asyncio
from contextlib import asynccontextmanager
import glob
import json
import os
from pathlib import Path
import subprocess

import httpx
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field
import uvicorn


class ChatRequest(BaseModel):
    system_prompt: str = ''
    prompt: str = ''
    user_input: str
    user_emotion: str = ''
    history: list[dict[str, str]] = Field(default_factory=list)
    max_new_tokens: int | None = Field(None,ge=32,le=2048)
    thinking: bool = False


def build_messages(request, is_one=False):
    system='\n'.join(part for part in (request.system_prompt,request.prompt) if part)
    if request.user_emotion and request.user_emotion!='未知':
        system+='\n语音情绪线索：'+request.user_emotion+'。只作参考，以用户明确表达为准。'
    messages=[{'role':'system','content':system}] if system else []
    if not is_one:
        messages.extend({'role':m.get('role','user') if m.get('role') in ('user','assistant') else 'user','content':m.get('content','')} for m in request.history)
    messages.append({'role':'user','content':request.user_input})
    return messages


@asynccontextmanager
async def lifespan(app):
    model=os.getenv('LLM_MODEL_PATH','/app/model/gguf/Qwen3.8-27B-Q4_K_M.gguf')
    if not Path(model).is_file():raise RuntimeError('GGUF model file missing: '+model)
    runtime=Path(os.getenv('LLAMA_RUNTIME_DIR','/app/LLM/runtime'))
    env=os.environ.copy()
    libraries=[str(runtime)]+glob.glob('/usr/local/lib/python*/site-packages/nvidia/*/lib')
    env['LD_LIBRARY_PATH']=':'.join(libraries+[env.get('LD_LIBRARY_PATH','')])
    command=[str(runtime/'llama-server'),'-m',model,'--host','127.0.0.1','--port','8080','-ngl',os.getenv('LLM_GPU_LAYERS','99'),'-c',os.getenv('LLM_CONTEXT_SIZE','16384'),'-np','1','-t',os.getenv('LLM_CPU_THREADS','8'),'-b','512','-ub','128','--jinja','--chat-template-kwargs',json.dumps({'enable_thinking':False})]
    # No mmproj or media input: only the text transformer is loaded.
    process=subprocess.Popen(command,env=env)
    client=httpx.AsyncClient(base_url='http://127.0.0.1:8080',timeout=600,trust_env=False)
    try:
        for _ in range(600):
            if process.poll() is not None:raise RuntimeError('llama-server exited during model loading')
            try:
                if (await client.get('/health',timeout=2)).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(1)
        else:raise RuntimeError('GGUF model loading timed out')
        app.state.client=client
        yield
    finally:
        await client.aclose()
        process.terminate()
        try:await asyncio.to_thread(process.wait,timeout=20)
        except subprocess.TimeoutExpired:process.kill();await asyncio.to_thread(process.wait)


app=FastAPI(title='Qwen3.8-27B GGUF Text API',lifespan=lifespan)


@app.get('/health')
async def health():
    try:
        response=await app.state.client.get('/health',timeout=5)
        response.raise_for_status()
    except (httpx.HTTPError,AttributeError) as exc:raise HTTPException(503,'模型尚未就绪') from exc
    return {'status':'ok','model':'Qwen3.8-27B-Q4_K_M','mode':'text'}


@app.post('/chat')
async def chat(request:ChatRequest,is_one:bool=Query(False)):
    messages=build_messages(request,is_one)
    try:
        response=await app.state.client.post('/v1/chat/completions',json={'model':'local','messages':messages,'temperature':float(os.getenv('LLM_TEMPERATURE','0.7')),'top_p':0.8,'top_k':20,'max_tokens':request.max_new_tokens or 1024,'stream':False,'chat_template_kwargs':{'enable_thinking':request.thinking}})
        response.raise_for_status()
        message=response.json()['choices'][0]['message']
        content=message.get('content') or ''
        if not content.strip():raise ValueError('模型未返回正文')
        return {'status':'success','content':content,'thinking_content':message.get('reasoning_content') or '', 'history':messages+[{'role':'assistant','content':content}]}
    except (httpx.HTTPError,KeyError,IndexError,ValueError) as exc:
        raise HTTPException(502,'文本模型生成失败，请检查 LLM 服务日志') from exc


if __name__=='__main__':uvicorn.run(app,host='0.0.0.0',port=8001)
