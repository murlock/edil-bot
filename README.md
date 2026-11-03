# Discord Bot

This project is a simple Discord bot built using Python. It utilizes the `discord.py` library to interact with the Discord API and respond to user commands.

## Project Structure

```
discord-bot
├── bot
│   ├── __init__.py
│   ├── main.py
│   ├── commands
│   │   └── __init__.py
│   └── utils
│       └── __init__.py
├── requirements.txt
├── .env
└── README.md
```

## Setup Instructions

1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd discord-bot
   ```

2. **Create a virtual environment:**
   ```bash
   python -m venv venv
   ```

3. **Activate the virtual environment:**
   - On Windows:
     ```bash
     venv\Scripts\activate
     ```
   - On macOS/Linux:
     ```bash
     source venv/bin/activate
     ```

4. **Install the required dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

5. **Set up your environment variables:**
   Create a `.env` file in the root directory (see `.env.sample`) and add your Discord bot token
   and the ID of the role allowed to run `/ouverture`, `/edit`, `/annulation` and `/tag` (the bot refuses
   to start without it):
   ```
   DISCORD_TOKEN=your_bot_token_here
   ROLE_ALLOWED_ID=your_role_id_here
   ```

## Usage

To run the bot, execute the following command in your terminal:
```bash
python bot/main.py
```

## Contributing

Feel free to submit issues or pull requests if you have suggestions or improvements for the bot.

## License

This project is licensed under the MIT License. See the LICENSE file for more details.
