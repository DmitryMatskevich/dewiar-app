// Small, offline parser for the supported graph/flowchart subset. No HTML or evaluation.
import {makeElements,textSize} from './geometry.js';

export function flowchart(input) {
  const match=input.match(/^\s*(?:flowchart|graph)\s+(TD|TB|LR|RL|BT)\b/);
  if (!match) throw Error('Укажите направление схемы, например flowchart LR');
  const direction=match[1],horizontal=['LR','RL'].includes(direction);
  const reverse=['RL','BT'].includes(direction);
  const nodes=new Map(),edges=[];
  const nodePattern=/^([\p{L}\d_-]+?)(?=--|[^\p{L}\d_-]|$)\s*(?:\(\(([^()]*)\)\)|\[([^\[\]]*)\]|\{([^{}]*)\}|\(([^()]*)\))?/u;
  const clean=s=>s.trim().replace(/^"(.*)"$/,'$1');
  for(const raw of input.slice(match[0].length).split(/[\n;]/)) {
    let line=raw.trim();
    if(!line || line.startsWith('%%'))continue;
    const readNode=()=>{
      const m=nodePattern.exec(line);
      if(!m)throw Error('Проверьте блок в строке «'+raw.slice(0,80)+'»');
      line=line.slice(m[0].length).trim();
      const id=m[1],label=m.slice(2).find(s=>s!==undefined);
      if(!nodes.has(id)||label!==undefined){
        const text=clean(label??id);
        if(!text || text.length>250) throw Error('Подпись блока должна содержать от 1 до 250 знаков');
        nodes.set(id,{text,type:m[2]!==undefined?'ellipse':m[4]!==undefined?'diamond':'rectangle',rank:0});
      }
      return id;
    };
    let from=readNode();
    while(line) {
      const link=/^(-->|---|==>|-\.->)\s*(?:\|([^|]*)\|)?\s*/.exec(line) || /^--\s+(.+?)\s+-->\s*/.exec(line);
      if(!link)throw Error('Поддерживаются блоки и стрелки, например A --> B или A -- Да --> B');
      line=line.slice(link[0].length);
      const to=readNode();
      if(from===to)throw Error('Стрелка должна соединять разные блоки');
      edges.push({from,to,arrow:link[1]!=='---',label:clean(link[2]??(link[0].startsWith('-- ')?link[1]:''))});
      if(edges.length>200)throw Error('Допустимо до 200 стрелок');
      from=to;
    }
  }
  if(!nodes.size||nodes.size>400)throw Error('Укажите от 1 до 400 блоков');
  // Traverse from roots, falling back to the first unvisited node in cyclic components.
  const seen=new Set(),incoming=new Set(edges.map(e=>e.to));
  const roots=[...nodes.keys()].filter(id=>!incoming.has(id));
  const lanes=new Map(),maxWidth=Math.max(...[...nodes.values()].map(n=>textSize(n.text,18).width*1.5+70),170);
  for(const root of [...roots,...nodes.keys()]) {
    const queue=[[root,0]];
    for(const [id,rank] of queue) {
      if(seen.has(id))continue;
      seen.add(id);
      const lane=lanes.get(rank)||0;lanes.set(rank,lane+1);
      const n=nodes.get(id),group=crypto.randomUUID();
      const x=(horizontal?rank*(reverse?-1:1):lane)*(maxWidth+110);
      const y=(horizontal?lane:rank*(reverse?-1:1))*155;
      n.items=makeElements([{type:n.type,x,y,width:maxWidth,height:82,groupIds:[group],
        strokeColor:'#365199',backgroundColor:n.type==='diamond'?'#fff1c9':'#edf3ff',roundness:{type:3},
        label:{text:n.text,strokeColor:'#162443'}}]);
      for(const edge of edges)if(edge.from===id)queue.push([edge.to,rank+1]);
    }
  }
  const lines=[],labels=[];
  for(const edge of edges) {
    const a=nodes.get(edge.from).items[0],b=nodes.get(edge.to).items[0];
    const axis=a.x!==b.x && (horizontal||a.y===b.y);
    const dx=axis?Math.sign(b.x-a.x):0,dy=axis?0:Math.sign(b.y-a.y);
    const x=a.x+a.width*(1+dx)/2,y=a.y+a.height*(1+dy)/2;
    const r=b.x+b.width*(1-dx)/2,t=b.y+b.height*(1-dy)/2;
    const [line]=makeElements([{type:edge.arrow?'arrow':'line',x,y,points:[[0,0],[r-x,t-y]],
      strokeColor:'#445981',endArrowhead:edge.arrow?'arrow':null,
      startBinding:{elementId:a.id,gap:0,focus:0},endBinding:{elementId:b.id,gap:0,focus:0}}]);
    for(const e of [a,b])e.boundElements.push({type:line.type,id:line.id});
    lines.push(line);
    if(edge.label) {
      const [text]=makeElements([{type:'text',fontSize:15,text:edge.label}]);
      text.x=(x+r)/2+(axis?-text.width/2:8);text.y=(y+t)/2-(axis?text.height+4:text.height/2);
      labels.push(text);
    }
  }
  return [...lines,...nodes.values()].flatMap(n=>n.items||[n]).concat(labels);
}
