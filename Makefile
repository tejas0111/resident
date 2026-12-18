.PHONY: test test-all judge fetch-checkouts manifest demo film checkpoint-demo set-repo-url zip clean bench bench-recorded bench-charts tour web web-test

test:
	python3 scripts/test_resident.py

judge:
	python3 scripts/judge.py

test-all:
	python3 scripts/test_resident.py
	python3 scripts/test_tour.py
	python3 scripts/test_ci_gate.py
	python3 scripts/test_seam.py
	python3 scripts/test_forks_example.py
	python3 web/test_server.py

fetch-checkouts:
	python3 scripts/fetch_checkouts.py

manifest:
	python3 scripts/resident.py manifest . --window 4000000

demo:
	python3 demo/brand_film.py --no-tts --fps 12 --out /data/tmp/resident-brand-preview.mp4

film:
	python3 demo/brand_film.py --out /data/workspace/resident-brand-film.mp4

checkpoint-demo:
	python3 scripts/resident.py zone --tokens 2700000 --window 4000000
	python3 scripts/resident.py check examples/checkpoint-example.md

set-repo-url:
	python3 scripts/set_repo_url.py "$(URL)"

bench-recorded:
	python3 scripts/bench.py import-recorded

bench-charts:
	python3 scripts/bench_charts.py

bench-ledger:
	python3 scripts/bench.py ledger

bench:
	python3 scripts/bench.py matrix --arms whole --jobs 2

tour:
	python3 scripts/tour.py

web:
	python3 web/server.py --port 8080

web-test:
	python3 web/test_server.py

zip:
	git archive --format=zip --prefix=resident/ -o ../resident-skill.zip HEAD

clean:
	rm -rf scripts/__pycache__ __pycache__
