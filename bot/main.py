import datetime
import logging
import os

import discord
from dotenv import load_dotenv

import aiosqlite

from .forms import MyView, TimeSelectView
from .repository import Reservation, ReservationRepository
from .wordpress import (
    EventData,
    WordPressAPIError,
    WordPressConnectionError,
    Wordpress,
)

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


@bot.slash_command(description="Say hello to the bot", guild_ids=GUILD_IDS)
async def hello(ctx: discord.ApplicationContext) -> None:
    guild_name = ctx.guild.name if ctx.guild else "Unknown"
    channel_type = ctx.channel.type if ctx.channel else "Unknown"
    channel_id = ctx.channel.id if ctx.channel else 0
    await ctx.response.send_message(
        f"Hello {ctx.author.name}! in {guild_name} {channel_type}!",
        ephemeral=True,
    )
    logging.debug("Channel ID: %s, Type: %s", channel_id, channel_type)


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
        super().__init__(title="EDIL Reservation")
        self.author = author
        self.name = discord.ui.InputText(label="Event Title", placeholder="Title", value=kwargs.get("name"))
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
            label="Comment",
            value=kwargs.get("comment"),
            style=discord.InputTextStyle.multiline,
        )
        self.add_item(self.name)
        self.add_item(self.date)
        # Start and end are handled by Select dropdowns, not in modal
        self.add_item(self.comment)

    def clear_items(self) -> None:
        """Clear all items from the modal and reset them."""
        super().clear_items()
        # Re-add items after clearing
        self.add_item(self.name)
        self.add_item(self.date)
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

    async def callback(self, interaction: discord.Interaction) -> None:  # pylint: disable=too-many-return-statements,too-many-statements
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
                "Invalid data. Please click to correct.",
                view=MyView(params, modal=ReservationModal),
                ephemeral=True,
            )
            return

        await interaction.response.send_message(
            f"Reservation confirmed for {self.name.value} on {self.date.value}!",
            ephemeral=True,
        )

        # Validate user
        if interaction.user is None:
            logging.error("Interaction user is None")
            await interaction.followup.send(
                "Error: Unable to retrieve user.",
                ephemeral=True,
            )
            return

        # Validate channel
        forum = get_channel()
        if forum is None:
            logging.error("Channel not found. EVENTS_CHANNEL_ID=%s", EVENTS_CHANNEL_ID)
            await interaction.followup.send(
                "Error: The reservation channel is not configured. Please contact an administrator.",
                ephemeral=True,
            )
            return

        if not forum.permissions_for(forum.guild.me).create_public_threads:
            logging.error(
                "Bot lacks the 'Create Public Threads' permission in forum channel %s",
                forum.id,
            )
            await interaction.followup.send(
                "Error: The bot does not have the necessary permissions to create threads.",
                ephemeral=True,
            )
            return

        # Create Discord thread
        thread = None
        try:
            thread = await forum.create_thread(
                name=f"Reservation Thread for {self.name.value} by {self.author}",
                content=f"Reservation details:\nName: {self.name.value}\nDate: {self.date.value}",
                auto_archive_duration=60,
            )
            logging.info("Thread created: %s (ID: %d)", thread, thread.id)
        except discord.DiscordException:
            logging.exception("Failed to create Discord thread")
            await interaction.followup.send(
                "Error: Unable to create Discord thread. Please contact an administrator.",
                ephemeral=True,
            )
            return

        thread_link = thread.jump_url
        logging.debug("Thread link: %s", thread_link)

        # Create WordPress event
        event = None
        try:
            description = (self.comment.value or "") + "<br>" + f'<a href="{thread_link}">Come discuss here</a>'
            event_data = EventData(
                title=self.name.value or "Reservation",
                start_date=f"{self.date.value}T{self.start_value}",
                end_date=f"{self.date.value}T{self.end_value}",
                description=description,
                location=152,
            )
            event = await wordpress.create_calendar_event(event_data)
            logging.info("WordPress event created: %d", event.id)
        except WordPressConnectionError as e:
            logging.error("WordPress connection error: %s", e)
            # Cleanup: delete the thread since WordPress failed
            try:
                await thread.delete()
                logging.info("Deleted thread %d due to WordPress connection error", thread.id)
            except discord.DiscordException as cleanup_error:
                logging.error("Failed to cleanup thread after WordPress error: %s", cleanup_error)

            await interaction.followup.send(
                f"❌ {e.user_message}\n\n"
                "The Discord thread was created but the WordPress event could not be created. "
                "You can try again later or contact an administrator.",
                ephemeral=True,
            )
            return
        except WordPressAPIError as e:
            logging.error("WordPress API error: %s (status: %s)", e, e.status_code)
            # Cleanup: delete the thread since WordPress failed
            try:
                await thread.delete()
                logging.info("Deleted thread %d due to WordPress API error", thread.id)
            except discord.DiscordException as cleanup_error:
                logging.error("Failed to cleanup thread after WordPress error: %s", cleanup_error)

            await interaction.followup.send(
                f"❌ {e.user_message}\n\n"
                "The Discord thread was created but the WordPress event could not be created. "
                "Please contact an administrator if the problem persists.",
                ephemeral=True,
            )
            return
        except Exception:  # pylint: disable=broad-exception-caught
            # Catch any unexpected errors to ensure cleanup and user notification
            logging.exception("Unexpected error creating WordPress event")
            # Cleanup: delete the thread since WordPress failed
            try:
                await thread.delete()
                logging.info("Deleted thread %d due to unexpected error", thread.id)
            except discord.DiscordException as cleanup_error:
                logging.error("Failed to cleanup thread after error: %s", cleanup_error)

            await interaction.followup.send(
                "❌ An unexpected error occurred while creating the WordPress event. "
                "Please contact an administrator.",
                ephemeral=True,
            )
            return

        # Store reservation in database
        try:
            reservation = Reservation(
                thread_id=thread.id,
                event_id=event.id,
                author_id=interaction.user.id,
                author_name=self.author,
                title=self.name.value or "Reservation",
            )
            await repository.create(reservation)
            logging.info("Reservation stored in database: thread_id=%d, event_id=%d", thread.id, event.id)
        except (aiosqlite.IntegrityError, aiosqlite.Error) as e:
            logging.exception("Failed to store reservation in database: %s", e)
            # Don't delete thread or WordPress event - they were created successfully
            # Just log the error and inform the user
            await interaction.followup.send(
                "⚠️ The reservation was created but could not be saved to the database. "
                "The WordPress event and Discord thread were created. Please contact an administrator.",
                ephemeral=True,
            )
            return

        # Success - send confirmation
        await interaction.followup.send(
            f"✅ Reservation confirmed for **{self.name.value}** on **{self.date.value}**!\n\n"
            f"Thread created: [Click here to view it]({thread_link})",
            ephemeral=True,
        )


@bot.slash_command(
    name="reservation",
    description="Reserve a slot at EDIL",
    guild_ids=GUILD_IDS,  # Specify the guild  (aka Server ID) ID for testing
)
async def reserve(
    ctx: discord.ApplicationContext,
) -> None:
    """Start reservation process with time selection dropdowns."""
    if ctx.author is None:
        await ctx.response.send_message(
            "Error: Unable to retrieve user.",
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
        async def continue_button(self, _button: discord.ui.Button, interaction: discord.Interaction) -> None:
            """Continue to modal with other fields."""
            start_time = self.get_start_time()
            end_time = self.get_end_time()

            if not start_time or not end_time:
                await interaction.response.send_message(
                    "Please select the start and end times (hour and minute for each).",
                    ephemeral=True,
                )
                return

            # Validate times
            try:
                start_datetime = datetime.datetime.strptime(start_time, "%H:%M")
                end_datetime = datetime.datetime.strptime(end_time, "%H:%M")
                if start_datetime >= end_datetime:
                    await interaction.response.send_message(
                        "Start time must be before end time.",
                        ephemeral=True,
                    )
                    return
            except ValueError:
                await interaction.response.send_message(
                    "Invalid time format.",
                    ephemeral=True,
                )
                return

            # Show modal with pre-filled times
            modal = ReservationModal(
                author=self.author,
                start=start_time,
                end=end_time,
            )
            await interaction.response.send_modal(modal)

    author_name = ctx.author.name if ctx.author else "Unknown"
    time_view = ReservationTimeView(author=author_name)

    await ctx.response.send_message(
        "Select the start time (hour and minute) and end time (hour and minute), then click 'Continue':",
        view=time_view,
        ephemeral=True,
    )


@bot.slash_command(
    name="annulation",
    description="Cancel the reservation",
    guild_ids=GUILD_IDS,
)
async def cancel(ctx: discord.ApplicationContext) -> None:
    """Cancel a reservation."""
    # Early validation checks
    if ctx.channel is None:
        await ctx.response.send_message("Pas de channel !", ephemeral=True)
        return

    if ctx.channel.type != discord.ChannelType.public_thread:
        await ctx.response.send_message("Wrong channel type!", ephemeral=True)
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
        await ctx.response.send_message("No WordPress event associated!", ephemeral=True)
        return

    # Check if user is the author of the reservation or has admin permissions
    if ctx.author is None:
        await ctx.response.send_message(
            "Error: Unable to retrieve user.",
            ephemeral=True,
        )
        return

    # Validate permissions
    is_author = reservation.author_id == ctx.author.id
    is_admin = isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.manage_channels

    if not (is_author or is_admin):
        await ctx.response.send_message(
            "You are not the author of this reservation!",
            ephemeral=True,
        )
        return

    # All validations passed, proceed with cancellation
    await ctx.response.send_message(
        "Reservation cancelled. The thread and WordPress event will be deleted.",
        ephemeral=True,
    )

    # Delete the WordPress event
    try:
        await wordpress.delete_calendar_event(reservation.event_id)
        logging.info("WordPress event %d deleted successfully", reservation.event_id)
    except WordPressConnectionError as e:
        logging.error(
            "Connection error deleting WordPress event %d: %s",
            reservation.event_id,
            e,
        )
        # Note: We can't send a followup message after thread deletion, so we log the error
    except WordPressAPIError as e:
        logging.error(
            "API error deleting WordPress event %d: %s (status: %s)",
            reservation.event_id,
            e,
            e.status_code,
        )
        # Note: We can't send a followup message after thread deletion, so we log the error
    except Exception:  # pylint: disable=broad-exception-caught
        # Catch any unexpected errors to ensure proper logging
        logging.exception("Unexpected error deleting WordPress event %d", reservation.event_id)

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
