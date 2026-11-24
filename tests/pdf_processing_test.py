"""Focused checks for the native OCR + web-PDF processing workflow."""
import base64
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))

import pdf_processing as PDF
from engine_commands import CommandsMixin
from tasks import TaskManager


class Workspace:
    def __init__(self, root): self.root = Path(root)
    def ensure(self): self.root.mkdir(parents=True, exist_ok=True); return self.root


class Host:
    def __init__(self, root):
        self.workspace = Workspace(root)
        self.stopping = threading.Event(); self.stopping.set()
        self.events, self.announcements = [], []
    def persona_name(self): return "Тестовый помощник"
    def emit(self, *args, **kwargs): self.events.append((args, kwargs))
    def announce(self, text): self.announcements.append(text)
    def llm_profile(self): raise AssertionError("pdf-processing must not request a language model")


class PdfCommandTasks:
    def create_pdf_processing(self, files, goal=""):
        self.seen = {"files": files, "goal": goal}
        return type("CreatedTask", (), {"id":"pdf-task", "public":lambda _self:{"id":"pdf-task", "status":"running"}})()


class PdfCommandHarness(CommandsMixin):
    def __init__(self): self.tasks = PdfCommandTasks(); self.quick = []
    def _say_quick(self, text, source=""): self.quick.append((text, source))


class UploadTasks:
    def create_pdf_processing_from_paths(self, files, goal=""):
        self.seen = {"files":files, "goal":goal, "bytes":Path(files[0]["path"]).read_bytes()}
        return type("CreatedTask", (), {"public":lambda _self:{"id":"chunk-pdf", "status":"running"}})()


class UploadHarness(CommandsMixin):
    def __init__(self, root): self.workspace = Workspace(root); self.tasks = UploadTasks()


class PdfProcessingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dewiar-pdf-processing-test-")
        self.root = Path(self.temp.name)

    def tearDown(self): self.temp.cleanup()

    def test_command_is_explicitly_combined(self):
        self.assertTrue(PDF.is_pdf_processing_command("Лира, обработай PDF"))
        self.assertTrue(PDF.is_pdf_processing_command("Сожми PDF и извлеки текст"))
        self.assertFalse(PDF.is_pdf_processing_command("Извлеки текст из PDF"))
        self.assertFalse(PDF.is_pdf_processing_command("Сжать PDF"))

    def test_quality_gate_accepts_prose_and_rejects_garbage(self):
        self.assertTrue(PDF.readable_document_text("Техническая инструкция по монтажу кабельной трассы."))
        self.assertTrue(PDF.readable_document_text("The cable installation manual contains technical specifications."))
        self.assertFalse(PDF.readable_document_text("\ufffd\x00\x01 1 2 3"))

    def test_only_suspicious_page_uses_ocr(self):
        source = self.root / "scan.pdf"; source.write_bytes(b"%PDF-fixture")
        reader = type("Reader", (), {"pages":[object(), object()]})()
        calls = []
        def fake_run(args, **_kwargs):
            calls.append(args)
            if args[0] == "pdftoppm":
                Path(args[-1] + ".png").write_bytes(b"png")
                return b""
            if args[0] == "tesseract":
                return "Распознанная техническая страница каталога.".encode()
            raise AssertionError(args)
        with patch.object(PDF, "_pypdf_reader", return_value=reader), \
             patch.object(PDF, "_raw_pages", return_value=(["Монтаж кабельной трассы выполняется по инструкции.", "### 1 2 3"], "fixture")), \
             patch.object(PDF, "_tesseract_languages", return_value=("rus+eng", [])), \
             patch.object(PDF, "_tool", side_effect=lambda name, required=False: name), \
             patch.object(PDF, "_run", side_effect=fake_run):
            result = PDF.extract_text(source)
        self.assertEqual(result["ocr_pages"], [2])
        self.assertEqual([page["method"] for page in result["pages"]], ["text", "ocr"])
        self.assertEqual(sum(args[0] == "pdftoppm" for args in calls), 1)
        self.assertIn("Распознанная", result["text"])
        self.assertIn("--- Страница 2 ---", result["text"])

    def test_unverified_compression_candidate_falls_back_to_exact_source(self):
        source = self.root / "source.pdf"; source.write_bytes(b"%PDF-source-content")
        output = self.root / "source-web.pdf"
        passed = {"integrity":"passed", "page_geometry":"passed", "text_inventory":"passed",
                  "source_links":0, "output_links":0}
        def fake_run(args, **_kwargs):
            for value in args:
                if value.startswith("-sOutputFile="):
                    Path(value.split("=", 1)[1]).write_bytes(b"%PDF-smaller")
            return b""
        with patch.object(PDF, "_tool", return_value="gs"), patch.object(PDF, "_run", side_effect=fake_run), \
             patch.object(PDF, "_verify_compressed", side_effect=[PDF.PdfProcessingError("изменился текст"), passed]):
            result = PDF.compress_pdf(source, output)
        self.assertFalse(result["compressed"])
        self.assertEqual(output.read_bytes(), source.read_bytes())
        self.assertIn("изменился текст", result["candidate_rejected"])
        self.assertEqual(result["integrity"], "passed")

    def test_native_task_emits_pdf_text_preview_and_reports(self):
        manager = TaskManager(Host(self.root / "workspace"))
        source_bytes = b"%PDF-1.7 fixture"
        encoded = base64.b64encode(source_bytes).decode()
        def fake_process(source, output_dir, **_kwargs):
            output_dir = Path(output_dir); stem = Path(source).stem
            paths = {
                "web_pdf":output_dir / f"{stem}-web.pdf", "text":output_dir / f"{stem}.txt",
                "preview":output_dir / f"{stem}-preview.png", "report_json":output_dir / f"{stem}.json",
                "report_markdown":output_dir / f"{stem}.md",
            }
            paths["web_pdf"].write_bytes(b"%PDF-1.7 web")
            paths["text"].write_text("Извлечённый текст", encoding="utf-8")
            paths["preview"].write_bytes(b"png")
            report = {"compression":{"source_bytes":1024,"output_bytes":512,"reduction_percent":50.0,"compressed":True},
                      "extraction":{"page_count":2,"readable_pages":2,"ocr_pages":[2]}}
            paths["report_json"].write_text(json.dumps(report), encoding="utf-8")
            paths["report_markdown"].write_text("# Отчёт", encoding="utf-8")
            return {**paths, "report":report}
        with patch.object(PDF, "process_pdf", side_effect=fake_process):
            task = manager.create_pdf_processing([{"name":"catalog.pdf", "b64":encoded}], "Обработать PDF")
            deadline = time.time() + 10
            while task.thread and task.thread.is_alive() and time.time() < deadline: time.sleep(.02)
        self.assertEqual(task.status, "done", task.error)
        self.assertEqual(task.data["workflow"], "pdf-processing")
        self.assertEqual(task.data["pdf_reports"][0]["ocr"], 1)
        self.assertEqual(len(task.outputs), 6)
        self.assertTrue(any(row["path"].endswith("-web.pdf") for row in task.outputs))
        self.assertEqual((task.dir / task.data["pdf_inputs"][0]["path"]).read_bytes(), source_bytes)
        self.assertIn("50.00%", (task.dir / "outputs/pdf-processing-summary.md").read_text(encoding="utf-8"))

    def test_say_routes_pdf_processing_before_plain_text_extraction(self):
        harness = PdfCommandHarness()
        payload = base64.b64encode(b"%PDF-1.7 fixture").decode()
        result = harness._command("say", {"text":"Лира, обработай PDF", "files":[{"name":"guide.pdf", "b64":payload}]})
        self.assertEqual(result["id"], "pdf-task")
        self.assertEqual(harness.tasks.seen["files"][0]["name"], "guide.pdf")
        self.assertIn("web-копию", harness.quick[0][0])

    def test_large_pdf_upload_uses_bounded_chunks(self):
        harness = UploadHarness(self.root / "upload-workspace")
        payload = b"%PDF-1.7\nfixture"
        begun = harness._command("pdf_process_begin", {"name":"large.pdf", "size":len(payload)})
        sent = harness._command("pdf_process_chunk", {"upload_id":begun["upload_id"], "b64":base64.b64encode(payload).decode()})
        self.assertEqual(sent["received"], len(payload))
        result = harness._command("pdf_process_finish", {"upload_id":begun["upload_id"], "goal":"test"})
        self.assertEqual(result["id"], "chunk-pdf")
        self.assertEqual(harness.tasks.seen["bytes"], payload)
        self.assertFalse(Path(harness.tasks.seen["files"][0]["path"]).exists())


if __name__ == "__main__":
    unittest.main()
