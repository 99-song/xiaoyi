"""Fixed emotion report fields; numeric summaries always come from saved statistics."""
import re

FIELDS=('overview','distribution','dominant','trend','advice')


def format_emotion_report(statistics,report,minimum_samples=3):
    result={key:'' for key in FIELDS}
    aliases={
        'overview':('整体情绪概况','整体情况','整体情绪','总体情绪','总体情况','总体概况','整体概况'),
        'distribution':('情绪类别分布','整体情绪分布','情绪分布'),
        'dominant':('主要情绪','主导情绪'),
        'trend':('情绪变化趋势','阶段性情绪变化','阶段变化','变化趋势','阶段趋势','情绪趋势'),
        'advice':('日常陪伴建议','日常情感陪伴建议','陪伴建议','日常建议','建议'),
    }
    def key_for(title):
        title=re.sub(r'^[\s#*\d一二三四五六七八九十、.．)）]+','',title).strip().rstrip('：:')
        return next((key for key,names in aliases.items() if any(title.startswith(name) for name in names)),None)
    def append(key,value):
        # Blank cells stay blank instead of showing boilerplate or quality metrics.
        value=re.sub(r'[^。！？\n]*(?:依据不足|数据不足|信息不足|暂无法判断|无法判断|置信度)[^。！？\n]*[。！？]?','',value)
        value=re.sub(r'\*\*(.+?)\*\*',r'\1',value).strip()
        if key in ('overview','trend','advice') and value:result[key]=(result[key]+'\n'+value).strip()
    lines=str(report or '').splitlines();current='overview';i=0
    while i<len(lines):
        line=lines[i].strip()
        if i+1<len(lines) and '|' in line and re.fullmatch(r'[\s|:\-]+',lines[i+1]) and '-' in lines[i+1]:
            headings=[key_for(cell) for cell in line.strip('|').split('|')];i+=2
            while i<len(lines) and '|' in lines[i]:
                cells=lines[i].strip().strip('|').split('|')
                for index,key in enumerate(headings):append(key,cells[index] if index<len(cells) else '')
                i+=1
            continue
        heading=re.match(r'^#{1,6}\s+(.+)$',line) or re.match(r'^\*\*(.+?)\*\*[:：]?$',line)
        if heading:
            current=key_for(heading[1])
            if current is None and '报告' in heading[1]:current='overview'
        else:
            cleaned=line.replace('**','');label=cleaned.split('：',1) if '：' in cleaned else cleaned.split(':',1)
            key=key_for(label[0]) if len(label)==2 else None
            if key:current=key;append(current,label[1])
            else:append(current,line)
        i+=1
    total=max(0,int(statistics.get('total',0)))
    counts=[(str(item['emotion']),max(0,int(item['count']))) for item in statistics.get('distribution',[])]
    result['distribution']='\n'.join(f'{name}：{count} 次（{100*count/total:.1f}%）' for name,count in counts) if total else ''
    maximum=max((count for _,count in counts),default=0)
    winners=[name for name,count in counts if count==maximum]
    result['dominant']='、'.join(winners)+('（各 ' if len(winners)>1 else '（')+str(maximum)+' 次）' if maximum else ''
    if total<minimum_samples:
        result['overview']='';result['trend']='';result['advice']=''
    return result
