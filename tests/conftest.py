"""No simulator or Redis in unit tests: fetches fail fast and fall back to the fixed tables."""
import os

os.environ["SIMULATOR_URL"] = "http://127.0.0.1:9"
os.environ["REDIS_URL"] = ""
os.environ["MEMORY_URL"] = ""
