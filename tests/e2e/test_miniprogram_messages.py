"""End-to-end check of the miniprogram message center through miniprogram-automator."""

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
from app.demo.scenario import build

ROOT = Path(__file__).resolve().parents[2]
E2E_SCHEMA = os.environ.get("MATCH_E2E_SCHEMA", "match2774_e2e")
API_PORT = int(os.environ.get("MATCH_E2E_PORT", "18110"))
CLI = Path(os.environ.get("WECHAT_DEVTOOLS_CLI", r"E:\微信web开发者工具\cli.bat"))
PROJECT = ROOT / "miniapp"


def _port_open(host: str, port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


@pytest.mark.e2e
def test_miniprogram_message_center_lists_only_confirmed_pushes() -> None:
    """Automator drives the real devtools: empty before confirm, two after."""
    if os.environ.get("MATCH_E2E_MINIPROGRAM") != "1":
        pytest.skip("set MATCH_E2E_MINIPROGRAM=1 with WeChat devtools automation enabled")
    if not CLI.exists() or not PROJECT.exists():
        pytest.fail("devtools cli or miniapp project missing")
    host = os.environ.get("MATCH_API_HOST")
    ws_endpoint = os.environ.get("MATCH_WS")
    if not host or not ws_endpoint:
        pytest.skip("set MATCH_API_HOST and MATCH_WS for the automator run")
    base_url = "http://" + host + ":" + str(API_PORT)
    db_url = os.environ.get("MATCH_DB_URL")
    if not db_url:
        pytest.fail("MATCH_DB_URL is required for the automator e2e run")

    admin = create_engine(db_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS " + E2E_SCHEMA + " CASCADE"))
        conn.execute(text("CREATE SCHEMA " + E2E_SCHEMA))
    admin.dispose()
    os.environ["MATCH_DB_SCHEMA"] = E2E_SCHEMA
    command.upgrade(AlembicConfig(str(ROOT / "alembic.ini")), "head")
    engine = create_engine(db_url, connect_args={"options": "-csearch_path=" + E2E_SCHEMA})
    with Session(engine) as session:
        scenario = build(session)
        session.commit()

    if not _port_open(host, 9420):
        subprocess.run(
            [str(CLI), "auto", "--project", str(PROJECT), "--auto-port", "9420"], check=False, timeout=240
        )
        time.sleep(5)
    assert _port_open(host, 9420), "devtools automation port 9420 is not listening"

    env = dict(os.environ)
    env["MATCH_DB_SCHEMA"] = E2E_SCHEMA
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.asgi:app", "--host", host, "--port", str(API_PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(60):
            if _port_open(host, API_PORT):
                break
            time.sleep(0.5)
        assert _port_open(host, API_PORT), "api server did not start"
        node_env = dict(env)
        node_env.update(
            {
                "MATCH_BASE_URL": base_url,
                "MATCH_WS": ws_endpoint,
                "MATCH_ORG_ID": str(scenario.org_id),
                "MATCH_DEMAND_ID": str(scenario.demand_id),
                "MATCH_SHOTS": str(ROOT / "docs" / "evidence"),
            }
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
        print(proc.stderr) if proc.returncode != 0 else None
        assert proc.returncode == 0, proc.stderr
        assert "RESULT: 4/4 automator checks passed" in proc.stdout
        for name in ("ac2-before-confirm.png", "ac2-after-confirm.png"):
            assert (ROOT / "docs" / "evidence" / name).stat().st_size > 0
    finally:
        server.terminate()
        server.wait(timeout=20)
