import datetime
import logging
import os
import re
import sys

import dateparser
import discord
from discord.ext import tasks
from dotenv import load_dotenv

from .db import Reservation, ReservationStore
from .formatting import format_day, format_time
from .forms import EventTypeView, MyView, OverlapView, ReservationParams
from .overlaps import find_overlaps, format_overlap_message
from .reminders import TIMEZONE, WAKE_UP_TIME, wake_up_upcoming_threads
from .wordpress import CreateResult, WordpressMulti, load_sites_from_env

logging.basicConfig(level=logging.INFO)
load_dotenv(verbose=True)


TOKEN = os.getenv("DISCORD_TOKEN")
EVENTS_CHANNEL_ID = int(os.getenv("EVENTS_CHANNEL_ID", "-1"))
GUILD_IDS = [int(g) for g in os.getenv("GUILD_IDS", "").split(",") if g] or None


def parse_role_id(raw: str | None) -> int | None:
    """Return the role ID from ROLE_ALLOWED_ID, or None when it is missing or not a positive integer.

    Never raises: the bot refuses to start in main() instead, so importing this module (e.g. in tests)
    works without the variable set."""
    if raw is None or not raw.strip().isdigit():
        return None
    role_id = int(raw)
    return role_id if role_id > 0 else None


# Discord role held by "permanents" (trained members): only they may run /ouverture, /edit, /annulation and /tag.
ROLE_ALLOWED_ID = parse_role_id(os.getenv("ROLE_ALLOWED_ID"))
NOT_ALLOWED_MESSAGE = (
    "Seules les permanents peuvent ouvrir l'EDIL. Si vous êtes intéressé, n'hésitez pas à demander !"
)

DATE_PARSER_SETTINGS = {"PREFER_DATES_FROM": "future"}
# MAX_RESERVATION_ADVANCE_DAYS = 90
MAX_RESERVATION_ADVANCE_DAYS = 0
# Discord's limit on forum tags applied to a single thread.
MAX_APPLIED_TAGS = 5

# Matches "14", "14h", "14h30", "14:30" — anything else is rejected before it
# ever reaches dateparser, which otherwise silently misreads bare inputs like
# "14" as a day-of-month or "14h" as the current time instead of an hour.
TIME_INPUT_RE = re.compile(r"^\s*([01]?\d|2[0-3])\s*(?:[:hH]\s*([0-5]\d)?)?\s*$")


def parse_time_input(value: str) -> datetime.time | None:
    match = TIME_INPUT_RE.match(value)
    if not match:
        return None
    hour, minute = match.group(1), match.group(2) or "00"
    parsed = dateparser.parse(f"{hour}:{minute}", languages=["fr"])
    return parsed.time() if parsed else None


def has_allowed_role(author: discord.User | discord.Member) -> bool:
    """True when the caller is a server member holding the ROLE_ALLOWED_ID role."""
    if ROLE_ALLOWED_ID is None or not isinstance(author, discord.Member):
        return False
    return any(role.id == ROLE_ALLOWED_ID for role in author.roles)


async def reject_if_not_allowed(ctx: discord.ApplicationContext) -> bool:
    """Reply privately and return True when the caller lacks the permanent role."""
    if has_allowed_role(ctx.author):
        return False
    await ctx.response.send_message(NOT_ALLOWED_MESSAGE, ephemeral=True)
    return True


def format_thread_name(
    date: datetime.date, start: datetime.time, end: datetime.time, author: str, event_type: str
) -> str:
    return f"[{event_type}][{format_day(date)}] {format_time(start)} - {format_time(end)} par {author}"


def format_thread_content(event_type: str, name: str, date_str: str, comment: str) -> str:
    """Body of the thread's starter message, written at creation and rewritten by /edit."""
    content = f"Reservation details:\nType: {event_type}\nName: {name}\nDate: {date_str}"
    if comment:
        content += f"\nCommentaire: {comment}"
    return content


# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events
# intents.guilds = True    # Enable guild-related events
# intents.message_content = True  # Required for processing message content, is it needed


bot: discord.Bot = discord.Bot(intents=intents)
wordpress: WordpressMulti = load_sites_from_env()
reservations: ReservationStore = ReservationStore(
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "3306")),
    user=os.getenv("DB_USER", ""),
    password=os.getenv("DB_PASSWORD", ""),
    database=os.getenv("DB_NAME", "edil_bot"),
)


@tasks.loop(time=WAKE_UP_TIME)
async def wake_up_threads() -> None:
    """Every day at 13:00 (Paris), bump the threads of the events taking place in 7 days or tomorrow."""
    # An exception escaping a py-cord loop stops it until the bot restarts.
    try:
        await wake_up_upcoming_threads(bot, reservations, EVENTS_CHANNEL_ID, datetime.datetime.now(TIMEZONE))
    except Exception:  # pylint: disable=broad-exception-caught
        logging.exception("The daily thread wake-up failed; will retry tomorrow.")


@bot.event
async def on_ready() -> None:
    if bot.user is None:
        return
    logging.info("Logged in as %s - %s", bot.user.name, bot.user.id)
    # Warm up the DB pool. connect() is idempotent, and the store connects lazily on first
    # use, so a failure here (e.g. MySQL still starting after a reboot) is only logged.
    try:
        await reservations.connect()
    except Exception:  # pylint: disable=broad-exception-caught
        logging.exception("Could not connect to the database at startup; will retry on first use.")
    # on_ready fires again on every gateway reconnect, and starting a running loop raises.
    if not wake_up_threads.is_running():
        wake_up_threads.start()


@bot.slash_command(description="Dis bonjour au bot", guild_ids=GUILD_IDS)
async def hello(ctx: discord.ApplicationContext) -> None:
    if ctx.channel is None:
        await ctx.response.send_message("Pas de channel !", ephemeral=True)
        return
    guild_name = ctx.guild.name if ctx.guild else "DM"
    await ctx.response.send_message(
        f"Hello {ctx.author.name}! in {guild_name} {ctx.channel.type}!",
        ephemeral=True,
    )
    logging.info("%s %s", ctx.channel.id, ctx.channel.type)


def get_channel() -> discord.ForumChannel | None:
    logging.info("Checking...")
    channel = bot.get_channel(EVENTS_CHANNEL_ID)
    if channel is None:
        logging.error(
            "Channel with ID %s not found. Please verify the ID and ensure the bot has access.",
            EVENTS_CHANNEL_ID,
        )
        return None
    if isinstance(channel, discord.abc.PrivateChannel) or channel.type != discord.ChannelType.forum:
        logging.error(
            "Channel with ID %s is not a forum channel. Please ensure the channel is configured as a forum.",
            EVENTS_CHANNEL_ID,
        )
        return None
    forum: discord.ForumChannel = channel  # type: ignore
    return forum


class EventDetailsModal(discord.ui.Modal):  # pylint: disable=too-many-instance-attributes,abstract-method
    """Shared name/date/start/end/comment fields and validation for the creation and
    edit modals, which otherwise differ only in what their callback does with them."""

    def __init__(self, title: str, **kwargs: str | None) -> None:
        super().__init__(title=title)
        self.name = discord.ui.InputText(
            label="Titre de l'évènement", placeholder="Titre", value=kwargs.get("name")
        )
        self.date = discord.ui.InputText(
            label="Date",
            placeholder="YYYY-MM-DD, demain, dans 3 jours...",
            value=kwargs.get("date"),
            style=discord.InputTextStyle.short,
        )
        self.parsed_date: datetime.date | None = None
        self.start = discord.ui.InputText(
            label="Début",
            placeholder="14:30, 14h30, 14h",
            value=kwargs.get("start"),
            style=discord.InputTextStyle.short,
        )
        self.end = discord.ui.InputText(
            label="Fin",
            placeholder="14:30, 14h30, 14h",
            value=kwargs.get("end"),
            style=discord.InputTextStyle.short,
        )
        self.start_time: datetime.time | None = None
        self.end_time: datetime.time | None = None
        self.comment = discord.ui.InputText(
            label="Commentaire",
            placeholder="Le thème, nombre de tables, ...",
            value=kwargs.get("comment"),
            style=discord.InputTextStyle.multiline,
        )
        self.add_item(self.name)
        self.add_item(self.date)
        self.add_item(self.start)
        self.add_item(self.end)
        self.add_item(self.comment)

    def get_errors(self, *, allow_past_date: bool = False) -> list[str]:
        """`allow_past_date` lets /edit touch a reservation whose date is today or
        already past (e.g. extending the end time of an event currently in progress),
        without reopening the "date must be in the future" rule creation relies on."""
        errors: list[str] = []
        try:
            if not self.name.value or len(self.name.value) < 3:
                errors.append("Le titre doit contenir au moins 3 caractères.")
            parsed = dateparser.parse(self.date.value or "", languages=["fr"], settings=DATE_PARSER_SETTINGS)
            if parsed is None:
                errors.append("Date invalide. Merci d'indiquer une date valide (ex : 2026-09-15, demain).")
            else:
                reservation_date = parsed.date()
                today = datetime.date.today()
                if not allow_past_date and reservation_date < today:
                    errors.append("La date doit être dans le futur.")
                elif 0 < MAX_RESERVATION_ADVANCE_DAYS < (reservation_date - today).days:
                    errors.append(f"La date doit être dans les {MAX_RESERVATION_ADVANCE_DAYS} prochains jours.")
                else:
                    self.parsed_date = reservation_date
            if not self.start.value or not self.end.value:
                errors.append("Les heures de début et de fin doivent être renseignées.")
            else:
                start_time = parse_time_input(self.start.value)
                end_time = parse_time_input(self.end.value)
                if start_time is None or end_time is None:
                    errors.append(
                        "Les heures de début et de fin doivent être au format HH:MM ou HHhMM (ex : 14:30, 14h30, 14h)."
                    )
                elif start_time >= end_time:
                    errors.append("L'heure de début doit être avant l'heure de fin.")
                else:
                    self.start_time = start_time
                    self.end_time = end_time
        except Exception:  # pylint: disable=broad-exception-caught
            logging.exception("An error occurred while processing the reservation.")
            errors.append("Une erreur est survenue, merci de contacter un administrateur.")
        return errors

    def field_values(self) -> dict[str, str | None]:
        """The submitted values, to reopen the form already filled. The date is the parsed one:
        "demain" would mean another day if the form is reopened after midnight."""
        return {
            "name": self.name.value,
            "date": self.parsed_date.isoformat() if self.parsed_date else self.date.value,
            "start": self.start.value,
            "end": self.end.value,
            "comment": self.comment.value,
        }


class ReservationModal(EventDetailsModal):  # pylint: disable=abstract-method
    def __init__(self, author: str, author_id: int, event_type: str, **kwargs: str | None) -> None:
        super().__init__(title="Reservation à l'EDIL", **kwargs)
        self.author = author
        self.author_id = author_id
        self.event_type = event_type

    async def callback(self, interaction: discord.Interaction) -> None:
        # Acknowledge immediately: get_errors() (dateparser, etc.) can take longer than
        # Discord's 3s window for the initial response, which would otherwise raise
        # "Unknown interaction" (404 / error 10062) once we finally try to respond.
        await interaction.response.defer(ephemeral=True)
        errors = self.get_errors()
        if errors:
            await _send_validation_errors(interaction, errors, self)
            return
        await self._submit(interaction, force=False)

    def _reopen(self) -> "ReservationModal":
        return ReservationModal(self.author, self.author_id, self.event_type, **self.field_values())

    async def _force(self, interaction: discord.Interaction) -> None:
        await self._submit(interaction, force=True)

    async def _submit(self, interaction: discord.Interaction, *, force: bool) -> None:
        """Publish the validated event, unless it overlaps another one and `force` is False."""
        assert self.parsed_date is not None
        assert self.start_time is not None
        assert self.end_time is not None

        # Check the DB before publishing anything: otherwise we would create the forum
        # thread and the WordPress events only to roll them back in _save_or_rollback.
        try:
            await reservations.ping()
            overlaps = (
                {}
                if force
                else await find_overlaps(reservations, self.parsed_date, self.start_time, self.end_time)
            )
        except Exception:  # pylint: disable=broad-exception-caught
            logging.exception("Database unavailable; refusing reservation from %s.", self.author)
            await interaction.followup.send(
                "⚠️ La réservation est temporairement indisponible. Merci de réessayer dans quelques minutes.",
                ephemeral=True,
            )
            return
        if overlaps:
            await _send_overlap_warning(
                interaction, overlaps, OverlapView(self._reopen, self._force, "Créer quand même")
            )
            return

        date_str = self.parsed_date.isoformat()
        thread_name = format_thread_name(
            self.parsed_date, self.start_time, self.end_time, self.author, self.event_type
        )

        await interaction.followup.send(
            f"Reservation confirmed for {self.name.value} on {date_str}!",
            ephemeral=True,
        )

        forum = _resolve_forum()
        if forum is None:
            return

        content = format_thread_content(
            self.event_type, self.name.value or "", date_str, self.comment.value or ""
        )

        thread = await forum.create_thread(
            name=thread_name,
            content=content,
        )
        logging.info("%s %s", thread, thread.id)

        try:
            await thread.add_user(discord.Object(id=self.author_id))
        except discord.HTTPException:
            logging.exception("Failed to add author %s to thread %s.", self.author_id, thread.id)

        # Retrieve the link to the thread
        thread_link = thread.jump_url
        logging.info("Thread link: %s", thread_link)

        # Optionally, send the link back to the user
        await interaction.followup.send(
            f"Reservation thread created: [Click here to view it]({thread_link})",
            ephemeral=True,
        )

        description = (self.comment.value or "") + "<br>" + f'<a href="{thread_link}">Venez en discuter ici</a>'
        start_date = f"{date_str} {self.start_time.strftime('%H:%M:%S')}"
        end_date = f"{date_str} {self.end_time.strftime('%H:%M:%S')}"
        logging.info(
            "Syncing WordPress calendar event for thread %s: title=%r start=%s end=%s sites=%s",
            thread.id,
            self.name.value,
            start_date,
            end_date,
            wordpress.site_keys,
        )
        result = await wordpress.create_calendar_event(
            title=f"[{self.event_type}] {self.name.value or 'Reservation'}",
            start_date=start_date,
            end_date=end_date,
            description=description,
        )
        logging.info(
            "WordPress sync result for thread %s: created=%s failed=%s",
            thread.id,
            {key: event.id for key, event in result.events.items()},
            list(result.failures),
        )
        await _report_wordpress_failures(thread, interaction, result)
        await _save_or_rollback(thread, interaction, self, result)


async def _send_validation_errors(
    interaction: discord.Interaction, errors: list[str], modal: ReservationModal
) -> None:
    logging.error("Errors: %s", ",".join(errors))
    # Créer un View avec un bouton pour réessayer
    # view.add_item(retry_button)
    params: ReservationParams = {
        "author": modal.author,
        "author_id": modal.author_id,
        "event_type": modal.event_type,
        "name": modal.name.value,
        "date": modal.date.value,
        "start": modal.start.value,
        "end": modal.end.value,
        "comment": modal.comment.value,
    }

    error_list = "\n".join(f"- {error}" for error in errors)
    await interaction.followup.send(
        f"Données invalides :\n{error_list}\nVeuillez cliquer pour corriger.",
        view=MyView(params, modal=ReservationModal),
        ephemeral=True,
    )


async def _send_overlap_warning(
    interaction: discord.Interaction, overlaps: dict[int, Reservation], view: OverlapView
) -> None:
    logging.info("Request overlaps the event(s) of thread(s) %s; asking for confirmation.", list(overlaps))
    await interaction.followup.send(
        format_overlap_message(overlaps, interaction.guild_id), view=view, ephemeral=True
    )


def _resolve_forum() -> discord.ForumChannel | None:
    forum = get_channel()
    if forum is None:
        logging.error("Channel not found.")
        return None
    if not forum.permissions_for(forum.guild.me).create_public_threads:
        logging.error("Bot lacks the 'Create Public Threads' permission in this forum channel.")
        return None
    return forum


async def _report_wordpress_failures(
    thread: discord.Thread, interaction: discord.Interaction, result: CreateResult
) -> None:
    for site_key, error in result.failures.items():
        logging.error(
            "Failed to create WordPress calendar event on %s for thread %s.",
            site_key,
            thread.id,
            exc_info=error,
        )
    if not result.failures:
        return
    failed_sites = ", ".join(sorted(result.failures))
    if result.events:
        await thread.send(
            f"⚠️ La synchronisation avec le calendrier WordPress a échoué pour : {failed_sites}. "
            "Un administrateur devra créer l'évènement manuellement sur ce(s) site(s)."
        )
        await interaction.followup.send(
            f"⚠️ Le thread a été créé mais l'évènement n'a pas pu être ajouté au calendrier "
            f"WordPress pour : {failed_sites}. Un administrateur a été notifié dans le thread.",
            ephemeral=True,
        )
    else:
        await thread.send(
            "⚠️ La réservation a bien été enregistrée ici, mais la synchronisation avec le calendrier "
            "WordPress a échoué. Un administrateur devra créer l'évènement manuellement."
        )
        await interaction.followup.send(
            "⚠️ Le thread a été créé mais l'évènement n'a pas pu être ajouté au calendrier WordPress. "
            "Un administrateur a été notifié dans le thread.",
            ephemeral=True,
        )


async def _save_or_rollback(
    thread: discord.Thread, interaction: discord.Interaction, modal: ReservationModal, result: CreateResult
) -> None:
    try:
        await reservations.save(
            thread.id,
            Reservation(
                author_id=modal.author_id,
                author_name=modal.author,
                event_title=modal.name.value or "Reservation",
                event_type=modal.event_type,
                event_date=modal.parsed_date,
                start_time=modal.start_time,
                end_time=modal.end_time,
                comment=modal.comment.value or "",
            ),
        )
        for site_key, event in result.events.items():
            await reservations.save_event(thread_id=thread.id, site_key=site_key, event_id=event.id)
    except Exception:  # pylint: disable=broad-exception-caught
        logging.exception(
            "Failed to persist reservation for thread %s; rolling back WordPress event(s) %s.",
            thread.id,
            {site_key: event.id for site_key, event in result.events.items()},
        )
        if result.events:
            rollback = await wordpress.delete_calendar_event(
                {site_key: event.id for site_key, event in result.events.items()}
            )
            for site_key, error in rollback.failures.items():
                logging.error(
                    "Failed to roll back WordPress event on %s after DB failure.", site_key, exc_info=error
                )
        await thread.send(
            "⚠️ Une erreur est survenue lors de l'enregistrement de la réservation. "
            "Merci de contacter un administrateur."
        )
        await interaction.followup.send(
            "⚠️ La réservation n'a pas pu être enregistrée correctement. Un administrateur a été notifié.",
            ephemeral=True,
        )


@bot.slash_command(
    name="ouverture",
    description="Ajoute une ouverture de l'EDIL",
    guild_ids=GUILD_IDS,  # Specify the guild  (aka Server ID) ID for testing
)
async def reserve(
    ctx: discord.ApplicationContext,
) -> None:
    if await reject_if_not_allowed(ctx):
        return
    view = EventTypeView(author=ctx.author.name, author_id=ctx.author.id, modal_cls=ReservationModal)
    await ctx.response.send_message(
        "Quel type d'évènement souhaitez-vous annoncer ?", view=view, ephemeral=True
    )


@bot.slash_command(
    name="annulation",
    description="Annulation de l'ouverture",
    guild_ids=GUILD_IDS,
)
async def cancel(ctx: discord.ApplicationContext) -> None:
    if await reject_if_not_allowed(ctx):
        return
    thread = ctx.channel
    if not isinstance(thread, discord.Thread):
        await ctx.response.send_message(
            "Cette commande doit être utilisée dans un thread de réservation !", ephemeral=True
        )
        return
    if ctx.bot.user is None:
        await ctx.response.send_message(
            "Bot user not found !",
            ephemeral=True,
        )
        return
    if thread.owner_id != ctx.bot.user.id:
        await ctx.response.send_message(
            "Vous n'êtes pas le propriétaire du thread !",
            ephemeral=True,
        )
        return
    reservation = await reservations.get(thread.id)
    if reservation is None:
        await ctx.response.send_message(
            "Aucune réservation trouvée pour ce thread !",
            ephemeral=True,
        )
        return
    await ctx.response.send_message("Réservation annulée, ce thread est maintenant fermé.")
    await thread.edit(archived=True, locked=True, reason="Réservation annulée.")

    events = await reservations.get_events(thread.id)
    if events:
        result = await wordpress.delete_calendar_event(events)
        for site_key, error in result.failures.items():
            logging.error(
                "Failed to delete WordPress event on %s for thread %s.", site_key, thread.id, exc_info=error
            )
        if result.failures:
            failed_sites = ", ".join(sorted(result.failures))
            await thread.send(
                f"⚠️ La suppression de l'évènement WordPress a échoué pour : {failed_sites}. "
                "Merci de le supprimer manuellement."
            )
    else:
        logging.info(
            "No WordPress event associated with thread %s; sync had failed at creation time.", thread.id
        )

    await reservations.delete(thread.id)


async def tag_autocomplete(ctx: discord.AutocompleteContext) -> list[str]:
    thread = ctx.interaction.channel
    if not isinstance(thread, discord.Thread) or not isinstance(thread.parent, discord.ForumChannel):
        return []
    return [tag.name for tag in thread.parent.available_tags if ctx.value.lower() in tag.name.lower()]


class EditModal(EventDetailsModal):  # pylint: disable=abstract-method
    """Lets the author/an admin update the name/date/start/end/comment of an existing
    reservation. The event type is kept as-is: changing it would mean re-picking a
    thread tag/category, which isn't part of what this command edits."""

    def __init__(
        self, thread_id: int, author: str, author_id: int, event_type: str, **kwargs: str | None
    ) -> None:
        super().__init__(title="Modifier la réservation", **kwargs)
        self.thread_id = thread_id
        self.author = author
        self.author_id = author_id
        self.event_type = event_type

    async def callback(self, interaction: discord.Interaction) -> None:
        # Same rationale as ReservationModal.callback: get_errors() can outlast Discord's
        # 3s response window.
        await interaction.response.defer(ephemeral=True)
        errors = self.get_errors(allow_past_date=True)
        if errors:
            error_list = "\n".join(f"- {error}" for error in errors)
            await interaction.followup.send(
                f"Données invalides :\n{error_list}\nRelancez /edit pour corriger.",
                ephemeral=True,
            )
            return

        try:
            overlaps = await self._find_new_overlaps()
        except Exception:  # pylint: disable=broad-exception-caught
            logging.exception("Database unavailable; refusing edit of thread %s.", self.thread_id)
            await interaction.followup.send(
                "⚠️ La modification est temporairement indisponible. Merci de réessayer dans quelques minutes.",
                ephemeral=True,
            )
            return
        if overlaps:
            await _send_overlap_warning(
                interaction, overlaps, OverlapView(self._reopen, self._apply, "Enregistrer quand même")
            )
            return
        await self._apply(interaction)

    def _reopen(self) -> "EditModal":
        return EditModal(self.thread_id, self.author, self.author_id, self.event_type, **self.field_values())

    async def _find_new_overlaps(self) -> dict[int, Reservation]:
        """Overlaps of the edited slot, or nothing when the date and times are unchanged: fixing the
        title of an event must not warn again about an overlap that was already accepted."""
        assert self.parsed_date is not None
        assert self.start_time is not None
        assert self.end_time is not None
        current = await reservations.get(self.thread_id)
        new_slot = (self.parsed_date, self.start_time, self.end_time)
        if current and (current.event_date, current.start_time, current.end_time) == new_slot:
            return {}
        return await find_overlaps(reservations, *new_slot, exclude_thread_id=self.thread_id)

    async def _apply(self, interaction: discord.Interaction) -> None:
        """Save the validated edit and update the thread and the WordPress events."""
        assert self.parsed_date is not None
        assert self.start_time is not None
        assert self.end_time is not None

        thread = interaction.client.get_channel(self.thread_id)
        if not isinstance(thread, discord.Thread):
            await interaction.followup.send("Thread introuvable.", ephemeral=True)
            return

        # The reservation keeps its original author; the edit itself is credited to whoever
        # submitted this modal, who may be another permanent or an admin.
        editor = interaction.user.name if interaction.user is not None else self.author
        date_str = self.parsed_date.isoformat()
        new_name = format_thread_name(
            self.parsed_date, self.start_time, self.end_time, self.author, self.event_type
        )
        try:
            # Threads auto-archive after the forum's inactivity delay, and Discord rejects renaming
            # an archived thread unless the same request also unarchives it.
            await thread.edit(name=new_name, archived=False, reason=f"Réservation modifiée par {editor}.")
        except discord.HTTPException:
            logging.exception("Failed to rename thread %s after edit.", thread.id)

        await self._update_starter_message(thread, date_str)

        failures = await self._sync_wordpress_event(thread, date_str)

        await reservations.save(
            self.thread_id,
            Reservation(
                author_id=self.author_id,
                author_name=self.author,
                event_title=self.name.value or "Reservation",
                event_type=self.event_type,
                event_date=self.parsed_date,
                start_time=self.start_time,
                end_time=self.end_time,
                comment=self.comment.value or "",
            ),
        )

        await interaction.followup.send("Réservation mise à jour.", ephemeral=True)
        await thread.send(f"✏️ Réservation modifiée par {editor}.")
        if failures:
            failed_sites = ", ".join(sorted(failures))
            await thread.send(
                f"⚠️ La mise à jour du calendrier WordPress a échoué pour : {failed_sites}. "
                "Un administrateur devra la faire manuellement."
            )

    async def _update_starter_message(self, thread: discord.Thread, date_str: str) -> None:
        """Rewrite the forum post's first message with the edited details. In a forum
        thread the starter message shares the thread's id."""
        content = format_thread_content(
            self.event_type, self.name.value or "", date_str, self.comment.value or ""
        )
        try:
            message = await thread.fetch_message(thread.id)
            await message.edit(content=content)
        except discord.HTTPException:
            logging.exception("Failed to update starter message of thread %s after edit.", thread.id)

    async def _sync_wordpress_event(self, thread: discord.Thread, date_str: str) -> dict[str, Exception]:
        """Push the edited name/date/time/comment to every WordPress site the reservation
        has an event on, and return the per-site failures (if any)."""
        assert self.start_time is not None
        assert self.end_time is not None

        events = await reservations.get_events(self.thread_id)
        if not events:
            return {}

        description = (
            (self.comment.value or "") + "<br>" + f'<a href="{thread.jump_url}">Venez en discuter ici</a>'
        )
        start_date = f"{date_str} {self.start_time.strftime('%H:%M:%S')}"
        end_date = f"{date_str} {self.end_time.strftime('%H:%M:%S')}"
        logging.info(
            "Updating WordPress calendar event for thread %s: title=%r start=%s end=%s sites=%s",
            thread.id,
            self.name.value,
            start_date,
            end_date,
            list(events),
        )
        result = await wordpress.update_calendar_event(
            events=events,
            title=f"[{self.event_type}] {self.name.value or 'Reservation'}",
            start_date=start_date,
            end_date=end_date,
            description=description,
        )
        for site_key, error in result.failures.items():
            logging.error(
                "Failed to update WordPress event on %s for thread %s.", site_key, thread.id, exc_info=error
            )
        return result.failures


@bot.slash_command(
    name="edit",
    description="Modifie les détails d'une réservation existante",
    guild_ids=GUILD_IDS,
)
async def edit(ctx: discord.ApplicationContext) -> None:
    if await reject_if_not_allowed(ctx):
        return
    thread = ctx.channel
    if not isinstance(thread, discord.Thread):
        await ctx.response.send_message(
            "Cette commande doit être utilisée dans un thread de réservation !", ephemeral=True
        )
        return
    reservation = await reservations.get(thread.id)
    if reservation is None:
        await ctx.response.send_message("Aucune réservation trouvée pour ce thread !", ephemeral=True)
        return
    modal = EditModal(
        thread_id=thread.id,
        author=reservation.author_name,
        author_id=reservation.author_id,
        event_type=reservation.event_type,
        name=reservation.event_title,
        date=reservation.event_date.isoformat() if reservation.event_date else None,
        start=format_time(reservation.start_time) if reservation.start_time else None,
        end=format_time(reservation.end_time) if reservation.end_time else None,
        comment=reservation.comment or None,
    )
    await ctx.response.send_modal(modal)


@bot.slash_command(
    name="tag",
    description="Ajoute un tag à la réservation",
    guild_ids=GUILD_IDS,
)
@discord.option("nom", str, description="Tag à ajouter", autocomplete=tag_autocomplete)  # type: ignore[untyped-decorator]  # py-cord
async def tag(ctx: discord.ApplicationContext, nom: str) -> None:
    if await reject_if_not_allowed(ctx):
        return
    thread = ctx.channel
    if not isinstance(thread, discord.Thread) or not isinstance(thread.parent, discord.ForumChannel):
        await ctx.response.send_message(
            "Cette commande doit être utilisée dans un thread de réservation !", ephemeral=True
        )
        return
    reservation = await reservations.get(thread.id)
    if reservation is None:
        await ctx.response.send_message("Aucune réservation trouvée pour ce thread !", ephemeral=True)
        return
    forum_tag = discord.utils.get(thread.parent.available_tags, name=nom)
    if forum_tag is None:
        await ctx.response.send_message(f"Tag inconnu : {nom}", ephemeral=True)
        return
    applied_tags = thread.applied_tags
    if forum_tag in applied_tags:
        await ctx.response.send_message(f"Le tag « {nom} » est déjà ajouté.", ephemeral=True)
        return
    if len(applied_tags) >= MAX_APPLIED_TAGS:
        await ctx.response.send_message(
            f"Un thread ne peut pas avoir plus de {MAX_APPLIED_TAGS} tags.", ephemeral=True
        )
        return
    await thread.edit(applied_tags=[*applied_tags, forum_tag], reason=f"Tag ajouté par {ctx.author.name}.")
    await ctx.response.send_message(f"Tag « {nom} » ajouté.", ephemeral=True)


def main() -> None:
    if TOKEN is None:
        logging.error("No token provided. Please set the DISCORD_TOKEN environment variable.")
        return
    if ROLE_ALLOWED_ID is None:
        logging.error(
            "ROLE_ALLOWED_ID is missing or invalid. Please set it to the Discord role ID of permanents."
        )
        sys.exit(1)

    logging.info("Running bot...")
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
