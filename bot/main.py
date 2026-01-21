import datetime
import logging
import os

import discord
from dotenv import load_dotenv

import aiohttp

from .forms import MyView, TimeSelectView
from .repository import Reservation, ReservationRepository
from .wordpress import BotException, EventData, Wordpress

logging.basicConfig(level=logging.INFO)
load_dotenv(verbose=True)


TOKEN = os.getenv("DISCORD_TOKEN")
EVENTS_CHANNEL_ID = int(os.getenv("EVENTS_CHANNEL_ID", "-1"))
GUILD_IDS = os.getenv("GUILD_IDS", "").split(",")
DB_PATH = os.getenv("DB_PATH", "reservations.db")

# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events

bot: discord.Bot = discord.Bot(intents=intents)
wordpress: Wordpress = Wordpress(
    url=os.getenv("WP_URL", ""),
    username=os.getenv("WP_USERNAME", ""),
    app_password=os.getenv("WP_APP_PASSWORD", ""),
)
repository: ReservationRepository = ReservationRepository(db_path=DB_PATH)


@bot.event
async def on_ready() -> None:
    if bot.user is None:
        return
    logging.info("Logged in as %s - %s", bot.user.name, bot.user.id)
    # Initialize the database on bot startup
    await repository.initialize()
    logging.info("Database initialized")


@bot.slash_command(description="Dis bonjour au bot", guild_ids=GUILD_IDS)
async def hello(ctx: discord.ApplicationContext) -> None:
    await ctx.response.send_message(
        f"Hello {ctx.author.name}! in {ctx.guild.name} {ctx.channel.type}!",
        ephemeral=True,
    )
    logging.debug("Channel ID: %s, Type: %s", ctx.channel.id, ctx.channel.type)


def get_channel() -> discord.ForumChannel | None:
    print("Checking...")
    channel = bot.get_channel(EVENTS_CHANNEL_ID)
    if channel is None:
        print(
            f"Channel with ID {EVENTS_CHANNEL_ID} not found. Please verify the ID and ensure the bot has access."
        )
        return None
    if isinstance(channel, discord.abc.PrivateChannel) or channel.type != discord.ChannelType.forum:
        print(
            f"Channel with ID {EVENTS_CHANNEL_ID} is not a forum channel. Please ensure the channel is configured as a forum."
        )
        return None
    forum: discord.ForumChannel = channel  # type: ignore
    return forum


class ReservationModal(discord.ui.Modal):
    def __init__(self, author: str, **kwargs: str | None) -> None:
        super().__init__(title="Reservation à l'EDIL")
        self.author = author
        self.name = discord.ui.InputText(
            label="Titre de l'évènement", placeholder="Titre", value=kwargs.get("name")
        )
        self.date = discord.ui.InputText(
            label="Date",
            placeholder="YYYY-MM-DD",
            value=kwargs.get("date"),
            style=discord.InputTextStyle.short,
        )
        # Start and end times are now handled by Select dropdowns in forms.py
        # Keep these for backward compatibility but they won't be added to modal
        self.start_value = kwargs.get("start", "")
        self.end_value = kwargs.get("end", "")
        self.comment = discord.ui.InputText(
            label="Commentaire",
            value=kwargs.get("comment"),
            style=discord.InputTextStyle.multiline,
        )
        self.add_item(self.name)
        self.add_item(self.date)
        # Start and end are handled by Select dropdowns, not in modal
        self.add_item(self.comment)

    def get_errors(self) -> list[str]:
        errors: list[str] = []
        try:
            if not self.name.value or len(self.name.value) < 3:
                errors.append("Name must be at least 3 characters long.")
            try:
                date = datetime.datetime.strptime(self.date.value or "", "%Y-%m-%d")
                if date < datetime.datetime.now():
                    errors.append("Date must be in the future.")
            except ValueError:
                errors.append("Date must be in the format YYYY-MM-DD.")
            # Start and end times are validated separately in the View
            if not self.start_value or not self.end_value:
                errors.append("Start and end times must be provided.")
            else:
                try:
                    start_time = datetime.datetime.strptime(self.start_value or "", "%H:%M")
                    end_time = datetime.datetime.strptime(self.end_value or "", "%H:%M")
                    if start_time >= end_time:
                        errors.append("Start time must be before end time.")
                except ValueError:
                    errors.append("Start and end times must be in the format HH:MM.")
        except (ValueError, TypeError) as e:
            logging.exception("An error occurred while processing the reservation: %s", e)
            errors.append("An error occurred, please contact an admin")
        return errors

    async def callback(self, interaction: discord.Interaction) -> None:
        errors = self.get_errors()
        if errors:
            logging.error("Errors: %s", ",".join(errors))
            # Créer un View avec un bouton pour réessayer
            # view.add_item(retry_button)
            params = {
                "author": self.author,
                "name": self.name.value,
                "date": self.date.value,
                "start": self.start_value,
                "end": self.end_value,
                "comment": self.comment.value,
            }

            await interaction.response.send_message(
                "Données invalides. Veuillez cliquer pour corriger.",
                view=MyView(params, modal=ReservationModal),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"Reservation confirmed for {self.name.value} on {self.date.value}!",
            ephemeral=True,
        )

        forum = get_channel()
        if forum is None:
            logging.error("Channel not found.")
            return
        if not forum.permissions_for(forum.guild.me).create_public_threads:
            logging.error("Bot lacks the 'Create Public Threads' permission in this forum channel.")
            await interaction.followup.send(
                "Erreur: Le bot n'a pas les permissions nécessaires pour créer des threads.",
                ephemeral=True,
            )
            return

        thread = await forum.create_thread(
            name=f"Reservation Thread for {self.name.value} by {self.author}",
            content=f"Reservation details:\nName: {self.name.value}\nDate: {self.date.value}",
            auto_archive_duration=60,
        )
        logging.info("Thread created: %s (ID: %d)", thread, thread.id)

        # Retrieve the link to the thread
        thread_link = thread.jump_url
        logging.debug("Thread link: %s", thread_link)

        # Optionally, send the link back to the user
        await interaction.followup.send(
            f"Reservation thread created: [Click here to view it]({thread_link})",
            ephemeral=True,
        )

        description = (self.comment.value or "") + "<br>" + f'<a href="{thread_link}">Venez en discuter ici</a>'
        event_data = EventData(
            title=self.name.value or "Reservation",
            start_date=f"{self.date.value}T{self.start_value}",
            end_date=f"{self.date.value}T{self.end_value}",
            description=description,
            location=152,
        )
        event = await wordpress.create_calendar_event(event_data)
        # Store the reservation in the database
        if interaction.user is None:
            logging.error("Interaction user is None")
            await interaction.followup.send(
                "Erreur: Impossible de récupérer l'utilisateur.",
                ephemeral=True,
            )
            return
        reservation = Reservation(
            thread_id=thread.id,
            event_id=event.id,
            author_id=interaction.user.id,
            author_name=self.author,
            title=self.name.value or "Reservation",
        )
        await repository.create(reservation)


@bot.slash_command(
    name="reservation",
    description="Reserve un créneau à l'EDIL",
    guild_ids=GUILD_IDS,  # Specify the guild  (aka Server ID) ID for testing
)
async def reserve(
    ctx: discord.ApplicationContext,
) -> None:
    """Start reservation process with time selection dropdowns."""
    if ctx.author is None:
        await ctx.response.send_message(
            "Erreur: Impossible de récupérer l'utilisateur.",
            ephemeral=True,
        )
        return

    # Create a view with time selection dropdowns and continue button
    class ReservationTimeView(TimeSelectView):
        """Extended TimeSelectView with continue button."""

        @discord.ui.button(
            label="Continuer avec les autres informations",
            style=discord.ButtonStyle.primary,
            row=2,
        )
        async def continue_button(
            self, _button: discord.ui.Button, interaction: discord.Interaction
        ) -> None:
            """Continue to modal with other fields."""
            if not self.start_selected or not self.end_selected:
                await interaction.response.send_message(
                    "Veuillez sélectionner les heures de début et de fin.",
                    ephemeral=True,
                )
                return

            # Validate times
            try:
                start_time = datetime.datetime.strptime(self.start_selected, "%H:%M")
                end_time = datetime.datetime.strptime(self.end_selected, "%H:%M")
                if start_time >= end_time:
                    await interaction.response.send_message(
                        "L'heure de début doit être avant l'heure de fin.",
                        ephemeral=True,
                    )
                    return
            except ValueError:
                await interaction.response.send_message(
                    "Format d'heure invalide.",
                    ephemeral=True,
                )
                return

            # Show modal with pre-filled times
            modal = ReservationModal(
                author=self.author,
                start=self.start_selected,
                end=self.end_selected,
            )
            await interaction.response.send_modal(modal)

    author_name = ctx.author.name if ctx.author else "Unknown"
    time_view = ReservationTimeView(author=author_name)

    await ctx.response.send_message(
        "Sélectionnez les heures de début et de fin, puis cliquez sur 'Continuer':",
        view=time_view,
        ephemeral=True,
    )


@bot.slash_command(
    name="annulation",
    description="Annulation de la réservation",
    guild_ids=GUILD_IDS,
)
async def cancel(ctx: discord.ApplicationContext) -> None:
    """Cancel a reservation."""
    # Early validation checks
    if ctx.channel is None:
        await ctx.response.send_message("Pas de channel !", ephemeral=True)
        return

    if ctx.channel.type != discord.ChannelType.public_thread:
        await ctx.response.send_message("Pas le bon type de channel !", ephemeral=True)
        logging.debug("Channel is not a public thread.")
        return

    logging.debug("Channel ID: %s, Type: %s", ctx.channel.id, ctx.channel.type)
    thread = ctx.bot.get_channel(ctx.channel.id)

    if thread is None or not isinstance(thread, discord.Thread):
        error_msg = "Element non trouvé !" if thread is None else "Ce n'est pas un thread !"
        await ctx.response.send_message(error_msg, ephemeral=True)
        return

    # Check if reservation exists in database
    reservation = await repository.get_by_thread_id(thread.id)
    if reservation is None:
        await ctx.response.send_message("Pas d'évènement WordPress associé !", ephemeral=True)
        return

    # Check if user is the author of the reservation or has admin permissions
    if ctx.author is None:
        await ctx.response.send_message(
            "Erreur: Impossible de récupérer l'utilisateur.",
            ephemeral=True,
        )
        return

    # Validate permissions
    is_author = reservation.author_id == ctx.author.id
    is_admin = (
        isinstance(ctx.author, discord.Member)
        and ctx.author.guild_permissions.manage_channels
    )

    if not (is_author or is_admin):
        await ctx.response.send_message(
            "Vous n'êtes pas l'auteur de cette réservation !",
            ephemeral=True,
        )
        return

    # All validations passed, proceed with cancellation
    await ctx.response.send_message(
        "Réservation annulée. Le thread et l'évènement WordPress seront supprimés.",
        ephemeral=True,
    )

    # Delete the WordPress event
    try:
        await wordpress.delete_calendar_event(reservation.event_id)
        logging.info("WordPress event %d deleted successfully", reservation.event_id)
    except (aiohttp.ClientError, BotException) as e:
        logging.error("Failed to delete WordPress event %d: %s", reservation.event_id, e)

    # Remove from database before deleting thread
    await repository.delete_by_thread_id(thread.id)

    # Delete the thread
    await thread.delete()
    logging.info("Thread %d deleted successfully", thread.id)

    # Send confirmation before deleting
    await ctx.response.send_message(
        "Réservation annulée. Le thread et l'évènement WordPress seront supprimés.",
        ephemeral=True,
    )

    # Delete the WordPress event
    try:
        await wordpress.delete_calendar_event(reservation.event_id)
        logging.info("WordPress event %d deleted successfully", reservation.event_id)
    except (aiohttp.ClientError, BotException) as e:
        logging.error("Failed to delete WordPress event %d: %s", reservation.event_id, e)
        # Note: We can't send a followup message after thread deletion, so we log the error

    # Remove from database before deleting thread
    await repository.delete_by_thread_id(thread.id)

    # Delete the thread
    await thread.delete()
    logging.info("Thread %d deleted successfully", thread.id)


def main() -> None:
    if TOKEN is None:
        logging.error("No token provided. Please set the DISCORD_TOKEN environment variable.")
        return

    logging.info("Running bot...")
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
