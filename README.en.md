# netdiag

A step-by-step CLI that pinpoints where a broken Wi-Fi / network connection
gets stuck. Sister project of
[rootdiag](https://github.com/dgtlchika/rootdiag).

## What it does

"Can't connect" has many possible causes. netdiag checks four stages in
order and prints a plain-language verdict (in Japanese) about where the
problem sits:

1. **Link** — does this device have a usable IP address? (APIPA-only = DHCP failure)
2. **Gateway** — can it ping the default gateway (router)?
3. **DNS** — can it resolve example.com?
4. **HTTPS reachability** — can it reach https://example.com/ ?

Stages that cannot run are reported honestly as "unverified" rather than
guessed.

## Principles

- **Read-only. It never changes any settings.**
- Python standard library only, single file (`netdiag.py`).
- Works on Linux / Termux / macOS / Windows.

## Usage

```sh
python3 netdiag.py            # human-readable report
python3 netdiag.py --json     # machine-readable output
python3 netdiag.py --timeout 3
```

Exit codes: `0` = all stages OK, `1` = some stage failed, `2` = could not run.

## Tests

```sh
python3 tests/run_tests.py
```

## License

MIT License
