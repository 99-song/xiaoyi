"""Conservative, source-grounded preferences; no extra model request."""
import re
import unicodedata

KINDS = ('address', 'communication', 'interest', 'boundary')
TEMPORARY = re.compile(r'今天|今晚|这会儿|这两天|这几天|这阵子|待会|一会儿|此刻|现在|暂时|这次|刚才|刚刚|先别|先不要|等会|明天|昨天|以前|过去|曾经|那时候')
LASTING = re.compile(r'以后|平时|一直|每次|总是|从今|长期|别老|别总|别再|不要总|不要老')
THIRD_PERSON = re.compile(r'(?:我(?:的)?(?:妈|爸|母亲|父亲|女儿|儿子|爱人|老伴|朋友|同事|孙子|孙女)|他|她|朋友|同事).{0,8}(?:喜欢|不爱|讨厌|希望|习惯|说|叫)')
QUOTED = re.compile(r'[“”「」『』"：:]|(?:别人|朋友|同事|家人|妈妈|爸爸|母亲|父亲|他|她)说')
PRIVATE_PREFERENCE = re.compile(r'投资|理财|股票|基金|保险|财务|借钱|贷款|收入|存款|健康|药物|病情|宗教|政治')
STYLE = (
    ('pace', re.compile(r'(?:说|讲|聊|语速|说话).{0,6}(?:慢|快)|(?:慢|快).{0,4}(?:说|讲|聊)|慢慢聊')),
    ('verbosity', re.compile(r'简短|简单点|说重点|(?:回答|回复).{0,4}(?:长|短)|(?:别|不要).{0,3}太长|短(?:一)?点|长(?:一)?点|详细|啰嗦|长篇|少说|多说|别说那么多')),
    ('questions', re.compile(r'问答|一问一答|提问|追问|问我|问问题|(?:别|不要)(?:老|总|再|一直)?.{0,2}问|问.{0,3}(?:那么多|太多)|问题.{0,4}(?:少|多)|(?:多|先)听我说')),
    ('advice', re.compile(r'建议|说教|讲道理|安排我')),
    ('tone', re.compile(r'语气|温柔|温和|耐心|幽默|笑话|严肃|轻松.{0,3}聊')),
    ('language', re.compile(r'普通话|方言|粤语|四川话|上海话|英语|中文')),
)
INTENT = re.compile(r'喜欢|不爱|希望|习惯|讨厌|不喜欢|别|不要|请|能不能|可以|一点|点儿|点吧|记住|麻烦|劳驾|短些|长些|少问|多问|少提问|多提问|说慢|说快|慢点|快点')


def normalize(text):
    text = unicodedata.normalize('NFKC', text).lower()
    text = re.sub(r'[\s，,。.!！?？；;“”"\'：:]', '', text)
    return re.sub(r'^(?:我|本人)(?:很|挺|比较|特别|还是|依然|仍然)?', '', text)


def clauses(text):
    return [part.strip() for part in re.split(r'[，,。.!！?？；;\n]', text) if part.strip()]


def classify(quote, source, private_pattern):
    if not isinstance(quote, str) or not 2 <= len(quote.strip()) <= 200 or quote not in source:
        return None
    quote = quote.strip()
    # Use the complete clause to prevent a sliced model quote from hiding its subject/time.
    containing = next((part for part in clauses(source) if quote in part), None)
    if not containing or private_pattern.search(containing) or PRIVATE_PREFERENCE.search(containing):
        return None
    if THIRD_PERSON.search(containing) or QUOTED.search(containing):
        return None
    if re.search(r'忘记|忘掉|别记|不用记|不要记|不必记|清空',containing):
        return None
    if TEMPORARY.search(containing) and not re.search(r'现在.*(?:不喜欢|不爱|讨厌).*了|以后|从今',containing):
        return None
    if re.search(r'如果|假如|要是|比如|例如|举例|假设|是不是|是否|难道|你觉得|你认为|猜猜|你知道|你还记得|你喜欢|你希望|你习惯|你讨厌', containing):
        return None
    address = re.search(r'(?:叫我|称呼我)([^，,。！？!?；;\n]{1,16})', quote)
    if address:
        name = re.sub(r'(?:就好|就行|吧|好吗|可以吗|吗)$', '', address[1]).strip()
        if not name or re.search(r'\d|[<>]|什么|怎么|哪个',name):
            return None
        if re.search(r'不要|别叫|别再叫|不喜欢|不想|别', quote[:address.start()+2]):
            return {'kind':'boundary','quote':quote,'slot':'address_avoid:'+normalize(name),'canonical':normalize(quote)}
        return {'kind':'address', 'quote':quote, 'slot':'address', 'canonical':normalize('叫我'+name)}
    for slot, pattern in STYLE:
        if pattern.search(quote) and (INTENT.search(quote) or re.search(r'^(?:说|讲|聊|语速|说话).*(?:慢|快|简短)', quote)):
            value=normalize(quote)
            if slot=='pace':value=('avoid-' if re.search(r'不喜欢|不爱|讨厌|不要|别',quote) else '')+('slow' if '慢' in quote else 'fast')
            elif slot=='verbosity':value='short' if re.search(r'简短|简单点|别太长|不要太长|短|重点|啰嗦|长篇|少说|别说那么多',quote) else 'detailed'
            elif slot=='questions':value='less' if re.search(r'少|别|不要|不喜欢|讨厌|不爱|听我说',quote) else 'more'
            elif slot=='advice':value='avoid' if re.search(r'别|不要|不喜欢|讨厌|不爱',quote) else 'welcome'
            if slot=='tone':slot+=':'+('humor' if re.search(r'幽默|笑话',quote) else 'gentle' if re.search(r'温柔|温和|耐心',quote) else 'serious' if '严肃' in quote else 'general')
            return {'kind':'communication', 'quote':quote, 'slot':slot, 'canonical':slot+':'+value}
    # Topic boundaries must be enduring. A one-off refusal remains a current-turn request.
    if re.search(r'不想(?:聊|说|回答|解释)|别.{0,4}聊|不要.{0,4}聊', quote) and LASTING.search(containing):
        topic = re.sub(r'^.*?(?:不想聊|不要聊|别再聊|别聊)', '', quote).strip()
        return {'kind':'boundary', 'quote':quote, 'slot':'boundary:'+normalize(topic), 'canonical':normalize(quote)}
    interest = re.search(r'(?:不喜欢|不爱|讨厌|喜欢|爱好是|爱好|爱(?=听|看|读|唱|跳|做|玩|散步|种花|运动|喝茶))([^，,。！？!?；;\n]{1,40})', quote)
    if interest and not re.search(r'什么|哪(?:些|个|种|样)|怎么|吗$|呢$',containing) and re.search(r'我(?:很|挺|比较|特别|还是|依然|仍然|不|最|一直|平时|也|更)*[^，,。！？!?；;]{0,6}(?:喜欢|不爱|讨厌|爱(?=听|看|读|唱|跳|做|玩|散步|种花|运动|喝茶)|爱好)', containing):
        topic = re.sub(r'^(?:听|看|读|玩)', '', interest[1]).strip()
        topic = re.sub(r'(?:了|吧|呀|啊)$','',topic).strip()
        if topic and not re.search(r'你|这样|这个|那个|刚|心情|感觉|天气|记住|以后',topic):
            return {'kind':'interest', 'quote':quote, 'slot':'interest:'+normalize(topic), 'canonical':'interest:'+normalize(topic)+(':'+('avoid' if re.search(r'不喜欢|不爱|讨厌',quote) else 'like'))}
    return None


def collect(source, model_items, private_pattern):
    candidates = []
    for part in clauses(source):
        item = classify(part, source, private_pattern)
        if item:
            candidates.append(item)
    if isinstance(model_items, list):
        for proposed in model_items[:8]:
            if not isinstance(proposed, dict) or proposed.get('kind') not in KINDS:
                continue
            item = classify(proposed.get('quote'), source, private_pattern)
            if item:
                candidates.append(item)
    # The latest explicit statement for a topic wins; prefer a full clause over its substring.
    candidates.sort(key=lambda item:(source.rfind(item['quote'])+len(item['quote']),len(item['quote'])))
    selected = {}
    for item in candidates:
        previous=selected.get(item['slot'])
        if previous and previous['canonical']==item['canonical'] and re.search(r'我.{0,5}(?:喜欢|不爱|讨厌|希望|习惯)',previous['quote']) and not re.search(r'我.{0,5}(?:喜欢|不爱|讨厌|希望|习惯)',item['quote']):
            continue
        selected[item['slot']] = item
    return list(selected.values())[:5]


def withdraws(source, item):
    for part in clauses(source):
        if not re.search(r'忘记|忘掉|别记|不用记|不要记|不必记|清空',part) or THIRD_PERSON.search(part) or QUOTED.search(part):
            continue
        if re.search(r'(?:所有|全部).*偏好|清空.*偏好|偏好.*(?:所有|全部)',part):
            return True
        if item['slot'].startswith('address') and re.search(r'称呼|叫我',part):
            return True
        if item['kind']=='communication' and '聊天方式' in part:
            return True
        if item['slot'].startswith(('interest:','boundary:')):
            topic=item['slot'].split(':',1)[1]
            if len(topic)>=2 and topic in normalize(part):
                return True
        if item['kind']=='communication':
            slot=item['slot'].split(':')[0]
            markers={'pace':r'语速|说话速度','verbosity':r'长短|详略|回复长度','questions':r'提问|追问|问答','advice':r'建议|说教','tone':r'语气','language':r'语言|方言'}
            if re.search(markers.get(slot,r'(?!)'),part):return True
            pattern=next((pattern for name,pattern in STYLE if name==slot),None)
            if pattern and pattern.search(part):
                return True
        if len(item['canonical'])>=3 and item['canonical'] in normalize(part):
            return True
    return False
