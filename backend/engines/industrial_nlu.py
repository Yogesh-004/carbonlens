"""Evidence-first rules. No trained NLU model or calibrated confidence claimed.

Future classifiers can implement classify(text)->label and be registered through
CLASSIFIER; they must be trained on labelled real documents outside tests/fixtures.
"""
import re
from datetime import datetime

CLASSIFIER = None
NUM = r"([0-9]+(?:,[0-9]{2,3})*(?:\.[0-9]+)?)"
TYPES = {
    "electricity_bill": ("electricity", "billed units", "energy consumption", "kwh", "meter reading"),
    "diesel_bill": ("diesel", "hsd"),
    "petrol_receipt": ("petrol", "motor spirit", "gasoline"),
    "lpg_bill": ("lpg", "liquefied petroleum"),
    "production_record": ("production record", "production report", "production quantity", "output quantity"),
    "material_invoice": ("raw material", "cotton", "polyester", "steel", "yarn", "packaging"),
}
MATERIALS = {"cotton yarn": "cotton_yarn", "cotton fibre": "cotton_fibre", "cotton fiber": "cotton_fibre",
             "polyester yarn": "polyester_yarn", "polyester fibre": "polyester_fibre", "polyester fiber": "polyester_fibre",
             "steel": "steel", "paper packaging": "paper_packaging", "plastic packaging": "plastic_packaging"}
UNIT = r"(kWh|MWh|kilowatt\s*hours?|kg|kilograms?|tonnes?|tons?|litres?|liters?|ltr|L|m3|pieces?|pcs|units?)\b"

def number(value):
    return float(value.replace(',', ''))

def date_value(raw):
    for pattern in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y', '%d.%m.%Y', '%d %b %Y', '%d %B %Y', '%Y-%m'):
        try:
            value = datetime.strptime(raw.strip(), pattern)
            return value.strftime('%Y-%m') if pattern == '%Y-%m' else value.strftime('%Y-%m-%d')
        except ValueError:
            pass
    return None

def unit_value(value):
    value = value.lower().replace(' ', '')
    if value == 'mwh': return 'MWh'
    if value == 'kwh' or value.startswith('kilowatt'): return 'kWh'
    if value.startswith(('kg', 'kilogram')): return 'kg'
    if value.startswith('ton'): return 'tonne'
    if value.startswith(('lit', 'ltr')) or value == 'l': return 'L'
    if value == 'm3': return 'm3'
    return 'unit'

def parse_pages(pages):
    lines = [(p['page'], line.strip()) for p in pages for line in p['text'].splitlines() if line.strip()]
    text = '\n'.join(p['text'] for p in pages)
    lower = text.lower()
    scores = {kind: sum(1 for word in words if word in lower) for kind, words in TYPES.items()}
    kind = max(scores, key=scores.get) if max(scores.values(), default=0) else 'unknown'
    if CLASSIFIER is not None:
        kind = CLASSIFIER.classify(text)
    out = {key: None for key in ('document_number', 'consumer_id', 'supplier_name', 'invoice_date',
        'billing_period_start', 'billing_period_end', 'total_amount_inr', 'energy_tariff', 'production_quantity',
        'production_unit', 'electricity_consumption_kwh', 'fuel_type', 'fuel_quantity', 'fuel_unit',
        'material_name', 'material_quantity', 'material_unit', 'source_page')}
    evidence = {}
    warnings = []
    def extract(key, pattern, transform=lambda x: x.strip()):
        matches = []
        for page, line in lines:
            match = re.search(pattern, line, re.I)
            if match:
                try: value = transform(match.group(1))
                except (ValueError, TypeError): continue
                if value is not None:
                    matches.append((value, page, line))
        if matches:
            distinct = {str(m[0]) for m in matches}
            if len(distinct) != 1:
                warnings.append(f'Ambiguous {key}; review the source document.')
                return None
            out[key] = matches[0][0]
            evidence[key] = {'page': matches[0][1], 'text': matches[0][2], 'method': 'label_context_rule'}
        return out.get(key)

    extract('document_number', r'(?:invoice|bill|receipt)\s*(?:no\.?|number|#)\s*[:#-]?\s*([A-Z0-9][A-Z0-9/-]*)')
    extract('consumer_id', r'(?:consumer|account|service)\s*(?:no\.?|number|id)\s*[:#-]?\s*([A-Z0-9][A-Z0-9/-]*)')
    extract('supplier_name', r'(?:supplier|vendor|issued by)\s*[:\-]\s*(.+)')
    date_pattern = r'(\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}|\d{1,2}\s+[A-Za-z]+\s+\d{4})'
    extract('invoice_date', r'(?:invoice|bill|receipt)\s*date\s*[:\-]?\s*' + date_pattern, date_value)
    extract('billing_period_start', r'(?:period\s*(?:start|from)|billing\s*from|from)\s*[:\-]?\s*' + date_pattern, date_value)
    extract('billing_period_end', r'(?:period\s*(?:end|to)|billing\s*to|to)\s*[:\-]?\s*' + date_pattern, date_value)
    if not out['billing_period_end']:
        extract('billing_period_end', r'(?:billing\s*period|reporting\s*period|month)\s*[:\-]?\s*(\d{4}-\d{2})(?!-\d)', date_value)
    extract('total_amount_inr', r'(?:grand\s*total|total\s*(?:amount|bill|payable)|amount\s*(?:due|payable))\s*(?:\(?(?:INR|Rs\.?|₹)\)?)?\s*[:=\-]?\s*(?:INR|Rs\.?|₹)?\s*' + NUM, number)
    extract('energy_tariff', r'(?:energy\s*tariff|tariff|rate\s*per\s*kwh)\s*(?:\(INR/kWh\))?\s*[:=\-]?\s*(?:INR|Rs\.?|₹)?\s*' + NUM, number)
    items = []
    if kind == 'electricity_bill':
        # No bare number or amount fallback. Do not subtract meter readings:
        # multipliers, rollover and adjustments may be unknown.
        pattern = r'(?:billed\s*(?:units|consumption)|units\s*(?:billed|consumed)|(?:electricity|energy)\s*consumption|consumption\s*\(kWh\))\s*(?:\(kWh\))?\s*[:=\-]?\s*' + NUM + r'\s*(kWh|MWh|units?)?\s*$'
        quantities = []
        for page, line in lines:
            match = re.search(pattern, line, re.I)
            if match:
                quantity = number(match[1]) * (1000 if (match[2] or '').lower() == 'mwh' else 1)
                quantities.append((quantity, page, line))
        if len({q for q, _, _ in quantities}) == 1:
            quantity, page, line = quantities[0]
            out['electricity_consumption_kwh'] = quantity
            evidence['electricity_consumption_kwh'] = {'page':page,'text':line,'method':'billed_energy_label_and_unit'}
        elif quantities:
            warnings.append('Ambiguous electricity_consumption_kwh; review the source document.')
        if out['electricity_consumption_kwh'] is not None:
            items.append({'activity_type': 'grid_electricity', 'quantity': out['electricity_consumption_kwh'], 'unit': 'kWh', 'description': 'Billed electricity consumption'})
        else:
            warnings.append('No unambiguous billed electricity quantity. Meter readings and monetary amounts are not consumption.')
    elif kind in ('diesel_bill', 'petrol_receipt', 'lpg_bill'):
        fuel = {'diesel_bill': 'diesel', 'petrol_receipt': 'petrol', 'lpg_bill': 'lpg'}[kind]
        out['fuel_type'] = fuel
        candidates = []
        for page, line in lines:
            if re.search(r'quantity|qty|volume|\b' + fuel + r'\b', line, re.I) and not re.search('rate|price|amount', line, re.I):
                match = re.search(NUM + r'\s*' + UNIT, line, re.I)
                if match: candidates.append((number(match[1]), unit_value(match[2]), page, line))
        if len({(q, u) for q, u, _, _ in candidates}) == 1:
            q, u, page, line = candidates[0]
            out.update(fuel_quantity=q, fuel_unit=u)
            evidence['fuel_quantity'] = {'page': page, 'text': line, 'method': 'fuel_quantity_with_unit'}
            items.append({'activity_type': fuel, 'quantity': q, 'unit': u, 'fuel_type': fuel, 'description': fuel})
    elif kind in ('material_invoice', 'production_record'):
        key = 'production_quantity' if kind == 'production_record' else 'material_quantity'
        quantities = []
        for page, line in lines:
            match = re.search(r'(?:quantity|qty|output)\s*[:=\-]?\s*' + NUM + r'\s*' + UNIT, line, re.I)
            if match:
                quantities.append((number(match[1]), unit_value(match[2]), page, line))
        if len({(q,u) for q,u,_,_ in quantities}) == 1:
            q, u, page, line = quantities[0]
            out[key] = q
            out['production_unit' if kind == 'production_record' else 'material_unit'] = u
            evidence[key] = {'page': page, 'text': line, 'method': 'quantity_with_unit'}
        elif quantities:
            warnings.append('Multiple distinct quantities found; quantity left empty for review.')
        if kind == 'material_invoice':
            extract('material_name', r'(?:material|item|product)\s*[:\-]\s*([A-Za-z ]+)')
            material = next((v for k, v in MATERIALS.items() if k in lower), None)
            if out[key] is not None:
                items.append({'activity_type': material, 'quantity': out[key], 'unit': out['material_unit'], 'material_name': out['material_name'], 'description': out['material_name']})
    if kind == 'material_invoice':
        # Explicit item + quantity rows only. Never infer a quantity from price columns.
        detailed = []
        for page, line in lines:
            match = re.search(r'(?:material|item|product)\s*[:\-]\s*(.+?)\s+(?:quantity|qty)\s*[:=\-]?\s*' + NUM + r'\s*' + UNIT, line, re.I)
            if match:
                name, quantity, unit = match[1].strip(), number(match[2]), unit_value(match[3])
                material = next((value for key, value in MATERIALS.items() if key in name.lower()), None)
                detailed.append({'activity_type': material, 'quantity': quantity, 'unit': unit,
                    'material_name': name, 'description': name})
                evidence[f'line_items.{len(detailed)-1}.quantity'] = {
                    'page': page, 'text': line, 'method': 'explicit_material_row', 'value': quantity}
        if detailed:
            items = detailed
            if len(detailed) > 1:
                out['material_quantity'] = None
                out['material_unit'] = None
                warnings.append('Multiple material items extracted separately; no mixed-material total inferred.')
    for field in ('document_number', 'supplier_name', 'invoice_date', 'total_amount_inr'):
        if out[field] is None: warnings.append(f'{field} not established; left empty for review.')
    if not items and kind != 'production_record': warnings.append('No supported activity line established. Manual correction is required.')
    for key, item in evidence.items():
        item.update(value=item.get('value', out.get(key)), validation_status='requires_review', correction_history=[])
    for key, value in list(out.items()):
        if key not in evidence and key != 'source_page':
            evidence[key] = {'value': value, 'page': None, 'text': None,
                'method': 'classification_rule' if value is not None else 'not_established',
                'validation_status': 'requires_review' if value is not None else 'missing',
                'correction_history': []}
    out.update(document_type=kind, line_items=items, source_text=text, pages=pages, evidence=evidence,
               source_page=next(iter(evidence.values()))['page'] if evidence else None,
               extraction_warnings=warnings,
               quality={'method': 'deterministic_rule_coverage', 'fields_with_evidence': sum(v['text'] is not None for v in evidence.values()),
                        'review_required': True, 'calibrated_confidence': None},
               nlu={'method': 'rules', 'trained_model': False})
    return out
