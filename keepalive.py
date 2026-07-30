import os
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DB_CONNECTION"])
with engine.connect() as conn:
    conn.execute(text("SELECT 1"))
print("keepalive ok")
