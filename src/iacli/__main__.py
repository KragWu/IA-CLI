"""`python -m iacli` : la commande que lance le benchmark (même interpréteur)."""

import sys

from iacli.cli import main

if __name__ == "__main__":
    sys.exit(main())
