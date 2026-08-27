import discord


class MyView(discord.ui.View):
    def __init__(self, params, modal):
        super().__init__()
        self.params = params
        self.modal = modal

    # view = discord.ui.View()
    @discord.ui.button(label="Corriger les données", style=discord.ButtonStyle.primary)
    async def retry_button(self, _button, interaction: discord.Interaction):
        # Créer une nouvelle modal
        new_modal = self.modal(
            author=self.params["author"],
            author_id=self.params["author_id"],
            name=self.params["name"],
            date=self.params["date"],
            start=self.params["start"],
            end=self.params["end"],
            comment=self.params["comment"],
        )
        # new_modal.children[-1].default = value
        await interaction.response.send_modal(new_modal)
