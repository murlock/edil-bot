# TODO

Remaining findings from the code review.

## GUILD_IDS default is `[""]` instead of "no restriction" — FIXED

`bot/main.py:18` now casts to `int` and yields `None` (global commands) when
`GUILD_IDS` is unset, instead of `[""]`.

## Minor / cosmetic

- `bot/main.py`, `hello()`: stray literal `f` characters removed from the f-string, and
  `ctx.guild` being `None` in a DM is now guarded (falls back to `"DM"`). — FIXED
- `bot/wordpress.py`, the `main()`/`if __name__ == "__main__":` block: added a `return`
  after the `BotException` print so execution no longer falls through to
  `await wp.delete_calendar_event(event.id)` with an unassigned `event`. — FIXED
- `README.md` is stale boilerplate — it references `requirements.txt`, `bot/commands/`,
  `bot/utils/`, none of which exist. Doesn't mention `uv`/`pyproject.toml` or the
  WordPress/MySQL integration at all.
- Heavy mixing of `print()` and `logging` throughout `bot/main.py` — converted all
  `print()` calls to `logging.info`/`logging.error`. — FIXED
