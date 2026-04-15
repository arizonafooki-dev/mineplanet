from aiogram import types
from aiogram.types import ChatMemberAdministrator, ChatMemberOwner
import database.__init__ as db
import main
import config

ANONYMOUS_ADMIN_ID = 1087968824  # Telegram "Group Anonymous Bot"

ROLES = {
    "модератор":           {"level": 5, "emoji": "👑"},
    "управляющий":         {"level": 4, "emoji": "🔱"},
    "вип гость":           {"level": 3, "emoji": "💎"},
    "организатор":         {"level": 2, "emoji": "🎯"},
    "каратель":            {"level": 1, "emoji": "⚔️"},
    "зарегистрированный":  {"level": 0, "emoji": "📋"},
    "игрок":               {"level": 0, "emoji": "🎮"},
}

ROLE_ALIASES = {
    "мод":             "модератор",
    "модер":           "модератор",
    "управ":           "управляющий",
    "вип":             "вип гость",
    "орг":             "организатор",
    "орга":            "организатор",
    "кар":             "каратель",
    "зарег":           "зарегистрированный",
    "зарегистрирован": "зарегистрированный",
    "игр":             "игрок",
}

SERVERS = {1: "🖥 Сервер 1", 2: "🖥 Сервер 2", 3: "🖥 Сервер 3", 4: "🖥 Сервер 4"}


def resolve_role(name: str):
    name = name.strip().lower()
    if name in ROLES:
        return name
    if name in ROLE_ALIASES:
        return ROLE_ALIASES[name]
    return None


def server_label(server: int) -> str:
    return SERVERS.get(server, "❓ Не назначен")


def role_badge(role_name: str, masked: bool = False) -> str:
    info = ROLES.get(role_name)
    if not info:
        return "❓ Нет роли"
    badge = f"{info['emoji']} <b>{role_name.capitalize()}</b> [Ур. {info['level']}]"
    if masked:
        badge += " 🎭 <i>(маска активна)</i>"
    return badge


async def get_user_role(user_id: int):
    """Возвращает (role_name, role_level, masked, server)."""
    data = await db.request(
        "SELECT role_name, role_level, masked, server FROM roles WHERE user_id = ?",
        False, user_id
    )
    if data:
        return data[0][0], data[0][1], bool(data[0][2]), (data[0][3] or 0)
    return None, -1, False, 0


async def set_user_role(user_id: int, role_name: str, server: int = None):
    """Устанавливает роль глобально. server=None → сохраняет текущий сервер."""
    level = ROLES[role_name]["level"]
    existing = await db.request(
        "SELECT masked, server FROM roles WHERE user_id = ?",
        False, user_id
    )
    masked = existing[0][0] if existing else 0
    current_server = existing[0][1] if existing else 0
    new_server = server if server is not None else (current_server or 0)
    await db.request(
        "REPLACE INTO roles (user_id, role_name, role_level, masked, server) VALUES (?, ?, ?, ?, ?)",
        True, user_id, role_name, level, masked, new_server
    )


async def remove_user_role(user_id: int):
    await db.request("DELETE FROM roles WHERE user_id = ?", True, user_id)


async def mask_user(user_id: int):
    await db.request("UPDATE roles SET masked = 1 WHERE user_id = ?", True, user_id)


async def unmask_user(user_id: int):
    await db.request("UPDATE roles SET masked = 0 WHERE user_id = ?", True, user_id)


def is_anonymous_admin(message: types.Message) -> bool:
    """Возвращает True, если сообщение отправлено анонимным администратором группы."""
    return (
        message.from_user is not None
        and message.from_user.id == ANONYMOUS_ADMIN_ID
        and message.sender_chat is not None
        and message.sender_chat.id == message.chat.id
    )


async def is_tg_admin(message: types.Message, user_id: int = None) -> bool:
    if is_anonymous_admin(message):
        return True
    uid = user_id if user_id is not None else message.from_user.id
    if uid == config.OWNER_ID:
        return True
    member = await main.bot.get_chat_member(message.chat.id, uid)
    return isinstance(member, (ChatMemberAdministrator, ChatMemberOwner))


async def can_manage(executor_id: int, target_level: int, message: types.Message) -> bool:
    if is_anonymous_admin(message):
        return True
    if executor_id == config.OWNER_ID:
        return True
    if await is_tg_admin(message, executor_id):
        return True
    _, exec_level, _, _ = await get_user_role(executor_id)
    return exec_level > target_level and exec_level >= 5


async def can_accept(executor_id: int, message: types.Message) -> bool:
    if is_anonymous_admin(message):
        return True
    if executor_id == config.OWNER_ID:
        return True
    if await is_tg_admin(message, executor_id):
        return True
    _, exec_level, _, _ = await get_user_role(executor_id)
    return exec_level >= 2


async def can_punish(executor_id: int, message: types.Message) -> bool:
    if is_anonymous_admin(message):
        return True
    if executor_id == config.OWNER_ID:
        return True
    if await is_tg_admin(message, executor_id):
        return True
    _, exec_level, _, _ = await get_user_role(executor_id)
    return exec_level >= 1
