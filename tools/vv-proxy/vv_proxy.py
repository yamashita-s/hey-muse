#!/usr/bin/env python3
"""OpenAI-style /audio/speech -> VOICEVOX engine proxy (for echod / hey-muse).
Usage: VV_BASE=http://192.168.1.10:50021 python3 vv_proxy.py [port]
"""
import json, os, sys, urllib.request, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VV_BASE = os.environ.get("VV_BASE", "http://192.168.1.10:50021").rstrip("/")
DEFAULT_SPEAKER = int(os.environ.get("VV_SPEAKER", "2"))

def vv_post(path, params, data=None, ctype=None):
    url = VV_BASE + path + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, data=data, method="POST")
    if ctype:
        req.add_header("Content-Type", ctype)
    return urllib.request.urlopen(req, timeout=60)

def synthesize(text, speaker):
    q = vv_post("/audio_query", {"text": text, "speaker": speaker})
    query = q.read()
    s = vv_post("/synthesis", {"speaker": speaker}, data=query, ctype="application/json")
    wav = s.read()
    i = wav.find(b"data")
    if i < 0:
        raise ValueError("no data chunk in wav")
    return wav[i + 8:]

class H(BaseHTTPRequestHandler):
    def do_POST(self):
        if not self.path.rstrip("/").endswith("/audio/speech"):
            self.send_error(404)
            return
        try:
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            text = body.get("input", "")
            voice = str(body.get("voice", ""))
            try:
                speaker = int(voice)
            except ValueError:
                speaker = DEFAULT_SPEAKER
            pcm = synthesize(text, speaker)
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(pcm)))
            self.end_headers()
            self.wfile.write(pcm)
        except Exception as e:
            msg = ("speech proxy: %s" % e).encode()
            self.send_response(500)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    print("vv_proxy on :%d -> %s (speaker default %d)" % (port, VV_BASE, DEFAULT_SPEAKER))
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
