"""Stage 2; same accepted construction, with explicit path and fit options."""
import sys
from smc_index.cli import main

raise SystemExit(main(['score', *sys.argv[1:]]))
