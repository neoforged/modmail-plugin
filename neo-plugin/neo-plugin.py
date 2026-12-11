import datetime
from os import truncate

import discord
from discord import app_commands, TextStyle, AppCommandType, Permissions
from discord.ext import commands

from bot import ModmailBot
from core.models import InvalidConfigError, DummyMessage
from core.thread import Thread


class NeoPlugin(commands.Cog):
    config_group = app_commands.Group(name = "config", description="Config commands", default_permissions=Permissions(moderate_members=True), guild_only=True)

    def __init__(self, bot: ModmailBot):
        self.bot = bot

        self.bot.tree.add_command(app_commands.ContextMenu(
            name="Report",
            callback=self.report,
            allowed_contexts=discord.app_commands.AppCommandContext(
                guild=True,
                dm_channel=True,
                private_channel=True
            ),
            allowed_installs=discord.app_commands.AppInstallationType(
                guild=True,
                user=True
            )
        ))

    async def config_option_autocomplete(self, interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        keys = sorted(self.bot.config.public_keys)
        return [app_commands.Choice(name=option, value=option) for option in keys if
                option.lower().startswith(current.lower())][:25]

    @app_commands.guild_only
    @app_commands.describe(key="The config key", value="The config value")
    @app_commands.autocomplete(key=config_option_autocomplete)
    @config_group.command(name="set", description="Set a config value")
    async def set_config(self, interaction: discord.Interaction, key: str, value: str) -> None:
        keys = self.bot.config.public_keys

        if key in keys:
            try:
                await self.bot.config.set(key, value)
                await self.bot.config.update()
                embed = discord.Embed(
                    title="Success",
                    color=self.bot.main_color,
                    description=f"Set `{key}` to `{self.bot.config[key]}`.",
                )
            except InvalidConfigError as exc:
                embed = exc.embed
        else:
            embed = discord.Embed(
                title="Error", color=self.bot.error_color, description=f"{key} is an invalid key."
            )
            valid_keys = [f"`{k}`" for k in sorted(keys)]
            embed.add_field(name="Valid keys", value=truncate(", ".join(valid_keys), 1024))

        await interaction.response.send_message(embed=embed)

    async def report(self, interaction: discord.Interaction, message: discord.Message):
        class Form(discord.ui.Modal, title='Submit report'):
            def __init__(self, bot: ModmailBot):
                super().__init__()
                self.bot = bot

            reason = discord.ui.TextInput(
                label='Why are you reporting this message?',
                style=TextStyle.paragraph,
                placeholder='Type the reason for this report here...'
            )

            async def on_submit(self, int: discord.Interaction):
                await int.response.send_message(content="Reporting message...", ephemeral=True)

                thread = await self.bot.threads.find_or_create(interaction.user)
                if not thread.ready:
                    await thread.wait_until_ready()

                self.bot.loop.create_task(self.bot.api.append_log(message=DummyMessage(ProxyMessage(
                    interaction.id, interaction.channel, interaction.user, "Report of message from " + str(message.author.id) + ":\nReport message:\n" + self.reason.value + "\n\nReported message content:\n>>> " + message.content
                )), channel_id=thread.id))

                embed = discord.Embed(
                    title="Received report from " + int.user.display_name,
                    description=">>> " + message.content
                )
                embed.set_author(name=int.user.name, icon_url=int.user.display_avatar.url)
                embed.set_footer(text="Message author: " + message.author.name + " | " + str(message.author.id), icon_url=message.author.display_avatar.url)
                embed.add_field(name="Reported Message", value=message.jump_url + " (" + str(message.id) + ")")
                embed.add_field(name="Reported User", value=message.author.mention + " (" + str(message.author.id) + ")")
                embed.add_field(name="Report Reason", value=self.reason.value)
                self.bot.loop.create_task(self.submit_report(int, thread, embed))

            async def submit_report(self, int: discord.Interaction, thread: Thread, embed: discord.Embed):
                await thread.channel.send(embed=embed)
                await int.edit_original_response(content='Your report has been submitted. Moderators will contact you via DMs received through this bot.')

        await interaction.response.send_modal(Form(self.bot))

    @app_commands.guild_only
    @app_commands.describe(message="The message to send")
    @app_commands.command(name="areply", description="Reply anonymously to the thread in this channel")
    async def areply(self, interaction: discord.Interaction, message: str) -> None:
        thread = await self.bot.threads.find(channel=interaction.channel)
        if thread is not None:
            await thread.reply(DummyMessage(ProxyMessage(interaction.id, interaction.channel, interaction.user, message)), anonymous=True, plain=False)
            await interaction.response.send_message('Message sent!')
        else:
            await interaction.response.send_message('You cannot use this command in this channel', ephemeral=True)

async def setup(bot: ModmailBot):
    await bot.add_cog(NeoPlugin(bot))
    await bot.tree.sync()

class ProxyMessage:
    def __init__(self, id, channel, author, content):
        self.id = id
        self.channel = channel
        self.author = author
        self.content = content
        self.attachments = []
        self.stickers = []
        self.created_at = datetime.datetime.now()
