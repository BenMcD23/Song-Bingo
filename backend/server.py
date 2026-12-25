"""Song Bingo backend: remembers which squares each phone has ticked, so the host can check a card.

Standard library only. Run locally with the site as well: python3 backend/server.py --static .

  POST   /api/rooms                  -> {code, key}     the host opens a room
  GET    /api/rooms/CODE             -> {round, taken}
  PUT    /api/rooms/CODE/round       {round}            host only; a new round wipes every card's ticks
  PUT    /api/rooms/CODE/cards/N     {id, round, ticks} a phone claims card N and saves its ticks
  GET    /api/rooms/CODE/cards/N     -> {ticks}         host only; null if no phone has the card
  DELETE /api/rooms/CODE/cards/N     the phone that has it (X-Phone-Id), or the host
"""
import hmac, json, os, re, secrets, signal, sqlite3, sys, threading, time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

CARDS, SQUARES = 14, 16
MAX_ROOMS = 500  # the longest-unused room goes first; a game in play is touched constantly
ALPHABET = 'ABCDEFGHJKMNPQRSTUVWXYZ'  # no I, L or O: they get misread off a TV
STATIC = None


class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


class Store:
    # ponytail: one connection and one lock. Plenty for parties; split it if it ever serves thousands.
    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS rooms(code TEXT PRIMARY KEY, key TEXT, round TEXT, used REAL);
            CREATE TABLE IF NOT EXISTS cards(code TEXT, n INTEGER, phone TEXT, ticks TEXT, PRIMARY KEY(code, n));''')

    def open_room(self):
        while True:
            code = ''.join(secrets.choice(ALPHABET) for _ in range(5))
            if not self.db.execute('SELECT 1 FROM rooms WHERE code=?', (code,)).fetchone():
                break
        key = secrets.token_urlsafe(24)
        self.db.execute('INSERT INTO rooms VALUES(?,?,?,?)', (code, key, '', time.time()))
        self.db.execute('DELETE FROM rooms WHERE code NOT IN (SELECT code FROM rooms ORDER BY used DESC LIMIT ?)', (MAX_ROOMS,))
        self.db.execute('DELETE FROM cards WHERE code NOT IN (SELECT code FROM rooms)')
        return {'code': code, 'key': key}

    def room(self, code):
        row = self.db.execute('SELECT key, round, used FROM rooms WHERE code=?', (code,)).fetchone()
        if not row:
            raise Problem(404, 'no such game')
        if time.time() - row[2] > 5:
            self.db.execute('UPDATE rooms SET used=? WHERE code=?', (time.time(), code))
        return row[0], row[1]

    def taken(self, code):
        return [n for n, in self.db.execute('SELECT n FROM cards WHERE code=? ORDER BY n', (code,))]

    def card(self, code, n):
        return self.db.execute('SELECT phone, ticks FROM cards WHERE code=? AND n=?', (code, n)).fetchone()

    def new_round(self, code, name):
        self.db.execute('UPDATE rooms SET round=? WHERE code=?', (name, code))
        self.db.execute("UPDATE cards SET ticks='[]' WHERE code=?", (code,))

    def save(self, code, n, phone, ticks):
        self.db.execute('DELETE FROM cards WHERE code=? AND phone=? AND n<>?', (code, phone, n))  # one card per phone
        self.db.execute('INSERT OR REPLACE INTO cards VALUES(?,?,?,?)', (code, n, phone, json.dumps(ticks)))

    def drop(self, code, n):
        self.db.execute('DELETE FROM cards WHERE code=? AND n=?', (code, n))


def handle(store, method, path, headers, body):
    if (method, path) == ('POST', '/api/rooms'):
        return store.open_room()
    m = re.fullmatch(r'/api/rooms/([A-Za-z]{5})(?:/(round)|/cards/(\d{1,2}))?', path)
    if not m:
        raise Problem(404, 'not found')
    code, n = m[1].upper(), int(m[3] or 0)
    if m[3] and not 1 <= n <= CARDS:
        raise Problem(404, 'no such card')
    key, current = store.room(code)
    is_host = hmac.compare_digest(headers.get('X-Host-Key', '').encode(), key.encode())

    if m[2]:
        if method != 'PUT':
            raise Problem(405, 'method not allowed')
        if not is_host:
            raise Problem(403, 'host only')
        name = body.get('round')
        if not isinstance(name, str) or not 1 <= len(name) <= 64:
            raise Problem(400, 'bad round')
        if name != current:  # the host may retry, and a retry must not wipe anything
            store.new_round(code, name)
        return {'round': name}

    if not m[3]:
        if method != 'GET':
            raise Problem(405, 'method not allowed')
        return {'round': current, 'taken': store.taken(code)}

    card = store.card(code, n)
    if method == 'GET':
        if not is_host:
            raise Problem(403, 'host only')
        return {'ticks': json.loads(card[1]) if card else None}
    if method == 'DELETE':
        if not is_host and card and card[0] != headers.get('X-Phone-Id'):
            raise Problem(403, 'not your card')
        store.drop(code, n)
        return {}
    if method == 'PUT':
        phone, ticks = body.get('id'), body.get('ticks')
        if not isinstance(phone, str) or not 8 <= len(phone) <= 64:
            raise Problem(400, 'bad id')
        if not isinstance(ticks, list) or any(type(t) is not int or not 0 <= t < SQUARES for t in ticks):
            raise Problem(400, 'bad ticks')
        if card and card[0] != phone:
            raise Problem(409, 'card taken')
        # ticks from an earlier round are dropped; the reply tells the phone to clear itself
        store.save(code, n, phone, sorted(set(ticks)) if body.get('round') == current else [])
        return {'round': current}
    raise Problem(405, 'method not allowed')


class Handler(SimpleHTTPRequestHandler):
    store = None
    timeout = 15
    protocol_version = 'HTTP/1.1'

    def __init__(self, *a):
        super().__init__(*a, directory=STATIC or '/nonexistent')

    def log_message(self, *a):
        pass

    def api(self):
        path = self.path.split('?')[0]
        try:
            size = int(self.headers.get('Content-Length') or 0)
            if not 0 <= size <= 2048:
                self.close_connection = True
                raise Problem(413, 'too big')
            raw = self.rfile.read(size)
            if path == '/healthz':
                return self.reply(200, {})
            try:
                body = json.loads(raw or '{}')
            except ValueError:
                body = None
            if not isinstance(body, dict):
                raise Problem(400, 'bad JSON')
            with self.store.lock:
                out = handle(self.store, self.command, path, self.headers, body)
            self.reply(200, out)
        except Problem as p:
            self.reply(p.status, {'error': p.message})

    def reply(self, status, obj):
        data = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if STATIC and not self.path.startswith('/api/'):
            if self.path.split('?')[0] == '/player':
                self.path = '/player.html'
            return super().do_GET()
        self.api()

    do_POST = do_PUT = do_DELETE = api


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64


def serve(db, port, host='0.0.0.0'):
    handler = type('H', (Handler,), {'store': Store(db)})
    return Server((host, port), handler)


if __name__ == '__main__':
    if '--static' in sys.argv:
        STATIC = os.path.abspath(sys.argv[sys.argv.index('--static') + 1])
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))  # as PID 1 in a container it would be ignored; SQLite is safe to stop
    serve(os.environ.get('DB', ':memory:'), int(os.environ.get('PORT', 8000))).serve_forever()
