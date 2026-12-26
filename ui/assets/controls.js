// Prefer data-ui-action for new controls. Adapt existing buttons created by the
// different window renderers without replacing DOM nodes, labels or handlers.
(() => {
  'use strict';
  const actions = [
    ['delete', /^(?:удалить|в корзину)(?:\s|$)/i],
    ['edit', /^(?:изменить|править|редактировать)(?:\s|$)/i],
    ['create', /^(?:создать|добавить|новая|новый|новое)(?:\s|$)/i],
    ['view', /^(?:просмотр|предпросмотр|просмотреть|посмотреть)(?:\s|$)/i]
  ];
  const excluded = '[contenteditable=true],.cm-editor,#p-brain,#studio-nav,#bar,[aria-haspopup],[role=tablist],.tabs,.stabs,.mn-tabs,[data-tab],.tab,.oi,.card,.titem .tpin,[data-ui-ignore]';
  const screen = document.documentElement.dataset.window || document.documentElement.dataset.ui;
  const studio = screen === 'settings';
  const selector = 'button,a[href],input:not([type=hidden]),textarea,select,summary,[role=link],[role=button],[role=tab],#rd-body .steps li,.dws,.badge,.titem,.tab,.tprog .bar,.tbar';
  const taskHints = {
    running:'Выполняется. Откройте журнал, чтобы увидеть последние действия.',
    done:'Готово. Проверьте результат завершённой работы.',
    waiting:'Нужен ответ. Прочитайте вопрос агента, чтобы продолжить работу.',
    paused:'Работа на паузе. Проверьте состояние перед продолжением.',
    stopped:'Работа остановлена. Выполненные действия можно проверить в журнале.',
    sleeping:'Ожидание. Работа возобновится в указанное время.',
    failed:'Завершилось с ошибкой. Проверьте описание сбоя перед повторной попыткой.',
    error:'На этапе произошла ошибка. Подробности приведены под названием этапа.',
    run:'Этап выполняется. Дождитесь результата или запроса на подтверждение.',
    declined:'Действие отклонено. Агент не получил разрешение на выполнение.',
    warn:'Обнаружено предупреждение. Проверьте указанные условия перед продолжением.',
    ok:'Проверка пройдена. Дополнительных действий не требуется.',
    bad:'Обнаружена ошибка. Проверьте сообщение и повторите действие после исправления.',
    UP:'Сайт доступен по результатам проверки. Подробности есть в истории.',
    DOWN:'Сайт недоступен. Откройте историю проверок, чтобы определить причину.',
    UNKNOWN:'Данных пока недостаточно, чтобы определить доступность сайта.',
    CONFIG_ERROR:'Проверка требует настройки. Проверьте адрес и параметры сайта.',
    PAUSED:'Автоматические проверки приостановлены.',
    PENDING:'Проверяется возможный сбой. Дождитесь следующего результата.'
  };
  const editor = {
    copy:'Скопировать готовое изображение в буфер обмена в формате PNG.',
    'save-as':'Сохранить отдельную копию готового изображения в формате PNG.',
    note:'Добавить готовое изображение в заметки.',
    task:'Выбрать задачу и проверить текст поручения перед передачей изображения.',
    'task-target':'Выберите существующую задачу или оставьте вариант создания новой.',
    'task-text':'Опишите, что должен сделать агент с изображением.',
    'task-send':'Передать изображение и текст поручения агенту для выполнения.',
    fit:'Подобрать масштаб так, чтобы всю рабочую область было видно в окне.',
    'close-discard':'Закрыть окно без записи последних изменений. Несохранённые правки будут потеряны.',
    'close-retry':'Повторить сохранение последних изменений перед закрытием окна.',
    'close-stay':'Вернуться к редактированию и оставить несохранённые правки в окне.'
  };
  const windowHints = {
    canvas: {
      ...editor,
      documents:'Открыть ранее сохранённый холст из рабочей папки.',
      new:'Открыть новый холст для рисунка или схемы. Сохранённые холсты доступны в списке слева.',
      title:'Название для поиска холста в списке сохранённых документов.',
      images:'Выбрать один или несколько файлов PNG, JPEG или WebP и разместить их на холсте.',
      'paste-image':'Добавить картинку из буфера обмена на холст. Также можно нажать ⌘V или Ctrl+V.',
      import:'Открыть файл .excalidraw с редактируемыми объектами в отдельном холсте.',
      mermaid:'Ввести описание графа или блок-схемы и построить её из редактируемых фигур и стрелок.',
      number:'Добавить следующий порядковый номер к инструкции на холсте.',
      'diagram-source':'Введите код схемы Mermaid. Укажите блоки и соедините их стрелками, затем нажмите кнопку построения.',
      'diagram-apply':'Построить схему по введённому коду. Блоки и связи можно редактировать по отдельности.',
      'palette-target':'Выбрать, меняется цвет линий и текста или заливка фигур.',
      'palette-apply':'Применить выбранный цвет к выделению или использовать его для следующих фигур.',
      'palette-hex':'Введите шестнадцатеричный код цвета, например #006659.',
      'canvas-model-settings':'Перейти к настройкам и проверить доступность моделей для работы с изображениями.',
      'canvas-chat-toggle':'Показать или скрыть панель команд и историю обсуждения текущего холста.',
      'canvas-chat-input':'Опишите изменение. Для точного выбора выделите объект или назовите его номер.',
      'canvas-chat-send':'Отправить команду для текущего холста. Предложенные моделью правки можно проверить перед применением.',
      'canvas-chat-apply':'Применить предложенные изменения к объектам текущего холста.',
      'canvas-chat-dismiss':'Закрыть предложение, сохранив текущее содержимое холста.',
      'canvas-stop':'Остановить обработку текущей команды холста.',
      'canvas-recalculate':'Повторно обработать последнюю команду с учётом текущего состояния холста.',
      'cancel-upload':'Прервать передачу файла, пока она ещё не завершена.'
    },
    'visual-editor': {
      ...editor,
      'to-canvas':'Передать готовый PNG с пометками на существующий или новый холст.',
      original:'Показать исходный снимок без пометок в отдельном окне.',
      select:'Выбрать пометку для перемещения или изменения размера.',
      ArrowMarker:'Проведите стрелку от начальной точки к нужному объекту.',
      FrameMarker:'Обведите прямоугольной рамкой нужную часть снимка.',
      EllipseFrameMarker:'Выделите объект на снимке овальной рамкой.',
      HighlighterMarker:'Выделите часть изображения полупрозрачным маркером.',
      FreehandMarker:'Нарисуйте линию от руки поверх снимка.',
      TextMarker:'Укажите место на снимке и введите подпись.',
      number:'Добавить очередной номер шага инструкции.',
      CoverMarker:'Закройте область с личными данными и проверьте результат перед отправкой.',
      delete:'Удалить выделенную пометку. Исходный снимок останется без изменений.',
      crop:'Выбрать область снимка и проверить её границы перед обрезкой.',
      reset:'Сбросить пометки на снимке. Перед сбросом сохраните нужную копию.',
      full:'Показать снимок в масштабе 100 процентов.',
      undo:'Отменить последнее изменение пометок.', redo:'Вернуть последнее отменённое изменение.',
      'private-find':'Найти возможные личные данные и проверить предложенные области для скрытия.',
      'command-input':'Опишите, какую область снимка нужно отметить или скрыть.',
      'command-run':'Обработать команду и показать предложенные пометки для проверки.',
      'command-apply':'Применить выбранные пометки. Проверьте результат перед передачей снимка.',
      'crop-apply':'Оставить область внутри выбранных границ.',
      'crop-clear':'Вернуть полные границы исходного снимка.',
      'canvas-send':'Поместить изображение на выбранный холст и открыть его.'
    },
    'html-editor': {
      undo:'Отменить последнее изменение HTML-документа.',
      redo:'Вернуть последнее отменённое изменение документа.',
      visual:'Изменять текст и оформление прямо на странице.',
      preview:'Посмотреть, как будет выглядеть готовая страница.',
      code:'Открыть исходный код HTML для ручной правки.',
      blocks:'Выбрать элементы для добавления на страницу.',
      layers:'Посмотреть вложенность элементов и выбрать нужный блок страницы.',
      styles:'Изменить оформление выбранного элемента страницы.',
      save:'Сохранить изменения текущего HTML-документа.',
      'save-as':'Записать документ в отдельный файл с выбранным именем.',
      'ai-request':'Опишите нужные изменения в тексте или оформлении документа.',
      'ai-ask':'Отправить запрос на редактирование документа выбранной модели.',
      'insert-text-apply':'Преобразовать введённый текст в разметку HTML для вставки в документ.',
      'insert-text':'Открыть форму вставки текста в текущий документ.',
      'use-in-material':'Передать подготовленный HTML в редактор материала.'
    },
    capture:{
      go:'Сохранить текст и прикреплённые файлы. Нажмите Enter для быстрого сохранения.',
      t:'Введите заметку или укажите время напоминания вместе с текстом.',
      att:'Выбрать файлы для добавления к текущей записи.'
    },
    alarm:{
      all:'Открыть заметку со всеми вложениями этого напоминания.',
      x:'Подтвердить напоминание и закрыть окно. Также можно нажать Esc.',
      ok:'Отметить напоминание выполненным и закрыть окно. Можно нажать Enter или пробел.'
    },
    'screenshot-window':{'ss-close':'Закрыть окно просмотра снимка экрана.'},
    mobile:{
      send:'Отправить введённый текст и выбранные вложения помощнику.',
      who:'Выбрать облик помощника для текущего экрана.',
      'b-set':'Открыть настройки приложения и подключения к помощнику.',
      'r-pp':'Приостановить или продолжить воспроизведение радио.',
      'r-x':'Остановить воспроизведение и закрыть панель радио.',
      'talk-x':'Скрыть текущее сообщение с экрана разговора.',
      'b-kb':'Открыть клавиатуру для ввода текстового сообщения.',
      mic:'Начать голосовой ввод сообщения для помощника.',
      'b-hist':'Открыть историю сообщений текущего разговора.',
      'h-clear':'Начать разговор заново. Предварительно сохраните нужные сообщения.',
      'cl-inv':'Пригласить собеседника к общению.'
    },
    pad:{
      bold:'Включить или убрать полужирное начертание выделенного текста.',
      italic:'Включить или убрать курсив для выделенного фрагмента.',
      strike:'Зачеркнуть выделенный текст или снять зачёркивание.',
      link:'Указать адрес ссылки для выделенного фрагмента.',
      table:'Вставить таблицу в текущую заметку.',
      code:'Оформить фрагмент заметки как код.',
      'sz-m':'Уменьшить размер текста в редакторе заметок.',
      'sz-p':'Увеличить размер текста в редакторе заметок.',
      'ask-no':'Отказаться от предложенного действия и вернуться к заметке.'
    },
    prompter:{
      online:'Выбрать онлайн-встречу с голосом собеседников из приложения и вашим микрофоном.',
      live:'Выбрать очную встречу с записью участников через один микрофон.',
      auto:'Запрашивать подсказки автоматически при вопросах и возражениях собеседника.',
      manual:'Показывать подсказки только по вашему запросу во время встречи.',
      'b-close':'Закрыть окно суфлёра и вернуться к работе.',
      'to-brain':'Перейти к выбору модели помощника в настройках.',
      'sheet-x':'Закрыть панель настройки встречи.',
      'v-x':'Вернуться к настройкам без продолжения записи образца голоса.',
      'endask-no':'Продолжить текущую встречу без завершения записи.',
      'endask-yes':'Завершить текущую встречу и остановить запись.',
      'removeask-yes':'Переместить выбранную запись встречи в корзину.',
      'm-title':'Укажите название для поиска встречи в списке записей.',
      'm-goal':'Опишите ожидаемый результат встречи, чтобы подсказки учитывали вашу цель.',
      'm-consent':'Подтвердите, что предупредили участников о записи встречи.',
      'v-rec':'Записать образец вашего голоса для распознавания говорящего.',
      start:'Начать встречу с выбранными источниками звука и настройками снимков экрана.',
      ask:'Запросить подсказку с учётом текущего разговора и цели встречи.'
    },
    hud:{
      annb:'Открыть Студию и прочитать уведомление полностью.',
      'ask-model':'Выбрать модель, которая ответит на ваш запрос.',
      more:'Развернуть полный ответ и ход работы агента в отдельной панели.',
      y:'Разрешить указанное действие. Проверьте объект и параметры запроса.',
      n:'Отклонить запрошенное действие без выдачи разрешения.',
      'qm-app':'Выберите окно приложения, содержимое которого будет записываться.',
      'qm-region-pick':'Выделите прямоугольную область экрана, которая войдёт в запись.',
      'qm-interval':'Выберите интервал между снимками. Более частые кадры занимают больше места.',
      'qm-consent':'Подтвердите, что участники предупреждены о записи.',
      'qm-start':'Начать запись встречи с указанными настройками экрана и звука.'
    }
  };
  const canvasCommands = {
    remove:'Удалить выделенные объекты с холста. Отменить удаление можно сочетанием ⌘Z или Ctrl+Z.',
    clear:'Очистить текущий холст. Перед этим убедитесь, что все нужные объекты сохранены.',
    store:'Добавить выбранные объекты в библиотеку для повторной вставки.',
    plus:'Увеличить масштаб просмотра, сохранив размеры объектов.',
    minus:'Уменьшить масштаб просмотра, чтобы видеть больше объектов.'
  };
  const verbs = {
    delete:'Проверьте выбранный объект перед удалением. Сохраните нужные данные заранее.',
    create:'Начать создание нового элемента в текущем разделе.',
    edit:'Перейти к изменению выбранного объекта. Проверьте правки перед сохранением.',
    view:'Открыть выбранный объект для просмотра.'
  };
  function linkHint(el) {
    // Never echo URL credentials, parameters or private file paths in tooltips.
    const dest = el.dataset.ext || el.getAttribute('href') || '';
    if (dest.startsWith('#')) return 'Перейти к связанному разделу или объекту в приложении.';
    try {
      const url = new URL(dest);
      if (url.protocol==='https:' || url.protocol==='http:') {
        return (screen==='pad'?'Удерживайте ⌘ или Ctrl и нажмите, чтобы открыть ':'Открыть ссылку на ') + url.hostname + '. Перед переходом проверьте адрес сайта.';
      }
      if (url.protocol==='mailto:') return 'Открыть новое письмо с указанным получателем в почтовой программе.';
      if (url.protocol==='tel:') return 'Перейти к звонку по указанному номеру.';
    } catch {}
    return 'Перейти по ссылке к связанному ресурсу.';
  }
  const generated = new WeakMap();
  function describe(el, kind, label) {
    const current = el.getAttribute('title') || '';
    if (el.dataset.tip) return;
    const key=el.id || el.dataset.tool || el.dataset.c || el.dataset.mode || el.dataset.side || el.dataset.v;
    const detail=windowHints[screen]?.[key];
    if (current && current!==generated.get(el) && !(el.matches('.dw-button') && current===label)) {
      if (detail && current.length<24) el.title=current+'. '+detail;
      return;
    }
    let hint = '';
    if (el.matches('a[href],[role=link]')) hint=linkHint(el);
    else if (el.matches('.badge,.dws,#rd-body .steps li')) {
      const state=Array.from(el.classList).find(c=>Object.hasOwn(taskHints,c));
      hint=el.dataset.uiState==='attention' ? taskHints.waiting : taskHints[state];
    } else if (el.matches('.titem')) hint='Открыть задачу и посмотреть её план, журнал и результаты.';
    else if (el.matches('.tprog .bar,.tbar')) hint='Прогресс выполнения плана. В карточке задачи показаны завершённые и оставшиеся пункты.';
    // Settings has a dedicated field and action catalogue, including live hints.
    else if (studio && !el.matches('.tab')) return;
    else if (screen==='canvas' && el.dataset.command) hint=canvasCommands[el.dataset.command];
    else if (el.dataset.width) hint='Выбрать толщину линий в пикселях — '+el.dataset.width+'.';
    else if (el.dataset.size) hint='Установить размер текста в пикселях — '+el.dataset.size+'.';
    else if (el.dataset.canvasExample) hint='Вставить пример команды в поле ввода. Текст можно изменить перед отправкой.';
    else if (screen==='alarm' && el.dataset.m) hint='Отложить напоминание на '+el.dataset.m+' мин. Оно прозвучит повторно.';
    else if (el.matches('.tab,[role=tab],.tabs button')) hint='Показать содержимое вкладки «'+label+'» в этом окне.';
    else if (el.matches('summary')) hint='Развернуть или свернуть раздел «'+label+'».';
    else if (detail) hint=detail;
    else if (el.matches('input,textarea,select')) {
      const name = el.getAttribute('aria-label') || el.labels?.[0]?.firstChild?.textContent?.trim() || el.placeholder;
      if (el.type==='password') hint='Введите пароль. Не включайте его в снимки экрана или отчёты.';
      else if (el.type==='file') hint='Выберите файл на устройстве для добавления в текущем окне.';
      else if (name) hint=(el.matches('select')?'Выберите значение для поля «':'Поле «')+name.slice(0,90)+'».';
    } else if (kind) hint=label+'. '+verbs[kind];
    else if (label==='Отмена') hint='Закрыть текущую форму без применения изменений.';
    else if (label==='Закрыть' || label==='×' || label==='✕') hint='Закрыть текущую панель и вернуться к предыдущему экрану.';
    else if (label==='Понятно') hint='Закрыть сообщение и продолжить работу.';
    else if (label==='Скопировать текст') hint='Скопировать текст сообщения в буфер обмена, чтобы вставить его в другом окне.';
    else if (screen==='pad' && el.dataset.cs && el.querySelector('b')) hint='Применить схему «'+el.querySelector('b').textContent+'» к заголовкам и выделениям текста заметок.';
    else if (screen==='mobile' && el.dataset.w && el.querySelector('small')) hint=el.querySelector('small').textContent.trim();
    else if (label) hint=label;
    if (hint && hint!==current) {
      el.title=hint;
      generated.set(el,hint);
    }
  }
  function decorate(el) {
    if (!el.isConnected || el.closest('[contenteditable=true],.cm-editor,[data-ui-ignore]')) return;
    const button=el.matches('button');
    const text=el.matches('button,summary,.tab,[role=button],[role=tab]') ? el.textContent.trim().replace(/\s+/g,' ').slice(0,120) : '';
    const glyph=/^[×✕✎+＋]$/.test(text);
    const original=el.title!==generated.get(el) ? el.title : '';
    const label=el.getAttribute('aria-label') || (glyph ? '' : text) || original || el.dataset.tip || '';
    if (!button) { describe(el,null,label); return; }
    // A card, menu or tab may have the same title as an action.
    let action=el.dataset.uiAction;
    if (!action && !el.closest(excluded) && !el.querySelector('b,small,strong,div,img,input,textarea')) {
      action=actions.find(([,pattern])=>pattern.test(glyph || !text ? label : text))?.[0];
    }
    if (action) {
      if (el.dataset.uiKind!==action) el.dataset.uiKind=action;
      el.toggleAttribute('data-ui-glyph',glyph && !el.querySelector('svg'));
    } else if (el.hasAttribute('data-ui-kind')) {
      delete el.dataset.uiKind;
      el.removeAttribute('data-ui-glyph');
    }
    describe(el,action,label);
  }
  function collect(root, pending) {
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    if (root.matches(selector)) pending.add(root);
    if (root.childElementCount) root.querySelectorAll(selector).forEach(el => pending.add(el));
  }
  function init() {
    document.querySelectorAll(selector).forEach(decorate);
    const observer = new MutationObserver(records => {
      const pending = new Set();
      for (const change of records) {
        const node = change.target;
        if (node.matches(selector)) pending.add(node);
        if (change.type === 'childList') for (const added of change.addedNodes) collect(added, pending);
      }
      pending.forEach(decorate);
    });
    observer.observe(document.body, {subtree:true, childList:true,
      attributeFilter:['data-ui-action','aria-label','href','data-ext']});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',init,{once:true});
  else init();
})();
