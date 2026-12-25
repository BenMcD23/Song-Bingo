# Song Bingo

Live at https://song-bingo-five.vercel.app. A static site on Vercel (no build step), with a small backend in `backend/`.

- `/` bingo cards for phones
- `/player` the player for the laptop and TV
- `/cards.pdf` printable cards

## Rules the player follows

- A song counts for the cards once it has been heard for a second.
- A song skipped before that comes back once at the end.
- If YouTube blocks a video, the title is shown and everyone gets it free.
- If a clip stops loading partway, the game moves on after 6 seconds.

## Checking a card

Scanning the QR puts a phone in the game (or type the 5-letter code). Each phone has one card, each card one phone, and every tick is saved to the backend.
The host's check screen shows what that person ticked: gold if the song was played, red if not. It never points out a square they missed.

For a paper card, or if the backend is down, the host taps the squares the person has crossed off instead. The game itself runs without the backend.

## Backend

`backend/server.py`: one Python file, standard library only, SQLite on a small volume. Vercel forwards `/api` to it (`vercel.json`).
It runs on the k3s cluster, on `home`. Argo CD deploys `backend/` from `main` (`clusters/prod/song-bingo.yaml` in k3s-homelab).

    python3 -m unittest discover backend

## Deploy

Push to `main` and Vercel deploys it. Other branches get a preview, which may ask people to log in to Vercel.

## Changing songs or cards

The songs and cards are in `player.html` (`S` and `C`), and the card titles again in `index.html` (`T`).
`cards.pdf` is a separate file and does not update itself. After a change, run `python3 check.py`.

## Run locally

    python3 backend/server.py --static .

Then open http://localhost:8000/player
