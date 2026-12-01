"""Bounded semantic evidence for reports; SQLite supplies the actual statements."""
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from loguru import logger
from companion.service import PRIVATE
from memory.curated import SENSITIVE

QUERIES = {
    'profile': (
        '用户对新事物的态度、兴趣、做事安排与习惯',
        '用户分享和倾听的方式、与家人朋友相处、处理分歧',
        '用户面对烦心事和压力时的表达与调整方式',
    ),
    'family': (
        '用户最近明确说到的日常生活、散步、兴趣和活动',
        '用户最近关心的家常小事、与家人朋友的往来',
    ),
    'state': (
        '最近让用户开心、轻松、满足的具体生活经历',
        '最近让用户担忧、烦躁、难过的事情及用户明确感受',
        '用户心情变化的具体原因，以及让自己放松的办法',
    ),
}
TZ = ZoneInfo('Asia/Shanghai')


async def report_evidence(memory_store, user_id, rows, kind, limit=12, now=None):
    if memory_store is None or not rows:
        return []
    now = now or datetime.now(TZ)
    allowed = {}
    for row in rows:
        if row.get('role', 'user') != 'user' or not row.get('content', '').strip():
            continue
        if PRIVATE.search(row['content']) or SENSITIVE.search(row['content']):
            continue
        if kind in ('state','family'):
            try:
                stamp = datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
            except (ValueError, AttributeError):
                continue
            stamp = stamp.replace(tzinfo=TZ) if stamp.tzinfo is None else stamp
            if not now-timedelta(days=7 if kind=='family' else 30) <= stamp <= now:
                continue
        allowed[row['id']] = row

    async def retrieve(query):
        try:
            return await memory_store.search(user_id, query)
        except (asyncio.CancelledError,):
            raise
        except Exception as exc:
            logger.warning(f'[REPORT RECALL] {kind} 检索暂不可用: {type(exc).__name__}')
            return []

    try:
        batches = await asyncio.wait_for(asyncio.gather(*(retrieve(query) for query in QUERIES[kind])), timeout=4)
    except asyncio.TimeoutError:
        logger.warning(f'[REPORT RECALL] {kind} 检索超时，继续使用原有对话')
        return []
    selected = {}
    # Round-robin across topics prevents one theme from taking the whole evidence budget.
    for index in range(max((len(batch) for batch in batches), default=0)):
        for batch in batches:
            if index >= len(batch):
                continue
            hit = batch[index]
            if not isinstance(hit, dict) or hit.get('user_id', user_id) != user_id:
                continue
            message_id = hit.get('message_id')
            if type(message_id) is not int or message_id not in allowed:
                continue
            evidence=dict(allowed[message_id])
            excerpt=hit.get('content')
            if isinstance(excerpt,str) and excerpt.strip() and excerpt in evidence['content']:
                evidence['retrieved_excerpt']=excerpt[:600]
            selected[message_id] = evidence
            if len(selected) >= limit:
                return list(selected.values())
    return list(selected.values())


def merge_profile_evidence(baseline, recalled, max_chars=400):
    if not recalled:
        return baseline
    # Keep the recent half and a spread of ordinary dialogue alongside semantic matches.
    maximum = len(baseline)
    recent = baseline[-max(1, maximum//2):]
    selected = {row['id']: row for row in recent}
    for row in recalled + baseline:
        if row['id'] in selected:
            if row.get('retrieved_excerpt'):selected[row['id']]={**selected[row['id']],'retrieved_excerpt':row['retrieved_excerpt']}
        elif len(selected)<maximum:
            selected[row['id']]={**row,'content':row['content'][:max_chars]}
    return sorted(selected.values(), key=lambda row: row['id'])
