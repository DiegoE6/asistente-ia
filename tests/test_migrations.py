"""Migraciones: se aplican en orden y solo las que faltan (con una conexión falsa)."""

from contextlib import contextmanager

from app.migrations import MIGRATIONS_DIR, apply_migrations


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)


class FakeConnection:
    """Guarda lo que se ejecuta; `schema_migrations` empieza con las versiones dadas."""

    def __init__(self, applied: list[str]) -> None:
        self.applied = applied
        self.executed: list[str] = []

    def execute(self, sql, params=None):
        self.executed.append(sql)
        if sql.startswith("select version"):
            return FakeCursor([{"version": v} for v in self.applied])
        if sql.startswith("insert into schema_migrations"):
            self.applied.append(params[0])
        return FakeCursor([])

    @contextmanager
    def transaction(self):
        yield


def test_aplica_migraciones_pendientes_en_orden(tmp_path):
    (tmp_path / "002_b.sql").write_text("create table b ();", encoding="utf-8")
    (tmp_path / "001_a.sql").write_text("create table a ();", encoding="utf-8")
    conn = FakeConnection(applied=[])

    assert apply_migrations(conn, tmp_path) == ["001_a", "002_b"]
    assert apply_migrations(conn, tmp_path) == []  # la segunda vez no hay nada pendiente


def test_salta_las_ya_aplicadas(tmp_path):
    (tmp_path / "001_a.sql").write_text("create table a ();", encoding="utf-8")
    (tmp_path / "002_b.sql").write_text("create table b ();", encoding="utf-8")
    conn = FakeConnection(applied=["001_a"])

    assert apply_migrations(conn, tmp_path) == ["002_b"]
    assert "create table a ();" not in conn.executed


def test_migracion_inicial_crea_las_tablas():
    sql = (MIGRATIONS_DIR / "001_inicial.sql").read_text(encoding="utf-8")

    for table in ("fuentes_datos", "manuales", "paginas_manual"):
        assert f"create table {table}" in sql
    assert "create extension if not exists vector" in sql
    assert "on delete cascade" in sql
