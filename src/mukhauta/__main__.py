"""The mukhauta command."""
import argparse


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mukhauta", description="Your data wears a mask before it meets the AI.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("setup", help="download the language models that find names (about 1 GB, once)")
    check = commands.add_parser("check", help="show what the AI would see for a text")
    check.add_argument("text")
    check.add_argument("--basic", action="store_true", help="do not use the language models")
    dashboard = commands.add_parser("dashboard", help="see what was hidden, by which app and tool")
    dashboard.add_argument("--port", type=int, default=8484)
    dashboard.add_argument("--no-open", action="store_true", help="do not open the browser")
    options = parser.parse_args(argv)

    if options.command == "setup":
        from .models import download
        try:
            download()
        except ImportError:
            raise SystemExit('First run: pip install "mukhauta[names]"')
    elif options.command == "dashboard":
        try:
            from .dashboard import run
        except ImportError:
            raise SystemExit('First run: pip install "mukhauta[dashboard]"')
        run(options.port, not options.no_open)
    elif options.command == "check":
        from . import Guard
        try:
            guard = Guard(names="basic" if options.basic else "full")
        except RuntimeError as problem:
            raise SystemExit(f"{problem}\nOr add --basic to check without them.")
        print(guard.mask(options.text, user="me", chat="check").text)


if __name__ == "__main__":
    main()
