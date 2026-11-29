"""Generated TEST documents only. Never imported by ML training."""
from pathlib import Path
from reportlab.pdfgen import canvas
from PIL import Image, ImageDraw, ImageFont

def make(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for name, units, period in [('electricity-1200',1200,'2025-04'),('electricity-2400',2400,'2025-05')]:
        lines = ['TEST / DEMO ELECTRICITY BILL - NOT A REAL INVOICE', 'Supplier: TEST Utility',
            f'Invoice Number: TEST-{units}', 'Consumer Number: TEST-0001', f'Invoice Date: {period}-28',
            f'Billing Period: {period}', 'Previous Meter Reading: 48200', 'Current Meter Reading: 50600',
            f'Billed Units: {units} kWh', 'Energy Tariff: 8 INR/kWh', f'Total Amount INR: {units*8+500}',
            'Generated functional test fixture. Not industrial training data.']
        pdf = canvas.Canvas(str(folder / f'{name}.pdf'))
        for index, line in enumerate(lines): pdf.drawString(40, 800-index*26, line)
        pdf.save()
        if units == 2400:
            image = Image.new('RGB', (1800, 1050), 'white')
            draw = ImageDraw.Draw(image)
            font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 28)
            for index, line in enumerate(lines): draw.text((45, 45+index*65), line, fill='black', font=font)
            image.save(folder / 'scanned-electricity.png')
            image.save(folder / 'scanned-electricity.pdf', 'PDF', resolution=150)
    pdf = canvas.Canvas(str(folder / 'missing-quantity.pdf'))
    for index,line in enumerate(['TEST ELECTRICITY BILL','Previous Meter Reading: 45000','Current Meter Reading: 49000','Total Amount INR: 9800']):
        pdf.drawString(40,800-index*30,line)
    pdf.save()
    (folder / 'invalid.pdf').write_bytes(b'%PDF-1.7 TEST invalid PDF, intentionally malformed')
    return folder

if __name__ == '__main__':
    import sys
    print(make(sys.argv[1] if len(sys.argv)>1 else 'test-artifacts/fixtures'))
