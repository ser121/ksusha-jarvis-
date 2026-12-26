"""Synthetic cross-process CORE attempt ledger smoke; no provider/network calls."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile


def require(condition,label):
    if not condition:raise RuntimeError("Synthetic CORE budget check failed: "+label)


def smoke():
    with tempfile.TemporaryDirectory(prefix="k01-budget-smoke-") as temp:
        root=Path(temp);budget=root/"budget.sqlite3"
        env=dict(os.environ,AI_REMOTE_DURABLE_BUDGET_PATH=str(budget),MEMORY_DB_PATH=str(root/"memory.db"),
                 MEMORY_LEGACY_JSON_PATH=str(root/"legacy.json"),AGENT_DB_PATH=str(root/"agent.db"),
                 SESSION_DB_PATH=str(root/"session.db"))
        create=[sys.executable,"-m","backend.core_budget","--stage-new",str(budget),"--daily-attempts","3"]
        code="""from backend.core_budget import configured_budget, BudgetUnavailable, BudgetExhausted
try:
    configured_budget().reserve()
except BudgetExhausted: raise SystemExit(29)
except BudgetUnavailable: raise SystemExit(53)
"""
        def reserve():return subprocess.run([sys.executable,"-c",code],env=env,capture_output=True,timeout=10).returncode
        require(reserve()==53 and not budget.exists(),"missing configured ledger fails closed")
        require(subprocess.run(create,env=env,capture_output=True,timeout=10).returncode==0,"explicit create")
        before=hashlib.sha256(budget.read_bytes()).digest()
        require(subprocess.run(create,env=env,capture_output=True,timeout=10).returncode!=0 and hashlib.sha256(budget.read_bytes()).digest()==before,"cannot reset via creation")
        # Cross-process race may return temporary unavailable rather than
        # over-admit; sequential retries are only in this synthetic test.
        with ThreadPoolExecutor(max_workers=5) as pool:
            outcomes=list(pool.map(lambda _:reserve(),range(5)))
        require(all(code in (0,29,53) for code in outcomes) and outcomes.count(0)<=3,"concurrent attempt bound")
        count=outcomes.count(0)
        while count<3:
            require(reserve()==0,"remaining staged capacity")
            count+=1
        require(reserve()==29 and reserve()==29,"restart persists exhausted budget")
        with sqlite3.connect(budget.as_uri()+"?mode=ro",uri=True) as db:
            require(db.execute("SELECT daily_limit,attempts FROM core_budget").fetchall()==[(3,3)],"committed aggregate only")
        alias=root/"alias.db";alias.hardlink_to(budget)
        require(reserve()==53,"hardlink refusal")
        alias.unlink()
        require(reserve()==29,"original exhaustion unchanged")
        require(all(not (root/name).exists() for name in ("memory.db","legacy.json","agent.db","session.db")),"no other store created")
    print("K-01 durable CORE attempt budget isolated cross-process: OK")


if __name__=="__main__":
    if sys.argv[1:]!=["--synthetic-only"]:raise SystemExit("Synthetic-only smoke required")
    smoke()
