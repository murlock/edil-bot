import logging
import os

import discord
from dotenv import load_dotenv

import aiosqlite

from .forms import DateSelectView, EndTimeSelectView, MyView, StartTimeSelectView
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
    def __init__(self, author: str, date: str, start_time: str, end_time: str, **kwargs: str | None) -> None:
        # Include date/time in title (truncated if too long)
        title = f"Reservation: {date} {start_time}-{end_time}"
        if len(title) > 45:  # Discord modal title limit
            title = f"Reservation: {date}"
        super().__init__(title=title)
        self.author = author
        self.date = date
        self.start_value = start_time
        self.end_value = end_time

        self.name = discord.ui.InputText(
            label="Event Title",
            placeholder="Enter event title",
            value=kwargs.get("name"),
        )
        self.comment = discord.ui.InputText(
            label="Comment / Summary",
            placeholder="Optional: Add any additional details",
            value=kwargs.get("comment"),
            style=discord.InputTextStyle.multiline,
            required=False,
        )
        self.add_item(self.name)
        self.add_item(self.comment)

    def clear_items(self) -> None:
        """Clear all items from the modal and reset them."""
        super().clear_items()
        # Re-add items after clearing
        self.add_item(self.name)
        self.add_item(self.comment)

    def get_errors(self) -> list[str]:
        errors: list[str] = []
        try:
            if not self.name.value or len(self.name.value) < 3:
                errors.append("Event title must be at least 3 characters long.")
            # Date and times are already validated in previous steps
            if not self.date or not self.start_value or not self.end_value:
                errors.append("Date and times must be provided.")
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
                "date": self.date,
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
            f"Reservation confirmed for {self.name.value} on {self.date}!",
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
                content=f"Reservation details:\nName: {self.name.value}\nDate: {self.date}",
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
                start_date=f"{self.date}T{self.start_value}",
                end_date=f"{self.date}T{self.end_value}",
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
            f"✅ Reservation confirmed for **{self.name.value}** on **{self.date}**!\n\n"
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
    """Start reservation process with multi-step workflow."""
    if ctx.author is None:
        await ctx.response.send_message(
            "Error: Unable to retrieve user.",
            ephemeral=True,
        )
        return

    author_name = ctx.author.name if ctx.author else "Unknown"

    # Step 1: Date selection callback
    async def on_date_selected(interaction: discord.Interaction, date: str) -> None:
        """Handle date selection and proceed to start time selection."""
        # Step 2: Start time selection callback
        async def on_start_time_selected(interaction2: discord.Interaction, start_time: str) -> None:
            """Handle start time selection and proceed to end time selection."""
            # Step 3: End time selection callback
            async def on_end_time_selected(interaction3: discord.Interaction, end_time: str) -> None:
                """Handle end time selection and proceed to final modal."""
                modal = ReservationModal(
                    author=author_name,
                    date=date,
                    start_time=start_time,
                    end_time=end_time,
                )
                # Modals can only be sent via response, not followup
                await interaction3.response.send_modal(modal)

            # Show end time selection view
            end_time_view = EndTimeSelectView(
                author=author_name,
                date=date,
                start_time=start_time,
                on_time_selected=on_end_time_selected,
            )
            await interaction2.response.send_message(
                f"📅 Date: **{date}**\n🕐 Start Time: **{start_time}**\n\n"
                "Select the **end time** (hour and minute), then click 'Continue':",
                view=end_time_view,
                ephemeral=True,
            )

        # Show start time selection view
        start_time_view = StartTimeSelectView(
            author=author_name,
            date=date,
            on_time_selected=on_start_time_selected,
        )
        await interaction.response.send_message(
            f"📅 Date: **{date}**\n\n"
            "Select the **start time** (hour and minute), then click 'Continue':",
            view=start_time_view,
            ephemeral=True,
        )

    # Step 1: Show date selection view
    date_view = DateSelectView(
        author=author_name,
        on_date_selected=on_date_selected,
    )
    await ctx.response.send_message(
        "Select a **date** (from today to 24 days ahead), then click 'Continue':",
        view=date_view,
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
