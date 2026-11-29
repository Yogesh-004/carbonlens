"""Provider registry: local by default, remote providers only by explicit choice."""
import os
from . import document_engine, industrial_nlu, local_ocr
from ..config import DOCUMENT_ALLOW_EXTERNAL
from ..models.schemas import ExtractedDocument
from pydantic import ValidationError

def extract(path, provider='local', language='en'):
    if provider == 'manual':
        result = {'document_type': 'unknown', 'extraction_warnings': ['Manual entry selected; no extraction performed.'], 'line_items': []}
    elif provider == 'gemini':
        if not DOCUMENT_ALLOW_EXTERNAL:
            raise document_engine.DocumentError('External extraction is disabled in this environment.', 'external_disabled', 403)
        result = document_engine.extract_with_gemini(path, path.suffix.lower())
    elif provider == 'tinyllama':
        from .tinyllama_engine import interpret
        result = interpret(local_ocr.read_pages(path, language))
    elif provider in ('local', 'ollama'):
        pages = local_ocr.read_pages(path, language)
        result = industrial_nlu.parse_pages(pages)
        if not result['source_text'].strip():
            raise document_engine.DocumentError('No readable text found; use manual entry.', 'no_text', 422)
        if provider == 'ollama':
            import httpx
            model = os.getenv('OLLAMA_MODEL')
            if not model:
                raise document_engine.DocumentError('Set OLLAMA_MODEL to an already installed model. No model is downloaded.', 'ollama_unavailable', 503)
            try:
                response = httpx.post('http://127.0.0.1:11434/api/generate', json={
                    'model': model, 'stream': False, 'format': 'json',
                    'prompt': document_engine.EXTRACTION_PROMPT + '\nDocument text:\n' + result['source_text'],
                    'options': {'temperature': 0}}, timeout=90)
                response.raise_for_status()
                import json
                suggested = ExtractedDocument.model_validate(json.loads(response.json()['response'])).model_dump()
                # A local model may suggest fields, but cannot override supported evidence.
                result['model_suggestions'] = suggested
                result['extraction_warnings'].append('Ollama suggestions retained for review; only rule-supported fields populate activities.')
            except Exception as exc:
                raise document_engine.DocumentError('Local Ollama request failed. Choose the local rules provider.', 'ollama_unavailable', 503) from exc
    else:
        raise document_engine.DocumentError('Unknown extraction provider.', 'provider_invalid', 422)
    result.setdefault('provider', provider)
    result['language_requested'] = language
    try:
        return ExtractedDocument.model_validate(result).model_dump()
    except ValidationError as exc:
        raise document_engine.DocumentError('Provider returned invalid structured fields. Review or enter the values manually.', 'extraction_invalid_fields', 422) from exc
