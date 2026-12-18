"""`python -m opsdesk.seed`: placeholder until M3 delivers the scenario (M3-01)."""

import argparse

parser = argparse.ArgumentParser(prog="opsdesk.seed")
parser.add_argument("--scenario", default="flagship")
parser.add_argument("--archive-rows", type=int, default=None)
args = parser.parse_args()
print(f"seed: scenario '{args.scenario}' does not exist yet (M3-01); nothing was written")
