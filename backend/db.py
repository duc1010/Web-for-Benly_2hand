import os
from pathlib import Path
import psycopg
from psycopg.rows import dict_row

def connect():
    return psycopg.connect(
        host=os.getenv("DB_HOST", "localhost"),
        dbname=os.getenv("POSTGRES_DB", "benly"),
        user=os.getenv("POSTGRES_USER", "benly"),
        password=os.environ["POSTGRES_PASSWORD"],
        row_factory=dict_row,
    )

def init_db():
    with connect() as conn:
        conn.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
