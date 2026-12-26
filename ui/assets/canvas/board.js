import {paint,getCommonBounds,hit,loadImage,makeElements,textSize} from './geometry.js';
import {selectionPatch,activeIds} from './selection.js';

const glyphs={
  selection:'M4 3l16 9-7 1-3 7z',hand:'M7 12V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v6-3a1.5 1.5 0 0 1 3 0v7a7 7 0 0 1-13 3l-3-5q0-3 4 0z',
  rectangle:'M3 5h18v14H3z',diamond:'M12 2l10 10-10 10L2 12z',ellipse:'M2 12a10 8 0 1 0 20 0 10 8 0 1 0-20 0',
  arrow:'M4 20L20 4M9 4h11v11',line:'M4 20L20 4',freedraw:'M3 19Q13-6 10 12T21 6',
  text:'M4 8V5h16v3M12 5v15m-4 0h8',eraser:'M8 20l-5-5L15 3l6 6-11 11zm-1-9 7 7m-6 2h13'
};
const tools=[
  ['selection','Выбор','V'],['hand','Рука','H'],['rectangle','Прямоугольник','R'],
  ['diamond','Ромб','D'],['ellipse','Овал','O'],['arrow','Стрелка','A'],
  ['line','Линия','L'],['freedraw','Кисть','P'],['text','Текст','T'],['eraser','Ластик','E']
];
const next=e=>({...e,updated:Date.now(),version:(e.version||0)+1,versionNonce:Math.floor(Math.random()*2147483647)});
const clamp=z=>Math.max(.005,Math.min(12,z));
const rect=([x,y],[a,b])=>[Math.min(x,a),Math.min(y,b),Math.max(x,a),Math.max(y,b)];
const anchor=(e,other)=>{
  const x=e.x+e.width/2,y=e.y+e.height/2;
  const dx=other.x+other.width/2-x,dy=other.y+other.height/2-y;
  const a=Math.abs(dx)/Math.max(1,e.width/2),b=Math.abs(dy)/Math.max(1,e.height/2);
  const k=(e.type==='ellipse'?Math.hypot(a,b):e.type==='diamond'?a+b:Math.max(a,b))||1;
  return [x+dx/k,y+dy/k];
};
// Keep connections attached when a diagram node moves.
function reconnect(all,ids) {
  const index=new Map(all.map(e=>[e.id,e]));
  return all.map(e=>{
    const a=index.get(e.startBinding?.elementId),b=index.get(e.endBinding?.elementId);
    if(!a||!b||(!ids[a.id]&&!ids[b.id])||ids[e.id]||e.locked)return e;
    const [x,y]=anchor(a,b),[r,t]=anchor(b,a);
    return next({...e,x,y,width:Math.abs(r-x),height:Math.abs(t-y),points:[[0,0],[r-x,t-y]]});
  });
}

export function createBoard(root,doc,changed,libraryChanged,status) {
  root.innerHTML=`
    <canvas id="drawing-surface" tabindex="0" aria-label="Область рисования"></canvas>
    <div id="drawing-tools" role="toolbar" aria-label="Инструменты рисования"></div>
    <div id="drawing-options" role="group" aria-label="Свойства объекта">
      <button data-command="undo" aria-label="Отменить действие" title="Отменить (⌘Z)">↶</button>
      <button data-command="redo" aria-label="Повторить действие" title="Повторить (⇧⌘Z)">↷</button>
      <span>Линия</span><button data-width="1">1</button><button data-width="2">2</button><button data-width="4">4</button>
      <span>Текст</span><button data-size="16">16</button><button data-size="24">24</button><button data-size="32">32</button>
      <button data-command="remove">Удалить</button>
      <button data-command="store">В библиотеку</button>
      <select aria-label="Вставить из библиотеки"></select>
      <label>Фон <input type="color" aria-label="Цвет холста"></label>
      <button data-command="clear">Очистить</button>
    </div>
    <div id="drawing-zoom"><button aria-label="Уменьшить" data-command="minus">−</button>
      <button data-command="reset" title="Масштаб 100%">100%</button>
      <button aria-label="Увеличить" data-command="plus">+</button></div>`;
  const $=s=>root.querySelector(s),surface=$('canvas'),ctx=surface.getContext('2d');
  const files={...doc.files},images=new Map(),past=[],future=[];
  let elements=doc.elements,library=doc.libraryItems||[],tool='selection',gesture,preview,frame,typing,space=false;
  let state={viewBackgroundColor:'#ffffff',currentItemStrokeWidth:2,currentItemFontSize:24,
    currentItemStrokeColor:'#202638',currentItemBackgroundColor:'transparent',...doc.appState,
    selectedElementIds:{},scrollX:0,scrollY:0,zoom:{value:1}};
  const visible=(all=elements)=>all.filter(e=>!e.isDeleted);
  const selected=(all=elements)=>visible(all).filter(e=>state.selectedElementIds[e.id]&&!e.locked);
  const zoom=()=>state.zoom.value;
  const at=(x,y)=>[x/zoom()-state.scrollX,y/zoom()-state.scrollY];
  const point=event=>{
    const box=surface.getBoundingClientRect();
    return at(event.clientX-box.left,event.clientY-box.top);
  };
  const topAt=pos=>visible().reverse().find(e=>!e.locked&&hit(e,pos,6/zoom()));
  const redraw=()=>{if(!frame)frame=requestAnimationFrame(draw);};
  function draw(){
    frame=null;
    const z=zoom(),ratio=surface.width/state.width;
    ctx.setTransform(ratio,0,0,ratio,0,0);
    ctx.clearRect(0,0,state.width,state.height);
    ctx.fillStyle=state.viewBackgroundColor||'#fff';ctx.fillRect(0,0,state.width,state.height);
    ctx.scale(z,z);ctx.translate(state.scrollX,state.scrollY);
    const all=preview||elements;
    for(const e of visible(all)){
      if(e.type==='image'&&!images.has(e.fileId)&&files[e.fileId]){
        const img=loadImage(files[e.fileId]);images.set(e.fileId,img);
        img.onload=redraw;img.onerror=()=>status('Не удалось показать картинку');
      }
      paint(ctx,e,images.get(e.fileId));
    }
    const group=selected(all);
    ctx.strokeStyle='#4056c4';ctx.lineWidth=1.5/z;
    if(group.length){
      const [x,y,r,b]=getCommonBounds(group),u=4/z;
      ctx.strokeRect(x-u,y-u,r-x+2*u,b-y+2*u);
      ctx.fillStyle='#fff';ctx.fillRect(r,b,2*u,2*u);ctx.strokeRect(r,b,2*u,2*u);
    }
    if(gesture?.mode==='box'&&gesture.end){
      const [x,y,r,b]=rect(gesture.start,gesture.end);
      ctx.fillStyle='#4056c41c';ctx.fillRect(x,y,r-x,b-y);ctx.strokeRect(x,y,r-x,b-y);
    }
    $('[data-command=reset]').textContent=+(z*100).toFixed(1)+'%';
    $('[data-command=undo]').disabled=!past.length;
    $('[data-command=redo]').disabled=!future.length;
    $('input[type=color]').value=state.viewBackgroundColor||'#ffffff';
    for(const b of root.querySelectorAll('[data-width],[data-size]')){
      const [key,fallback,val]=b.dataset.size?['fontSize',state.currentItemFontSize,b.dataset.size]:['strokeWidth',state.currentItemStrokeWidth,b.dataset.width];
      const values=group.filter(e=>key in e).map(e=>e[key]);
      b.setAttribute('aria-pressed',String((values.length?values:[fallback]).every(v=>v===Number(val))));
    }
  }
  function resize(){
    state.width=Math.max(1,root.clientWidth);state.height=Math.max(1,root.clientHeight);
    const scale=Math.min(devicePixelRatio||1,2);
    surface.width=Math.round(state.width*scale);surface.height=Math.round(state.height*scale);redraw();
  }
  new ResizeObserver(resize).observe(root);resize();
  function view(x,y,z){
    state.zoom={value:clamp(z)};
    state.scrollX=state.width/(2*zoom())-x;state.scrollY=(state.height+48)/(2*zoom())-y;
    redraw();
  }
  function scrollToContent(all,{fitToContent=true}={}){
    if(!all.length)return;
    const [x,y,r,b]=getCommonBounds(all);
    view((x+r)/2,(y+b)/2,fitToContent?Math.min(1.5,(state.width-60)/Math.max(1,r-x),
      Math.max(50,state.height-170)/Math.max(1,b-y)):zoom());
  }
  function zoomBy(factor,x=state.width/2,y=state.height/2){
    const [a,b]=at(x,y);
    state.zoom={value:clamp(zoom()*factor)};
    state.scrollX=x/zoom()-a;state.scrollY=y/zoom()-b;redraw();
  }
  const snapshot=()=>({elements,state:{...state}});
  function updateScene({elements:all=elements,appState={},record=true}){
    if(all.length>2000)throw Error('На холсте допускается до 2000 объектов.');
    if(record){
      past.push(snapshot());if(past.length>75)past.shift();future.length=0;
    }
    elements=all;state={...state,...appState};
    redraw();changed(state);
  }
  function history(redo=false){
    const [src,dest]=redo?[future,past]:[past,future];
    if(!src.length)return;
    dest.push(snapshot());const entry=src.pop();
    const {width,height,scrollX,scrollY,zoom}=state;
    elements=entry.elements;state={...entry.state,width,height,scrollX,scrollY,zoom};
    redraw();changed(state);
  }
  const select=ids=>updateScene({appState:selectionPatch(visible(),ids),record:false});
  function append(items){
    updateScene({elements:[...elements,...items],appState:selectionPatch(items,items.map(e=>e.id))});
  }
  function remove(ids=state.selectedElementIds){
    if(!Object.keys(ids).length)return;
    const removed=new Set(elements.filter(e=>ids[e.id]&&!e.locked).map(e=>e.id));
    const all=elements.map(e=>{
      if(removed.has(e.id)||removed.has(e.containerId))return next({...e,isDeleted:true});
      if(removed.has(e.startBinding?.elementId)||removed.has(e.endBinding?.elementId))
        return next({...e,startBinding:null,endBinding:null});
      return e;
    });
    updateScene({elements:all,appState:selectionPatch([],[])});
  }
  function activate(type){
    tool=type;
    surface.style.cursor=type==='selection'?'default':type==='hand'?'grab':type==='text'?'text':'crosshair';
    for(const b of root.querySelectorAll('[data-tool]'))b.setAttribute('aria-pressed',String(type===b.dataset.tool));
    surface.focus({preventScroll:true});
  }
  function style(key,value){
    const options={[key==='fontSize'?'currentItemFontSize':'currentItemStrokeWidth']:value};
    const all=elements.map(e=>{
      if(e.isDeleted||e.locked||!state.selectedElementIds[e.id]||e.type==='image')return e;
      if(key==='strokeWidth')return e.type==='text'?e:next({...e,strokeWidth:value});
      if(e.type!=='text')return e;
      const size=textSize(e.text,value);
      return next({...e,...size,fontSize:value,x:e.x+(e.containerId?(e.width-size.width)/2:0),
        y:e.y+(e.containerId?(e.height-size.height)/2:0)});
    });
    updateScene({elements:all,appState:options});
  }
  function updateLibrary({libraryItems}){
    if(libraryItems.length>200)return status('В библиотеке уже 200 объектов');
    library=libraryItems;
    $('select').replaceChildren(new Option('Библиотека · '+library.length,''),
      ...library.map((item,i)=>new Option(item.name||'Набор '+(i+1),String(i))));
    libraryChanged(library);
  }
  function duplicate(items,center=false){
    if(!items.length)return;
    const [x,y,r,b]=getCommonBounds(items),p=at(state.width/2,state.height/2);
    const dx=center?p[0]-(x+r)/2:20,dy=center?p[1]-(y+b)/2:20;
    const ids=new Map(items.map(e=>[e.id,crypto.randomUUID()])),groups=new Map();
    const binding=v=>ids.has(v?.elementId)?{...v,elementId:ids.get(v.elementId)}:null;
    const copies=items.map(e=>next({...e,id:ids.get(e.id),x:e.x+dx,y:e.y+dy,isDeleted:false,
      groupIds:(e.groupIds||[]).map(g=>{if(!groups.has(g))groups.set(g,crypto.randomUUID());return groups.get(g);}),
      containerId:ids.get(e.containerId)||null,frameId:ids.get(e.frameId)||null,
      startBinding:binding(e.startBinding),endBinding:binding(e.endBinding),
      boundElements:e.boundElements?.filter(v=>ids.has(v.id)).map(v=>({...v,id:ids.get(v.id)}))||null,
      customData:e.customData?.mermaidBlock?undefined:e.customData}));
    append(copies);
  }
  function editText([x,y],existing){
    typing?.blur();
    const area=typing=document.createElement('textarea');
    area.className='drawing-text';area.setAttribute('aria-label','Текст на холсте');
    area.maxLength=10000;area.value=existing?.text||'';
    const size=existing?.fontSize||state.currentItemFontSize;
    area.style.left=Math.max(0,Math.min(state.width-240,(x+state.scrollX)*zoom()))+'px';
    area.style.top=Math.max(0,Math.min(state.height-100,(y+state.scrollY)*zoom()))+'px';
    area.style.fontSize=Math.max(14,Math.min(32,size*zoom()))+'px';
    root.append(area);area.focus();area.select();
    let cancel=false;
    area.onkeydown=e=>{
      if(e.key==='Escape'||(e.key==='Enter'&&!e.shiftKey&&!e.isComposing)){
        e.preventDefault();cancel=e.key==='Escape';area.blur();
      }
    };
    area.onblur=()=>{
      const text=area.value.trim();area.remove();typing=null;
      if(cancel||!text||text===existing?.text)return;
      if(!existing)append(makeElements([{type:'text',x,y,text,fontSize:size,strokeColor:state.currentItemStrokeColor}]));
      else {
        const dim=textSize(text,size);
        const item=next({...existing,text,originalText:text,...dim,
          x:x+(existing.containerId?(existing.width-dim.width)/2:0),
          y:y+(existing.containerId?(existing.height-dim.height)/2:0)});
        updateScene({elements:elements.map(e=>e.id===item.id?item:e)});
      }
    };
  }
  surface.ondblclick=e=>{
    const p=point(e),target=topAt(p);
    const text=target?.type==='text'?target:visible().find(t=>target&&t.containerId===target.id&&t.type==='text'&&!t.locked);
    if(text)editText([text.x,text.y],text);
    else if(!target)editText(p);
  };
  surface.onpointerdown=e=>{
    if(gesture||e.button>1)return;
    surface.focus({preventScroll:true});
    const p=point(e),target=topAt(p),ids=activeIds(state);
    const g={id:e.pointerId,start:p,mode:tool,origin:[e.clientX,e.clientY],target,ids,shift:e.shiftKey};
    if(tool==='hand'||space||e.button===1){
      g.mode='pan';g.scroll=[state.scrollX,state.scrollY];
    }else if(tool==='selection'){
      const items=selected();
      const bounds=items.length?getCommonBounds(items):null;
      if(bounds&&Math.hypot(p[0]-bounds[2]-4/zoom(),p[1]-bounds[3]-4/zoom())<10/zoom()){
        g.mode='scale';g.bounds=bounds;
      }else if(target){
        g.mode='move';
        if(!ids.includes(target.id))select(e.shiftKey?[...ids,target.id]:[target.id]);
      }else {g.mode='box';if(!e.shiftKey)select([]);}
    }else if(tool==='text'){e.preventDefault();activate('selection');editText(p);return;}
    else if(tool==='eraser'){if(target)remove(selectionPatch(visible(),[target.id]).selectedElementIds);return;}
    else {
      g.stroke=[[0,0]];
      g.spec={type:tool,id:crypto.randomUUID(),strokeWidth:state.currentItemStrokeWidth,
        strokeColor:state.currentItemStrokeColor,backgroundColor:state.currentItemBackgroundColor};
    }
    gesture=g;surface.setPointerCapture(e.pointerId);
  };
  surface.onpointermove=e=>{
    const g=gesture;
    if(!g||e.pointerId!==g.id)return;
    const dx=e.clientX-g.origin[0],dy=e.clientY-g.origin[1];
    if(!g.moved&&Math.hypot(dx,dy)<3)return;
    g.moved=true;
    const p=g.end=point(e),[x,y]=g.start,ids=state.selectedElementIds;
    if(g.mode==='pan'){
      state.scrollX=g.scroll[0]+dx/zoom();state.scrollY=g.scroll[1]+dy/zoom();
    }else if(g.mode==='move'){
      preview=reconnect(elements.map(t=>ids[t.id]&&!t.locked?
        next({...t,x:t.x+dx/zoom(),y:t.y+dy/zoom()}):t),ids);
    }else if(g.mode==='scale'){
      const [l,t,r,b]=g.bounds;
      const scale=Math.max(.05,Math.min(100,Math.hypot(p[0]-l,p[1]-t)/Math.max(1,Math.hypot(r-l,b-t))));
      preview=reconnect(elements.map(item=>{
        if(!ids[item.id]||item.locked)return item;
        return next({...item,x:l+(item.x-l)*scale,y:t+(item.y-t)*scale,width:item.width*scale,height:item.height*scale,
          ...(item.points?{points:item.points.map(([a,b])=>[a*scale,b*scale])}:{}),
          ...(item.fontSize?{fontSize:item.fontSize*scale}:{})});
      }),ids);
    }else if(g.mode!=='box'){
      const [a,b,r,s]=rect(g.start,p);
      let spec={...g.spec,x:a,y:b,width:r-a,height:s-b};
      if(['freedraw','arrow','line'].includes(g.mode)){
        const end=[p[0]-x,p[1]-y];
        if(g.mode==='freedraw'&&g.stroke.length<50000)g.stroke.push(end);
        spec={...spec,x,y,points:g.mode==='freedraw'?g.stroke:[[0,0],end],
          ...(g.mode==='arrow'?{endArrowhead:'arrow'}:{})};
      }
      preview=[...elements,...makeElements([spec])];
    }
    redraw();
  };
  function cancelGesture(){gesture=null;preview=null;redraw();}
  surface.onpointercancel=surface.onlostpointercapture=cancelGesture;
  surface.onpointerup=e=>{
    const g=gesture;
    if(!g||g.id!==e.pointerId)return;
    const result=preview;
    cancelGesture();
    if(g.mode==='pan')return;
    if(g.mode==='box'&&g.end){
      const [l,t,r,b]=rect(g.start,g.end);
      const ids=visible().filter(item=>{
        const [x,y,a,c]=getCommonBounds([item]);
        return x>=l&&y>=t&&a<=r&&c<=b;
      }).map(item=>item.id);
      select(g.shift?[...g.ids,...ids]:ids);
    }else if(g.mode==='move'&&!g.moved&&g.ids.includes(g.target.id)){
      const drop=selectionPatch(visible(),[g.target.id]).selectedElementIds;
      select(g.ids.filter(id=>!drop[id]));
    }else if(result){
      if(g.spec){
        if(elements.length>=2000)return status('На холсте уже 2000 объектов');
        append([result.at(-1)]);activate('selection');
      }else updateScene({elements:result});
    }
  };
  surface.addEventListener('wheel',e=>{
    e.preventDefault();
    if(e.ctrlKey||e.metaKey)zoomBy(Math.exp(-e.deltaY*.01),e.offsetX,e.offsetY);
    else {state.scrollX-=e.deltaX/zoom();state.scrollY-=e.deltaY/zoom();redraw();}
  },{passive:false});
  surface.onkeydown=e=>{
    const key=e.code,cmd=e.metaKey||e.ctrlKey;
    if(key==='Space'){space=true;e.preventDefault();return;}
    if(key==='Escape'){cancelGesture();activate('selection');select([]);return;}
    if(gesture)return;
    const type=tools.find(t=>key==='Key'+t[2]);
    if(cmd&&key==='KeyZ')history(e.shiftKey);
    else if(cmd&&key==='KeyY')history(true);
    else if(cmd&&key==='KeyA')select(visible().map(t=>t.id));
    else if(cmd&&key==='KeyD')duplicate(selected());
    else if(cmd)return;
    else if(key==='Delete'||key==='Backspace')remove();
    else if(type)activate(type[0]);
    else if(key.startsWith('Arrow')){
      const step=e.shiftKey?10:1,ids=state.selectedElementIds;
      const [dx,dy]={ArrowUp:[0,-step],ArrowDown:[0,step],ArrowLeft:[-step,0],ArrowRight:[step,0]}[key];
      updateScene({elements:reconnect(elements.map(t=>ids[t.id]&&!t.locked?next({...t,x:t.x+dx,y:t.y+dy}):t),ids)});
    }else return;
    e.preventDefault();
  };
  surface.onkeyup=e=>{if(e.code==='Space')space=false;};
  surface.onblur=()=>{space=false;};
  for(const [type,label,key] of tools){
    const button=document.createElement('button');
    button.dataset.tool=type;button.title=label+' ('+key+')';button.setAttribute('aria-label',label);
    button.innerHTML=`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${glyphs[type]}"/></svg><span>${label}</span>`;
    $('#drawing-tools').append(button);
  }
  const commands={
    undo:()=>history(),redo:()=>history(true),remove:()=>remove(),
    clear:()=>{if(confirm('Очистить холст?'))remove(selectionPatch(visible(),visible().map(e=>e.id)).selectedElementIds);},
    minus:()=>zoomBy(.8),plus:()=>zoomBy(1.25),reset:()=>zoomBy(1/zoom()),
    store:()=>{
      const items=selected();
      if(!items.length)return status('Выделите объекты для библиотеки');
      updateLibrary({libraryItems:[...library,{id:crypto.randomUUID(),created:Date.now(),status:'unpublished',elements:items}]});
    }
  };
  root.onclick=e=>{
    const button=e.target.closest('button');
    if(!button)return;
    const {tool,command,width,size}=button.dataset;
    if(tool)activate(tool);
    if(command)commands[command]();
    if(width)style('strokeWidth',Number(width));
    if(size)style('fontSize',Number(size));
    surface.focus({preventScroll:true});
  };
  $('input[type=color]').onchange=e=>updateScene({appState:{viewBackgroundColor:e.target.value}});
  $('select').onchange=e=>{
    const item=library[Number(e.target.value)];
    if(e.target.value!==''&&item)duplicate(item.elements,true);
    e.target.value='';
  };
  activate(tool);updateLibrary({libraryItems:library});
  return {updateScene,scrollToContent,history,updateLibrary,
    getSceneElements:()=>visible(),getSceneElementsIncludingDeleted:()=>elements,
    getAppState:()=>state,getFiles:()=>files,addFiles:items=>items.forEach(f=>{files[f.id]=f;})};
}
