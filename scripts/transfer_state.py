#!/usr/bin/env python3
"""Export/restore encrypted Companion server state; native app auth is excluded."""
import argparse
import json
from pathlib import Path
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from holmes_companion.runtime_lock import StateInUse
from holmes_companion.state_transfer import TransferError, export_state, restore_state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--data-dir", type=Path, required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--recipients-file", type=Path, required=True)
    restore = commands.add_parser("restore")
    restore.add_argument("--backup", type=Path, required=True)
    restore.add_argument("--data-dir", type=Path, required=True)
    restore.add_argument("--identity", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = (export_state(args.data_dir, args.output, args.recipients_file) if args.command == "export"
                  else restore_state(args.backup, args.data_dir, args.identity))
    except (OSError, ValueError, RuntimeError, tarfile.TarError) as error:
        # Never echo values from data, archive contents or the crypto subprocess.
        message = str(error) if isinstance(error, (TransferError, StateInUse)) else type(error).__name__
        parser.exit(1, f"Transfer failed: {message}.\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
