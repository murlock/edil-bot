import os

from dotenv import load_dotenv

import discord
# import discord.interactions as p
# from discord.ext import commands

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

#bot = commands.Bot(command_prefix='/', intents=intents)
bot = discord.Bot(intents=intents)

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name} - {bot.user.id}')

#@bot.event
#async def on_message(message):
#    if message.author == bot.user:
#        return
#    print(message)
#    await bot.process_application_commands(message)

@bot.slash_command(name='hello')
async def hello(ctx):
    print("hello")
    await ctx.send(f'Hello {ctx.author.name}!')

@bot.slash_command()    
async def reserve(ctx: discord.ApplicationContext, description="Reserve") -> None:
    class ReserveModal(discord.ui.Modal):
        def __init__(self, *args, **kwargs):
            print(args, kwargs)
            super().__init__(title="")
            self.name = discord.ui.InputText(label="Your Name", placeholder="Enter your name")
            self.date = discord.ui.InputText(label="Reservation Date", placeholder="YYYY-MM-DD")
            self.add_item(self.name)
            self.add_item(self.date)

        async def callback(self, interaction: discord.Interaction) -> None:
            print("called on callback")
            await interaction.response.send_message(
                f"Reservation confirmed for {self.name.value} on {self.date.value}!", ephemeral=True
            )
            # not sure if ctx is still correct !
            # or use interaction.context ?
            thread = await ctx.send("Thread X")


            channel = bot.get_channel("1235935409033314325") # define this!
            # channel is none 🤔
            x = await channel.create_thread(name="xxxx", auto_archive_duration=50)
            print(x)


        async def on_submit(self, interaction: discord.Interaction) -> None:
            print("called on submit")
            #dd no tested !
            message = await interaction.response.send_message(
                f"Reservation confirmed for {self.name.value} on {self.date.value}!", ephemeral=True
            )
            # not tested, not sure if ctx is still correct !
            # or use interaction.context ?
            thread = await ctx.send("Thread X")
            # not tested !
            await thread.create_thread(name="xxxx", auto_archive_duration=50)

    modal: ReserveModal = ReserveModal()
    await ctx.send_modal(modal)

# Load commands from the commands package
#for filename in os.listdir('./bot/commands'):
#    if filename.endswith('.py'):
#        bot.load_extension(f'commands.{filename[:-3]}')

# Run the bot
if TOKEN:
    bot.run(TOKEN)