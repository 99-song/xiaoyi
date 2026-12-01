// Native SVG charts: no external dependency or changes to the statistics API.
function createEmotionLineChart(labels, series, description, pointText) {
    const namespace='http://www.w3.org/2000/svg';
    const wrapper=document.createElement('div');wrapper.className='emotion-line-chart';
    const viewport=document.createElement('div');viewport.className='emotion-chart-scroll';
    const svg=document.createElementNS(namespace,'svg');svg.setAttribute('viewBox','0 0 720 330');svg.setAttribute('role','img');svg.setAttribute('aria-label',description);
    const add=(tag,attrs={},text,parent=svg)=>{const element=document.createElementNS(namespace,tag);for(const [key,value] of Object.entries(attrs))element.setAttribute(key,String(value));if(text!==undefined)element.textContent=text;parent.append(element);return element;};
    add('title',{},description);
    const left=52,right=696,top=30,bottom=246;
    const valueAt=(line,index)=>Math.max(0,Number(line.values[index])||0);
    const max=Math.max(1,...series.flatMap(line=>labels.map((_,i)=>valueAt(line,i))));
    const step=Math.max(1,Math.ceil(max/5)),steps=Math.ceil(max/step),limit=step*steps;
    const x=index=>labels.length<=1?(left+right)/2:left+index*(right-left)/(labels.length-1);
    const y=value=>bottom-value*(bottom-top)/limit;
    add('text',{x:left,y:16,class:'emotion-chart-axis'},'次数');
    for(let i=0;i<=steps;i++){const value=i*step,position=y(value);add('line',{x1:left,x2:right,y1:position,y2:position,class:'emotion-chart-grid'});add('text',{x:left-10,y:position+4,'text-anchor':'end',class:'emotion-chart-axis'},value);}
    add('line',{x1:left,x2:left,y1:top,y2:bottom,class:'emotion-chart-axis-line'});
    add('line',{x1:left,x2:right,y1:bottom,y2:bottom,class:'emotion-chart-axis-line'});
    const stride=Math.max(1,Math.ceil((labels.length-1)/5));
    labels.forEach((label,index)=>{if(index%stride&&index!==labels.length-1)return;const px=x(index);add('text',{x:px,y:bottom+22,transform:`rotate(-25 ${px} ${bottom+22})`,'text-anchor':'end',class:'emotion-chart-axis'},formatMoodLabel(label));});
    const legend=document.createElement('div');legend.className='emotion-chart-legend';
    const colors=['#2563eb','#64748b','#0891b2','#dc5a64','#b7791f','#6278aa','#737b87','#8c6854','#4f8072'];
    const known=['开心','中立','难过','生气','吃惊','恐惧','未知','厌恶','其他'];
    series.forEach((line,lineIndex)=>{
        const knownIndex=known.indexOf(line.name);const color=line.color||colors[(knownIndex<0?lineIndex:knownIndex)%colors.length];
        const group=add('g',{});
        add('polyline',{points:labels.map((_,index)=>`${x(index)},${y(valueAt(line,index))}`).join(' '),fill:'none',stroke:color,'stroke-width':2.5,'stroke-linejoin':'round','stroke-linecap':'round'},undefined,group);
        labels.forEach((label,index)=>{
            const value=valueAt(line,index);const text=formatMoodSummary(pointText?pointText(line,index):`${label} · ${line.name}：${value} 次`);
            const circle=add('circle',{cx:x(index),cy:y(value),r:3,fill:color,tabindex:0,'aria-label':text,class:'emotion-chart-point'},undefined,group);
            add('title',{},text,circle);
        });
        const toggle=document.createElement('button');toggle.type='button';toggle.className='emotion-chart-toggle';toggle.setAttribute('aria-pressed','true');
        const dot=document.createElement('span');dot.className='emotion-chart-key';dot.style.background=color;
        const text=document.createElement('span');text.textContent=formatMoodLabel(line.name);toggle.append(dot,text);
        toggle.onclick=()=>{const shown=toggle.getAttribute('aria-pressed')!=='true';toggle.setAttribute('aria-pressed',String(shown));group.style.display=shown?'':'none';};
        legend.append(toggle);
    });
    viewport.append(svg);wrapper.append(viewport,legend);return wrapper;
}
