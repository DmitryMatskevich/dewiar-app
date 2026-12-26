/* Conservative inline RU/EN correction. Do not monitor system input or send words to a service. */
window.draftLayout = (() => {
  const en="\u0060qwertyuiop[]asdfghjkl;'zxcvbnm,.", ru="ёйцукенгшщзхъфывапролджэячсмитьбю";
  const words = new Set((
    "привет здравствуйте спасибо пожалуйста добрый доброе утро вечер день сегодня завтра вчера " +
    "нужно надо можно сделать сделай создать создай запусти найти найди проверь проверить " +
    "напиши написать открой покажи добавь отправь подготовь составь объясни собери сравни исправь " +
    "письмо ответ почта задачи задачу задача встреча встречи встречу проект проекта новый новая " +
    "новое файл файлы папку текст документ документы отчет отчёт план список время календарь " +
    "напомни приветствую данные вопросы запрос только потом сейчас сколько когда почему какой " +
    "фотографии картинки видео работа работы помощь ссылку ошибка ошибки изменить удалить " +
    "hello thanks please create check open file files task tasks meeting today tomorrow email " +
    "draft write project update report text document search test list send read delete change fix"
  ).split(" "));
  function convert(source) {
    const reverse = (source.match(/[а-яё]/gi)||[]).length > (source.match(/[a-z]/gi)||[]).length;
    const [from,to] = reverse ? [ru,en] : [en,ru];
    return Array.from(source,c=>{
      const i=from.indexOf(c.toLowerCase());
      if (i<0) return c;
      return c===c.toLowerCase()?to[i]:to[i].toUpperCase();
    }).join("");
  }
  function bind(field, enabled) {
    let last = null;
    field.addEventListener("input",e=>{
      last=null;
      if (!enabled() || e.isComposing || e.inputType!=="insertText" || e.data!==" ") return;
      const end=field.selectionStart;
      const typed=field.value.slice(0,end-1).match(/(?:^|\s)([a-zа-яё]{3,24})$/i)?.[1];
      if (!typed || words.has(typed.toLowerCase()) || /[A-ZА-ЯЁ]/.test(typed.slice(1))) return;
      const fixed=convert(typed);
      if (!words.has(fixed.toLowerCase())) return;
      const start=end-typed.length-1;
      field.setRangeText(fixed,start,end-1,"preserve");
      last={end,start,typed,value:field.value};
    });
    field.addEventListener("keydown",e=>{
      if (last && e.key==="Backspace" && !e.ctrlKey && !e.metaKey && !e.altKey &&
          field.selectionStart===last.end && field.selectionEnd===last.end && field.value===last.value) {
        e.preventDefault();
        field.setRangeText(last.typed,last.start,last.end-1,"preserve");
        field.dispatchEvent(new Event("input",{bubbles:true}));
      }
      last=null;
    });
    field.addEventListener("blur",()=>{last=null;});
  }
  return {bind,convert};
})();
