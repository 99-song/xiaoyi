import os
import shutil
import sqlite3
from typing import List, Dict, Any, Union

class SessionManager:
    def __init__(self, db_path: str, base_wav_dir: str, max_history: int = 10):
        self.db_path = db_path
        self.base_wav_dir = base_wav_dir
        self.max_history = max_history
        self._init_db()

    def _init_db(self):
            """初始化数据库和表结构"""
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # 创建消息表
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS messages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        session_id TEXT NOT NULL,
                        role TEXT NOT NULL,
                        content TEXT NOT NULL,
                        emotion TEXT,
                        wav_path TEXT,
                        created_at TIMESTAMP DEFAULT (datetime('now', 'localtime'))
                    )
                ''')
                columns = {row[1] for row in conn.execute('PRAGMA table_info(messages)')}
                for name,definition in [('text_emotion','TEXT'),('text_mood_checked','INTEGER NOT NULL DEFAULT 0')]:
                    if name not in columns:conn.execute(f'ALTER TABLE messages ADD COLUMN {name} {definition}')
                confidence_new = 'confidence' not in columns
                if confidence_new:
                    conn.execute('ALTER TABLE messages ADD COLUMN confidence REAL')
                # 为 session_id 创建索引，提升查询和截断速度
                cursor.execute('''CREATE INDEX IF NOT EXISTS idx_session_id ON messages(session_id)''')
                cursor.execute('''CREATE INDEX IF NOT EXISTS idx_messages_session_role_id ON messages(session_id,role,id)''')
                cursor.execute('''
                    CREATE TABLE IF NOT EXISTS session_owners (
                        session_id TEXT PRIMARY KEY,
                        user_id INTEGER NOT NULL,
                        created_at TIMESTAMP DEFAULT (datetime('now', 'localtime'))
                    )
                ''')
                cursor.execute('''CREATE INDEX IF NOT EXISTS idx_session_owner_user_id ON session_owners(user_id)''')
                is_new = not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='emotion_outbox'").fetchone()
                conn.execute('CREATE TABLE IF NOT EXISTS emotion_outbox (message_id INTEGER PRIMARY KEY, generation INTEGER NOT NULL DEFAULT 1)')
                if is_new:
                    conn.execute('INSERT INTO emotion_outbox (message_id) SELECT m.id FROM messages m JOIN session_owners so ON so.session_id = m.session_id')
                if confidence_new:
                    conn.execute('INSERT INTO emotion_outbox (message_id) SELECT id FROM messages WHERE 1 ON CONFLICT(message_id) DO UPDATE SET generation=generation+1')
                memory_new = not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='memory_outbox'").fetchone()
                conn.execute('CREATE TABLE IF NOT EXISTS memory_outbox (message_id INTEGER PRIMARY KEY, generation INTEGER NOT NULL DEFAULT 1)')
                if memory_new:
                    conn.execute("INSERT INTO memory_outbox (message_id) SELECT m.id FROM messages m JOIN session_owners so ON so.session_id = m.session_id WHERE m.role = 'user'")
                conn.commit()

    @staticmethod
    def _queue_emotion(conn, message_id):
        conn.execute('INSERT INTO emotion_outbox (message_id) VALUES (?) ON CONFLICT(message_id) DO UPDATE SET generation = generation + 1', (message_id,))

    def pending_emotions(self, limit=100):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute('SELECT message_id, generation FROM emotion_outbox ORDER BY message_id LIMIT ?', (limit,)).fetchall()
            events = []
            for item in rows:
                row = conn.execute('SELECT m.id AS message_id, so.user_id, m.session_id, m.role, m.emotion, m.text_emotion, m.confidence, m.created_at FROM messages m JOIN session_owners so ON so.session_id = m.session_id WHERE m.id = ?', (item['message_id'],)).fetchone()
                document = dict(row) if row else None
                if document:
                    timestamp = datetime.fromisoformat(document['created_at'])
                    if timestamp.tzinfo is None:
                        timestamp = timestamp.replace(tzinfo=ZoneInfo('Asia/Shanghai'))
                    document['created_at'] = timestamp.isoformat()
                    document['timestamp'] = document['created_at']
                    document['record_id'] = str(document['message_id'])
                events.append((item['message_id'], item['generation'], document))
            return events

    def acknowledge_emotion(self, message_id, generation):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('DELETE FROM emotion_outbox WHERE message_id = ? AND generation = ?', (message_id, generation))

    def complete_user_emotion(self, assistant_id, session_id, emotion, confidence, user_message_id=None):
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute("SELECT id FROM messages WHERE session_id=? AND role='user' AND id < ? AND (? IS NULL OR id=?) ORDER BY id DESC LIMIT 1", (session_id, assistant_id, user_message_id, user_message_id)).fetchone()
            if row:
                conn.execute('UPDATE messages SET emotion=?, confidence=? WHERE id=?', (emotion, confidence, row[0]))
                self._queue_emotion(conn, row[0])

    def pending_emotion_count(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute('SELECT COUNT(*) FROM emotion_outbox').fetchone()[0]

    @staticmethod
    def _queue_memory(conn, message_id):
        conn.execute('INSERT INTO memory_outbox (message_id) VALUES (?) ON CONFLICT(message_id) DO UPDATE SET generation = generation + 1', (message_id,))

    def memory_source(self, message_id, user_id=None):
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT m.id AS message_id, so.user_id, m.session_id, m.content, m.created_at FROM messages m JOIN session_owners so ON so.session_id = m.session_id WHERE m.id = ? AND m.role = 'user'", (message_id,)).fetchone()
            if row is None or (user_id is not None and row['user_id'] != user_id):
                return None
            return dict(row)

    def pending_memories(self, limit=10, completed_only=False):
        with sqlite3.connect(self.db_path) as conn:
            condition = " WHERE NOT EXISTS(SELECT 1 FROM messages m WHERE m.id=memory_outbox.message_id AND m.role='user') OR EXISTS(SELECT 1 FROM messages m JOIN messages a ON a.session_id=m.session_id AND a.role='assistant' AND a.id>m.id WHERE m.id=memory_outbox.message_id)" if completed_only else ''
            rows = conn.execute('SELECT message_id, generation FROM memory_outbox'+condition+' ORDER BY message_id LIMIT ?', (limit,)).fetchall()
        return [(message_id, generation, self.memory_source(message_id)) for message_id, generation in rows]

    def acknowledge_memory(self, message_id, generation):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute('DELETE FROM memory_outbox WHERE message_id = ? AND generation = ?', (message_id, generation))

    def pending_memory_count(self):
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute('SELECT COUNT(*) FROM memory_outbox').fetchone()[0]

    def create_session(self, session_id: str, user_id: int):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO session_owners (session_id, user_id) VALUES (?, ?)",
                (session_id, user_id),
            )

    def user_owns_session(self, session_id: str, user_id: int) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM session_owners WHERE session_id = ? AND user_id = ?",
                (session_id, user_id),
            ).fetchone()
        return row is not None

    def _add_message_user(self, session_id: str, role: str, content: str, emotion: str, wav_path: str):
        """通用插入消息方法"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''INSERT INTO messages (session_id, role, content, emotion, wav_path) VALUES (?, ?, ?, ?, ?)''', (session_id, role, content, emotion, wav_path))
            self._queue_emotion(conn, cursor.lastrowid)
            self._queue_memory(conn, cursor.lastrowid)
            conn.commit()
            return cursor.lastrowid

    def _add_message_assistant(self, session_id: str, role: str, content: str, wav_path: str):
        """通用插入消息方法"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('''INSERT INTO messages (session_id, role, content, wav_path) VALUES (?, ?, ?, ?)''', (session_id, role, content, wav_path))
            self._queue_emotion(conn, cursor.lastrowid)
            conn.commit()
            return cursor.lastrowid

    def add_user_message(self, session_id: str, text: str, emotion: str, user_wav_path: str):
        msg_id = self._add_message_user(session_id, "user", text, emotion, user_wav_path)
        return msg_id

    def add_assistant_message(self, session_id: str, text: str, assistant_wav_path: str):
        msg_id = self._add_message_assistant(session_id, "assistant", text, assistant_wav_path)
        return msg_id

    def update_session_emotion(self, id: str, emotion: str):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE messages SET emotion = ? WHERE id = ?",(emotion, id))
            self._queue_emotion(conn, id)
            conn.commit()

    def rollback_last_user_message(self, session_id: str):
        """如果 API 调用失败，回滚最后一次用户提问"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            # 获取该 session 的最后一条记录
            cursor.execute('''SELECT id, role FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 1''', (session_id,))
            row = cursor.fetchone()
            
            # 如果存在且最后一条是用户发出的，则删除
            if row and row[1] == "user":
                self._queue_emotion(conn, row[0])
                self._queue_memory(conn, row[0])
                cursor.execute('DELETE FROM messages WHERE id = ?', (row[0],))
                conn.commit()

    def get_messages(self, session_id: str, is_show=False) -> List[Dict[str, str]]:
        """获取完整对话记录用于 API 请求"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            if is_show:
                cursor.execute('''SELECT role, content, emotion, text_emotion, wav_path, created_at FROM messages WHERE session_id = ? ORDER BY id ASC ''', (session_id,))
            else:
                cursor.execute('''SELECT role, content FROM (SELECT id, role, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?) ORDER BY id ASC''', (session_id, self.max_history))
            rows = cursor.fetchall()
            
        messages = []
        if is_show:
            for role, content, emotion, text_emotion, wav_path, created_at in rows:
                messages.append({"role": role, "content": content, "emotion": emotion, "text_emotion":text_emotion, "wav_path": wav_path, "created_at": created_at})
        else:
            for role, content in rows:
                messages.append({"role": role, "content": content})
            
        return messages
    
    def get_all_sessions(self, user_id: int) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            # 通过 JOIN 获取每个 session 的最后一条用户消息
            cursor.execute('''
                SELECT m.session_id, m.content, m.created_at
                FROM messages m
                JOIN session_owners so ON so.session_id = m.session_id AND so.user_id = ?
                INNER JOIN (
                    SELECT session_id, MAX(created_at) AS max_time
                    FROM messages
                    WHERE role = 'user'
                    GROUP BY session_id
                ) t ON m.session_id = t.session_id 
                AND m.created_at = t.max_time 
                AND m.role = 'user'
                ORDER BY m.created_at DESC
            ''', (user_id,))
            rows = cursor.fetchall()
        return [
            {"session_id": row[0], "last_user_message": row[1], "timestamp": row[2]}
            for row in rows
        ]
        
    def delete_sessions(self, session_ids: Union[str, List[str]], user_id: int):
        if isinstance(session_ids, str):
            session_ids = [session_ids]

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            for sid in session_ids:
                owner = cursor.execute(
                    "SELECT 1 FROM session_owners WHERE session_id = ? AND user_id = ?",
                    (sid, user_id),
                ).fetchone()
                if not owner:
                    continue
                for (message_id,) in cursor.execute('SELECT id FROM messages WHERE session_id = ?', (sid,)).fetchall():
                    self._queue_emotion(conn, message_id)
                    self._queue_memory(conn, message_id)
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='companion_turns'").fetchone():
                    conn.execute('DELETE FROM companion_feedback WHERE message_id IN (SELECT id FROM messages WHERE session_id=?)',(sid,))
                    conn.execute('DELETE FROM companion_preferences WHERE source_id IN (SELECT id FROM messages WHERE session_id=?)',(sid,))
                    conn.execute('DELETE FROM companion_turns WHERE session_id=?',(sid,))
                # 1. 删除数据库记录
                cursor.execute("DELETE FROM messages WHERE session_id = ?", (sid,))
                cursor.execute("DELETE FROM session_owners WHERE session_id = ?", (sid,))
                # 2. 删除音频文件夹
                session_dir = os.path.join(self.base_wav_dir, sid)
                if os.path.isdir(session_dir):
                    try:
                        shutil.rmtree(session_dir, ignore_errors=False)  # 捕获错误
                    except OSError as e:
                        # 可根据项目需要记录日志或继续
                        print(f"删除文件夹 {session_dir} 失败: {e}")
            conn.commit()

    def delete_user_sessions(self, user_id: int):
        with sqlite3.connect(self.db_path) as conn:
            session_ids = [
                row[0] for row in conn.execute(
                    "SELECT session_id FROM session_owners WHERE user_id = ?", (user_id,)
                ).fetchall()
            ]
        self.delete_sessions(session_ids, user_id)
