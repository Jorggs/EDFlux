import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".local" / "share"))) / "EDFlux"
BACKUP_DIR = DATA_DIR / "backups"
LOG_FILE = DATA_DIR / "edflux.log"
STATE_FILE = DATA_DIR / "state.json"

STATUS_FILE = Path(os.environ.get("USERPROFILE", str(Path.home()))) / \
    "Saved Games" / "Frontier Developments" / "Elite Dangerous" / "Status.json"
