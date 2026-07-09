import pytest
import tempfile
import os
from daruma.db import DarumaDB

@pytest.fixture
def temp_db():
    """Provides an isolated, clean DarumaDB instance on a temporary file."""
    fd, temp_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    
    # Initialize database
    db = DarumaDB(db_path=temp_path)
    
    yield db
    
    # Teardown: delete file and its WAL sidecars if they exist
    for suffix in ["", "-wal", "-shm"]:
        path = temp_path + suffix
        if os.path.exists(path):
            try:
                os.unlink(path)
            except OSError:
                pass
