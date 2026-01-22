import datetime

import discord


def generate_date_options() -> list[discord.SelectOption]:
    """Generate date options from today to today + 24 days (25 days total)."""
    options = []
    today = datetime.date.today()
    for i in range(25):  # Today + 24 days = 25 options
        date = today + datetime.timedelta(days=i)
        # Format: "YYYY-MM-DD (Day Name)"
        date_str = date.strftime("%Y-%m-%d")
        day_name = date.strftime("%A")
        display = date.strftime("%B %d, %Y")
        options.append(
            discord.SelectOption(
                label=display,
                value=date_str,
                description=day_name,
            )
        )
    return options


def generate_hour_options() -> list[discord.SelectOption]:
    """Generate hour options from 10 to 23 (skipping 00-09 as place is closed)."""
    options = []
    for hour in range(10, 24):
        options.append(
            discord.SelectOption(
                label=f"{hour:02d}",
                value=str(hour),
                description=f"Hour {hour:02d}",
            )
        )
    return options


def generate_minute_options() -> list[discord.SelectOption]:
    """Generate minute options: 00 and 30 (30-minute intervals)."""
    return [
        discord.SelectOption(
            label="00",
            value="0",
            description="On the hour",
        ),
        discord.SelectOption(
            label="30",
            value="30",
            description="Half past",
        ),
    ]


class DateSelectView(discord.ui.View):
    """View for selecting date from today to today + 24 days."""

    def __init__(self, author: str, on_date_selected, **kwargs: str | None) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        self.on_date_selected = on_date_selected
        self.selected_date: str | None = kwargs.get("date")

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select date",
        options=generate_date_options(),
        min_values=1,
        max_values=1,
        row=0,
    )
    async def date_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle date selection."""
        if select.values:
            self.selected_date = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(
        label="Continue",
        style=discord.ButtonStyle.primary,
        row=1,
    )
    async def continue_button(self, _button: discord.ui.Button, interaction: discord.Interaction) -> None:
        """Continue to next step after date selection."""
        if not self.selected_date:
            await interaction.response.send_message(
                "Please select a date.",
                ephemeral=True,
            )
            return

        # Validate date is in the future (should already be, but double-check)
        try:
            selected_date = datetime.datetime.strptime(self.selected_date, "%Y-%m-%d")
            if selected_date.date() < datetime.date.today():
                await interaction.response.send_message(
                    "Date must be today or in the future.",
                    ephemeral=True,
                )
                return
        except ValueError:
            await interaction.response.send_message(
                "Invalid date. Please try again.",
                ephemeral=True,
            )
            return

        # Call the callback with the selected date
        await self.on_date_selected(interaction, self.selected_date)


class StartTimeSelectView(discord.ui.View):
    """View for selecting start time (hour and minute)."""

    def __init__(self, author: str, date: str, on_time_selected) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        self.date = date
        self.on_time_selected = on_time_selected
        self.hour: str | None = None
        self.minute: str | None = None

    def get_time(self) -> str | None:
        """Get combined time as HH:MM format."""
        if self.hour and self.minute:
            return f"{int(self.hour):02d}:{int(self.minute):02d}"
        return None

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select hour",
        options=generate_hour_options(),
        min_values=1,
        max_values=1,
        row=0,
    )
    async def hour_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle hour selection."""
        if select.values:
            self.hour = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select minute",
        options=generate_minute_options(),
        min_values=1,
        max_values=1,
        row=1,
    )
    async def minute_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle minute selection."""
        if select.values:
            self.minute = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(
        label="Continue",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def continue_button(self, _button: discord.ui.Button, interaction: discord.Interaction) -> None:
        """Continue to next step after start time selection."""
        time_str = self.get_time()
        if not time_str:
            await interaction.response.send_message(
                "Please select hour and minute.",
                ephemeral=True,
            )
            return

        # Call the callback with the selected start time
        await self.on_time_selected(interaction, time_str)


class EndTimeSelectView(discord.ui.View):
    """View for selecting end time (hour and minute)."""

    def __init__(self, author: str, date: str, start_time: str, on_time_selected) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        self.date = date
        self.start_time = start_time
        self.on_time_selected = on_time_selected
        self.hour: str | None = None
        self.minute: str | None = None

    def get_time(self) -> str | None:
        """Get combined time as HH:MM format."""
        if self.hour and self.minute:
            return f"{int(self.hour):02d}:{int(self.minute):02d}"
        return None

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select hour",
        options=generate_hour_options(),
        min_values=1,
        max_values=1,
        row=0,
    )
    async def hour_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle hour selection."""
        if select.values:
            self.hour = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select minute",
        options=generate_minute_options(),
        min_values=1,
        max_values=1,
        row=1,
    )
    async def minute_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle minute selection."""
        if select.values:
            self.minute = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(
        label="Continue",
        style=discord.ButtonStyle.primary,
        row=2,
    )
    async def continue_button(self, _button: discord.ui.Button, interaction: discord.Interaction) -> None:
        """Continue to final modal after end time selection."""
        time_str = self.get_time()
        if not time_str:
            await interaction.response.send_message(
                "Please select hour and minute.",
                ephemeral=True,
            )
            return

        # Validate end time is after start time
        try:
            start_datetime = datetime.datetime.strptime(self.start_time, "%H:%M")
            end_datetime = datetime.datetime.strptime(time_str, "%H:%M")
            if start_datetime >= end_datetime:
                await interaction.response.send_message(
                    "End time must be after start time.",
                    ephemeral=True,
                )
                return
        except ValueError:
            await interaction.response.send_message(
                "Invalid time format.",
                ephemeral=True,
            )
            return

        # Call the callback with the selected end time
        await self.on_time_selected(interaction, time_str)


class MyView(discord.ui.View):
    def __init__(self, params, modal):
        super().__init__()
        self.params = params
        self.modal = modal

    @discord.ui.button(label="Correct the data", style=discord.ButtonStyle.primary)
    async def retry_button(self, _button, interaction: discord.Interaction):
        # Créer une nouvelle modal
        new_modal = self.modal(
            author=self.params["author"],
            name=self.params["name"],
            date=self.params["date"],
            start=self.params["start"],
            end=self.params["end"],
            comment=self.params["comment"],
        )
        await interaction.response.send_modal(new_modal)
