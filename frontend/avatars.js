(() => {
 const avatarUrl=number=>BASE_URL+'/auth/avatar/'+(number||'default');
 const image=(number,cls='')=>{const img=document.createElement('img');img.className='account-avatar '+cls;img.alt='账户头像';img.src=avatarUrl(number);return img;};
 const input=document.getElementById('authUsername'),login=document.getElementById('loginAvatar');let account=null,version=0;
 login.src=avatarUrl();
 input.addEventListener('input',()=>{const number=input.value.trim();const url=avatarUrl(/^[0-9]{10}$/.test(number)?number:null);if(login.getAttribute('src')!==url)login.src=url;});
 const password=document.getElementById('authPassword'),passwordWrap=document.createElement('div'),reveal=document.createElement('button');
 passwordWrap.className='login-password-field';password.before(passwordWrap);passwordWrap.append(password);
 reveal.type='button';reveal.className='login-password-reveal';reveal.textContent='显示';reveal.setAttribute('aria-label','显示密码');reveal.setAttribute('aria-pressed','false');reveal.setAttribute('aria-controls','authPassword');
 function hidePassword(){password.type='password';reveal.textContent='显示';reveal.setAttribute('aria-label','显示密码');reveal.setAttribute('aria-pressed','false');}
 reveal.onclick=()=>{const show=password.type==='password';password.type=show?'text':'password';reveal.textContent=show?'隐藏':'显示';reveal.setAttribute('aria-label',show?'隐藏密码':'显示密码');reveal.setAttribute('aria-pressed',String(show));};
 passwordWrap.append(reveal);document.getElementById('authForm').addEventListener('submit',hidePassword);document.addEventListener('visibilitychange',()=>{if(document.hidden)hidePassword();});
 const parentAvatar=image(null,'header-avatar'),adminAvatar=image(null,'header-avatar'),childAvatar=image(null,'header-avatar');
 for(const [anchor,img] of [[document.getElementById('currentUsername'),parentAvatar],[document.getElementById('adminUsername'),adminAvatar],[document.querySelector('.family-identity .account-name-button'),childAvatar]]){const button=document.createElement('button');button.type='button';button.className='identity-avatar-button';button.setAttribute('aria-label','编辑个人资料');button.title='编辑个人资料';button.append(img);button.onclick=()=>window.accountProfile.open();anchor.before(button);}
 document.addEventListener('account-profile-updated',event=>{if(typeof currentAdmin!=='undefined'&&currentAdmin?.id===event.detail.id)currentAdmin={...currentAdmin,...event.detail};});
 const profile=document.getElementById('accountDisplayName').closest('dialog'),row=document.createElement('div');row.className='profile-avatar-editor';
 const preview=image(null,'profile-avatar'),picker=document.createElement('input');picker.type='file';picker.accept='image/jpeg,image/png,image/webp';picker.id='avatarFile';picker.setAttribute('aria-label','选择头像');
 const label=document.createElement('label');label.htmlFor=picker.id;label.textContent='更换头像';label.className='avatar-upload-button';
 const reset=document.createElement('button');reset.type='button';reset.textContent='恢复默认';reset.className='avatar-reset-button';
 const help=document.createElement('p');help.className='feature-help';help.textContent='JPG、PNG 或 WebP，最大5MB。';
 const feedback=document.createElement('p');feedback.className='feature-status';feedback.setAttribute('role','status');
 const controls=document.createElement('div');controls.className='avatar-controls';controls.append(label,picker,reset,help);row.append(preview,controls);
 profile.querySelector('.history-toolbar').after(row,feedback);
 const adminSettings=document.getElementById('adminAccountBtn').closest('section'),adminRow=document.createElement('div');adminRow.className='admin-avatar-editor';
 const adminPicker=document.createElement('input');adminPicker.type='file';adminPicker.accept=picker.accept;adminPicker.id='adminAvatarFile';adminPicker.setAttribute('aria-label','选择管理员头像');
 const adminLabel=document.createElement('label');adminLabel.htmlFor=adminPicker.id;adminLabel.textContent='更换头像';adminLabel.className='avatar-upload-button';
 const adminPreview=image(null,'profile-avatar'),adminFeedback=document.createElement('p');adminFeedback.className='feature-status';adminFeedback.setAttribute('role','status');adminRow.append(adminPreview,adminLabel,adminPicker);adminSettings.append(adminRow,adminFeedback);
 function update(number,refresh=false){const url=avatarUrl(number)+(refresh?'?v='+Date.now():'');for(const img of [parentAvatar,adminAvatar,childAvatar,preview,adminPreview])img.src=url;if(/^[0-9]{10}$/.test(input.value.trim())&&input.value.trim()===number)login.src=url;}
 async function save(file,remove=false,target=feedback){
  if(!account)return;if(file&&file.size>5*1024*1024){target.textContent='头像图片不能超过5MB';return;}
  const current=version;target.textContent='正在更新头像…';picker.disabled=adminPicker.disabled=reset.disabled=true;
  try{const form=new FormData();if(file)form.append('avatar',file);const response=await authFetch(BASE_URL+'/auth/me/avatar',{method:remove?'DELETE':'PUT',...(remove?{}:{body:form})});if(!response.ok)throw new Error(await readError(response));const data=await response.json();if(current!==version||!accessToken)return;update(account.account_number,true);target.textContent=data.message;}
  catch(e){if(current===version&&accessToken)target.textContent=e.message;}
  finally{if(current===version){picker.disabled=adminPicker.disabled=reset.disabled=false;picker.value=adminPicker.value='';}}
 }
 picker.onchange=()=>{if(picker.files[0])save(picker.files[0]);};adminPicker.onchange=()=>{if(adminPicker.files[0])save(adminPicker.files[0],false,adminFeedback);};reset.onclick=()=>save(null,true);
 const info=document.querySelector('.admin-profile-fields'),detailAvatar=image(null,'profile-avatar');info.before(detailAvatar);
 const originalDetails=window.adminUserProfile.open;window.adminUserProfile.open=async function(id){await originalDetails(id);const number=info.querySelector('dd')?.textContent;detailAvatar.src=avatarUrl(/^[0-9]{10}$/.test(number||'')?number:null);};
 info.closest('dialog').addEventListener('close',()=>{detailAvatar.src=avatarUrl();});
 const original=enterApp;enterApp=async function(user){version++;account=user;update(user.account_number);return original(user);};
 const originalLogin=showLogin;showLogin=function(){hidePassword();version++;account=null;feedback.textContent=adminFeedback.textContent='';picker.value=adminPicker.value='';picker.disabled=adminPicker.disabled=reset.disabled=false;update(null);login.src=avatarUrl(/^[0-9]{10}$/.test(input.value.trim())?input.value.trim():null);return originalLogin();};
 profile.addEventListener('close',()=>{feedback.textContent='';picker.value='';});
})();
