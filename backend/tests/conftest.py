import os

import pymongo
import pytest

MONGO = os.environ.get("TEST_MONGODB_URI", "mongodb://localhost:27017")
DB = "psychology_agent_test"


@pytest.fixture
def database():
    client = pymongo.MongoClient(MONGO, serverSelectionTimeoutMS=1500)
    try:
        client.admin.command("ping")
    except pymongo.errors.PyMongoError:
        pytest.skip("MongoDB is not running")
    client.drop_database(DB)
    yield client[DB]
    client.drop_database(DB)
    client.close()
