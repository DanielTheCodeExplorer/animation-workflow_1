"""Load Y-Bot from assets/characters/ybot.blend and settings/ybot.json.

python3 run_blender.py code/create_ybot.py --watch
The JSON profile can also be run directly: run_blender.py settings/ybot.json
"""

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.load_character import default_profile, load_character, run_character_cli
from components.character_builder import frame_character, remove_previous_bot, world_bounds


def create_ybot(height=None, location=None, settings_path=None):
    """Load the portable asset and apply the selected JSON profile."""
    return load_character(settings_path or default_profile("Y"), height=height, location=location)


def remove_previous_ybot():
    remove_previous_bot("Y")


def main():
    return run_character_cli("Y", __file__)


if __name__ == "__main__":
    main()
