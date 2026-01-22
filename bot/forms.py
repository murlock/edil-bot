import datetime

import discord


def generate_year_options() -> list[discord.SelectOption]:
    """Generate year options for current year and next 2 years."""
    current_year = datetime.datetime.now().year
    options = []
    for year in range(current_year, current_year + 3):
        options.append(
            discord.SelectOption(
                label=str(year),
                value=str(year),
                description=f"Year {year}",
            )
        )
    return options


def generate_month_options() -> list[discord.SelectOption]:
    """Generate month options (1-12)."""
    options = []
    for month in range(1, 13):
        month_name = datetime.date(2000, month, 1).strftime("%B")
        options.append(
            discord.SelectOption(
                label=f"{month:02d} - {month_name}",
                value=str(month),
                description=month_name,
            )
        )
    return options


def generate_day_options(month: int | None = None, year: int | None = None) -> list[discord.SelectOption]:
    """Generate day options (1-31). If month and year provided, validate days."""
    if month and year:
        # Get the actual number of days in the month
        if month == 12:
            next_month = 1
            next_year = year + 1
        else:
            next_month = month + 1
            next_year = year
        # Get last day of the month
        last_day = (datetime.date(next_year, next_month, 1) - datetime.timedelta(days=1)).day
        max_day = last_day
    else:
        max_day = 31

    options = []
    for day in range(1, max_day + 1):
        options.append(
            discord.SelectOption(
                label=f"{day:02d}",
                value=str(day),
                description=f"Day {day}",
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
    """View for selecting date (year, month, day)."""

    def __init__(self, author: str, on_date_selected, **kwargs: str | None) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        self.on_date_selected = on_date_selected
        self.year: str | None = None
        self.month: str | None = None
        self.day: str | None = None

        # Parse existing date if provided
        date_str = kwargs.get("date", "")
        if date_str:
            try:
                date_obj = datetime.datetime.strptime(date_str, "%Y-%m-%d")
                self.year = str(date_obj.year)
                self.month = str(date_obj.month)
                self.day = str(date_obj.day)
            except (ValueError, TypeError):
                pass

    def get_date(self) -> str | None:
        """Get combined date as YYYY-MM-DD format."""
        if self.year and self.month and self.day:
            try:
                # Validate the date
                date_obj = datetime.date(int(self.year), int(self.month), int(self.day))
                return date_obj.strftime("%Y-%m-%d")
            except ValueError:
                return None
        return None

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select year",
        options=generate_year_options(),
        min_values=1,
        max_values=1,
        row=0,
    )
    async def year_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle year selection."""
        if select.values:
            self.year = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select month",
        options=generate_month_options(),
        min_values=1,
        max_values=1,
        row=1,
    )
    async def month_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle month selection."""
        if select.values:
            self.month = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select day",
        options=generate_day_options(),
        min_values=1,
        max_values=1,
        row=2,
    )
    async def day_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle day selection."""
        if select.values:
            self.day = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.button(
        label="Continue",
        style=discord.ButtonStyle.primary,
        row=3,
    )
    async def continue_button(self, _button: discord.ui.Button, interaction: discord.Interaction) -> None:
        """Continue to next step after date selection."""
        date_str = self.get_date()
        if not date_str:
            await interaction.response.send_message(
                "Please select year, month, and day.",
                ephemeral=True,
            )
            return

        # Validate date is in the future
        try:
            selected_date = datetime.datetime.strptime(date_str, "%Y-%m-%d")
            if selected_date.date() < datetime.date.today():
                await interaction.response.send_message(
                    "Date must be in the future.",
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
        await self.on_date_selected(interaction, date_str)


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
