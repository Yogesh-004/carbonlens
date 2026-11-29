"""CPU OCR adapters. Paddle is preferred when locally provisioned; no downloads.

Windows OCR is an offline fallback using installed Windows language packs.
"""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from .document_engine import DocumentError

WINDOWS_OCR = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime] | Out-Null
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($operation, $type) {
  $task = $method.MakeGenericMethod($type).Invoke($null, @($operation))
  $task.GetAwaiter().GetResult()
}
$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:CARBONLENS_OCR_FILE)) ([Windows.Storage.StorageFile])
$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($env:CARBONLENS_OCR_LANGUAGE))
if ($null -eq $engine) { throw 'Requested OCR language pack is not installed.' }
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = @($result.Lines | ForEach-Object { @{ text=$_.Text; words=@($_.Words | ForEach-Object { @{text=$_.Text; x=$_.BoundingRect.X; y=$_.BoundingRect.Y; width=$_.BoundingRect.Width; height=$_.BoundingRect.Height} }) } })
@{text=($result.Lines.Text -join "`n"); blocks=$lines; engine='windows_ocr'} | ConvertTo-Json -Depth 6 -Compress
$bitmap.Dispose()
$stream.Dispose()
'''

def _recognize_once(image: Path, language='en'):
    language_map = {'en': 'en-US', 'hi': 'hi-IN', 'ta': 'ta-IN'}
    if language not in language_map:
        raise DocumentError('Supported language requests: en, hi, ta; installed OCR packs are required.', 'language_unavailable', 422)
    engine = os.getenv('LOCAL_OCR_ENGINE', 'auto')
    processed = image
    temporary = None
    try:
        # Preserve original image. Optional preprocessing uses a private temp file.
        try:
            import cv2
            pixels = cv2.imread(str(image))
            if pixels is not None:
                gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
                # Preserve readable tonal detail; only enhance low-contrast scans.
                binary = gray
                if float(gray.std()) < 35:
                    binary = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
                if max(binary.shape) > 4000:
                    scale = 4000 / max(binary.shape)
                    binary = cv2.resize(binary, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                handle, name = tempfile.mkstemp(suffix='.png', dir=image.parent)
                os.close(handle)
                temporary = Path(name)
                cv2.imwrite(name, binary)
                processed = temporary
        except ImportError:
            pass
        # Explicit provisioning avoids an unexpected model download at first use.
        if engine == 'paddle':
            det, rec = os.getenv('PADDLE_DET_MODEL_DIR'), os.getenv('PADDLE_REC_MODEL_DIR')
            if not det or not rec:
                raise DocumentError('Set local Paddle detection and recognition model directories first.', 'ocr_models_missing', 503)
            try:
                from paddleocr import PaddleOCR
                ocr = PaddleOCR(use_gpu=False, lang=language, det_model_dir=det, rec_model_dir=rec, use_angle_cls=False, show_log=False)
                rows = ocr.ocr(str(processed), cls=False)[0] or []
                return {'text': '\n'.join(r[1][0] for r in rows), 'blocks': [{'text': r[1][0], 'polygon': r[0]} for r in rows], 'engine': 'paddleocr'}
            except ImportError as exc:
                raise DocumentError('PaddleOCR is not installed. Choose auto or install the documented CPU packages.', 'ocr_dependency_missing', 503) from exc
        tesseract = shutil.which('tesseract') or os.getenv('TESSERACT_CMD')
        if engine in ('auto', 'tesseract') and tesseract:
            lang = {'en': 'eng', 'hi': 'hin', 'ta': 'tam'}[language]
            result = subprocess.run([tesseract, str(processed), 'stdout', '-l', lang, '--psm', '6'], capture_output=True, text=True, encoding='utf-8', timeout=90)
            if result.returncode:
                raise DocumentError('Tesseract failed; check the installed language model.', 'ocr_failed', 503)
            return {'text': result.stdout, 'blocks': [], 'engine': 'tesseract'}
        if os.name == 'nt' and engine in ('auto', 'windows'):
            env = {**os.environ, 'CARBONLENS_OCR_FILE': str(processed.resolve()), 'CARBONLENS_OCR_LANGUAGE': language_map[language]}
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', WINDOWS_OCR], env=env,
                capture_output=True, encoding='utf-8-sig', timeout=90, creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode:
                raise DocumentError('Windows OCR failed or requested language pack is unavailable. Use English or manual entry.', 'ocr_unavailable', 503)
            return json.loads(result.stdout)
        raise DocumentError('No local OCR runtime. Install PaddleOCR with local weights or Tesseract; digital PDFs and manual entry remain available.', 'ocr_unavailable', 503)
    finally:
        if temporary: temporary.unlink(missing_ok=True)

def recognize(image: Path, language='en'):
    """Try original orientation first. Rotate only poorly recognized English pages.

    The selection score measures recognized domain words, not model confidence.
    Original bytes are never changed; geometries belong to the selected orientation.
    """
    from PIL import Image, ImageOps, UnidentifiedImageError
    import re
    def score(result):
        return len(re.findall(r"\b(?:electricity|invoice|bill|quantity|billed|units|consumption|supplier|production|diesel|petrol|lpg|material|total|date)\b", result.get('text', '').lower()))
    try:
        with Image.open(image) as source:
            if source.width * source.height > 40_000_000:
                raise DocumentError('Image exceeds 40 megapixels.', 'image_too_large', 413)
            source.verify()
        best = _recognize_once(image, language)
        best['rotation_degrees'] = 0
        if language != 'en' or score(best) >= 4:
            return best
        with Image.open(image) as source, tempfile.TemporaryDirectory(dir=image.parent) as folder:
            for angle in (90, 180, 270):
                path = Path(folder) / f'orientation-{angle}.png'
                ImageOps.exif_transpose(source).rotate(angle, expand=True).convert('RGB').save(path)
                candidate = _recognize_once(path, language)
                candidate['rotation_degrees'] = angle
                if score(candidate) > score(best): best = candidate
                if score(best) >= 4: break
        return best
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise DocumentError('Image is corrupted or exceeds safe decoding limits.', 'invalid_document', 422) from exc
    except subprocess.TimeoutExpired as exc:
        raise DocumentError('Local OCR timed out. Try a smaller image or manual entry.', 'ocr_timeout', 503) from exc


def read_pages(path: Path, language='en'):
    if path.suffix.lower() != '.pdf':
        result = recognize(path, language)
        return [{'page': 1, **result}]
    pages = []
    try:
        import pymupdf
    except ImportError:
        pymupdf = None
    try:
        if pymupdf:
            with pymupdf.open(path) as document:
                if len(document) > 20:
                    raise DocumentError('Local extraction supports up to 20 pages per document.', 'page_limit', 422)
                with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                    for index, page in enumerate(document):
                        text = page.get_text('text', sort=True)
                        if len(text.strip()) >= 20:
                            pages.append({'page': index + 1, 'text': text, 'engine': 'pymupdf_text', 'blocks': page.get_text('blocks', sort=True)})
                        else:
                            image = Path(folder) / f'{index}.png'
                            page.get_pixmap(dpi=180).save(image)
                            pages.append({'page': index + 1, **recognize(image, language)})
        else:
            # Explicit compatibility fallback when wheels cannot be installed.
            from pypdf import PdfReader
            document = PdfReader(path)
            if len(document.pages) > 20:
                raise DocumentError('Local extraction supports up to 20 pages.', 'page_limit', 422)
            for index, page in enumerate(document.pages):
                text = page.extract_text() or ''
                if len(text.strip()) >= 20:
                    pages.append({'page': index + 1, 'text': text, 'engine': 'pypdf_text_fallback', 'blocks': []})
                else:
                    import pypdfium2
                    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
                        image = Path(folder) / 'page.png'
                        with pypdfium2.PdfDocument(str(path)) as rendered:
                            rendered[index].render(scale=2.5).to_pil().save(image)
                        pages.append({'page': index + 1, **recognize(image, language)})
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError('Unreadable PDF or missing PDF renderer; use a valid PDF/image or manual entry.', 'invalid_document', 422) from exc
    return pages
