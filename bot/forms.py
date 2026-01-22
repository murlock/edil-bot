import discord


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


class TimeSelectView(discord.ui.View):
    """View with separate hour and minute selection dropdowns for start and end times."""

    def __init__(self, author: str, **kwargs: str | None) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        # Parse existing start/end times if provided
        start_time = kwargs.get("start", "")
        end_time = kwargs.get("end", "")
        self.start_hour: str | None = None
        self.start_minute: str | None = None
        self.end_hour: str | None = None
        self.end_minute: str | None = None

        if start_time:
            try:
                parts = start_time.split(":")
                if len(parts) == 2:
                    self.start_hour = parts[0]
                    self.start_minute = parts[1]
            except (ValueError, IndexError):
                pass

        if end_time:
            try:
                parts = end_time.split(":")
                if len(parts) == 2:
                    self.end_hour = parts[0]
                    self.end_minute = parts[1]
            except (ValueError, IndexError):
                pass

    def get_start_time(self) -> str | None:
        """Get combined start time as HH:MM format."""
        if self.start_hour and self.start_minute:
            return f"{int(self.start_hour):02d}:{int(self.start_minute):02d}"
        return None

    def get_end_time(self) -> str | None:
        """Get combined end time as HH:MM format."""
        if self.end_hour and self.end_minute:
            return f"{int(self.end_hour):02d}:{int(self.end_minute):02d}"
        return None

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select start hour",
        options=generate_hour_options(),
        min_values=1,
        max_values=1,
        row=0,
    )
    async def start_hour_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle start hour selection."""
        if select.values:
            self.start_hour = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select start minute",
        options=generate_minute_options(),
        min_values=1,
        max_values=1,
        row=1,
    )
    async def start_minute_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle start minute selection."""
        if select.values:
            self.start_minute = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select end hour",
        options=generate_hour_options(),
        min_values=1,
        max_values=1,
        row=2,
    )
    async def end_hour_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle end hour selection."""
        if select.values:
            self.end_hour = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(  # type: ignore[type-var]
        placeholder="Select end minute",
        options=generate_minute_options(),
        min_values=1,
        max_values=1,
        row=3,
    )
    async def end_minute_select_callback(self, select: discord.ui.Select, interaction: discord.Interaction) -> None:
        """Handle end minute selection."""
        if select.values:
            self.end_minute = str(select.values[0])
        await interaction.response.defer()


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
