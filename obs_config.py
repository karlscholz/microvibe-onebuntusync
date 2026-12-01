"""Config + state locations. Everything personal (the OneDrive URL, your local path, the sync
journal with your filenames) lives under ~/.config and ~/.local/state -- NEVER in the repo."""
import json
import os

CONFIG_DIR = os.path.expanduser("~/.config/onebuntusync")
STATE_DIR = os.path.expanduser("~/.local/state/onebuntusync")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
JOURNAL_PATH = os.path.join(STATE_DIR, "journal.db")

DEFAULTS = {
    "interval_sec": 15,
    "delete_guard_pct": 20,
    "delete_guard_min": 50,
    "ignore": ["~$*", ".~lock.*", "*.tmp", ".DS_Store", "Thumbs.db", "*.part", "*.crdownload",
               ".git", "__pycache__", "*.swp"],
}


def exists():
    return os.path.isfile(CONFIG_PATH)


def load():
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    for k, v in DEFAULTS.items():
        cfg.setdefault(k, v)
    return cfg


def save(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


def ensure_state_dir():
    os.makedirs(STATE_DIR, exist_ok=True)
