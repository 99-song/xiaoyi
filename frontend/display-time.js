// SQLite timestamps without an offset are Beijing time, matching the backend.
const displayTimeFormatter=new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
function formatDisplayTime(value, mode='datetime') {
    if (!value) return '—';
    const text=String(value).trim();
    if (/^\d{2}:\d{2}(:\d{2})?$/.test(text)) return text.slice(0,5);
    let input=text.replace(' ', 'T');
    if (/^\d{4}-\d{2}-\d{2}$/.test(input)) input+='T00:00:00';
    if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(input)) input+='+08:00';
    const date=new Date(input);
    if (!Number.isFinite(date.getTime())) return '—';
    const parts=displayTimeFormatter.formatToParts(date);
    const part=type=>parts.find(p=>p.type===type).value;
    const day=`${part('year')}-${part('month')}-${part('day')}`;
    if (mode==='month') return `${part('year')}年${part('month')}月`;
    if (mode==='week') return `${day} 当周`;
    if (mode==='date') return day;
    const current=displayTimeFormatter.formatToParts(new Date());
    const nowPart=type=>current.find(p=>p.type===type).value;
    const today=`${nowPart('year')}-${nowPart('month')}-${nowPart('day')}`;
    const yesterday=new Date(Date.parse(today+'T00:00:00+08:00')-86400000);
    const previous=displayTimeFormatter.formatToParts(yesterday);
    const previousDay=['year','month','day'].map(type=>previous.find(p=>p.type===type).value).join('-');
    const label=day===today?'今天':day===previousDay?'昨天':`${part('year')===nowPart('year')?'':part('year')+'年'}${Number(part('month'))}月${Number(part('day'))}日`;
    return `${label} ${part('hour')}:${part('minute')}`;
}
