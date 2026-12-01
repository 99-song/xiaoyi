"""Local Qwen3 embedding endpoint; documents and queries use distinct input formats."""
import asyncio
import os
import threading
from contextlib import asynccontextmanager
from typing import Literal

import torch
import torch.nn.functional as F
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from transformers import AutoModel, AutoTokenizer

MODEL_NAME = 'Qwen3-Embedding-4B'
DIMENSION = 2560
QUERY_INSTRUCTION = 'Given a conversation query, retrieve relevant past user statements that help answer the current query.'


def last_token_pool(last_hidden_states, attention_mask):
    if bool((attention_mask[:, -1].sum() == attention_mask.shape[0]).item()):
        return last_hidden_states[:, -1]
    sequence_lengths = attention_mask.sum(dim=1) - 1
    return last_hidden_states[torch.arange(last_hidden_states.shape[0], device=last_hidden_states.device), sequence_lengths]


class EmbeddingRequest(BaseModel):
    texts: list[str] = Field(..., min_length=1, max_length=16)
    mode: Literal['query', 'document'] = 'document'


class QwenEmbedding:
    def __init__(self):
        path = os.getenv('EMBEDDING_MODEL_PATH', '/app/model/Qwen3-Embedding-4B')
        if not torch.cuda.is_available():
            raise RuntimeError('Embedding service requires its configured CUDA GPU')
        self.tokenizer = AutoTokenizer.from_pretrained(path, padding_side='left', local_files_only=True)
        self.model = AutoModel.from_pretrained(
            path, torch_dtype=torch.bfloat16, attn_implementation='sdpa', local_files_only=True,
        ).to('cuda:0').eval()
        if self.model.config.hidden_size != DIMENSION:
            raise RuntimeError('Unexpected embedding model dimension')
        self.max_length = int(os.getenv('EMBEDDING_MAX_LENGTH', '8192'))
        self.batch_size = int(os.getenv('EMBEDDING_BATCH_SIZE', '2'))
        if not 1 <= self.batch_size <= 16 or not 1 <= self.max_length <= 8192:
            raise ValueError('Invalid embedding batch size or context length')
        self.lock = threading.Lock()

    def encode(self, texts, mode):
        if mode == 'query':
            texts = [f'Instruct: {QUERY_INSTRUCTION}\nQuery:{text}' for text in texts]
        vectors = []
        with self.lock, torch.inference_mode():
            for start in range(0, len(texts), self.batch_size):
                inputs = self.tokenizer(texts[start:start + self.batch_size], padding=True,
                                        truncation=True, max_length=self.max_length, return_tensors='pt').to(self.model.device)
                outputs = self.model(**inputs, use_cache=False)
                pooled = last_token_pool(outputs.last_hidden_state, inputs['attention_mask'])
                vectors.extend(F.normalize(pooled.float(), p=2, dim=1).cpu().tolist())
        return vectors


def create_app():
    @asynccontextmanager
    async def lifespan(app):
        app.state.encoder = await asyncio.to_thread(QwenEmbedding)
        yield

    app = FastAPI(title='Qwen3 Embedding API', lifespan=lifespan)

    @app.get('/health')
    def health():
        return {'status': 'ready', 'model': MODEL_NAME, 'dimension': DIMENSION}

    @app.post('/embed')
    def embed(payload: EmbeddingRequest):
        if any(not text.strip() or len(text) > 32768 for text in payload.texts):
            raise HTTPException(400, '文本不能为空且每条不能超过 32768 个字符')
        try:
            vectors = app.state.encoder.encode(payload.texts, payload.mode)
        except torch.cuda.OutOfMemoryError as exc:
            torch.cuda.empty_cache()
            raise HTTPException(503, '向量化显存不足，请减小请求长度后重试') from exc
        return {'model': MODEL_NAME, 'dimension': DIMENSION, 'embeddings': vectors}

    return app


app = create_app()

if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=8005)
