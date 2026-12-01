"""Fixed family-facing titles; stable keys keep saved reports compatible."""
PROFILE_COLUMNS = (
    ('overall', '整体印象'),
    ('openness', '对新事物的态度'),
    ('conscientiousness', '做事习惯'),
    ('extraversion', '交流方式'),
    ('agreeableness', '与人相处'),
    ('neuroticism', '面对烦心事'),
)
PROFILE_TITLES = tuple(title for _, title in PROFILE_COLUMNS)
PROFILE_FORMAT = '输出格式固定为六个标题：' + '、'.join('## ' + title for title in PROFILE_TITLES) + '。每个标题单独一行，正文另起一行。'
