.PHONY: rebuild verify preview schema
PYTHON ?= python

rebuild:
	$(PYTHON) scripts/build.py
	$(PYTHON) tests/reconcile.py
	$(PYTHON) scripts/workbook.py
	$(PYTHON) tests/check_workbook.py
	$(PYTHON) scripts/preview.py

verify:
	$(PYTHON) tests/reconcile.py
	$(PYTHON) tests/check_workbook.py

preview:
	$(PYTHON) scripts/preview.py

schema:
	$(PYTHON) tests/schema.py
