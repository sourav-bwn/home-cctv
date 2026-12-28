# Tests

Everything here runs offline. `python3 -m unittest discover -s tests` from the
repo root covers the whole suite; a single module runs with
`python3 -m unittest tests.test_bot -v`.

The termux binaries, the `telegram` package and the config file are stubbed, so
no test needs a phone, a camera, a bot token or a network connection.

| Module | Covers |
| --- | --- |
| `test_bot.py` | Web auth, sensor parsing, stream liveness, the auth gate and torch toggling |
| `test_handlers.py` | The Telegram command handlers: the authorization gate, `/start`, `/ping`, `/torch`, `/speak`, `/battery` |
| `test_security_issues.py` | The scan-to-issue script: finding markers, deduplication, paging, the guard rails and the issue body |

`test_handlers.py` imports `test_bot` for its stub setup, so running it alone
installs the same telegram stub and temp config.
