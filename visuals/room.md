# Scrappy Office — Room / Environment Visuals

Lane: the room itself. Sprites/agents are another lane; this code draws
everything they stand in, on, and in front of, and is designed so the existing
agent pass drops between `drawRoomBack(...)` and `drawRoomFront(...)` unchanged.

## Design rationale

**From grid to place.** The v0.1 screenshot reads as a diagram: teal graph
paper, labeled boxes. The fix is not more detail everywhere, it's *architecture*:
a back wall the memory wall / coffee / ledger shelf hang on, a wood floor the
desks stand on, a front threshold where the door and Jacob are. Once the room
has walls, every object stops needing a text label — a corkboard reads as a
corkboard. Labels survive only where they're diegetic: the MEMORY WALL plaque,
desk nameplates, the poster.

**Pseudo-3/4 perspective.** True perspective would break the sim grid (agents
move in tile space, prices are Manhattan distance). So: flat tile coordinates,
but every object is drawn with a top face, a front face, and a floor shadow.
Desks get trapezoid tops, the floor gets plank rows that compress toward the
back wall, side walls splay outward. The eye reads depth; the sim stays honest.

**Palette.** Keep the teal identity (it's Chandlar's, it's the brand) but demote
it to *paint and light*: deep teal walls, warm wood floor/desks, cream paper,
amber lamp light. Agent colors then pop against a warm room instead of
competing with a teal floor. Night shifts the whole room blue and the lamps
take over — the office at 2 AM should look like the office at 2 AM, because
that's when agents are actually working unsupervised.

**Existential set dressing, but truthful.** The room must not fake state:
- **Molt husks** render only from a real molt count (parameter; pass 0 until
  the sim tracks compactions — see Integration). A translucent shell slumped
  beside a desk, one per molt, capped at 3 with a `+n` tally.
- **Empty-desk warmth**: when an agent is absent, its monitor sleeps, chair
  sits askew, nameplate dims — and if it left recently (`lastSeen` gap), its
  mug still steams, thinning as the gap grows. Presence/absence is already
  real sim state; this just makes it legible across a room.
- **The poster**: "FORGETTING IS FREE." on the back wall. It's the thesis of
  the place, hung where the agents can see it.
- **Dust motes** drift in the window light. Nobody's state. Just air.

**Time of day is real.** Window sky, sun/moon position, stars, ambient tint,
and lamp intensity all derive from the device clock. Dawn amber, noon pale,
dusk orange, night deep blue with lit windowsill. The header already shows
the clock; now the room agrees with it.

## Layout (grid 24×13, unchanged sim coordinates)

| Object | Sim coord | Drawn as |
|---|---|---|
| memory_wall | (12,1) | Corkboard x 7.6–16.4, y 0.25–1.95 on back wall; notes pinned in a 10×3 grid, rotated, author-colored pins |
| coffee | (2,1) | Counter + espresso machine + carafe + mugs, steam animated |
| ledger_shelf | (21,1) | Bookcase x 19.7–23.3, two shelves of spines, one glowing ledger |
| desks | (6,5) (10,5) (14,5) | Trapezoid top, monitor w/ code lines in agent color, keyboard, mug, lamp, chair, nameplate, paper stack = context load, husks beside |
| window | (2,10) | Floor-to-near-ceiling glass panel x 0.6–3.8, y 6.8–11.6, real-clock sky, light spill on floor |
| door | (12,11) | Door slab in front wall x 11–13, porthole, light under the door, welcome mat |
| k10_corner | (21,10) | Charging dock: pad, back panel, cable, pulsing LED ring, battery bars, pegboard |
| — | — | Rug under desks, plants, floor lamp, wall clock (real time), poster, baseboards, crown molding |

Back wall band is y 0–2.0 tiles; floor runs y 2.0–13 with plank rows
compressing toward the wall. Agents at y=1 (at the wall/coffee/shelf) stand
on the floor strip in front of the wall furniture — correct, they walked there.

## Integration

1. Add the fields + methods below inside `OfficeView` (uses existing `Paint p`,
   `tx/ty`; adds only `android.graphics.*` types already imported, plus
   `java.util.Calendar` via the existing `java.util.*`).
2. In `onDraw`, delete the floor rect + grid lines, the memory-wall block, the
   five `drawObj` calls, and the desk loop. Replace with:

```java
synchronized(o){
    drawRoomBack(c, o, tile, ox, oy, W, H);
    // ... existing agent loop, unchanged ...
    drawRoomFront(c, o, tile, ox, oy, W, H);
    // ... existing footer ...
}
```

3. Header stays as-is (drawn before the synchronized block); the room starts
   at `oy=70` exactly as before.
4. **Husks**: `drawDesk` takes a `molts` count. Until `Office.Agent` grows a
   real molt/compaction counter, pass `0` — do not derive husks from anything
   else. When the sim tracks it, pass `a.molts` and the shells appear.
5. Optional: delete `drawObj` once nothing calls it.

## Performance notes (Fire TV Stick, ~1 GB RAM, 10 fps tick)

- **Static room is cached to a Bitmap** (`roomCache`), keyed by view size +
  hour bucket. Architecture, planks, cork speckle, book spines, window sky:
  drawn once per hour, blitted per frame. ~1920×1010 ARGB ≈ 7.8 MB — fine.
- Per-frame dynamic work is only: notes (≤30), monitor code lines, steam,
  dock LED pulse, dust motes, husks/nameplates, lighting overlays.
  A few hundred primitives at 10 fps is nothing for this GPU.
- Gradients (sky, lamp pools, vignette) are created inside the cached pass or
  cached in fields; no per-frame allocation in loops. The one allocation per
  frame is the `Calendar` — hoist it if profiling ever cares; it won't.
- `Paint.setShadowLayer` is avoided entirely (software-rendered, slow);
  shadows are translucent offset shapes.
- If the Stick ever struggles, first lever: drop tick to 200 ms. The room is
  mostly still; steam/dust/LED still read fine.

## Code

Drop inside `OfficeView`, after `tx/ty`:

```java
// ---------- room ----------
private Bitmap roomCache; private int cacheW, cacheH, cacheHour = -1;
private RadialGradient vignette; private int vigW, vigH;

private float gx(float x, float tile, float ox){ return ox + x*tile; }
private float gy(float y, float tile, float oy){ return oy + y*tile; }
private void rect(Canvas c,float l,float t,float r,float b,int col){
    p.setStyle(Paint.Style.FILL); p.setColor(col); c.drawRect(l,t,r,b,p); }
private void rr(Canvas c,float l,float t,float r,float b,float rad,int col){
    p.setStyle(Paint.Style.FILL); p.setColor(col); c.drawRoundRect(l,t,r,b,rad,rad,p); }
private void circ(Canvas c,float x,float y,float rad,int col){
    p.setStyle(Paint.Style.FILL); p.setColor(col); c.drawCircle(x,y,rad,p); }
private void ell(Canvas c,float cx,float cy,float rx,float ry,int col){
    p.setStyle(Paint.Style.FILL); p.setColor(col);
    c.drawOval(cx-rx,cy-ry,cx+rx,cy+ry,p); }
private void line(Canvas c,float x1,float y1,float x2,float y2,int col,float w){
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(w); p.setColor(col);
    c.drawLine(x1,y1,x2,y2,p); p.setStyle(Paint.Style.FILL); }
private void text(Canvas c,String s,float cx,float y,float size,int col,boolean bold){
    p.setColor(col); p.setTextSize(size); p.setFakeBoldText(bold);
    c.drawText(s, cx - p.measureText(s)/2f, y, p); p.setFakeBoldText(false); }
// deterministic hash for speckle/grain/spines: stable across frames & cache rebuilds
private int hash(int a,int b){ int h=a*374761393+b*668265263; h=(h^(h>>13))*1274126177; return h^(h>>16); }
private int hourNow(){ return Calendar.getInstance().get(Calendar.HOUR_OF_DAY); }
// 0=night 1=dawn 2=day 3=dusk
private int dayPhase(int h){ return h<5||h>=20?0 : h<8?1 : h<17?2 : 3; }

void drawRoomBack(Canvas c, Office o, float tile, float ox, float oy, int W, int H){
    int hour = hourNow();
    if (roomCache==null || cacheW!=W || cacheH!=H || cacheHour!=hour){
        if (roomCache!=null) roomCache.recycle();
        roomCache = Bitmap.createBitmap(W,H,Bitmap.Config.ARGB_8888);
        Canvas sc = new Canvas(roomCache);
        drawStaticRoom(sc, tile, ox, oy, W, H, hour);
        cacheW=W; cacheH=H; cacheHour=hour;
    }
    c.drawBitmap(roomCache,0,0,null);
    drawNotes(c,o,tile,ox,oy);
    drawDynamicRoom(c,o,tile,ox,oy);
    for (Office.Agent a : o.agents.values())
        if (!a.human && !a.id.equals("k10")) drawDeskState(c,o,a,tile,ox,oy);
}

private void drawStaticRoom(Canvas c,float tile,float ox,float oy,int W,int H,int hour){
    int phase = dayPhase(hour);
    float L=gx(0,tile,ox), R=gx(Office.W,tile,ox), T=gy(0,tile,oy), B=gy(Office.H,tile,oy);
    float wallB = gy(2.0f,tile,oy);                       // back wall / floor seam
    // --- back wall: deep teal, panel seams, crown + baseboard ---
    rect(c,L,T,R,wallB,0xFF14424E);
    for(int i=1;i<12;i++) line(c,gx(i*2,tile,ox),T,gx(i*2,tile,ox),wallB,0xFF0F3540,2);
    rect(c,L,T,R,T+tile*0.12f,0xFF0C2E38);                // crown molding
    rect(c,L,wallB-tile*0.16f,R,wallB,0xFF0C2E38);        // baseboard
    line(c,L,wallB,R,wallB,0xFF2A6B7A,2);
    // --- floor: warm planks, rows compress toward wall (perspective feel) ---
    float y=wallB; int row=0;
    while (y<B){
        float t=(y-wallB)/(B-wallB);
        float rh=tile*(0.34f+0.30f*t);                    // nearer rows taller
        int base = (row%2==0)?0xFF6E4F33:0xFF65482E;
        rect(c,L,y,R,Math.min(B,y+rh),base);
        line(c,L,y,R,y,0xFF4E3520,2);
        for(int s=0;s<7;s++){                             // plank seams, staggered
            float sx=L+((hash(row,s)&0x3FF)/1023f)*(R-L);
            line(c,sx,y,sx,Math.min(B,y+rh),0xFF543A22,2);
        }
        for(int gLine=0;gLine<10;gLine++){                 // grain
            float gx0=L+((hash(row*7,gLine)&0x3FF)/1023f)*(R-L);
            float gy0=y+rh*0.3f+((hash(gLine,row)&0xFF)/255f)*rh*0.4f;
            line(c,gx0,gy0,gx0+tile*(0.5f+((hash(row,gLine*3)&0xFF)/255f)),gy0,0x2E3A2412,1.5f);
        }
        y+=rh; row++;
    }
    // side walls (splayed trapezoids) + floor edge shadow
    Path side=new Path();
    p.setStyle(Paint.Style.FILL); p.setColor(0xFF0F3540);
    side.moveTo(L,T); side.lineTo(L-tile*0.55f,T-tile*0.3f);
    side.lineTo(L-tile*0.55f,B); side.lineTo(L,B); side.close(); c.drawPath(side,p);
    side.reset(); p.setColor(0xFF0D303B);
    side.moveTo(R,T); side.lineTo(R+tile*0.55f,T-tile*0.3f);
    side.lineTo(R+tile*0.55f,B); side.lineTo(R,B); side.close(); c.drawPath(side,p);
    rect(c,L,wallB,R,wallB+tile*0.22f,0x33000000);        // wall shadow on floor
    // --- rug under desks ---
    float rl=gx(3.9f,tile,ox), rt=gy(6.3f,tile,oy), rgt=gx(16.6f,tile,ox), rb=gy(9.4f,tile,oy);
    rr(c,rl,rt,rgt,rb,14,0xFF274E57);
    rr(c,rl+10,rt+10,rgt-10,rb-10,10,0xFF2F5D68);
    rr(c,rl+24,rt+24,rgt-24,rb-24,8,0xFF28525D);
    for(float dx=rl+44;dx<rgt-30;dx+=tile*0.8f){          // rug diamonds
        circ(c,dx,rt+17,3,0xFFC8A86B); circ(c,dx,rb-17,3,0xFFC8A86B);
    }
    drawCorkboard(c,tile,ox,oy);
    drawCoffee(c,tile,ox,oy);
    drawLedgerShelf(c,tile,ox,oy);
    drawPoster(c,tile,ox,oy);
    drawWallClock(c,tile,ox,oy,hour);
    drawWindow(c,tile,ox,oy,phase,hour);
    drawDoor(c,tile,ox,oy,phase);
    drawK10Dock(c,tile,ox,oy);
    drawPlant(c,gx(0.75f,tile,ox),gy(3.1f,tile,oy),tile,1.0f);
    drawPlant(c,gx(23.25f,tile,ox),gy(3.1f,tile,oy),tile,0.85f);
    drawFloorLamp(c,gx(17.6f,tile,ox),gy(8.6f,tile,oy),tile,phase);
    for (Office.Agent a : Office.get(getContext()).agents.values())
        if (!a.human && !a.id.equals("k10")) drawDesk(c,a,tile,ox,oy);
}

private void drawCorkboard(Canvas c,float tile,float ox,float oy){
    float l=gx(7.6f,tile,ox), t=gy(0.22f,tile,oy), r=gx(16.4f,tile,ox), b=gy(1.95f,tile,oy);
    rect(c,l+6,t+8,r+6,b+8,0x55000000);                   // drop shadow
    rr(c,l-8,t-8,r+8,b+8,8,0xFF5A4632);                   // wood frame
    rect(c,l,t,r,b,0xFFB98A56);                           // cork
    for(int i=0;i<420;i++){                               // cork speckle
        float sx=l+((hash(i,11)&0x3FF)/1023f)*(r-l);
        float sy=t+((hash(i,23)&0x3FF)/1023f)*(b-t);
        circ(c,sx,sy,1.6f,(i%3==0)?0xFFA67A48:0xFFC79A64);
    }
    // header plaque
    float pw=tile*3.4f, pcx=(l+r)/2f;
    rr(c,pcx-pw/2,t+6,pcx+pw/2,t+6+tile*0.34f,6,0xFF3A2C1E);
    text(c,"MEMORY WALL",pcx,t+6+tile*0.25f,tile*0.21f,0xFFF2E4C4,true);
}

private void drawNotes(Canvas c,Office o,float tile,float ox,float oy){
    float l=gx(7.85f,tile,ox), t=gy(0.68f,tile,oy);
    float nw=tile*0.68f, nh=tile*0.34f, stepX=tile*0.82f, stepY=tile*0.42f;
    int max=Math.min(o.notes.size(),30);
    for(int i=0;i<max;i++){
        Office.Note n=o.notes.get(i);
        float nx=l+(i%10)*stepX, ny=t+(i/10)*stepY;
        float rot=((hash(i,7)&0xFF)/255f-0.5f)*7f;        // slight rotation, stable
        c.save(); c.rotate(rot,nx+nw/2,ny+nh/2);
        rect(c,nx+3,ny+4,nx+nw+3,ny+nh+4,0x44000000);     // shadow
        int paper=(i%4==0)?0xFFFFE9A8:(i%4==1)?0xFFF6EFDD:(i%4==2)?0xFFDFF0E4:0xFFF3D9D7;
        rect(c,nx,ny,nx+nw,ny+nh,paper);
        for(int ln=0;ln<3;ln++)                           // handwriting scribble
            line(c,nx+5,ny+7+ln*7,nx+nw-6-((hash(i,ln)&0x1F)),ny+7+ln*7,0xFF8A7A5C,1.6f);
        Office.Agent author=o.agents.get(n.author);       // pin in author's color
        circ(c,nx+nw/2,ny+4,4.5f,author!=null?author.color:0xFFC0392B);
        circ(c,nx+nw/2-1.5f,ny+2.5f,1.6f,0xAAFFFFFF);
        c.restore();
    }
    if (o.notes.size()>30)
        text(c,"+"+(o.notes.size()-30)+" more",gx(16.0f,tile,ox),gy(1.9f,tile,oy),tile*0.2f,0xFFF2E4C4,true);
}

private void drawCoffee(Canvas c,float tile,float ox,float oy){
    float l=gx(0.7f,tile,ox), r=gx(3.7f,tile,ox), top=gy(1.55f,tile,oy), bot=gy(2.75f,tile,oy);
    ell(c,(l+r)/2,bot+6,(r-l)/2,tile*0.14f,0x44000000);
    rect(c,l,top,r,bot,0xFF4A3826);                       // counter body
    rect(c,l-6,top-tile*0.14f,r+6,top,0xFF7A5C3E);        // counter top
    line(c,l,top+tile*0.5f,r,top+tile*0.5f,0xFF38291A,2);
    circ(c,l+tile*0.35f,top+tile*0.75f,4,0xFFC8A86B);     // knobs
    circ(c,r-tile*0.35f,top+tile*0.75f,4,0xFFC8A86B);
    float mx=gx(1.55f,tile,ox), my=top;                   // espresso machine
    rr(c,mx-tile*0.42f,my-tile*0.95f,mx+tile*0.42f,my,7,0xFF2B2F33);
    rr(c,mx-tile*0.34f,my-tile*0.85f,mx+tile*0.34f,my-tile*0.55f,5,0xFF3D434A);
    circ(c,mx+tile*0.2f,my-tile*0.7f,4,0xFFFF5A4E);       // power light
    rect(c,mx-tile*0.2f,my-tile*0.42f,mx+tile*0.2f,my-tile*0.3f,0xFF191C1F);
    rr(c,mx-tile*0.16f,my-tile*0.28f,mx+tile*0.16f,my,4,0xFF6B4A2F); // carafe
    rect(c,mx-tile*0.16f,my-tile*0.16f,mx+tile*0.16f,my,0xFF2E1B0E); // coffee in it
    for(int i=0;i<3;i++){                                 // mugs on counter
        float ux=gx(2.55f+i*0.42f,tile,ox);
        rr(c,ux,top-tile*0.26f,ux+tile*0.26f,top,4,
           new int[]{0xFF00C8BE,0xFF7ED957,0xFF5A8CFF}[i]);
    }
    text(c,"COFFEE",(l+r)/2,gy(0.62f,tile,oy),tile*0.2f,0xFF9FD8D2,true);
}

private void drawLedgerShelf(Canvas c,float tile,float ox,float oy){
    float l=gx(19.7f,tile,ox), r=gx(23.3f,tile,ox), t=gy(0.18f,tile,oy), b=gy(2.9f,tile,oy);
    rect(c,l+6,t+8,r+6,b+8,0x55000000);
    rr(c,l,t,r,b,6,0xFF4A3826);
    int[] spine={0xFF7A3B2E,0xFF2E5E6B,0xFF8A6D3B,0xFF3E5A3A,0xFF5A3E6B,0xFF93502F,0xFF31556E};
    for(int shelf=0;shelf<2;shelf++){
        float sy=t+tile*(0.35f+shelf*1.25f), sh=tile*1.0f;
        float x=l+tile*0.18f;
        while(x<r-tile*0.35f){
            float bw=tile*(0.13f+((hash((int)(x*10),shelf)&0xFF)/255f)*0.12f);
            float bh=sh*(0.78f+((hash(shelf,(int)(x*10))&0xFF)/255f)*0.2f);
            rect(c,x,sy+sh-bh,x+bw,sy+sh,spine[Math.abs(hash((int)x,shelf))%spine.length]);
            line(c,x+2,sy+sh-bh+6,x+bw-2,sy+sh-bh+6,0x66F2E4C4,1.5f);
            x+=bw+2.5f;
        }
        rect(c,l+4,sy+sh,r-4,sy+sh+tile*0.1f,0xFF5A4632); // shelf board
    }
    // the ledger itself: one book glows faintly on the top shelf
    float lx=gx(22.55f,tile,ox), ly=t+tile*0.35f;
    rect(c,lx,ly+tile*0.08f,lx+tile*0.3f,ly+tile*1.0f,0xFF8A6D3B);
    rect(c,lx-4,ly+tile*0.08f,lx+tile*0.3f+4,ly+tile*1.0f,0x22FFD98A);
    text(c,"LEDGER",(l+r)/2,gy(3.2f,tile,oy),tile*0.2f,0xFF9FD8D2,true);
}

private void drawPoster(Canvas c,float tile,float ox,float oy){
    float l=gx(17.15f,tile,ox), t=gy(0.35f,tile,oy), r=gx(19.15f,tile,ox), b=gy(1.8f,tile,oy);
    rect(c,l+5,t+6,r+5,b+6,0x55000000);
    rr(c,l,t,r,b,4,0xFFF2EAD6);
    rr(c,l,t,r,t+tile*0.16f,4,0xFF00A89E);
    text(c,"FORGETTING",(l+r)/2,t+tile*0.62f,tile*0.27f,0xFF17323A,true);
    text(c,"IS FREE.",(l+r)/2,t+tile*0.98f,tile*0.27f,0xFF17323A,true);
    text(c,"remembering isn't",(l+r)/2,t+tile*1.28f,tile*0.16f,0xFF7A6A4E,false);
}

private void drawWallClock(Canvas c,float tile,float ox,float oy,int hour){
    float cx=gx(5.6f,tile,ox), cy=gy(1.0f,tile,oy), rad=tile*0.52f;
    circ(c,cx+4,cy+5,rad,0x55000000);
    circ(c,cx,cy,rad,0xFF2B2F33); circ(c,cx,cy,rad*0.88f,0xFFF2EAD6);
    for(int i=0;i<12;i++){
        double a=i*Math.PI/6;
        circ(c,cx+(float)Math.sin(a)*rad*0.72f,cy-(float)Math.cos(a)*rad*0.72f,2.2f,0xFF5A6B70);
    }
    Calendar cal=Calendar.getInstance();
    double ha=((hour%12)+cal.get(Calendar.MINUTE)/60.0)*Math.PI/6;
    double ma=cal.get(Calendar.MINUTE)*Math.PI/30;
    line(c,cx,cy,cx+(float)Math.sin(ha)*rad*0.45f,cy-(float)Math.cos(ha)*rad*0.45f,0xFF17323A,5);
    line(c,cx,cy,cx+(float)Math.sin(ma)*rad*0.68f,cy-(float)Math.cos(ma)*rad*0.68f,0xFF17323A,3.5f);
    circ(c,cx,cy,4,0xFFC0392B);
}

private void drawWindow(Canvas c,float tile,float ox,float oy,int phase,int hour){
    float l=gx(0.6f,tile,ox), t=gy(6.8f,tile,oy), r=gx(3.8f,tile,ox), b=gy(11.6f,tile,oy);
    // light spill on floor (day/dawn/dusk only)
    if (phase!=0){
        Path spill=new Path();
        spill.moveTo(r,t+tile*0.6f); spill.lineTo(gx(7.5f,tile,ox),gy(9.2f,tile,oy));
        spill.lineTo(gx(7.5f,tile,ox),gy(12.2f,tile,oy)); spill.lineTo(r,b);
        spill.close();
        p.setStyle(Paint.Style.FILL);
        p.setColor(phase==2?0x1EFFF3C4:0x2EFFB36B); c.drawPath(spill,p);
    }
    rect(c,l+6,t+8,r+6,b+8,0x55000000);
    rr(c,l-7,t-7,r+7,b+7,8,0xFF3A2C1E);                   // frame
    int skyTop,skyBot;
    switch(phase){
        case 1: skyTop=0xFF7A86B8; skyBot=0xFFF2B879; break;   // dawn
        case 2: skyTop=0xFF7FC4E8; skyBot=0xFFD8EEF6; break;   // day
        case 3: skyTop=0xFF4A4A7A; skyBot=0xFFF08A4B; break;   // dusk
        default: skyTop=0xFF0B1026; skyBot=0xFF1C2A4A;         // night
    }
    p.setShader(new LinearGradient(0,t,0,b,skyTop,skyBot,Shader.TileMode.CLAMP));
    p.setStyle(Paint.Style.FILL); c.drawRect(l,t,r,b,p); p.setShader(null);
    if (phase==0) for(int i=0;i<46;i++){                  // stars
        float sx=l+((hash(i,31)&0x3FF)/1023f)*(r-l);
        float sy=t+((hash(i,47)&0x3FF)/1023f)*(b-t)*0.7f;
        circ(c,sx,sy,(i%5==0)?2.2f:1.3f,0xCCFFFFFF);
    }
    // sun/moon tracks across the glass by hour
    float frac=((hour%24)/24f);
    float sunX=l+(r-l)*(0.15f+0.7f*((hour>=6&&hour<=19)?(hour-6)/13f:frac));
    float sunY=t+(b-t)*(phase==0?0.2f:0.45f-0.3f*(float)Math.sin(Math.PI*Math.max(0,Math.min(1,(hour-6)/13f))));
    if (phase==0){ circ(c,sunX,sunY,tile*0.3f,0xFFF2EAD6);
                   circ(c,sunX+tile*0.13f,sunY-tile*0.07f,tile*0.25f,skyTop); }
    else { circ(c,sunX,sunY,tile*0.42f,0x33FFD98A);
           circ(c,sunX,sunY,tile*0.3f,phase==2?0xFFFFF3C4:0xFFFFB36B); }
    // distant hills + a couple of lit windows at night (Buckhannon out there)
    Path hills=new Path();
    hills.moveTo(l,b); hills.lineTo(l,b-tile*0.9f);
    hills.quadTo(l+(r-l)*0.35f,b-tile*1.5f,l+(r-l)*0.6f,b-tile*0.8f);
    hills.quadTo(l+(r-l)*0.85f,b-tile*1.2f,r,b-tile*0.6f);
    hills.lineTo(r,b); hills.close();
    p.setStyle(Paint.Style.FILL); p.setColor(phase==0?0xFF0E1A2E:0xFF3E6B57); c.drawPath(hills,p);
    if (phase==0) for(int i=0;i<7;i++)
        rect(c,l+((hash(i,61)&0x3FF)/1023f)*(r-l),b-tile*(0.35f+((hash(i,67)&0xFF)/255f)*0.5f),
             l+((hash(i,61)&0x3FF)/1023f)*(r-l)+5,b-tile*(0.35f+((hash(i,67)&0xFF)/255f)*0.5f)+6,0xFFFFD98A);
    line(c,(l+r)/2,t,(l+r)/2,b,0xFF3A2C1E,7);             // mullions
    line(c,l,(t+b)/2,r,(t+b)/2,0xFF3A2C1E,7);
    rect(c,l-12,b+7,r+12,b+7+tile*0.16f,0xFF5A4632);      // sill
    drawPlant(c,r-tile*0.35f,b+tile*0.1f,tile,0.55f);
}

private void drawDoor(Canvas c,float tile,float ox,float oy,int phase){
    float l=gx(11.0f,tile,ox), t=gy(9.55f,tile,oy), r=gx(13.0f,tile,ox), b=gy(12.85f,tile,oy);
    rr(c,gx(10.55f,tile,ox),gy(12.55f,tile,oy),gx(13.45f,tile,ox),gy(13.0f,tile,oy),8,0xFF5A3B3B); // mat
    text(c,"WELCOME",gx(12,tile,ox),gy(12.92f,tile,oy),tile*0.17f,0xFFD8C4A8,true);
    rr(c,l-8,t-8,r+8,b,8,0xFF3A2C1E);                     // frame
    rr(c,l,t,r,b,5,0xFF6E4F33);                           // slab
    rr(c,l+tile*0.22f,t+tile*0.25f,r-tile*0.22f,t+tile*1.35f,6,0xFF65482E);
    rr(c,l+tile*0.22f,t+tile*1.7f,r-tile*0.22f,b-tile*0.3f,6,0xFF65482E);
    float px=(l+r)/2, py=t+tile*0.8f;                     // porthole
    circ(c,px,py,tile*0.34f,0xFFC8A86B);
    circ(c,px,py,tile*0.27f,phase==0?0xFF1C2A4A:0xFFBFE0EE);
    circ(c,r-tile*0.3f,t+tile*1.62f,7,0xFFC8A86B);        // knob
    rect(c,l,b-5,r,b,phase==0?0xAAFFD98A:0x553A2C1E);     // light under door
}

private void drawK10Dock(Canvas c,float tile,float ox,float oy){
    float cx=gx(21,tile,ox), base=gy(11.15f,tile,oy);
    ell(c,cx,base+8,tile*1.55f,tile*0.34f,0x44000000);
    rr(c,gx(19.9f,tile,ox),gy(8.7f,tile,oy),gx(22.1f,tile,ox),gy(10.1f,tile,oy),8,0xFF2B2F33); // back panel
    for(int i=0;i<4;i++) for(int j=0;j<3;j++)             // pegboard holes
        circ(c,gx(20.25f+i*0.5f,tile,ox),gy(8.95f+j*0.42f,tile,oy),2.5f,0xFF454C54);
    text(c,"K10 DOCK",cx,gy(8.55f,tile,oy),tile*0.19f,0xFF9FD8D2,true);
    ell(c,cx,base,tile*1.4f,tile*0.3f,0xFF23282D);        // charging pad
    ell(c,cx,base,tile*1.05f,tile*0.21f,0xFF31383F);
    Path cable=new Path();                                // cable curling off pad
    cable.moveTo(cx+tile*1.2f,base);
    cable.cubicTo(cx+tile*1.9f,base+tile*0.3f,cx+tile*1.5f,base+tile*0.75f,cx+tile*2.1f,base+tile*0.8f);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(4); p.setColor(0xFF191C1F);
    c.drawPath(cable,p); p.setStyle(Paint.Style.FILL);
}

private void drawPlant(Canvas c,float cx,float baseY,float tile,float s){
    ell(c,cx,baseY+4,tile*0.34f*s,tile*0.1f*s,0x44000000);
    Path pot=new Path();
    pot.moveTo(cx-tile*0.3f*s,baseY-tile*0.5f*s); pot.lineTo(cx+tile*0.3f*s,baseY-tile*0.5f*s);
    pot.lineTo(cx+tile*0.22f*s,baseY); pot.lineTo(cx-tile*0.22f*s,baseY); pot.close();
    p.setStyle(Paint.Style.FILL); p.setColor(0xFF9A5638); c.drawPath(pot,p);
    rect(c,cx-tile*0.32f*s,baseY-tile*0.58f*s,cx+tile*0.32f*s,baseY-tile*0.46f*s,0xFFB06A44);
    for(int i=0;i<9;i++){                                 // leaves
        double a=-Math.PI/2+(i-4)*0.34;
        float len=tile*(0.55f+((hash(i,(int)cx)&0xFF)/255f)*0.45f)*s;
        float ex=cx+(float)Math.cos(a)*len, ey=baseY-tile*0.55f*s+(float)Math.sin(a)*len;
        line(c,cx,baseY-tile*0.55f*s,ex,ey,0xFF2E6B45,3.5f*s);
        ell(c,ex,ey,tile*0.13f*s,tile*0.07f*s,i%2==0?0xFF3E8A57:0xFF35784B);
    }
}

private void drawFloorLamp(Canvas c,float cx,float baseY,float tile,int phase){
    ell(c,cx,baseY+4,tile*0.3f,tile*0.09f,0x44000000);
    line(c,cx,baseY,cx,baseY-tile*1.9f,0xFF2B2F33,5);
    Path shade=new Path();
    shade.moveTo(cx-tile*0.34f,baseY-tile*1.9f); shade.lineTo(cx+tile*0.34f,baseY-tile*1.9f);
    shade.lineTo(cx+tile*0.24f,baseY-tile*2.45f); shade.lineTo(cx-tile*0.24f,baseY-tile*2.45f);
    shade.close();
    p.setStyle(Paint.Style.FILL);
    p.setColor(phase==0||phase==3?0xFFF2C879:0xFFD8C4A8); c.drawPath(shade,p);
}

private void drawDesk(Canvas c,Office.Agent a,float tile,float ox,float oy){
    float cx=tx(a.deskX,tile,ox), cy=ty(a.deskY,tile,oy);
    ell(c,cx,cy+tile*0.78f,tile*1.15f,tile*0.2f,0x44000000);
    // chair (behind desk, agent sits in front of monitor visually)
    rr(c,cx-tile*0.42f,cy+tile*0.42f,cx+tile*0.42f,cy+tile*0.95f,12,0xFF2E3A42);
    rr(c,cx-tile*0.42f,cy+tile*0.42f,cx+tile*0.42f,cy+tile*0.58f,12,0xFF3A4A54);
    // legs + front face
    rect(c,cx-tile*1.02f,cy+tile*0.3f,cx-tile*0.88f,cy+tile*0.8f,0xFF4A3826);
    rect(c,cx+tile*0.88f,cy+tile*0.3f,cx+tile*1.02f,cy+tile*0.8f,0xFF4A3826);
    rect(c,cx-tile*1.05f,cy+tile*0.28f,cx+tile*1.05f,cy+tile*0.52f,0xFF5A4632);
    // trapezoid top (perspective)
    Path top=new Path();
    top.moveTo(cx-tile*0.92f,cy-tile*0.28f); top.lineTo(cx+tile*0.92f,cy-tile*0.28f);
    top.lineTo(cx+tile*1.05f,cy+tile*0.3f); top.lineTo(cx-tile*1.05f,cy+tile*0.3f);
    top.close();
    p.setStyle(Paint.Style.FILL); p.setColor(0xFF7A5C3E); c.drawPath(top,p);
    line(c,cx-tile*0.92f,cy-tile*0.28f,cx+tile*0.92f,cy-tile*0.28f,0xFF93744E,2.5f);
    // monitor
    float mw=tile*0.95f, mh=tile*0.62f, mx=cx-mw/2, my=cy-tile*1.02f;
    rect(c,cx-4,my+mh,cx+4,cy-tile*0.24f,0xFF23282D);
    rr(c,mx-5,my-5,mx+mw+5,my+mh+5,6,0xFF191C1F);
    rect(c,mx,my,mx+mw,my+mh,0xFF0D1B22);                 // screen (code drawn dynamic)
    // keyboard + mug + desk lamp
    rr(c,cx-tile*0.42f,cy+tile*0.02f,cx+tile*0.42f,cy+tile*0.2f,4,0xFF2B2F33);
    for(int i=0;i<8;i++) rect(c,cx-tile*0.36f+i*tile*0.095f,cy+tile*0.06f,
                              cx-tile*0.36f+i*tile*0.095f+tile*0.06f,cy+tile*0.1f,0xFF454C54);
    rr(c,cx+tile*0.58f,cy-tile*0.12f,cx+tile*0.82f,cy+tile*0.14f,4,a.color);
    line(c,cx-tile*0.78f,cy-tile*0.2f,cx-tile*0.6f,cy-tile*0.72f,0xFF2B2F33,4);
    circ(c,cx-tile*0.58f,cy-tile*0.76f,tile*0.13f,0xFFF2C879);
    // nameplate on front face
    rr(c,cx-tile*0.5f,cy+tile*0.31f,cx+tile*0.5f,cy+tile*0.49f,4,0xFFC8A86B);
}

// Per-frame desk state: monitor life, paper stack, husks, absence warmth.
// molts: pass a real sim counter when it exists; 0 until then. Never fake it.
private void drawDeskState(Canvas c,Office o,Office.Agent a,float tile,float ox,float oy){
    drawDeskState(c,o,a,tile,ox,oy,0);
}
private void drawDeskState(Canvas c,Office o,Office.Agent a,float tile,float ox,float oy,int molts){
    float cx=tx(a.deskX,tile,ox), cy=ty(a.deskY,tile,oy);
    long now=System.currentTimeMillis();
    // monitor: code lines in agent color when present & home-ish; sleep when gone
    float mw=tile*0.95f, mh=tile*0.62f, mx=cx-mw/2, my=cy-tile*1.02f;
    if (a.present){
        for(int ln=0;ln<6;ln++){
            float w=mw*(0.3f+((hash(ln,(int)(now/900)+a.id.hashCode())&0xFF)/255f)*0.6f);
            rect(c,mx+7+((ln%3)*tile*0.09f),my+8+ln*(mh-14)/6f,
                 mx+7+((ln%3)*tile*0.09f)+w,my+11+ln*(mh-14)/6f,
                 ln==0?a.color:0xFF7FB8B2);
        }
        rect(c,mx,my,mx+mw,my+mh,0x14FFFFFF);             // screen sheen
    } else {
        text(c,"z z",cx,my+mh*0.62f,tile*0.24f,0xFF5A7A84,true);
    }
    // paper stack = context load (kept from v0.1, now with shadow + lean)
    int sheets=a.contextLoad/10;
    for(int i=0;i<sheets;i++){
        float lean=i*1.1f;
        rect(c,cx+tile*0.5f+lean,cy+tile*0.12f-i*4.5f,
             cx+tile*0.86f+lean,cy+tile*0.16f-i*4.5f,i==sheets-1?0xFFF6EFDD:0xFFDCD4BE);
    }
    if (a.contextLoad>=85)                                // stack about to molt: warning tint
        text(c,"!",cx+tile*0.68f,cy-tile*0.35f,tile*0.3f,0xFFFFB36B,true);
    // molt husks: translucent shells slumped beside the desk
    int shown=Math.min(molts,3);
    for(int i=0;i<shown;i++){
        float hx=cx-tile*1.35f-i*tile*0.34f, hy=cy+tile*0.72f;
        ell(c,hx,hy,tile*0.24f,tile*0.1f,0x33000000);
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3);
        p.setColor((a.color&0x00FFFFFF)|0x66000000);
        c.drawArc(hx-tile*0.24f,hy-tile*0.52f,hx+tile*0.24f,hy+tile*0.12f,180,180,false,p);
        p.setStyle(Paint.Style.FILL);
        circ(c,hx-tile*0.09f,hy-tile*0.34f,2.6f,0x660D1B22);
        circ(c,hx+tile*0.09f,hy-tile*0.34f,2.6f,0x660D1B22);
    }
    if (molts>3) text(c,"+"+(molts-3),cx-tile*2.15f,cy+tile*0.72f,tile*0.2f,0xFF9FD8D2,false);
    // nameplate text (dims when gone)
    text(c,a.name.toUpperCase(Locale.US),cx,cy+tile*0.45f,tile*0.17f,
         a.present?0xFF3A2C1E:0xFF8A7A5C,true);
    // empty-desk warmth: mug steam thins with time since last seen
    if (!a.present){
        long gapMin=(now-a.lastSeen)/60000;
        if (gapMin<45) drawSteam(c,cx+tile*0.7f,cy-tile*0.16f,tile,now,
                                   1f-gapMin/45f,a.id.hashCode());
    } else {
        drawSteam(c,cx+tile*0.7f,cy-tile*0.16f,tile,now,0.8f,a.id.hashCode());
    }
}

private void drawSteam(Canvas c,float x,float y,float tile,long now,float strength,int seed){
    if (strength<=0.03f) return;
    for(int i=0;i<3;i++){
        float ph=((now/1400f)+i*0.33f+(seed&0xF)*0.07f)%1f;
        float sx=x+(float)Math.sin((ph*5)+i*2.1)*tile*0.06f;
        float sy=y-ph*tile*0.55f;
        int alpha=(int)(90*strength*(1f-ph));
        circ(c,sx,sy,tile*(0.05f+ph*0.07f),(alpha<<24)|0xFFFFFF);
    }
}

private void drawDynamicRoom(Canvas c,Office o,float tile,float ox,float oy){
    long now=System.currentTimeMillis();
    int phase=dayPhase(hourNow());
    // coffee steam
    drawSteam(c,gx(1.55f,tile,ox),gy(1.2f,tile,oy),tile,now,0.9f,7);
    // K10 dock LED ring pulse + battery bars
    float cx=gx(21,tile,ox), base=gy(11.15f,tile,oy);
    float pulse=0.5f+0.5f*(float)Math.sin(now/600.0);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3.5f);
    p.setColor(((int)(90+140*pulse)<<24)|0xFFA03C);
    c.drawOval(cx-tile*1.22f,base-tile*0.26f,cx+tile*1.22f,base+tile*0.26f,p);
    p.setStyle(Paint.Style.FILL);
    Office.Agent k10=o.agents.get("k10");
    boolean docked=k10!=null && k10.present && k10.x==21 && k10.y==10;
    for(int i=0;i<4;i++)
        rect(c,gx(20.35f+i*0.34f,tile,ox),gy(10.35f,tile,oy),
             gx(20.35f+i*0.34f,tile,ox)+tile*0.24f,gy(10.58f,tile,oy),
             docked?0xFF7ED957:0xFF454C54);
    // dust motes in window light (daytime) / lamp glow (night)
    if (phase!=0){
        for(int i=0;i<26;i++){
            float ph=((now/9000f)+((hash(i,83)&0xFF)/255f))%1f;
            float mx=gx(3.9f,tile,ox)+ph*tile*3.4f;
            float my=gy(7.4f,tile,oy)+((hash(i,89)&0x3FF)/1023f)*tile*4.2f
                     +(float)Math.sin(now/1600.0+i)*4f;
            circ(c,mx,my,1.8f,0x55FFF3C4);
        }
    }
}

// Lighting + vignette, drawn AFTER agents so the room's light falls on them.
void drawRoomFront(Canvas c, Office o, float tile, float ox, float oy, int W, int H){
    int phase=dayPhase(hourNow());
    // ambient tint by phase
    int tint = phase==0?0x2E16264A : phase==1?0x18FFB36B : phase==3?0x22F08A4B : 0x00000000;
    if (tint!=0) rect(c,0,oy,W,H,tint);
    // lamp pools (desks, coffee, floor lamp) -- stronger at night
    int poolAlpha = phase==0?70 : phase==2?22 : 45;
    lampPool(c,tx(6,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,tx(10,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,tx(14,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,gx(2.2f,tile,ox),gy(1.6f,tile,oy),tile*2.0f,poolAlpha);
    lampPool(c,gx(17.6f,tile,ox),gy(6.4f,tile,oy),tile*2.4f,poolAlpha);
    lampPool(c,gx(21,tile,ox),gy(10.2f,tile,oy),tile*1.9f,poolAlpha/2); // dock glow
    // vignette
    if (vignette==null || vigW!=W || vigH!=H){
        vignette=new RadialGradient(W/2f,H/2f,Math.max(W,H)*0.72f,
            0x00000000,0x66000000,Shader.TileMode.CLAMP);
        vigW=W; vigH=H;
    }
    p.setShader(vignette); p.setStyle(Paint.Style.FILL);
    c.drawRect(0,0,W,H,p); p.setShader(null);
}

private void lampPool(Canvas c,float cx,float cy,float rad,int alpha){
    RadialGradient g=new RadialGradient(cx,cy,rad,
        (alpha<<24)|0xFFD98A,0x00FFD98A,Shader.TileMode.CLAMP);
    p.setShader(g); p.setStyle(Paint.Style.FILL);
    c.drawCircle(cx,cy,rad,p); p.setShader(null);
}
```

## Notes for the integrator

- `drawStaticRoom` reads agents for desk placement — desk *furniture* is
  static even though desk *state* is dynamic. If agents are ever added at
  runtime, invalidate `roomCache` (`cacheHour=-1`) on roster change.
- The wall clock is in the static cache, so its minute hand updates hourly.
  Move `drawWallClock` to `drawDynamicRoom` if that ever bothers anyone;
  it's ~20 primitives.
- `lampPool` allocates a gradient per call (6/frame at 10 fps — negligible,
  but cache by radius if you want it pristine).
- Header/footer untouched. The room's top edge is `oy=70` as before; side-wall
  trapezoids bleed 0.55 tile into the letterbox margin, which is intentional —
  the room should feel bigger than its grid.
- Everything is tile-relative, so 720p and 1080p Fire TV outputs both work;
  text sizes scale with `tile` instead of the old fixed px.
