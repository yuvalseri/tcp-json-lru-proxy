# server.py
import argparse, socket, json, time, threading, math, os, ast, operator, collections
from typing import Any, Dict
from dotenv import load_dotenv # עבור GPT
from openai import OpenAI, APIError  # עבור GPT

load_dotenv() # לטעון את המשתנים מקובץ env.

OPENAI_CLIENT = None #אתחול משתנה לאחסון מופע של הלקוח של OpenAI
try:
    api_key = os.getenv("OPENAI_API_KEY") #לקרוא את הערך
    if api_key: #בדיקה האם המפתח נקרא ואם יש לו ערך
        OPENAI_CLIENT = OpenAI(api_key = api_key) #אם המפתח נמצא, נוצר מופע של הלקוח של OpenAI
    else:
        print("Warning: OPENAI_API_KEY not found")
except Exception as e:
    print(f"Warning: Could not initialize OpenAI client due to error: {e}")


class LRUCache: #מחלקת המטמון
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


_ALLOWED_FUNCS = {
    "sin": math.sin, "cos": math.cos, "tan": math.tan, "sqrt": math.sqrt,
    "log": math.log, "exp": math.exp, "max": max, "min": min, "abs": abs,
}
_ALLOWED_CONSTS = {"pi": math.pi, "e": math.e}
_ALLOWED_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg,
    ast.UAdd: operator.pos, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}

def _eval_node(node):
    """Evaluate a restricted AST node safely."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError("illegal constant type")
    if hasattr(ast, "Num") and isinstance(node, ast.Num):  # legacy fallback
        return node.n
    if isinstance(node, ast.Name):
        if node.id in _ALLOWED_CONSTS:
            return _ALLOWED_CONSTS[node.id]
        raise ValueError(f"unknown symbol {node.id}")
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_OPS:
        return _ALLOWED_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_OPS:
        return _ALLOWED_OPS[type(node.op)](_eval_node(node.left), _eval_node(node.right))
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS:
            raise ValueError("illegal function call")
        args = [_eval_node(a) for a in node.args]
        return _ALLOWED_FUNCS[node.func.id](*args)
    raise ValueError("illegal expression")

def safe_eval_expr(expr: str) -> float:
    """Parse and evaluate the expression safely using ast (no eval)."""
    tree = ast.parse(expr, mode="eval")
    return float(_eval_node(tree.body))

def call_gpt(prompt: str) -> str: # הפונקציה הזאת מקבלת פרומפט (שאילתת GPT), מעבדת את הבקשה, ומייצרת תגובה (פלט מילולי) ללקוח
    if OPENAI_CLIENT is None:
        return f"[STUB] GPT received: '{prompt[:50]}...'. Please set OPENAI_API_KEY in .env for real calls."
    try:
        completion = OPENAI_CLIENT.chat.completions.create( #שימוש בלקוח המאומת כדי ליצור שיחה חדשה
            model= "gpt-3.5-turbo", #בחירה באיזה מודל GPT להשתמש
            messages= [{"role": "user", "content": prompt}], # מגדיר את תוכן השיחה
            temperature= 0.7 #הגדרת רמת היצירתיות של התשובה
        )
        return completion.choices[0].message.content #החזרת ההודעה הראשונה כמחרוזת
    except APIError as e:
        print(f"GPT API Error: {e}")
        return f"GPT API Error: Please check your API key or usage limits. Details: {e.message}"
    except Exception as e:
        print(f"An unexpected error occurred during GPT call: {e}")
        return f"An unexpected error occurred during GPT call: {e}"


def handle_request(msg: Dict[str, Any], cache: LRUCache) -> Dict[str, Any]: # פונקציה שמקבלת את הודעת הJSON מהלקוח ומחזירה את התגובה הסופית. הפונקציה מיישמת את ה- calc ו- gpt
    mode = msg.get("mode") # להבין איזה מצב calc / gpt
    data = msg.get("data") or {} # הנתונים (ביטוי או פרומפט)
    options = msg.get("options") or {} # הגדרות כמו שימוש במטמון
    use_cache = bool(options.get("cache", True)) #

    started = time.time()
    cache_key = json.dumps(msg, sort_keys=True) # מחשב מפתח מזהה לבקשה

    if use_cache:
        hit = cache.get(cache_key) # בדיקה אם התוצאה כבר קיימת במטמון
        if hit is not None: # אם לא ריק, מחזיר תגובה (מהמטמון)
            return {"ok": True, "result": hit, "meta": {"from_cache": True, "took_ms": int((time.time()-started)*1000)}}

    try:
        if mode == "calc":
            expr = data.get("expr")
            if not expr or not isinstance(expr, str):
                return {"ok": False, "error": "Bad request: 'expr' is required (string)"}
            res = safe_eval_expr(expr) # אם התוצאה לא במטמון, אז קוראים לפונקציית החישוב
        elif mode == "gpt":
            prompt = data.get("prompt")
            if not prompt or not isinstance(prompt, str):
                return {"ok": False, "error": "Bad request: 'prompt' is required (string)"}
            res = call_gpt(prompt) #  קוראים לפונקציית GPT (מחזירה את התשובה שהתקבלה)
        else:
            return {"ok": False, "error": "Bad request: unknown mode"}

        took = int((time.time()-started)*1000)
        if use_cache:
            cache.set(cache_key, res) # אם החישוב הצליח, התוצאה נשמרת במטמון
        return {"ok": True, "result": res, "meta": {"from_cache": False, "took_ms": took}}
    except Exception as e:
        return {"ok": False, "error": f"Server error: {e}"}

def serve(host: str, port: int, cache_size: int): # פונקציה שאחראית על יצירת החיבור והאזנה
    cache = LRUCache(cache_size)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s: #יצירת socket עם פרוטוקול TCP ושימוש ב- IPV4.
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) #מאפשר שימוש חוזר בפורט
        s.bind((host, port)) #החיבור של הsocket לפורט ול- IP
        s.listen(16) #מאזין לחיבורים הנכנסים
        print(f"[server] listening on {host}:{port} (cache={cache_size})")
        while True: #לולאה לקבלת חיבורים (השרת חסום כל עוד לא מתקבל חיבור של לקוח חדש)
            conn, addr = s.accept() #כאשר חיבור מתקבל, יש החזרה של אובייקט socket וכתובת לקוח
            threading.Thread(target=handle_client, args=(conn, addr, cache), daemon=True).start() # thread - הוא בעצם תהליך חדש עבור כל חיבור נכנס

def handle_client(conn: socket.socket, addr, cache: LRUCache): #פונקציה שאחראית לניהול התקשורת מול לקוח אחד
    with conn: #מבטיח שהחיבור ייסגר אוטומטית כשהפונקציה מסתיימת
        try:
            raw = b"" # b"" - מצביע על כך שהלקוח סגר את החיבור ויוצאים מהלולאה באמצעות break (b""-מחרוזת בייטים ריקה)
            while True: #לולאת קריאה מתמשכת כל עוד הלקוח לא סוגר את החיבור
                chunk = conn.recv(4096) # קבלת נתונים מהsocket
                if not chunk: # chunk - מכיל את החבילה החדשה של בייטים
                    break
                raw += chunk # ה- raw זה מאגר נתונים של השרת (buffer)
                while b"\n" in raw: # מימוש של פרוטוקול JSON - אומר לנו היכן מסתיימת הודעת JSON אחת
                    line, _, rest = raw.partition(b"\n") #מבודד את השורה התקינה
                    raw = rest # משאיר את יתרת הבייטים בזיכרון
                    msg = json.loads(line.decode("utf-8")) # מתרגם את הבייטים לשפת פייתון
                    resp = handle_request(msg, cache) # מעביר את הבקשה לפונקצית handle
                    out = (json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8") # הופך את התגובה ל- JSON
                    conn.sendall(out) # שליחת תגובה ללקוח

        except Exception as e:
            try:
                conn.sendall((json.dumps({"ok": False, "error": f"Malformed: {e}"} ) + "\n").encode("utf-8"))
            except Exception:
                pass

def main(): # כניסה לתוכנית ואתחול ראשוני לפני הפעלת השרת
    ap = argparse.ArgumentParser(description="JSON TCP server (calc/gpt) — student skeleton")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5555)
    ap.add_argument("--cache-size", type=int, default=128)
    args = ap.parse_args()
    serve(args.host, args.port, args.cache_size)

if __name__ == "__main__":
    main()
