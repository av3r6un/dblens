from sqlalchemy import create_engine, event


def connect(url):
    mysql = url.get_backend_name() == "mysql"
    args = (
        dict(
            charset="utf8mb4",
            binary_prefix=True,
            connect_timeout=8,
            read_timeout=60,
            write_timeout=60,
        )
        if mysql
        else dict(timeout=30)
    )
    pool = dict(pool_size=3, max_overflow=0, pool_timeout=10) if mysql else {}
    engine = create_engine(
        url, connect_args=args, pool_pre_ping=True, hide_parameters=True, echo=False, **pool
    )

    @event.listens_for(engine, "connect")
    def configure(db, record):
        with_cursor = db.cursor()
        if mysql:
            with_cursor.execute("SET SESSION sql_mode='STRICT_ALL_TABLES,NO_ENGINE_SUBSTITUTION'")
            with_cursor.execute("SET NAMES utf8mb4 COLLATE utf8mb4_bin")
        else:
            with_cursor.execute("PRAGMA journal_mode=WAL")
            with_cursor.execute("PRAGMA foreign_keys=ON")
        with_cursor.close()

    return engine
