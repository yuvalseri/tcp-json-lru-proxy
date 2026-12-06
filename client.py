# client.py
import argparse, socket, json, sys
from typing import Any, Dict, List

PREDEFINED_EXPRS = [ #הגדרות וביטויים מוגדרים מראש
    "sqrt(25) / 5",
    "sin(pi/2) + cos(0)",
    "abs(-4)",
    "max(8, log(e*e))"
]

def request(s: socket.socket, payload: Dict[str, Any]) -> Dict[str, Any]: #הפונקציה אחראית על התקשורת בחיבור
    """Send a single JSON-line request and return a single JSON-line response."""
    try:
        data = (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8") #המידע מקודד לJSON
        s.sendall(data) #הנתונים נשלחים
        buff = b""
        while True: #לולאה שקוראת את הנתונים לתוך הbuffer
            chunk = s.recv(4096)
            if not chunk:
                return {"ok": False, "error": "Server closed connection."}
            buff += chunk #מוסיף כל פעם חתיכת מידע ל buffer
            if b"\n" in buff: # בדיקה שנקלטה שורה שלמה
                line, _, _ = buff.partition(b"\n")
                try:
                    return json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    return {"ok": False, "error": "Invalid JSON response from server."}
    except socket.timeout:
        return {"ok": False, "error": "Socket timeout."}
    except Exception as e:
        return {"ok": False, "error": f"Connection error: {e}"}


def main(): #הפונקציה צריכה להכיל את ממשק המשתמש, לאפשר בחירת מצב (calc/gpt), לקלוט את הנתונים מהמשתמש ולנהל לולאת התקשרות רציפה.
    ap = argparse.ArgumentParser(description="Client (calc/gpt over JSON TCP)") # Interactive Mode
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5555)
    ap.add_argument("--timeout", type=float, default=5.0, help="Socket timeout")
    args = ap.parse_args()

    try: #  (חיבור מתמשך) אתחול החיבור
        sock = socket.create_connection((args.host, args.port), timeout=args.timeout)  # יצירת חיבור מתמשך לשרת
        print(f"--- Connected to {args.host}:{args.port} ---")
    except Exception as e:
        print(f"Error connecting to server: {e}", file=sys.stderr)
        return

    with sock: #מבטיח שהsocket ייסגר כאשר הלולאה מסתיימת
        while True:
            print("\n--- Choose Mode ---") #מציג למשתמש אפשרויות בחירה
            print("1. Calculate Expression (calc)")
            print("2. Ask GPT (gpt)")
            print("3. Quit (q)")

            choice = input("Enter choice (1/2/3/q): ").strip().lower()

            if choice in ('3', 'q'): #אם בוחר ב3 או בQ נסגר החיבור לקוח
                print("Exiting client.")
                break

            if choice in ('1', 'calc'): #אם בוחר ב1 יהיה במצב חישוב
                mode = "calc"
            elif choice in ('2', 'gpt'): #אם בוחר ב2 יהיה במצב GPT
                mode = "gpt"
            else:
                print("Invalid choice. Please try again.")
                continue

            if mode == "calc": # אם במצב חישוב
                print("\n--- Calculate Mode ---")
                print("Predefined expressions:")
                for i, expr in enumerate(PREDEFINED_EXPRS):
                    print(f"{i + 1}. {expr}")

                expr_choice = input(f"Enter expression (1-{len(PREDEFINED_EXPRS)} or type your own): ").strip()

                try:
                    idx = int(expr_choice) - 1
                    if 0 <= idx < len(PREDEFINED_EXPRS): #בדיקה אם נבחר ביטוי מהרשימה המוגדרת
                        final_expr = PREDEFINED_EXPRS[idx]
                    else:
                        final_expr = expr_choice  # ביטוי שהמשתמש הקליד
                except ValueError:
                    final_expr = expr_choice

                use_cache_str = input("Use cache? (y/n, default y): ").strip().lower() #שאלה למשתמש האם להשתמש במטמון
                use_cache = use_cache_str not in ('n', 'no')

                payload = { #לפי הפרוטוקול JSON שהוגדר לנו במטלה
                    "mode": "calc",
                    "data": {"expr": final_expr},
                    "options": {"cache": use_cache}
                }

            elif mode == "gpt": #אם במצב GPT
                print("\n--- GPT Mode ---")
                prompt = input("Enter your prompt for GPT: ").strip()
                if not prompt:
                    print("Prompt cannot be empty.")
                    continue

                use_cache_str = input("Use cache? (y/n, default y): ").strip().lower() #במצב GPT מטמון כברירת מחדל
                use_cache = use_cache_str not in ('n', 'no')

                payload = { #לפי הפרוטוקול JSON שהוגדר לנו במטלה
                    "mode": "gpt",
                    "data": {"prompt": prompt},
                    "options": {"cache": use_cache}
                }

            print(f"Sending request: {json.dumps(payload)}") #שליחת הבקשה
            response = request(sock, payload) #התגובה

            print("\n<<< SERVER RESPONSE >>>")
            if response.get("ok"):
                print(f"Status: OK")
                print(f"Result: {response.get('result')}")
                if mode == "calc" and 'meta' in response:
                    cache_status = "HIT" if response['meta'].get('from_cache') else "MISS" #מדפיס HIT אם קיים במטמון ומדפיס MISS אם לא קיים במטמון
                    print(f"Meta: From Cache ({cache_status}), Took: {response['meta'].get('took_ms')}ms")
            else:
                print(f"Status: ERROR")
                print(f"Error: {response.get('error')}")

            print("<<< END RESPONSE >>>")


if __name__ == "__main__":
    main()
