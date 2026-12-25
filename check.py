"""Checks the bingo cards are fair and that phones and the host agree. Run: python3 check.py"""
import json, re

player = open('player.html', encoding='utf-8').read()
phone = open('index.html', encoding='utf-8').read()
songs = json.loads(re.search(r'const S=(\[.*?\]),C=', player)[1])
cards = json.loads(re.search(r',C=(\[\[.*?\]\]);', player)[1])
titles = json.loads(re.search(r'const T=(\[\[.*?\]\]),\$', phone)[1])

assert [[songs[i]['t'] for i in c] for c in cards] == titles, 'phone cards differ from the player'
assert len({s['t'] for s in songs}) == len({s['v'] for s in songs}) == len(songs), 'repeated song or video'
assert all(len(set(c)) == 16 for c in cards), 'a card repeats a song'
assert {i for c in cards for i in c} == set(range(len(songs))), 'a song is on no card'
print(f'OK: {len(songs)} songs, {len(cards)} cards')
