"""Inspect real downloaded PDF against its actual calculation response."""
import json
import sys
from pathlib import Path
path = Path(sys.argv[1])
record = json.loads(Path(sys.argv[2]).read_text())
try:
    import pymupdf
    with pymupdf.open(path) as pdf:
        text = '\n'.join(page.get_text() for page in pdf)
    engine = 'PyMuPDF'
except ImportError:
    from pypdf import PdfReader
    text = '\n'.join(p.extract_text() for p in PdfReader(path).pages)
    engine = 'pypdf fallback; PyMuPDF installation unavailable'
assert record['business']['name'] in text
assert record['passport_id'] in text
assert f"{record['energy']['baseline_kwh']:,.2f}" in text
assert f"{record['emissions']['avoided']['kg_co2e']:,.2f}" in text
assert record['emissions']['factor_reference']['source_url'][:45] in text.replace('\n','')
assert 'Not independently verified' in text
assert record['verification_status'].replace('_',' ').title() in text.replace('\n',' ')
(path.parent/'pdf-inspection.json').write_text(json.dumps({'engine':engine,'valid':True,'business':record['business']['name']}))
print(engine+': PDF assertions passed')
