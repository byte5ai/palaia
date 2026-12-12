"""Calls the fake Higgsfield API with the official Python SDK (httpx)."""

import json
import os

import higgsfield_client

result = higgsfield_client.subscribe("e2e/text-to-image", arguments={"prompt": "palaia"})
print("ENV HF_KEY=" + os.environ.get("HF_KEY", ""))
print("ANSWER " + json.dumps(result, sort_keys=True))
