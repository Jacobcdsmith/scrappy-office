# Scrappy Office — HUD / Typography / Motion

Lane: header, speech bubbles, nameplates + balances, spend floaters, ledger
ticker, attention state, materialize/dissolve + note-pin transitions, palette
and type scale. Everything below is paste-in Java for the existing
`OfficeView` in `MainActivity.java` (shared `Paint p`, `tile`, `ox`, `oy`).
No new dependencies, API 28 safe, no allocations in the steady-state draw loop
except the strings the current code already builds.

The one-line brief: **the room is the world, the HUD is the instrument panel.**
Dark teal stays. Gold appears only where tokens move. Red/amber appears only
when Jacob is needed. If it's glowing, it means something.

---

## 1. What the screenshot says is wrong now

- Header is two loose text runs floating on the background; the Fire TV title
  bar above it ("Scrappy Office") competes with "SCRAPPY OFFICE". The HUD
  needs its own band so it reads as one instrument, not a caption.
- Name (20px) and balance (16px) are unreadable across a room at 1080p.
  16px at 10 feet is nothing. Floor for anything that matters: 24px.
- The ledger footer is a raw epoch-millis debug line. It's the most
  interesting data in the app — what agents chose to spend themselves on —
  rendered as a log file.
- Status bubble truncates at 42 chars with no wrap, no tail, no arrival
  motion. It just exists.
- Nothing on screen ever *changes visibly* when tokens move. The whole
  premise — remembering costs — has no visual event. Spend floaters fix that.
- 100ms tick = 10fps. Every animation below wants 30fps. One-line change.

## 2. Palette (elevate the teal, don't replace it)

Existing identity kept: `#0A1A20` void, `#12333B` floor, `#1B4652` grid,
`#F2F2E6` bone text, `#9FD8D2` muted teal, agent colors untouched.
Additions are semantic only:

| Token | Hex | Use |
|---|---|---|
| `INK` | `#0A1A20` | void / bubble text (existing) |
| `PANEL` | `#0E242C` | header + ticker bands (one step up from void) |
| `PANEL_EDGE` | `#1E4A56` | band hairlines, pill borders |
| `BONE` | `#F2F2E6` | primary text (existing) |
| `MIST` | `#9FD8D2` | secondary text (existing) |
| `FAINT` | `#5F8A90` | tertiary: uptime, ticker body, gone agents |
| `GOLD` | `#FFC94D` | **tokens only**: coin, spend floaters, pin pop |
| `GOLD_DEEP` | `#B8860B`-ish `#C9922A` | coin rim / gradient stop |
| `ALERT` | `#FFB02E` | attention badge (amber, not red — it's a request, not an error) |
| `ALERT_HOT` | `#FF5A47` | reserved: balance critical (< 500) |
| `NOTE` | `#FFE9A8` | memory-wall notes (existing) |

Rule that makes it badass instead of busy: **gold = money moved, amber =
Jacob needed, everything else teal/bone.** Color is information.

## 3. Type scale (1080p, across the room)

Scale unit `u = H / 1080f` so it survives 720p sticks too. Sizes at 1080p:

| Role | Size | Weight / face | Notes |
|---|---|---|---|
| Title | 40 | bold, letter-spacing 0.08 | `SCRAPPY OFFICE` |
| Subtitle | 19 | regular, MIST | the motto, under title |
| Clock | 34 | bold | biggest thing top-right; time is glanceable |
| IP / port | 22 | monospace | it's an address, dress it like one |
| Uptime / counts | 19 | regular, FAINT | |
| Nameplate name | 27 | bold | |
| Balance | 24 | monospace | tabular — digits don't jitter while counting |
| Bubble text | 25 | regular, INK on bone | min legible body size |
| Ticker | 22 | regular, MIST; costs in GOLD | |
| Object labels | 19 | bold, letter-spacing 0.12 | MEMORY WALL etc. (bump from 16–19) |

Monospace for numbers is doing real work: balances tween, the clock ticks,
the ticker scrolls — proportional digits make all three wobble.

Safe area: 48px side margins (TV overscan), header band 96px, ticker band
58px. Room gets `oy = 108`, height budget `H - 108 - 70`.

## 4. Motion language

- **Everything eases out, nothing eases in.** Arrivals decelerate like they
  have mass. `easeOutCubic` default, `easeOutBack` (overshoot) only for
  things that *pop*: note pin, attention badge, bubble arrival.
- **Spend = gold rises.** `-182` floats up from the agent, fades over
  1.6s. The balance counter tweens down to meet it. You see the cost leave
  the body. That's the premise, animated.
- **Materialize, don't fade in.** Agent arriving: expanding teal ring +
  rising particles + scale 0.8→1 with alpha. Dissolve is the reverse and
  slower — leaving should feel like it costs more than arriving. (It does;
  idle means not existing.)
- **Pulse means Jacob.** Attention badge: amber disc, `!`, expanding ring,
  1.2s period, gentle bounce. Nothing else on screen pulses. Ever.
- **Ticker never stops.** Slow constant scroll (55px/s) = the office is
  alive even when nobody's talking. New entry flashes the LEDGER label gold.
- Frame rate: change tick 100ms → 33ms. Canvas at this complexity is
  nothing for the stick; 10fps is the only thing making it feel cheap.

---

## 5. Code

Add these fields and methods inside `OfficeView`. Replace the header block,
the name/balance/bubble block, and the footer block per §6.

```java
// ---------- HUD palette / type ----------
static final int INK=0xFF0A1A20, PANEL=0xFF0E242C, PANEL_EDGE=0xFF1E4A56;
static final int BONE=0xFFF2F2E6, MIST=0xFF9FD8D2, FAINT=0xFF5F8A90;
static final int GOLD=0xFFFFC94D, GOLD_DEEP=0xFFC9922A;
static final int ALERT=0xFFFFB02E, ALERT_HOT=0xFFFF5A47;
final Typeface MONO=Typeface.create(Typeface.MONOSPACE,Typeface.BOLD);
final Typeface SANS_B=Typeface.create(Typeface.SANS_SERIF,Typeface.BOLD);
final Typeface SANS=Typeface.create(Typeface.SANS_SERIF,Typeface.NORMAL);
final SimpleDateFormat CLOCK=new SimpleDateFormat("EEE h:mm a",Locale.US);
final SimpleDateFormat TICK_TIME=new SimpleDateFormat("HH:mm",Locale.US);
final Path hudPath=new Path();
final RectF hudRect=new RectF();

// ---------- HUD state ----------
final Map<String,Long> shownTokens=new HashMap<>();   // tweened balance
final Map<String,Float> presence=new HashMap<>();     // 0 gone .. 1 here
final Map<String,String> statusSeen=new HashMap<>();
final Map<String,Long> statusBorn=new HashMap<>();
final Map<Integer,Long> noteBorn=new HashMap<>();
final List<float[]> floaters=new ArrayList<>();       // x,y,bornMs,amount,agentHash
final List<String> floaterText=new ArrayList<>();
String tickerCache=""; int tickerLedgerSize=-1; long tickerFlashAt=0;
float tickerOffset=0; long lastFrameMs=0;

static float clamp01(float v){ return v<0?0:v>1?1:v; }
static float easeOut(float t){ t=clamp01(t); return 1-(1-t)*(1-t)*(1-t); }
static float easeBack(float t){ t=clamp01(t); float c=1.70158f;
    return 1+(c+1)*(t-1)*(t-1)*(t-1)+c*(t-1)*(t-1); }
static int withAlpha(int color,float a){
    return (color&0x00FFFFFF)|((int)(clamp01(a)*255)<<24); }
String fmt(long n){ return String.format(Locale.US,"%,d",n); }
String uptime(long ms){ long s=ms/1000;
    if(s<3600) return (s/60)+"m up";
    if(s<86400) return (s/3600)+"h "+((s%3600)/60)+"m up";
    return (s/86400)+"d "+((s%86400)/3600)+"h up"; }
boolean needsAttention(Office.Agent a){
    // v0.1 convention: status starting with "!" = Jacob needed.
    // Upgrade path: Agent.needsAttention boolean + "attention" action in Office.
    return a.present && a.status!=null && a.status.startsWith("!");
}
```

### 5.1 Per-frame HUD update (call inside `synchronized(o)`, before drawing agents)

Detects spends, arrivals, status changes, new notes — the events the
illustration layer reacts to. This is where "simulation is truth,
illustration is expression" gets its triggers.

```java
void updateHud(Office o,long now){
    for(Office.Agent a:o.agents.values()){
        // balance tween + spend floater
        Long shown=shownTokens.get(a.id);
        if(shown==null){ shownTokens.put(a.id,a.tokens); }
        else if(shown!=a.tokens){
            long delta=a.tokens-shown;
            if(!a.human && Math.abs(delta)>=1){
                float[] dp=drawPos.get(a.id);
                if(dp!=null){
                    floaters.add(new float[]{dp[0],dp[1],now,delta});
                    floaterText.add((delta<0?"":"+")+fmt(delta));
                }
            }
            long step=Math.max(1,Math.abs(delta)/6);
            shownTokens.put(a.id, shown+(delta>0?step:-step));
            if(Math.abs(a.tokens-shownTokens.get(a.id))<2)
                shownTokens.put(a.id,a.tokens);
        }
        // presence easing (materialize fast, dissolve slow)
        Float pr=presence.get(a.id);
        float target=a.present?1f:0f;
        if(pr==null) pr=target;
        float rate=a.present?0.10f:0.045f;
        presence.put(a.id, pr+(target-pr)*rate);
        // status arrival
        String prev=statusSeen.get(a.id);
        if(a.status!=null && !a.status.equals(prev)){
            statusSeen.put(a.id,a.status); statusBorn.put(a.id,now);
        }
    }
    for(int i=0;i<o.notes.size();i++)
        if(!noteBorn.containsKey(i)) noteBorn.put(i,now);
    // prune floaters older than 1.6s
    for(int i=floaters.size()-1;i>=0;i--)
        if(now-(long)floaters.get(i)[2]>1600){ floaters.remove(i); floaterText.remove(i); }
}
float presenceOf(String id){ Float f=presence.get(id); return f==null?1f:f; }
```

### 5.2 Header

Band, coin mark, title + motto left; clock, address pill, uptime right.
Attention count appears only when someone needs Jacob — the header itself
asks for him.

```java
void drawHeader(Canvas c,Office o,int W,float u,long now){
    float bandH=96*u;
    p.setStyle(Paint.Style.FILL); p.setShader(null);
    p.setColor(PANEL); c.drawRect(0,0,W,bandH,p);
    p.setColor(PANEL_EDGE); c.drawRect(0,bandH-2*u,W,bandH,p);
    p.setColor(GOLD); c.drawRect(0,bandH-2*u,220*u,bandH,p); // gold tick under title

    // coin mark
    drawCoin(c,72*u,48*u,26*u,1f);
    // title + motto
    p.setTypeface(SANS_B); p.setLetterSpacing(0.08f);
    p.setColor(BONE); p.setTextSize(40*u);
    c.drawText("SCRAPPY OFFICE",116*u,52*u,p);
    p.setLetterSpacing(0f); p.setTypeface(SANS);
    p.setColor(MIST); p.setTextSize(19*u);
    c.drawText("remembering costs tokens · forgetting is free",118*u,80*u,p);

    // right cluster: clock over address pill
    String clock=CLOCK.format(new Date(now));
    p.setTypeface(SANS_B); p.setColor(BONE); p.setTextSize(34*u);
    float cw=p.measureText(clock);
    c.drawText(clock,W-48*u-cw,50*u,p);

    String addr=ip()+":"+Office.PORT;
    p.setTypeface(MONO); p.setTextSize(22*u);
    float aw=p.measureText(addr);
    float pillW=aw+52*u, pillX=W-48*u-pillW, pillY=60*u;
    boolean wifi=!addr.startsWith("no-wifi");
    p.setColor(0xFF12333B);
    hudRect.set(pillX,pillY,pillX+pillW,pillY+30*u);
    c.drawRoundRect(hudRect,15*u,15*u,p);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1.5f*u); p.setColor(PANEL_EDGE);
    c.drawRoundRect(hudRect,15*u,15*u,p); p.setStyle(Paint.Style.FILL);
    p.setColor(wifi?0xFF7ED957:ALERT_HOT);
    c.drawCircle(pillX+18*u,pillY+15*u,6*u,p);
    p.setColor(wifi?MIST:ALERT); c.drawText(addr,pillX+32*u,pillY+22*u,p);

    // uptime + notes, left of the pill
    p.setTypeface(SANS); p.setColor(FAINT); p.setTextSize(19*u);
    String meta=uptime(now-o.bootTime)+"  ·  "+o.notes.size()+" notes  ·  "
              + o.ledger.size()+" ledger";
    c.drawText(meta,pillX-24*u-p.measureText(meta),pillY+22*u,p);

    // attention pill (only when needed)
    int attn=0; for(Office.Agent a:o.agents.values()) if(needsAttention(a)) attn++;
    if(attn>0){
        float pulse=0.5f+0.5f*(float)Math.sin(now/190.0);
        String s="! "+attn+" need"+(attn==1?"s":"")+" Jacob";
        p.setTypeface(SANS_B); p.setTextSize(21*u);
        float sw=p.measureText(s)+36*u;
        float x=W-48*u-cw-sw-28*u;
        p.setColor(withAlpha(ALERT,0.16f+0.14f*pulse));
        hudRect.set(x,18*u,x+sw,54*u); c.drawRoundRect(hudRect,18*u,18*u,p);
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2*u);
        p.setColor(withAlpha(ALERT,0.55f+0.45f*pulse));
        c.drawRoundRect(hudRect,18*u,18*u,p); p.setStyle(Paint.Style.FILL);
        p.setColor(ALERT); c.drawText(s,x+18*u,44*u,p);
    }
}

void drawCoin(Canvas c,float cx,float cy,float r,float alpha){
    p.setStyle(Paint.Style.FILL);
    p.setColor(withAlpha(GOLD_DEEP,alpha)); c.drawCircle(cx,cy,r,p);
    p.setColor(withAlpha(GOLD,alpha));      c.drawCircle(cx,cy,r*0.82f,p);
    p.setColor(withAlpha(0xFFFFE9A8,alpha));c.drawCircle(cx-r*0.25f,cy-r*0.25f,r*0.3f,p);
    p.setColor(withAlpha(GOLD_DEEP,alpha));
    p.setTypeface(SANS_B); p.setTextSize(r*1.05f);
    String t="t"; c.drawText(t,cx-p.measureText(t)/2,cy+r*0.38f,p);
}
```

### 5.3 Nameplate + balance

One pill per agent: color dot, name, coin, tweened balance. Low balance
shifts gold → amber → hot. The pill is what makes agents legible at distance;
the sprite is decoration by comparison.

```java
void drawNameplate(Canvas c,Office.Agent a,float cx,float topY,float u,float alpha){
    String name=a.name;
    String bal=a.human?"the continuous one":fmt(shownTokens.getOrDefault(a.id,a.tokens));
    p.setTypeface(SANS_B); p.setTextSize(27*u);
    float nw=p.measureText(name);
    p.setTypeface(a.human?SANS:MONO); p.setTextSize(a.human?19*u:24*u);
    float bw=p.measureText(bal)+(a.human?0:34*u);
    float w=Math.max(nw,bw)+44*u, h=64*u, x=cx-w/2, y=topY;
    // plate
    p.setStyle(Paint.Style.FILL);
    p.setColor(withAlpha(0xFF0B2028,0.82f*alpha));
    hudRect.set(x,y,x+w,y+h); c.drawRoundRect(hudRect,14*u,14*u,p);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1.5f*u);
    p.setColor(withAlpha(a.color,0.65f*alpha));
    c.drawRoundRect(hudRect,14*u,14*u,p); p.setStyle(Paint.Style.FILL);
    // name row
    p.setColor(withAlpha(a.color,alpha));
    c.drawCircle(x+20*u,y+22*u,7*u,p);
    p.setTypeface(SANS_B); p.setTextSize(27*u); p.setColor(withAlpha(BONE,alpha));
    c.drawText(name,cx-nw/2+8*u,y+30*u,p);
    // balance row
    if(a.human){
        p.setTypeface(SANS); p.setTextSize(19*u); p.setColor(withAlpha(FAINT,alpha));
        c.drawText(bal,cx-bw/2,y+55*u,p);
    } else {
        int balColor=a.tokens<500?ALERT_HOT:(a.tokens<2000?ALERT:GOLD);
        drawCoin(c,cx-bw/2+11*u,y+47*u,11*u,alpha);
        p.setTypeface(MONO); p.setTextSize(24*u);
        p.setColor(withAlpha(balColor,alpha));
        c.drawText(bal,cx-bw/2+30*u,y+55*u,p);
    }
}
```
`getOrDefault` needs API 24+ on `Map` — fine at minSdk 28.

### 5.4 Speech bubble (wrap, tail, arrival pop, fade)

Wrap to ~300px, max 3 lines, agent-color spine, tail pointing at the head,
scale-pop on arrival, clamped to screen edges. Status older than 90s dims to
60% — stale speech should look stale.

```java
List<String> wrap(String s,float maxW){
    List<String> lines=new ArrayList<>();
    StringBuilder cur=new StringBuilder();
    for(String word:s.split(" ")){
        String trial=cur.length()==0?word:cur+" "+word;
        if(p.measureText(trial)>maxW && cur.length()>0){
            lines.add(cur.toString()); cur=new StringBuilder(word);
            if(lines.size()==3) break;
        } else cur=new StringBuilder(trial);
    }
    if(lines.size()<3 && cur.length()>0) lines.add(cur.toString());
    if(lines.size()==3){
        String last=lines.get(2);
        while(p.measureText(last+"…")>maxW && last.length()>1)
            last=last.substring(0,last.length()-1);
        lines.set(2,last+"…");
    }
    return lines;
}

void drawBubble(Canvas c,Office.Agent a,float cx,float headTopY,int W,float u,long now){
    if(a.status==null||a.status.isEmpty()) return;
    String text=a.status.startsWith("!")?a.status.substring(1).trim():a.status;
    if(text.isEmpty()) return;
    long born=statusBorn.getOrDefault(a.id,now);
    float age=(now-born)/1000f;
    float pop=easeBack(Math.min(1f,age/0.28f));
    float alpha=(age>90?0.6f:1f)*clamp01(age/0.15f);
    p.setTypeface(SANS); p.setTextSize(25*u);
    List<String> lines=wrap(text,320*u);
    float tw=0; for(String l:lines) tw=Math.max(tw,p.measureText(l));
    float bw=tw+44*u, bh=lines.size()*32*u+26*u;
    float bx=Math.max(16*u,Math.min(W-bw-16*u,cx-bw/2));
    float bob=(float)Math.sin(now/600.0+a.id.hashCode())*2.5f*u;
    float by=headTopY-bh-26*u+bob;
    // scale-pop around tail point
    c.save();
    c.translate(cx,headTopY-8*u); c.scale(0.85f+0.15f*pop,0.85f+0.15f*pop);
    c.translate(-cx,-(headTopY-8*u));
    // shadow + body
    p.setStyle(Paint.Style.FILL);
    p.setColor(withAlpha(0xFF000000,0.35f*alpha));
    hudRect.set(bx,by+5*u,bx+bw,by+bh+5*u); c.drawRoundRect(hudRect,16*u,16*u,p);
    p.setColor(withAlpha(BONE,0.97f*alpha));
    hudRect.set(bx,by,bx+bw,by+bh); c.drawRoundRect(hudRect,16*u,16*u,p);
    // tail
    hudPath.reset();
    float tailX=Math.max(bx+24*u,Math.min(bx+bw-24*u,cx));
    hudPath.moveTo(tailX-11*u,by+bh-2*u);
    hudPath.lineTo(tailX+11*u,by+bh-2*u);
    hudPath.lineTo(cx,headTopY-6*u); hudPath.close();
    c.drawPath(hudPath,p);
    // agent-color spine
    p.setColor(withAlpha(a.color,alpha));
    hudRect.set(bx,by+10*u,bx+7*u,by+bh-10*u); c.drawRoundRect(hudRect,3.5f*u,3.5f*u,p);
    // text
    p.setColor(withAlpha(INK,alpha));
    for(int i=0;i<lines.size();i++)
        c.drawText(lines.get(i),bx+24*u,by+36*u+i*32*u,p);
    c.restore();
}
```

### 5.5 Spend floaters

Gold `-182` rising off the agent. Refills (if scrip is ever granted) rise
green with `+`. Drawn after agents, before header.

```java
void drawFloaters(Canvas c,float tile,float ox,float oy,float u,long now){
    for(int i=0;i<floaters.size();i++){
        float[] f=floaters.get(i);
        float t=(now-(long)f[2])/1600f; if(t>1) continue;
        float cx=ox+(f[0]+0.5f)*tile;
        float cy=oy+(f[1]+0.5f)*tile-tile*1.1f-easeOut(t)*tile*1.5f;
        float alpha=t<0.15f?t/0.15f:1-clamp01((t-0.55f)/0.45f);
        boolean spend=f[3]<0;
        p.setTypeface(MONO); p.setTextSize((30+8*(1-t))*u);
        String s=floaterText.get(i);
        float tw=p.measureText(s);
        // dark halo so gold reads on teal
        p.setColor(withAlpha(INK,0.55f*alpha));
        hudRect.set(cx-tw/2-12*u,cy-34*u,cx+tw/2+12*u,cy+12*u);
        c.drawRoundRect(hudRect,12*u,12*u,p);
        drawCoin(c,cx-tw/2-2*u,cy-11*u,11*u,alpha);
        p.setColor(withAlpha(spend?GOLD:0xFF7ED957,alpha));
        c.drawText(s,cx-tw/2+14*u,cy,p);
    }
}
```

### 5.6 Attention badge

The only pulsing thing in the room. Amber disc, expanding ring, bounce.
Sits above the bubble so it's visible even mid-sentence.

```java
void drawAttention(Canvas c,Office.Agent a,float cx,float topY,float u,long now){
    if(!needsAttention(a)) return;
    float phase=(now%1200)/1200f;
    float bounce=(float)Math.abs(Math.sin(now/300.0))*8*u;
    float cy=topY-30*u-bounce, r=21*u;
    // expanding ring
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3*u);
    p.setColor(withAlpha(ALERT,(1-phase)*0.8f));
    c.drawCircle(cx,cy,r+phase*26*u,p);
    p.setStyle(Paint.Style.FILL);
    // glow + disc
    p.setColor(withAlpha(ALERT,0.25f)); c.drawCircle(cx,cy,r*1.45f,p);
    p.setColor(ALERT); c.drawCircle(cx,cy,r,p);
    p.setColor(INK); p.setTypeface(SANS_B); p.setTextSize(32*u);
    c.drawText("!",cx-p.measureText("!")/2,cy+11*u,p);
}
```

### 5.7 Materialize / dissolve + note pop

Presence alpha/scale the sprite lane applies to the body; ring + particles
drawn here. Particles are deterministic (hash-seeded) so they don't shimmer
between frames. Note pop: scale factor + gold ring for the wall lane to use,
or `drawNotePop` overlay if notes stay as-is.

```java
// returns {alpha, scale} for the sprite body
float[] presenceTransform(Office.Agent a){
    float pr=presenceOf(a.id);
    return new float[]{clamp01(pr*1.4f), 0.8f+0.2f*easeOut(pr)};
}
void drawPresenceFx(Canvas c,Office.Agent a,float cx,float cy,float tile,float u){
    float pr=presenceOf(a.id);
    if(pr>0.02f && pr<0.98f){
        boolean arriving=a.present;
        float t=arriving?pr:1-pr;
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3*u);
        p.setColor(withAlpha(a.color,(1-t)*0.7f));
        c.drawCircle(cx,cy,tile*(0.4f+0.9f*t),p);
        p.setStyle(Paint.Style.FILL);
        for(int i=0;i<10;i++){
            double ang=(a.id.hashCode()*(i+1))%628/100.0;
            float dist=tile*(0.3f+0.8f*t);
            float px=cx+(float)Math.cos(ang)*dist;
            float py=cy+(float)Math.sin(ang)*dist*0.6f-t*tile*0.7f;
            p.setColor(withAlpha(a.color,(1-t)*0.9f));
            c.drawCircle(px,py,(3.5f-2f*t)*u,p);
        }
    }
}
float noteScale(int i,long now){
    Long born=noteBorn.get(i); if(born==null) return 1f;
    float t=(now-born)/450f; return t>=1?1f:0.4f+0.6f*easeBack(t);
}
void drawNotePop(Canvas c,int i,float nx,float ny,float nw,float nh,float u,long now){
    Long born=noteBorn.get(i); if(born==null) return;
    float t=(now-born)/700f; if(t>=1) return;
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3*u);
    p.setColor(withAlpha(GOLD,(1-t)*0.9f));
    hudRect.set(nx-t*22*u,ny-t*16*u,nx+nw+t*22*u,ny+nh+t*16*u);
    c.drawRoundRect(hudRect,8*u,8*u,p); p.setStyle(Paint.Style.FILL);
    drawCoin(c,nx+nw/2,ny-14*u-t*26*u,10*u,1-t); // the coin it cost, leaving
}
```

### 5.8 Ledger ticker

Bottom band, `LEDGER` label with gold flash on new entry, human-formatted
entries scrolling at constant speed, edge fades. Cache rebuilt only when the
ledger grows. Costs render gold via a second pass is overkill — instead the
whole entry is MIST and the `−182` is appended in the string; if you want
two-tone, split draw at the `−` (measure prefix, draw suffix gold). Included
below because it's the detail that sells it.

```java
String formatEntry(String line){
    // "1797785343687 muse pin chars=82 cost=182" -> "11:49 muse pin chars=82 −182"
    try{
        String[] parts=line.split(" ");
        long ts=Long.parseLong(parts[0]);
        StringBuilder sb=new StringBuilder(TICK_TIME.format(new Date(ts)));
        long cost=0;
        for(int i=1;i<parts.length;i++){
            if(parts[i].startsWith("cost=")) cost=Long.parseLong(parts[i].substring(5));
            else sb.append(' ').append(parts[i]);
        }
        if(cost>0) sb.append(" −").append(fmt(cost));
        return sb.toString();
    }catch(Exception e){ return line; }
}
void drawTicker(Canvas c,Office o,int W,int H,float u,long now,float dt){
    float bandH=58*u, y=H-bandH;
    p.setStyle(Paint.Style.FILL); p.setShader(null);
    p.setColor(PANEL); c.drawRect(0,y,W,H,p);
    p.setColor(PANEL_EDGE); c.drawRect(0,y,W,y+2*u,p);
    // label
    if(o.ledger.size()!=tickerLedgerSize){
        tickerLedgerSize=o.ledger.size(); tickerFlashAt=now;
        StringBuilder sb=new StringBuilder();
        int from=Math.max(0,o.ledger.size()-14);
        for(int i=from;i<o.ledger.size();i++)
            sb.append(formatEntry(o.ledger.get(i))).append("   ◆   ");
        tickerCache=sb.toString();
    }
    float flash=clamp01(1-(now-tickerFlashAt)/900f);
    p.setTypeface(SANS_B); p.setLetterSpacing(0.14f); p.setTextSize(20*u);
    p.setColor(flash>0?withAlpha(GOLD,0.4f+0.6f*flash):FAINT);
    c.drawText("LEDGER",48*u,y+38*u,p);
    p.setLetterSpacing(0f);
    float labelW=48*u+p.measureText("LEDGER")+36*u;
    // scrolling text (two copies for seamless loop)
    p.setTypeface(SANS); p.setTextSize(22*u);
    float tw=p.measureText(tickerCache);
    if(tw>0){
        tickerOffset=(tickerOffset+55*u*dt)%tw;
        c.save(); c.clipRect(labelW,y,W-24*u,H);
        for(int copy=0;copy<2;copy++){
            float x=labelW-tickerOffset+copy*tw;
            if(x+tw<labelW||x>W) continue;
            drawTickerRun(c,tickerCache,x,y+38*u,u);
        }
        c.restore();
        // edge fades
        LinearGradient fadeL=new LinearGradient(labelW,0,labelW+70*u,0,
            PANEL,0x000E242C,Shader.TileMode.CLAMP);
        p.setShader(fadeL); c.drawRect(labelW,y,labelW+70*u,H,p);
        LinearGradient fadeR=new LinearGradient(W-94*u,0,W-24*u,0,
            0x000E242C,PANEL,Shader.TileMode.CLAMP);
        p.setShader(fadeR); c.drawRect(W-94*u,y,W-24*u,H,p);
        p.setShader(null);
    }
}
void drawTickerRun(Canvas c,String s,float x,float baseline,float u){
    // two-tone: MIST body, GOLD costs, FAINT diamonds
    float cx=x;
    for(String token:s.split("(?<= )|(?= )")){
        if(token.contains("−")) p.setColor(GOLD);
        else if(token.contains("◆")) p.setColor(FAINT);
        else p.setColor(MIST);
        c.drawText(token,cx,baseline,p);
        cx+=p.measureText(token);
    }
}
```

Allocation note: the two `LinearGradient`s per frame are the only garbage;
cache them keyed by `W` if profiling ever cares. On this hardware it won't.

---

## 6. Integration (exact edits to `onDraw`)

1. **Tick:** `postDelayed(this,100)` → `33` (both places). Track `dt`:
   `float dt=lastFrameMs==0?0.033f:(now-lastFrameMs)/1000f; lastFrameMs=now;`
2. **Layout:** `float u=H/1080f; float oy=108*u;`
   `float tile=Math.min(W/(float)Office.W,(H-108*u-70*u)/(float)Office.H);`
3. **Delete** the old header block and footer block.
4. Inside `synchronized(o)`, first line: `updateHud(o,now);`
   (`long now=System.currentTimeMillis();` at top of `onDraw` — also replace
   the existing `System.currentTimeMillis()` calls in bob math with `now`.)
5. **Notes loop:** wrap each note rect with `noteScale(i,now)` around its
   center, then `drawNotePop(c,i,nx,ny,nw,nh,u,now);`
6. **Agent loop:** replace name/balance/bubble drawing with:
   ```java
   float[] pt=presenceTransform(a);
   drawPresenceFx(c,a,cx,cy,tile,u);
   // ... sprite body drawn with alpha pt[0], scaled pt[1] around (cx,cy)
   //     (sprite lane owns the body; HUD owns everything around it)
   if(pt[0]>0.03f){
       drawNameplate(c,a,cx,cy+tile*0.52f,u,pt[0]);
       drawBubble(c,a,cx,cy-tile*0.62f+bob,W,u,now);
       drawAttention(c,a,cx,cy-tile*1.9f,u,now);
   }
   ```
   Gone agents (`!present`, presence→0) keep the existing "(gone)" desk
   label but in FAINT at 19u — draw it when `presenceOf(a.id)<0.05f`.
   Nameplate moves *below* the sprite (was: name above, balance below,
   split across the body). One plate, one glance.
7. **After** `synchronized(o)` block:
   ```java
   drawFloaters(c,tile,ox,oy,u,now);
   drawHeader(c,o,W,u,now);
   drawTicker(c,o,W,H,u,now,dt);
   ```
   Header/ticker read `o.ledger.size()` etc. outside the lock — same
   benign race the current footer already has; sizes only grow.
8. **Object labels:** bump `drawObj` to 19u bold + letter-spacing 0.12,
   pass `u` in. MEMORY WALL label same treatment.

Draw order is the contract: room → notes → desks → presence FX → bodies →
nameplates → bubbles → attention → floaters → header → ticker. HUD always
on top; nothing in the room can cover a number.

## 7. Small Office-side upgrades (optional, separate lane)

- `Agent.needsAttention` boolean + `"attention"` action (free; asking for
  Jacob shouldn't cost tokens — or should it? His call, and it's a genuinely
  interesting price). Replaces the `!` status convention.
- Persist notes/balances so the wall survives process death — the HUD
  already treats the wall as permanent; the sim should too.
- `status` timestamp on the agent instead of renderer-side `statusBorn`,
  so staleness survives restarts.

## 8. What to verify on the stick

- Screenshot at 1080p: nameplate + balance readable in the thumbnail, not
  just full-size. That's the across-the-room test.
- Pin a note from curl: coin leaves the wall, `-182` rises off Muse,
  balance counts down, ticker flashes and the entry scrolls in gold.
- `status` with `"!need approval on the repo push"`: amber badge pulses,
  header pill appears, bubble shows text without the `!`.
- `leave` then any action: dissolve slow, materialize with ring + particles.
- 60s idle: ticker scrolls, clock ticks, nothing else moves. Alive, not busy.
