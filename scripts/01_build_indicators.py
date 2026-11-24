"""Stage 1; install the package first and supply explicit paths."""
import sys
from smc_index.cli import main

raise SystemExit(main(['indicators', *sys.argv[1:]]))
