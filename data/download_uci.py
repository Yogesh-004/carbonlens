from pathlib import Path
import urllib.request, zipfile, io, csv
url = "https://archive.ics.uci.edu/static/public/851/steel+industry+energy+consumption.zip"
out = Path(__file__).resolve().parent / "data/real_training/industrial_energy"
out.mkdir(parents=True, exist_ok=True)
with urllib.request.urlopen(url, timeout=120) as r:
    raw = r.read()
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    names = [n for n in z.namelist() if n.lower().endswith(".csv")]
    if len(names) != 1: raise ValueError("Expected one CSV")
    data = z.read(names[0])
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    if len(rows) != 35040 or "Usage_kWh" not in rows[0]: raise ValueError("Unexpected dataset schema or row count")
    (out / "Steel_industry_data.csv").write_bytes(data)
print("Downloaded 35040 real steel observations; NOT a textile model dataset.")
