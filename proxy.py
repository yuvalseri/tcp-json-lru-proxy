# proxy.py
import argparse, socket, threading, json, collections, sys
from typing import Any, Dict


class LRUCache:
    """Minimal LRU cache based on OrderedDict."""

    def __init__(self, capacity: int = 128):
        self.capacity = capacity
        self._d = collections.OrderedDict()

    def get(self, key):
        if key not in self._d:
            return None
        self._d.move_to_end(key)
        return self._d[key]

    def set(self, key, value):
        self._d[key] = value
        self._d.move_to_end(key)
        if len(self._d) > self.capacity:
            self._d.popitem(last=False)


def main():
    ap = argparse.ArgumentParser(description="Caching JSON TCP proxy")
    ap.add_argument("--listen-host", default="127.0.0.1")
    ap.add_argument("--listen-port", type=int, default=5554)
    ap.add_argument("--server-host", default="127.0.0.1")
    ap.add_argument("--server-port", type=int, default=5555)
    ap.add_argument("--cache-size", type=int, default=128)
    args = ap.parse_args()

    proxy_cache = LRUCache(capacity=args.cache_size)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s: #יצירת socket לפי פרוטוקול TCP IPV4
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((args.listen_host, args.listen_port)) #חיבור
        s.listen(16) #מאזין
        print(f"[proxy] listening on {args.listen_host}:{args.listen_port} (Cache={args.cache_size})") #הדפסות לטרמינל
        print(f"[proxy] forwarding to {args.server_host}:{args.server_port}")

        while True: #לולאה שמקבלת חיבורים נכנסים חדשים מהלקוח
            c, addr = s.accept()
            threading.Thread(target=handle, args=(c, args.server_host, args.server_port, proxy_cache),
                             daemon=True).start() #עבור כל חיבור חדש של לקוח, נוצר תהליכון חדש


def handle(c: socket.socket, sh: str, sp: int, cache: LRUCache): #פונקציה שמטפלת בחיבור מתמשך יחיד בין לקוח לשרת
    try:
        server_socket = socket.create_connection((sh, sp)) #ניסיון התחברות לשרת
    except Exception as e:
        try:
            c.sendall(
                (json.dumps({"ok": False, "error": f"Proxy: Failed to connect to backend server: {e}"}) + "\n").encode(
                    "utf-8"))
        except Exception:
            pass
        return

    raw_client = b"" #נתונים מהלקוח
    raw_server = b"" #נתונים מהשרת

    with c, server_socket:  # החיבורים נשארים פתוחים עד סיום הבלוק
        try:
            while True:  # לולאה שמטפלת בהמשכיות החיבור מצד הלקוח
                client_chunk = c.recv(4096) #קבלת נתונים מהלקוח
                if not client_chunk:
                    break  # הלקוח סוגר את החיבור
                raw_client += client_chunk

                while b"\n" in raw_client:
                    line, _, rest = raw_client.partition(b"\n") #מבודד את השורה הראשונה
                    raw_client = rest

                    try:
                        msg = json.loads(line.decode("utf-8"))
                        cache_key = json.dumps(msg, sort_keys=True) #המפתח למטמון, הבקשה
                    except json.JSONDecodeError as e:
                        c.sendall(
                            (json.dumps({"ok": False, "error": f"Proxy Malformed JSON: {e}"}) + "\n").encode("utf-8"))
                        continue

                    mode = msg.get("mode")

                    is_cache_miss = False

                    if mode == "calc" and msg.get("options", {}).get("cache", True): #אם המצב הוא חישוב ואם הלקוח ביקש להשתמש במטמון
                        result = cache.get(cache_key)

                        if result is not None: #אם התוצאה לא ריקה ונמצאת במטמון
                            print(f"[proxy] Cache HIT")  # הפרוקסי מדפיס HIT


                            resp = {"ok": True, "result": result, "meta": {"from_cache": True}}
                            out = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8")
                            c.sendall(out) #הפרוקסי שולח את התגובה
                            continue  # הפרוקסי עובר לבקשה הבאה ולא עובר דרך השרת
                        else:
                            print(f"[proxy] Cache MISS") #מצב חישוב ואין תוצאה במטמון
                            is_cache_miss = True

                    server_socket.sendall(line + b"\n") # שולח את הבקשה לשרת

                    while True: #לולאה שמעבדת את המידע מהשרת
                        if b"\n" not in raw_server:
                            server_chunk = server_socket.recv(4096) #קבלת נתונים
                            if not server_chunk:
                                raise ConnectionError(
                                    "Server closed connection unexpectedly while proxy waiting for response.")
                            raw_server += server_chunk

                        if b"\n" in raw_server: #עובר על הנתונים מהשרת
                            resp_line, _, resp_rest = raw_server.partition(b"\n")
                            raw_server = resp_rest

                            try:
                                server_resp = json.loads(resp_line.decode("utf-8")) #התגובה מהשרת שמועברת לשפת פייתון
                            except json.JSONDecodeError:
                                c.sendall((json.dumps({"ok": False,
                                                       "error": "Proxy received malformed JSON from server."}) + "\n").encode(
                                    "utf-8"))
                                break

                            if mode == "calc" and server_resp.get("ok", False) and not server_resp.get("meta", {}).get(
                                    "from_cache", False): #אם במצב חישוב וגם התגובה לא הייתה במטמון
                                if msg.get("options", {}).get("cache", True):
                                    cache.set(cache_key, server_resp.get("result")) # שמירה של התוצאה במטמון הפרוקסי

                            c.sendall(resp_line + b"\n") # העברת התגובה ללקוח
                            break

        except ConnectionError as ce:
            print(f"[proxy-{c.getsockname()}] Connection error: {ce}", file=sys.stderr)
        except Exception as e:
            print(f"[proxy-{c.getsockname()}] Unexpected error: {e}", file=sys.stderr)
            try:
                c.sendall((json.dumps({"ok": False, "error": f"Proxy internal error: {e}"}) + "\n").encode("utf-8"))
            except Exception:
                pass


if __name__ == "__main__":
    main()