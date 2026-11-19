"""Draw two frozen charts through the marked close. All geometry uses observed prices."""
from pathlib import Path
from datetime import datetime, timezone
from statistics import mean
import json
from PIL import Image, ImageDraw, ImageFont
from sequence import HERE, STUDY, read_prices

im = Image.new("RGB", (1400, 565), "#f9faf7")
g = ImageDraw.Draw(im)
font_file = "/System/Library/Fonts/STHeiti Light.ttc"
def label(x, y, value, size=21, color="#182f37", anchor="la"):
    g.text((x,y),value,font=ImageFont.truetype(font_file,size),fill=color,anchor=anchor)
label(38, 19, "STR-V2-0010   /   两个真实标注框", 34)
label(40, 69, "浅黄色为原始标注范围。每幅图止于框末收盘。", 20)
for col, (sid,title,caption) in enumerate([
    ("S-0537","橡胶  ·  15 分钟  ·  空头","单根阴线：长上影，收盘接近最低点。"),
    ("S-0547","纸浆  ·  30 分钟  ·  空头","五根相对空头的顺序：顺、逆、顺、逆、顺。"),
]):
    s=json.loads((STUDY / "系统记录/samples" / (sid+".json")).read_bytes())
    b, times=read_prices(s)
    i,j = (times[s["entry_candles"][k]] for k in ("start_time","end_time"))
    start=j-16
    periods=(5,20)
    ma={p:[mean(z["close"] for z in b[k-p+1:k+1]) for k in range(start,j+1)] for p in periods}
    low=min(min(a["low"] for a in b[start:j+1]),min(map(min,ma.values())))
    high=max(max(a["high"] for a in b[start:j+1]),max(map(max,ma.values())))
    x0, x1=46+col*690,645+col*690
    top, bot=180,415
    dx=(x1-x0)/17
    def X(k): return x0+(k-start+.5)*dx
    def Y(price): return bot-(price-low)/(high-low)*(bot-top)
    label(x0,110,title,24)
    label(x0,145,"STR-V2-0010/"+sid,17,"#45606a")
    g.rectangle((X(i)-dx*.49,top-7,X(j)+dx*.49,bot+7),fill="#fff1c9")
    for frac in (0,.5,1):
        price=low+frac*(high-low); y=Y(price)
        g.line((x0,y,x1,y),fill="#dbe3df",width=1)
        label(x1+5,y,str(round(price)),13,"#4f6165","lm")
    for k in range(start,j+1):
        bar=b[k]; x=X(k)
        color="#b8493b" if bar["close"]>=bar["open"] else "#20765d"
        g.line((x,Y(bar["high"]),x,Y(bar["low"])),width=2,fill=color)
        a,z=sorted((Y(bar["close"]),Y(bar["open"])))
        g.rectangle((x-dx*.22,a,x+dx*.22,max(a+1,z)),fill=color)
    for p,color in zip(periods,("#2f65ac","#925e94")):
        g.line([(X(k),Y(ma[p][k-start])) for k in range(start,j+1)],fill=color,width=3)
    tm=datetime.fromtimestamp(b[j]["time"],timezone.utc)
    label(x0,429,"末根柱时间 "+tm.strftime("%Y-%m-%d %H:%M")+"（北京）",16,"#536770")
    label(x0,465,caption,21)
for x,color,legend in [(45,"#2f65ac","MA5"),(153,"#925e94","MA20"),(305,"#b8493b","阳线"),(430,"#20765d","阴线")]:
    g.line((x,530,x+28,530),fill=color,width=5)
    label(x+39,518,legend,18)
label(715,518,"数据来自各样本冻结的 OHLC，纵轴为原图价格。",18,"#536770")
im.save(HERE/"examples.png")
