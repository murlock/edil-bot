import os
import discord
from discord.ext import commands

# Load the bot token from the environment variables
TOKEN = os.getenv('DISCORD_TOKEN')

# Set up the bot with a command prefix
bot = commands.Bot(command_prefix='!')

@bot.event
async def on_ready():
    print(f'Logged in as {bot.user.name} - {bot.user.id}')

@bot.event
async def on_message(message):
    if message.author == bot.user:
        return
    await bot.process_commands(message)

# Load commands from the commands package
for filename in os.listdir('./bot/commands'):
    if filename.endswith('.py'):
        bot.load_extension(f'commands.{filename[:-3]}')

# Run the bot
bot.run(TOKEN)