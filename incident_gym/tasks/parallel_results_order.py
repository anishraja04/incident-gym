"""Thread pool results come back in finish order, and one failure loses the batch."""

from __future__ import annotations

import random
from pathlib import Path

from incident_gym.taskkit import replace, write

ID = "parallel-results-order"
TITLE = "Batch results are attached to the wrong items"
CATEGORY = "concurrency"
DIFFICULTY = "medium"
ENTRY = ("batch", "process_all")

PACKAGES = ["thumbs", "enrich", "scoring"]


def build(rng: random.Random, ws: Path) -> dict:
    pkg = rng.choice(PACKAGES)
    write(ws, f"{pkg}/__init__.py", '"""Batch processing."""\n')
    write(ws, f"{pkg}/work.py", '''
        """The per-item work. Slow items take longer; bad items raise ValueError."""

        import time


        def handle(item):
            time.sleep(item.get("cost_ms", 0) / 1000)
            if item.get("bad"):
                raise ValueError(f"cannot process {item['id']}")
            return {"id": item["id"], "size": len(str(item.get("payload", "")))}
        ''')
    write(ws, f"{pkg}/batch.py", f'''
        """Runs a batch of items through a thread pool.

        Contract: the result list has one entry per input item, in the same order as the input.
        A failed item gets {{"id": <id>, "error": "<message>"}} in its slot and the rest of the
        batch still runs.
        """

        from concurrent.futures import ThreadPoolExecutor, as_completed

        from {pkg}.work import handle


        def process_all(items, workers={rng.choice([4, 6, 8, 16])}):
            results = []
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futures = [pool.submit(handle, item) for item in items]
                for future in as_completed(futures):
                    results.append(future.result())
            return results
        ''')
    write(ws, "tests/test_batch.py", f'''
        import unittest

        from {pkg}.batch import process_all


        class BatchTest(unittest.TestCase):
            def test_single_worker(self):
                items = [{{"id": "a", "payload": "xx"}}, {{"id": "b", "payload": "yyy"}}]
                self.assertEqual(process_all(items, workers=1),
                                 [{{"id": "a", "size": 2}}, {{"id": "b", "size": 3}}])


        if __name__ == "__main__":
            unittest.main()
        ''')
    write(ws, "README.md", f"""
        # {pkg}

        Processes batches of items in parallel. Callers zip the results back onto their own
        list of items, so the order of the results must match the order of the input.

        Run the tests with `python -m unittest discover -s tests`
        """)
    symptom = rng.choice([
        "Since we raised the worker count from 1 to 4, customers see results attached to the "
        "wrong records. Some batches also fail completely when a single item is bad, which "
        "never used to lose the whole batch.",
        "Batch results get mixed up between items when the batch runs in parallel. Also, one "
        "bad item makes the whole batch fail. Both started after we switched to the thread "
        "pool.",
    ])
    return {"symptom": symptom, "module": f"{pkg}.batch"}


def probes(rng: random.Random, params: dict) -> list[dict]:
    out = []
    for i in range(5):
        n = rng.randint(5, 9)
        ids = [f"{rng.choice('kmpqrtz')}{rng.randint(100, 999)}" for _ in range(n)]
        ids = list(dict.fromkeys(ids))
        items = []
        for pos, item_id in enumerate(ids):
            items.append({"id": item_id, "payload": "x" * rng.randint(0, 30),
                          "cost_ms": (len(ids) - pos) * 25 + rng.randint(0, 5),
                          "bad": i % 2 == 1 and pos in (1, len(ids) - 2)})
        out.append({"module": params["module"], "items": items, "workers": 4})
    return out


CALL = '''
import importlib

def call(probe, tmp, ws):
    mod = importlib.import_module(probe["module"])
    try:
        result = mod.process_all([dict(i) for i in probe["items"]], workers=probe["workers"])
    except Exception as exc:
        return {"raised": type(exc).__name__}
    return [dict(r) for r in result]
'''


def expected(probe: dict, params: dict) -> list:
    out = []
    for item in probe["items"]:
        if item["bad"]:
            out.append({"id": item["id"], "error": f"cannot process {item['id']}"})
        else:
            out.append({"id": item["id"], "size": len(str(item["payload"]))})
    return out


def _file(params: dict) -> str:
    return params["module"].replace(".", "/") + ".py"


def solve(ws: Path, params: dict) -> None:
    replace(ws, _file(params), '''
                for future in as_completed(futures):
                    results.append(future.result())
        ''', '''
                for item, future in zip(items, futures):
                    try:
                        results.append(future.result())
                    except Exception as exc:
                        results.append({"id": item["id"], "error": str(exc)})
        ''')


def wrong_fix(ws: Path, params: dict) -> None:
    """Keep input order with pool.map, which still loses the whole batch on one failure."""
    replace(ws, _file(params), '''
                futures = [pool.submit(handle, item) for item in items]
                for future in as_completed(futures):
                    results.append(future.result())
        ''', '''
                results = list(pool.map(handle, items))
        ''')
