import argparse
import sys
from getpass import getpass

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.config import Settings
from src.exceptions import Problem
from src.services.auth import provision
from src.utils.engine import connect

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("username")
    args = parser.parse_args()
    if not sys.stdin.isatty():
        sys.exit("Run in an interactive terminal.")
    engine = connect(Settings.load().url)
    try:
        password = getpass()
        if password != getpass("Repeat password: "):
            sys.exit("Passwords differ.")
        provision(engine, args.username, password)
        print("Account created.")
    except IntegrityError:
        sys.exit("Username unavailable.")
    except Problem as error:
        sys.exit(str(error))
    except SQLAlchemyError:
        sys.exit("Database unavailable. Check migrations.")
    finally:
        engine.dispose()
