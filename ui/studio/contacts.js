/* Local Contacts UI. Permission requests are native and only from the explicit button. */
(() => {
  const $c=s=>document.querySelector(s),section=$c('#p-contacts');if(!section)return;
  let lastDraftId=null,preview=null,selected=new Set(),shown=50,permissionTimer=null,pending=null,busy=false,localOffset=0,requestId=makeRequestId(),lastPermissionPopup='',editingId=null,selectedContactId=null;
  function makeRequestId(){return globalThis.crypto?.randomUUID?.()||'contact_'+Date.now()+'_'+Math.random().toString(36).slice(2);}
  function message(text,error=false,opts={}){
    const el=$c('#ct-status');el.textContent=text;el.classList.toggle('bad',error);
    if((opts.popup||error&&opts.popup!==false||String(text).length>110)&&typeof window.messagePopup==='function')window.messagePopup(text,{title:opts.title||(error?'Ошибка в Контактах':'Контакты ai_help'),steps:opts.steps,note:opts.note}).catch(()=>{});
  }
  const isCoreOffline=e=>!core.connected||/нет связи с ядром/i.test(e?.message||'');
  function waitForCore(timeout=10000){
    if(core.connected)return Promise.resolve();
    message('Восстанавливаю связь с ядром…');
    return new Promise((resolve,reject)=>{
      const started=Date.now(),timer=setInterval(()=>{
        if(core.connected){clearInterval(timer);resolve();}
        else if(Date.now()-started>=timeout){clearInterval(timer);reject(new Error('Ядро не ответило за 10 секунд. Проверьте, что ai_help запущен, и повторите действие.'));}
      },100);
    });
  }
  async function operation(fn){if(busy){message('Предыдущее действие с контактами ещё выполняется. Дождитесь результата.');return;}busy=true;section.setAttribute('aria-busy','true');try{return await fn();}catch(e){message(e.message||String(e),true,{popup:!isCoreOffline(e)});}finally{busy=false;section.removeAttribute('aria-busy');}}
  const fullName=r=>[r.family_name,r.given_name,r.middle_name].filter(Boolean).join(' ')||r.organization||'Без имени';
  const contactTitle=r=>[r.given_name,r.family_name,r.middle_name].filter(Boolean).join(' ')||r.organization||'Без имени';
  const detailLines=r=>[
    ...(r.phones||[]).map((v,i)=>`${r.phone_labels?.[i]||'Телефон'}: ${v}`),
    ...(r.emails||[]).map((v,i)=>`${r.email_labels?.[i]||'Почта'}: ${v}`),
    ...(r.websites||[]).map(v=>`Сайт: ${v}`),r.title?`Должность: ${r.title}`:'',r.organization?`Компания: ${r.organization}`:'',
    r.facebook?`Facebook: ${r.facebook}`:'',r.vk?`ВКонтакте: ${r.vk}`:'',r.telegram?`Telegram: ${r.telegram}`:'',r.whatsapp?`WhatsApp: ${r.whatsapp}`:'',
    r.birthday?`День рождения: ${String(r.birthday.day).padStart(2,'0')}.${String(r.birthday.month).padStart(2,'0')}${r.birthday.year?'.'+r.birthday.year:''}`:'',r.note?`Комментарий: ${r.note}`:''
  ].filter(Boolean);
  const details=r=>detailLines(r).join('\n');
  const labeledLines=(values,labels)=>values.map((v,i)=>`${labels?.[i]||''}${labels?.[i]?' | ':''}${v}`).join('\n');
  const parseLabeled=text=>text.split(/\r?\n/).map(line=>{const i=line.indexOf('|');return i<0?{label:'',value:line.trim()}:{label:line.slice(0,i).trim(),value:line.slice(i+1).trim()};}).filter(x=>x.value);
  const icon=(name)=>name==='edit'?'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg>':'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2m3 0-1 14H6L5 6m4 4v6m6-6v6"/></svg>';
  function socialUrl(kind,value){const v=String(value||'').trim();if(!v)return'';if(kind==='telegram'){const m=v.match(/^(?:https?:\/\/)?(?:www\.)?(?:t\.me|telegram\.me)\/([A-Za-z0-9_]{5,32})\/?$/i);const user=m?m[1]:v.replace(/^@/,'');return /^[A-Za-z0-9_]{5,32}$/.test(user)?'https://t.me/'+user:'';}const digits=v.replace(/\D/g,'');return digits.length>=7&&digits.length<=15?'https://wa.me/'+digits:'';}
  function profileUrl(kind,value){const v=String(value||'').trim();if(!v)return'';if(/^https?:\/\//i.test(v))return v;if(kind==='facebook')return 'https://facebook.com/'+v.replace(/^@/,'');if(kind==='vk')return 'https://vk.com/'+v.replace(/^@/,'');return'';}
  function setPermission(s){
    const labels={authorized:'Разрешён полный доступ.',limited:'Разрешён доступ только к выбранным в macOS контактам. «Все» означает все доступные ai_help карточки.',denied:'Доступ запрещён. Включите ai_help в системных настройках Контактов.',restricted:'Доступ ограничен системой.',not_determined:'Доступ ещё не запрашивался.',unavailable:'Чтение системной адресной книги доступно только на Mac.'};
    const text=s.pending?'Ожидаю ответ в системном окне macOS…':s.requested&&!s.pending&&s.state==='not_determined'?'Запрос уже отправлен, но macOS не подтвердила доступ. Проверьте системные настройки и нажмите «Проверить доступ».':s.request_supported===false?'Запуск из исходников: для выдачи доступа ai_help откройте ai_help.app.':labels[s.state]||'Не удалось определить доступ.';
    const failed=s.state==='denied'||s.state==='restricted'||(s.requested&&!s.pending&&s.state==='not_determined');
    $c('#ct-permission').textContent=text;$c('#ct-permission').classList.toggle('bad',failed);
    const signature=`${s.state}|${!!s.requested}|${!!s.pending}`;
    if(failed&&signature!==lastPermissionPopup){
      lastPermissionPopup=signature;
      const steps=s.state==='restricted'?
        ['Откройте «Настройки macOS».','Перейдите в «Конфиденциальность и безопасность» → «Контакты».','Если macOS не даёт изменить переключатель, проверьте ограничения Screen Time/корпоративного профиля.','Вернитесь в ai_help и нажмите «Проверить доступ».']:
        ['Нажмите «Настройки macOS» в этом разделе.','Откройте «Конфиденциальность и безопасность» → «Контакты».','Включите ai_help. Если доступ уже включён, выключите и включите его один раз.','Вернитесь в ai_help и нажмите «Проверить доступ».','После статуса «Разрешён полный доступ» нажмите «Прочитать доступные контакты».'];
      if(typeof window.messagePopup==='function')window.messagePopup(text,{title:'Нужен доступ к Контактам macOS',steps,note:'Пароли и сведения карточек не отправляются модели автоматически. ai_help читает имя, рабочие сведения, телефоны, почту, сайты, соцсети и дату рождения; комментарий хранится отдельно в ai_help.'}).catch(()=>{});
    }
    if(!failed)lastPermissionPopup='';
    const request=$c('#ct-permit');request.disabled=!!s.pending;request.hidden=s.request_supported===false||s.state!=='not_determined'||!!s.requested;
    $c('#ct-read').disabled=!s.granted;$c('#ct-native-settings').hidden=s.state==='unavailable';
    clearTimeout(permissionTimer);if(s.pending)permissionTimer=setTimeout(refreshPermission,1000);
  }
  async function refreshPermission(announce=false){
    if(announce)message('Проверяю разрешение macOS на доступ к Контактам…');
    const a=window.api?.();let value;
    try{
      if(a?.contacts_permission)value=await a.contacts_permission();
      else value=(await core.call('contacts_state')).permission;
    }catch(nativeError){
      // The native bridge can be unavailable for a moment while a pywebview window
      // is becoming ready. Fall back to the core's read-only status instead of
      // making the button appear inert.
      if(!a?.contacts_permission)throw nativeError;
      try{value=(await core.call('contacts_state')).permission;}catch(_){throw nativeError;}
    }
    setPermission(value);
    if(announce){
      const text=value?.granted
        ? (value.limited?'Доступ к Контактам macOS подтверждён (только выбранные карточки).':'Доступ к Контактам macOS подтверждён.')
        : 'Доступ к Контактам macOS пока не подтверждён. Откройте «Настройки macOS», включите ai_help и проверьте ещё раз.';
      message(text,!value?.granted,{popup:true,title:'Проверка доступа к Контактам'});
    }
    return value;
  }
  async function load(){
    try{await waitForCore();const state=await core.call('contacts_state');$c('#ct-count').textContent=`В ai_help: ${state.count}`;$c('#ct-suggest').checked=state.suggest;await refreshPermission();await loadLocal();await loadProposal();}
    catch(e){message(e.message,true,{popup:!isCoreOffline(e)});}
  }
  async function loadLocal(){
    const data=await core.call('contacts_list',{query:$c('#ct-local-search').value,offset:localOffset});const list=$c('#ct-local-list');list.replaceChildren();
    $c('#ct-local-total').textContent=`Найдено: ${data.total}. Показано: ${data.items.length?localOffset+1:0}–${localOffset+data.items.length}.`;$c('#ct-local-prev').disabled=localOffset===0;$c('#ct-local-next').disabled=localOffset+data.items.length>=data.total;
    for(const row of data.items){const button=document.createElement('button');button.type='button';button.className='ct-list-row';button.dataset.contactId=row.id;button.setAttribute('aria-current',String(row.id===selectedContactId));const avatar=document.createElement('span');avatar.className='ct-avatar small';avatar.textContent=initials(row);const text=document.createElement('span');text.className='ct-list-copy';const title=document.createElement('b');title.textContent=contactTitle(row);const subtitle=document.createElement('span');subtitle.textContent=[row.title,row.organization].filter(Boolean).join(' · ')||row.emails?.[0]||row.phones?.[0]||'Контакт';text.append(title,subtitle);button.append(avatar,text);button.onclick=()=>operation(()=>selectContact(row.id));list.append(button);}
    if(data.items.length){if(!data.items.some(r=>r.id===selectedContactId))selectedContactId=data.items[0].id;await renderContactDetail(data.items.find(r=>r.id===selectedContactId));}
    else {$c('#ct-contact-detail').innerHTML='<div class="ct-empty-detail"><div class="ct-avatar">＋</div><h3>Контакт не найден</h3><p class="hint">Измените запрос или создайте новую карточку.</p></div>';selectedContactId=null;}
  }
  function initials(row){return [row.given_name,row.family_name].filter(Boolean).map(x=>x.trim()[0]).join('').toLocaleUpperCase('ru')||String(row.organization||'?').trim()[0]?.toLocaleUpperCase('ru')||'?';}
  async function selectContact(id){selectedContactId=id;const row=await core.call('contacts_get',{id});document.querySelectorAll('.ct-list-row').forEach(b=>b.setAttribute('aria-current',String(b.dataset.contactId===id)));await renderContactDetail(row);}
  async function renderContactDetail(row){
    const pane=$c('#ct-contact-detail');pane.replaceChildren();if(!row)return;
    const header=document.createElement('header');header.className='ct-detail-header';const avatar=document.createElement('div');avatar.className='ct-avatar large';avatar.textContent=initials(row);const identity=document.createElement('div');const title=document.createElement('h2');title.textContent=contactTitle(row);identity.append(title);if(row.title||row.organization){const work=document.createElement('p');work.className='ct-work-title';work.textContent=[row.title,row.organization].filter(Boolean).join(' · ');identity.append(work);}header.append(avatar,identity);pane.append(header);
    const rows=document.createElement('div');rows.className='ct-detail-rows';
    const add=(label,value,href='',external=false,kind='')=>{if(!value)return;const item=document.createElement('div');item.className='ct-detail-row'+(kind?' '+kind:'');const name=document.createElement('span');name.className='ct-detail-label';name.textContent=label;const content=document.createElement('span');content.className='ct-detail-value';if(href){const a=document.createElement('a');a.href=href;a.textContent=value;if(external){a.target='_blank';a.rel='noopener noreferrer';}content.append(a);}else content.textContent=value;item.append(name,content);rows.append(item);};
    for(const [i,v] of (row.phones||[]).entries()){const label=row.phone_labels?.[i]||'Телефон';add(label,v,'tel:'+v.replace(/[^+\d*#;,]/g,''));}
    for(const [i,v] of (row.emails||[]).entries())add(row.email_labels?.[i]||'Электронная почта',v,'mailto:'+v);
    for(const [kind,label,value] of [['telegram','Telegram',row.telegram],['whatsapp','WhatsApp',row.whatsapp],['facebook','Facebook',row.facebook],['vk','ВКонтакте',row.vk]])add(label,value,socialUrl(kind,value)||profileUrl(kind,value),true);
    for(const value of row.websites||[])add('Сайт',value,value,true);
    if(row.birthday){const year=row.birthday.year;const date=new Date(Date.UTC(year||2000,row.birthday.month-1,row.birthday.day));const formatted=new Intl.DateTimeFormat('ru-RU',year?{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}:{day:'numeric',month:'long',timeZone:'UTC'}).format(date);add('День рождения',formatted,'',false,'ct-birthday-row');}
    if(row.note)add('Комментарий',row.note);
    if(!rows.childElementCount){const empty=document.createElement('p');empty.className='ct-no-details';empty.textContent='Добавьте телефон, почту или день рождения, чтобы дополнить карточку.';rows.append(empty);}pane.append(rows);
    const actions=document.createElement('div');actions.className='ct-detail-actions';const edit=document.createElement('button');edit.className='btn';edit.textContent='Редактировать';edit.onclick=()=>operation(()=>openForm(row,row.id));const remove=document.createElement('button');remove.className='btn danger';remove.textContent='Удалить контакт';remove.onclick=()=>operation(async()=>{if(!await ask(`Удалить контакт «${row.display_name}» из ai_help?`,{ok:'Удалить'}))return;let toMac=false;if(row.source_ids?.length)toMac=await ask('Удалить также связанную карточку из Контактов macOS? Это изменение будет синхронизировано macOS с подключёнными учётными записями.',{title:'Удалить из macOS?',ok:'Удалить везде',cancel:'Оставить в macOS'});await core.call('contacts_delete',{id:row.id,to_mac:toMac,confirmed:true});selectedContactId=null;await load();message(toMac?'Контакт удалён из ai_help и Контактов macOS.':'Локальная копия удалена; Контакты macOS не изменены.');});actions.append(edit,remove);pane.append(actions);
  }
  function renderPreview(){
    if(!preview)return;
    const query=$c('#ct-source-search').value.toLocaleLowerCase('ru'),rows=preview.contacts.filter(r=>(fullName(r)+' '+details(r)).toLocaleLowerCase('ru').includes(query));
    const list=$c('#ct-source-list');list.replaceChildren();
    for(const r of rows.slice(0,shown)){const label=document.createElement('label');label.className='ct-item ct-choice';const check=document.createElement('input');check.type='checkbox';check.checked=selected.has(r.source_id);check.title='Включить эту карточку в выбранный импорт. Само выделение ничего не сохраняет.';check.onchange=()=>{check.checked?selected.add(r.source_id):selected.delete(r.source_id);updateSelected();};const content=document.createElement('span');const title=document.createElement('b');title.textContent=fullName(r);const text=document.createElement('span');text.className='hint';text.style.whiteSpace='pre-line';text.textContent=details(r)||'Только имя';content.append(title,text);label.append(check,content);list.append(label);}
    $c('#ct-more').hidden=rows.length<=shown;$c('#ct-source-total').textContent=`Доступно: ${preview.count}. Найдено фильтром: ${rows.length}.${preview.limited?' Системный доступ ограничен выбранными контактами.':''}`;updateSelected();
  }
  function updateSelected(){$c('#ct-import').textContent=`Импортировать выбранные (${selected.size})`;$c('#ct-import').disabled=!selected.size;}
  function openForm(draft={},id=null){
    const form=$c('#ct-form'),dialog=$c('#ct-dialog');if(!form||!dialog||typeof dialog.showModal!=='function')throw Error('Не удалось открыть окно контакта. Перезапустите ai_help и попробуйте ещё раз.');
    editingId=id;$c('#ct-form-title').textContent=id?'Редактировать контакт':'Новая карточка';form.querySelector('[type="submit"]').textContent=id?'Сохранить изменения':'Проверить и создать';
    for(const key of ['given_name','family_name','middle_name','organization','title','note','facebook','vk'])$c(`[data-ct="${key}"]`).value=draft[key]||'';
    for(const key of ['phones','emails'])$c(`[data-ct="${key}"]`).value=labeledLines(draft[key]||[],draft[key==='phones'?'phone_labels':'email_labels']);$c('[data-ct="websites"]').value=(draft.websites||[]).join('\n');for(const key of ['telegram','whatsapp'])$c(`[data-ct="${key}"]`).value=draft[key]||'';
    const b=draft.birthday;$c('[data-ct=birthday]').value=b?`${b.year||2000}-${String(b.month).padStart(2,'0')}-${String(b.day).padStart(2,'0')}`:'';
    $c('#ct-to-mac').checked=id?false:true;$c('#ct-destination-label').textContent=id?'Обновить также связанный контакт macOS':'Сохранить также в Контактах macOS';$c('#ct-destination-hint').textContent=id?'По умолчанию изменится только ai_help. Установите флажок, чтобы изменить запись macOS после подтверждения.':'Новая карточка будет сохранена в обоих приложениях. Системная адресная книга может синхронизировать её через ваши учётные записи.';$c('#ct-to-mac').closest('label').hidden=false;
    if(!dialog.open)dialog.showModal();form.scrollTop=0;requestAnimationFrame(()=>{$c('[data-ct=family_name]')?.focus({preventScroll:true});});
  }
  function closeForm(){const dialog=$c('#ct-dialog');if(dialog?.open)dialog.close();editingId=null;}
  async function loadProposal(){
    pending=await core.call('contacts_pending');const box=$c('#ct-proposal');box.replaceChildren();box.hidden=!pending;if(!pending)return;
    if(pending.draft && lastDraftId!==pending.id){lastDraftId=pending.id;openForm(pending.draft);}
    const title=document.createElement('h2');title.textContent=`Контакт: ${pending.name}`;box.append(title);
    const intent=pending.action||'find';
    const note=document.createElement('p');note.textContent=pending.searching?'Поиск совпадений в Контактах macOS выполняется…':pending.local.length?(intent==='edit'?'Выберите карточку ai_help для редактирования.':intent==='delete'?'Выберите карточку ai_help для удаления.':'Найдена локальная карточка. Откройте её в списке ai_help; повторный импорт не требуется.'):pending.mac.length?`Найдены карточки macOS: ${pending.mac.length}. Просмотрите данные перед копированием.`:intent==='edit'||intent==='delete'?'Совпадений в ai_help нет. Проверьте имя или импортируйте карточку macOS.':'Локального совпадения нет. Создать контакт? Для поиска в адресной книге Mac нужен системный доступ.';box.append(note);
    for(const match of pending.local){const button=document.createElement('button');button.className='btn';button.textContent=intent==='edit'?'Редактировать «'+match.name+'»':intent==='delete'?'Удалить «'+match.name+'»':'Открыть «'+match.name+'»';button.onclick=()=>operation(async()=>{const row=await core.call('contacts_get',{id:match.id});if(intent==='edit'){openForm(row,row.id);return;}if(intent==='delete'){if(!await ask(`Удалить контакт «${row.display_name}» из ai_help?`,{ok:'Удалить'}))return;let toMac=false;if(row.source_ids?.length)toMac=await ask('Удалить также связанную карточку из Контактов macOS?',{title:'Удалить из macOS?',ok:'Удалить везде',cancel:'Оставить в macOS'});await core.call('contacts_delete',{id:row.id,to_mac:toMac,confirmed:true});await load();message(toMac?'Контакт удалён из ai_help и Контактов macOS.':'Локальная копия удалена; Контакты macOS не изменены.');return;}const text=document.createElement('p');text.style.whiteSpace='pre-line';text.textContent=fullName(row)+'\n'+details(row);button.replaceWith(text);});box.append(button);}
    if(pending.lookup_error){const warning=document.createElement('p');warning.textContent='Поиск macOS завершился ошибкой; отсутствие результата не означает отсутствие контакта.';box.append(warning);}
    if(pending.mac.length){const rows=await core.call('contacts_proposal_preview',{id:pending.id});for(const row of rows){const card=document.createElement('div');card.className='ct-item';const text=document.createElement('p');text.style.whiteSpace='pre-line';text.textContent=fullName(row)+'\n'+details(row);const button=document.createElement('button');button.className='btn';button.textContent='Скопировать эту карточку в ai_help';button.onclick=()=>operation(async()=>{if(!await ask(`Скопировать карточку «${fullName(row)}» в ai_help?\n${details(row)}`,{ok:'Скопировать'}))return;const r=await core.call('contacts_proposal_action',{id:pending.id,action:'copy',source_id:row.source_id});await load();message(`Добавлено: ${r.added}; уже было: ${r.skipped}.`);});card.append(text,button);box.append(card);}}
    const actions=document.createElement('div');actions.className='actions';if(intent==='create'||intent==='find'){const draft=document.createElement('button');draft.className='btn';draft.textContent='Создать новую карточку';draft.disabled=!!pending.searching;draft.onclick=()=>operation(async()=>{const r=await core.call('contacts_proposal_action',{id:pending.id,action:'draft'});lastDraftId=pending.id;openForm(r.draft);});actions.append(draft);}const dismiss=document.createElement('button');dismiss.className='btn ghost';dismiss.textContent='Не предлагать этого человека в этой беседе';dismiss.onclick=()=>operation(async()=>{await core.call('contacts_proposal_action',{id:pending.id,action:'dismiss'});await loadProposal();});actions.append(dismiss);box.append(actions);
  }
  $c('#ct-permit').onclick=()=>operation(async()=>{const a=window.api?.();if(!a?.request_contacts_access)throw Error('Откройте ai_help.app на Mac');setPermission(await a.request_contacts_access());});
  $c('#ct-native-settings').onclick=()=>operation(async()=>{await window.api().open_contacts_settings();});
  $c('#ct-permission-refresh').onclick=()=>operation(()=>refreshPermission(true));
  $c('#ct-read').onclick=()=>operation(async()=>{message('Читаю доступные Контакты macOS…');preview=await core.call('contacts_prepare_import',{},120000);selected=new Set();shown=50;$c('#ct-preview').hidden=false;renderPreview();message('Выберите все или отдельные карточки, затем подтвердите импорт.');});
  $c('#ct-select-all').onclick=()=>{if(preview){selected=new Set(preview.contacts.map(r=>r.source_id));renderPreview();}};
  $c('#ct-select-none').onclick=()=>{selected.clear();renderPreview();};
  $c('#ct-more').onclick=()=>{shown+=50;renderPreview();};$c('#ct-source-search').oninput=()=>{shown=50;renderPreview();};
  $c('#ct-import').onclick=()=>operation(async()=>{if(!preview||!selected.size)return;const update=$c('#ct-update').checked;if(!await ask(`Импортировать ${selected.size} карточек в ai_help?\n${update?'Совпавшие локальные копии будут обновлены из macOS.':'Существующие локальные копии не будут перезаписаны.'}\nКонтакты macOS не изменятся.`,{ok:'Импортировать'}))return;const r=await core.call('contacts_import',{token:preview.token,ids:[...selected],update});await load();message(`Добавлено: ${r.added}, обновлено: ${r.updated}, пропущено: ${r.skipped}.`);});
  let timer;$c('#ct-local-search').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>{localOffset=0;operation(loadLocal);},180);};
  $c('#ct-local-prev').onclick=()=>operation(async()=>{localOffset=Math.max(0,localOffset-100);await loadLocal();});
  $c('#ct-local-next').onclick=()=>operation(async()=>{localOffset+=100;await loadLocal();});
  $c('#ct-suggest').onchange=e=>operation(async()=>{try{await core.call('contacts_suggest_set',{enabled:e.target.checked});}catch(error){e.target.checked=!e.target.checked;throw error;}});
  $c('#ct-new').onclick=()=>operation(()=>openForm());$c('#ct-form-cancel').onclick=closeForm;
  $c('#ct-dialog').addEventListener('cancel',()=>{editingId=null;});$c('#ct-dialog').addEventListener('click',e=>{if(e.target===$c('#ct-dialog'))closeForm();});
  $c('#ct-vcf-file').onchange=async e=>{const file=e.target.files?.[0];e.target.value='';if(!file)return;try{const cards=window.DewiarContactCreate.parseVCard(await file.text());if(!cards.length)throw Error('Файл не содержит карточек vCard.');if(cards.length>1&&!await ask(`В файле найдено ${cards.length} карточек. Создавать их по одной с проверкой каждой?`,{ok:'Продолжить'}))return;for(let i=0;i<cards.length;i++){const saved=await window.DewiarContactCreate.open(cards[i],{title:cards.length>1?`Контакт ${i+1} из ${cards.length}`:'Контакт из файла .vcf',source:`Проверьте данные файла «${file.name}». Они ещё не сохранены.`});if(!saved)break;}}catch(error){message(error.message||String(error),true);}};
  $c('#ct-form').onsubmit=e=>{e.preventDefault();return operation(async()=>{
    const row={};for(const key of ['given_name','family_name','middle_name','organization','title','note','facebook','vk','telegram','whatsapp'])row[key]=$c(`[data-ct="${key}"]`).value.trim();
    for(const key of ['phones','emails']){const parsed=parseLabeled($c(`[data-ct="${key}"]`).value);row[key]=parsed.map(x=>x.value);row[key==='phones'?'phone_labels':'email_labels']=parsed.map(x=>x.label);}
    row.websites=$c('[data-ct="websites"]').value.split(/[\n;,]+/).map(x=>x.trim()).filter(Boolean);
    const birth=$c('[data-ct=birthday]').value;if(birth){const [year,month,day]=birth.split('-').map(Number);row.birthday={year,month,day};}
    if(!row.given_name&&!row.family_name&&!row.organization)throw Error('Укажите имя, фамилию или организацию');
    if(editingId){const toMac=$c('#ct-to-mac').checked;if(!await ask(`Сохранить изменения контакта «${fullName(row)}»${toMac?' в ai_help и связанной карточке macOS':' в ai_help'}?\n${details(row)}${row.note&&toMac?'\nКомментарий хранится только в ai_help.':''}`,{ok:'Сохранить'}))return;await core.call('contacts_update',{id:editingId,contact:row,to_mac:toMac,confirmed:true});closeForm();await load();message(toMac?`Контакт обновлён в ai_help и Контактах macOS.${row.note?' Комментарий хранится только в ai_help.':''}`:'Контакт обновлён в ai_help. Контакты macOS не изменены.');return;}
    const toMac=$c('#ct-to-mac').checked,where=toMac?'в ai_help и Контактах macOS':'только в ai_help';
    if(!await ask(`Создать контакт «${fullName(row)}» ${where}?\n${details(row)}${row.note&&toMac?'\nКомментарий сохранится только в ai_help.':''}${toMac?'\nСистемные Контакты могут синхронизировать карточку через ваши учётные записи.':''}`,{ok:toMac?'Создать в обоих приложениях':'Создать в ai_help'}))return;
    const result=await core.call('contacts_create',{contact:row,to_mac:toMac,request_id:requestId,confirmed:true});closeForm();requestId=makeRequestId();await load();message(result.already_exists?'Такая карточка уже есть в ai_help; дубликат не создавался.':result.saved_mac?`Карточка сохранена в ai_help и Контактах macOS.${row.note?' Комментарий остался только в ai_help.':''}`:'Карточка сохранена только в ai_help.');
  });};
  document.querySelector('nav button[data-p=contacts]').addEventListener('click',load);
  core.on('hello',()=>{if(section.classList.contains('cur'))load();});
  core.on('contacts_changed',()=>{if(section.classList.contains('cur'))load();});
  core.on('contact_show',()=>{loadProposal().catch(e=>message(e.message,true));});
  core.on('contact_suggestion',()=>{if(section.classList.contains('cur'))loadProposal().catch(e=>message(e.message,true));});
})();
