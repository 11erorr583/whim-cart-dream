"""Run one maintenance job with one identity."""
import argparse
import sys
from pathlib import Path

from app.config import ConfigurationError
from dbops import access, archive


def main():
    parser = argparse.ArgumentParser(prog="python -m dbops", allow_abbrev=False)
    jobs = parser.add_subparsers(dest="job", required=True)
    jobs.add_parser("prepare").add_argument("pending", type=Path)
    rotate = jobs.add_parser("rotate")
    rotate.add_argument("role", choices=("runtime", "migration", "backup"))
    rotate.add_argument("pending", type=Path)
    backup = jobs.add_parser("backup")
    backup.add_argument("output", type=Path)
    backup.add_argument("--recipient", required=True)
    restore = jobs.add_parser("restore")
    restore.add_argument("archive", type=Path)
    restore.add_argument("--sha256", required=True)
    restore.add_argument("--identity", type=Path, required=True)
    restore.add_argument("--journal", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.job == "prepare":
            access.prepare(args.pending)
            print("Candidate created. Secure a pending version before rotation.")
        elif args.job == "rotate":
            print(access.rotate(access.settings(args.role), args.pending))
        elif args.job == "backup":
            digest = archive.backup(access.settings("backup"), args.output, args.recipient)
            print("SHA256", digest)
        else:
            print(archive.recover(access.settings("restore"), args.archive, args.sha256,
                                  args.identity, args.journal))
    except (access.Refused, ConfigurationError) as error:
        print("REFUSED", error, file=sys.stderr)
        return 1
    except Exception as error:
        print("FAILED", args.job, type(error).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
