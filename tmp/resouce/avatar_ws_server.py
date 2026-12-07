import argparse
import asyncio
import base64
import json
import mimetypes
from pathlib import Path

from aiohttp import WSMsgType, web

ROOT = Path(__file__).resolve().parent
IMAGES = ROOT / "images"
DEFAULT_IMAGE = IMAGES / "default.png"

clients = set()
last_image = None
seq = 0


def make_message(path):
    data = path.read_bytes()
    return {
        "type": "avatar",
        "name": path.name,
        "mime": mimetypes.guess_type(path.name)[0] or "image/jpeg",
        "data": base64.b64encode(data).decode("ascii"),
        "bytes": len(data),
    }


async def broadcast(image):
    global seq
    seq += 1
    message = json.dumps({**image, "seq": seq})
    for ws in list(clients):
        try:
            await ws.send_str(message)
        except Exception:
            clients.discard(ws)
    return seq


async def avatar_ws(request):
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    clients.add(ws)
    if last_image:
        await ws.send_str(json.dumps({**last_image, "seq": seq}))

    async for msg in ws:
        if msg.type == WSMsgType.ERROR:
            break

    clients.discard(ws)
    return ws


async def sender_ws(request):
    global last_image
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)

    async for msg in ws:
        if msg.type != WSMsgType.TEXT:
            continue
        try:
            payload = json.loads(msg.data)
            raw = base64.b64decode(payload["data"], validate=True)
            if not raw:
                raise ValueError("empty image")
            mime = payload.get("mime") or "image/jpeg"
            if not mime.startswith("image/"):
                raise ValueError("bad mime")
        except Exception as exc:
            await ws.send_json({"type": "error", "error": str(exc)})
            continue

        last_image = {
            "type": "avatar",
            "name": payload.get("name", "avatar"),
            "mime": mime,
            "data": base64.b64encode(raw).decode("ascii"),
            "bytes": len(raw),
        }
        number = await broadcast(last_image)
        await ws.send_json({"type": "ack", "seq": number, "bytes": len(raw)})

    return ws


async def index(request):
    return web.FileResponse(ROOT / "avatar_ws.html")


async def image(request):
    name = request.match_info["name"]
    path = (IMAGES / name).resolve()
    if IMAGES not in path.parents or not path.is_file():
        raise web.HTTPNotFound()
    return web.FileResponse(path)


async def main():
    global last_image

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    if DEFAULT_IMAGE.is_file():
        last_image = make_message(DEFAULT_IMAGE)

    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/images/{name}", image)
    app.router.add_get("/ws", avatar_ws)
    app.router.add_get("/send", sender_ws)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, args.host, args.port)
    await site.start()

    print(f"http://{args.host}:{args.port}/")
    await asyncio.Event().wait()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass