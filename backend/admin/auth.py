import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta
from typing import Optional


class AuthManager:
    MIN_USERNAME_LENGTH = 3
    MIN_PASSWORD_LENGTH = 6

    def __init__(self, db_path: str, iterations: int = 210_000, token_expire_minutes: int = 5, redis_client=None, key_prefix: str = "xiaoyi:auth:"):
        self.redis = redis_client
        self.key_prefix = key_prefix
        self.db_path = db_path
        self.iterations = iterations
        self.token_expire_minutes = token_expire_minutes
        self._init_db()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT (datetime('now', 'localtime'))
                );
                CREATE TABLE IF NOT EXISTS auth_tokens (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT (datetime('now', 'localtime')),
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_auth_tokens_user_id ON auth_tokens(user_id);
            ''')
            user_columns = {
                row['name'] for row in conn.execute('PRAGMA table_info(users)').fetchall()
            }
            if 'display_name' not in user_columns:
                conn.execute("ALTER TABLE users ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
            if 'account_number' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN account_number TEXT')
            conn.execute('CREATE UNIQUE INDEX IF NOT EXISTS idx_users_account_number ON users(account_number)')
            for row in conn.execute("SELECT id FROM users WHERE account_number IS NULL").fetchall():
                conn.execute('UPDATE users SET account_number=? WHERE id=?',(self._new_account(conn),row[0]))
            conn.execute("UPDATE users SET display_name=username WHERE trim(display_name)=''")
            conn.execute("CREATE TRIGGER IF NOT EXISTS account_number_immutable BEFORE UPDATE OF account_number ON users WHEN OLD.account_number IS NOT NULL AND NEW.account_number IS NOT OLD.account_number BEGIN SELECT RAISE(ABORT,'account number is immutable'); END")
            conn.execute("CREATE TRIGGER IF NOT EXISTS account_number_format BEFORE INSERT ON users WHEN NEW.account_number IS NULL OR length(NEW.account_number)!=10 OR NEW.account_number GLOB '*[^0-9]*' BEGIN SELECT RAISE(ABORT,'invalid account number'); END")
            if 'account_type' not in user_columns:
                conn.execute("ALTER TABLE users ADD COLUMN account_type TEXT NOT NULL DEFAULT 'parent'")
            if 'token_version' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 0')
            if 'last_login_at' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN last_login_at TIMESTAMP')
            if 'is_admin' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0')
            if 'must_change_password' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN must_change_password INTEGER NOT NULL DEFAULT 0')
            if 'role_type' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN role_type TEXT')
            if 'emotion_prompt_type' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN emotion_prompt_type TEXT')
            if 'voice_prompt_id' not in user_columns:
                conn.execute('ALTER TABLE users ADD COLUMN voice_prompt_id INTEGER')
            if not conn.execute('SELECT 1 FROM users WHERE is_admin = 1 LIMIT 1').fetchone():
                first_user = conn.execute('SELECT id FROM users ORDER BY id LIMIT 1').fetchone()
                if first_user:
                    conn.execute('UPDATE users SET is_admin = 1 WHERE id = ?', (first_user['id'],))

    def _hash_password(self, password: str, salt: bytes) -> str:
        value = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, self.iterations)
        return value.hex()

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(token.encode('utf-8')).hexdigest()

    @staticmethod
    def _new_account(conn):
        for _ in range(100):
            number=str(secrets.randbelow(9000000000)+1000000000)
            if not conn.execute('SELECT 1 FROM users WHERE account_number=?',(number,)).fetchone():return number
        raise RuntimeError('账号生成失败，请重试')

    @staticmethod
    def _public(row):
        if row is None:return None
        result=dict(row);result['username']=result.get('display_name') or result['username'];return result

    def register(self, username: str, password: str, account_type: str = 'parent') -> dict:
        if account_type not in ('parent', 'family'):
            raise ValueError('无效的账户用途')
        username = username.strip()
        salt = os.urandom(16)
        password_hash = self._hash_password(password, salt)
        try:
            with self._connect() as conn:
                number=self._new_account(conn)
                stored_name=username if not conn.execute('SELECT 1 FROM users WHERE username=?',(username,)).fetchone() else 'user_'+secrets.token_hex(12)
                cursor=conn.execute('INSERT INTO users(username,display_name,account_number,password_hash,salt,account_type) VALUES(?,?,?,?,?,?)',(stored_name,username,number,password_hash,salt.hex(),account_type))
                return {'id':cursor.lastrowid,'username':username,'display_name':username,'account_number':number,'account_type':account_type}
        except sqlite3.IntegrityError as exc:
            raise ValueError('用户名已存在') from exc

    def ensure_system_admin(self) -> dict:
        """确保系统有且仅需数据库标记的管理员；全新数据库生成一次性初始密码。"""
        with self._connect() as conn:
            row = conn.execute('SELECT id, username, account_number FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1').fetchone()
            if row:
                return {'id': row['id'], 'username': row['username'], 'account_number':row['account_number'], 'created': False}
            username = 'admin'
            password = secrets.token_urlsafe(12)
            salt = os.urandom(16)
            cursor = conn.execute(
                '''INSERT INTO users (username, password_hash, salt, is_admin, must_change_password,account_number,display_name)
                   VALUES (?, ?, ?, 1, 1,?,?)''',
                (username, self._hash_password(password, salt), salt.hex(),self._new_account(conn),username),
            )
            return {
                'id': cursor.lastrowid, 'username': username,
                'initial_password': password, 'account_number':conn.execute('SELECT account_number FROM users WHERE id=?',(cursor.lastrowid,)).fetchone()[0], 'created': True,
            }

    def list_users(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute('''
                SELECT id, username, display_name, account_number, created_at, last_login_at, account_type, role_type, emotion_prompt_type, voice_prompt_id
                FROM users
                WHERE is_admin = 0
                ORDER BY created_at DESC, id DESC
            ''').fetchall()
        return [self._public(row) for row in rows]

    def get_user(self, user_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                'SELECT id, username, display_name, account_number, created_at, last_login_at, account_type, role_type, emotion_prompt_type, voice_prompt_id, is_admin, must_change_password FROM users WHERE id = ?', (user_id,)
            ).fetchone()
        return self._public(row)

    def update_user(self, user_id: int, username: Optional[str] = None, password: Optional[str] = None, account_type: Optional[str] = None) -> Optional[dict]:
        with self._connect() as conn:
            user = conn.execute(
                'SELECT id, username, display_name, account_number, created_at, last_login_at, account_type, role_type, emotion_prompt_type, voice_prompt_id, is_admin, must_change_password FROM users WHERE id = ?', (user_id,)
            ).fetchone()
            if not user:
                return None
            try:
                if account_type is not None:
                    if account_type not in ('parent', 'family') or user['is_admin']:
                        raise ValueError('无效的账户用途')
                    if account_type != user['account_type']:
                        conn.execute('UPDATE users SET account_type=?,token_version=token_version+1 WHERE id=?', (account_type,user_id))
                        conn.execute('DELETE FROM auth_tokens WHERE user_id=?',(user_id,))
                        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_members'").fetchone():
                            conn.execute('DELETE FROM family_members WHERE user_id=?',(user_id,))
                        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_bindings'").fetchone():
                            conn.execute('DELETE FROM family_bindings WHERE parent_id=? OR child_id=?',(user_id,user_id))
                            conn.execute('DELETE FROM family_invites WHERE parent_id=?',(user_id,))
                        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_contacts'").fetchone():
                            conn.execute('DELETE FROM family_contacts WHERE parent_id=? OR child_id=?',(user_id,user_id))
                if username is not None:
                    conn.execute('UPDATE users SET display_name = ? WHERE id = ?', (username.strip(), user_id))
                if password is not None:
                    salt = os.urandom(16)
                    conn.execute(
                        'UPDATE users SET password_hash = ?, salt = ? WHERE id = ?',
                        (self._hash_password(password, salt), salt.hex(), user_id),
                    )
                    conn.execute('DELETE FROM auth_tokens WHERE user_id = ?', (user_id,))
                    conn.execute('UPDATE users SET must_change_password = 0, token_version = token_version + 1 WHERE id = ?', (user_id,))
            except sqlite3.IntegrityError as exc:
                raise ValueError('用户名已存在') from exc
            updated = conn.execute(
                'SELECT id, username, display_name, account_number, created_at, last_login_at, account_type, role_type, emotion_prompt_type, voice_prompt_id, is_admin, must_change_password FROM users WHERE id = ?', (user_id,)
            ).fetchone()
            return self._public(updated)

    def delete_user(self, user_id: int) -> bool:
        with self._connect() as conn:
            avatar_account=conn.execute('SELECT account_number FROM users WHERE id=?',(user_id,)).fetchone()
            conn.execute('DELETE FROM auth_tokens WHERE user_id = ?', (user_id,))
            for table in ('companion_turns','companion_preferences','companion_feedback','family_snapshots','family_snapshot_history','person_profiles','person_profile_revisions','user_emotion_state'):
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone():
                    conn.execute(f'DELETE FROM {table} WHERE user_id=?',(user_id,))
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_bindings'").fetchone():
                conn.execute('DELETE FROM family_bindings WHERE parent_id=? OR child_id=?',(user_id,user_id))
                conn.execute('DELETE FROM family_invites WHERE parent_id=?',(user_id,))
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_contacts'").fetchone():
                conn.execute('DELETE FROM family_contacts WHERE parent_id=? OR child_id=?',(user_id,user_id))
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='family_members'").fetchone():
                conn.execute('DELETE FROM family_members WHERE user_id=?',(user_id,))
            cursor = conn.execute('DELETE FROM users WHERE id = ?', (user_id,))
            deleted=cursor.rowcount>0
        if deleted and avatar_account:
            from pathlib import Path
            try:(Path(self.db_path).resolve().parent/'avatars'/(avatar_account[0]+'.png')).unlink(missing_ok=True)
            except OSError:pass
        return deleted

    def login(self, username: str, password: str, strict_account: bool = False) -> Optional[dict]:
        with self._connect() as conn:
            user = conn.execute(
                'SELECT id, username, display_name, account_number, password_hash, salt, account_type, role_type, is_admin, must_change_password, token_version FROM users WHERE '+('account_number' if strict_account else 'username')+' = ?',
                (username.strip(),),
            ).fetchone()
            if not user:
                return None
            candidate = self._hash_password(password, bytes.fromhex(user['salt']))
            if not hmac.compare_digest(candidate, user['password_hash']):
                return None

            conn.execute(
                "UPDATE users SET last_login_at = datetime('now', 'localtime') WHERE id = ?",
                (user['id'],),
            )
            token = secrets.token_urlsafe(32)
            if self.redis is not None:
                self.redis.set(
                    self.key_prefix + self._hash_token(token),
                    json.dumps({"user_id": user['id'], "version": user['token_version']}),
                    ex=self.token_expire_minutes * 60,
                )
            else:
                # SQLite mode is retained for isolated tests and explicit legacy callers.
                expires_at = datetime.utcnow() + timedelta(minutes=self.token_expire_minutes)
                conn.execute('DELETE FROM auth_tokens WHERE expires_at <= ?', (datetime.utcnow().isoformat(),))
                conn.execute(
                    'INSERT INTO auth_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)',
                    (self._hash_token(token), user['id'], expires_at.isoformat()),
                )
            return {
                'access_token': token,
                'token_type': 'bearer',
                'expires_in': self.token_expire_minutes * 60,
                'user': {
                    'id': user['id'], 'username': user['display_name'] or user['username'], 'account_number':user['account_number'], 'display_name':user['display_name'], 'account_type': user['account_type'], 'role_type': user['role_type'],
                    'is_admin': bool(user['is_admin']),
                    'must_change_password': bool(user['must_change_password']),
                },
            }

    def authenticate(self, token: str, refresh: bool = True) -> Optional[dict]:
        if self.redis is not None:
            key = self.key_prefix + self._hash_token(token)
            value = self.redis.getex(key, ex=self.token_expire_minutes * 60) if refresh else self.redis.get(key)
            if value is None:
                return None
            try:
                session = json.loads(value)
                with self._connect() as conn:
                    row = conn.execute(
                        'SELECT id, username, display_name, account_number, account_type, role_type, is_admin, must_change_password, token_version FROM users WHERE id = ?',
                        (session['user_id'],),
                    ).fetchone()
                if not row or row['token_version'] != session['version']:
                    self.redis.delete(key)
                    return None
            except (ValueError, KeyError, TypeError):
                self.redis.delete(key)
                return None
            return {
                'id': row['id'], 'username': row['display_name'] or row['username'], 'account_number':row['account_number'], 'display_name':row['display_name'], 'account_type': row['account_type'], 'role_type': row['role_type'],
                'is_admin': bool(row['is_admin']),
                'must_change_password': bool(row['must_change_password']),
            }
        with self._connect() as conn:
            row = conn.execute('''
                SELECT u.id, u.username, u.display_name, u.account_number, u.account_type, u.role_type, u.is_admin, u.must_change_password, t.expires_at
                FROM auth_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = ?
            ''', (self._hash_token(token),)).fetchone()
            if not row or datetime.fromisoformat(row['expires_at']) <= datetime.utcnow():
                return None
            # 滑动有效期：用户持续操作并产生请求时，从当前时间重新计算过期时间。
            new_expires_at = datetime.utcnow() + timedelta(minutes=self.token_expire_minutes)
            if refresh:
                conn.execute(
                    'UPDATE auth_tokens SET expires_at = ? WHERE token_hash = ?',
                    (new_expires_at.isoformat(), self._hash_token(token)),
                )
            return {
                'id': row['id'], 'username': row['display_name'] or row['username'], 'account_number':row['account_number'], 'display_name':row['display_name'], 'account_type': row['account_type'], 'role_type': row['role_type'],
                'is_admin': bool(row['is_admin']),
                'must_change_password': bool(row['must_change_password']),
            }

    def change_password(self, user_id: int, current_password: str, new_password: str):
        if not self.MIN_PASSWORD_LENGTH <= len(new_password) <= 128:
            raise ValueError('新密码需要6至128个字符')
        if current_password == new_password:
            raise ValueError('新密码不能与原密码相同')
        with self._connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            user = conn.execute('SELECT password_hash,salt FROM users WHERE id=?', (user_id,)).fetchone()
            if not user:
                raise LookupError('用户不存在')
            candidate = self._hash_password(current_password, bytes.fromhex(user['salt']))
            if not hmac.compare_digest(candidate, user['password_hash']):
                raise ValueError('原密码不正确')
            salt = os.urandom(16)
            conn.execute('UPDATE users SET password_hash=?,salt=?,must_change_password=0,token_version=token_version+1 WHERE id=?',
                         (self._hash_password(new_password, salt), salt.hex(), user_id))
            conn.execute('DELETE FROM auth_tokens WHERE user_id=?', (user_id,))

    def update_display_name(self, user_id, display_name):
        display_name=display_name.strip()
        if not display_name or len(display_name)>40 or any(ord(c)<32 for c in display_name):raise ValueError('昵称最多40个字符，不包含换行或控制字符')
        with self._connect() as conn:
            if not conn.execute('UPDATE users SET display_name=? WHERE id=?',(display_name,user_id)).rowcount:raise LookupError('用户不存在')
        return display_name

    def logout(self, token: str):
        if self.redis is not None:
            self.redis.delete(self.key_prefix + self._hash_token(token))
            return
        with self._connect() as conn:
            conn.execute('DELETE FROM auth_tokens WHERE token_hash = ?', (self._hash_token(token),))
