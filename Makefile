.PHONY: test cases dev pilot run hybrid raven report freeze

RUN = uv run $(if $(wildcard .env),--env-file .env)

test:
	uv run pytest -v

cases:
	uv run python -m outcomegap.cases.generator

dev:
	$(RUN) python -m outcomegap.runner.run dev
	$(RUN) python -m outcomegap.runner.run dev-hybrid

freeze:
	uv run python -c "import json; from outcomegap.evaluators.prompts import prompt_hashes; open('prompts.lock.json','w').write(json.dumps(prompt_hashes(), indent=2))"

pilot:
	$(RUN) python -m outcomegap.runner.run pilot

run:
	$(RUN) python -m outcomegap.runner.run main

hybrid:
	$(RUN) python -m outcomegap.runner.run hybrid

raven:
	$(RUN) python -m outcomegap.runner.run raven

report:
	uv run python -m outcomegap.analysis.report

real:
	$(RUN) python -m outcomegap.runner.run real

heldout:
	$(RUN) python -m outcomegap.runner.run heldout

stretch:
	uv run --group agentevals python -m outcomegap.analysis.stretch

ui:
	uv run python -m outcomegap.analysis.viewer
