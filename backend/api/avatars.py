"""Local per-account avatars. Only the signed-in account may change its image."""
import asyncio
import io
import os
from pathlib import Path
import re
import sqlite3
import tempfile

from fastapi import APIRouter,Depends,File,HTTPException,UploadFile
from fastapi.responses import FileResponse,Response
from PIL import Image,ImageOps,UnidentifiedImageError

DEFAULT_AVATAR='''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><rect width="128" height="128" rx="64" fill="#edf3ff"/><circle cx="64" cy="47" r="22" fill="#8399bf"/><path d="M22 116c0-29 19-43 42-43s42 14 42 43" fill="#8399bf"/></svg>'''
MAX_BYTES=5*1024*1024

def normalize_avatar(data):
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in ('PNG','JPEG','WEBP') or image.width*image.height>16000000:raise ValueError()
            image.load()
            image=ImageOps.fit(ImageOps.exif_transpose(image).convert('RGBA'),(256,256))
            image.info.clear()
            output=io.BytesIO();image.save(output,format='PNG');return output.getvalue()
    except (UnidentifiedImageError,OSError,ValueError,Image.DecompressionBombError) as exc:
        raise ValueError('请选择有效的 JPG、PNG 或 WebP 图片（不超过1600万像素）') from exc


def create_avatar_router(auth,dependencies):
    root=Path(auth.db_path).resolve().parent/'avatars';root.mkdir(mode=0o755,parents=True,exist_ok=True)
    router=APIRouter(prefix='/auth',tags=['头像'])
    def own_number(user):
        # Derive the destination from the authenticated user, never from form fields.
        with sqlite3.connect(auth.db_path) as c:row=c.execute('SELECT account_number FROM users WHERE id=?',(user['id'],)).fetchone()
        if not row:raise HTTPException(401,'登录已失效')
        return row[0]
    @router.get('/avatar/{number}')
    async def avatar(number:str):
        headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}
        if re.fullmatch(r'[0-9]{10}',number):
            path=root/(number+'.png')
            with sqlite3.connect(auth.db_path) as c:exists=c.execute('SELECT 1 FROM users WHERE account_number=?',(number,)).fetchone()
            if exists and path.is_file():return FileResponse(path,media_type='image/png',headers=headers)
        return Response(DEFAULT_AVATAR,media_type='image/svg+xml',headers=headers)
    @router.put('/me/avatar')
    async def upload(avatar:UploadFile=File(...),user=Depends(dependencies.get_current_user)):
        data=await avatar.read(MAX_BYTES+1)
        if len(data)>MAX_BYTES:raise HTTPException(413,'头像图片不能超过5MB')
        try:result=await asyncio.to_thread(normalize_avatar,data)
        except ValueError as exc:raise HTTPException(400,str(exc)) from exc
        number=own_number(user)
        with tempfile.NamedTemporaryFile(dir=root,suffix='.tmp',delete=False) as f:
            temp=Path(f.name);f.write(result)
        try:os.chmod(temp,0o644);temp.replace(root/(number+'.png'))
        finally:temp.unlink(missing_ok=True)
        return {'avatar_url':'/auth/avatar/'+number,'message':'头像已更新'}
    @router.delete('/me/avatar')
    async def remove(user=Depends(dependencies.get_current_user)):
        number=own_number(user);(root/(number+'.png')).unlink(missing_ok=True)
        return {'avatar_url':'/auth/avatar/'+number,'message':'已恢复默认头像'}
    return router
