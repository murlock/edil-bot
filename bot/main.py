import os
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)

from dotenv import load_dotenv

import discord

# import discord.interactions as p
# from discord.ext import commands

# Load the bot token from the environment variables
# Load environment variables from a .env file
load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
EVENTS_CHANNEL_ID = int(os.getenv("EVENTS_CHANNEL_ID", -1))


# intents.guilds = True    # Enable guild-related events

# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events
intents.message_content = True  # Required for processing message content

# bot = commands.Bot(command_prefix='/', intents=intents)
bot: discord.Bot = discord.Bot(intents=intents)


@bot.event
async def on_ready() -> None:
    if bot.user is None:
        return
    print(f"Logged in as {bot.user.name} - {bot.user.id}")


# @bot.event
# async def on_message(message):
#    if message.author == bot.user:
#        return
#    print(message)
#    await bot.process_application_commands(message)


@bot.slash_command()
async def hello(ctx: discord.ApplicationContext, description: str="Greet the bot") -> None:
    print("hello")
    await ctx.send(f"Hello {ctx.author.name}!")


@bot.slash_command()
async def reserve(ctx: discord.ApplicationContext, description: str="Reserve") -> None:
    class ReserveModal(discord.ui.Modal):
        def __init__(self) -> None:
            super().__init__(title="Reserve")
            self.name = discord.ui.InputText(
                label="Your Name", placeholder="Enter your name"
            )
            self.date = discord.ui.InputText(
                label="Reservation Date", placeholder="YYYY-MM-DD"
            )
            self.add_item(self.name)
            self.add_item(self.date)

        async def callback(self, interaction: discord.Interaction) -> None:
            await interaction.response.send_message(
                f"Reservation confirmed for {self.name.value} on {self.date.value}!",
                ephemeral=True,
            )
            # not sure if ctx is still correct !
            # or use interaction.context ?
            thread = await ctx.send("Thread X")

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
                print(
                    "Bot lacks the 'Create Public Threads' permission in this forum channel."
                )
                return

            x = await forum.create_thread(
                name=f"Reservation Thread for {self.name.value} by {ctx.author.name}",
                content=f"Reservation details:\nName: {self.name.value}\nDate: {self.date.value}",
                auto_archive_duration=60,
            )
            print(x)

    modal: ReserveModal = ReserveModal()
    await ctx.send_modal(modal)


# Load commands from the commands package
# for filename in os.listdir('./bot/commands'):
#    if filename.endswith('.py'):
#        bot.load_extension(f'commands.{filename[:-3]}')

# Run the bot
if TOKEN:
    bot.run(TOKEN)
