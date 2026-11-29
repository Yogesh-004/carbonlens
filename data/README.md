# CarbonLens real data pack — partial acquisition
No synthetic records. Merge data/ into the project; retain separate training and reference paths.

Included: 15 annual Bangladesh dyeing observations from MDPI Table 1 (CC BY 2022; F10 source formatting is irregular and must be reviewed), 8 selected BEE/SIDBI intervention records and one before/after equipment record, plus reference factors and templates carried from the previous pack (not independently reverified in this run). Source URLs included. Blank cells mean unavailable. Case figures are reported, not independently verified; PDF screenshot retrieval failed. Do not sum interventions across cases or use case costs as current quotations.

Run `python download_uci.py` from this package on an internet-connected machine. Download was blocked here; script is not a substitute for data. The UCI dataset is steel-domain only. ASI requires manual access; see data/dataset_availability.csv.

Do not train textile forecasts on annual aggregate observations or steel readings. Do not train on reference, templates or unverified records. Actual matched Indian textile time series is still required. No production model is ready from this pack alone. No real bills or licensed lifecycle factors are included.
