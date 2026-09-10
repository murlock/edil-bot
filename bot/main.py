import datetime
import logging
import os
import re

import dateparser
import discord
from dotenv import load_dotenv

from .db import ReservationStore
from .forms import MyView
from .wordpress import BotException, Wordpress

logging.basicConfig(level=logging.INFO)
load_dotenv(verbose=True)


TOKEN = os.getenv("DISCORD_TOKEN")
EVENTS_CHANNEL_ID = int(os.getenv("EVENTS_CHANNEL_ID", "-1"))
GUILD_IDS = [int(g) for g in os.getenv("GUILD_IDS", "").split(",") if g] or None

DATE_PARSER_SETTINGS = {"PREFER_DATES_FROM": "future"}
MAX_RESERVATION_ADVANCE_DAYS = 14

# Matches "14", "14h", "14h30", "14:30" — anything else is rejected before it
# ever reaches dateparser, which otherwise silently misreads bare inputs like
# "14" as a day-of-month or "14h" as the current time instead of an hour.
TIME_INPUT_RE = re.compile(r"^\s*([01]?\d|2[0-3])\s*(?:[:hH]\s*([0-5]\d)?)?\s*$")

FRENCH_WEEKDAYS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"]
FRENCH_MONTHS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]


def parse_time_input(value: str) -> datetime.time | None:
    match = TIME_INPUT_RE.match(value)
    if not match:
        return None
    hour, minute = match.group(1), match.group(2) or "00"
    parsed = dateparser.parse(f"{hour}:{minute}", languages=["fr"])
    return parsed.time() if parsed else None


def format_time(time: datetime.time) -> str:
    if time.minute == 0:
        return f"{time.hour}h"
    return f"{time.hour}h{time.minute:02d}"


def format_thread_name(date: datetime.date, start: datetime.time, end: datetime.time, author: str) -> str:
    weekday = FRENCH_WEEKDAYS[date.weekday()]
    month = FRENCH_MONTHS[date.month - 1]
    return f"[{weekday} {date.day} {month}] {format_time(start)} - {format_time(end)} par {author}"

# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events
# intents.guilds = True    # Enable guild-related events
# intents.message_content = True  # Required for processing message content, is it needed

bot: discord.Bot = discord.Bot(intents=intents)
wordpress: Wordpress = Wordpress(
    url=os.getenv("WP_URL", ""),
    username=os.getenv("WP_USERNAME", ""),
    app_password=os.getenv("WP_APP_PASSWORD", ""),
)
reservations: ReservationStore = ReservationStore(
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "3306")),
    user=os.getenv("DB_USER", ""),
    password=os.getenv("DB_PASSWORD", ""),
    database=os.getenv("DB_NAME", "edil_bot"),
)


@bot.event
async def on_ready() -> None:
    if bot.user is None:
        return
    # connect() is idempotent, so a gateway reconnect firing on_ready again is harmless.
    await reservations.connect()
    logging.info("Logged in as %s - %s", bot.user.name, bot.user.id)


@bot.slash_command(description="Dis bonjour au bot", guild_ids=GUILD_IDS)
async def hello(ctx: discord.ApplicationContext) -> None:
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


class ReservationModal(discord.ui.Modal):
    def __init__(self, author: str, author_id: int, **kwargs: str | None) -> None:
        super().__init__(title="Reservation à l'EDIL")
        self.author = author
        self.author_id = author_id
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
            value=kwargs.get("comment"),
            style=discord.InputTextStyle.multiline,
        )
        self.add_item(self.name)
        self.add_item(self.date)
        self.add_item(self.start)
        self.add_item(self.end)
        self.add_item(self.comment)

    def get_errors(self) -> list[str]:
        errors: list[str] = []
        try:
            if not self.name.value or len(self.name.value) < 3:
                errors.append("Le titre doit contenir au moins 3 caractères.")
            parsed = dateparser.parse(
                self.date.value or "", languages=["fr"], settings=DATE_PARSER_SETTINGS
            )
            if parsed is None:
                errors.append("Date invalide. Merci d'indiquer une date valide (ex : 2026-09-15, demain).")
            else:
                reservation_date = parsed.date()
                today = datetime.date.today()
                if reservation_date < today:
                    errors.append("La date doit être dans le futur.")
                elif (reservation_date - today).days > MAX_RESERVATION_ADVANCE_DAYS:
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
        except Exception:
            logging.exception("An error occurred while processing the reservation.")
            errors.append("Une erreur est survenue, merci de contacter un administrateur.")
        return errors

    async def callback(self, interaction: discord.Interaction) -> None:
        # Acknowledge immediately: get_errors() (dateparser, etc.) can take longer than
        # Discord's 3s window for the initial response, which would otherwise raise
        # "Unknown interaction" (404 / error 10062) once we finally try to respond.
        await interaction.response.defer(ephemeral=True)
        errors = self.get_errors()
        if errors:
            logging.error("Errors: %s", ",".join(errors))
            # Créer un View avec un bouton pour réessayer
            # view.add_item(retry_button)
            params = {
                "author": self.author,
                "author_id": self.author_id,
                "name": self.name.value,
                "date": self.date.value,
                "start": self.start.value,
                "end": self.end.value,
                "comment": self.comment.value,
            }

            error_list = "\n".join(f"- {error}" for error in errors)
            await interaction.followup.send(
                f"Données invalides :\n{error_list}\nVeuillez cliquer pour corriger.",
                view=MyView(params, modal=ReservationModal),
                ephemeral=True,
            )
            return

        assert self.parsed_date is not None
        assert self.start_time is not None
        assert self.end_time is not None
        date_str = self.parsed_date.isoformat()
        thread_name = format_thread_name(self.parsed_date, self.start_time, self.end_time, self.author)

        await interaction.followup.send(
            f"Reservation confirmed for {self.name.value} on {date_str}!",
            ephemeral=True,
        )

        forum = get_channel()
        if forum is None:
            logging.error("Channel not found.")
            return
        if not forum.permissions_for(forum.guild.me).create_public_threads:
            logging.error("Bot lacks the 'Create Public Threads' permission in this forum channel.")
            return

        thread = await forum.create_thread(
            name=thread_name,
            content=f"Reservation details:\nName: {self.name.value}\nDate: {date_str}",
            auto_archive_duration=60,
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
        event = None
        try:
            event = await wordpress.create_calendar_event(
                title=self.name.value or "Reservation",
                start_date=f"{date_str}T{self.start.value}",
                end_date=f"{date_str}T{self.end.value}",
                description=description,
                location=152,
            )
        except BotException:
            logging.exception("Failed to create WordPress calendar event for thread %s.", thread.id)
            await thread.send(
                "⚠️ La réservation a bien été enregistrée ici, mais la synchronisation avec le calendrier "
                "WordPress a échoué. Un administrateur devra créer l'évènement manuellement."
            )
            await interaction.followup.send(
                "⚠️ Le thread a été créé mais l'évènement n'a pas pu être ajouté au calendrier WordPress. "
                "Un administrateur a été notifié dans le thread.",
                ephemeral=True,
            )

        try:
            await reservations.save(
                thread_id=thread.id,
                event_id=event.id if event is not None else None,
                author_id=self.author_id,
                author_name=self.author,
                event_title=self.name.value or "Reservation",
            )
        except Exception:
            logging.exception(
                "Failed to persist reservation for thread %s; rolling back WordPress event %s.",
                thread.id,
                event.id if event is not None else None,
            )
            if event is not None:
                try:
                    await wordpress.delete_calendar_event(event.id)
                except BotException:
                    logging.exception("Failed to roll back WordPress event %s after DB failure.", event.id)
            await thread.send(
                "⚠️ Une erreur est survenue lors de l'enregistrement de la réservation. "
                "Merci de contacter un administrateur."
            )
            await interaction.followup.send(
                "⚠️ La réservation n'a pas pu être enregistrée correctement. Un administrateur a été notifié.",
                ephemeral=True,
            )


@bot.slash_command(
    name="reservation",
    description="Reserve un créneau à l'EDIL",
    guild_ids=GUILD_IDS,  # Specify the guild  (aka Server ID) ID for testing
)
async def reserve(
    ctx: discord.ApplicationContext,
) -> None:
    modal: ReservationModal = ReservationModal(author=ctx.author.name, author_id=ctx.author.id)
    await ctx.send_modal(modal)


@bot.slash_command(
    name="annulation",
    description="Annulation de la réservation",
    guild_ids=GUILD_IDS,
)
async def cancel(ctx: discord.ApplicationContext) -> None:
    if ctx.channel is None:
        await ctx.response.send_message(
            "Pas de channel !",
            ephemeral=True,
        )
        return
    if ctx.channel.type != discord.ChannelType.public_thread:
        await ctx.response.send_message(
            "Pas le bon type de channel !",
            ephemeral=True,
        )
        logging.error("Channel is not a forum channel.")
        return
    logging.info("%s %s", ctx.channel.id, ctx.channel.type)
    thread = ctx.bot.get_channel(ctx.channel.id)
    if thread is None:
        await ctx.response.send_message(
            "Element non trouvé !",
            ephemeral=True,
        )
        return
    if not isinstance(thread, discord.Thread):
        await ctx.response.send_message(
            "Ce n'est pas un thread !",
            ephemeral=True,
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
    is_author = ctx.author.id == reservation.author_id
    # TODO: manage_threads currently lets any moderator with thread management cancel
    # someone else's reservation. Consider tightening this to guild_permissions.administrator,
    # or to membership in a specific staff role (e.g. checking a ROLE_ID env var against
    # ctx.author.roles), if that's too broad for this server.
    is_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.manage_threads
    if not is_author and not is_admin:
        await ctx.response.send_message(
            "Vous n'êtes pas l'auteur de cette réservation !",
            ephemeral=True,
        )
        return
    await ctx.response.send_message("Réservation annulée, ce thread est maintenant fermé.")
    await thread.edit(archived=True, locked=True, reason="Réservation annulée.")

    if reservation.event_id is not None:
        try:
            await wordpress.delete_calendar_event(reservation.event_id)
        except BotException:
            logging.exception(
                "Failed to delete WordPress event %s for thread %s.", reservation.event_id, thread.id
            )
            await thread.send(
                "⚠️ La suppression de l'évènement WordPress a échoué. Merci de le supprimer manuellement."
            )
    else:
        logging.info(
            "No WordPress event associated with thread %s; sync had failed at creation time.", thread.id
        )

    await reservations.delete(thread.id)


def main() -> None:
    if TOKEN is None:
        logging.error("No token provided. Please set the DISCORD_TOKEN environment variable.")
        return

    logging.info("Running bot...")
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
