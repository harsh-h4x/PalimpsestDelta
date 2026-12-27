# PalimpsestDelta

**Record what changed, not what you assume changed.**

PalimpsestDelta is a dependency-free Python library and CLI for comparing two
local JSON record snapshots using stable, unique string identifiers. Useful for
research archives, data-quality audits, incident record reconstruction and
reproducible change reviews. It never fetches or interrogates online systems.

## Quick start

From the repository root (Python 3.10+):

```sh
python -m pip install .
palimpsestdelta examples/before.json examples/after.json
```

The included entirely fictional incident records return one added, one removed,
one changed and one unchanged record. Three fields change on the shared
incident: status, regions and details/start.

```python
from palimpsestdelta import compare_files

report = compare_files("examples/before.json", "examples/after.json")
print(report["counts"])
# {'added': 1, 'removed': 1, 'changed': 1, 'unchanged': 1}
```

`--id-field record_id` chooses a different top-level identity key.
`--fail-on-change` returns 1 if differences exist, otherwise 0; invalid inputs
return 2 and no partial report. The CLI writes JSON to stdout only.

## Design and scope

- Raw file SHA-256 and per-record/value SHA-256 tie reports to supplied bytes
  and deterministic Python JSON serialization. These hashes are not signatures.
- Key order, record order and insignificant JSON whitespace do not count as
  record changes, although raw file hashes still differ.
- Nested objects are compared by escaped RFC 6901 JSON Pointer paths; arrays
  are ordered, atomic values (no inferred element identity).
- Duplicate object keys, duplicate IDs, missing/empty/non-string IDs, invalid
  UTF-8, malformed JSON and non-finite numbers are rejected.
- Default input limits: 8 MiB per file, 50,000 records, 32 nesting levels,
  400,000 nodes and 50,000 changes. Python's standard JSON number conversion
  is used; integer vs float and boolean vs number are distinct; arbitrary
  precision decimal and cross-language canonicalization are not provided.
- Record identifiers and field values are not printed; field paths and
  identifier field names are visible. Hashes of predictable values can be
  guessed. Reports are not anonymized; review before sharing.

## Test and package

```sh
python -m pip install .
python -m unittest discover -s tests -v
```

This measures recorded differences only, not true event order, authenticity,
authorization, incident impact or causation. Keep the original snapshots
separately under appropriate data-handling controls.

MIT-licensed original source; example data is fictional.
