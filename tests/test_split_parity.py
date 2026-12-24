"""The live preview (static/split.js) and the server (money.py) must give the same cents to the same people."""
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest
from app.money import SplitError, split_amounts

JS = Path(__file__).resolve().parent.parent / "finance" / "app" / "static" / "split.js"


def cases():
    rnd = random.Random(7)
    for _ in range(3000):
        total = rnd.choice([1, 2, 100, rnd.randint(1, 10**4), rnd.randint(1, 10**9)])
        ids = rnd.sample(range(1, 40), rnd.randint(1, 7))
        mode = rnd.choice(["equal", "shares", "percent", "exact", "items"])
        c = {"total": total, "mode": mode, "members": sorted(ids), "values": {}, "items": []}
        if mode == "shares":
            c["values"] = {i: rnd.choice([0, 1, 2, 0.5, 1.25, 3.333]) for i in ids}
        elif mode == "percent":
            cuts = sorted(rnd.randint(0, 10000) for _ in ids[1:])
            c["values"] = {i: (b - a) / 100 for i, a, b in zip(ids, [0, *cuts], [*cuts, 10000], strict=True)}
        elif mode == "exact":
            c["values"] = {i: rnd.choice([None, rnd.randint(0, max(1, total // len(ids)))]) for i in ids}
        elif mode == "items":
            c["items"] = [{"amount": rnd.randint(0, total), "members": rnd.sample(ids, rnd.randint(0, len(ids)))}
                          for _ in range(rnd.randint(1, 5))]
        yield c


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_preview_matches_server(tmp_path):
    todo = list(cases())
    (tmp_path / "cases.json").write_text(json.dumps(todo))
    script = f"""const {{splitAmounts}} = require({json.dumps(str(JS))});
      const out = require({json.dumps(str(tmp_path / "cases.json"))}).map((c) => {{
        try {{ return splitAmounts(c.total, c); }} catch (e) {{ return "error"; }} }});
      console.log(JSON.stringify(out));"""
    got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
    errors = 0
    for c, js in zip(todo, got, strict=True):
        try:
            py = {str(k): v for k, v in split_amounts(c["total"], c["mode"], c["members"], c["values"], c["items"]).items()}
            assert sum(py.values()) == c["total"] and min(py.values()) >= 0, c
        except SplitError:
            py, errors = "error", errors + 1
        assert js == py, c
    assert errors < len(todo) / 2
