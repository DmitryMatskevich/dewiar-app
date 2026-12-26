import {localElement} from './local-elements.js';

const measure = document.createElement('canvas').getContext('2d');
const font = size => size+'px -apple-system, "Helvetica Neue", Arial, sans-serif';
const paths = new Set(['arrow','line','freedraw']);
export function textSize(text, size) {
  measure.font = font(size);
  const rows = text.split('\n');
  return {width:Math.ceil(rows.reduce((w,line)=>Math.max(w,measure.measureText(line).width),1))+2,
    height:Math.ceil(size*1.25*rows.length)};
}
export function makeElements(specs) {
  return specs.flatMap(({label,...spec})=>{
    if (spec.type==='text') {
      const size=spec.fontSize||20;
      return [localElement({fontSize:size,fontFamily:2,textAlign:'left',verticalAlign:'top',
        lineHeight:1.25,originalText:spec.text,containerId:null,...textSize(spec.text,size),...spec})];
    }
    const e=localElement(spec);
    if (paths.has(e.type)) {
      const [x,y,r,b]=getCommonBounds([e]);
      e.width=r-x; e.height=b-y;
    }
    if (!label) return [e];
    const [t]=makeElements([{type:'text',fontSize:18,...label,containerId:e.id,groupIds:e.groupIds,
      textAlign:'center',verticalAlign:'middle'}]);
    t.x=e.x+(e.width-t.width)/2; t.y=e.y+(e.height-t.height)/2;
    e.boundElements=[{id:t.id,type:'text'}];
    return [e,t];
  });
}
function rotate(x,y,e,angle) {
  if (!angle) return [x,y];
  const a=e.width/2,b=e.height/2,c=Math.cos(angle),s=Math.sin(angle);
  return [a+(x-a)*c-(y-b)*s,b+(x-a)*s+(y-b)*c];
}
export function getCommonBounds(elements) {
  let l=Infinity,t=Infinity,r=-Infinity,b=-Infinity;
  for (const e of elements) {
    const points=paths.has(e.type)&&e.points?.length ? e.points :
      [[0,0],[e.width,0],[0,e.height],[e.width,e.height]];
    for (const pair of points) {
      const [x,y]=rotate(pair[0],pair[1],e,e.angle);
      l=Math.min(l,x+e.x);t=Math.min(t,y+e.y);r=Math.max(r,x+e.x);b=Math.max(b,y+e.y);
    }
  }
  return [l,t,r,b];
}
export function hit(e,point,tol) {
  const [x,y]=rotate(point[0]-e.x,point[1]-e.y,e,-e.angle);
  const w=e.width,h=e.height;
  if (paths.has(e.type)) {
    const points=e.points||[];
    return points.some(([a,b],i)=>{
      const [c,d]=points[i+1]||[a,b],dx=c-a,dy=d-b;
      const u=Math.max(0,Math.min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy||1)));
      return Math.hypot(x-a-u*dx,y-b-u*dy)<=tol+(e.strokeWidth||1)/2;
    });
  }
  if (x < -tol || y < -tol || x>w+tol || y>h+tol) return false;
  const dx=Math.abs(x-w/2)/(w/2+tol),dy=Math.abs(y-h/2)/(h/2+tol);
  if(e.type==='ellipse') return dx*dx+dy*dy<=1;
  if(e.type==='diamond') return dx+dy<=1;
  return true;
}
function head(ctx,p,q) {
  const angle=Math.atan2(p[1]-q[1],p[0]-q[0]), size=10+ctx.lineWidth*1.5;
  ctx.beginPath();
  for (const a of [angle-.48,angle+.48]) {
    ctx.moveTo(...p);ctx.lineTo(p[0]-size*Math.cos(a),p[1]-size*Math.sin(a));
  }
  ctx.stroke();
}
export function paint(ctx,e,image) {
  const w=e.width,h=e.height;
  ctx.save();
  ctx.translate(e.x+w/2,e.y+h/2);ctx.rotate(e.angle||0);ctx.translate(-w/2,-h/2);
  ctx.globalAlpha=(e.opacity??100)/100;
  ctx.strokeStyle=e.strokeColor||'#202638';ctx.lineWidth=e.strokeWidth||1;
  ctx.lineJoin=ctx.lineCap='round';
  ctx.setLineDash(e.strokeStyle==='dashed'?[9,6]:e.strokeStyle==='dotted'?[1,5]:[]);
  if (e.type==='image') {
    if (image?.naturalWidth) {
      const [sx,sy]=e.scale||[1,1];
      ctx.translate(sx<0?w:0,sy<0?h:0);ctx.scale(sx,sy);
      const c=e.crop;
      if(c) ctx.drawImage(image,c.x,c.y,c.width,c.height,0,0,w,h);
      else ctx.drawImage(image,0,0,w,h);
    } else {ctx.fillStyle='#eef1f7';ctx.fillRect(0,0,w,h);}
  } else if (e.type==='text') {
    const size=e.fontSize||20;
    ctx.font=font(size);ctx.fillStyle=e.strokeColor||'#202638';
    ctx.textBaseline='middle';ctx.textAlign=e.textAlign||'left';
    const x=e.textAlign==='center'?w/2:e.textAlign==='right'?w:0;
    String(e.text||'').split('\n').forEach((line,i)=>ctx.fillText(line,x,(i+.5)*size*(e.lineHeight||1.25),Math.max(w,1)));
  } else if (paths.has(e.type)) {
    const points=e.points||[];
    if (points.length>1) {
      ctx.beginPath();for(const [x,y] of points)ctx.lineTo(x,y);
      ctx.stroke();ctx.setLineDash([]);
      if(e.type==='arrow'&&e.endArrowhead!==null) head(ctx,points.at(-1),points.at(-2));
      if(e.startArrowhead)head(ctx,points[0],points[1]);
    }
  } else {
    ctx.beginPath();
    if(e.type==='ellipse')ctx.ellipse(w/2,h/2,w/2,h/2,0,0,Math.PI*2);
    else if(e.type==='diamond'){ctx.moveTo(w/2,0);ctx.lineTo(w,h/2);ctx.lineTo(w/2,h);ctx.lineTo(0,h/2);ctx.closePath();}
    else if(e.roundness && ctx.roundRect)ctx.roundRect(0,0,w,h,Math.min(12,w/4,h/4));
    else ctx.rect(0,0,w,h);
    if(e.backgroundColor && e.backgroundColor!=='transparent'){ctx.fillStyle=e.backgroundColor;ctx.fill();}
    if(e.strokeWidth!==0)ctx.stroke();
  }
  ctx.restore();
}

export function loadImage(file) {
  const image=new Image();
  image.src=file.dataURL;
  return image;
}
export async function exportPNG(elements,state,files) {
  const [x,y,r,b]=getCommonBounds(elements);
  const canvas=document.createElement('canvas');
  canvas.width=Math.ceil(r-x)+40;canvas.height=Math.ceil(b-y)+40;
  const ctx=canvas.getContext('2d');
  if(!ctx)throw Error('Не удалось выделить память для PNG');
  ctx.fillStyle=state.viewBackgroundColor||'#fff';ctx.fillRect(0,0,canvas.width,canvas.height);
  ctx.translate(20-x,20-y);
  const images=new Map();
  for(const e of elements) {
    if(e.type==='image'&&!images.has(e.fileId)){
      const image=loadImage(files[e.fileId]);
      await image.decode();images.set(e.fileId,image);
    }
    paint(ctx,e,images.get(e.fileId));
  }
  return new Promise((ok,fail)=>canvas.toBlob(blob=>blob?ok(blob):fail(Error('Не удалось создать PNG')),'image/png'));
}
