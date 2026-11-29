"""Interfaces for future models; no weights are trained or loaded by default.

A classification implementation can be assigned to industrial_nlu.CLASSIFIER.
NER implementations should return spans, never ungrounded generated fields.
"""
from dataclasses import dataclass
from typing import Protocol

@dataclass(frozen=True)
class EvidenceSpan:
    label: str
    start: int
    end: int
    text: str

class DocumentClassifier(Protocol):
    def classify(self, text: str) -> str: ...

class IndustrialEntityExtractor(Protocol):
    def entities(self, text: str) -> list[EvidenceSpan]: ...

def validate_spans(text: str, spans: list[EvidenceSpan]) -> list[EvidenceSpan]:
    return [span for span in spans if 0 <= span.start < span.end <= len(text)
            and text[span.start:span.end] == span.text]

TRAINING_STATUS = {
    'trained': False,
    'reason': 'No adequate labelled real industrial document corpus supplied.',
    'default': 'Deterministic industrial NLU rules with source evidence.',
    'future_models': ['TF-IDF + LogisticRegression', 'spaCy NER'],
    'requirements': ['Document-level labels/spans and provenance', 'Consent for training',
                     'Held-out documents split by supplier/template', 'No TEST or DEMO fixtures'],
}
