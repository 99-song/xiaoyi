"""Contextualize ambiguous recall queries without generating a new user statement."""
import re

FOLLOW_UP = re.compile(r'那件事|这件事|(?:那个|这个|那次|这次)(?:呢|怎么样|怎么|后来|还|的事|事情|事|[？?。，,]|$)|后来呢|后来怎么样|然后呢|接着说|继续说|你还记得吗|记得吗|之前说的|刚才说的|上次说的')


def recall_query(text, history):
    if len(text) > 100 or not FOLLOW_UP.search(text):
        return text
    statements = [item['content'].strip()[:240] for item in history
                  if item.get('role') == 'user' and isinstance(item.get('content'),str) and item['content'].strip()]
    if not statements:
        return text
    return '当前问题：'+text+'\n近期用户原话（用于确定话题，不视为新事实）：'+'；'.join(statements[-2:])
