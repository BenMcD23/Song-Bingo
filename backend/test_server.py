"""Run: python3 -m unittest discover backend"""
import http.client, json, os, tempfile, threading, unittest
import server

A, B = 'phone-aaaa', 'phone-bbbb'


class Api(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.start()
        _, room = self.call('POST', '/api/rooms')
        self.room, self.host = '/api/rooms/' + room['code'], {'X-Host-Key': room['key']}

    def start(self):
        self.srv = server.serve(os.path.join(self.dir.name, 'db'), 0, '127.0.0.1')
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown(); self.srv.server_close(); self.srv.RequestHandlerClass.store.db.close()

    def tearDown(self):
        self.stop(); self.dir.cleanup()

    def call(self, method, path, body=None, headers={}):
        c = http.client.HTTPConnection('127.0.0.1', self.srv.server_port, timeout=5)
        c.request(method, path, body if isinstance(body, str) else json.dumps(body) if body is not None else None, headers)
        r = c.getresponse(); out = json.loads(r.read()); c.close()
        return r.status, out

    def tick(self, n, phone, ticks, rnd=''):
        return self.call('PUT', f'{self.room}/cards/{n}', {'id': phone, 'round': rnd, 'ticks': ticks})

    def seen(self, n):
        return self.call('GET', f'{self.room}/cards/{n}', headers=self.host)[1]['ticks']

    def test_host_sees_exactly_what_the_phone_ticked(self):
        self.assertIsNone(self.seen(3))
        self.assertEqual(self.tick(3, A, [5, 0, 5])[0], 200)
        self.assertEqual(self.seen(3), [0, 5])
        self.tick(3, A, [5])
        self.assertEqual(self.seen(3), [5])

    def test_only_the_host_can_look_or_start_a_round(self):
        self.tick(3, A, [1])
        for h in ({}, {'X-Host-Key': 'wrong'}, {'X-Host-Key': 'é'}, {'X-Phone-Id': A}):
            h = {k: v.encode('utf-8') for k, v in h.items()}
            self.assertEqual(self.call('GET', self.room + '/cards/3', headers=h)[0], 403)
            self.assertEqual(self.call('PUT', self.room + '/round', {'round': 'x'}, h)[0], 403)
        self.assertEqual(self.seen(3), [1])

    def test_a_card_belongs_to_one_phone_and_a_phone_to_one_card(self):
        self.tick(3, A, [1])
        self.assertEqual(self.tick(3, B, [2])[0], 409)
        self.assertEqual(self.seen(3), [1])
        self.tick(4, A, [])
        self.assertEqual(self.call('GET', self.room)[1]['taken'], [4])
        self.assertEqual(self.tick(3, B, [2])[0], 200)

    def test_giving_a_card_back(self):
        self.tick(3, A, [1])
        self.assertEqual(self.call('DELETE', self.room + '/cards/3', headers={'X-Phone-Id': B})[0], 403)
        self.assertEqual(self.call('DELETE', self.room + '/cards/3', headers={'X-Phone-Id': A})[0], 200)
        self.tick(3, A, [1])
        self.assertEqual(self.call('DELETE', self.room + '/cards/3', headers=self.host)[0], 200)
        self.assertIsNone(self.seen(3))

    def test_a_new_round_wipes_ticks_once_and_ignores_stale_phones(self):
        self.tick(3, A, [1])
        self.call('PUT', self.room + '/round', {'round': 'g1'}, self.host)
        self.assertEqual(self.seen(3), [])
        self.assertEqual(self.tick(3, A, [1]), (200, {'round': 'g1'}))  # still on the old round
        self.assertEqual(self.seen(3), [])
        self.tick(3, A, [7], 'g1')
        self.call('PUT', self.room + '/round', {'round': 'g1'}, self.host)  # a retry
        self.assertEqual(self.seen(3), [7])

    def test_rejects_rubbish(self):
        for ticks in (None, 'x', [16], [-1], [True], ['1'], [1.5], {}):
            self.assertEqual(self.tick(3, A, ticks)[0], 400, ticks)
        for phone in (None, 'short', 'x' * 65, 5):
            self.assertEqual(self.tick(3, phone, [])[0], 400, phone)
        for body in ('{', '[]', '"x"'):
            self.assertEqual(self.call('PUT', self.room + '/cards/3', body)[0], 400)
        self.assertEqual(self.call('PUT', self.room + '/cards/3', 'x' * 3000)[0], 413)
        for bad in (None, '', 5, 'x' * 65):
            self.assertEqual(self.call('PUT', self.room + '/round', {'round': bad}, self.host)[0], 400)
        for n in (0, 15, 99):
            self.assertEqual(self.tick(n, A, [])[0], 404)
        self.assertEqual(self.call('GET', '/api/rooms/ZZZZZ')[0], 404)
        self.assertEqual(self.call('GET', '/server.py')[0], 404)
        self.assertEqual(self.call('POST', self.room)[0], 405)

    def test_games_are_separate_and_codes_ignore_case(self):
        _, other = self.call('POST', '/api/rooms')
        self.tick(3, A, [1])
        self.assertEqual(self.call('GET', '/api/rooms/' + other['code'].lower())[1]['taken'], [])
        self.assertEqual(self.call('GET', self.room + '/cards/3', headers={'X-Host-Key': other['key']})[0], 403)

    def test_ticks_survive_a_restart(self):
        self.tick(3, A, [1, 2])
        self.stop(); self.start()
        self.assertEqual(self.seen(3), [1, 2])

    def test_old_rooms_are_dropped_first(self):
        keep, server.MAX_ROOMS = server.MAX_ROOMS, 3
        try:
            self.srv.RequestHandlerClass.store.db.execute('UPDATE rooms SET used=0')
            first = self.room
            self.tick(3, A, [1])  # in use again, so it must stay
            stale = self.call('POST', '/api/rooms')[1]['code']
            self.srv.RequestHandlerClass.store.db.execute('UPDATE rooms SET used=1 WHERE code=?', (stale,))
            for _ in range(2): self.call('POST', '/api/rooms')
            self.assertEqual(self.call('GET', '/api/rooms/' + stale)[0], 404)
            self.assertEqual(self.call('GET', first)[0], 200)
        finally:
            server.MAX_ROOMS = keep

    def test_a_whole_party_ticking_at_once(self):
        def play(n):
            for i in range(16): self.assertEqual(self.tick(n, f'phone-{n:04}', list(range(i + 1)))[0], 200)
        ts = [threading.Thread(target=play, args=(n,)) for n in range(1, 15)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual([self.seen(n) for n in range(1, 15)], [list(range(16))] * 14)


if __name__ == '__main__':
    unittest.main()
