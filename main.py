#!/usr/bin/env python3
"""Sandbox entrypoint: copy the bot's PREDICTED.json declaration to the output dir."""
import json
import os
import shutil
import sys


def main() -> int:
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "/bot")
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(output_dir, exist_ok=True)
        src = os.path.join(bot_dir, "PREDICTED.json")
        if not os.path.isfile(src):
            print(f"error: missing {src}", file=sys.stderr)
            return 1
        with open(src, "r", encoding="utf-8") as fh:
            text = fh.read()
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            print(f"error: invalid JSON in {src}: {exc}", file=sys.stderr)
            return 1
        dst = os.path.join(output_dir, "PREDICTED.json")
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"copied {src} -> {dst}")
        return 0
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
