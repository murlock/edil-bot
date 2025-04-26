import datetime
import logging
import os

import discord
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO)


load_dotenv(verbose=True)


TOKEN = os.getenv("DISCORD_TOKEN")
EVENTS_CHANNEL_ID = int(os.getenv("EVENTS_CHANNEL_ID", -1))
GUILDS_ID = os.getenv("GUILDS_ID", "").split(",")

# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events
# intents.guilds = True    # Enable guild-related events
# intents.message_content = True  # Required for processing message content, is it needed

bot: discord.Bot = discord.Bot(intents=intents)


@bot.event
async def on_ready() -> None:
    if bot.user is None:
        return
    print(f"Logged in as {bot.user.name} - {bot.user.id}")


@bot.slash_command(description="Dis bonjour au bot", guild_ids=[1047195811374714971])
async def hello(ctx: discord.ApplicationContext) -> None:
    print("hello")
    await ctx.send(f"Hello {ctx.author.name}!")


a = """
                # Créer un View avec un bouton pour réessayer
                view = discord.ui.View()

                @discord.ui.button(label="Corriger les données", style=discord.ButtonStyle.primary)
                async def retry_button(b_interaction):
                    # Créer une nouvelle modal
                    new_modal = MyModal(title="Corrigez vos données")
                    new_modal.children[0].default = value
                    await b_interaction.response.send_modal(new_modal)

                view.add_item(retry_button)

                await interaction.response.send_message(
                    "Données invalides. Veuillez cliquer pour corriger.",
                    view=view,
                    ephemeral=True
                )
"""


@bot.slash_command(
    guild_ids=[1047195811374714971],  # Specify the guild  (aka Server ID) ID for testing
    description="Reserve un créneau à l'EDIL",
)
async def reserve(
    ctx: discord.ApplicationContext,
) -> None:
    class ReserveModal(discord.ui.Modal):
        def __init__(self) -> None:
            super().__init__(title="Reserve")
            self.name = discord.ui.InputText(label="Your Name", placeholder="Enter your name")
            self.date = discord.ui.InputText(label="Date", placeholder="YYYY-MM-DD")
            self.start = discord.ui.InputText(label="Début", placeholder="HH:MM")
            self.end = discord.ui.InputText(label="Fin", placeholder="HH:MM")
            self.add_item(self.name)
            self.add_item(self.date)
            self.add_item(self.start)
            self.add_item(self.end)

        def get_errors(self) -> list[str]:
            errors: list[str] = []
            if len(self.name.value) < 3:
                errors.append("Name must be at least 3 characters long.")
            date = datetime.datetime.strptime(self.date.value, "%Y-%m-%d")
            if date < datetime.datetime.now():
                errors.append("Date must be in the future.")
            if not self.start.value or not self.end.value:
                errors.append("Start and end times must be provided.")
            try:
                start_time = datetime.datetime.strptime(self.start.value, "%H:%M")
                end_time = datetime.datetime.strptime(self.end.value, "%H:%M")
                if start_time >= end_time:
                    errors.append("Start time must be before end time.")
            except ValueError:
                errors.append("Invalid time format. Use HH:MM.")
            return errors

        async def callback(self, interaction: discord.Interaction) -> None:
            errors = self.get_errors()
            if errors:
                return

            await interaction.response.send_message(
                f"Reservation confirmed for {self.name.value} on {self.date.value}!",
                ephemeral=True,
            )
            # not sure if ctx is still correct !
            # or use interaction.context ?
            # thread = await ctx.send("Thread X")

            channel = bot.get_channel(EVENTS_CHANNEL_ID)
            if channel is None:
                print(
                    f"Channel with ID {EVENTS_CHANNEL_ID} not found. Please verify the ID and ensure the bot has access."
                )
                return
            if isinstance(channel, discord.abc.PrivateChannel) or channel.type != discord.ChannelType.forum:
                print(
                    f"Channel with ID {EVENTS_CHANNEL_ID} is not a forum channel. Please ensure the channel is configured as a forum."
                )
                return
            forum: discord.ForumChannel = channel  # type: ignore
            if not forum.permissions_for(forum.guild.me).create_public_threads:
                print("Bot lacks the 'Create Public Threads' permission in this forum channel.")
                return

            x = await forum.create_thread(
                name=f"Reservation Thread for {self.name.value} by {ctx.author.name}",
                content=f"Reservation details:\nName: {self.name.value}\nDate: {self.date.value}",
                auto_archive_duration=60,
            )
            print(x)

    modal: ReserveModal = ReserveModal()
    await ctx.send_modal(modal)


def main() -> None:
    if TOKEN is None:
        print("No token provided. Please set the DISCORD_TOKEN environment variable.")
        return

    print("Running bot...")
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
