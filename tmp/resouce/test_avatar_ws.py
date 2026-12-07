import asyncio
import base64
import json
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / "avatar_ws_server.py"
AVATAR = ROOT / "images" / "default.png"


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_page(port):
    url = f"http://127.0.0.1:{port}/"
    for _ in range(100):
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                response.read()
                return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError("server did not start")


def make_image(path):
    image = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((8, 8, 120, 120), fill=(40, 160, 255, 255))
    draw.rectangle((48, 48, 80, 80), fill=(255, 220, 40, 255))
    image.save(path, "PNG")


async def main():
    port = free_port()
    server = subprocess.Popen(
        [sys.executable, str(SERVER), "--port", str(port)],
        cwd=ROOT,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_page(port)

        html = (ROOT / "avatar_ws.html").read_text(encoding="utf-8")
        assert "new WebSocket" in html
        assert "img.src" in html

        async with websockets.connect(f"ws://127.0.0.1:{port}/ws") as avatar:
            first = json.loads(await asyncio.wait_for(avatar.recv(), 5))
            assert first["type"] == "avatar"
            assert base64.b64decode(first["data"]) == AVATAR.read_bytes()
            print("initial image ok")

            with tempfile.TemporaryDirectory() as tmp:
                image_path = Path(tmp) / "emotion.png"
                make_image(image_path)
                message = {
                    "type": "avatar",
                    "name": image_path.name,
                    "mime": "image/png",
                    "data": base64.b64encode(image_path.read_bytes()).decode(),
                }

                async with websockets.connect(f"ws://127.0.0.1:{port}/send") as sender:
                    await sender.send(json.dumps(message))
                    ack = json.loads(await asyncio.wait_for(sender.recv(), 5))

                second = json.loads(await asyncio.wait_for(avatar.recv(), 5))
                assert second["seq"] == ack["seq"]
                assert second["mime"] == "image/png"
                assert base64.b64decode(second["data"]) == image_path.read_bytes()
                print("image update ok, seq =", ack["seq"])

        print("OK")
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    asyncio.run(main())