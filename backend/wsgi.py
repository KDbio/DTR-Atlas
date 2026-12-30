"""Production WSGI entry. The frontend is served separately by nginx."""
import os,re
from server import app as application,options
# Only the isolated deployment integration test sets this. Never accept DB names via HTTP.
if test_db := os.getenv("DTR_ISOLATED_TEST_DATABASE"):
    if not re.fullmatch("dtr_test_[a-f0-9]{32}",test_db):
        raise RuntimeError("Invalid isolated database")
    application.config["TEST_CONNECTION"]={**options(),"dbname":test_db}
