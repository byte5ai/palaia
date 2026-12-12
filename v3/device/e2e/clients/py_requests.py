"""GET with requests; argv[1] is the URL. Prints the answer or the error."""

import os
import sys

import requests

url = sys.argv[1]
print("ENV HF_KEY=" + os.environ.get("HF_KEY", ""))
try:
    key = os.environ.get("HF_KEY", "")
    r = requests.get(url, headers={"Authorization": "Key " + key}, timeout=30)
except Exception as e:  # noqa: BLE001 - the test reads the message
    print("ERROR " + repr(e))
    sys.exit(3)
print(f"STATUS {r.status_code}")
print("ANSWER " + r.text)
