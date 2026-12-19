import os
import pty
import secrets
import select
import subprocess
import sys
import time

from sqlalchemy import select as query

from src.models import users
from src.services.auth import hasher


def test_hidden_password(cfg, engine):
    name = secrets.token_hex(8)
    password = secrets.token_hex(18)
    master, slave = pty.openpty()
    try:
        # Without a controlling terminal getpass reads the supplied tty.
        process = subprocess.Popen(
            [sys.executable, "create_user.py", name],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
        )
        output = b""

        def wait_for(prompt):
            nonlocal output
            deadline = time.monotonic() + 10
            while prompt not in output:
                assert time.monotonic() < deadline
                if select.select([master], [], [], 0.2)[0]:
                    output += os.read(master, 4096)

        for prompt in [b"Password: ", b"Repeat password: "]:
            wait_for(prompt)
            os.write(master, (password + "\n").encode())
        wait_for(b"Account created.")
        assert process.wait(timeout=5) == 0
        assert password.encode() not in output
        with engine.connect() as db:
            assert hasher.verify(
                db.scalar(query(users.c.password).where(users.c.username == name)), password
            )
    finally:
        os.close(master)
        os.close(slave)
