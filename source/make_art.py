import pathlib, math, random
# Vendored from fine-print-v2/make_art.py (2026-12-16); only the output
# path changed: art is written to this tree's site/assets/ directly.
H=pathlib.Path(__file__).resolve().parent.parent; A=H/'site'/'assets'; A.mkdir(parents=True,exist_ok=True)
INK='#0B1026'; IND='#232A63'; TEAL='#12D6C5'; CYAN='#35B6FF'; CORAL='#FF6B5E'; AMBER='#FFC53D'; LAV='#C9CEFF'; PAPER='#F7F8FF'; PINK='#FF8FAB'
def save(n,s): (A/n).write_text(s)
def asterisk(x,y,r=60,c=CORAL,eyes=True,rot=0):
    arms=''
    for a in range(0,360,60):
        x2=x+r*math.cos(math.radians(a+rot)); y2=y+r*math.sin(math.radians(a+rot))
        arms+=f'<line x1="{x}" y1="{y}" x2="{x2:.0f}" y2="{y2:.0f}" stroke="{c}" stroke-width="{r*.34:.0f}" stroke-linecap="round"/>'
    e=''
    if eyes:
        e=f'''<circle cx="{x-r*.22}" cy="{y-r*.08}" r="{r*.17}" fill="white"/><circle cx="{x+r*.22}" cy="{y-r*.08}" r="{r*.17}" fill="white"/>
        <circle cx="{x-r*.18}" cy="{y-r*.05}" r="{r*.075}" fill="{INK}"/><circle cx="{x+r*.26}" cy="{y-r*.05}" r="{r*.075}" fill="{INK}"/>
        <path d="M {x-r*.18} {y+r*.22} Q {x} {y+r*.38} {x+r*.2} {y+r*.2}" stroke="{INK}" stroke-width="{max(3,r*.06)}" fill="none" stroke-linecap="round"/>'''
    return arms+e
def lines(x,y,w,n=9,gap=18,c='#B9C0E8',hi=()):
    s=''
    for i in range(n):
        ww=w*(.62+((i*37)%38)/100)
        if i in hi: s+=f'<rect x="{x-6}" y="{y+i*gap-7}" width="{ww+12}" height="15" rx="7" fill="{AMBER}" opacity=".9" transform="rotate(-1 {x} {y+i*gap})"/>'
        s+=f'<rect x="{x}" y="{y+i*gap}" width="{ww}" height="6" rx="3" fill="{c}"/>'
    return s
def doc(x,y,w=250,h=330,rot=0,hi=(3,6),c=PAPER):
    return f'''<g transform="rotate({rot} {x+w/2} {y+h/2})"><rect x="{x+10}" y="{y+14}" width="{w}" height="{h}" rx="22" fill="#05081A" opacity=".35"/>
    <rect x="{x}" y="{y}" width="{w}" height="{h}" rx="22" fill="{c}"/><circle cx="{x+34}" cy="{y+34}" r="13" fill="{TEAL}"/>
    <rect x="{x+58}" y="{y+27}" width="{w*.48}" height="13" rx="6" fill="{IND}"/>{lines(x+30,y+76,w-60,11,20,hi=hi)}</g>'''
def confetti(seed=1,w=800,h=560):
    r=random.Random(seed); s=''
    for i in range(38):
        x,y=r.randrange(w),r.randrange(h); c=[TEAL,AMBER,CORAL,CYAN,PINK][i%5]
        s+=f'<circle cx="{x}" cy="{y}" r="{r.randrange(3,8)}" fill="{c}" opacity=".8"/>' if i%3 else f'<rect x="{x}" y="{y}" width="16" height="6" rx="3" fill="{c}" transform="rotate({r.randrange(180)} {x} {y})" opacity=".85"/>'
    return s
def svg(body,w=800,h=560,bg='none'):
    b=f'<rect width="{w}" height="{h}" rx="36" fill="{bg}"/>' if bg!='none' else ''
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}">{b}{body}</svg>'
# Logo / favicon
logo=f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2B3478"/><stop offset="1" stop-color="#0B1026"/></linearGradient></defs>
<rect width="128" height="128" rx="30" fill="url(#g)"/><rect x="18" y="24" width="70" height="7" rx="3.5" fill="#8E99D8"/><rect x="18" y="42" width="88" height="7" rx="3.5" fill="#8E99D8"/>
<rect x="14" y="55" width="72" height="16" rx="8" fill="{AMBER}" transform="rotate(-3 50 63)"/><rect x="18" y="60" width="62" height="7" rx="3.5" fill="{INK}"/>
<rect x="18" y="82" width="52" height="7" rx="3.5" fill="#8E99D8"/><rect x="18" y="100" width="66" height="7" rx="3.5" fill="#5E69A8"/>{asterisk(88,78,31,CORAL,True,12)}</svg>'''
save('logo.svg',logo); save('favicon.svg',logo)
# Hero: mountain of policies, mascot with highlighter + magnifier
hero=svg(confetti(2)+doc(60,120,240,340,-9,(2,7))+doc(470,90,250,350,8,(4,8))+doc(270,60,270,380,-2,(3,4,9))+f'''
<circle cx="565" cy="350" r="105" fill="{CYAN}" opacity=".18"/><circle cx="565" cy="350" r="96" fill="none" stroke="{TEAL}" stroke-width="16"/>
<line x1="635" y1="425" x2="730" y2="515" stroke="{TEAL}" stroke-width="30" stroke-linecap="round"/>
<g transform="rotate(28 180 430)"><rect x="95" y="405" width="190" height="48" rx="14" fill="{AMBER}"/><path d="M285 405 h45 l28 24 -28 24 h-45z" fill="{CORAL}"/><rect x="120" y="405" width="22" height="48" fill="{INK}" opacity=".18"/></g>
{asterisk(405,365,92,CORAL,True,10)}
<g font-family="Arial,sans-serif" font-weight="900"><rect x="70" y="35" width="150" height="54" rx="27" fill="{TEAL}"/><text x="145" y="71" text-anchor="middle" font-size="26" fill="{INK}">§ 14.2(b)!</text>
<rect x="590" y="25" width="170" height="54" rx="27" fill="{AMBER}"/><text x="675" y="61" text-anchor="middle" font-size="24" fill="{INK}">wait… what?</text></g>''')
save('hero.svg',hero)
# Compare: podium bars characters
bars=''
for i,(x,h,c) in enumerate([(110,180,CORAL),(250,300,TEAL),(390,240,AMBER),(530,360,CYAN),(650,130,PINK)]):
    bars+=f'<rect x="{x}" y="{480-h}" width="92" height="{h}" rx="24" fill="{c}"/><circle cx="{x+32}" cy="{455-h}" r="9" fill="white"/><circle cx="{x+60}" cy="{455-h}" r="9" fill="white"/><circle cx="{x+34}" cy="{457-h}" r="4" fill="{INK}"/><circle cx="{x+62}" cy="{457-h}" r="4" fill="{INK}"/>'
save('compare.svg',svg(confetti(5)+bars+asterisk(575,72,48,CORAL)+f'<rect x="60" y="480" width="680" height="12" rx="6" fill="{LAV}"/>',bg=IND))
# Contradictions: two docs arguing
save('contradictions.svg',svg(confetti(8)+doc(70,100,260,360,-7,(3,))+doc(470,100,260,360,7,(5,))+f'''
<path d="M400 80 L350 230 h55 L365 390 L475 190 h-62 L455 80z" fill="{AMBER}" stroke="{INK}" stroke-width="6" stroke-linejoin="round"/>
<g font-family="Arial" font-weight="900" font-size="30"><rect x="65" y="35" width="180" height="58" rx="29" fill="{TEAL}"/><text x="155" y="74" text-anchor="middle" fill="{INK}">we never…</text>
<rect x="555" y="35" width="180" height="58" rx="29" fill="{CORAL}"/><text x="645" y="74" text-anchor="middle" fill="white">except…</text></g>{asterisk(400,485,52,CORAL)}''',bg=IND))
# Builder: blocks / wizard
blocks=''
cols=[TEAL,AMBER,CORAL,CYAN,PINK,LAV]
for i in range(6):
    x=90+(i%3)*150; y=360-(i//3)*115
    blocks+=f'<rect x="{x}" y="{y}" width="132" height="96" rx="20" fill="{cols[i]}"/><circle cx="{x+38}" cy="{y+34}" r="14" fill="white" opacity=".9"/><rect x="{x+24}" y="{y+64}" width="84" height="9" rx="4" fill="{INK}" opacity=".55"/>'
save('builder.svg',svg(confetti(11)+doc(520,70,220,400,5,(2,5,8))+blocks+asterisk(455,130,62,CORAL)+f'''
<path d="M360 105 Q450 30 540 90" stroke="{AMBER}" stroke-width="8" fill="none" stroke-dasharray="3 16" stroke-linecap="round"/>
<g font-family="Arial" font-weight="900"><circle cx="690" cy="80" r="58" fill="{TEAL}"/><text x="690" y="94" text-anchor="middle" font-size="38" fill="{INK}">81</text></g>''',bg=IND))
# Corpus: one giant context ring
dots=''
r=random.Random(4)
for i in range(95):
    a=i/95*2*math.pi; rad=150+ (i%3)*38; x=400+rad*math.cos(a); y=280+rad*.82*math.sin(a)
    dots+=f'<rect x="{x-13:.0f}" y="{y-17:.0f}" width="26" height="34" rx="6" fill="{cols[i%6]}" transform="rotate({(i*29)%50-25} {x:.0f} {y:.0f})"/>'
save('corpus.svg',svg(dots+f'<circle cx="400" cy="280" r="118" fill="{INK}" stroke="{TEAL}" stroke-width="8"/>'+asterisk(400,245,55,CORAL)+f'''
<g font-family="Arial" font-weight="900" text-anchor="middle"><text x="400" y="350" font-size="30" fill="white">one read</text></g>''',bg=IND))
# Faceoff
save('faceoff.svg',svg(confetti(14)+doc(80,110,240,330,-8,(4,))+doc(480,110,240,330,8,(6,))+f'''
<circle cx="400" cy="270" r="82" fill="{AMBER}" stroke="{INK}" stroke-width="7"/><text x="400" y="292" text-anchor="middle" font-family="Arial" font-weight="900" font-size="58" fill="{INK}">VS</text>{asterisk(400,90,44,CORAL)}''',bg=IND))
print('art', [p.name for p in A.iterdir()])
