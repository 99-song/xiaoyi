// Extend the existing user interface and reuse its authentication and styles.
(() => {
    // 可视高度包含地址栏和软键盘变化；缩放时保持布局，允许用户放大阅读。
    const viewport=window.visualViewport;
    let viewportFrame=0;
    function updateViewportHeight(){
        cancelAnimationFrame(viewportFrame);
        viewportFrame=requestAnimationFrame(()=>{
            if(viewport&&Math.abs(viewport.scale-1)>0.01)return;
            document.documentElement.style.setProperty('--viewport-height',`${Math.round(viewport?.height||window.innerHeight)}px`);
        });
    }
    window.addEventListener('resize',updateViewportHeight,{passive:true});
    viewport?.addEventListener('resize',updateViewportHeight,{passive:true});
    updateViewportHeight();
    const node=(tag,text='',className='')=>{const e=document.createElement(tag);e.textContent=text;e.className=className;return e;};
    const button=(text,action,className='')=>{const e=node('button',text,className);e.type='button';e.onclick=action;return e;};
    function field(text,input) {const label=node('label',text);label.append(input);return label;}
    function section(title) {const e=node('section','','feature-section');e.append(node('h4',title));return e;}
    function dialog(title) {
        const d=node('dialog','','history-dialog prompt-card feature-dialog');
        const header=node('div','','history-toolbar');const heading=node('h3',title);
        heading.id='feature-title-'+document.querySelectorAll('.feature-dialog').length;
        d.setAttribute('aria-labelledby',heading.id);
        const close=button('关闭',()=>d.close(),'feature-close');close.setAttribute('aria-label','关闭'+title);header.append(heading,close);d.append(header);document.body.append(d);return d;
    }
    async function json(url,options={}) {
        const response=await authFetch(BASE_URL+url,options);
        if(!response.ok){const error=new Error(await readError(response));error.status=response.status;throw error;}return response.json();
    }
    const requestBody=data=>({headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    // Ignore responses belonging to a closed dialog, an earlier query, or a signed-out user.
    let memoryVersion=0,emotionVersion=0;
    const memories=dialog('对话印象');
    const memoryStatus=node('p','','feature-status');memoryStatus.setAttribute('role','status');
    const memoryList=node('div');
    let profileParentId=null;
    const profilePath=()=>`/api/family/parents/${profileParentId}/profile`;
    const analyzeProfile=button('整理对话印象',async()=>{
        if(!profileParentId)return;
        const version=++memoryVersion;analyzeProfile.disabled=true;memoryStatus.textContent='正在整理对话印象…';
        try{const data=await json(profilePath()+'/analyze',{method:'POST'});if(version===memoryVersion&&memories.open&&accessToken)renderProfile(data);}
        catch(error){if(version===memoryVersion&&accessToken){if([403,404].includes(error.status)){memories.close();return;}memoryStatus.textContent=error.message;}}
        finally{if(version===memoryVersion)analyzeProfile.disabled=false;}
    },'feature-primary');
    const memoryToolbar=node('div','','feature-toolbar');memoryToolbar.append(analyzeProfile);memories.append(memoryToolbar,memoryStatus,memoryList);
    function renderProfile(data){
        memoryList.replaceChildren();
        if(!data.profile){memoryStatus.textContent='还没有对话印象';memoryList.append(node('p',data.message_count?'点击“整理对话印象”，从交谈中，多了解家人的性情与习惯。':'有了交谈，这里就有了可以回看的片段。','feature-empty'));return;}
        const profile=data.profile;
        memoryStatus.textContent=`生成于 ${formatDisplayTime(data.updated_at)}`+(data.needs_update?' · 有新交流，可更新对话印象':'')+(data.refresh_failed?' · 更新失败，暂显示已保存报告':'');
        const columns=[['overall','整体印象'],['openness','对新事物的态度'],['conscientiousness','做事习惯'],['extraversion','交流方式'],['agreeableness','与人相处'],['neuroticism','面对烦心事']];
        const report=node('div','','profile-report-grid');
        for(const [key,title] of columns){
            const card=node('section','','profile-report-card');card.dataset.dimension=key;
            card.append(node('h4',title),node('p',profile.dimensions?.[key]||'交流还不多，暂未形成清晰印象。'));
            report.append(card);
        }
        memoryList.append(report);
    }
    async function loadMemories(){
        const version=++memoryVersion;memoryList.replaceChildren();
        analyzeProfile.disabled=!profileParentId;
        if(!profileParentId){memoryStatus.textContent='暂时没有可整理的交流内容';return;}
        memoryStatus.textContent='正在加载对话印象…';
        try{const data=await json(profilePath());if(version===memoryVersion&&memories.open&&accessToken)renderProfile(data);}
        catch(error){if(version===memoryVersion&&accessToken){if([403,404].includes(error.status)){memories.close();return;}memoryStatus.textContent=error.message;}}
    }
    memories.addEventListener('close',()=>{profileParentId=null;memoryVersion++;analyzeProfile.disabled=true;memoryStatus.textContent='';memoryList.replaceChildren();});

    const emotions=dialog('心情回顾');
    let stateParentId=null,stateTimer=null;
    const statePath=()=>`/api/family/parents/${stateParentId}/state`;
    const status=node('p','','feature-status');status.setAttribute('role','status');
    const charts=node('div','','emotion-charts-layout'),statePanel=node('section','','emotion-summary-panel'),output=node('div','','feature-report');
    const chartDetails=node('details','','emotion-chart-details');chartDetails.append(node('summary','查看心情图表'),charts);chartDetails.hidden=true;statePanel.hidden=true;
    const refresh=button('更新心情回顾',()=>loadState(true),'feature-primary');
    const tools=node('div','','feature-toolbar');tools.append(refresh);statePanel.append(output);
    emotions.append(tools,status,statePanel,chartDetails);
    function renderCharts(data,mode){
        charts.replaceChildren();const distribution=section('心情分布'),trend=section('心情变化');distribution.className+=' emotion-distribution-section';
        if(!data.total){distribution.append(node('p','有了心情记录，这里便会慢慢展开。','feature-empty'));trend.append(node('p','有了心情记录，这里便会慢慢展开。','feature-empty'));}
        if(data.total){
            const items=data.distribution;
            distribution.append(createEmotionLineChart(items.map(item=>item.emotion),[{name:'出现次数',color:'#2563eb',values:items.map(item=>item.count)}],'心情分布折线图，横轴为情绪类别，纵轴为出现次数',(_,index)=>`${items[index].emotion}：${items[index].count} 次，占比 ${(100*items[index].count/Math.max(1,data.total)).toFixed(1)}%`));
            const labels=data.trend.map(bucket=>formatDisplayTime(bucket.time,mode==='month'?'month':mode==='week'?'week':'date'));
            const names=[...new Set([...items.map(item=>item.emotion),...data.trend.flatMap(bucket=>bucket.distribution.map(item=>item.emotion))])];
            const lines=names.map(name=>({name,values:data.trend.map(bucket=>bucket.distribution.find(item=>item.emotion===name)?.count||0)}));
            if(labels.length)trend.append(createEmotionLineChart(labels,lines,'心情变化折线图，横轴为时间，纵轴为次数，每条线表示一种情绪'));
            else trend.append(node('p','再聊些日子，就能回看心情的变化。','feature-empty'));
        }
        charts.append(distribution,trend);
    }
    async function loadState(force=false){
        if(!stateParentId){refresh.disabled=true;status.textContent='暂时没有可回顾的交流内容';return;}
        const version=++emotionVersion;refresh.disabled=true;
        status.textContent=force?'正在回顾近期交流与心情变化…':'正在加载心情回顾…';
        try{
            const data=await json(statePath()+(force?'/refresh':''),force?{method:'POST'}:{});
            if(version!==emotionVersion||!emotions.open||!accessToken)return;
            const analysis=data.analysis;
            if(!analysis){status.textContent='还没有心情回顾，点击“更新心情回顾”开始整理。';charts.replaceChildren();output.replaceChildren();chartDetails.hidden=true;statePanel.hidden=true;return;}
            renderCharts(analysis.statistics,analysis.statistics.interval);
            chartDetails.hidden=!analysis.statistics.total;
            const columns=[['overview','近期心情'],['trend','心情变化'],['advice','陪伴建议']];
            const sections=[],seen=new Set();
            for(const [key,title] of columns){
                const text=formatMoodSummary(analysis.report_fields?.[key]).trim();
                const normalized=text.replace(/[\s，,。.!！?？；;：:]/g,'');
                if(!normalized||seen.has(normalized))continue;seen.add(normalized);
                const card=node('section','','emotion-summary-card');card.append(node('h4',title),node('p',text));sections.push(card);
            }
            output.replaceChildren(...sections);statePanel.hidden=!sections.length;
            status.textContent=(analysis.statistics.source==='text'?'根据文字表达整理 · ':'')+'更新于 '+formatDisplayTime(analysis.updated_at)+(data.needs_update?' · 有新交流，可更新心情回顾':'')+(data.refresh_failed?' · 更新失败，暂显示已保存的回顾':'');
        }catch(error){if(version===emotionVersion&&accessToken){if([403,404].includes(error.status)){emotions.close();return;}status.textContent=error.message;}}
        finally{if(version===emotionVersion)refresh.disabled=false;}
    }
    emotions.addEventListener('close',()=>{emotionVersion++;clearInterval(stateTimer);stateTimer=null;stateParentId=null;charts.replaceChildren();output.replaceChildren();chartDetails.open=false;chartDetails.hidden=true;statePanel.hidden=true;status.textContent='';refresh.disabled=false;});
    const settingsPanel=document.getElementById('adminUpdateSettings');
    settingsPanel.append(node('h3','自动更新'),node('p','有新交流且达到设定间隔时，更新心情回顾与家人近况。'));
    const minutes=node('input');minutes.id='analysisUpdateMinutes';minutes.type='number';minutes.min='1';minutes.max='10080';minutes.step='1';
    const settingsStatus=node('p','','feature-status');settingsStatus.setAttribute('role','status');
    const saveSettings=button('保存设置',async()=>{
        const value=Number(minutes.value);
        if(!Number.isInteger(value)||value<1||value>10080){settingsStatus.textContent='请输入1至10080分钟的整数';return;}
        const version=settingsVersion;saveSettings.disabled=true;
        try{await json('/admin/analysis-settings',{method:'PUT',...requestBody({interval_seconds:value*60})});if(version===settingsVersion&&accessToken)settingsStatus.textContent='已保存，后续自动更新使用新间隔';}
        catch(error){if(version===settingsVersion&&accessToken)settingsStatus.textContent=error.message;}finally{saveSettings.disabled=false;}
    },'feature-primary');
    settingsPanel.append(field('更新间隔（分钟）',minutes),saveSettings,settingsStatus);
    let settingsVersion=0;
    document.addEventListener('admin-section-change',async event=>{
        if(event.detail!=='settings')return;const version=++settingsVersion;settingsStatus.textContent='正在加载…';saveSettings.disabled=true;
        try{const data=await json('/admin/analysis-settings');if(version===settingsVersion&&accessToken){minutes.value=data.interval_seconds/60;settingsStatus.textContent='';}}
        catch(error){if(version===settingsVersion&&accessToken)settingsStatus.textContent=error.message;}finally{if(version===settingsVersion)saveSettings.disabled=false;}
    });
    const scenarioWorkspace=document.getElementById('scenarioPromptWorkspace'),scenarioStatus=node('p','','feature-status');scenarioStatus.setAttribute('role','status');
    const scenarioLayout=node('div','','scenario-editor-layout'),scenarioNav=node('nav','','scenario-navigation'),scenarioEditor=node('div','','scenario-editor');
    scenarioNav.setAttribute('aria-label','场景规则');
    const scenarioSelect=node('select','','scenario-picker');
    scenarioSelect.setAttribute('aria-label','选择场景规则');
    scenarioSelect.onchange=()=>selectScenario(scenarioSelect.value);
    const scenarioTitle=node('h4'),scenarioHelp=node('p','','prompt-section-description'),scenarioInput=node('textarea','','scenario-prompt-input');
    scenarioInput.id='scenarioPromptContent';scenarioInput.maxLength=16000;scenarioInput.rows=14;
    const scenarioLabel=node('label','提示词正文','config-field-label');scenarioLabel.htmlFor=scenarioInput.id;
    const scenarioSave=button('保存修改',async()=>{
        const item=scenarioItems.find(item=>item.name===activeScenario);if(!item)return;
        if(!scenarioInput.value.trim()){scenarioStatus.textContent='提示词不能为空';return;}
        const version=promptVersion,content=scenarioInput.value;scenarioSave.disabled=true;scenarioStatus.textContent='正在保存…';
        try{const result=await json('/admin/scenario-prompts/'+item.name,{method:'PUT',...requestBody({content})});if(version===promptVersion&&accessToken){item.content=content;if(activeScenario===item.name)scenarioStatus.textContent=result.message;}}
        catch(error){if(version===promptVersion&&accessToken)scenarioStatus.textContent=error.message;}finally{if(version===promptVersion)scenarioSave.disabled=false;}
    },'prompt-save');
    const scenarioActions=node('div','','prompt-actions');scenarioActions.append(scenarioSave);
    const scenarioAssist=node('details','','prompt-generator');
    const assistInput=node('input');assistInput.type='text';assistInput.maxLength=2000;
    assistInput.placeholder='例如：减少重复建议，只保留一条具体做法';
    assistInput.setAttribute('aria-label','场景提示词编写要求');
    const assistOutput=node('textarea','','prompt-generated-output');
    assistOutput.readOnly=true;assistOutput.setAttribute('aria-label','生成的提示词草稿');
    const assistStatus=node('p','','feature-status');assistStatus.setAttribute('role','status');
    const adoptDraft=button('替换正文',()=>{scenarioInput.value=assistOutput.value;},'prompt-primary');
    adoptDraft.disabled=true;
    function showAssist(item){
        assistInput.value=item.assistDescription||'';
        assistOutput.value=item.generatedDraft||'';
        assistStatus.textContent=item.assistStatus||'';
        generateDraft.disabled=Boolean(item.generating);
        assistInput.disabled=Boolean(item.generating);
        adoptDraft.disabled=item.generating||!item.generatedDraft;
    }
    const generateDraft=button('生成',async()=>{
        const description=assistInput.value.trim();
        const item=scenarioItems.find(scene=>scene.name===activeScenario);
        if(!item||description.length<2){assistStatus.textContent='请填写编写要求';return;}
        const token=accessToken;
        item.assistDescription=description;
        item.generating=true;
        item.assistStatus='正在生成…';
        showAssist(item);
        try{
            const result=await json('/admin/prompts/generate',{method:'POST',...requestBody({description,category:item.name})});
            item.generatedDraft=result.content;
            item.assistStatus='';
        }catch(error){item.assistStatus=error.message;}
        finally{
            item.generating=false;
            if(token===accessToken&&scenarioItems.includes(item)&&activeScenario===item.name)showAssist(item);
        }
    },'prompt-primary');
    const assistRow=node('div','','prompt-generator-row');assistRow.append(assistInput,generateDraft);
    const assistActions=node('div','','prompt-generated-actions');assistActions.append(adoptDraft);
    scenarioAssist.append(node('summary','辅助编写'),assistRow,assistOutput,assistActions,assistStatus);
    scenarioEditor.append(scenarioTitle,scenarioHelp,scenarioAssist,scenarioLabel,scenarioInput,scenarioActions,scenarioStatus);scenarioLayout.append(scenarioNav,scenarioSelect,scenarioEditor);
    scenarioWorkspace.append(node('p','修改后用于后续对话和报告，已有报告保持不变。','prompt-section-description'),scenarioLayout);
    let scenarioItems=[],activeScenario=null,promptVersion=0;
    function selectScenario(name){
        const previous=scenarioItems.find(item=>item.name===activeScenario);if(previous){previous.draft=scenarioInput.value;previous.assistDescription=assistInput.value;}
        const item=scenarioItems.find(item=>item.name===name);if(!item)return;
        showAssist(item);scenarioSelect.value=name;
        activeScenario=name;scenarioTitle.textContent=item.title;scenarioHelp.textContent=item.description;scenarioInput.value=item.draft??item.content;scenarioStatus.textContent='';
        for(const button of scenarioNav.children)button.setAttribute('aria-pressed',String(button.dataset.scenario===name));
    }
    document.addEventListener('admin-prompt-section-change',async event=>{
        if(event.detail!=='scenario'||scenarioItems.length)return;const version=++promptVersion;scenarioStatus.textContent='正在加载…';scenarioSave.disabled=true;
        try{
            const data=await json('/admin/scenario-prompts');if(version!==promptVersion||!accessToken)return;
            scenarioItems=data.prompts;scenarioNav.replaceChildren();scenarioSelect.replaceChildren();
            for(const item of scenarioItems){const tab=button(item.title,()=>selectScenario(item.name));tab.dataset.scenario=item.name;scenarioNav.append(tab);const option=node('option',item.title);option.value=item.name;scenarioSelect.append(option);}
            selectScenario(scenarioItems[0]?.name);
        }catch(error){if(version===promptVersion&&accessToken)scenarioStatus.textContent=error.message;}
        finally{if(version===promptVersion)scenarioSave.disabled=!scenarioItems.length;}
    });
    const accountDialog=dialog('个人资料');accountDialog.classList.add('settings-dialog');
    const nickname=node('input');nickname.maxLength=40;nickname.id='accountDisplayName';nickname.autocomplete='nickname';
    const loginName=node('p','','feature-help'),accountStatus=node('p','','feature-status');accountStatus.setAttribute('role','status');
    let accountVersion=0;
    const saveAccount=button('保存昵称',async()=>{
        if(!nickname.value.trim()){accountStatus.textContent='请填写昵称';nickname.focus();return;}
        const version=accountVersion;saveAccount.disabled=true;
        try{const data=await json('/auth/me/profile',{method:'PUT',...requestBody({display_name:nickname.value.trim()})});if(version!==accountVersion||!accessToken)return;accountStatus.textContent='昵称已保存';document.getElementById('currentUsername').textContent=data.user.display_name||data.user.username;document.dispatchEvent(new CustomEvent('account-profile-updated',{detail:data.user}));}
        catch(error){if(version===accountVersion&&accessToken)accountStatus.textContent=error.message;}finally{if(version===accountVersion)saveAccount.disabled=false;}
    },'feature-primary');
    accountDialog.append(loginName,field('昵称',nickname),saveAccount,accountStatus);
    const passwordDetails=node('details','','account-password');
    passwordDetails.append(node('summary','修改密码'));
    const passwordForm=node('form','','account-password-form');
    const currentPassword=node('input'),newPassword=node('input'),confirmPassword=node('input');
    for(const input of [currentPassword,newPassword,confirmPassword]){input.type='password';input.required=true;input.maxLength=128;}
    currentPassword.autocomplete='current-password';
    newPassword.autocomplete=confirmPassword.autocomplete='new-password';
    newPassword.minLength=confirmPassword.minLength=6;
    const passwordStatus=node('p','','feature-status');passwordStatus.setAttribute('role','status');
    const passwordSave=node('button','保存新密码','feature-primary');passwordSave.type='submit';
    passwordForm.append(field('原密码',currentPassword),field('新密码（至少6位）',newPassword),field('确认新密码',confirmPassword),node('p','修改后需重新登录，其他设备的登录也会失效。','feature-help'),passwordStatus,passwordSave);
    passwordDetails.append(passwordForm);accountDialog.append(passwordDetails);
    passwordForm.onsubmit=async event=>{
        event.preventDefault();if(passwordSave.disabled)return;
        if(newPassword.value!==confirmPassword.value){passwordStatus.textContent='两次输入的新密码不一致';confirmPassword.focus();return;}
        const token=accessToken,version=accountVersion;
        passwordSave.disabled=true;passwordStatus.textContent='正在保存…';
        try{
            await json('/auth/me/password',{method:'PUT',...requestBody({current_password:currentPassword.value,new_password:newPassword.value})});
            if(accessToken!==token)return;
            accountDialog.close();await logout();
            document.getElementById('authError').textContent='密码已修改，请使用新密码登录';
        }catch(error){if(version===accountVersion&&accessToken===token)passwordStatus.textContent=error.message;}
        finally{if(version===accountVersion)passwordSave.disabled=false;}
    };
    accountDialog.addEventListener('close',()=>{passwordForm.reset();passwordDetails.open=false;passwordStatus.textContent='';passwordSave.disabled=false;});
    window.accountProfile={async open(){
        const version=++accountVersion;accountDialog.showModal();accountStatus.textContent='正在加载…';saveAccount.disabled=true;
        try{const data=await json('/auth/me');if(version!==accountVersion||!accountDialog.open||!accessToken)return;nickname.value=data.user.display_name||'';nickname.placeholder=data.user.username;loginName.textContent='登录账号：'+data.user.account_number;accountStatus.textContent='';}
        catch(error){if(version===accountVersion&&accessToken)accountStatus.textContent=error.message;}finally{if(version===accountVersion)saveAccount.disabled=false;}
    }};
    accountDialog.addEventListener('close',()=>{accountVersion++;nickname.value='';loginName.textContent='';accountStatus.textContent='';});
    document.getElementById('currentUsername').onclick=()=>window.accountProfile.open();
    const userProfileDialog=dialog('用户个人资料');userProfileDialog.classList.add('settings-dialog');
    const userInfo=node('dl','','admin-profile-fields'),profileStatus=node('p','','feature-status'),profileName=node('input');profileName.maxLength=40;
    let profileTarget=null,profileVersion=0;
    profileName.readOnly=true;profileName.setAttribute('aria-readonly','true');
    userProfileDialog.append(userInfo,field('用户名（昵称）',profileName),profileStatus);
    window.adminUserProfile={async open(id){const version=++profileVersion;profileTarget=id;userProfileDialog.showModal();userInfo.replaceChildren();profileStatus.textContent='正在加载…';
        try{const [data,families]=await Promise.all([json('/admin/users/'+id),json('/admin/families')]);if(version!==profileVersion||!accessToken)return;const u=data.user,g=families.families.find(g=>g.members.some(m=>m.user_id===id)),m=g?.members.find(m=>m.user_id===id);
            const rows=[['账号',u.account_number],['账户类型',u.account_type==='parent'?'陪伴用户':'家属账号'],['家庭',g?.name],['管理称呼',m?.relationship],['陪伴角色',u.account_type==='parent'?u.role_type:null],['情绪感知',u.account_type==='parent'?u.emotion_prompt_type:null],['创建时间',formatDisplayTime(u.created_at)],['最近登录',u.last_login_at?formatDisplayTime(u.last_login_at):'从未登录']];
            for(const [title,value] of rows)userInfo.append(node('dt',title),node('dd',value||'—'));profileName.value=u.display_name||u.username;profileStatus.textContent='';
        }catch(e){if(version===profileVersion&&accessToken)profileStatus.textContent=e.message;}
    }};
    userProfileDialog.addEventListener('close',()=>{profileVersion++;profileTarget=null;userInfo.replaceChildren();profileName.value='';profileStatus.textContent='';});
    const nav=node('nav','','feature-nav');nav.setAttribute('aria-label','个人功能');
    const startConversation=button('+ 新对话',()=>newChatBtn.click(),'new-chat-btn chat-new-conversation');
    startConversation.id='chatNewConversationBtn';
    startConversation.replaceChildren(node('span','+','new-conversation-symbol'),node('span','新对话'));
    document.querySelector('.footer').append(startConversation);
    document.getElementById('chatArea').before(nav);
    window.familyReports={
        openProfile(parent){
            if(currentAccountType!=='family'||!parent.share_reports||!parent.report_summary)return;
            profileParentId=parent.parent_id;memories.showModal();loadMemories();
        },
        openState(parent){
            if(currentAccountType!=='family'||!parent.share_reports||!parent.report_summary)return;
            stateParentId=parent.parent_id;emotions.showModal();loadState();
            clearInterval(stateTimer);stateTimer=setInterval(()=>{if(emotions.open&&stateParentId&&!refresh.disabled)loadState();},30000);
        },
        reconcile(parents){
            if(memories.open&&!parents.some(p=>p.parent_id===profileParentId&&p.share_reports))memories.close();
            if(emotions.open&&!parents.some(p=>p.parent_id===stateParentId&&p.share_reports))emotions.close();
        },
        closeAll(){memories.close();emotions.close();}
    };
    new MutationObserver(()=>{if(!accessToken){memories.close();emotions.close();accountDialog.close();userProfileDialog.close();settingsVersion++;promptVersion++;scenarioSelect.replaceChildren();assistInput.value=assistOutput.value=assistStatus.textContent='';scenarioAssist.open=false;scenarioItems=[];activeScenario=null;scenarioNav.replaceChildren();scenarioInput.value='';scenarioTitle.textContent='';scenarioHelp.textContent='';scenarioStatus.textContent='';memoryStatus.textContent='';status.textContent='';settingsStatus.textContent='';minutes.value='';}}).observe(document.getElementById('authOverlay'),{attributes:true});
})();
