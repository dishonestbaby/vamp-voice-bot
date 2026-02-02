import os
import discord
from discord.ext import commands
from dotenv import load_dotenv
import asyncio
import json
from datetime import datetime

# ========== ЗАГРУЗКА ПЕРЕМЕННЫХ ОКРУЖЕНИЯ ==========
load_dotenv()

# Получаем настройки из переменных окружения
TOKEN = os.getenv('DISCORD_TOKEN')
PREFIX = os.getenv('PREFIX', '!')
CHANNEL_PREFIX = os.getenv('CHANNEL_PREFIX', '🎤 Комната: ')
USER_LIMIT = int(os.getenv('USER_LIMIT', '10'))
DEFAULT_BITRATE = 64000

# Проверка токена
if not TOKEN or TOKEN == 'ВАШ_ТОКЕН_ЗДЕСЬ':
    print("❌ ОШИБКА: Установите DISCORD_TOKEN в файле .env")
    print("📝 Скопируйте .env.example в .env и вставьте ваш токен")
    exit(1)

# ID канала-триггера (будет устанавливаться командой)
TRIGGER_CHANNEL_ID = 0
# ID категории (опционально)
PARENT_CATEGORY_ID = None

# Словарь для отслеживания каналов
user_channels = {}

# ========== НАСТРОЙКА БОТА ==========
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
intents.members = True
intents.guilds = True

bot = commands.Bot(
    command_prefix=PREFIX,
    intents=intents,
    help_command=None
)

# ========== СОХРАНЕНИЕ КОНФИГА ==========
CONFIG_FILE = 'bot_config.json'

def load_config():
    """Загружает конфигурацию из файла"""
    try:
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
            return config.get('trigger_channel_id', 0), config.get('parent_category_id', None)
    except FileNotFoundError:
        return 0, None

def save_config(trigger_id=0, parent_id=None):
    """Сохраняет конфигурацию в файл"""
    config = {
        'trigger_channel_id': trigger_id,
        'parent_category_id': parent_id,
        'last_updated': datetime.now().isoformat()
    }
    with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

# Загружаем конфиг при старте
TRIGGER_CHANNEL_ID, PARENT_CATEGORY_ID = load_config()

# ========== СОБЫТИЯ БОТА ==========
@bot.event
async def on_ready():
    """Вызывается при запуске бота"""
    print('=' * 50)
    print(f'✅ Бот {bot.user} успешно запущен!')
    print(f'🆔 ID: {bot.user.id}')
    print(f'⏰ Время: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}')
    print(f'📊 Серверов: {len(bot.guilds)}')
    print(f'🎯 Префикс команд: {PREFIX}')
    print(f'🎤 Префикс каналов: {CHANNEL_PREFIX}')
    
    if TRIGGER_CHANNEL_ID:
        print(f'🔔 Триггер-канал ID: {TRIGGER_CHANNEL_ID}')
    else:
        print('⚠️ Триггер-канал не установлен. Используйте команду: !setup')
    
    print('=' * 50)
    
    # Статус бота
    activity = discord.Activity(
        type=discord.ActivityType.watching,
        name=f"{len(bot.guilds)} серверов"
    )
    await bot.change_presence(activity=activity)
    
    # Восстанавливаем информацию о каналах
    await restore_channels()

async def restore_channels():
    """Восстанавливает информацию о созданных каналах"""
    print("🔄 Восстановление информации о каналах...")
    restored = 0
    for guild in bot.guilds:
        for channel in guild.voice_channels:
            if channel.name.startswith(CHANNEL_PREFIX):
                if channel.members:
                    user_channels[channel.id] = channel.members[0].id
                    restored += 1
    print(f"✅ Восстановлено {restored} каналов")

@bot.event
async def on_voice_state_update(member, before, after):
    """Обработка изменений голосового состояния"""
    
    # 1. Создание канала при входе в триггер
    if after.channel and after.channel.id == TRIGGER_CHANNEL_ID:
        await create_personal_channel(member, after.channel.guild)
        return
    
    # 2. Удаление пустого канала
    if before.channel and before.channel.id in user_channels:
        if len(before.channel.members) == 0:
            await delete_channel(before.channel)
        elif user_channels.get(before.channel.id) == member.id:
            # Если владелец вышел, но в канале есть другие участники
            if len(before.channel.members) > 0:
                await transfer_ownership(before.channel, member)

# ========== ОСНОВНЫЕ ФУНКЦИИ ==========
async def create_personal_channel(member, guild):
    """Создает персональный голосовой канал"""
    try:
        # Получаем категорию
        parent = None
        if PARENT_CATEGORY_ID:
            parent = guild.get_channel(PARENT_CATEGORY_ID)
        if not parent and TRIGGER_CHANNEL_ID:
            trigger_channel = guild.get_channel(TRIGGER_CHANNEL_ID)
            if trigger_channel and trigger_channel.category:
                parent = trigger_channel.category
        
        # Создаем название канала
        channel_name = f"{CHANNEL_PREFIX}{member.display_name}"
        
        # Создаем канал
        new_channel = await guild.create_voice_channel(
            name=channel_name,
            category=parent,
            user_limit=USER_LIMIT,
            bitrate=DEFAULT_BITRATE,
            reason=f"Персональный канал для {member.name}"
        )
        
        # Настраиваем права
        overwrites = {
            member: discord.PermissionOverwrite(
                manage_channels=True,
                manage_roles=True,
                move_members=True,
                mute_members=True,
                deafen_members=True,
                priority_speaker=True
            ),
            guild.default_role: discord.PermissionOverwrite(
                connect=True,
                speak=True,
                view_channel=True
            )
        }
        
        await new_channel.edit(overwrites=overwrites)
        await member.move_to(new_channel)
        
        # Сохраняем информацию
        user_channels[new_channel.id] = member.id
        
        print(f"✅ Создан канал: {channel_name}")
        
        # Отправляем сообщение пользователю
        try:
            embed = discord.Embed(
                title="🎤 Ваш голосовой канал создан!",
                description=f"Теперь вы владелец {new_channel.mention}",
                color=discord.Color.green()
            )
            embed.add_field(
                name="Ваши права:",
                value="• Управление каналом\n• Перемещение участников\n• Выключение микрофонов\n• Приоритетный режим",
                inline=False
            )
            embed.add_field(
                name="Важно:",
                value="• Канал удалится, когда все выйдут\n• Если вы выйдете первым, права передадутся другому участнику",
                inline=False
            )
            await member.send(embed=embed)
        except:
            pass
            
    except Exception as e:
        print(f"❌ Ошибка создания канала: {e}")

async def delete_channel(channel):
    """Удаляет голосовой канал"""
    try:
        if channel.id in user_channels:
            owner_id = user_channels[channel.id]
            del user_channels[channel.id]
            
            # Уведомляем владельца
            try:
                owner = channel.guild.get_member(owner_id)
                if owner:
                    await owner.send(f"🗑️ Ваш канал '{channel.name}' удален (пустой)")
            except:
                pass
        
        await channel.delete(reason="Канал пуст")
        print(f"🗑️ Удален канал: {channel.name}")
    except Exception as e:
        print(f"❌ Ошибка удаления канала: {e}")

async def transfer_ownership(channel, previous_owner):
    """Передает права другому участнику"""
    if channel.members:
        new_owner = channel.members[0]
        user_channels[channel.id] = new_owner.id
        
        try:
            # Обновляем права
            overwrites = channel.overwrites
            if previous_owner in overwrites:
                del overwrites[previous_owner]
            
            overwrites[new_owner] = discord.PermissionOverwrite(
                manage_channels=True,
                manage_roles=True,
                move_members=True,
                mute_members=True,
                deafen_members=True,
                priority_speaker=True
            )
            
            await channel.edit(overwrites=overwrites)
            
            # Обновляем название
            new_name = f"{CHANNEL_PREFIX}{new_owner.display_name}"
            await channel.edit(name=new_name)
            
            print(f"👑 Права переданы: {new_owner.name}")
            
            # Уведомляем нового владельца
            try:
                embed = discord.Embed(
                    title="👑 Вы стали владельцем канала!",
                    description=f"Теперь вы управляете каналом '{new_name}'",
                    color=discord.Color.gold()
                )
                await new_owner.send(embed=embed)
            except:
                pass
                
        except Exception as e:
            print(f"❌ Ошибка передачи прав: {e}")

# ========== КОМАНДЫ БОТА ==========
@bot.command(name="setup")
@commands.has_permissions(administrator=True)
async def setup(ctx, channel: discord.VoiceChannel = None):
    """Настройка триггер-канала"""
    if channel is None:
        embed = discord.Embed(
            title="❌ Укажите канал",
            description=f"Использование: `{PREFIX}setup #канал`",
            color=discord.Color.red()
        )
        await ctx.send(embed=embed)
        return
    
    global TRIGGER_CHANNEL_ID
    TRIGGER_CHANNEL_ID = channel.id
    save_config(TRIGGER_CHANNEL_ID, PARENT_CATEGORY_ID)
    
    embed = discord.Embed(
        title="✅ Триггер-канал установлен!",
        description=f"Теперь при входе в {channel.mention} будут создаваться персональные каналы",
        color=discord.Color.green()
    )
    embed.add_field(name="ID канала", value=f"`{channel.id}`", inline=False)
    embed.set_footer(text="Участники просто заходят в этот канал для создания своего")
    await ctx.send(embed=embed)

@bot.command(name="channels")
@commands.has_permissions(manage_channels=True)
async def channels(ctx):
    """Показывает список созданных каналов"""
    if not user_channels:
        embed = discord.Embed(
            title="📭 Нет активных каналов",
            description="Созданные каналы будут отображаться здесь",
            color=discord.Color.orange()
        )
        await ctx.send(embed=embed)
        return
    
    embed = discord.Embed(
        title=f"📊 Созданные каналы ({len(user_channels)})",
        color=discord.Color.blue()
    )
    
    for channel_id, owner_id in list(user_channels.items()):
        channel = ctx.guild.get_channel(channel_id)
        if channel:
            members = len(channel.members)
            owner = ctx.guild.get_member(owner_id)
            owner_name = owner.mention if owner else "Неизвестно"
            
            embed.add_field(
                name=f"{'🟢' if members > 0 else '🟡'} {channel.name}",
                value=f"Владелец: {owner_name}\nУчастников: {members}",
                inline=False
            )
    
    await ctx.send(embed=embed)

@bot.command(name="cleanup")
@commands.has_permissions(manage_channels=True)
async def cleanup(ctx):
    """Удаляет все пустые созданные каналы"""
    to_delete = []
    
    for channel_id in list(user_channels.keys()):
        channel = ctx.guild.get_channel(channel_id)
        if channel and len(channel.members) == 0:
            to_delete.append(channel)
    
    if not to_delete:
        embed = discord.Embed(
            title="✅ Нет пустых каналов",
            description="Все созданные каналы заняты",
            color=discord.Color.green()
        )
        await ctx.send(embed=embed)
        return
    
    # Удаляем
    deleted = 0
    for channel in to_delete:
        try:
            await delete_channel(channel)
            deleted += 1
        except:
            pass
    
    embed = discord.Embed(
        title="🗑️ Очистка завершена",
        description=f"Удалено {deleted} пустых каналов",
        color=discord.Color.green()
    )
    await ctx.send(embed=embed)

@bot.command(name="guide")
async def guide(ctx):
    """Показывает руководство"""
    embed = discord.Embed(
        title="📚 Руководство VAMP Voice Bot",
        description="Бот для автоматического создания голосовых каналов",
        color=discord.Color.purple()
    )
    
    embed.add_field(
        name="🎤 Как создать свой канал",
        value="1. Администратор настраивает триггер-канал командой `!setup #канал`\n2. Участник заходит в этот канал\n3. Бот создает персональный канал с правами владельца",
        inline=False
    )
    
    embed.add_field(
        name="👑 Права владельца канала",
        value="• Управление настройками\n• Перемещение участников\n• Выключение микрофонов\n• Отключение звука\n• Приоритетный режим",
        inline=False
    )
    
    embed.add_field(
        name="🛠️ Команды для администраторов",
        value=f"""
        `{PREFIX}setup #канал` - установить триггер-канал
        `{PREFIX}channels` - список созданных каналов
        `{PREFIX}cleanup` - удалить пустые каналы
        `{PREFIX}ping` - проверить работу бота
        """,
        inline=False
    )
    
    embed.add_field(
        name="📖 Для всех участников",
        value=f"""
        `{PREFIX}guide` - это руководство
        `{PREFIX}ping` - проверить пинг
        `{PREFIX}social` - наши социальные сети
        """,
        inline=False
    )
    
    await ctx.send(embed=embed)

@bot.command(name="ping")
async def ping(ctx):
    """Проверяет скорость отклика бота"""
    latency = round(bot.latency * 1000)
    
    # Цвет в зависимости от пинга
    if latency < 100:
        color = discord.Color.green()
        status = "Отличный"
    elif latency < 200:
        color = discord.Color.gold()
        status = "Хороший"
    else:
        color = discord.Color.red()
        status = "Медленный"
    
    embed = discord.Embed(
        title="🏓 Понг!",
        description=f"Задержка: **{latency}мс**",
        color=color
    )
    embed.add_field(name="Статус", value=status, inline=True)
    embed.add_field(name="Серверов", value=len(bot.guilds), inline=True)
    embed.add_field(name="Каналов", value=len(user_channels), inline=True)
    
    await ctx.send(embed=embed)

@bot.command(name="social")
async def social(ctx):
    """Показывает наши социальные сети"""
    embed = discord.Embed(
        title="🔴 НАШИ СОЦИАЛЬНЫЕ СЕТИ",
        description="Присоединяйтесь к нашему сообществу!",
        color=discord.Color.red()
    )
    
    embed.add_field(
        name="📨 **TELEGRAM**",
        value="[**>>> ПЕРЕЙТИ В TELEGRAM <<<**](https://t.me/vamppubg)\nОсновной канал VAMP Clan",
        inline=False
    )
    
    embed.add_field(
        name="🟥 **YOUTUBE**",
        value="[**>>> ПЕРЕЙТИ НА YOUTUBE <<<**](https://www.youtube.com/@vampclanpubg)\nВидео и стримы по PUBG",
        inline=False
    )
    
    embed.set_footer(text="Подписывайтесь и будьте в курсе всех событий!")
    await ctx.send(embed=embed)

# ========== ЗАПУСК БОТА ==========
if __name__ == "__main__":
    print("🚀 Запуск VAMP Voice Bot...")
    bot.run(TOKEN)