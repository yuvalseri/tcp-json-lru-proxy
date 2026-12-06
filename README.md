# tcp-json-lru-proxy
Multi-threaded TCP proxy with an LRU cache sitting between a persistent CLI client and backend server.
# tcp-json-lru-proxy

Client, caching proxy, and backend server talking line-delimited JSON over persistent TCP sockets.

## Components

- `client.py` - interactive CLI over one persistent TCP connection (`calc` and `gpt` modes), with 4 predefined math expressions (`sqrt(25) / 5`, `sin(pi/2) + cos(0)`, `abs(-4)`, `max(8, log(e*e))`).
- `proxy.py` - multi-threaded TCP proxy (one thread per client) that serves repeated `calc` requests from an in-memory `OrderedDict` LRU cache and forwards misses to the server.
- `server.py` - multi-threaded backend that evaluates math safely via `ast` (no `eval`), keeps its own LRU cache for both `calc` and `gpt`, and calls OpenAI (`gpt-3.5-turbo`, `temperature=0.7`) or returns a `[STUB]` response when `OPENAI_API_KEY` is unset.

## Flow

```mermaid
sequenceDiagram
    participant C as Client
    participant P as Proxy (:5554)
    participant S as Server (:5555)

    C->>P: {"mode":"calc","data":{"expr":"abs(-4)"},"options":{"cache":true}}
    Note over P: Cache MISS
    P->>S: forward line
    S-->>P: {"ok":true,"result":4.0,"meta":{"from_cache":false,"took_ms":0}}
    Note over P: Store result in LRU
    P-->>C: response

    C->>P: same request
    Note over P: Cache HIT (works even if server stops)
    P-->>C: {"ok":true,"result":4.0,"meta":{"from_cache":true}}
```

## Protocol

One UTF-8 JSON object per `\n`:

```json
{"mode": "calc", "data": {"expr": "abs(-4)"}, "options": {"cache": true}}
{"ok": true, "result": 4.0, "meta": {"from_cache": false, "took_ms": 0}}
```

`gpt` uses `"data": {"prompt": "..."}`. Proxy cache hits omit `meta.took_ms`.

## Safe math support (`calc`)

- Functions: `sin`, `cos`, `tan`, `sqrt`, `log`, `exp`, `max`, `min`, `abs`
- Constants: `pi`, `e`
- Operators: `+`, `-`, `*`, `/`, `//`, `%`, `**`, unary `+`/`-`

## CLI flags

| Script | Flag | Default |
| --- | --- | --- |
| `server.py` | `--host` / `--port` / `--cache-size` | `127.0.0.1` / `5555` / `128` |
| `proxy.py` | `--listen-host` / `--listen-port` | `127.0.0.1` / `5554` |
| `proxy.py` | `--server-host` / `--server-port` / `--cache-size` | `127.0.0.1` / `5555` / `128` |
| `client.py` | `--host` / `--port` / `--timeout` | `127.0.0.1` / `5555` / `5.0` |

## Run

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

`.env` is optional (only needed for live `gpt` responses). Open three terminals:

```bash
python server.py
python proxy.py
python client.py --port 5554
```

`client.py` defaults to `--port 5555` (direct to server); pass `--port 5554` to go through the proxy. For live `gpt` calls, raise `--timeout` (e.g. `--timeout 15`).

## Limitations

- `LRUCache` has no `threading.Lock`, even though both `proxy.py` and `server.py` share it across client threads.
- Cache keys use `json.dumps(msg, sort_keys=True)`, so omitting `options` vs sending `"options": {"cache": true}` creates separate entries.
