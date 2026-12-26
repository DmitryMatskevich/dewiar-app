"""PDF processing attachment action in an isolated HUD."""
import os
import shutil
import tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix="dewiar-pdf-processing-ui-") as folder, sync_playwright() as pw:
    ui = Path(folder) / "ui"; shutil.copytree(ROOT / "ui", ui)
    (ui / "assets/ai_help.js").write_text('''
      window.calls=[];window.api=()=>({});window.core={connected:true,_on:{},snapshot:null,
        on(k,f){(this._on[k]??=[]).push(f);return this},
        async call(cmd,args){calls.push([cmd,args]);
          if(cmd==='pdf_process_begin')return {upload_id:'pdf-upload',chunk_bytes:8};
          if(cmd==='pdf_process_chunk')return {received:8,size:16};
          if(cmd==='pdf_process_finish')return {id:'pdf-task',status:'running'};
          if(cmd==='task_read_result')return {text:'# PDF обработан',truncated:false};
          if(cmd==='task_preview_result')return {mime:'image/png',data:'iVBORw0KGgo='};
          if(cmd==='task_open_result')return {opened:true};
          return {};
        },async sendLater(cmd,args){calls.push([cmd,args]);return {}}};
    ''', encoding="utf-8")
    hud = ui / "hud.html"
    markup = hud.read_text(encoding="utf-8")
    hud.write_text(markup.replace("</body>", '<div id="test-banner">ТЕСТ PDF</div><script>document.title="ТЕСТ PDF"</script></body>'), encoding="utf-8")
    browser = getattr(pw, os.environ.get("DEWIAR_TEST_BROWSER", "chromium")).launch()
    page = browser.new_page(viewport={"width":620,"height":780})
    errors = []; page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(hud.as_uri()); page.wait_for_function("typeof addFiles === 'function'")
    page.evaluate("openAsk()")
    pdf = b"%PDF-1.7\nfixture data"
    page.locator("#a-file").set_input_files({"name":"catalog.pdf","mimeType":"application/pdf","buffer":pdf})
    button = page.get_by_role("button", name="Обработать PDF: извлечь текст и сжать")
    assert button.count() == 1
    assert "OCR" in button.get_attribute("title")
    button.click()
    page.wait_for_function("calls.some(x=>x[0]==='pdf_process_finish')")
    names = page.evaluate("calls.map(x=>x[0])")
    assert names.count("pdf_process_chunk") >= 2
    pdf_names = [name for name in names if name.startswith("pdf_process_")]
    assert pdf_names[0] == "pdf_process_begin" and pdf_names[-1] == "pdf_process_finish"
    page.evaluate("core._on.task.forEach(fn=>fn({task:{id:'pdf-task',workflow:'pdf-processing',status:'done',title:'Обработать PDF',outputs:[{path:'outputs/report.md',title:'Отчёт'},{path:'outputs/catalog-web.pdf',title:'web-PDF',source:'catalog.pdf'}]}}))")
    page.wait_for_function("document.querySelector('#bot').textContent.includes('PDF обработан')")
    assert page.locator("#bot").get_by_text("catalog.pdf → web-PDF").count() == 1
    assert not errors, errors
    browser.close()
print("ALL OK: PDF action, bounded upload, native result")
