"""Save one loaded character instance's static state into its profile.

python3 run_blender.py tools/save_character.py --keep-scene -- --profile characters/xbot/profile.json
"""

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from workflow.characters.loading import save_current_profile


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--instance')
    args = parser.parse_args()
    save_current_profile(args.profile, args.instance)
