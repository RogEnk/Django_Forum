"""Read access to the IPB 4 MySQL database.

The importer talks to IPB through a plain DB-API connection rather than a
Django database alias, so tests can substitute an SQLite database with the
same tables.
"""

from urllib.parse import unquote, urlparse


class Source:
    def __init__(self, connection, prefix="", placeholder="%s"):
        self.connection = connection
        self.prefix = prefix
        self.placeholder = placeholder

    def table(self, name):
        return f"{self.prefix}{name}"

    def query(self, sql, params=()):
        """Run SQL with ``{t:name}`` table markers and ``?`` placeholders."""
        if self.placeholder == "%s":
            # pyformat drivers treat a bare % as a format marker, e.g. in LIKE 'a%'.
            sql = sql.replace("%", "%%")
        sql = sql.replace("?", self.placeholder)
        while "{t:" in sql:
            start = sql.index("{t:")
            end = sql.index("}", start)
            sql = sql[:start] + self.table(sql[start + 3 : end]) + sql[end + 1 :]
        cursor = self.connection.cursor()
        try:
            cursor.execute(sql, tuple(params))
            columns = [c[0] for c in cursor.description]
            return [dict(zip(columns, row)) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def has_table(self, name):
        try:
            self.query(f"SELECT 1 FROM {{t:{name}}} WHERE 1 = 0")
            return True
        except Exception:  # noqa: BLE001 - driver-specific "no such table" errors
            self.rollback()
            return False

    def rollback(self):
        try:
            self.connection.rollback()
        except Exception:  # noqa: BLE001
            pass

    def count(self, table, where="1 = 1"):
        return self.query(f"SELECT COUNT(*) AS n FROM {{t:{table}}} WHERE {where}")[0]["n"]

    def batches(self, table, key, columns="*", where="1 = 1", batch_size=2000):
        """Yield lists of rows ordered by ``key``, using keyset pagination."""
        last = -1
        while True:
            rows = self.query(
                f"SELECT {columns} FROM {{t:{table}}} WHERE ({where}) AND {key} > ? "
                f"ORDER BY {key} LIMIT {int(batch_size)}",
                (last,),
            )
            if not rows:
                return
            yield rows
            last = rows[-1][key]


def connect_mysql(url, connect_timeout=10):
    """Open a PyMySQL connection from a ``mysql://user:pass@host:port/db`` URL."""
    import pymysql

    parts = urlparse(url)
    if parts.scheme not in ("mysql", "mariadb"):
        raise ValueError("IPB_DATABASE_URL must start with mysql://")
    return pymysql.connect(
        host=parts.hostname or "localhost",
        port=parts.port or 3306,
        user=unquote(parts.username or ""),
        password=unquote(parts.password or ""),
        database=parts.path.lstrip("/"),
        charset="utf8mb4",
        connect_timeout=connect_timeout,
    )
