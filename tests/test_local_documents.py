from pathlib import Path
import pytest
from backend.engines.industrial_nlu import parse_pages
from backend.engines.document_providers import extract
from backend.engines.document_engine import DocumentError
from tools.make_test_documents import make

@pytest.fixture(scope='module')
def fixtures(tmp_path_factory):
    return make(tmp_path_factory.mktemp('test_documents'))

@pytest.mark.parametrize('name,quantity', [('electricity-1200.pdf',1200),('electricity-2400.pdf',2400),('scanned-electricity.png',2400),('scanned-electricity.pdf',2400)])
def test_local_extraction_real_pipeline(fixtures,name,quantity):
    result = extract(fixtures/name)
    assert result['provider'] == 'local'
    assert result['document_type'] == 'electricity_bill'
    assert result['electricity_consumption_kwh'] == quantity
    assert str(quantity) in result['evidence']['electricity_consumption_kwh']['text']
    assert result['line_items'][0]['unit'] == 'kWh'
    assert result['total_amount_inr'] == quantity*8+500
    assert result['nlu']['trained_model'] is False

def test_missing_quantity_never_uses_amount_or_readings(fixtures):
    result = extract(fixtures/'missing-quantity.pdf')
    assert result['electricity_consumption_kwh'] is None
    assert result['line_items'] == []
    assert result['total_amount_inr'] == 9800

def test_invalid_document(fixtures):
    with pytest.raises(DocumentError): extract(fixtures/'invalid.pdf')

@pytest.mark.parametrize('text,kind,field,expected', [
    ('TEST Diesel Receipt\nQuantity: 25 L', 'diesel_bill', 'fuel_quantity',25),
    ('TEST Petrol Receipt\nQuantity: 12 litres', 'petrol_receipt', 'fuel_quantity',12),
    ('TEST LPG Invoice\nQuantity: 19 kg', 'lpg_bill', 'fuel_quantity',19),
    ('TEST Raw material invoice\nMaterial: Cotton yarn\nQuantity: 200 kg', 'material_invoice','material_quantity',200),
    ('TEST Production Record\nProduction Quantity: 850 kg', 'production_record','production_quantity',850),
])
def test_document_rules(text,kind,field,expected):
    result = parse_pages([{'page':1,'text':text}])
    assert result['document_type'] == kind
    assert result[field] == expected
    assert result['evidence'][field]['page'] == 1

def test_ambiguous_energy_requires_review():
    result = parse_pages([{'page':1,'text':'TEST Electricity bill\nBilled Units: 1200 kWh\nBilled Units: 900 kWh'}])
    assert result['electricity_consumption_kwh'] is None
    assert any('Ambiguous' in w for w in result['extraction_warnings'])

@pytest.mark.parametrize('line,expected', [('Billed Units: 2 MWh',2000), ('Energy consumption: 900 INR',None), ('Energy consumption: 40 MJ',None)])
def test_energy_unit_context(line,expected):
    result=parse_pages([{'page':1,'text':'TEST Electricity bill\n'+line}])
    assert result['electricity_consumption_kwh'] == expected
