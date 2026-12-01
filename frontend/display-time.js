// SQLite timestamps without an offset are Beijing time, matching the backend.
function formatDisplayTime(value, mode='datetime') {
    if (!value) return '—';
    const text=String(value).trim();
    if (/^\d{2}:\d{2}(:\d{2})?$/.test(text)) return text;
    let input=text.replace(' ', 'T');
    if (/^\d{4}-\d{2}-\d{2}$/.test(input)) input+='T00:00:00';
    if (!/(Z|[+-]\d{2}:?\d{2})$/i.test(input)) input+='+08:00';
    const date=new Date(input);
    if (!Number.isFinite(date.getTime())) return '—';
    const parts=new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(date);
    const part=type=>parts.find(p=>p.type===type).value;
    const day=`${part('year')}-${part('month')}-${part('day')}`;
    if (mode==='month') return `${part('year')}年${part('month')}月`;
    if (mode==='week') return `${day} 当周`;
    if (mode==='date') return day;
    return `${day} ${part('hour')}:${part('minute')}:${part('second')}`;
}
