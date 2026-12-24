"""Tiny MySQL helper: one short-lived connection per call (traffic is low, code stays simple)."""
import ssl
from contextlib import contextmanager

import pymysql
from pymysql.cursors import DictCursor

import config


def _ssl_context():
    if not config.DB_SSL:
        return None
    # Encrypts the connection. Certificate verification is relaxed to keep the lab simple;
    # for production load the provider's CA bundle with ssl.create_default_context(cafile=...).
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def connect():
    kwargs = dict(
        host=config.DB_HOST,
        port=config.DB_PORT,
        user=config.DB_USER,
        password=config.DB_PASSWORD,
        database=config.DB_NAME,
        cursorclass=DictCursor,
        autocommit=True,
        connect_timeout=5,
        charset="utf8mb4",
    )
    ctx = _ssl_context()
    if ctx is not None:
        kwargs["ssl"] = ctx
    return pymysql.connect(**kwargs)


@contextmanager
def cursor():
    conn = connect()
    try:
        with conn.cursor() as cur:
            yield cur
    finally:
        conn.close()


def query(sql, args=None):
    with cursor() as cur:
        cur.execute(sql, args or ())
        return cur.fetchall()


def execute(sql, args=None):
    """Run INSERT/UPDATE/DELETE. Returns (lastrowid, rowcount)."""
    with cursor() as cur:
        cur.execute(sql, args or ())
        return cur.lastrowid, cur.rowcount
