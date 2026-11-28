PY=.venv/bin/python

setup:            ## create virtualenv and install dependencies
	python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

data:             ## generate synthetic source extracts (JSON, XML, CSV)
	$(PY) data/generate_data.py

up:               ## start PostgreSQL + Apache Superset
	docker compose up -d --build

etl:              ## extract -> staging -> core -> marts -> DQ checks
	$(PY) -m etl.run_etl

dashboard:        ## create Superset datasets, charts and dashboard
	$(PY) superset/bootstrap_dashboard.py

reports:          ## generate daily, weekly and monthly Excel reports
	for p in daily weekly monthly; do $(PY) -m reports.generate_report --period $$p; done

notebook:         ## execute the statistical analysis notebook
	.venv/bin/jupyter nbconvert --to notebook --execute --inplace notebooks/analysis.ipynb

test:
	$(PY) -m pytest -q tests

all: data up etl dashboard reports

.PHONY: setup data up etl dashboard reports notebook test all
