#!/usr/bin/env python3
"""Entry point for the Lavalink regulatory filing compiler."""

import argparse
import logging

from regulatory.server import create_app


def main():
    parser = argparse.ArgumentParser(description="Lavalink regulatory filing compiler")
    parser.add_argument("--config", default=None, help="Path to config YAML")
    parser.add_argument("--host", default=None, help="Bind address (overrides config)")
    parser.add_argument("--port", type=int, default=None, help="Port (overrides config)")
    parser.add_argument("--debug", action="store_true", help="Flask debug mode")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    app = create_app(args.config)
    server = app.config["REGULATORY"]["server"]
    host = args.host or server.get("host", "127.0.0.1")
    port = args.port or server.get("port", 8082)

    print(f"\n  Lavalink Regulatory — http://{host}:{port}\n")
    app.run(host=host, port=port, debug=args.debug or server.get("debug", False))


if __name__ == "__main__":
    main()
