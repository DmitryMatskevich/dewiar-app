import {EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter, drawSelection} from "@codemirror/view";
import {EditorState} from "@codemirror/state";
import {defaultKeymap, history, historyKeymap, indentWithTab, undo, redo} from "@codemirror/commands";
import {syntaxHighlighting, HighlightStyle, bracketMatching} from "@codemirror/language";
import {tags} from "@lezer/highlight";
import {markdown, markdownLanguage} from "@codemirror/lang-markdown";
import {searchKeymap, openSearchPanel} from "@codemirror/search";
import MarkdownIt from "markdown-it";
import styles from "./editor.css";

const style = document.createElement("style");
style.textContent = styles;
document.head.append(style);
const highlight = HighlightStyle.define([
  {tag:tags.heading, color:"var(--md-blue)", fontWeight:"700"},
  {tag:tags.strong, fontWeight:"750"}, {tag:tags.emphasis, fontStyle:"italic"},
  {tag:tags.strikethrough, textDecoration:"line-through"},
  {tag:[tags.link, tags.url], color:"var(--md-blue)", textDecoration:"underline"},
  {tag:[tags.monospace, tags.quote], color:"var(--md-green)"},
  {tag:[tags.processingInstruction, tags.meta, tags.list], color:"var(--md-purple)"}
]);
const parser = MarkdownIt({html:false, linkify:false, typographer:false});
parser.validateLink = href => /^https?:\/\//i.test(href) || href.startsWith("#");
parser.renderer.rules.image = (tokens, i) => parser.utils.escapeHtml(tokens[i].content);
parser.renderer.rules.link_open = (tokens,i,options,env,self) => {
  tokens[i].attrSet("rel","noopener noreferrer");
  tokens[i].attrSet("target","_blank");
  return self.renderToken(tokens,i,options);
};
parser.core.ruler.after("inline","tasks",state => {
  for (let i=2;i<state.tokens.length;i++) {
    const t=state.tokens[i], first=t.children?.[0];
    if (t.type!=="inline" || state.tokens[i-2].type!=="list_item_open" || first?.type!=="text") continue;
    first.content=first.content.replace(/^\[([ xх])\]\s+/i,(_,x)=>x===" "?"☐ ":"☑ ");
  }
});

export function mount(root, doc, actions) {
  root.classList.add("md-active");
  root.innerHTML = `
    <div class="md-top">
      <button type="button" class="md-back" title="Закрыть документ и вернуться в папку" aria-label="Закрыть документ">←</button>
      <div class="md-title"><strong></strong><small></small></div>
      <div class="md-switch" id="f-mode" role="group" aria-label="Режим редактора">
        <button data-m="code">Код</button><button data-m="split">Рядом</button><button data-m="view">Просмотр</button>
      </div>
      <button class="btn small" id="md-open" title="Открыть другой Markdown">Открыть…</button>
      <button class="btn small" id="f-save-as">Сохранить как…</button>
      <button class="btn small primary" id="f-save" title="Сохранить (⌘S / Ctrl+S)">Сохранить</button>
    </div>
    <div class="md-bar" role="group" aria-label="Форматирование Markdown">
      <button data-op="heading" title="Заголовок">H</button>
      <button data-op="bold" title="Полужирный (⌘B)"><b>B</b></button>
      <button data-op="italic" title="Курсив (⌘I)"><i>I</i></button>
      <button data-op="strike" title="Зачёркнутый"><s>S</s></button><span></span>
      <button data-op="list" title="Список">• ≡</button>
      <button data-op="task" title="Задача">☑</button>
      <button data-op="quote" title="Цитата">❞</button>
      <button data-op="inline" title="Фрагмент кода">&lt;/&gt;</button>
      <button data-op="link" title="Ссылка (⌘K)">Ссылка</button><span></span>
      <button data-op="undo" title="Отменить">↶</button><button data-op="redo" title="Повторить">↷</button>
      <button data-op="search" title="Найти (⌘F)">Найти</button>
    </div>
    <div class="md-panes">
      <div class="md-source"><div id="f-editor"></div></div>
      <div class="md-preview" tabindex="0" role="region" aria-label="Предпросмотр Markdown"><article></article></div>
    </div>
    <div class="md-foot"><span id="f-edit-state" role="status"></span><span class="md-position"></span><span>Markdown · UTF-8</span></div>`;
  const el = selector => root.querySelector(selector);
  el(".md-title strong").textContent=doc.path.split(/[\\/]/).pop();
  el(".md-title small").textContent=doc.path;
  el(".md-title").title=doc.path;
  const preview=el(".md-preview"), article=el("article"), position=el(".md-position");
  let timer, rendered, scrollFrame=0, syncing=false;
  function paint() {
    clearTimeout(timer);
    if (rendered===doc.text || doc.mode==="code") return;
    try {
      article.innerHTML=parser.render(doc.text);
      rendered=doc.text;
    } catch { article.textContent="Не удалось показать разметку. Исходный текст доступен в режиме «Код»."; }
  }
  function status(state) {
    const at=state.selection.main.head, line=state.doc.lineAt(at);
    position.textContent="Стр. "+line.number+"  ·  Столб. "+(at-line.from+1)+"  ·  Строк "+state.doc.lines;
  }
  function format(op) {
    const view=editor;
    if (doc.mode==="view") switchMode("split");
    view.focus();
    if (op==="search") return openSearchPanel(view);
    if (op==="undo") return undo(view);
    if (op==="redo") return redo(view);
    let {from,to}=view.state.selection.main;
    const prefix={heading:"## ",list:"- ",task:"- [ ] ",quote:"> "}[op];
    if (prefix) {
      from=view.state.doc.lineAt(from).from;
      const lines=view.state.sliceDoc(from,to).split("\n");
      const remove=lines.every(l=>l.startsWith(prefix));
      view.dispatch({changes:{from,to,insert:lines.map(l=>remove?l.slice(prefix.length):prefix+l).join("\n")},userEvent:"input"});
      return;
    }
    const marks={bold:"**",italic:"*",strike:"~~",inline:"`",link:"["};
    const left=marks[op], right=op==="link"?"](https://)":left;
    if (!left) return;
    const text=view.state.sliceDoc(from,to);
    view.dispatch({changes:{from,to,insert:left+text+right},
      selection:{anchor:from+left.length,head:to+left.length},userEvent:"input"});
  }
  const shortcuts=Object.entries({b:"bold",i:"italic",k:"link"}).map(([key,op])=>({
    key:"Mod-"+key,run:()=>{format(op);return true;}
  }));
  const editor=new EditorView({
    parent:el("#f-editor"),doc:doc.text,
    extensions:[
      history(), lineNumbers(), highlightActiveLine(), highlightActiveLineGutter(), drawSelection(),
      bracketMatching(), markdown({base:markdownLanguage}), syntaxHighlighting(highlight),
      EditorView.lineWrapping, EditorView.contentAttributes.of({"aria-label":"Код Markdown",spellcheck:"false"}),
      EditorState.phrases.of({Find:"Найти",Replace:"Заменить",next:"Далее",previous:"Назад",all:"Все",
        "match case":"Регистр",regexp:"Рег. выражение","by word":"Слово целиком",replace:"Заменить","replace all":"Заменить всё"}),
      keymap.of([...shortcuts,...searchKeymap,...defaultKeymap,...historyKeymap,indentWithTab]),
      EditorView.updateListener.of(u=>{
        if(u.docChanged){
          doc.text=u.state.doc.toString(); actions.changed();
          clearTimeout(timer); timer=setTimeout(paint,doc.text.length>200000?300:75);
        }
        if(u.docChanged || u.selectionSet) status(u.state);
      })
    ]
  });
  function sync(from,to){
    if(doc.mode!=="split" || syncing) return;
    syncing=true;
    const range=from.scrollHeight-from.clientHeight;
    if(range>0) to.scrollTop=from.scrollTop/range*(to.scrollHeight-to.clientHeight);
    scrollFrame=requestAnimationFrame(()=>{syncing=false;});
  }
  editor.scrollDOM.onscroll=()=>sync(editor.scrollDOM,preview);
  preview.onscroll=()=>sync(preview,editor.scrollDOM);
  function switchMode(mode){
    doc.mode=mode;root.dataset.mode=mode;
    root.querySelectorAll("[data-m]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.m===mode)));
    paint();
    if(mode!=="view"){editor.requestMeasure();editor.focus();}
    else preview.focus();
  }
  el("#f-mode").onclick=e=>{if(e.target.dataset.m)switchMode(e.target.dataset.m);};
  el(".md-bar").onmousedown=e=>e.preventDefault();
  el(".md-bar").onclick=e=>{const b=e.target.closest("[data-op]"); if(b)format(b.dataset.op);};
  el(".md-back").onclick=actions.close;
  el("#md-open").onclick=actions.open;
  el("#f-save").onclick=actions.save;
  el("#f-save-as").onclick=actions.copy;
  status(editor.state);switchMode("split");actions.changed();
  return {
    focus(){if(doc.mode==="view")preview.focus();else editor.focus();},
    destroy(){
      clearTimeout(timer);cancelAnimationFrame(scrollFrame);editor.destroy();
      root.classList.remove("md-active");delete root.dataset.mode;
    }
  };
}
