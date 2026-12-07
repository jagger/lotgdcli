import argparse
import getpass
import os
import sys

from .client import DEFAULT_URL, Client
from .credentials import default_server, load_credentials, normalize_server, save_credentials
from .paths import DEBUG_DIR
from .repl import Repl


def main():
    ap = argparse.ArgumentParser(prog="lotgd", description="Terminal client for Legend of the Green Dragon")
    ap.add_argument("--url", default=None,
                    help="server base URL; saved per character by --save-login, so it is only needed "
                         "the first time (fallback: LOTGD_URL)")
    ap.add_argument("--user", "-u", help="character name to log in as (omit to browse logged out)")
    ap.add_argument("--login", "-l", action="store_true",
                    help="log in as LOTGD_USER or the credentials file's user when -u isn't given")
    ap.add_argument("--debug", metavar="DIR", nargs="?", const=str(DEBUG_DIR),
                    help=f"log requests and save every page's HTML to DIR (default {DEBUG_DIR})")
    ap.add_argument("--save-login", action="store_true",
                    help="ask for a character name (or use -u) and password and add them (owner-only) to "
                         "~/.lotgdcli/credentials for -l/-u and the MCP server; the first one saved "
                         "is the default, others are kept")
    args = ap.parse_args()
    env_url = os.environ.get("LOTGD_URL", DEFAULT_URL)
    if args.save_login:
        try:
            user = args.user or input("Character name: ").strip()
            password = getpass.getpass("Password (not shown): ")
            server = args.url or env_url or input("Server URL: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            sys.exit(1)
        if not (user and password and server):
            sys.exit("Nothing saved: need a name, a password and a server URL.")
        print(f"Saved {user} on {normalize_server(server)} to "
              f"{save_credentials(user, password, server)} (readable only by you).")
        sys.exit(0)
    if args.user or args.login:
        user, password, url = load_credentials(args.user, server=args.url)
        login = True
    else:  # browse logged out, unless a password in the environment asks to log in
        user, password = None, os.environ.get("LOTGD_PASSWORD")
        url = args.url or default_server()
        login = bool(password)
    url = url or env_url
    if not url:
        sys.exit("No server: pass --url https://your.server/ (saved with --save-login), or set LOTGD_URL.")
    args.url = url
    sys.exit(Repl(Client(args.url, args.debug), user, password, login=login).run())


if __name__ == "__main__":
    main()
