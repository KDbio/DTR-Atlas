"""Run the supplied local SQL exercises using the web role."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import options,connect
import local_db
local_db.start()
with connect(**options(),autocommit=True,options="-c default_transaction_read_only=on") as c:
    cur=c.execute(Path(__file__).with_name("schema_queries_todo.sql").read_text())
    while True:
        if cur.description:
            print([d.name for d in cur.description])
            for row in cur.fetchmany(50):print(*row,sep=" | ")
        if not cur.nextset():break
