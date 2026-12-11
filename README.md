# BUIWORK reader

Reads public Telegram job channels, sorts each job into your four field channels and reposts it
with a header (title, posted date, place, hashtags), the original message in a collapsible quote,
and a "View original & apply" button. Runs free on GitHub Actions every 30 minutes.

## Files
- `config.py`  - sources, your channel usernames, cities, keywords, filters (the file you edit)
- `reader.py`  - the program (you should not need to edit it)
- `requirements.txt`, `state.json` - dependencies and the memory of what was already posted
- `.github/workflows/reader.yml` - the schedule

## Setup (about 20 minutes, no card needed)
1. Create a free GitHub account and a NEW PUBLIC repository named `buiwork-reader`
   (public repositories get unlimited free Actions minutes).
2. Add the five files above to the repository (Add file > Create new file; typing
   `.github/workflows/reader.yml` as the name creates the folders). Put `{}` in `state.json`.
3. Settings > Secrets and variables > Actions:
   - Secrets tab > New secret: name `BOT_TOKEN`, value = your BotFather token.
   - Variables tab > New variable: name `TEST_CHAT`, value = your private test channel
     (its @username while it is temporarily public, or its numeric id like -1001234567890).
     While `TEST_CHAT` exists, EVERY post goes to the test channel and shows its route.
4. Edit `config.py`: check the `CHANNELS` usernames match yours.

## First runs
1. Actions tab > BUIWORK reader > Run workflow: backfill `5`, dry_run `true`.
   Open the run log. Every source shows how many posts it found and what it would post.
   A source that says "no posts found" has a wrong handle or no web preview.
2. Run again with backfill `5`, dry_run `false`. Look at the test channel: check the
   header, the quote, the button, and whether each job went to the right channel.
3. Tune `config.py` (keywords, sources) and repeat until you are happy.
4. Go live: delete the `TEST_CHAT` variable. The next run posts to the real channels.

## Notes
- Posts without text (image-only flyers) are skipped, because they cannot be sorted.
- Mostly-Amharic posts, scams, jobs abroad, old posts and duplicates are skipped.
- The run log ends with a summary of what was posted and why others were skipped.
- Secrets never go into the code or the repository. If the token leaks, send /revoke to BotFather.
