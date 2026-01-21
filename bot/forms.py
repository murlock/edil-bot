import discord


def generate_time_options() -> list[discord.SelectOption]:
    """Generate time options in 30-minute intervals (00:00 to 23:30)."""
    options = []
    for hour in range(24):
        for minute in [0, 30]:
            time_str = f"{hour:02d}:{minute:02d}"
            options.append(
                discord.SelectOption(
                    label=time_str,
                    value=time_str,
                    description=f"{time_str}",
                )
            )
    return options


class TimeSelectView(discord.ui.View):
    """View with time selection dropdowns for start and end times."""

    def __init__(self, author: str, **kwargs: str | None) -> None:
        super().__init__(timeout=300)  # 5 minutes timeout
        self.author = author
        self.start_selected: str | None = kwargs.get("start")
        self.end_selected: str | None = kwargs.get("end")

    @discord.ui.select(
        placeholder="Sélectionnez l'heure de début",
        options=generate_time_options(),
        min_values=1,
        max_values=1,
    )
    async def start_select_callback(
        self, select: discord.ui.Select, interaction: discord.Interaction
    ) -> None:
        """Handle start time selection."""
        if select.values:
            self.start_selected = str(select.values[0])
        await interaction.response.defer()

    @discord.ui.select(
        placeholder="Sélectionnez l'heure de fin",
        options=generate_time_options(),
        min_values=1,
        max_values=1,
    )
    async def end_select_callback(
        self, select: discord.ui.Select, interaction: discord.Interaction
    ) -> None:
        """Handle end time selection."""
        if select.values:
            self.end_selected = str(select.values[0])
        await interaction.response.defer()


class MyView(discord.ui.View):
    def __init__(self, params, modal):
        super().__init__()
        self.params = params
        self.modal = modal

    @discord.ui.button(label="Corriger les données", style=discord.ButtonStyle.primary)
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
