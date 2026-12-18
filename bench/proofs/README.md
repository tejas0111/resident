# Packed prompt proofs

These are the exact requests that produced the headline runs, gzipped. Each one
decompresses to the bytes whose sha256 is recorded in the matching
`bench/runs/<scenario>.<arm>.json` under `pack.prompt_sha256`, and `make judge`
re-checks that.

```bash
gzip -dc bench/proofs/aiohttp-pool.whole.pack.md.gz | sha256sum
python3 -c "import json; print(json.load(open('bench/runs/aiohttp-pool.whole.json'))['pack']['prompt_sha256'])"
```

The prompts contain only public, Apache-2.0/MIT-licensed source text from the pinned
checkouts (aiohttp at `cd2f26d`, prometheus at `e4a0707`), packed by `resident.py pack`.
No secret-like file is included: the packer excludes them and says so in its log.
