import discord
from discord.ext import commands


class InputModal(discord.ui.Modal):
    def __init__(self, title: str, fields: list, callback_func=None, pre_selected_data=None):
        super().__init__(title=title, timeout=300)
        self.callback_func = callback_func
        self.fields_data = fields
        self.pre_selected_data = pre_selected_data or {}
        self.inputs = {}

        # Créer dynamiquement les champs de saisie
        for i, field in enumerate(fields):
            input_field = discord.ui.InputText(
                label=field.get('label', f'Champ {i+1}'),
                placeholder=field.get('placeholder', ''),
                value=field.get('default_value', ''),
                style=field.get('style', discord.InputTextStyle.short),
                min_length=field.get('min_length', 0),
                max_length=field.get('max_length', 4000),
                required=field.get('required', True)
            )
            # Stocker la référence pour récupérer les valeurs plus tard
            self.inputs[field.get('name', f'field_{i}')] = input_field
            self.add_item(input_field)

    async def callback(self, interaction: discord.Interaction):
        # Récupérer toutes les valeurs saisies dans les inputs
        values = {}
        for name, input_field in self.inputs.items():
            values[name] = input_field.value

        # Ajouter les données pré-sélectionnées des selects
        values.update(self.pre_selected_data)

        # Appeler la fonction de callback personnalisée si définie
        if self.callback_func:
            await self.callback_func(interaction, values)
        else:
            # Comportement par défaut
            embed = discord.Embed(
                title="Données reçues",
                color=0x00ff00
            )
            for name, value in values.items():
                if isinstance(value, list):
                    # Pour les sélections multiples
                    display_value = ", ".join(value) if value else "*(aucune sélection)*"
                else:
                    # Pour les champs texte
                    display_value = value or "*(vide)*"

                embed.add_field(
                    name=name.replace('_', ' ').title(),
                    value=display_value,
                    inline=False
                )
            await interaction.response.send_message(embed=embed, ephemeral=True)

class ConfigurableInputView(discord.ui.View):
    def __init__(self, buttons_config: list, modal_config: dict, selects_config: list = None, timeout: int = 180):
        super().__init__(timeout=timeout)
        self.modal_config = modal_config
        self.selects_config = selects_config or []
        self.selected_values = {}  # Stocker les valeurs sélectionnées

        # Créer dynamiquement les menus de sélection AVANT les boutons
        for select_conf in self.selects_config:
            options = []
            for option_data in select_conf.get('options', []):
                option = discord.SelectOption(
                    label=option_data.get('label', f'Option {len(options)+1}'),
                    value=option_data.get('value', option_data.get('label', f'option_{len(options)+1}')),
                    description=option_data.get('description'),
                    emoji=option_data.get('emoji')
                )
                options.append(option)

            select_menu = discord.ui.Select(
                placeholder=select_conf.get('placeholder', 'Choisissez une option...'),
                min_values=select_conf.get('min_values', 1),
                max_values=select_conf.get('max_values', 1),
                options=options,
                row=select_conf.get('row', 0),
                custom_id=select_conf.get('name', f'select_{len(self.selects_config)}')
            )

            # Créer le callback pour ce select spécifique
            select_menu.callback = self.create_select_callback(select_conf.get('name', f'select_{len(self.selects_config)}'))

            self.add_item(select_menu)

        # Créer dynamiquement les boutons
        for button_conf in buttons_config:
            button = discord.ui.Button(
                label=button_conf.get('label', 'Bouton'),
                style=button_conf.get('style', discord.ButtonStyle.primary),
                emoji=button_conf.get('emoji'),
                custom_id=button_conf.get('custom_id', button_conf.get('label', 'button')),
                disabled=button_conf.get('disabled', False),
                row=button_conf.get('row', 4)  # Mettre les boutons en bas par défaut
            )

            # Associer le callback avec les données du bouton
            button.callback = self.create_button_callback(button_conf)
            self.add_item(button)

    def create_select_callback(self, select_name):
        async def select_callback(interaction):
            # Stocker la sélection
            self.selected_values[select_name] = interaction.data['values']

            # Répondre à l'interaction pour confirmer la sélection
            selected_labels = []
            for option in interaction.data['values']:
                # Trouver le label correspondant à la valeur
                for item in self.children:
                    if isinstance(item, discord.ui.Select) and item.custom_id == select_name:
                        for select_option in item.options:
                            if select_option.value == option:
                                selected_labels.append(select_option.label)
                                break
                        break

            await interaction.response.send_message(
                f"✅ Sélection mise à jour: {', '.join(selected_labels)}",
                ephemeral=True
            )

        return select_callback

    def create_button_callback(self, button_config):
        async def button_callback(interaction):
            # Récupérer la configuration du modal pour ce bouton
            modal_key = button_config.get('modal_key', 'default')
            modal_data = self.modal_config.get(modal_key, self.modal_config.get('default', {}))

            # Créer et afficher le modal avec les données pré-sélectionnées
            modal = InputModal(
                title=modal_data.get('title', 'Saisie de données'),
                fields=modal_data.get('fields', []),
                callback_func=button_config.get('callback'),
                pre_selected_data=self.selected_values.copy()
            )
            await interaction.response.send_modal(modal)

        return button_callback

# Exemple d'utilisation avec Select séparés des Modals
class ExampleBot:
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        self.bot = commands.Bot(command_prefix='!', intents=intents)
        self.setup_commands()

    async def profile_callback(self, interaction, values):
        """Callback personnalisé pour le profil utilisateur"""
        embed = discord.Embed(
            title=f"Profil de {values.get('nom', 'N/A')} {values.get('prenom', 'N/A')}",
            description=f"**Âge:** {values.get('age', 'N/A')} ans\n**Bio:** {values.get('bio', 'N/A')}",
            color=0x3498db
        )
        embed.add_field(name="Email", value=values.get('email', 'N/A'), inline=True)

        # Gestion des sélections
        if 'pays' in values:
            embed.add_field(name="Pays", value=", ".join(values['pays']) if values['pays'] else "Non spécifié", inline=True)
        if 'interets' in values:
            embed.add_field(name="Centres d'intérêt", value=", ".join(values['interets']) if values['interets'] else "Aucun", inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def feedback_callback(self, interaction, values):
        """Callback personnalisé pour les commentaires"""
        embed = discord.Embed(
            title="Commentaire reçu",
            description=values.get('commentaire', 'N/A'),
            color=0xe74c3c
        )
        embed.add_field(name="Note", value=f"{values.get('note', 'N/A')}/10", inline=True)
        embed.add_field(name="Recommandation", value="Oui" if values.get('recommandation', '').lower() in ['oui', 'yes', '1'] else "Non", inline=True)

        if 'categorie' in values:
            embed.add_field(name="Catégorie", value=", ".join(values['categorie']) if values['categorie'] else "Non spécifiée", inline=True)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    def setup_commands(self):
        @self.bot.slash_command(description="Formulaire de profil utilisateur avec sélections")
        async def profil_complet(ctx):
            # Configuration des sélections (dans la View)
            selects_config = [
                {
                    'name': 'pays',
                    'placeholder': 'Sélectionnez votre pays...',
                    'min_values': 1,
                    'max_values': 1,
                    'row': 0,
                    'options': [
                        {'label': 'France', 'value': 'fr', 'emoji': '🇫🇷'},
                        {'label': 'Belgique', 'value': 'be', 'emoji': '🇧🇪'},
                        {'label': 'Suisse', 'value': 'ch', 'emoji': '🇨🇭'},
                        {'label': 'Canada', 'value': 'ca', 'emoji': '🇨🇦'},
                        {'label': 'Autre', 'value': 'other', 'emoji': '🌍'}
                    ]
                },
                {
                    'name': 'interets',
                    'placeholder': 'Vos centres d\'intérêt (max 3)...',
                    'min_values': 0,
                    'max_values': 3,
                    'row': 1,
                    'options': [
                        {'label': 'Gaming', 'value': 'gaming', 'emoji': '🎮'},
                        {'label': 'Musique', 'value': 'music', 'emoji': '🎵'},
                        {'label': 'Sport', 'value': 'sport', 'emoji': '⚽'},
                        {'label': 'Lecture', 'value': 'reading', 'emoji': '📚'},
                        {'label': 'Cuisine', 'value': 'cooking', 'emoji': '👨‍🍳'},
                        {'label': 'Voyage', 'value': 'travel', 'emoji': '✈️'},
                        {'label': 'Technologie', 'value': 'tech', 'emoji': '💻'},
                        {'label': 'Art', 'value': 'art', 'emoji': '🎨'}
                    ]
                }
            ]

            # Configuration des boutons
            buttons_config = [
                {
                    'label': 'Créer Profil',
                    'style': discord.ButtonStyle.primary,
                    'emoji': '👤',
                    'modal_key': 'profile',
                    'callback': self.profile_callback,
                    'row': 2
                }
            ]

            # Configuration des modals (seulement les InputText)
            modal_config = {
                'profile': {
                    'title': 'Création de Profil',
                    'fields': [
                        {
                            'name': 'nom',
                            'label': 'Nom de famille',
                            'placeholder': 'Entrez votre nom...',
                            'required': True,
                            'max_length': 50
                        },
                        {
                            'name': 'prenom',
                            'label': 'Prénom',
                            'placeholder': 'Entrez votre prénom...',
                            'required': True,
                            'max_length': 50
                        },
                        {
                            'name': 'age',
                            'label': 'Âge',
                            'placeholder': 'Votre âge...',
                            'required': True,
                            'max_length': 3
                        },
                        {
                            'name': 'email',
                            'label': 'Email',
                            'placeholder': 'votre.email@exemple.com',
                            'required': True,
                            'max_length': 100
                        },
                        {
                            'name': 'bio',
                            'label': 'Biographie',
                            'placeholder': 'Parlez-nous de vous...',
                            'style': discord.InputTextStyle.long,
                            'required': False,
                            'max_length': 500
                        }
                    ]
                }
            }

            view = ConfigurableInputView(buttons_config, modal_config, selects_config)
            embed = discord.Embed(
                title="Création de Profil Complet",
                description="1️⃣ Faites vos sélections dans les menus déroulants\n2️⃣ Cliquez sur 'Créer Profil' pour remplir le formulaire",
                color=0x3498db
            )
            await ctx.respond(embed=embed, view=view)

        @self.bot.slash_command(description="Formulaire de feedback avec catégorisation")
        async def feedback_avance(ctx):
            selects_config = [
                {
                    'name': 'categorie',
                    'placeholder': 'Catégorie de votre avis...',
                    'min_values': 1,
                    'max_values': 2,
                    'row': 0,
                    'options': [
                        {'label': 'Service Client', 'value': 'service', 'emoji': '🤝'},
                        {'label': 'Qualité Produit', 'value': 'product', 'emoji': '📦'},
                        {'label': 'Livraison', 'value': 'delivery', 'emoji': '🚚'},
                        {'label': 'Interface', 'value': 'ui', 'emoji': '💻'},
                        {'label': 'Prix', 'value': 'price', 'emoji': '💰'}
                    ]
                }
            ]

            buttons_config = [
                {
                    'label': 'Laisser un avis',
                    'style': discord.ButtonStyle.success,
                    'emoji': '💬',
                    'modal_key': 'feedback',
                    'callback': self.feedback_callback,
                    'row': 1
                }
            ]

            modal_config = {
                'feedback': {
                    'title': 'Votre Avis',
                    'fields': [
                        {
                            'name': 'commentaire',
                            'label': 'Commentaire',
                            'placeholder': 'Partagez votre expérience...',
                            'style': discord.InputTextStyle.long,
                            'required': True,
                            'max_length': 1000
                        },
                        {
                            'name': 'note',
                            'label': 'Note (1-10)',
                            'placeholder': 'Donnez une note de 1 à 10',
                            'required': True,
                            'max_length': 2
                        },
                        {
                            'name': 'recommandation',
                            'label': 'Recommanderiez-vous ?',
                            'placeholder': 'Oui/Non',
                            'required': True,
                            'max_length': 3
                        }
                    ]
                }
            }

            view = ConfigurableInputView(buttons_config, modal_config, selects_config)
            embed = discord.Embed(
                title="Feedback Avancé",
                description="1️⃣ Sélectionnez les catégories concernées\n2️⃣ Cliquez sur 'Laisser un avis' pour donner votre feedback",
                color=0x2ecc71
            )
            await ctx.respond(embed=embed, view=view)

        @self.bot.slash_command(description="Exemple simple avec seulement des InputText")
        async def contact_simple(ctx):
            buttons_config = [
                {
                    'label': 'Nous Contacter',
                    'style': discord.ButtonStyle.primary,
                    'emoji': '📧',
                    'modal_key': 'contact',
                    'row': 0
                }
            ]

            modal_config = {
                'contact': {
                    'title': 'Nous Contacter',
                    'fields': [
                        {'name': 'sujet', 'label': 'Sujet', 'placeholder': 'Objet de votre message', 'required': True},
                        {'name': 'message', 'label': 'Message', 'placeholder': 'Votre message...', 'style': discord.InputTextStyle.long, 'required': True},
                        {'name': 'email', 'label': 'Votre Email', 'placeholder': 'pour vous recontacter...', 'required': True}
                    ]
                }
            }

            view = ConfigurableInputView(buttons_config, modal_config)
            embed = discord.Embed(
                title="Contact Simple",
                description="Cliquez sur le bouton pour nous envoyer un message",
                color=0x9b59b6
            )
            await ctx.respond(embed=embed, view=view)

    def run(self, token):
        @self.bot.event
        async def on_ready():
            print(f'{self.bot.user} est connecté!')

        self.bot.run(token)

# Utilisation
if __name__ == "__main__":
    bot = ExampleBot()
    # bot.run('VOTRE_TOKEN')
