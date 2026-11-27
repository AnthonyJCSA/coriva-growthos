"""Offline montage of uploaded footage. Does not fabricate people or copyrighted music."""
import os, shutil, subprocess, tempfile
from pathlib import Path
from uuid import uuid4
from .config import settings

class VideoError(Exception):pass

def render_clips(paths:list[str],headline:str='',audio_path:str|None=None)->str:
 if not shutil.which('ffmpeg'):raise VideoError('FFmpeg no está instalado')
 if not paths or len(paths)>8:raise VideoError('Debes seleccionar entre 1 y 8 clips reales')
 root=Path(settings().media_dir); root.mkdir(parents=True,exist_ok=True)
 output=root/('coriva_'+uuid4().hex+'.mp4')
 font='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
 try:
  with tempfile.TemporaryDirectory() as temp:
   processed=[]
   for i,path in enumerate(paths):
    if not Path(path).is_file():raise VideoError('Archivo de video inexistente')
    out=str(Path(temp)/(f'{i:02d}.mp4'))
    vf="scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps=30"
    # We use actual supplied footage; headline only on the first shot.
    if headline and i==0:
     text_file=Path(temp)/'title.txt'
     text_file.write_text(headline[:120],encoding='utf-8')
     if os.path.isfile(font):
      vf+=f",drawbox=x=0:y=1350:w=iw:h=220:color=black@0.6:t=fill,drawtext=fontfile={font}:textfile={str(text_file)}:fontcolor=white:fontsize=40:x=(w-text_w)/2:y=1425"
    cmd=['ffmpeg','-hide_banner','-loglevel','error','-y','-i',path,'-t','7','-vf',vf,'-an','-c:v','libx264','-preset','veryfast','-crf','24','-pix_fmt','yuv420p','-r','30',out]
    p=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
    if p.returncode: raise VideoError('FFmpeg no pudo procesar el clip: '+p.stderr[-300:])
    processed.append(out)
   concat=Path(temp)/'concat.txt'
   concat.write_text(''.join("file '"+Path(p).name+"'\n" for p in processed),encoding='utf-8')
   stitched=Path(temp)/'merged.mp4'
   p=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-f','concat','-safe','0','-i',str(concat),'-c','copy',str(stitched)],capture_output=True,text=True,timeout=180)
   if p.returncode:raise VideoError('Error al unir clips: '+p.stderr[-300:])
   if audio_path:
    if not Path(audio_path).is_file():raise VideoError('Audio no encontrado')
    p=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(stitched),'-i',audio_path,'-map','0:v:0','-map','1:a:0','-c:v','copy','-c:a','aac','-shortest',str(output)],capture_output=True,text=True,timeout=180)
    if p.returncode:raise VideoError('No se pudo integrar audio: '+p.stderr[-300:])
   else:shutil.copy2(stitched,output)
   return output.name
 except (subprocess.TimeoutExpired,OSError) as exc:
  output.unlink(missing_ok=True)
  raise VideoError(str(exc)) from exc
