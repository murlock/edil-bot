from collections.abc import Awaitable, Callable
from typing import TypedDict

import discord

EVENT_TYPES = ["Jeu Libre", "Jeu Organisé", "Tournoi"]

# The modal classes live in bot.main, which imports this module.
ModalFactory = Callable[..., discord.ui.Modal]
ForceCallback = Callable[[discord.Interaction], Awaitable[None]]


class ReservationParams(TypedDict):
    author: str
    author_id: int
    event_type: str
    name: str | None
    date: str | None
    start: str | None
    end: str | None
    comment: str | None


class EventTypeSelect(discord.ui.Select):
    def __init__(self, author: str, author_id: int, modal_cls: ModalFactory) -> None:
        options = [discord.SelectOption(label=event_type) for event_type in EVENT_TYPES]
        super().__init__(placeholder="Type d'évènement", options=options)
        self.author = author
        self.author_id = author_id
        self.modal_cls = modal_cls

    async def callback(self, interaction: discord.Interaction) -> None:
        # py-cord types `values` as None until the user has picked an option; this
        # callback only fires after a pick, so an empty selection means nothing to do.
        if not self.values:
            return
        new_modal = self.modal_cls(
            author=self.author,
            author_id=self.author_id,
            event_type=self.values[0],
        )
        await interaction.response.send_modal(new_modal)


class EventTypeView(discord.ui.View):
    def __init__(self, author: str, author_id: int, modal_cls: ModalFactory) -> None:
        super().__init__()
        self.add_item(EventTypeSelect(author, author_id, modal_cls))


class MyView(discord.ui.View):
    def __init__(self, params: ReservationParams, modal: ModalFactory) -> None:
        super().__init__()
        self.params = params
        self.modal = modal

    # view = discord.ui.View()
    @discord.ui.button(label="Corriger les données", style=discord.ButtonStyle.primary)
    async def retry_button(
        self, _button: "discord.ui.Button[MyView]", interaction: discord.Interaction
    ) -> None:
        # Créer une nouvelle modal
        new_modal = self.modal(
            author=self.params["author"],
            author_id=self.params["author_id"],
            event_type=self.params["event_type"],
            name=self.params["name"],
            date=self.params["date"],
            start=self.params["start"],
            end=self.params["end"],
            comment=self.params["comment"],
        )
        # new_modal.children[-1].default = value
        await interaction.response.send_modal(new_modal)


class OverlapView(discord.ui.View):
    """Choice offered when an event overlaps existing ones: change the request, or force it."""

    # Long enough to go and talk with the other organiser before coming back to the buttons.
    TIMEOUT_SECONDS = 24 * 60 * 60

    def __init__(
        self, reopen_form: Callable[[], discord.ui.Modal], force: ForceCallback, force_label: str
    ) -> None:
        super().__init__(timeout=self.TIMEOUT_SECONDS)
        self.reopen_form = reopen_form
        self.force = force
        self.force_button.label = force_label

    @discord.ui.button(label="Modifier ma demande", style=discord.ButtonStyle.primary)
    async def change_button(
        self, _button: "discord.ui.Button[OverlapView]", interaction: discord.Interaction
    ) -> None:
        await interaction.response.send_modal(self.reopen_form())

    @discord.ui.button(style=discord.ButtonStyle.danger)
    async def force_button(
        self, _button: "discord.ui.Button[OverlapView]", interaction: discord.Interaction
    ) -> None:
        # Stop before any await, so that a double click cannot save the event twice.
        self.stop()
        await interaction.response.edit_message(view=None)
        await self.force(interaction)
