"""Package entrypoint enabling `python -m clipforge ...` execution."""

from clipforge.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
