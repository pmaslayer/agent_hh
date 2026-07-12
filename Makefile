.PHONY: lint lint\:architecture lint\:architecture\:imports lint\:architecture\:filesystem verify\:release

lint:
	python -m scripts.commands lint

lint\:architecture:
	python -m scripts.commands lint:architecture

lint\:architecture\:imports:
	python -m scripts.commands lint:architecture:imports

lint\:architecture\:filesystem:
	python -m scripts.commands lint:architecture:filesystem

verify\:release:
	python -m scripts.commands verify:release
