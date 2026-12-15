"""Load any prepared character profile into Blender.

python3 run_blender.py tools/load_character.py -- --profile characters/xbot/profile.json
Or run the data directly: python3 run_blender.py characters/xbot/profile.json --watch
"""

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from workflow.characters.loading import load_character
from workflow.characters.scene import frame_character


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--height', type=float)
    parser.add_argument('--location', type=float, nargs=3)
    parser.add_argument('--instance')
    args = parser.parse_args()
    character = load_character(args.profile, args.height, args.location, args.instance)
    frame_character(character)
    return character


if __name__ == '__main__':
    main()
