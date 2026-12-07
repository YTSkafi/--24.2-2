import argparse
import asyncio
import base64
import json
import mimetypes
from pathlib import Path

import websockets


async def send(path, url):
    data = path.read_bytes()
    message = {
        "type": "avatar",
        "name": path.name,
        "mime": mimetypes.guess_type(path.name)[0] or "image/jpeg",
        "data": base64.b64encode(data).decode("ascii"),
    }

    async with websockets.connect(url) as ws:
        await ws.send(json.dumps(message))
        print(await ws.recv())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--url", default="ws://127.0.0.1:8765/send")
    args = parser.parse_args()

    path = Path(args.image)
    if not path.is_file():
        raise SystemExit(f"no such file: {path}")

    asyncio.run(send(path, args.url))


if __name__ == "__main__":
    main()