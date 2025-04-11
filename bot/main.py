import os

from dotenv import load_dotenv

import discord
import discord.interactions as p
from discord.ext import commands

# Load the bot token from the environment variables
# Load environment variables from a .env file
load_dotenv()

TOKEN = os.getenv('DISCORD_TOKEN')


def doc():
    """
In the context of the discord.py library (which is likely being used here since you're working with a commands.Bot object), the intents keyword is used to specify which events your bot should listen to from the Discord API.

What are Intents?
Discord introduced Gateway Intents to give developers more control over the events their bots receive. This helps improve performance and security by allowing bots to only subscribe to the events they actually need.

For example, if your bot doesn't need to listen to member updates (like when a user joins or leaves a server), you can disable the GUILD_MEMBERS intent, and Discord won't send those events to your bot.

How to Use intents
You can pass an intents object to the commands.Bot constructor to configure which events your bot will listen to. Here's an example:

    import discord
    from discord.ext import commands
from dotenv import load_dotenv

    # Create an Intents object
    intents = discord.Intents.default()  # Enables default intents
    intents.messages = True  # Explicitly enable message-related events
    intents.guilds = True    # Explicitly enable guild-related events

    # Pass the intents to the bot
    bot = commands.Bot(command_prefix='!', intents=intents)

Common Intents
Here are some commonly used intents:

messages: Enables events related to messages (e.g., on_message).
guilds: Enables events related to guilds (servers).
members: Enables events related to member updates (e.g., on_member_join).
reactions: Enables events related to reactions (e.g., on_reaction_add).
Why Use Intents?
Performance: Reduces unnecessary data sent to your bot.
Security: Limits access to sensitive data (e.g., member information).
Required for Some Features: Certain intents, like GUILD_MEMBERS, require explicit enabling and may need to be enabled in your bot's settings on the Discord Developer Portal.
If your bot needs access to privileged intents (like GUILD_MEMBERS or MESSAGE_CONTENT), you'll need to enable them both in your code and in the bot's settings on the Discord Developer Portal.
"""
    pass

# intents.guilds = True    # Enable guild-related events

# Set up the bot with a command prefix
intents = discord.Intents.default()
intents.messages = True  # Enable message-related events
intents.message_content = True  # Required for processing message content

bot = commands.Bot(command_prefix='!', intents=intents)

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name} - {bot.user.id}')

@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
    print(message)
    await bot.process_commands(message)

@bot.command(name='hello')
async def hello(ctx):
    await ctx.send(f'Hello {ctx.author.name}!')

@bot.command(name="reserve")
async def reserve(ctx: commands.Context) -> None:
    class ReserveModal(discord.ui.Modal, title="Reservation Form"):
        name: discord.ui.TextInput = discord.ui.TextInput(label="Your Name", placeholder="Enter your name")
        date: discord.ui.TextInput = discord.ui.TextInput(label="Reservation Date", placeholder="YYYY-MM-DD")

        async def on_submit(self, interaction: discord.Interaction) -> None:
            await interaction.response.send_message(
                f"Reservation confirmed for {self.name.value} on {self.date.value}!", ephemeral=True
            )

    modal: ReserveModal = ReserveModal()
    if ctx.interaction:
        await ctx.interaction.response.send_modal(modal)
    else:
        await ctx.send("This command must be used in an interaction context.")

# Load commands from the commands package
#for filename in os.listdir('./bot/commands'):
#    if filename.endswith('.py'):
#        bot.load_extension(f'commands.{filename[:-3]}')

# Run the bot
if TOKEN:
    bot.run(TOKEN)