import re
from datetime import datetime, timedelta
from aiogram.types import *
from aiogram import Dispatcher, types
from messages import msg_texts, msg_errors
import database.__init__ as db
import main
import config
from aiogram import F
from aiogram.filters import *
from functions import basic_functions as base_func
from functions import roles as role_func
from functions.roles import is_anonymous_admin, ANONYMOUS_ADMIN_ID

dp = Dispatcher()

VALID_SERVERS = {1, 2, 3, 4}


def parse_server(text: str):
    """Возвращает int(сервер) или None если неверный."""
    try:
        s = int(text.strip())
        return s if s in VALID_SERVERS else None
    except (ValueError, AttributeError):
        return None


async def delete_cmd(message: types.Message):
    try:
        await message.delete()
    except Exception:
        pass


def parse_nickname_from_application(text: str):
    """Извлекает игровой ник из заявки — первая строка после '1'."""
    if not text:
        return None
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for i, line in enumerate(lines):
        m = re.match(r'^1[.):\-]?\s+(.+)$', line)
        if m:
            return m.group(1).strip()
        if re.match(r'^1[.)]?$', line) and i + 1 < len(lines):
            return lines[i + 1].strip()
    return None


def parse_time_str(time_str: str):
    """Парсит '30m', '2h', '1d', '0'. Возвращает (until_date, time_out, format_out) или (None,None,None)."""
    if not time_str:
        return None, None, None
    if time_str == '0':
        return 0, '', 'вечно'
    fmt = time_str[-1]
    if fmt not in ('m', 'h', 'd'):
        return None, None, None
    try:
        amount = int(time_str[:-1])
    except ValueError:
        return None, None, None
    labels = {'m': 'минут', 'h': 'часов', 'd': 'дней'}
    deltas = {'m': timedelta(minutes=amount), 'h': timedelta(hours=amount), 'd': timedelta(days=amount)}
    return datetime.now() + deltas[fmt], amount, labels[fmt]


def is_identifier(s: str) -> bool:
    """Возвращает True если строка похожа на @username или user_id (большое число)."""
    if not s:
        return False
    if s.startswith('@'):
        return True
    try:
        return int(s) > 99999
    except ValueError:
        return False


def extract_target_and_rest(args: list):
    """Извлекает идентификатор цели из начала args. Возвращает (identifier_or_None, remaining_args)."""
    if args and is_identifier(args[0]):
        return args[0], args[1:]
    return None, args


async def resolve_target(message: types.Message, identifier: str = None):
    """
    Определяет цель команды из реплая, ID или @username.
    Возвращает (user_id, first_name) или (None, None).
    """
    if identifier:
        if identifier.startswith('@'):
            try:
                chat = await main.bot.get_chat(identifier)
                return chat.id, (chat.first_name or chat.username or identifier)
            except Exception:
                return None, None
        try:
            uid = int(identifier)
            try:
                member = await main.bot.get_chat_member(message.chat.id, uid)
                return uid, member.user.first_name
            except Exception:
                return uid, str(uid)
        except ValueError:
            return None, None
    if message.reply_to_message and message.reply_to_message.from_user:
        user = message.reply_to_message.from_user
        return user.id, user.first_name
    return None, None


async def check_target_is_admin(chat_id: int, user_id: int) -> bool:
    """Проверяет, является ли пользователь администратором чата."""
    try:
        member = await main.bot.get_chat_member(chat_id, user_id)
        return isinstance(member, (ChatMemberAdministrator, ChatMemberOwner))
    except Exception:
        return False


# ─── HELP ────────────────────────────────────────────────────────────────────

@dp.message(Command('help'))
async def help_cmd(message: types.Message):
    await delete_cmd(message)
    await message.answer(msg_texts.help_main)


# ─── BOT / MEMBER EVENTS ─────────────────────────────────────────────────────

@dp.my_chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def start_bot(event: ChatMemberUpdated):
    if event.new_chat_member.user.id == main.bot.id:
        await event.answer(msg_texts.start)


@dp.chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def new_member(event: ChatMemberUpdated):
    user = event.new_chat_member.user
    await event.answer(f"<b>Привет, {user.first_name}!</b>")
    await db.request("DELETE FROM bans WHERE user_id = ?", False, user.id)
    existing_role, _, _, _ = await role_func.get_user_role(user.id)
    if not existing_role:
        if user.id == config.OWNER_ID:
            await role_func.set_user_role(user.id, "модератор")
        else:
            await role_func.set_user_role(user.id, "игрок")


# ─── SETCHAT ─────────────────────────────────────────────────────────────────

@dp.message(Command('setchat'))
async def setchat_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) могут устанавливать чат организаторов.")
        return
    await db.set_setting("org_chat_id", str(message.chat.id))
    await message.answer(
        f"✅ <b>Чат организаторов установлен!</b>\n"
        f"Сюда будут приходить уведомления о принятых заявках.\n"
        f"ID чата: <code>{message.chat.id}</code>\n\n"
        f"💡 Если чат использует темы, отправьте <code>/setthread</code> внутри нужной темы."
    )


@dp.message(Command('setthread'))
async def setthread_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) могут устанавливать тему.")
        return
    thread_id = message.message_thread_id
    if not thread_id:
        await db.set_setting("org_thread_id", "")
        await message.answer(
            "ℹ️ <b>Тема для уведомлений сброшена.</b>\n"
            "Уведомления будут приходить в общий чат.\n\n"
            "Чтобы выбрать тему — отправьте <code>/setthread</code> внутри нужной темы."
        )
        return
    await db.set_setting("org_thread_id", str(thread_id))
    await message.answer(
        f"✅ <b>Тема для уведомлений установлена!</b>\n"
        f"Все уведомления будут приходить в эту тему.\n"
        f"ID темы: <code>{thread_id}</code>"
    )


# ─── CHECK ───────────────────────────────────────────────────────────────────

@dp.message(Command('check'))
async def check_cmd(message: types.Message):
    await delete_cmd(message)
    anon = is_anonymous_admin(message)

    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)

    # Анонимный админ без цели — показываем подсказку
    if anon and not message.reply_to_message and not identifier:
        await message.answer(
            "🎭 <b>Вы в анонимном режиме.</b>\n"
            "Ответьте на сообщение пользователя, укажите ID или @username.\n\n"
            "ℹ️ Анонимные администраторы имеют полные права в боте, но их роль в БД не хранится."
        )
        return

    if identifier:
        target_id, target_name = await resolve_target(message, identifier)
        if not target_id:
            await message.answer("❌ Пользователь не найден.")
            return
    elif message.reply_to_message and message.reply_to_message.from_user:
        user = message.reply_to_message.from_user
        target_id, target_name = user.id, user.first_name
    else:
        # Проверяем себя
        target_id, target_name = message.from_user.id, message.from_user.first_name

    role_name, level, masked, server = await role_func.get_user_role(target_id)

    viewer_id = message.from_user.id
    can_see_real = (
        anon
        or viewer_id == target_id
        or viewer_id == config.OWNER_ID
        or await role_func.is_tg_admin(message, viewer_id)
    )
    if not can_see_real:
        _, viewer_level, _, _ = await role_func.get_user_role(viewer_id)
        can_see_real = viewer_level >= 2

    game_nick = await db.get_nickname(target_id)
    lines = [f"🔍 <b>Досье: {target_name}</b>", "━━━━━━━━━━━━━━━━━━━━"]

    if game_nick:
        lines.append(f"🎮 Игровой ник: <b>{game_nick}</b>")

    if not role_name:
        lines.append("Роль: ❌ <i>не назначена</i>")
    elif masked and not can_see_real:
        lines.append(f"Роль: {role_func.role_badge('игрок')}")
        lines.append("🖥 Сервер: <i>скрыт</i>")
    elif masked and can_see_real:
        lines.append(f"Реальная роль: {role_func.role_badge(role_name)}")
        lines.append("Видимая роль: 🎭 <i>замаскирован под игрока</i>")
        lines.append(f"🖥 Сервер: <b>{role_func.server_label(server)}</b>")
    else:
        lines.append(f"Роль: {role_func.role_badge(role_name)}")
        if server:
            lines.append(f"🖥 Сервер: <b>{role_func.server_label(server)}</b>")
        else:
            lines.append("🖥 Сервер: <i>не назначен</i>")

    lines.append(f"🆔 ID: <code>{target_id}</code>")
    await message.answer("\n".join(lines))


# ─── MASK / UNMASK ───────────────────────────────────────────────────────────

@dp.message(Command('mask'))
async def mask_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) могут маскировать.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.")
        return
    role_name, _, masked, _ = await role_func.get_user_role(target_id)
    if not role_name:
        await message.answer(f"❌ У <b>{target_name}</b> нет роли — маскировать нечего.")
        return
    if masked:
        await message.answer(f"ℹ️ <b>{target_name}</b> уже замаскирован.")
        return
    await role_func.mask_user(target_id)
    await message.answer(
        f"🎭 <b>{target_name}</b> замаскирован.\n"
        f"Остальные видят его как: 🎮 <b>Игрок</b>"
    )


@dp.message(Command('unmask'))
async def unmask_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) могут снимать маску.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.")
        return
    role_name, _, masked, _ = await role_func.get_user_role(target_id)
    if not masked:
        await message.answer(f"ℹ️ У <b>{target_name}</b> нет активной маски.")
        return
    await role_func.unmask_user(target_id)
    await message.answer(
        f"🔓 Маска снята с <b>{target_name}</b>.\n"
        f"Реальная роль: {role_func.role_badge(role_name)}"
    )


# ─── APPLICATIONS ────────────────────────────────────────────────────────────

@dp.message(Command('accept'))
async def accept_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_accept(message.from_user.id, message):
        await message.answer("❌ <b>Нет прав.</b> Принимать заявки могут Организаторы (Ур.2) и выше.")
        return

    args = message.text.split()[1:]
    # Если первый аргумент — идентификатор (ID или @username), извлекаем его
    identifier, rest = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)

    if not target_id:
        await message.answer(
            "❌ Укажите пользователя и сервер.\n"
            "Пример (реплай): <code>/accept 2</code>\n"
            "Пример (ID): <code>/accept 123456789 2</code>"
        )
        return

    # Парсим сервер из оставшихся аргументов
    server_str = rest[0] if rest else None
    if not server_str:
        await message.answer(
            "❌ Укажите номер сервера.\n"
            "Пример: <code>/accept 2</code>\n"
            "Доступные серверы: 1, 2, 3, 4"
        )
        return
    server = parse_server(server_str)
    if server is None:
        await message.answer(
            "❌ Неверный номер сервера. Доступны: <b>1, 2, 3, 4</b>\n"
            "Пример: <code>/accept 3</code>"
        )
        return

    await role_func.set_user_role(target_id, "зарегистрированный", server=server)

    # Парсим игровой ник из заявки (только если есть реплай)
    game_nick = None
    if message.reply_to_message:
        app_text = message.reply_to_message.text or message.reply_to_message.caption or ""
        game_nick = parse_nickname_from_application(app_text)
    if game_nick:
        await db.set_nickname(target_id, game_nick)
    display_name = game_nick if game_nick else target_name

    server_name = role_func.server_label(server)
    await message.answer(msg_texts.accept_ok.format(name=display_name, server=server_name))

    # Уведомление в чат организаторов
    org_chat_id = await db.get_setting("org_chat_id")
    if org_chat_id:
        try:
            org_name = "Анонимный администратор" if is_anonymous_admin(message) else message.from_user.first_name
            notify_text = msg_texts.accept_notify.format(
                name=display_name,
                user_id=target_id,
                server=server_name,
                org_name=org_name
            )
            org_thread_id = await db.get_setting("org_thread_id")
            thread_id = int(org_thread_id) if org_thread_id else None
            await main.bot.send_message(
                chat_id=int(org_chat_id),
                text=notify_text,
                message_thread_id=thread_id
            )
        except Exception:
            pass


@dp.message(Command('reject'))
async def reject_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_accept(message.from_user.id, message):
        await message.answer("❌ <b>Нет прав.</b> Отклонять заявки могут Организаторы (Ур.2) и выше.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.")
        return
    await message.answer(msg_texts.reject_msg.format(name=target_name))


# ─── MODERATION ──────────────────────────────────────────────────────────────

@dp.message(Command('kick'))
async def kick_cmd(message: types.Message):
    await delete_cmd(message)
    if not await base_func.is_admin(message, True):
        await message.answer(msg_errors.bot_not_have_permissions)
        return
    if not await role_func.can_punish(message.from_user.id, message):
        await message.answer("❌ Нет прав. Кикать могут Каратели (Ур.1) и выше.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.\nПример: <code>/kick @user</code>")
        return
    executor_id = message.from_user.id if message.from_user else 0
    if target_id == executor_id:
        await message.answer(msg_errors.not_for_myself)
        return
    if await check_target_is_admin(message.chat.id, target_id):
        await message.answer(msg_errors.not_for_admin_up)
        return
    try:
        await main.bot.ban_chat_member(chat_id=message.chat.id, user_id=target_id)
        await main.bot.unban_chat_member(chat_id=message.chat.id, user_id=target_id)
        await message.answer(f"👢 Пользователь <b>{target_name}</b> был кикнут.")
    except Exception:
        await message.answer("❌ Не удалось кикнуть пользователя.")


@dp.message(Command('mute'))
async def mute(message: types.Message):
    await delete_cmd(message)
    if not await base_func.is_admin(message, True):
        await message.answer(msg_errors.bot_not_have_permissions)
        return
    if not await role_func.can_punish(message.from_user.id, message):
        await message.answer("❌ Нет прав. Мутить могут Каратели (Ур.1) и выше.")
        return
    args = message.text.split()[1:]
    identifier, rest = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.\nПример: <code>/mute @user 30m</code>")
        return
    time_str = rest[0] if rest else None
    if not time_str:
        await message.answer("❌ Укажите время.\n<i>Пример: /mute @user 30m · 2h · 1d · 0 = навсегда</i>")
        return
    until_date, time_out, format_out = parse_time_str(time_str)
    if until_date is None:
        await message.answer(msg_errors.incorrect_format_time)
        return
    executor_id = message.from_user.id if message.from_user else 0
    if target_id == executor_id:
        await message.answer(msg_errors.not_for_myself)
        return
    if await check_target_is_admin(message.chat.id, target_id):
        await message.answer(msg_errors.not_for_admin_up)
        return
    await message.answer(f"🔇 Пользователь <b>{target_name}</b> замучен на {time_out} {format_out}")
    await main.bot.restrict_chat_member(chat_id=message.chat.id, user_id=target_id, until_date=until_date, permissions=ChatPermissions(can_send_messages=False))
    await db.request("REPLACE INTO mutes (user_id, user_first_name, chat_id, until_date) VALUES (?, ?, ?, ?)", True, target_id, target_name, message.chat.id, until_date)


@dp.message(Command('unmute'))
async def unmute(message: types.Message):
    await delete_cmd(message)
    if not await base_func.is_admin(message, True):
        await message.answer(msg_errors.bot_not_have_permissions)
        return
    if not await role_func.can_punish(message.from_user.id, message):
        await message.answer("❌ Нет прав. Размутить могут Каратели (Ур.1) и выше.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.\nПример: <code>/unmute @user</code>")
        return
    try:
        await main.bot.restrict_chat_member(chat_id=message.chat.id, user_id=target_id, permissions=ChatPermissions(can_send_messages=True))
        await message.answer(f"🔊 Пользователь <b>{target_name}</b> размьючен.")
    except Exception:
        await message.answer(text=msg_errors.no_id)


@dp.message(Command('ban'))
async def ban(message: types.Message):
    await delete_cmd(message)
    if not await base_func.is_admin(message, True):
        await message.answer(msg_errors.bot_not_have_permissions)
        return
    if not await role_func.can_punish(message.from_user.id, message):
        await message.answer("❌ Нет прав. Банить могут Каратели (Ур.1) и выше.")
        return
    args = message.text.split()[1:]
    identifier, rest = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.\nПример: <code>/ban @user 30m</code>")
        return
    time_str = rest[0] if rest else None
    if not time_str:
        await message.answer("❌ Укажите время.\n<i>Пример: /ban @user 30m · 2h · 1d · 0 = навсегда</i>")
        return
    until_date, time_out, format_out = parse_time_str(time_str)
    if until_date is None:
        await message.answer(msg_errors.incorrect_format_time)
        return
    executor_id = message.from_user.id if message.from_user else 0
    if target_id == executor_id:
        await message.answer(msg_errors.not_for_myself)
        return
    if await check_target_is_admin(message.chat.id, target_id):
        await message.answer(msg_errors.not_for_admin_up)
        return
    await message.answer(f"⛔ Пользователь <b>{target_name}</b> забанен на {time_out} {format_out}")
    await main.bot.ban_chat_member(chat_id=message.chat.id, user_id=target_id, until_date=until_date)
    await db.request("REPLACE INTO bans (user_id, user_first_name, chat_id, until_date) VALUES (?, ?, ?, ?)", True, target_id, target_name, message.chat.id, until_date)


@dp.message(Command('unban'))
async def unban(message: types.Message):
    await delete_cmd(message)
    if not await base_func.is_admin(message, True):
        await message.answer(msg_errors.bot_not_have_permissions)
        return
    if not await role_func.can_punish(message.from_user.id, message):
        await message.answer("❌ Нет прав. Разбанить могут Каратели (Ур.1) и выше.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.\nПример: <code>/unban 123456789</code>")
        return
    try:
        await main.bot.unban_chat_member(chat_id=message.chat.id, user_id=target_id)
        await message.answer(text=f"✅ Пользователь <b>{target_name}</b> разбанен.")
    except Exception:
        await message.answer(text=msg_errors.no_id)


@dp.message(Command('banlist'))
async def banList(message: types.Message):
    await delete_cmd(message)
    await db.update_bans()
    data = await db.request("SELECT * FROM bans WHERE chat_id = ?", False, message.chat.id)
    text = "📋 <b>Бан лист</b>\n<i>(ID, имя, до)</i>\n━━━━━━━━━━━━━━\n"
    if len(data) == 0:
        await message.answer(text + "пусто")
        return
    for i in data:
        text += f"• <code>{i[0]}</code> | {i[1]} | до {i[3]}\n"
    await message.answer(text=text)


@dp.message(Command('mutelist'))
async def muteList(message: types.Message):
    await delete_cmd(message)
    await db.update_mutes()
    data = await db.request("SELECT * FROM mutes WHERE chat_id = ?", False, message.chat.id)
    text = "📋 <b>Мут лист</b>\n<i>(ID, имя, до)</i>\n━━━━━━━━━━━━━━\n"
    if len(data) == 0:
        await message.answer(text + "пусто")
        return
    for i in data:
        text += f"• <code>{i[0]}</code> | {i[1]} | до {i[3]}\n"
    await message.answer(text=text)


# ─── ROLES ───────────────────────────────────────────────────────────────────

@dp.message(Command('ranks'))
async def ranks_cmd(message: types.Message):
    await delete_cmd(message)
    lines = [
        "🏛 <b>Иерархия администрации</b>",
        "━━━━━━━━━━━━━━━━━━━━",
        "",
        "👑 <b>Модератор</b>         — Ур. 5",
        "🔱 <b>Управляющий</b>       — Ур. 4",
        "💎 <b>Вип гость</b>         — Ур. 3",
        "🎯 <b>Организатор</b>       — Ур. 2",
        "⚔️ <b>Каратель</b>          — Ур. 1",
        "━━━━━━━━━━━━━━━━━━━━",
        "📋 <b>Зарегистрированный</b> — Ур. 0",
        "🎮 <b>Игрок</b>             — Ур. 0",
    ]
    await message.answer("\n".join(lines))


@dp.message(Command('setrole'))
async def setrole_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) и TG-администраторы могут назначать роли.")
        return

    all_args = message.text.split()[1:]
    # Если первый аргумент — идентификатор, извлекаем его
    identifier, rest = extract_target_and_rest(all_args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer(
            "❌ Укажите пользователя, роль и сервер.\n"
            "Пример (реплай): <code>/setrole организатор 2</code>\n"
            "Пример (ID): <code>/setrole 123456789 организатор 2</code>"
        )
        return

    if len(rest) < 2:
        await message.answer(
            "❌ Укажите роль и номер сервера (1-4).\n"
            "Пример: <code>/setrole каратель 3</code>"
        )
        return

    # Последний токен — сервер, остальное — роль
    role_input = " ".join(rest[:-1])
    server_str = rest[-1]
    server = parse_server(server_str)
    if server is None:
        await message.answer(
            "❌ Неверный номер сервера. Доступны: <b>1, 2, 3, 4</b>\n"
            "Пример: <code>/setrole организатор 2</code>"
        )
        return

    role_name = role_func.resolve_role(role_input)
    if not role_name:
        await message.answer(
            f"❌ Роль <b>{role_input}</b> не найдена.\n\n"
            "Доступные роли:\n"
            "• модератор, управляющий, вип гость, организатор, каратель, зарегистрированный, игрок"
        )
        return

    target_level = role_func.ROLES[role_name]["level"]
    if not await role_func.can_manage(message.from_user.id, target_level, message):
        await message.answer("❌ Вы не можете назначить роль равную или выше вашей.")
        return

    await role_func.set_user_role(target_id, role_name, server=server)
    badge = role_func.role_badge(role_name)
    server_name = role_func.server_label(server)
    await message.answer(
        f"✅ Пользователю <b>{target_name}</b> назначена роль:\n"
        f"{badge}\n"
        f"🖥 Сервер: <b>{server_name}</b>"
    )


@dp.message(Command('removerole'))
async def removerole_cmd(message: types.Message):
    await delete_cmd(message)
    if not await role_func.can_manage(message.from_user.id, -1, message):
        await message.answer("❌ <b>Нет прав.</b> Только Модераторы (Ур.5) и TG-администраторы могут снимать роли.")
        return
    args = message.text.split()[1:]
    identifier, _ = extract_target_and_rest(args)
    target_id, target_name = await resolve_target(message, identifier)
    if not target_id:
        await message.answer("❌ Укажите пользователя: ответьте на сообщение, укажите ID или @username.")
        return

    role_name, target_level, _, _ = await role_func.get_user_role(target_id)
    if not role_name:
        await message.answer(f"❌ У пользователя <b>{target_name}</b> нет назначенной роли.")
        return
    if not await role_func.can_manage(message.from_user.id, target_level, message):
        await message.answer("❌ Вы не можете снять роль у пользователя с уровнем равным или выше вашего.")
        return

    await role_func.remove_user_role(target_id)
    await message.answer(f"✅ Роль снята с пользователя <b>{target_name}</b>.")
