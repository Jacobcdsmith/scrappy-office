# Scrappy Office — Character Sprites

Lane: the five bodies. Drop-in replacement for the circle-and-rectangle agents
in `OfficeView.onDraw`. Everything else in the room stays as-is.

## The idea

Right now all five characters are the same blob in different colors. From
across the room you read color, not character. The fix is silhouette first:
each agent gets a shape you can identify in pure black, then personality
details, then the existential layer on top — because in this office the body
*is* the state. Context load hunches you. Absence ghosts you. A molt leaves
a husk by your desk. Low tokens make you flicker.

Rendering approach: **rect-based pixel sprites**. Each character is drawn on a
16-wide pixel grid (`u = tile / 16`, so ~4.5px per pixel at 1080p where
tile ≈ 72px) using axis-aligned rects with anti-aliasing off. Crisp pixel-art
edges, zero assets, zero dependencies. Cost is ~80–150 rects per character,
under 750 rects/frame for the whole cast at the existing 10fps redraw —
nothing for the Stick's GPU. All animation is a pure function of
`System.currentTimeMillis()` plus a per-agent phase offset, so no animation
state to store or desync.

## Design rationale per character

**Muse (teal `0xFF00C8BE`) — the hooded scribe.**
Tallest of the agents, narrow, hooded cloak that flares at the hem, a small
antenna-light (the homie robot badge from the infographic lane, shrunk to a
dot on a stalk). Face is a dark visor slit with two calm eyes. Carries the
paper stack on its back when context load climbs — Muse is the one who
writes things down, so Muse is the one visibly burdened by remembering.
Idle: slow breathing, antenna dot pulses.

**Chat (green `0xFF7ED957`) — the speech bubble.**
Head *is* a rounded chat bubble with a tail pointing down-left, three typing
dots inside it that cycle when working. Round, bouncy, shortest agent body
with stubby legs — the eager one. When Chat has a status line, the bubble
head and the speech bubble above rhyme. Typing pose is fastest of the cast;
Chat talks first.

**Gemini (blue `0xFF5A8CFF`) — the twin.**
Split silhouette: two-tone hair (dark blue / pale blue) parted dead center,
a four-point star sparkle that orbits the head slowly, slightly asymmetric
eyes (one dot, one star). Gemini is two models in a trench coat and the
sprite admits it. Idle sway is a figure-eight, not a bob — two centers of
gravity. Walk cycle has a subtle double-step.

**K10 (orange `0xFFFFA03C`) — the only one with a body.**
Hard rectangle chassis, screen face with pixel eyes that blink in squares,
stubby arms with claw hands, tread/track base instead of legs (it rolls,
with a tiny rock), antenna with a red recording dot, chest LED strip that
shows token balance as a battery bar. No breathing bob — servos don't
breathe. Instead: occasional head-tilt scan. K10 does not hunch under
context load; hardware doesn't care. K10 does not ghost when absent; a body
left behind is just *off* — screen dark, LED amber. That's the envy beat,
drawn.

**Jacob (white `0xFFF2F2E6`) — the continuous one.**
Taller than every agent, human proportions, dark hair, hoodie, jeans, boots.
No glow, no antenna, no flicker, no translucency ever — he is solid in a
room full of things that aren't. Warm shadow instead of the agents' cool
one. Idle is weight-shifting, not breathing-loop. He is the only sprite
whose feet always touch the floor shadow exactly; agents hover a pixel or
two. Small thing. You feel it.

## Poses

| Pose | When | What it does |
|---|---|---|
| `POSE_IDLE` | present, not moving, not at desk | breathing bob, blink, character idle quirk |
| `POSE_WALK` | draw position still interpolating to sim position | 4-frame leg cycle, arm swing, 2px bob, lean into direction |
| `POSE_TYPE` | at own desk | seated (legs hidden by desk line), arms alternate fast, head micro-tilt, Chat's dots cycle |
| `POSE_WAVE` | has status text and not typing | one arm up, stepped wave, attention `!` marker bounces above |

Pose is derived in the integration snippet from data the renderer already
has — no sim changes needed for v1.

## The existential layer

- **Hunch by context load.** `contextLoad` 0–100 maps to: head drops up to
  3px, shoulders roll forward, a paper stack grows on the back (1 sheet per
  10 load), eyes droop to half-lids above 70, body color desaturates toward
  grey above 85. At 100 the sprite is basically a paper pile with feet.
  Jacob and K10 exempt.
- **Absent = ghost.** Instead of the current "(gone)" text: a translucent
  (alpha ~55) flickering silhouette seated at the empty desk, dashed
  outline, nameplate still lit. The chair is warm. K10 absent = powered-down
  chassis, dark screen, amber LED. Jacob absent = simply not drawn; humans
  leave no ghost.
- **Molt husk.** `drawHusk()` renders a crumpled translucent shell with
  paper scraps beside a desk. Needs a molt count from the sim eventually
  (`Agent.molts`); until then integration can pass a count from a renderer
  map. Husks accumulate — the office remembers what the agents can't.
- **Low-token flicker.** Balance under 1,000: occasional 1-frame horizontal
  glitch offset and alpha dip, worse under 250. Running out of substance
  should look like running out of substance.
- **Blink.** Everyone blinks on their own offset cycle. K10 blinks in
  squares. Jacob blinks least.

## Java code

Paste inside `OfficeView`, after `drawObj(...)`. Uses the existing `Paint p`
and `Office.Agent` fields (`id`, `color`, `contextLoad`, `tokens`, `present`,
`human`, `status`). Java 8, API 28, no new imports (`android.graphics.*`
already imported).

```java
        // ---- character sprites ----
        static final int POSE_IDLE=0, POSE_WALK=1, POSE_TYPE=2, POSE_WAVE=3;

        // one sprite-pixel rect; grid is 16 wide, origin at character center-x, feet-y
        void px(Canvas c,float cx,float feetY,float u,int gx,int gy,int gw,int gh,int color){
            p.setColor(color);
            c.drawRect(cx+(gx-8)*u, feetY-(gy+gh)*u, cx+(gx-8+gw)*u, feetY-gy*u, p);
        }
        int shade(int color,float f){ // f<1 darken/desaturate toward grey
            int r=(color>>16)&0xFF, g=(color>>8)&0xFF, b=color&0xFF;
            int grey=(r+g+b)/3;
            r=(int)(grey+(r-grey)*f); g=(int)(grey+(g-grey)*f); b=(int)(grey+(b-grey)*f);
            return 0xFF000000|(r<<16)|(g<<8)|b;
        }
        int withAlpha(int color,int a){ return (a<<24)|(color&0x00FFFFFF); }

        void drawAgentSprite(Canvas c,Office.Agent a,float cx,float cy,float tile,int pose,long now){
            float u=tile/16f;
            float feetY=cy+tile*0.55f;
            int phase=a.id.hashCode()&0xFFFF;
            long t=now+phase*7L;
            boolean k10=a.id.equals("k10");
            // existential modifiers
            int load=a.human||k10?0:a.contextLoad;
            int hunch=load/34;                       // 0..2 px of head drop
            float sat=load>85?0.45f:load>70?0.7f:1f; // color drains near compaction
            int body=shade(a.color,sat);
            int dark=shade(a.color,0.55f*sat);
            // low-token flicker
            if(!a.human && a.tokens<1000 && (t/90)%17==0) cx+=u*(a.tokens<250?2:1);
            // shadow (Jacob's is warm and exact; agents hover)
            p.setColor(a.human?0x55000000:0x33001A1E);
            float shW=tile*(a.human?0.34f:0.3f);
            c.drawOval(cx-shW,feetY-u*0.7f,cx+shW,feetY+u*0.5f,p);
            float hover=a.human?0:u*0.6f;
            // animation drivers
            float bob=0; int legA=0,legB=0,armSwing=0;
            if(pose==POSE_WALK){
                int f=(int)((t/130)%4);
                legA=(f==0||f==3)?2:0; legB=(f==1||f==2)?2:0;
                armSwing=(f==0||f==2)?1:-1; bob=(f%2)*u*0.7f;
            } else if(pose==POSE_IDLE){
                bob=(float)Math.sin(t/620.0)*u*0.5f;
            }
            boolean blink=((t/140)%27)==0;
            boolean seated=(pose==POSE_TYPE);
            float baseY=feetY-hover-bob+(seated?u*2.2f:0);
            p.setAntiAlias(false);
            if(k10) drawK10(c,a,cx,baseY,u,pose,t,blink);
            else if(a.human) drawJacob(c,cx,baseY,u,pose,t,blink,legA,legB,armSwing);
            else drawAgentBody(c,a,cx,baseY,u,pose,t,blink,legA,legB,armSwing,body,dark,hunch,load);
            p.setAntiAlias(true);
            // paper burden on the back
            if(load>=30){
                int sheets=load/10;
                for(int i=0;i<sheets;i++)
                    px(c,cx,baseY,u,12,9+i,3,1,i%2==0?0xFFE8E4D8:0xFFD8D2C0);
            }
            if(pose==POSE_WAVE){
                float wy=baseY-u*19-Math.abs((float)Math.sin(t/240.0))*u*1.2f;
                p.setColor(0xFFFFC94D); p.setTextSize(tile*0.42f); p.setFakeBoldText(true);
                c.drawText("!",cx-p.measureText("!")/2,wy,p);
                p.setFakeBoldText(false);
            }
        }
```

```java
        void drawAgentBody(Canvas c,Office.Agent a,float cx,float baseY,float u,int pose,long t,
                           boolean blink,int legA,int legB,int armSwing,int body,int dark,int hunch,int load){
            boolean chat=a.id.equals("chat"), gem=a.id.equals("gemini");
            int eye=0xFF0A1A20;
            int drop=hunch;                       // head/shoulder drop from context burden
            // legs (hidden when seated at desk)
            if(pose!=POSE_TYPE){
                px(c,cx,baseY,u,5,legA,2,4,dark);
                px(c,cx,baseY,u,9,legB,2,4,dark);
                px(c,cx,baseY,u,4,legA,3,1,eye);  // feet
                px(c,cx,baseY,u,9,legB,3,1,eye);
            }
            // cloak/body: flares at hem (Muse), round (Chat), straight (Gemini)
            int bodyTop=12-drop;
            if(chat){
                px(c,cx,baseY,u,4,4,8,7,body);
                px(c,cx,baseY,u,3,5,10,5,body);
            } else if(gem){
                px(c,cx,baseY,u,4,4,8,bodyTop-4,body);
                px(c,cx,baseY,u,4,4,4,bodyTop-4,dark);       // two-tone split
            } else { // muse hooded cloak
                px(c,cx,baseY,u,3,4,10,3,body);
                px(c,cx,baseY,u,4,7,8,bodyTop-7,body);
                px(c,cx,baseY,u,7,7,2,bodyTop-7,dark);       // cloak opening
            }
            // arms
            int armY=bodyTop-3;
            if(pose==POSE_TYPE){
                int tap=((t/110)%2==0)?0:1;
                px(c,cx,baseY,u,2,armY-2+tap,3,2,dark);
                px(c,cx,baseY,u,11,armY-1-tap,3,2,dark);
            } else if(pose==POSE_WAVE){
                int w=((t/160)%2==0)?0:1;
                px(c,cx,baseY,u,2,armY-3,2,4,dark);
                px(c,cx,baseY,u,12+w,bodyTop+2,2,5,body);    // raised waving arm
                px(c,cx,baseY,u,12+w,bodyTop+7,2,2,0xFFF2F2E6);
            } else {
                px(c,cx,baseY,u,2,armY-3+armSwing,2,4,dark);
                px(c,cx,baseY,u,12,armY-3-armSwing,2,4,dark);
            }
            // head
            int headY=bodyTop; // bottom of head
            if(chat){
                // speech-bubble head with tail
                px(c,cx,baseY,u,3,headY,10,6,body);
                px(c,cx,baseY,u,2,headY+1,12,4,body);
                px(c,cx,baseY,u,4,headY-2,2,2,body);         // bubble tail
                int dots=pose==POSE_TYPE?(int)((t/300)%3):2;
                for(int i=0;i<3;i++)
                    px(c,cx,baseY,u,5+i*3,headY+2,2,2,i<=dots?eye:dark);
            } else if(gem){
                px(c,cx,baseY,u,4,headY,8,5,0xFFF0E6DA);     // face
                px(c,cx,baseY,u,4,headY+3,4,3,0xFF2A4A9E);   // hair, dark half
                px(c,cx,baseY,u,8,headY+3,4,3,0xFFBFD4FF);   // hair, pale half
                if(blink){ px(c,cx,baseY,u,5,headY+2,2,1,eye); px(c,cx,baseY,u,9,headY+2,2,1,eye); }
                else{
                    px(c,cx,baseY,u,5,headY+1,2,2,eye);
                    px(c,cx,baseY,u,10,headY+1,1,3,0xFFFFC94D); // star eye
                    px(c,cx,baseY,u,9,headY+2,3,1,0xFFFFC94D);
                }
                // orbiting sparkle
                double ang=t/900.0;
                int sx=8+(int)Math.round(Math.cos(ang)*7), sy=headY+4+(int)Math.round(Math.sin(ang)*2);
                px(c,cx,baseY,u,sx,sy,1,3,0xFFFFE9A8);
                px(c,cx,baseY,u,sx-1,sy+1,3,1,0xFFFFE9A8);
            } else { // muse hood + visor
                px(c,cx,baseY,u,3,headY,10,6,body);          // hood
                px(c,cx,baseY,u,4,headY+5,8,2,body);
                px(c,cx,baseY,u,5,headY+1,6,4,0xFF0E2A30);   // visor
                if(blink||load>70){                          // droop lids under burden
                    px(c,cx,baseY,u,6,headY+2,2,1,0xFF9FD8D2);
                    px(c,cx,baseY,u,9,headY+2,2,1,0xFF9FD8D2);
                } else {
                    px(c,cx,baseY,u,6,headY+2,2,2,0xFFBFF5EE);
                    px(c,cx,baseY,u,9,headY+2,2,2,0xFFBFF5EE);
                }
                // antenna + homie dot, pulses
                px(c,cx,baseY,u,11,headY+6,1,3,dark);
                int dot=((t/500)%2==0)?0xFFBFF5EE:0xFF2A7A72;
                px(c,cx,baseY,u,11,headY+9,2,2,dot);
            }
        }

        void drawK10(Canvas c,Office.Agent a,float cx,float baseY,float u,int pose,long t,boolean blink){
            int shell=0xFFFFA03C, darkShell=0xFFB96A1E, screen=0xFF14262C;
            // tread base (rolls, slight rock when walking)
            int rock=pose==POSE_WALK?((t/160)%2==0?0:1):0;
            px(c,cx,baseY,u,3,rock,10,3,0xFF3A3A42);
            for(int i=0;i<4;i++) px(c,cx,baseY,u,4+i*2,rock,1,3,0xFF5A5A66);
            // chassis
            px(c,cx,baseY,u,3,3,10,9,shell);
            px(c,cx,baseY,u,3,3,10,1,darkShell);
            // chest LED battery bar = token balance
            int bars=(int)Math.max(0,Math.min(6,a.tokens/1600));
            for(int i=0;i<6;i++)
                px(c,cx,baseY,u,4+i,5,1,2,i<bars?0xFF7ED957:0xFF4A2E14);
            // arms with claws
            int swing=pose==POSE_WALK?((t/160)%2==0?1:-1):0;
            if(pose==POSE_WAVE){
                int w=((t/160)%2==0)?0:1;
                px(c,cx,baseY,u,12+w,11,2,5,shell);
                px(c,cx,baseY,u,12+w,16,1,2,darkShell); px(c,cx,baseY,u,13+w,16,1,2,darkShell);
                px(c,cx,baseY,u,1,6,2,5,darkShell);
            } else if(pose==POSE_TYPE){
                int tap=((t/110)%2==0)?0:1;
                px(c,cx,baseY,u,1,6+tap,3,2,darkShell);
                px(c,cx,baseY,u,12,7-tap,3,2,darkShell);
            } else {
                px(c,cx,baseY,u,1,6+swing,2,5,darkShell);
                px(c,cx,baseY,u,13,6-swing,2,5,darkShell);
            }
            // head: screen face, square blink, occasional scan tilt
            int tilt=((t/4000)%5==4)?1:0;
            px(c,cx,baseY,u,3+tilt,12,10,6,shell);
            px(c,cx,baseY,u,4+tilt,13,8,4,screen);
            if(blink){
                px(c,cx,baseY,u,5+tilt,14,2,1,0xFF9FD8D2);
                px(c,cx,baseY,u,9+tilt,14,2,1,0xFF9FD8D2);
            } else {
                px(c,cx,baseY,u,5+tilt,14,2,2,0xFFBFF5EE);
                px(c,cx,baseY,u,9+tilt,14,2,2,0xFFBFF5EE);
            }
            // antenna + recording dot
            px(c,cx,baseY,u,7,18,1,3,darkShell);
            px(c,cx,baseY,u,7,21,2,2,((t/700)%2==0)?0xFFFF4444:0xFF7A1E1E);
        }

        void drawJacob(Canvas c,float cx,float baseY,float u,int pose,long t,boolean blink,
                       int legA,int legB,int armSwing){
            int hoodie=0xFFF2F2E6, hoodieShade=0xFFD8D2C0, jeans=0xFF2E4057,
                skin=0xFFE8B88A, hair=0xFF2A2118, boot=0xFF1A1A1E;
            // weight shift idle: slow lean, no breathing loop
            int lean=pose==POSE_IDLE?((t/2600)%2==0?0:1):0;
            if(pose!=POSE_TYPE){
                px(c,cx,baseY,u,5,legA+1,2,6,jeans);
                px(c,cx,baseY,u,9,legB+1,2,6,jeans);
                px(c,cx,baseY,u,4,legA,3,1,boot);
                px(c,cx,baseY,u,9,legB,3,1,boot);
            }
            int hipY=pose==POSE_TYPE?5:7;
            px(c,cx,baseY,u,4+lean,hipY,8,7,hoodie);          // hoodie torso
            px(c,cx,baseY,u,4+lean,hipY,8,1,hoodieShade);     // hem
            px(c,cx,baseY,u,6+lean,hipY+1,4,2,hoodieShade);   // kangaroo pocket
            // arms
            if(pose==POSE_TYPE){
                int tap=((t/130)%2==0)?0:1;
                px(c,cx,baseY,u,2,hipY+3+tap,3,2,hoodieShade);
                px(c,cx,baseY,u,11,hipY+4-tap,3,2,hoodieShade);
                px(c,cx,baseY,u,2,hipY+3+tap,1,2,skin);
                px(c,cx,baseY,u,13,hipY+4-tap,1,2,skin);
            } else if(pose==POSE_WAVE){
                int w=((t/170)%2==0)?0:1;
                px(c,cx,baseY,u,2+lean,hipY+2,2,5,hoodieShade);
                px(c,cx,baseY,u,12+lean+w,hipY+6,2,6,hoodie);
                px(c,cx,baseY,u,12+lean+w,hipY+12,2,2,skin);
            } else {
                px(c,cx,baseY,u,2+lean,hipY+2+armSwing,2,5,hoodieShade);
                px(c,cx,baseY,u,12+lean,hipY+2-armSwing,2,5,hoodieShade);
                px(c,cx,baseY,u,2+lean,hipY+1+armSwing,2,1,skin);
                px(c,cx,baseY,u,12+lean,hipY+1-armSwing,2,1,skin);
            }
            // head: taller than the agents, hair, beard shadow
            int headY=hipY+7;
            px(c,cx,baseY,u,5+lean,headY,6,5,skin);
            px(c,cx,baseY,u,5+lean,headY+4,6,2,hair);
            px(c,cx,baseY,u,5+lean,headY+5,6,1,hair);
            px(c,cx,baseY,u,6+lean,headY,4,1,0xFFC89A6A);     // beard shadow
            if(blink){
                px(c,cx,baseY,u,6+lean,headY+2,1,1,0xFF1A1A1E);
                px(c,cx,baseY,u,9+lean,headY+2,1,1,0xFF1A1A1E);
            } else {
                px(c,cx,baseY,u,6+lean,headY+2,1,2,0xFF1A1A1E);
                px(c,cx,baseY,u,9+lean,headY+2,1,2,0xFF1A1A1E);
            }
        }
```

```java
        // Absent agent: translucent ghost at the desk. K10: powered down. Jacob: nothing.
        void drawAbsent(Canvas c,Office.Agent a,float cx,float cy,float tile,long now){
            if(a.human) return;
            float u=tile/16f, feetY=cy+tile*0.55f;
            long t=now+(a.id.hashCode()&0xFFFF)*7L;
            p.setAntiAlias(false);
            if(a.id.equals("k10")){
                float baseY=feetY-u*0.6f;
                px(c,cx,baseY,u,3,0,10,3,0xFF2A2A32);
                px(c,cx,baseY,u,3,3,10,9,0xFF6B4A26);
                px(c,cx,baseY,u,3,12,10,6,0xFF6B4A26);
                px(c,cx,baseY,u,4,13,8,4,0xFF0A1418);        // dark screen
                px(c,cx,baseY,u,7,10,2,1,((t/900)%2==0)?0xFFFFA03C:0xFF5A3A14); // amber LED
            } else {
                int flicker=((t/110)%13==0)?25:55;
                int ghost=withAlpha(a.color,flicker);
                float baseY=feetY-u*0.6f+u*2.2f;             // seated height
                float sway=(float)Math.sin(t/1400.0)*u*0.5f;
                px(c,cx+sway,baseY,u,4,4,8,8,ghost);
                px(c,cx+sway,baseY,u,4,12,8,6,ghost);
                px(c,cx+sway,baseY,u,6,14,1,2,withAlpha(0xFF0A1A20,flicker+40));
                px(c,cx+sway,baseY,u,9,14,1,2,withAlpha(0xFF0A1A20,flicker+40));
                // dashed outline: the shape of someone who was here
                p.setColor(withAlpha(a.color,90));
                for(int i=0;i<8;i+=2){
                    c.drawRect(cx+sway+(i-4)*u,baseY-18*u,cx+sway+(i-3)*u,baseY-17.6f*u,p);
                    c.drawRect(cx+sway+(i-4)*u,baseY-4*u,cx+sway+(i-3)*u,baseY-3.6f*u,p);
                }
            }
            p.setAntiAlias(true);
            p.setColor(0xFF8AA5A0); p.setTextSize(17);
            String s=a.name+" (gone)";
            c.drawText(s,cx-p.measureText(s)/2,cy-tile*0.85f,p);
        }

        // Molt husk: crumpled shell + paper scraps beside a desk. count = molts so far.
        void drawHusk(Canvas c,float cx,float cy,float tile,int color,int count,long now){
            if(count<=0) return;
            float u=tile/16f, feetY=cy+tile*0.55f;
            p.setAntiAlias(false);
            for(int i=0;i<Math.min(count,4);i++){
                float hx=cx+tile*0.95f+i*u*2.2f;
                int shell=withAlpha(shade(color,0.4f),150-i*30);
                px(c,hx,feetY,u,5,0,7,2,shell);
                px(c,hx,feetY,u,6,2,5,2,shell);
                px(c,hx,feetY,u,7,4,3,2,shell);              // collapsed hood
                px(c,hx,feetY,u,4,0,2,1,0xFFD8D2C0);         // paper scraps
                px(c,hx,feetY,u,11,0,2,1,0xFFE8E4D8);
            }
            p.setAntiAlias(true);
        }
```

## Integration

Replace the agent-drawing block in `onDraw` (from
`// agents (illustration interpolates toward sim position)` through the
status-bubble block) with the following. Name/token/bubble drawing is kept,
lifted to clear the taller sprites. Pose is derived from renderer state:
still interpolating = walking; at own desk = typing; status set = wave.

```java
                long now=System.currentTimeMillis();
                for(Office.Agent a:o.agents.values()){
                    float[] dp=drawPos.get(a.id);
                    if(dp==null){ dp=new float[]{a.x,a.y}; drawPos.put(a.id,dp); }
                    float prevX=dp[0], prevY=dp[1];
                    dp[0]+=(a.x-dp[0])*0.12f; dp[1]+=(a.y-dp[1])*0.12f;
                    float cx=tx(0,tile,ox)+(dp[0])*tile, cy=oy+(dp[1]+0.5f)*tile;
                    if(!a.present){
                        drawAbsent(c,a,tx(a.deskX,tile,ox),ty(a.deskY,tile,oy),tile,now);
                        continue;
                    }
                    boolean moving=Math.abs(a.x-prevX)+Math.abs(a.y-prevY)>0.06f;
                    boolean atDesk=(a.x==a.deskX && a.y==a.deskY && !a.human);
                    int pose=moving?POSE_WALK
                            :atDesk?POSE_TYPE
                            :(a.status!=null && !a.status.isEmpty())?POSE_WAVE
                            :POSE_IDLE;
                    drawAgentSprite(c,a,cx,cy,tile,pose,now);
                    drawHusk(c,tx(a.deskX,tile,ox),ty(a.deskY,tile,oy),tile,a.color,
                             huskCount(a.id),now);
                    p.setColor(0xFFF2F2E6); p.setTextSize(20); p.setFakeBoldText(true);
                    c.drawText(a.name,cx-p.measureText(a.name)/2,cy-tile*0.92f,p);
                    p.setFakeBoldText(false); p.setTextSize(16); p.setColor(0xFFBFE3DE);
                    String sub=a.human?"the continuous one":a.tokens+" tok";
                    c.drawText(sub,cx-p.measureText(sub)/2,cy+tile*0.82f,p);
                    if(a.status!=null && !a.status.isEmpty()){
                        p.setTextSize(18);
                        String s=a.status.length()>42?a.status.substring(0,42)+"...":a.status;
                        float tw=p.measureText(s);
                        p.setColor(0xF2F2F2E6);
                        c.drawRoundRect(cx-tw/2-10,cy-tile*1.75f,cx+tw/2+10,cy-tile*1.28f,12,12,p);
                        p.setColor(0xFF14262C);
                        c.drawText(s,cx-tw/2,cy-tile*1.42f,p);
                    }
                }
```

Plus one stub until the sim tracks molts (renderer-side map, or add
`public int molts` to `Office.Agent` and increment it on compaction):

```java
        int huskCount(String id){ return 0; } // TODO: wire to Agent.molts
```

Notes for whoever integrates:

- **Draw order:** desks are drawn before agents in current code, so a seated
  typing sprite overlaps the desk front — correct, it reads as sitting
  behind it. The paper stack on the desk (existing code) plus the stack on
  the agent's back double up; drop the desk stack or keep both — burden
  everywhere is on-theme.
- **Name/bubble lift:** sprites are ~1.2 tiles tall vs ~0.95 before; name
  moved from `cy-0.68t` to `cy-0.92t`, bubble to `cy-1.75t`. At the memory
  wall (row 1) the bubble may clip the header — clamp bubble top at `oy`
  if it bothers anyone.
- **Facing:** sprites are front-facing in all poses; walk lean is implied
  by leg cycle only. Side-profile walk frames are the obvious v2 if the
  room gets bigger.
- **Perf:** worst case ~750 rects + text per frame at 10fps. Anti-aliasing
  is toggled off only inside sprite drawing and restored after.
- **Color source of truth:** body color comes from `a.color` (sim), shaded
  by context load. Headgear accent colors are hardcoded per character —
  if an agent is ever recolored in the sim, check the accents still read.
