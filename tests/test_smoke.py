import socket
import threading
import time

import client
import server

TEST_HOST = "127.0.0.1"
TEST_PORT = 5599


def start_server():
    server.serve(TEST_HOST, TEST_PORT, 16)


def test_calc_and_cache():
    t = threading.Thread(target=start_server, daemon=True)
    t.start()
    time.sleep(0.3)

    with socket.create_connection((TEST_HOST, TEST_PORT), timeout=5.0) as sock:
        payload = {"mode": "calc", "data": {"expr": "sin(0)"}, "options": {"cache": True}}

        r1 = client.request(sock, payload)
        assert r1["ok"] and abs(r1["result"] - 0.0) < 1e-9
        assert r1["meta"]["from_cache"] is False

        r2 = client.request(sock, payload)
        assert r2["ok"] and abs(r2["result"] - 0.0) < 1e-9
        assert r2["meta"]["from_cache"] is True


if __name__ == "__main__":
    test_calc_and_cache()
    print("OK")
