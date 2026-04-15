.PHONY: install install-dev run test lint clean

install:
	pip install -e .

install-dev:
	pip install -e ".[dev,pdfplumber,search]"

install-marker:
	pip install -e ".[marker]"

# 実行例: make run SOURCE="https://arxiv.org/abs/2401.12345" SLACK_USER="U123..."
run:
	python -m app.main run --source "$(SOURCE)" --slack-user "$(SLACK_USER)"

run-query:
	python -m app.main run --query "$(QUERY)" --slack-user "$(SLACK_USER)"

run-no-slack:
	python -m app.main run --source "$(SOURCE)" --no-slack

test:
	pytest tests/ -v

test-cov:
	pytest tests/ -v --cov=app --cov-report=term-missing

lint:
	ruff check app/ tests/

clean:
	rm -rf tmp/* outputs/__pycache__ app/__pycache__ .pytest_cache
	find . -name "*.pyc" -delete
