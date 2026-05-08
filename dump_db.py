"""Dump a PostgreSQL database to local files.

Usage:
    python dump_db.py                      # dump all tables in public schema as CSV
    python dump_db.py --format sql         # dump as a single SQL file (schema + INSERTs)
    python dump_db.py --schema public      # choose schema (default: public)
    python dump_db.py --out ./dump         # output directory (default: ./dump)
    python dump_db.py --tables users,jobs  # only specific tables

Connection settings can be overridden with environment variables:
    PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import datetime, date
from decimal import Decimal
from pathlib import Path

import psycopg2
from psycopg2 import sql


DEFAULTS = {
    "host": "vetura.tedso.kr",
    "port": "5432",
    "dbname": "vetura",
    "user": "lukusview",
    "password": "lukus2026",
}


def get_conn_params() -> dict:
    return {
        "host": os.environ.get("PGHOST", DEFAULTS["host"]),
        "port": os.environ.get("PGPORT", DEFAULTS["port"]),
        "dbname": os.environ.get("PGDATABASE", DEFAULTS["dbname"]),
        "user": os.environ.get("PGUSER", DEFAULTS["user"]),
        "password": os.environ.get("PGPASSWORD", DEFAULTS["password"]),
    }


def list_tables(cur, schema: str) -> list[str]:
    cur.execute(
        """
        SELECT table_name
        FROM information_schema.tables
        WHERE table_schema = %s AND table_type = 'BASE TABLE'
        ORDER BY table_name
        """,
        (schema,),
    )
    return [row[0] for row in cur.fetchall()]


def get_columns(cur, schema: str, table: str) -> list[tuple[str, str]]:
    cur.execute(
        """
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name = %s
        ORDER BY ordinal_position
        """,
        (schema, table),
    )
    return cur.fetchall()


def dump_csv(conn, schema: str, table: str, out_dir: Path) -> int:
    out_path = out_dir / f"{table}.csv"
    with conn.cursor() as cur, open(out_path, "w", encoding="utf-8", newline="") as f:
        copy_sql = sql.SQL("COPY {}.{} TO STDOUT WITH CSV HEADER").format(
            sql.Identifier(schema), sql.Identifier(table)
        )
        cur.copy_expert(copy_sql.as_string(conn), f)

    with conn.cursor() as cur:
        cur.execute(
            sql.SQL("SELECT COUNT(*) FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(table)
            )
        )
        return cur.fetchone()[0]


def format_sql_value(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return f"'{value.isoformat()}'"
    if isinstance(value, (bytes, memoryview)):
        return "'\\x" + bytes(value).hex() + "'"
    if isinstance(value, (list, dict)):
        import json
        return "'" + json.dumps(value).replace("'", "''") + "'"
    return "'" + str(value).replace("'", "''") + "'"


def dump_table_sql(conn, schema: str, table: str, fh) -> int:
    columns = get_columns(conn.cursor(), schema, table)
    col_names = [c[0] for c in columns]

    fh.write(f"\n-- Data for table {schema}.{table}\n")

    with conn.cursor(name=f"dump_{table}") as cur:
        cur.itersize = 1000
        cur.execute(
            sql.SQL("SELECT * FROM {}.{}").format(
                sql.Identifier(schema), sql.Identifier(table)
            )
        )
        col_list = ", ".join(f'"{c}"' for c in col_names)
        count = 0
        for row in cur:
            values = ", ".join(format_sql_value(v) for v in row)
            fh.write(f'INSERT INTO "{schema}"."{table}" ({col_list}) VALUES ({values});\n')
            count += 1
    return count


def write_schema_sql(conn, schema: str, tables: list[str], fh) -> None:
    fh.write(f"-- Schema for {schema}\n")
    with conn.cursor() as cur:
        for table in tables:
            cols = get_columns(cur, schema, table)
            fh.write(f'\nDROP TABLE IF EXISTS "{schema}"."{table}" CASCADE;\n')
            fh.write(f'CREATE TABLE "{schema}"."{table}" (\n')
            col_defs = [f'    "{name}" {dtype}' for name, dtype in cols]
            fh.write(",\n".join(col_defs))
            fh.write("\n);\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Dump a PostgreSQL database to local files.")
    parser.add_argument("--format", choices=["csv", "sql"], default="csv",
                        help="Output format (default: csv)")
    parser.add_argument("--schema", default="public", help="Schema to dump (default: public)")
    parser.add_argument("--out", default="./dump", help="Output directory (default: ./dump)")
    parser.add_argument("--tables", default=None,
                        help="Comma-separated table names to dump (default: all)")
    args = parser.parse_args()

    params = get_conn_params()
    print(f"Connecting to {params['user']}@{params['host']}:{params['port']}/{params['dbname']} ...")

    try:
        conn = psycopg2.connect(**params)
    except psycopg2.OperationalError as e:
        print(f"Connection failed: {e}", file=sys.stderr)
        return 1

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    try:
        with conn.cursor() as cur:
            tables = list_tables(cur, args.schema)

        if args.tables:
            wanted = {t.strip() for t in args.tables.split(",") if t.strip()}
            missing = wanted - set(tables)
            if missing:
                print(f"Warning: tables not found in schema {args.schema}: {sorted(missing)}",
                      file=sys.stderr)
            tables = [t for t in tables if t in wanted]

        if not tables:
            print(f"No tables found in schema '{args.schema}'.")
            return 0

        print(f"Found {len(tables)} table(s): {', '.join(tables)}")

        if args.format == "csv":
            for t in tables:
                rows = dump_csv(conn, args.schema, t, out_dir)
                print(f"  {t}: {rows} rows -> {out_dir / (t + '.csv')}")
        else:
            sql_path = out_dir / f"{params['dbname']}_{args.schema}.sql"
            with open(sql_path, "w", encoding="utf-8") as fh:
                fh.write(f"-- Dump of {params['dbname']}.{args.schema}\n")
                fh.write(f"-- Generated: {datetime.now().isoformat()}\n")
                write_schema_sql(conn, args.schema, tables, fh)
                for t in tables:
                    rows = dump_table_sql(conn, args.schema, t, fh)
                    print(f"  {t}: {rows} rows")
            print(f"Wrote {sql_path}")

        print("Done.")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
