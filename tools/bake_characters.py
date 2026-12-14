"""Prepare character bundles selected by source JSON, independent of character names.

python3 run_blender.py tools/bake_characters.py -- --source characters/new_character/source.json
--force replaces an existing asset and edited profile. Original sources are only
required here; normal loading uses the saved bundle.
"""

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from workflow.characters.preparation import bake_character


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    return bake_character(args.source, args.destination, args.force)


if __name__ == '__main__':
    main()
