import logging
import os
import sys

def get_base_path():
    """Get the base path for the application (handles PyInstaller bundle)."""
    try:
        # Running as PyInstaller bundle
        return os.path.dirname(sys.executable)
    except AttributeError:
        return os.path.dirname(os.path.abspath(__file__))

# Use a writable location for logs
# When running as exe, logs should be next to the exe, not in temp folder
BASE_PATH = get_base_path()
LOG_DIR = os.path.join(BASE_PATH, "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")

os.makedirs(LOG_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler()
    ]
)

def get_logger(name: str):
    return logging.getLogger(name)
