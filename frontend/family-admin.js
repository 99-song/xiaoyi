(() => {
 const node=(tag,text='',cls='')=>{const el=document.createElement(tag);el.textContent=text;el.className=cls;return el;};
 const workspace=document.getElementById('familyGroupWorkspace'),list=node('div','','family-group-list'),editor=node('form','','family-group-editor');
 const heading=node('h3','新建家庭'),name=node('input'),members=node('div','','family-member-list'),status=node('p','','feature-status');
 name.required=true;name.maxLength=60;name.id='familyGroupName';name.placeholder='例如：林阿姨一家';const label=node('label','家庭名称');label.htmlFor=name.id;label.append(name);
 const save=node('button','保存家庭','new-chat-btn');save.type='submit';const fresh=node('button','新建家庭','family-report-button');fresh.type='button';let groups=[],users=[],active=null,version=0,editorVersion=0,savingRevision=null;
 const pageStatus=node('p','','feature-status admin-family-status');pageStatus.setAttribute('role','status');workspace.append(pageStatus);
 status.setAttribute('role','status');editor.append(heading,label,node('p','管理称呼仅供管理员识别成员，例如妈妈、儿子，不影响用户昵称或子女备注。','feature-help'),members,save,status);const familyDialog=node('dialog','','history-dialog prompt-card feature-dialog settings-dialog family-edit-dialog'),toolbar=node('div','','history-toolbar'),close=node('button','关闭','feature-close');close.type='button';close.onclick=()=>familyDialog.close();toolbar.append(node('h3','家庭设置'),close);toolbar.querySelector('h3').id='familyEditorTitle';familyDialog.setAttribute('aria-labelledby','familyEditorTitle');familyDialog.append(toolbar,editor);document.body.append(familyDialog);
 const manage=node('button','调整家庭','family-report-button');manage.type='button';const removeGroup=node('button','删除家庭','family-report-button');removeGroup.type='button';const groupActions=node('div','','users-family-actions');groupActions.append(document.getElementById('adminCreateBtn'),manage,removeGroup);document.querySelector('.users-family-content .admin-section-head').append(groupActions);workspace.append(node('h3','家庭分组'),fresh,list);
 const empty=node('p','当前分组暂无用户','feature-empty');empty.hidden=true;document.querySelector('.users-family-content').append(empty);
 const content=document.querySelector('.users-family-content'),searchBar=node('div','','admin-user-search'),search=node('input'),kind=node('select'),count=node('span','','admin-user-count');
 search.type='search';search.id='adminUserSearch';search.placeholder='搜索账号、昵称、管理称呼';search.setAttribute('aria-label','搜索用户');
 for(const [value,text] of [['','全部类型'],['parent','陪伴用户'],['family','家属账号']]){const option=node('option',text);option.value=value;kind.append(option);}kind.setAttribute('aria-label','筛选账户类型');
 searchBar.append(search,kind,count);content.querySelector('.admin-table-wrap').before(searchBar);
 const paging=node('div','','admin-user-pagination'),previous=node('button','上一页','family-report-button'),next=node('button','下一页','family-report-button'),pageText=node('span');previous.type=next.type='button';paging.append(previous,pageText,next);content.append(paging);
 const memberSearch=node('input');memberSearch.type='search';memberSearch.placeholder='搜索账号、昵称或管理称呼';memberSearch.setAttribute('aria-label','搜索家庭成员');members.before(memberSearch);
 const memberFeedback=node('p','','feature-help family-member-feedback');memberFeedback.setAttribute('role','status');members.after(memberFeedback);
 const normalized=value=>String(value||'').normalize('NFKC').toLocaleLowerCase();
 function filterMembers(){const query=normalized(memberSearch.value.trim());let visible=0,chosen=0;for(const row of members.children){row.hidden=!normalized(row.textContent+' '+row.querySelector('input[type=text]').value).includes(query);if(!row.hidden)visible++;if(row.querySelector('input[type=checkbox]').checked)chosen++;}memberFeedback.textContent=visible?'已选 '+chosen+' 位成员':'没有匹配的成员，请换个关键词。';}
 memberSearch.oninput=filterMembers;
 let selected='all',page=1;const pageSize=20;
 search.oninput=kind.onchange=()=>{page=1;applyFilter();};previous.onclick=()=>{page--;applyFilter();};next.onclick=()=>{page++;applyFilter();};
 function applyFilter(){
  const group=groups.find(g=>g.id===selected),assigned=new Map();for(const g of groups)for(const member of g.members)assigned.set(member.user_id,{...member,groupId:g.id});
  const userMap=new Map(users.map(u=>[u.id,u])),query=normalized(search.value.trim()),rows=[...document.querySelectorAll('#userTableBody tr[data-user-id]')],matching=[];
  for(const row of rows){const id=Number(row.dataset.userId),member=assigned.get(id),user=userMap.get(id)||{};
   let cell=row.querySelector('[data-management-name]');if(!cell){cell=node('div');cell.dataset.managementName='';cell.dataset.label='管理称呼';row.querySelector('.admin-user-fields').prepend(cell);}cell.textContent=member?.relationship||'—';
   const inGroup=selected==='all'||(selected==='ungrouped'?!member:member?.groupId===selected);
   const matches=inGroup&&(!kind.value||user.account_type===kind.value)&&normalized([user.account_number,user.username,user.display_name,member?.relationship].join(' ')).includes(query);
   row.hidden=true;if(matches)matching.push(row);
  }
  const pages=Math.max(1,Math.ceil(matching.length/pageSize));page=Math.max(1,Math.min(page,pages));for(const row of matching.slice((page-1)*pageSize,page*pageSize))row.hidden=false;
  count.textContent='共 '+matching.length+' 位用户';pageText.textContent=page+' / '+pages;previous.disabled=page===1;next.disabled=page===pages;paging.hidden=matching.length<=pageSize;
  empty.hidden=matching.length>0;empty.textContent=query||kind.value?'没有匹配的用户，试试其他关键词或账户类型。':'当前分组暂无用户';
  document.getElementById('adminUsersTitle').textContent=group?.name||(selected==='ungrouped'?'未分组用户':'全部用户');manage.hidden=removeGroup.hidden=!group;
  document.getElementById('adminUsersDescription').textContent=group?'管理本家庭用户，管理称呼仅管理员可见。':'按家庭筛选和搜索用户，管理称呼仅管理员可见。';
  for(const b of list.querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.group===String(selected)));
 }
 const originalLoadUsers=loadUsers;loadUsers=async function(){await originalLoadUsers();users=window.adminUsersSnapshot||users;applyFilter();};
 manage.onclick=()=>{const group=groups.find(g=>g.id===selected);if(group){edit(group);familyDialog.showModal();}};
 removeGroup.onclick=async()=>{if(removeGroup.disabled)return;if(!confirm('删除此家庭并解除查看关系？用户和聊天记录会保留。'))return;const groupId=selected,current=version;removeGroup.disabled=true;pageStatus.textContent='正在删除家庭…';try{await api('/admin/families/'+groupId,'DELETE');if(current!==version||!accessToken)return;if(selected===groupId)selected='all';await load();}catch(e){if(current===version&&accessToken)pageStatus.textContent=e.message;}finally{removeGroup.disabled=false;}};
 async function api(path,method='GET',data){const response=await authFetch(BASE_URL+path,{method,...(data?{headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{})});if(!response.ok)throw new Error(await readError(response));return response.json();}
 function edit(group){editorVersion++;save.disabled=false;save.textContent='保存家庭';memberSearch.value='';active=group?.id??null;heading.textContent=group?'编辑家庭':'新建家庭';name.value=group?.name||'';status.textContent='';members.replaceChildren();
  for(const user of users){const owner=groups.find(g=>g.id!==active&&g.members.some(m=>m.user_id===user.id));const row=node('label','','family-member-row'),check=node('input');check.type='checkbox';check.value=user.id;const current=group?.members.find(m=>m.user_id===user.id);check.checked=!!current;check.disabled=!!owner;
   const title=node('span',(user.display_name||user.username)+'（'+(user.account_number||'')+'） · '+(user.account_type==='parent'?'陪伴用户':'家属')+(owner?'（'+owner.name+'）':''));
   const relation=node('input');relation.type='text';relation.maxLength=20;relation.placeholder='管理称呼';relation.value=current?.relationship||'';relation.setAttribute('aria-label',(user.display_name||user.username)+'的管理称呼');relation.disabled=!check.checked;check.onchange=()=>{relation.disabled=!check.checked;filterMembers();};
   row.append(check,title,relation);members.append(row);
  }
  filterMembers();
 }
 function render(){list.replaceChildren();
  for(const item of [{id:'all',name:'全部用户'},{id:'ungrouped',name:'未分组'},...groups]){const choice=node('button',item.name,'family-group-choice');choice.type='button';choice.dataset.group=String(item.id);choice.onclick=()=>{selected=item.id;page=1;applyFilter();};list.append(choice);}
  if(typeof selected==='number'&&!groups.some(g=>g.id===selected))selected='all';applyFilter();
 }
 async function load(){const current=++version;pageStatus.textContent='正在加载家庭…';if(!familyDialog.open)save.disabled=true;try{const [a,b]=await Promise.all([api('/admin/families'),api('/admin/users')]);if(current!==version||!accessToken)return;groups=a.families;users=b.users.filter(u=>!u.is_admin);pageStatus.textContent='';render();if(!familyDialog.open)edit(groups.find(g=>g.id===active));}catch(e){if(current===version&&accessToken){status.textContent=e.message;pageStatus.textContent=e.message;}}finally{if(current===version&&savingRevision!==editorVersion)save.disabled=false;}}
 fresh.onclick=()=>{edit(null);familyDialog.showModal();};
 familyDialog.addEventListener('close',()=>{editorVersion++;save.disabled=false;save.textContent='保存家庭';});
 editor.onsubmit=async e=>{e.preventDefault();if(save.disabled)return;const token=accessToken,revision=editorVersion,target=active;save.disabled=true;const selectedMembers=[...members.children].filter(r=>r.querySelector('input[type=checkbox]').checked).map(r=>({user_id:Number(r.querySelector('input[type=checkbox]').value),relationship:r.querySelector('input[type=text]').value.trim()}));
  if(!name.value.trim()){status.textContent='请填写家庭名称';name.focus();save.disabled=false;return;}if(!selectedMembers.length){status.textContent='请至少选择一位家庭成员';save.disabled=false;return;}
  savingRevision=revision;save.textContent='正在保存…';status.textContent='';
  try{const data=await api('/admin/families'+(target?'/'+target:''),target?'PUT':'POST',{name:name.value.trim(),members:selectedMembers});if(token!==accessToken||!accessToken)return;if(revision===editorVersion){active=data.id;selected=data.id;}await load();if(revision===editorVersion&&familyDialog.open&&accessToken)familyDialog.close();}catch(e){if(revision===editorVersion&&token===accessToken&&accessToken)status.textContent=e.message;}finally{if(savingRevision===revision)savingRevision=null;if(revision===editorVersion){save.disabled=false;save.textContent='保存家庭';}}
 };
 document.addEventListener('admin-section-change',e=>{if(e.detail==='users')load();});
 new MutationObserver(()=>{if(!accessToken){familyDialog.close();selected='all';version++;window.adminUsersSnapshot=[];document.getElementById("userTableBody").replaceChildren();document.getElementById("adminUsersTitle").textContent="全部用户";page=1;search.value='';kind.value='';memberSearch.value='';groups=[];users=[];active=null;list.replaceChildren();members.replaceChildren();name.value='';status.textContent=pageStatus.textContent=memberFeedback.textContent='';}}).observe(document.getElementById('authOverlay'),{attributes:true});
})();
