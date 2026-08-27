# TODO

Remaining findings from the code review, not yet fixed.

## GUILD_IDS default is `[""]` instead of "no restriction"

`bot/main.py:17`:

```python
GUILD_IDS = os.getenv("GUILD_IDS", "").split(",")
```

If `GUILD_IDS` is unset, this evaluates to `[""]` — a list containing one empty-string
"guild ID" — instead of `None`/`[]` (which py-cord treats as "register commands globally").
It's also never cast to `int`, even though Discord guild IDs are snowflakes.

Suggested fix:

```python
GUILD_IDS = [int(g) for g in os.getenv("GUILD_IDS", "").split(",") if g] or None
```

## Minor / cosmetic

- `bot/main.py`, `hello()`: the f-string has stray literal `f` characters left over from a
  bad edit — `f"in f{ctx.guild.name} f{ctx.channel.type}!"` renders as e.g.
  "in fLobby fpublic_thread!" instead of "in Lobby public_thread!". Also `ctx.guild` can be
  `None` in a DM, which would raise `AttributeError` there.
- `bot/wordpress.py`, the `main()`/`if __name__ == "__main__":` block (a standalone manual
  test script, not used by the actual bot): the `except BotException` branch prints the
  error but doesn't `return`, so execution falls through to
  `await wp.delete_calendar_event(event.id)` where `event` was never assigned →
  `NameError`. Add a `return` after the print.
- `README.md` is stale boilerplate — it references `requirements.txt`, `bot/commands/`,
  `bot/utils/`, none of which exist. Doesn't mention `uv`/`pyproject.toml` or the
  WordPress/MySQL integration at all.
- Heavy mixing of `print()` and `logging` throughout `bot/main.py` (channel checks, thread
  creation, permission errors use `print`, while `logging.basicConfig` is already set up).
  Worth converting to `logging` consistently, especially for a bot meant to run unattended.
