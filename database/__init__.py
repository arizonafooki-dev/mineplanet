import aiosqlite
from datetime import datetime, timedelta

DB_PATH = 'database/database.db'

async def initialize():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.cursor()

        await cursor.execute("""
            CREATE TABLE IF NOT EXISTS bans (
            user_id INTEGER PRIMARY KEY,
            user_first_name TEXT,
            chat_id INTEGER,
            until_date TEXT
            );
        """)
        await cursor.execute("""
            CREATE TABLE IF NOT EXISTS mutes (
            user_id INTEGER PRIMARY KEY,
            user_first_name TEXT,
            chat_id INTEGER,
            until_date TEXT
            );
        """)
        await cursor.execute("""
            CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
            );
        """)

        # Проверяем схему roles
        await cursor.execute("PRAGMA table_info(roles)")
        columns = [row[1] for row in await cursor.fetchall()]

        if 'chat_id' in columns:
            # Старая per-chat схема → мигрируем на глобальную
            await cursor.execute("""
                CREATE TABLE IF NOT EXISTS roles_global (
                user_id INTEGER PRIMARY KEY,
                role_name TEXT,
                role_level INTEGER,
                masked INTEGER DEFAULT 0,
                server INTEGER DEFAULT 0
                );
            """)
            await cursor.execute("""
                INSERT OR IGNORE INTO roles_global (user_id, role_name, role_level, masked, server)
                SELECT user_id, role_name, role_level, COALESCE(masked, 0), 0
                FROM roles GROUP BY user_id HAVING role_level = MAX(role_level);
            """)
            await cursor.execute("DROP TABLE roles")
            await cursor.execute("ALTER TABLE roles_global RENAME TO roles")
        elif 'user_id' not in columns:
            await cursor.execute("""
                CREATE TABLE IF NOT EXISTS roles (
                user_id INTEGER PRIMARY KEY,
                role_name TEXT,
                role_level INTEGER,
                masked INTEGER DEFAULT 0,
                server INTEGER DEFAULT 0
                );
            """)
        else:
            # Таблица существует — добавляем недостающие колонки
            for col, defval in [("masked", "0"), ("server", "0")]:
                if col not in columns:
                    try:
                        await cursor.execute(f"ALTER TABLE roles ADD COLUMN {col} INTEGER DEFAULT {defval}")
                    except Exception:
                        pass

        # Добавляем колонку nickname если её нет
        await cursor.execute("PRAGMA table_info(roles)")
        roles_columns = [row[1] for row in await cursor.fetchall()]
        if "nickname" not in roles_columns:
            try:
                await cursor.execute("ALTER TABLE roles ADD COLUMN nickname TEXT DEFAULT NULL")
            except Exception:
                pass

        await db.commit()


async def request(query: str, command=False, *args):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.cursor()
        await cursor.execute(query, args)
        if command:
            await db.commit()
        else:
            data = await cursor.fetchall()
            return data


async def get_setting(key: str):
    data = await request("SELECT value FROM settings WHERE key = ?", False, key)
    return data[0][0] if data else None


async def set_setting(key: str, value: str):
    await request("REPLACE INTO settings (key, value) VALUES (?, ?)", True, key, value)


async def get_nickname(user_id: int):
    data = await request("SELECT nickname FROM roles WHERE user_id = ?", False, user_id)
    if data and data[0][0]:
        return data[0][0]
    return None


async def set_nickname(user_id: int, nickname: str):
    await request("UPDATE roles SET nickname = ? WHERE user_id = ?", True, nickname, user_id)


async def update_bans():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.cursor()
        await cursor.execute("SELECT * FROM bans")
        data = await cursor.fetchall()
        for element in data:
            date = datetime.strptime(element[3], '%Y-%m-%d %H:%M:%S.%f')
            if (date - datetime.now()) < timedelta(seconds=0):
                await request("DELETE FROM bans WHERE user_id = ?", False, element[0])


async def update_mutes():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.cursor()
        await cursor.execute("SELECT * FROM mutes")
        data = await cursor.fetchall()
        for element in data:
            date = datetime.strptime(element[3], '%Y-%m-%d %H:%M:%S.%f')
            if (date - datetime.now()) < timedelta(seconds=0):
                await request("DELETE FROM mutes WHERE user_id = ?", False, element[0])
