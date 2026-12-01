"""Administrator-managed family groups and derived parent/child access."""
import sqlite3
from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from companion.service import TZ
from datetime import datetime

class Member(BaseModel):
    user_id:int=Field(...,gt=0)
    relationship:str=Field('',max_length=20)
class GroupInput(BaseModel):
    name:str=Field(...,min_length=1,max_length=60)
    members:list[Member]=Field(...,min_length=1,max_length=30)

class FamilyGroups:
    def __init__(self,family):
        self.family=family
        with family.connect() as c:
            c.executescript('CREATE TABLE IF NOT EXISTS family_groups(id INTEGER PRIMARY KEY,name TEXT NOT NULL); CREATE TABLE IF NOT EXISTS family_members(user_id INTEGER PRIMARY KEY,group_id INTEGER NOT NULL,relationship TEXT NOT NULL DEFAULT ""); CREATE TABLE IF NOT EXISTS family_group_migrations(name TEXT PRIMARY KEY);')
            c.execute('CREATE TABLE IF NOT EXISTS family_binding_ids(id INTEGER PRIMARY KEY AUTOINCREMENT)')
            c.execute('INSERT OR IGNORE INTO family_binding_ids(id) SELECT id FROM family_bindings')
            if not c.execute("SELECT 1 FROM family_group_migrations WHERE name='legacy_v1'").fetchone():
                edges=c.execute('SELECT parent_id,child_id FROM family_bindings').fetchall();components=[]
                for a,b in edges:
                    combined={a,b};remaining=[]
                    for comp in components:
                        if comp&combined:combined|=comp
                        else:remaining.append(comp)
                    components=remaining+[combined]
                for comp in components:
                    parent=c.execute("SELECT coalesce(nullif(display_name,''),username) FROM users WHERE id IN ("+','.join('?' for _ in comp)+") AND account_type='parent' ORDER BY id LIMIT 1",tuple(comp)).fetchone()
                    if not parent:continue
                    gid=c.execute('INSERT INTO family_groups(name) VALUES(?)',(parent[0]+'一家',)).lastrowid
                    for uid in comp:c.execute('INSERT OR IGNORE INTO family_members(user_id,group_id) VALUES(?,?)',(uid,gid))
                c.execute("INSERT INTO family_group_migrations VALUES('legacy_v1')")
    def list(self):
        with self.family.connect() as c:
            groups=[dict(r) for r in c.execute('SELECT * FROM family_groups ORDER BY id')]
            for g in groups:g['members']=[dict(r) for r in c.execute('SELECT m.user_id,m.relationship,COALESCE(NULLIF(u.display_name,\'\'),u.username) AS username,u.display_name,u.account_type FROM family_members m JOIN users u ON u.id=m.user_id WHERE m.group_id=? ORDER BY u.account_type DESC,u.id',(g['id'],))]
            return groups
    def save(self,payload,gid=None):
        name=payload.name.strip();ids=[m.user_id for m in payload.members]
        if not name or len(set(ids))!=len(ids):raise ValueError('家庭名称不能为空，成员不能重复')
        with self.family.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if gid is not None and not c.execute('SELECT 1 FROM family_groups WHERE id=?',(gid,)).fetchone():raise LookupError('家庭不存在')
            parents=[];children=[]
            for member in payload.members:
                u=c.execute('SELECT account_type,is_admin FROM users WHERE id=?',(member.user_id,)).fetchone()
                if not u or u['is_admin']:raise ValueError('请选择有效的陪伴或家属账户')
                existing=c.execute('SELECT group_id FROM family_members WHERE user_id=?',(member.user_id,)).fetchone()
                if existing and existing[0]!=gid:raise ValueError('该账户已属于其他家庭，请先从原家庭移除')
                (parents if u['account_type']=='parent' else children).append(member.user_id)
            if not parents:raise ValueError('每个家庭至少包含一位陪伴用户')
            if gid is None:gid=c.execute('INSERT INTO family_groups(name) VALUES(?)',(name,)).lastrowid
            else:c.execute('UPDATE family_groups SET name=? WHERE id=?',(name,gid))
            old=[r[0] for r in c.execute('SELECT user_id FROM family_members WHERE group_id=?',(gid,))]
            all_ids=list(set(old+ids));marks=','.join('?' for _ in all_ids)
            previous={(r['parent_id'],r['child_id']):(r['id'],r['remark']) for r in c.execute('SELECT id,parent_id,child_id,remark FROM family_bindings')}
            c.execute('INSERT OR IGNORE INTO family_binding_ids(id) SELECT id FROM family_bindings')
            c.execute(f'DELETE FROM family_bindings WHERE parent_id IN ({marks}) OR child_id IN ({marks})',(*all_ids,*all_ids))
            c.execute('DELETE FROM family_members WHERE group_id=?',(gid,))
            for member in payload.members:c.execute('INSERT INTO family_members VALUES(?,?,?)',(member.user_id,gid,member.relationship.strip()))
            for parent in parents:
                for child in children:
                    old_pair=previous.get((parent,child))
                    binding_id=old_pair[0] if old_pair else c.execute('INSERT INTO family_binding_ids DEFAULT VALUES').lastrowid
                    c.execute('INSERT INTO family_bindings(id,parent_id,child_id,share_events,share_reports,created_at,remark) VALUES(?,?,?,1,1,?,?)',(binding_id,parent,child,datetime.now(TZ).isoformat(),old_pair[1] if old_pair else ''))
            c.execute('DELETE FROM family_contacts WHERE binding_id NOT IN (SELECT id FROM family_bindings)')
        return gid
    def delete(self,gid):
        with self.family.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM family_groups WHERE id=?',(gid,)).fetchone():raise LookupError('家庭不存在')
            ids=[r[0] for r in c.execute('SELECT user_id FROM family_members WHERE group_id=?',(gid,))]
            for uid in ids:c.execute('DELETE FROM family_bindings WHERE parent_id=? OR child_id=?',(uid,uid))
            c.execute('DELETE FROM family_members WHERE group_id=?',(gid,));c.execute('DELETE FROM family_groups WHERE id=?',(gid,))
            c.execute('DELETE FROM family_contacts WHERE binding_id NOT IN (SELECT id FROM family_bindings)')

def create_groups_router(groups,deps):
    router=APIRouter(prefix='/admin/families',tags=['家庭管理'],dependencies=[Depends(deps.require_admin)])
    @router.get('')
    async def listing():return {'families':groups.list()}
    async def save(payload,gid=None):
        try:return {'id':groups.save(payload,gid),'message':'家庭已保存'}
        except LookupError as e:raise HTTPException(404,str(e)) from e
        except (ValueError,sqlite3.IntegrityError) as e:raise HTTPException(400,str(e)) from e
    @router.post('')
    async def create(payload:GroupInput):return await save(payload)
    @router.put('/{gid}')
    async def update(gid:int,payload:GroupInput):return await save(payload,gid)
    @router.delete('/{gid}')
    async def delete(gid:int):
        try:groups.delete(gid)
        except LookupError as e:raise HTTPException(404,str(e)) from e
        return {'message':'家庭已删除，用户账户与聊天记录保留'}
    return router
