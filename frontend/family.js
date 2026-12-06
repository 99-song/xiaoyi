// Family accounts read only authorized summaries; parent controls stay in the chat workspace.
(() => {
    const node=(tag,text='',className='')=>{const e=document.createElement(tag);e.textContent=text;e.className=className;return e;};
    const button=(text,fn,cls='')=>{const e=node('button',text,cls);e.type='button';e.onclick=fn;return e;};
    const body=data=>({headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    async function api(path,options={}) {
        const response=await authFetch(BASE_URL+path,options);
        if(!response.ok)throw new Error(await readError(response));
        return response.json();
    }
    let user=null,streamController=null,retryTimer=null,generation=0,feedbackVersion=0;
    const dashboard=node('main','','family-dashboard');dashboard.style.display='none';
    const header=node('header','','family-header'),title=node('div');title.append(node('h1','家人近况'));
    const identity=node('div','','family-identity'),name=node('button','','account-name-button'),connection=node('span','','family-connection');connection.setAttribute('role','status');
    name.type='button';name.setAttribute('aria-label','修改昵称');name.onclick=()=>window.accountProfile.open();
    document.addEventListener('account-profile-updated',event=>{if(user&&user.id===event.detail.id){user={...user,...event.detail};name.textContent=user.display_name||user.username;}});
    identity.append(name,button('退出登录',()=>document.getElementById('logoutBtn').click(),'logout-btn'));header.append(title,identity);
    const bindStatus=node('p','','family-form-status');const cards=node('div','','family-parent-grid');
    dashboard.append(header,connection,bindStatus,cards);document.body.append(dashboard);
    function paragraph(parent,heading,text){if(!text)return;const section=node('section','','family-detail');section.append(node('h3',heading),node('p',text));parent.append(section);}
    const contactKinds={phone:'电话',video:'视频',visit:'见面',message:'消息'};
    function weeklyModule(activity){
        if(!activity)return null;
        const module=node('section','','family-module family-activity-module');
        module.append(node('h3','这一周的交谈'));
        const stats=node('p','','family-activity-stats');
        stats.append(node('strong',String(activity.active_days)),document.createTextNode(' 天有交流'),node('span',activity.turn_count+' 轮聊天'));
        module.append(stats);
        const days=node('ol','','family-week-days'),maximum=Math.max(1,...activity.days.map(day=>day.turn_count));
        for(const day of activity.days){
            const item=node('li'),track=node('div','','family-day-track'),bar=node('span','','family-day-bar');
            bar.style.height=(day.turn_count?Math.max(8,day.turn_count/maximum*100):2)+'%';
            if(!day.turn_count)bar.classList.add('is-empty');track.append(bar);
            const date=day.date.slice(5).replace('-','/');
            item.setAttribute('aria-label',date+'，'+day.turn_count+'轮聊天');
            item.append(node('span',String(day.turn_count),'family-day-count'),track,node('time',date));days.append(item);
        }
        module.append(days,node('p','最近7天，与小叙聊过的日常。','family-module-description'));return module;
    }
    function topicsModule(digest){
        if(!digest||(!digest.concerns?.length&&!digest.suggestion&&!digest.changes))return null;
        const module=node('section','','family-module family-topics-module');module.append(node('h3','下次，聊聊这些'));
        if(digest.concerns?.length){const topics=node('ul','','family-topic-list');for(const topic of digest.concerns.slice(0,3))topics.append(node('li',topic));module.append(topics);}
        if(digest.suggestion)module.append(node('p',digest.suggestion,'family-topic-suggestion'));
        if(digest.changes){const changes=node('div','','family-topic-change');changes.append(node('span','最近的变化'),node('p',digest.changes));module.append(changes);}
        return module;
    }
    function contactsModule(parent){
        const module=node('section','','family-module family-contacts-module'),head=node('div','','family-module-heading');
        const add=button('记一次联系',()=>openContact(parent),'family-report-button');add.dataset.familyAction=parent.parent_id+'-contact';
        head.append(node('h3','联系记录'),add);module.append(head,node('p','仅自己可见 · 最近5次','family-module-description'));
        const records=parent.contacts||[];
        if(!records.length)module.append(node('p','一通电话、一次见面，都可以记在这里。','family-contact-empty'));
        else{
            const list=node('ul','','family-contact-list');
            for(const record of records){
                const item=node('li'),content=node('div');content.append(node('span',contactKinds[record.kind]||'联系','family-contact-kind'),node('time',formatDisplayTime(record.created_at)));
                if(record.note)content.append(node('p',record.note));
                const remove=button('删除',async()=>{
                    if(!confirm('删除这条联系记录？'))return;
                    const version=generation;remove.disabled=true;
                    try{await api('/api/family/links/'+parent.id+'/contacts/'+record.id,{method:'DELETE'});if(version===generation)await loadDashboard();}
                    catch(error){if(version===generation)feedback.textContent=error.message;}
                    finally{if(version===generation)remove.disabled=false;}
                },'family-contact-delete');remove.setAttribute('aria-label','删除'+contactKinds[record.kind]+'联系记录');item.append(content,remove);list.append(item);
            }
            module.append(list);
        }
        const feedback=node('p','','feature-status');feedback.setAttribute('role','status');module.append(feedback);return module;
    }
    let lastDashboard=null;
    function render(data){
        window.familyReports.reconcile(data.parents);
        if(contactDialog.open&&!data.parents.some(parent=>parent.id===contactTarget?.id))contactDialog.close();
        if(updatesDialog.open&&!data.parents.some(parent=>parent.id===updatesTarget?.id))updatesDialog.close();
        const signature=JSON.stringify(data);if(signature===lastDashboard)return;lastDashboard=signature;
        const openDetails=new Set([...cards.querySelectorAll('details[open]')].map(item=>item.dataset.detail));
        const focused=document.activeElement?.dataset.familyAction;
        cards.replaceChildren();
        if(!data.parents.length){cards.append(node('div','还没有关联家人，请联系管理员添加。','family-empty'));return;}
        for(const parent of data.parents){
            const displayName=parent.remark||parent.display_name||parent.username;
            const card=node('details','','family-parent-card'),head=node('summary','','family-card-head'),person=node('div','','family-person');
            card.dataset.detail=parent.parent_id+'-person';head.dataset.familyAction=parent.parent_id+'-toggle';head.setAttribute('aria-label',displayName+'的近况');
            const avatar=node('img','','family-avatar account-avatar');avatar.alt=displayName+'的头像';avatar.src=BASE_URL+(parent.avatar_url||'/auth/avatar/'+(parent.account_number||'default'));
            const identity=node('div');identity.append(node('h2',displayName),node('p',parent.last_interaction_at?'最近交流 '+formatDisplayTime(parent.last_interaction_at):'还没有交流记录'));person.append(avatar,identity);
            const manage=node('details','','family-card-menu'),manageToggle=node('summary','备注');manageToggle.setAttribute('aria-label','设置'+displayName+'的备注');
            manage.dataset.detail=parent.parent_id+'-manage';
            const remark=button('修改备注',()=>openRemark(parent),'family-link-button family-remark-button');const menuActions=node('div','','family-menu-actions');menuActions.append(remark);manage.append(manageToggle,menuActions);
            const expandLabel=node('span','','family-expand-label');expandLabel.setAttribute('aria-hidden','true');
            head.append(person,expandLabel);
            const tools=node('div','','family-person-tools');tools.append(manage);card.append(head,tools);
            const modules=node('div','','family-modules');card.append(modules);
            const digest=parent.digest,main=node('div','','family-overview-grid'),overview=node('section','','family-overview');
            overview.append(node('h3','最近怎么样'));
            if(digest?.overview)overview.append(node('p',digest.overview));
            else if(parent.recent_note)overview.append(node('p',parent.recent_note));
            else overview.append(node('p',parent.has_recent_data?'有新的聊天内容，正在整理近况。':'近来还没有可分享的日常。','family-muted'));
            main.append(overview);
            main.classList.add('family-overview-single');
            const summaryModule=node('section','','family-module family-summary-module'),summaryHead=node('div','','family-summary-heading'),summaryActions=node('div','','family-summary-actions');
            overview.querySelector('h3').remove();summaryHead.append(node('h3','最近怎么样'));
            const history=button('查看记录',()=>openUpdates(parent,false),'family-report-button'),latest=button('整理最新',()=>openUpdates(parent,true),'family-report-button');
            history.dataset.familyAction=parent.parent_id+'-updates';latest.dataset.familyAction=parent.parent_id+'-refresh-updates';
            summaryActions.append(history,latest);summaryHead.append(summaryActions);summaryModule.append(summaryHead,main);modules.append(summaryModule);
            const moodModule=node('section','','family-module family-mood-module');moodModule.append(node('h3','最近心情'));
            if(parent.current_mood){const mood=parent.current_mood;moodModule.append(node('p',formatMoodLabel(mood.emotion),'family-mood-value'));if(mood.time)moodModule.append(node('time',formatDisplayTime(mood.time),'family-module-time'));}
            else moodModule.append(node('p','暂无心情记录','family-module-description'));modules.append(moodModule);
            const activity=weeklyModule(parent.weekly_activity),topics=topicsModule(digest);
            if(activity)modules.append(activity);if(topics)modules.append(topics);
            const detail=node('details','','family-events family-expanded-details');detail.dataset.detail=parent.parent_id+'-details';detail.append(node('summary','交流细节'));
            if(parent.recent_note&&digest){paragraph(detail,'最近聊到',parent.recent_note);detail.append(node('time',formatDisplayTime(parent.recent_note_at),'family-detail-time'));}
            if(parent.events?.length){const area=node('section','','family-detail');area.append(node('h3','生活小事'));const list=node('ul');for(const e of parent.events){const item=node('li');item.append(node('time',formatDisplayTime(e.time)),node('p',e.summary));list.append(item);}area.append(list);detail.append(area);}
            const reports=node('section','','family-reports family-module family-report-module'),reportIntro=node('div','','family-report-intro');reportIntro.append(node('h3','了解家人'));
            if(!parent.share_reports)reportIntro.append(node('p','暂不能查看报告，请联系管理员。'));
            else if(!parent.report_summary)reportIntro.append(node('p','有了交流后，可在这里查看'));
            else reportIntro.append(node('p','从言语之间，多懂家人一点。'));
            const reportActions=node('div','','family-report-actions');
            const profile=button('对话印象',()=>window.familyReports.openProfile(parent),'family-report-button');
            const mood=button('心情回顾',()=>window.familyReports.openState(parent),'family-report-button');
            profile.dataset.familyAction=parent.parent_id+'-profile';mood.dataset.familyAction=parent.parent_id+'-state';
            profile.disabled=mood.disabled=!parent.share_reports||!parent.report_summary;
            for(const [control,description,updated] of [[profile,'言语之间的性情与习惯',parent.report_summary?.profile_updated_at],[mood,'回看心情，找到陪伴的方向',parent.report_summary?.state_updated_at]]){
                const title=control.textContent;control.className='family-report-card';control.setAttribute('aria-label',title);
                control.replaceChildren(node('span',title,'family-report-card-title'),node('span',description,'family-report-card-description'));
                if(parent.share_reports&&parent.report_summary)control.append(node('time',updated?'更新于 '+formatDisplayTime(updated,'date'):'还未整理'));
                reportActions.append(control);
            }
            reports.append(reportIntro,reportActions);modules.append(reports,contactsModule(parent));
            if(digest?.updated_at)summaryModule.append(node('p','近况更新于 '+formatDisplayTime(digest.updated_at)+(parent.needs_update?' · 有新交流待更新':''),'family-note-time'));
            const watchSection=node('section','','family-watch-section family-module');watchSection.setAttribute('aria-label',displayName+'的智能手表');
            const watchHeading=node('h3','智能手表'),watch=button('绑定智能手表',()=>{},'family-report-button');watch.title='暂未开放';watch.disabled=true;
            const watchHead=node('div','','family-watch-heading');watchHead.append(watchHeading,watch);
            const watchMetrics=node('dl','','family-watch-metrics');
            for(const [title,value,unit] of [['心率','—',''],['睡眠','—',''],['睡眠质量','—',''],['血氧','—','']]){
                const metric=node('div','','family-watch-metric'),reading=node('dd');
                reading.append(node('span',value,'family-watch-value'));if(unit)reading.append(node('span',unit,'family-watch-unit'));
                metric.append(node('dt',title),reading);watchMetrics.append(metric);
            }
            watchSection.append(watchHead,node('p','尚未绑定手表，暂无数据。','family-module-description'),watchMetrics);modules.append(watchSection);
            if(detail.children.length>1){detail.classList.add('family-module');modules.append(detail);}
            card.open=openDetails.has(card.dataset.detail);
            for(const item of card.querySelectorAll('details'))item.open=openDetails.has(item.dataset.detail);
            cards.append(card);
        }
        if(focused){const target=[...cards.querySelectorAll('[data-family-action]')].find(item=>item.dataset.familyAction===focused);target?.focus({preventScroll:true});}
    }
    const updatesDialog=node('dialog','','history-dialog prompt-card feature-dialog family-updates-dialog'),updatesHead=node('div','','history-toolbar'),updatesTitle=node('h3','近况记录');updatesTitle.id='familyUpdatesTitle';updatesDialog.setAttribute('aria-labelledby',updatesTitle.id);
    const updatesClose=button('关闭',()=>updatesDialog.close(),'feature-close');updatesClose.setAttribute('aria-label','关闭近况记录');updatesHead.append(updatesTitle,updatesClose);
    const updatesTools=node('div','','feature-toolbar'),updatesRefresh=button('整理最新近况',()=>loadUpdates(true),'feature-primary'),updatesStatus=node('p','','feature-status'),updatesList=node('div','','family-updates-list'),updatesMore=button('更早的近况',()=>loadUpdates(false,true),'family-report-button');
    const paging=node('div','','family-updates-paging');
    const swipeHint=node('p','左右滑动查看其他记录','family-swipe-hint');
    const pageLabel=node('span');pageLabel.setAttribute('aria-live','polite');
    function visibleUpdate(){
        const left=updatesList.getBoundingClientRect().left;
        return [...updatesList.children].reduce((closest,entry,index,entries)=>
            Math.abs(entry.getBoundingClientRect().left-left)<Math.abs(entries[closest].getBoundingClientRect().left-left)?index:closest,0);
    }
    function moveUpdate(direction){
        const entry=updatesList.children[visibleUpdate()+direction];
        if(entry)updatesList.scrollLeft+=entry.getBoundingClientRect().left-updatesList.getBoundingClientRect().left;
    }
    const previousUpdate=button('上一条',()=>moveUpdate(-1),'family-report-button');
    const nextUpdate=button('下一条',()=>moveUpdate(1),'family-report-button');
    function updatePaging(){
        const count=updatesList.children.length,index=visibleUpdate();
        paging.hidden=swipeHint.hidden=count<2;
        previousUpdate.disabled=index===0;nextUpdate.disabled=index>=count-1;
        pageLabel.textContent=count?(`${index+1} / ${count}`):'';
    }
    updatePaging();
    paging.append(previousUpdate,pageLabel,nextUpdate);
    updatesList.addEventListener('scroll',updatePaging,{passive:true});
    updatesStatus.setAttribute('role','status');updatesMore.hidden=true;updatesTools.append(updatesRefresh);updatesDialog.append(updatesHead,updatesTools,updatesStatus,swipeHint,updatesList,paging,updatesMore);document.body.append(updatesDialog);
    let updatesTarget=null,updatesVersion=0,updatesCursor=null;
    function openUpdates(parent,refresh){updatesVersion++;updatesTarget=parent;updatesCursor=null;updatesList.replaceChildren();updatePaging();updatesMore.hidden=true;updatesTitle.textContent='近况记录 · '+(parent.remark||parent.display_name||parent.username);updatesDialog.showModal();loadUpdates(refresh);}
    function appendUpdates(items){
        for(const item of items){
            if(updatesList.querySelector('[data-update-id="'+item.id+'"]'))continue;
            const entry=node('article','','family-update-entry');entry.dataset.updateId=item.id;
            const date=node('time','整理于 '+formatDisplayTime(item.updated_at),'family-update-date');entry.append(date);
            const content=node('div','','family-update-content');content.append(node('p',item.overview));
            if(item.concerns?.length){const topics=node('ul','','family-topic-list');for(const topic of item.concerns)topics.append(node('li',topic));content.append(topics);}
            if(item.changes)paragraph(content,'当时的变化',item.changes);
            if(item.suggestion)paragraph(content,'联系建议',item.suggestion);
            entry.append(content);updatesList.append(entry);
        }
    }
    async function loadUpdates(refresh=false,more=false){
        if(!updatesTarget)return;const version=++updatesVersion,target=updatesTarget;
        updatesRefresh.disabled=updatesMore.disabled=true;updatesStatus.textContent=refresh?'正在整理最新近况…':'正在加载近况记录…';
        try{
            const path='/api/family/links/'+target.id+'/updates'+(refresh?'/refresh':more&&updatesCursor?'?before_id='+updatesCursor:'');
            const data=await api(path,refresh?{method:'POST'}:{});if(version!==updatesVersion||!updatesDialog.open)return;
            if(!more){updatesList.replaceChildren();updatesDialog.scrollTop=0;updatesList.scrollLeft=0;}
            const previousCount=updatesList.children.length;
            appendUpdates(data.updates||[]);
            const firstNew=updatesList.children[previousCount];
            if(more&&firstNew)firstNew.scrollIntoView({block:'nearest',inline:'start'});
            updatePaging();
            updatesCursor=data.next_before_id;
            updatesMore.hidden=!updatesCursor;
            updatesStatus.textContent=data.message||(!updatesList.children.length?
                '还没有已保存的近况。点击“整理最新近况”开始保存。':
                more?(firstNew?'已加载更早的近况。':'没有更早的近况了。'):'');
            if(refresh&&data.updated)await loadDashboard();
        }catch(error){if(version===updatesVersion&&user){updatesStatus.textContent=error.message;}}
        finally{if(version===updatesVersion)updatesRefresh.disabled=updatesMore.disabled=false;}
    }
    updatesDialog.addEventListener('close',()=>{updatesVersion++;updatesTarget=null;updatesCursor=null;updatesList.replaceChildren();updatesStatus.textContent='';updatesMore.hidden=true;updatesRefresh.disabled=updatesMore.disabled=false;});
    const contactDialog=node('dialog','','history-dialog prompt-card feature-dialog settings-dialog family-contact-dialog');
    const contactHead=node('div','','history-toolbar'),contactTitle=node('h3','记一次联系');contactTitle.id='familyContactTitle';contactDialog.setAttribute('aria-labelledby',contactTitle.id);
    const contactClose=button('关闭',()=>contactDialog.close(),'feature-close');contactClose.setAttribute('aria-label','关闭联系记录');contactHead.append(contactTitle,contactClose);
    const contactForm=node('form','','family-contact-form'),contactKind=node('select'),contactNote=node('textarea'),contactStatus=node('p','','feature-status');
    contactKind.id='familyContactKind';contactNote.id='familyContactNote';contactNote.maxLength=160;contactNote.rows=3;contactNote.placeholder='例如：约好周末一起吃饭';
    for(const [value,text] of Object.entries(contactKinds)){const option=node('option',text);option.value=value;contactKind.append(option);}
    const kindLabel=node('label','联系方式'),noteLabel=node('label','备注（选填，最多160字）');kindLabel.htmlFor=contactKind.id;kindLabel.append(contactKind);noteLabel.htmlFor=contactNote.id;noteLabel.append(contactNote);
    const contactSave=node('button','保存记录','feature-primary');contactSave.type='submit';contactStatus.setAttribute('role','status');
    contactForm.append(node('p','记录刚刚的联系，仅自己可见。','feature-help'),kindLabel,noteLabel,contactStatus,contactSave);contactDialog.append(contactHead,contactForm);document.body.append(contactDialog);
    let contactTarget=null,contactVersion=0;
    function openContact(parent){contactVersion++;contactTarget=parent;contactForm.reset();contactStatus.textContent='';contactSave.disabled=false;contactTitle.textContent='记一次联系 · '+(parent.remark||parent.display_name||parent.username);contactDialog.showModal();}
    contactForm.onsubmit=async event=>{
        event.preventDefault();if(contactSave.disabled||!contactTarget)return;
        const version=contactVersion,target=contactTarget;contactSave.disabled=true;contactStatus.textContent='正在保存…';
        try{await api('/api/family/links/'+target.id+'/contacts',{method:'POST',...body({kind:contactKind.value,note:contactNote.value.trim()})});if(version===contactVersion&&user){contactDialog.close();await loadDashboard();}}
        catch(error){if(version===contactVersion&&user)contactStatus.textContent=error.message;}
        finally{if(version===contactVersion)contactSave.disabled=false;}
    };
    contactDialog.addEventListener('close',()=>{contactVersion++;contactTarget=null;contactForm.reset();contactStatus.textContent='';contactSave.disabled=false;});
    const remarkDialog=document.createElement('dialog');remarkDialog.className='history-dialog prompt-card feature-dialog settings-dialog';
    const remarkHead=node('div','','history-toolbar'),remarkTitle=node('h3','家人备注');remarkTitle.id='remarkDialogTitle';remarkDialog.setAttribute('aria-labelledby',remarkTitle.id);remarkHead.append(remarkTitle,button('关闭',()=>remarkDialog.close(),'feature-close'));
    const remarkInput=node('input');remarkInput.id='familyRemarkInput';remarkInput.maxLength=40;
    const remarkLabel=node('label','备注名称');remarkLabel.htmlFor=remarkInput.id;remarkLabel.append(remarkInput);
    const remarkStatus=node('p','','feature-status');remarkStatus.setAttribute('role','status');let remarkTarget=null,remarkVersion=0;
    const remarkSave=button('保存备注',async()=>{const target=remarkTarget,version=remarkVersion;if(!target)return;remarkSave.disabled=true;
        try{await api('/api/family/links/'+target.id+'/remark',{method:'PUT',...body({remark:remarkInput.value.trim()})});if(version===remarkVersion&&user){remarkDialog.close();await loadDashboard();}}
        catch(error){if(version===remarkVersion)remarkStatus.textContent=error.message;}finally{if(version===remarkVersion)remarkSave.disabled=false;}
    },'feature-primary');
    remarkDialog.append(remarkHead,node('p','备注仅对自己显示，留空时显示对方昵称。','feature-help'),remarkLabel,remarkSave,remarkStatus);document.body.append(remarkDialog);
    function openRemark(parent){remarkVersion++;remarkTarget=parent;remarkInput.value=parent.remark||'';remarkInput.placeholder=parent.display_name||parent.username;remarkStatus.textContent='';remarkSave.disabled=false;remarkDialog.showModal();}
    remarkDialog.addEventListener('close',()=>{remarkVersion++;remarkTarget=null;remarkInput.value='';remarkStatus.textContent='';remarkSave.disabled=false;});
    async function loadDashboard(){
        const version=generation;
        try{const data=await api('/api/family/dashboard');if(version===generation&&user?.account_type==='family')render(data);}
        catch(error){if(version===generation)connection.textContent=error.message;}
    }
    function stopStream(){clearTimeout(retryTimer);retryTimer=null;streamController?.abort();streamController=null;}
    async function startStream(){
        stopStream();if(!accessToken||user?.account_type!=='family')return;
        const version=generation,controller=new AbortController();streamController=controller;
        try{
            const response=await authFetch(BASE_URL+'/api/family/stream',{signal:controller.signal,headers:{Accept:'text/event-stream'}});
            if(!response.ok)throw new Error('实时更新暂不可用');
            if(version!==generation)return;
            connection.textContent='';
            const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
            while(true){const {done,value}=await reader.read();if(done)break;if(version!==generation)return;buffer+=decoder.decode(value,{stream:true});if(buffer.length>1000000)throw new Error('更新内容过长');
                let end;while((end=buffer.indexOf('\n\n'))>=0){const event=buffer.slice(0,end);buffer=buffer.slice(end+2);if(event.includes('event: expired')){expireSession(false);return;}const line=event.split('\n').find(x=>x.startsWith('data: '));if(line&&event.includes('event: update'))render(JSON.parse(line.slice(6)));}
            }
            throw new Error('连接已断开');
        }catch(error){if(controller.signal.aborted||version!==generation)return;connection.textContent='近况连接暂时中断，正在重连…';await loadDashboard();if(version===generation)retryTimer=setTimeout(startStream,8000);}
    }
    function dialog(title){const d=node('dialog','','history-dialog prompt-card feature-dialog settings-dialog companion-settings');const bar=node('div','','history-toolbar'),heading=node('h3',title);heading.id='companion-'+title;d.setAttribute('aria-labelledby',heading.id);bar.append(heading,button('关闭',()=>d.close(),'feature-close'));d.append(bar);document.body.append(d);return d;}
    const preferences=dialog('陪伴偏好'),preferenceList=node('div'),preferenceStatus=node('p','','feature-status');
    preferences.append(node('p','喜欢怎样被称呼、怎样聊天，都可以告诉小叙。不想保留的，点“忘记”即可。','feature-help'),preferenceStatus,preferenceList);let preferenceVersion=0;
    const preferenceKinds=[['address','称呼'],['communication','聊天方式'],['interest','兴趣话题'],['boundary','交流边界']];
    async function loadPreferences(){
        const version=++preferenceVersion;preferenceStatus.textContent='正在加载…';preferenceList.replaceChildren();
        try{
            const data=await api('/api/companion/preferences');if(version!==preferenceVersion||!preferences.open)return;
            preferenceStatus.textContent='';
            if(!data.preferences.length){
                const empty=node('div','','preference-empty');empty.append(node('p','还没记下你的喜好'),node('p','可以试着说：“叫我老李”“说慢一点”“我喜欢听京剧”。'),node('p','临时要求只用于当次聊天，不会长期保存。'));preferenceList.append(empty);
            }
            for(const [kind,title] of preferenceKinds){
                const items=data.preferences.filter(item=>(item.kind||'communication')===kind);if(!items.length)continue;
                const group=node('section','','preference-group');group.append(node('h4',title));
                for(const pref of items){
                    const row=node('div','','family-link-row');
                    const forget=button('忘记',async()=>{
                        const current=preferenceVersion;forget.disabled=true;preferenceStatus.textContent='正在忘记…';
                        try{await api('/api/companion/preferences/'+pref.id,{method:'DELETE'});if(current===preferenceVersion&&preferences.open){await loadPreferences();if(preferences.open&&preferenceVersion===current+1)preferenceStatus.textContent='已忘记这条偏好';}}
                        catch(error){if(current===preferenceVersion)preferenceStatus.textContent=error.message;}
                        finally{if(current===preferenceVersion)forget.disabled=false;}
                    },'feature-danger');
                    row.append(node('p',pref.content),forget);group.append(row);
                }
                preferenceList.append(group);
            }
        }catch(error){if(version===preferenceVersion)preferenceStatus.textContent=error.message;}
    }
    preferences.addEventListener('close',()=>{preferenceVersion++;preferenceList.replaceChildren();preferenceStatus.textContent='';});
    const nav=document.querySelector('.feature-nav');nav.append(button('陪伴偏好',()=>{preferences.showModal();loadPreferences();},'new-chat-btn'));
    const originalEnter=enterApp;
    enterApp=async function(current){
        generation++;stopStream();user=current;currentAccountType=current.account_type||'parent';dashboard.style.display='none';
        if(!current.is_admin&&current.account_type==='family'){
            cancelPendingReply();stopReplyAudio();stopInputAudio();
            document.getElementById('authOverlay').style.display='none';document.getElementById('mainLayout').style.display='none';document.getElementById('adminPanel').style.display='none';
            name.textContent=current.display_name||current.username;dashboard.style.display='block';bindStatus.textContent='';lastDashboard=null;cards.replaceChildren();await loadDashboard();startStream();return;
        }
        return originalEnter(current);
    };
    const originalLogin=showLogin;
    showLogin=function(){window.familyReports.closeAll();generation++;feedbackVersion++;stopStream();user=null;preferences.close();remarkDialog.close();contactDialog.close();updatesDialog.close();lastDashboard=null;cards.replaceChildren();preferenceList.replaceChildren();dashboard.style.display='none';bindStatus.textContent='';connection.textContent='';return originalLogin();};
    const originalHistory=loadHistory;
    loadHistory=async function(session){
        const version=++feedbackVersion;await originalHistory(session);if(!accessToken||user?.account_type==='family'||currentSessionId!==session)return;
        try{const data=await api('/api/companion/latest?session_id='+encodeURIComponent(session));if(version!==feedbackVersion||currentSessionId!==session||!accessToken||!data.turn)return;
            const latest=[...document.querySelectorAll('#chatArea .message.ai')].pop();if(!latest)return;const controls=node('div','','companion-feedback'),status=node('span');status.setAttribute('role','status');
            for(const [rating,text] of [['helpful','聊得挺好'],['unhelpful','换种聊法']]){const b=button(text,async()=>{const buttons=controls.querySelectorAll('button');buttons.forEach(x=>x.disabled=true);try{await api('/api/companion/feedback',{method:'POST',...body({message_id:data.turn.message_id,rating})});if(version===feedbackVersion){status.textContent=rating==='helpful'?'记下了':'好，下次换种方式';buttons.forEach(x=>x.setAttribute('aria-pressed',String(x===b)));}}catch(error){if(version===feedbackVersion)status.textContent=error.message;}finally{if(version===feedbackVersion)buttons.forEach(x=>x.disabled=false);}});b.setAttribute('aria-pressed',String(data.turn.rating===rating));controls.append(b);}controls.append(status);if(data.turn.preferences?.length){const saved=button('已记住 '+data.turn.preferences.length+' 项偏好',()=>{preferences.showModal();loadPreferences();},'preference-captured');controls.append(saved);}latest.append(controls);scrollBottom();
        }catch(_){}
    };
})();
