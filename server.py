import json, os, re, shutil, tempfile, webbrowser, threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, quote
import secrets, base64
import imageio_ffmpeg, yt_dlp

ROOT = Path(__file__).resolve().parent
HOSTED = os.getenv('STATUS_HOSTED') == '1'
PORT = int(os.getenv('PORT','8080')) if HOSTED else 8765
BASE = (os.getenv('PUBLIC_ORIGIN') or os.environ['RENDER_EXTERNAL_URL']).rstrip('/') if HOSTED else 'http://127.0.0.1:8765'
storage = tempfile.TemporaryDirectory() if HOSTED else None
OUT = Path(storage.name) if HOSTED else Path.home() / 'Downloads' / 'Status Hub'
FF = Path(shutil.which('ffmpeg')) if HOSTED and os.name != 'nt' else ROOT / '.venv' / 'ffmpeg.exe'
if not FF.exists():
    shutil.copyfile(imageio_ffmpeg.get_ffmpeg_exe(), FF)
tickets = {}
slots = threading.BoundedSemaphore(2)

def expire(token):
    with lock:
        item = tickets.pop(token,None)
    if item:
        item[0].unlink(missing_ok=True)

def deliver(file, name):
    token = secrets.token_urlsafe(32)
    dest = OUT / token
    file.rename(dest)
    with lock:
        tickets[token] = (dest,name)
    timer = threading.Timer(600, expire, args=(token,))
    timer.daemon = True
    timer.start()
    return dict(name=name, size=dest.stat().st_size, download='/files/'+token)

lock = threading.Lock()

def validate(url):
    u = urlsplit(url)
    if u.scheme != 'https' or u.username or u.port or not re.fullmatch(
        r'(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be|instagram\.com|instagr\.am)', u.netloc.lower()):
        raise ValueError('Paste a public Instagram or YouTube HTTPS link.')
    if u.path in ('','/','/playlist') or u.path.startswith(('/channel/', '/@', '/redirect')):
        raise ValueError('Choose a single video or reel.')

def process(data, emit=lambda event: None):
    url = data['url']
    validate(url)
    opts = dict(quiet=True, no_warnings=True, noplaylist=True, playlistend=1,
                socket_timeout=20, retries=2, ffmpeg_location=str(FF), windowsfilenames=True,
                js_runtimes={'node':{}}, allowed_extractors=['Youtube','Instagram'])
    if 'format' not in data:
        with yt_dlp.YoutubeDL(opts) as y:
            info = y.extract_info(url, download=False)
        if not info or info.get('entries') is not None or info.get('is_live'):
            raise ValueError('Use a single recorded video or reel.')
        heights = sorted({int(f['height']) for f in info.get('formats',[])
                          if f.get('height') and f.get('vcodec') != 'none'}, reverse=True)
        return dict(title=info.get('title') or 'Untitled', image=info.get('thumbnail'),
                    duration=info.get('duration'), heights=heights, source=info['extractor_key'])
    fmt = data['format']
    q = int(data['quality'])
    if fmt == 'mp4' and 0 <= q <= 16384:
        cap = f'[height<={q}]' if q else ''
        opts.update(format=f'bv[ext=mp4]{cap}+ba[ext=m4a]/b[ext=mp4]{cap}/bv[ext=mp4]{cap}',
                    merge_output_format='mp4')
    elif fmt in ('mp3','m4a') and q in (128,192,256):
        opts.update(format='ba/b', postprocessors=[dict(key='FFmpegExtractAudio',
                    preferredcodec=fmt, preferredquality=str(q))])
    else:
        raise ValueError('Unsupported format or quality.')
    tracks = {}
    def progress(d):
        if d['status'] != 'downloading':
            return
        info = d.get('info_dict') or {}
        key = d.get('filename')
        if key not in tracks:
            tracks[key] = len(tracks) + 1
        kind = 'audio' if info.get('vcodec') == 'none' else 'video' if info.get('acodec') == 'none' else 'media'
        emit(dict(stage=f'Downloading {kind}', part=tracks[key],
                  received=d.get('downloaded_bytes') or 0,
                  total=d.get('total_bytes') or d.get('total_bytes_estimate'),
                  approximate=not d.get('total_bytes'), speed=d.get('speed'), eta=d.get('eta')))

    def post(d):
        if d['status'] == 'started':
            stage = {'Merger':'Combining video and audio', 'ExtractAudio':'Preparing '+fmt.upper()+' audio'}
            emit(dict(stage=stage.get(d['postprocessor'], 'Finishing download')))

    opts.update(progress_hooks=[progress], postprocessor_hooks=[post], noprogress=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        opts['outtmpl'] = str(Path(tmp) / '%(title).90s.%(ext)s')
        with yt_dlp.YoutubeDL(opts) as y:
            y.extract_info(url, download=True)
        emit(dict(stage="Saving file"))
        files = list(Path(tmp).glob('*.'+fmt))
        if len(files)!=1 or not files[0].stat().st_size:
            raise ValueError('No matching file. Try another quality.')
        file = files[0]
        if HOSTED:
            return deliver(file,file.name)
        with lock:
            dest = OUT / file.name
            i = 1
            while dest.exists():
                dest = OUT / f'{file.stem} ({i}).{fmt}'
                i += 1
            file.rename(dest)
        return dict(name=dest.name, path=str(dest), size=dest.stat().st_size)

PASSWORD = os.getenv('STATUS_PASSWORD') if HOSTED else None
if HOSTED and os.getenv('RENDER') and not PASSWORD:
    raise RuntimeError('Set STATUS_PASSWORD in Render')

class Handler(BaseHTTPRequestHandler):
    def authorized(self):
        if not PASSWORD:
            return True
        expected = b'Basic ' + base64.b64encode(('madds:' + PASSWORD).encode())
        if secrets.compare_digest(self.headers.get('Authorization','').encode(), expected):
            return True
        self.send_response(401)
        self.send_header('WWW-Authenticate','Basic realm="Status Hub"')
        self.send_header('Content-Length','0')
        self.end_headers()
        return False

    def reply(self, body, mime='application/json', status=200):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(body)))
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Frame-Options','DENY')
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, *args):
        if not self.path.startswith('/files/'):
            super().log_request(*args)

    def do_GET(self):
        if self.path == '/healthz':
            return self.reply(b'{"ok":true}')
        if not self.authorized():
            return
        if HOSTED and self.path.startswith('/files/'):
            with lock:
                item = tickets.pop(self.path[7:],None)
            if not item:
                return self.send_error(404)
            file,name = item
            try:
                self.send_response(200)
                self.send_header('Cache-Control','private, no-store')
                self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Length',str(file.stat().st_size))
                self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(name))
                self.end_headers()
                with file.open('rb') as src:
                    shutil.copyfileobj(src,self.wfile)
            finally:
                file.unlink(missing_ok=True)
            return
        page = {'/':('index.html','text/html; charset=utf-8'),'/Icon.png':('Icon.png','image/png')}
        for icon in ('instagram.png', 'yt_icon_red_digital.png', 'headername.png', 'maddsdark.png'):
            page['/assets/' + icon] = ('assets/' + icon, 'image/png')
        if self.path not in page or (not HOSTED and self.headers.get('Host') != BASE[7:]):
            return self.send_error(404)
        name,mime = page[self.path]
        self.reply((ROOT/name).read_bytes(),mime)

    def do_POST(self):
        if not self.authorized():
            return
        if self.path != '/api' or self.headers.get('Origin') != BASE or (not HOSTED and self.headers.get('Host') != BASE[7:]):
            return self.send_error(403)
        if HOSTED and not slots.acquire(blocking=False):
            return self.reply(b'{"error":"Server busy. Try again shortly."}',status=503)
        try:
            length = int(self.headers['Content-Length'])
            if not 0 < length <= 8192:
                raise ValueError('Invalid request length.')
            data = json.loads(self.rfile.read(length))
            if data == {'location':True}:
                result = {'folder':'Browser downloads' if HOSTED else str(OUT), 'hosted':HOSTED}
            elif 'format' in data:
                self.send_response(200)
                self.send_header('Content-Type','application/x-ndjson')
                self.send_header('Cache-Control','no-store')
                self.send_header('Connection','close')
                self.send_header('X-Accel-Buffering','no')
                self.end_headers()
                def emit(event):
                    try:
                        self.wfile.write((json.dumps(event)+'\n').encode())
                        self.wfile.flush()
                    except OSError:
                        pass  # Finish saving even when the tab closes.
                try:
                    emit(dict(stage='Preparing download'))
                    emit(dict(result=process(data, emit)))
                except Exception as exc:
                    emit(dict(error=str(exc)[:420]))
                return
            elif not HOSTED and data == {'folder':True}:
                OUT.mkdir(parents=True, exist_ok=True)
                os.startfile(OUT)
                result = {}
            else:
                result = process(data)
            self.reply(json.dumps(result).encode())
        except Exception as exc:
            self.reply(json.dumps(dict(error=str(exc)[:420])).encode(),status=400)

        finally:
            if HOSTED:
                slots.release()

if __name__ == '__main__':
    server = ThreadingHTTPServer(('0.0.0.0' if HOSTED else '127.0.0.1',PORT),Handler)
    print('Status Hub running at',BASE,'- close this window to stop')
    if not HOSTED:
        webbrowser.open(BASE)
    server.serve_forever()
