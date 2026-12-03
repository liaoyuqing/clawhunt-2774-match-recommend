from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from alembic import command
from app.config import validate_schema
from app.db import quote_schema
from app.demo.scenario import build

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = validate_schema(os.environ.get("MATCH_E2E_SCHEMA", "match2774_e2e"))
PORT = int(os.environ.get("MATCH_E2E_PORT", "18110"))
CLI = Path(os.environ.get("WECHAT_DEVTOOLS_CLI", r"E:\微信web开发者工具\cli.bat"))
SHOTS = ROOT / "docs" / "evidence"


def up(host, port):
    with socket.socket() as s:
        s.settimeout(1.0)
        return s.connect_ex((host, port)) == 0


@pytest.mark.e2e
def test_message_center_shows_only_confirmed_pushes():
    if os.environ.get("MATCH_E2E_MINIPROGRAM") != "1":
        pytest.skip("set MATCH_E2E_MINIPROGRAM=1 with devtools automation running")
    host, ws, db = (os.environ.get(k) for k in ("MATCH_API_HOST", "MATCH_WS", "MATCH_DB_URL"))
    if not (host and ws and db):
        pytest.fail("MATCH_API_HOST, MATCH_WS and MATCH_DB_URL are required")
    assert CLI.exists() and (ROOT / "miniapp").exists(), "devtools cli or miniapp project missing"

    admin = create_engine(db, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP SCHEMA IF EXISTS {quote_schema(SCHEMA)} CASCADE"))
        conn.execute(text(f"CREATE SCHEMA {quote_schema(SCHEMA)}"))
    admin.dispose()
    os.environ["MATCH_DB_SCHEMA"] = SCHEMA
    command.upgrade(AlembicConfig(str(ROOT / "alembic.ini")), "head")
    engine = create_engine(db, connect_args={"options": "-csearch_path=" + SCHEMA})
    with Session(engine) as session:
        scenario = build(session)
        session.commit()

    if not up(host, 9420):
        subprocess.run(
            [str(CLI), "auto", "--project", str(ROOT / "miniapp"), "--auto-port", "9420"],
            check=False,
            timeout=240,
        )
        time.sleep(5)
    assert up(host, 9420), "devtools automation port 9420 is not listening"

    env = dict(os.environ, MATCH_DB_SCHEMA=SCHEMA)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.asgi:app", "--host", host, "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            if up(host, PORT):
                break
            time.sleep(0.5)
        assert up(host, PORT), "api server did not start"
        node_env = dict(
            env,
            MATCH_BASE_URL=f"http://{host}:{PORT}",
            MATCH_WS=ws,
            MATCH_ORG_ID=str(scenario.org_id),
            MATCH_DEMAND_ID=str(scenario.demand_id),
            MATCH_SHOTS=str(SHOTS),
        )
        proc = subprocess.run(
            ["node", str(ROOT / "tools" / "e2e" / "miniprogram-messages.mjs")],
            cwd=str(ROOT),
            env=node_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=300,
        )
        print(proc.stdout)
        assert proc.returncode == 0, proc.stderr
        assert "RESULT: 4/4 automator checks passed" in proc.stdout
        assert all(
            (SHOTS / n).stat().st_size > 0 for n in ("ac2-before-confirm.png", "ac2-after-confirm.png")
        )
    finally:
        server.terminate()
        server.wait(timeout=20)
