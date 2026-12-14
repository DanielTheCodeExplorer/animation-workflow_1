"""Load X-Bot from assets/characters/xbot.blend and settings/xbot.json.

python3 run_blender.py code/create_xbot.py --watch
The JSON profile can also be run directly: run_blender.py settings/xbot.json
"""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.load_character import default_profile, load_character, run_character_cli
from components.character_builder import frame_character, remove_previous_bot, world_bounds


def create_xbot(height=None, location=None, settings_path=None):
    """Load the portable asset and apply the selected JSON profile."""
    return load_character(settings_path or default_profile("X"), height=height, location=location)


def remove_previous_xbot():
    remove_previous_bot("X")


def main():
    return run_character_cli("X", __file__)


if __name__ == "__main__":
    main()
