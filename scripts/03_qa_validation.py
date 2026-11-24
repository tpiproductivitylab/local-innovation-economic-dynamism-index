"""Stage 3; reconcile against saved production weights and perform sensitivity."""
import sys
from smc_index.cli import main

raise SystemExit(main(['qa', *sys.argv[1:]]))
