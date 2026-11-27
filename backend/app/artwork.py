"""Generate a fully owned static social asset (not a photorealistic scene)."""
from pathlib import Path
from uuid import uuid4
from PIL import Image,ImageDraw,ImageFont
from .config import settings

def _font(sz,bold=True):
 path='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
 try:return ImageFont.truetype(path,sz)
 except OSError:return ImageFont.load_default()

def _wrapped(draw,text,font,max_width,max_lines=7):
 words=text.split();lines=[];cur=''
 for w in words:
  t=(cur+' '+w).strip()
  if draw.textbbox((0,0),t,font=font)[2]<=max_width:cur=t
  else:
   if cur:lines.append(cur)
   cur=w
 if cur:lines.append(cur)
 if len(lines)>max_lines:lines=lines[:max_lines];lines[-1]=lines[-1][:max(0,len(lines[-1])-3)]+'...'
 return lines

def render_post(headline,body,cta,channel='linkedin'):
 w,h=1080,1350
 im=Image.new('RGB',(w,h)); px=im.load()
 for y in range(h):
  for x in range(w):
   tx=x/w;ty=y/h;glow=max(0,1-((tx-.85)**2*2+(ty-.22)**2*3))
   px[x,y]=(min(255,int(12+40*glow+15*ty)),min(255,int(18+25*glow+10*ty)),min(255,int(42+66*glow+34*ty)))
 d=ImageDraw.Draw(im,'RGBA')
 for i in range(12):
  yy=100+i*95;d.line([(85,yy),(995,yy)],fill=(190,181,255,14),width=1)
 for i in range(10):
  xx=85+i*100;d.line([(xx,100),(xx,1210)],fill=(190,181,255,10),width=1)
 d.rounded_rectangle((78,82,175,179),radius=27,fill=(159,146,255,255))
 d.text((108,93),'C',font=_font(65),fill='white')
 d.text((200,94),'CORIVA',font=_font(53),fill=(242,245,255,255))
 d.text((202,154),'PERÚ • TECNOLOGÍA E IA',font=_font(17,False),fill=(181,197,230,255))
 d.rounded_rectangle((80,260,382,318),radius=28,fill=(41,56,80,255))
 d.text((112,276),'SOLUCIONES B2B',font=_font(22),fill=(103,230,203,255))
 title=(headline or 'Convierte procesos en resultados')[:230]
 fs=72
 while fs>=44:
  lines=_wrapped(d,title,_font(fs),910,6)
  if len(lines)*int(fs*1.3)<520:break
  fs-=4
 pos=370
 for line in lines:
  d.text((78,pos),line,font=_font(fs),fill=(249,250,255,255),stroke_width=0)
  pos+=int(fs*1.26)
 pos=max(780,pos+30)
 content=_wrapped(d,body[:600],_font(27,False),910,6)
 for line in content:
  d.text((84,pos),line,font=_font(27,False),fill=(188,206,228,255));pos+=42
 d.rounded_rectangle((80,1090,990,1190),radius=22,fill=(163,150,255,255))
 label=(cta or 'Conversemos sobre tu negocio')[:55]
 labfont=_font(29)
 while d.textbbox((0,0),label,font=labfont)[2]>800:
  label=label[:-2]
 bbox=d.textbbox((0,0),label,font=labfont)
 d.text(((w-(bbox[2]-bbox[0]))/2,1120),label,font=labfont,fill=(12,16,44,255))
 d.text((83,1265),'CORIVA · Datos, software y automatización',font=_font(19,False),fill=(146,162,197,255))
 root=Path(settings().media_dir);root.mkdir(parents=True,exist_ok=True)
 name='creativo_'+uuid4().hex+'.png';im.save(root/name,optimize=True)
 return name
