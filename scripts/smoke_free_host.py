"""Exercise the free container at 512 MB with a local fake Telegram API.

No real token, account, hosted service or Telegram network calls are used.
Run after building the docbot-free:ci image; requires Docker on a Linux runner.
"""

import hashlib
import io
import json
import queue
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zipfile
import zlib
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi"
SECRET = "smoke-test-secret-for-webhook-only-123456789"
CONTAINER = "docbot-free-smoke"
ORIGIN = "http://127.0.0.1:18580"
menus = queue.Queue()
documents = queue.Queue()
responses = queue.Queue()
profiles = {}


def png() -> bytes:
    def chunk(name, payload):
        body = name + payload
        return struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", 32, 32, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress((b"\0" + b"\xff\xff\xff" * 32) * 32))
        + chunk(b"IEND", b"")
    )


def docx() -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/word/document.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.'
            'wordprocessingml.document.main+xml"/></Types>',
        )
        archive.writestr(
            "_rels/.rels",
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
            'officeDocument" Target="word/document.xml"/></Relationships>',
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Free host smoke test document</w:t></w:r></w:p></w:body>"
            "</w:document>",
        )
    return output.getvalue()


fixtures = {"picture.png": png(), "document.docx": docx()}


def fields(content_type: str, body: bytes) -> dict:
    if "multipart/form-data" in content_type:
        message = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
        )
        return {
            part.get_param("name", header="content-disposition"): part.get_payload(
                decode=True
            ).decode(errors="replace")
            for part in message.iter_parts()
            if not part.get_filename()
        }
    return {key: values[0] for key, values in urllib.parse.parse_qs(body.decode()).items()}


class Telegram(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, result):
        data = json.dumps({"ok": True, "result": result}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        data = fixtures[self.path.rsplit("/", 1)[-1]]
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.headers.get("Transfer-Encoding") == "chunked":
            chunks = []
            while True:
                size = int(self.rfile.readline().strip().split(b";")[0], 16)
                if not size:
                    self.rfile.readline()
                    break
                chunks.append(self.rfile.read(size))
                self.rfile.read(2)
            body = b"".join(chunks)
        else:
            body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        method = self.path.rsplit("/", 1)[-1]
        data = fields(self.headers.get("Content-Type", ""), body)
        if method in {"setMyDescription", "setMyShortDescription"}:
            profiles[method] = data
            return self.reply(True)
        if method == "getFile":
            name = data["file_id"]
            return self.reply(
                {
                    "file_id": name,
                    "file_unique_id": name,
                    "file_path": f"/var/lib/telegram-bot-api/{name}",
                    "file_size": len(fixtures[name]),
                }
            )
        if method in {"sendMessage", "editMessageText", "sendDocument"}:
            result = {
                "message_id": int(data.get("message_id", "200")),
                "date": int(time.time()),
                "chat": {"id": 42, "type": "private"},
                "from": {"id": 123456, "is_bot": True, "first_name": "Test"},
                "text": data.get("text", "Converted"),
            }
            if method == "sendMessage" and "reply_markup" in data:
                result["reply_markup"] = json.loads(data["reply_markup"])
                if any(
                    button.get("callback_data", "").startswith("cv:")
                    for row in result["reply_markup"]["inline_keyboard"]
                    for button in row
                ):
                    menus.put(result)
            if method == "sendMessage":
                responses.put(result)
            if method == "sendDocument":
                documents.put(body)
            return self.reply(result)
        if method == "getMe":
            return self.reply(
                {"id": 123456, "is_bot": True, "first_name": "Test", "username": "TestBot"}
            )
        self.reply(True)


def docker(*args, check=True):
    return subprocess.run(["docker", *args], check=check, capture_output=True, timeout=45)


def update(payload):
    request = urllib.request.Request(
        ORIGIN + "/telegram/webhook",
        data=json.dumps(payload).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Telegram-Bot-Api-Secret-Token": hashlib.sha256(SECRET.encode()).hexdigest(),
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        assert response.status == 200


def main():
    temporary = tempfile.TemporaryDirectory(prefix="docbot-smoke-")
    directory = Path(temporary.name)
    directory.chmod(0o755)
    for name, content in fixtures.items():
        (directory / name).write_bytes(content)
    api = ThreadingHTTPServer(("0.0.0.0", 0), Telegram)
    thread = threading.Thread(target=api.serve_forever, daemon=True)
    thread.start()
    variables = {
        "BOT_TOKEN": TOKEN,
        "BOT_MODE": "webhook",
        "WEBHOOK_SECRET": SECRET,
        "WEBHOOK_BASE_URL": "https://smoke.example.invalid",
        "PORT": "10000",
        "USE_LOCAL_BOT_API": "true",  # Redirect API calls to the test server, not Telegram.
        "LOCAL_BOT_API_URL": f"http://host.docker.internal:{api.server_port}",
        "REDIS_URL": "unix:///tmp/docbot-redis.sock?db=0",
        "CELERY_BROKER_URL": "redis+socket:///tmp/docbot-redis.sock?virtual_host=0",
        "PDF_RENDER_ENGINE": "libreoffice",
        "MAX_FILE_SIZE_MB": "5",
        "MAX_PDF_PAGES": "20",
        "MAX_MERGE_FILES": "5",
        "MAX_CONCURRENT_JOBS_PER_USER": "1",
        "DISABLED_ACTIONS": "ocr,pdfa",
    }
    options = []
    for key, value in variables.items():
        options.extend(["-e", f"{key}={value}"])
    try:
        docker(
            "run",
            "-d",
            "--name",
            CONTAINER,
            "--memory=512m",
            "--cpus=0.1",
            "--add-host=host.docker.internal:host-gateway",
            "-p",
            "127.0.0.1:18580:10000",
            "--volume",
            f"{directory}:/var/lib/telegram-bot-api:ro",
            *options,
            "docbot-free:ci",
        )
        for _ in range(180):
            try:
                with urllib.request.urlopen(ORIGIN + "/healthz", timeout=2) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(1)
        else:
            raise AssertionError("Free container did not become healthy")
        ports = docker(
            "exec",
            CONTAINER,
            "python",
            "-c",
            "ports={int(row.split()[1].split(':')[1],16) "
            "for row in open('/proc/net/tcp').readlines()[1:] "
            "if row.split()[3]=='0A'}; assert 6379 not in ports; assert 10000 in ports",
        )
        assert ports.returncode == 0
        assert "Press Start" in profiles["setMyDescription"]["description"]
        assert profiles["setMyShortDescription"]["short_description"]
        for index, command in enumerate(["/start", "/help"], 1):
            update(
                {
                    "update_id": index,
                    "message": {
                        "message_id": 100 + index,
                        "date": int(time.time()),
                        "chat": {"id": 42, "type": "private"},
                        "from": {"id": 42, "is_bot": False, "first_name": "Tester"},
                        "text": command,
                        "entities": [{"type": "bot_command", "offset": 0, "length": len(command)}],
                    },
                }
            )
            response = responses.get(timeout=30)
            assert "forward" in response["text"] and "reply_markup" in response
            print(f"{command} returned instructions and quick actions", flush=True)
        for index, (name, content) in enumerate(fixtures.items(), 1):
            update(
                {
                    "update_id": index * 10,
                    "message": {
                        "message_id": index,
                        "date": int(time.time()),
                        "chat": {"id": 42, "type": "private"},
                        "from": {"id": 42, "is_bot": False, "first_name": "Tester"},
                        "document": {
                            "file_id": name,
                            "file_unique_id": name,
                            "file_name": name,
                            "file_size": len(content),
                        },
                    },
                }
            )
            menu = menus.get(timeout=30)
            callback = next(
                button["callback_data"]
                for row in menu["reply_markup"]["inline_keyboard"]
                for button in row
                if button["callback_data"].endswith(":pdf")
            )
            update(
                {
                    "update_id": index * 10 + 1,
                    "callback_query": {
                        "id": str(index),
                        "chat_instance": "smoke",
                        "data": callback,
                        "message": menu,
                        "from": {"id": 42, "is_bot": False, "first_name": "Tester"},
                    },
                }
            )
            output = documents.get(timeout=180)
            assert b"%PDF-" in output, f"{name} did not produce a PDF upload"
            print(f"{name} → PDF delivered under 512 MB / 0.1 CPU", flush=True)
            time.sleep(2)
    except Exception:
        logs = docker("logs", "--tail", "100", CONTAINER, check=False)
        print((logs.stdout + logs.stderr).decode(errors="replace"))
        raise
    finally:
        docker("rm", "--force", CONTAINER, check=False)
        api.shutdown()
        temporary.cleanup()


if __name__ == "__main__":
    main()
