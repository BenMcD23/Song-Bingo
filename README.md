# Song Bingo

Live at https://song-bingo-five.vercel.app. Static site: no build step and no backend.

- `/` bingo cards for phones
- `/player` the player for the laptop and TV
- `/cards.pdf` printable cards

## Rules the player follows

- A song counts for the cards once it has been heard for a second.
- A song skipped before that comes back once at the end.
- If YouTube blocks a video, the title is shown and everyone gets it free.
- If a clip stops loading partway, the game moves on after 6 seconds.

## Deploy

Push to `main` and Vercel deploys it. Other branches get a preview, which may ask people to log in to Vercel.

## Changing songs or cards

The songs and cards are in `player.html` (`S` and `C`), and the card titles again in `index.html` (`T`).
`cards.pdf` is a separate file and does not update itself. After a change, run `python3 check.py`.

## Run locally

    python3 -m http.server 8000

Then open http://localhost:8000/player.html
