.PHONY: install uninstall dev-install lint type-check test hooks clean

hooks:
	git config core.hooksPath .githooks

install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"

lint:
	ruff check .
	ruff format --check .

type-check:
	mypy src/steam_game_watcher

test:
	pytest

clean:
	rm -rf build/ dist/ .pytest_cache/ .mypy_cache/ .ruff_cache/
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name "*.egg-info" -exec rm -rf {} +
