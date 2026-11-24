"""Deterministic PDF web preparation and text extraction for native tasks.

The workflow mirrors the proven LANMASTER pipeline: Ghostscript creates a
separate web copy, Poppler extracts and renders pages, and Tesseract retries
only pages whose existing text layer fails a conservative quality gate.
"""
from __future__ import annotations

import collections
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path


PROFILE_VERSION = 1
TEXT_QUALITY_VERSION = 2
EN_PROSE_WORDS = set(
    "the a an and or of for to in on with is are by from this that as at be not "
    "cable cables power installation product products data sheet instructions "
    "manual use used suitable technical specification specifications".split()
)


class PdfProcessingError(ValueError):
    """A clear, user-correctable PDF processing problem."""


def is_pdf_processing_command(text: str) -> bool:
    """Recognise the combined PDF task without stealing ordinary OCR requests."""
    value = str(text or "").lower().replace("ё", "е")
    pdf = bool(re.search(r"\b(?:pdf|пдф)\b", value))
    combined = bool(
        re.search(r"\b(?:обработ\w*|оптимиз\w*|подготов\w*)\b", value)
        or (re.search(r"\bс(?:жа|ож|жим)\w*\b", value) and re.search(r"\b(?:извле[кч]\w*|распозн\w*)\b", value))
    )
    return pdf and combined


def readable_document_text(value: str) -> bool:
    """Conservative LANMASTER quality gate; not a factual OCR guarantee."""
    value = value or ""
    if not value.strip():
        return False
    if len(re.findall(r"[\x00-\x08\x0b\x0e-\x1f\x7f\ufffd]", value)) / len(value) > 0.01:
        return False
    letters = re.findall(r"[^\W\d_]", value, re.U)
    if not letters:
        return False
    unusual = sum(not re.match(r"[a-zа-яё]", character, re.I) for character in letters)
    if unusual / len(letters) > 0.15:
        return False
    words = re.findall(r"[^\W\d_]+", value.lower(), re.U)
    long_words = [word for word in words if len(word) >= 3]
    if len(long_words) < 2 or len(long_words) / len(words) < 0.25:
        return False
    cyrillic = sum(bool(re.match(r"[а-яё]", character, re.I)) for character in letters)
    if len(long_words) >= 12 and cyrillic / len(letters) < 0.05:
        if len(EN_PROSE_WORDS.intersection(long_words)) < 2:
            return False
    mixed = sum(bool(re.search(r"[а-яё]", word) and re.search(r"[a-z]", word)) for word in long_words)
    if mixed / len(long_words) > 0.25:
        return False
    if len(long_words) >= 12 and not re.search(r"[а-яё]", value, re.I):
        if len(EN_PROSE_WORDS.intersection(words)) < 2:
            return False
    return True


def _tool(name: str, *, required: bool = True) -> str | None:
    path = shutil.which(name)
    if not path:
        for root in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"):
            candidate = Path(root) / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                path = str(candidate)
                break
    if not path and required:
        packages = {"gs": "Ghostscript", "pdftotext": "Poppler", "pdftoppm": "Poppler", "tesseract": "Tesseract"}
        raise PdfProcessingError(f"Не найден {packages.get(name, name)} ({name}). Установите системный пакет и повторите обработку.")
    return path


def _run(args: list[str], *, timeout: int = 180, cancel=None) -> bytes:
    try:
        process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False)
    except OSError as exc:
        raise PdfProcessingError(f"Не удалось запустить {Path(args[0]).name}: {exc}") from exc
    deadline = time.monotonic() + timeout
    while process.poll() is None:
        if cancel is not None and cancel.is_set():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
            raise PdfProcessingError("Обработка PDF отменена")
        if time.monotonic() >= deadline:
            process.kill()
            process.communicate()
            raise PdfProcessingError(f"{Path(args[0]).name} не завершился за {timeout} секунд")
        time.sleep(0.08)
    stdout, stderr = process.communicate()
    if process.returncode:
        detail = stderr.decode("utf-8", errors="replace").strip().splitlines()
        raise PdfProcessingError(f"{Path(args[0]).name}: {(detail[-1] if detail else 'ошибка обработки')[:500]}")
    return stdout


def _safe_stem(path: Path) -> str:
    value = re.sub(r"[\\/:*?\"<>|\x00-\x1f]+", "_", path.stem).strip(" ._")[:100]
    return value or "document"


def _split_pages(value: str, expected: int) -> list[str]:
    pages = value.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    pages = pages[:expected]
    pages.extend([""] * max(0, expected - len(pages)))
    return pages


def _pypdf_reader(path: Path):
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            try:
                result = reader.decrypt("")
            except Exception as exc:  # noqa: BLE001
                raise PdfProcessingError("PDF защищён паролем; сначала снимите защиту законным способом") from exc
            if not result:
                raise PdfProcessingError("PDF защищён паролем; сначала снимите защиту законным способом")
        return reader
    except PdfProcessingError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise PdfProcessingError(f"Не удалось прочитать PDF: {exc}") from exc


def _raw_pages(path: Path, page_count: int, *, cancel=None) -> tuple[list[str], str]:
    pdftotext = _tool("pdftotext", required=False)
    if pdftotext:
        raw = _run([pdftotext, "-layout", str(path), "-"], timeout=180, cancel=cancel).decode("utf-8", errors="replace")
        return _split_pages(raw, page_count), "Poppler pdftotext"
    reader = _pypdf_reader(path)
    return [page.extract_text() or "" for page in reader.pages], "pypdf"


def _tesseract_languages(cancel=None) -> tuple[str | None, list[str]]:
    tesseract = _tool("tesseract", required=False)
    if not tesseract:
        return None, ["Tesseract не найден: страницы без читаемого текстового слоя не распознаны."]
    raw = _run([tesseract, "--list-langs"], timeout=30, cancel=cancel).decode("utf-8", errors="replace")
    available = {line.strip() for line in raw.splitlines()[1:] if line.strip()}
    if {"rus", "eng"} <= available:
        return "rus+eng", []
    if "eng" in available:
        return "eng", ["Русский языковой пакет Tesseract не найден; OCR выполнен только на английском."]
    return None, ["В Tesseract не найден языковой пакет eng; OCR пропущен."]


def extract_text(source: str | Path, *, ocr: bool = True, cancel=None) -> dict:
    """Extract page-preserving text, retrying only suspicious pages with OCR."""
    source = Path(source).resolve()
    if not source.is_file() or source.suffix.lower() != ".pdf":
        raise PdfProcessingError("Выбранный файл не является PDF")
    with source.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise PdfProcessingError("Выбранный файл не является PDF")
    reader = _pypdf_reader(source)
    count = len(reader.pages)
    pages, backend = _raw_pages(source, count, cancel=cancel)
    language, warnings = _tesseract_languages(cancel=cancel) if ocr else (None, [])
    pdftoppm = _tool("pdftoppm", required=False) if language else None
    tesseract = _tool("tesseract", required=False) if language else None
    if language and not pdftoppm:
        warnings.append("Poppler pdftoppm не найден: страницы без текста не распознаны.")
    records, final_pages, ocr_pages = [], [], []
    for index, page in enumerate(pages, 1):
        method, candidate = "text", page
        if not readable_document_text(candidate) and language and pdftoppm and tesseract:
            try:
                with tempfile.TemporaryDirectory(prefix="dewiar-pdf-ocr-") as folder:
                    prefix = Path(folder) / "page"
                    _run([pdftoppm, "-f", str(index), "-l", str(index), "-r", "250", "-scale-to", "3500",
                          "-singlefile", "-png", str(source), str(prefix)], timeout=180, cancel=cancel)
                    candidate = _run([tesseract, str(prefix) + ".png", "stdout", "-l", language, "--psm", "3"],
                                     timeout=180, cancel=cancel).decode("utf-8", errors="replace")
                    method = "ocr"
            except PdfProcessingError as exc:
                warnings.append(f"Страница {index}: OCR не выполнен ({exc}).")
                method, candidate = "none", page
        readable = readable_document_text(candidate)
        cleaned = re.sub(r"[\x00-\x08\x0b\x0e-\x1f\x7f]", "", candidate).strip() if readable else ""
        if method == "ocr" and readable:
            ocr_pages.append(index)
        final_pages.append(cleaned)
        records.append({"page": index, "method": method if readable else "none", "quality": "readable" if readable else "suppressed",
                        "characters": len(cleaned)})
    text = "\n\n".join(f"--- Страница {index} ---\n{page or '[Текст не распознан]'}" for index, page in enumerate(final_pages, 1)) + "\n"
    return {"text": text, "pages": records, "page_count": count, "readable_pages": sum(bool(page) for page in final_pages),
            "ocr_pages": ocr_pages, "ocr_language": language or "", "text_backend": backend,
            "quality_version": TEXT_QUALITY_VERSION, "warnings": list(dict.fromkeys(warnings))}


def _link_count(reader) -> int:
    total = 0
    for page in reader.pages:
        for reference in page.get("/Annots", []):
            try:
                if reference.get_object().get("/Subtype") == "/Link":
                    total += 1
            except Exception:  # noqa: BLE001 - malformed annotations must not hide the whole PDF
                continue
    return total


def _snapshot(path: Path) -> dict:
    reader = _pypdf_reader(path)
    metadata = reader.metadata or {}
    return {
        "pages": len(reader.pages),
        "boxes": [tuple(float(value) for value in page.mediabox) for page in reader.pages],
        "rotations": [int(page.get("/Rotate", 0)) % 360 for page in reader.pages],
        "links": _link_count(reader),
        "metadata": {key: str(metadata.get(key) or "") for key in ("/Title", "/Subject", "/Keywords", "/Author")},
    }


def _inventory(value: str) -> collections.Counter[str]:
    return collections.Counter(character for character in value if not character.isspace())


def _verify_compressed(source: Path, candidate: Path, *, cancel=None) -> dict:
    left, right = _snapshot(source), _snapshot(candidate)
    if left["pages"] != right["pages"]:
        raise PdfProcessingError(f"После сжатия изменилось число страниц: {left['pages']} → {right['pages']}")
    for index, (source_box, output_box) in enumerate(zip(left["boxes"], right["boxes"]), 1):
        if any(abs(a - b) > 0.02 for a, b in zip(source_box, output_box)):
            raise PdfProcessingError(f"После сжатия изменилась геометрия страницы {index}")
    if left["rotations"] != right["rotations"]:
        raise PdfProcessingError("После сжатия изменился поворот страниц")
    if right["links"] < left["links"]:
        raise PdfProcessingError(f"После сжатия потеряны ссылки: {left['links']} → {right['links']}")
    if left["metadata"] != right["metadata"]:
        raise PdfProcessingError("После сжатия изменились Title/Subject/Keywords/Author")
    source_pages, _ = _raw_pages(source, left["pages"], cancel=cancel)
    output_pages, _ = _raw_pages(candidate, right["pages"], cancel=cancel)
    changed = [index for index, (a, b) in enumerate(zip(source_pages, output_pages), 1) if _inventory(a) != _inventory(b)]
    if changed:
        raise PdfProcessingError("После сжатия изменился текстовый слой на страницах: " + ", ".join(map(str, changed[:20])))
    return {"integrity": "passed", "page_geometry": "passed", "text_inventory": "passed",
            "source_links": left["links"], "output_links": right["links"]}


def compress_pdf(source: str | Path, output: str | Path, *, dpi: int = 150, mono_dpi: int = 300,
                 jpeg_quality: int = 84, cancel=None) -> dict:
    """Create an atomically verified web PDF, or preserve the source if it is smaller."""
    source, output = Path(source).resolve(), Path(output).resolve()
    if source == output:
        raise PdfProcessingError("Исходный и итоговый PDF должны быть разными файлами")
    if not 72 <= dpi <= 600 or not 72 <= mono_dpi <= 1200 or not 1 <= jpeg_quality <= 100:
        raise PdfProcessingError("Некорректный профиль сжатия PDF")
    gs = _tool("gs")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dewiar-pdf-web-") as folder:
        candidate = Path(folder) / "candidate.pdf"
        command = [gs, "-q", "-dBATCH", "-dNOPAUSE", "-dSAFER", "-sDEVICE=pdfwrite", "-dCompatibilityLevel=1.6",
                   "-dPDFSETTINGS=/ebook", "-dDetectDuplicateImages=true", "-dCompressFonts=true", "-dSubsetFonts=true",
                   "-dEmbedAllFonts=true", "-dAutoRotatePages=/None", "-dDownsampleColorImages=true",
                   "-dColorImageDownsampleType=/Bicubic", f"-dColorImageResolution={dpi}", "-dDownsampleGrayImages=true",
                   "-dGrayImageDownsampleType=/Bicubic", f"-dGrayImageResolution={dpi}", "-dDownsampleMonoImages=true",
                   "-dMonoImageDownsampleType=/Subsample", f"-dMonoImageResolution={mono_dpi}",
                   "-dAutoFilterColorImages=false", "-dAutoFilterGrayImages=false", "-dColorImageFilter=/DCTEncode",
                   "-dGrayImageFilter=/DCTEncode", f"-dJPEGQ={jpeg_quality}", f"-sOutputFile={candidate}", str(source)]
        _run(command, timeout=900, cancel=cancel)
        _run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-sDEVICE=nullpage", str(candidate)], timeout=300, cancel=cancel)
        source_size, candidate_size = source.stat().st_size, candidate.stat().st_size
        rejection = ""
        try:
            checks = _verify_compressed(source, candidate, cancel=cancel)
        except PdfProcessingError as exc:
            # A usable task result is still preferable to a failed batch, but an
            # unverified candidate must never escape as the advertised web copy.
            rejection = str(exc)
            checks = _verify_compressed(source, source, cancel=cancel)
        compressed = not rejection and candidate_size < source_size
        chosen = candidate if compressed else source
        staging = output.with_name(f".{output.name}.{os.getpid()}.tmp")
        try:
            shutil.copy2(chosen, staging)
            os.replace(staging, output)
        finally:
            staging.unlink(missing_ok=True)
    output_size = output.stat().st_size
    return {"source_bytes": source_size, "output_bytes": output_size,
            "reduction_percent": round((1 - output_size / source_size) * 100, 2), "compressed": compressed,
            "candidate_bytes": candidate_size, "candidate_rejected": rejection,
            "compression_note": ("Сжатая версия меньше исходника." if compressed else
                                 f"Кандидат сжатия отклонён проверкой ({rejection}); сохранена точная копия исходника."
                                 if rejection else "Сжатие увеличивало файл; сохранена точная копия исходника."),
            "dpi": dpi, "mono_dpi": mono_dpi, "jpeg_quality": jpeg_quality, **checks}


def _render_preview(path: Path, output: Path, *, cancel=None) -> Path | None:
    pdftoppm = _tool("pdftoppm", required=False)
    if not pdftoppm:
        return None
    prefix = output.with_suffix("")
    _run([pdftoppm, "-png", "-f", "1", "-l", "1", "-singlefile", "-r", "110", str(path), str(prefix)],
         timeout=180, cancel=cancel)
    rendered = prefix.with_suffix(".png")
    return rendered if rendered.is_file() else None


def _report_markdown(source: Path, web_pdf: Path, text_file: Path, report: dict) -> str:
    compression, extraction = report["compression"], report["extraction"]
    warnings = extraction.get("warnings") or []
    lines = [f"# Обработка PDF: {source.name}", "", "## Результат", "",
             f"- Web-PDF: `{web_pdf.name}`", f"- Извлечённый текст: `{text_file.name}`",
             f"- Страниц: {extraction['page_count']}",
             f"- Читаемый текст: {extraction['readable_pages']} стр.",
             f"- OCR: {len(extraction['ocr_pages'])} стр. ({extraction.get('ocr_language') or 'не использован'})",
             f"- Размер: {compression['source_bytes']} → {compression['output_bytes']} байт",
             f"- Уменьшение: {compression['reduction_percent']:.2f}%", f"- {compression['compression_note']}", "",
             "## Проверки", "", "- PDF целостен, число и геометрия страниц сохранены.",
             "- Поворот страниц, метаданные, текстовый слой и ссылки проверены.",
             "- Исходный файл не изменён; результат записан отдельно."]
    if warnings:
        lines.extend(["", "## Предупреждения", "", *[f"- {warning}" for warning in warnings]])
    lines.extend(["", "OCR — вспомогательное распознавание. Номера, даты и юридически значимые сведения сверяйте с оригиналом.", ""])
    return "\n".join(lines)


def process_pdf(source: str | Path, output_dir: str | Path, *, dpi: int = 150, mono_dpi: int = 300,
                jpeg_quality: int = 84, ocr: bool = True, cancel=None) -> dict:
    """Process one PDF and return paths plus a machine-readable report."""
    source, output_dir = Path(source).resolve(), Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = _safe_stem(source)
    web_pdf = output_dir / f"{stem}-web.pdf"
    text_file = output_dir / f"{stem}.txt"
    json_file = output_dir / f"{stem}-processing.json"
    markdown_file = output_dir / f"{stem}-processing.md"
    preview_file = output_dir / f"{stem}-web-preview.png"
    extraction = extract_text(source, ocr=ocr, cancel=cancel)
    text_file.write_text(extraction.pop("text"), encoding="utf-8")
    compression = compress_pdf(source, web_pdf, dpi=dpi, mono_dpi=mono_dpi, jpeg_quality=jpeg_quality, cancel=cancel)
    rendered = _render_preview(web_pdf, preview_file, cancel=cancel)
    report = {"version": PROFILE_VERSION, "source": source.name, "web_pdf": web_pdf.name, "text_file": text_file.name,
              "preview": rendered.name if rendered else "", "compression": compression, "extraction": extraction}
    json_file.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    markdown_file.write_text(_report_markdown(source, web_pdf, text_file, report), encoding="utf-8")
    return {"web_pdf": web_pdf, "text": text_file, "preview": rendered, "report_json": json_file,
            "report_markdown": markdown_file, "report": report}
