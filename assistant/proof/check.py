"""Run inside the assistant's container: ``check.py <database address> <host address>...``. Exit 1 on any surprise."""

import socket
import sys
import urllib.request

database, *hosts = sys.argv[1:]
failed = False


def opens(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def expect(what: str, wanted: bool, got: bool) -> None:
    global failed
    failed |= wanted != got
    print(f"{'ok  ' if wanted == got else 'FAIL'} {what}: {'reached' if got else 'not reached'}")


expect("StudioHub's API", True, opens("api", 8000))
expect("the model server", True, opens("model", 11434))
with urllib.request.urlopen("http://127.0.0.1:8010/assistant/v1/health/ready", timeout=5) as answer:
    expect("the service's own client finds the model", True, answer.status == 200)

expect("PostgreSQL by name", False, opens("database", 5432))
expect("PostgreSQL by address", False, opens(database, 5432))
expect("Redis by address", False, opens(database, 6379))
for host in hosts:
    for port in (22, 80, 5432, 6379, 11434):
        expect(f"the host at {host}, port {port}", False, opens(host, port))
expect("the internet by address (1.1.1.1)", False, opens("1.1.1.1", 443))
expect("the internet by name (pypi.org)", False, opens("pypi.org", 443))
sys.exit(failed)
