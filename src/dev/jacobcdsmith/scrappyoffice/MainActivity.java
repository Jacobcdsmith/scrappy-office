package dev.jacobcdsmith.scrappyoffice;

import android.app.Activity;
import android.content.*;
import android.graphics.*;
import android.net.wifi.WifiManager;
import android.os.*;
import android.view.*;
import java.text.SimpleDateFormat;
import java.util.*;

// v0.6 renderer: hybrid layout (room left, real-state right rail) + warmth
// (lamp pools, string lights, plants, time-of-day window) + D-pad inspector.
// Draw order: room back -> sprites -> room front (lighting) -> HUD/rail.
// The simulation is the truth; this only illustrates it.
public class MainActivity extends Activity {
    private OfficeView view;
    protected void onCreate(Bundle b){
        super.onCreate(b);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        startForegroundService(new Intent(this,OfficeService.class));
        view=new OfficeView(this); setContentView(view);
        view.setFocusable(true); view.setFocusableInTouchMode(true); view.requestFocus();
    }
    // D-pad inspector: focus ring + card only. No commanding agents from the TV.
    public boolean onKeyDown(int code,KeyEvent e){
        if(view!=null && view.handleKey(code)) return true;
        return super.onKeyDown(code,e);
    }
    protected void onResume(){ super.onResume(); view.requestFocus();
        view.removeCallbacks(view.tick); view.postDelayed(view.tick,33); }
    protected void onPause(){ super.onPause(); view.removeCallbacks(view.tick); }

    class OfficeView extends View {
        final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
        final Map<String,float[]> drawPos=new HashMap<>();
        final Runnable tick=new Runnable(){ public void run(){ invalidate(); postDelayed(this,33);} };
        OfficeView(Context c){ super(c); }
        // Presence truth: here = flagged present AND seen within 30 min.
        boolean isHere(Office.Agent a,long now){
            if(a.id.equals("janitor")) return true;
            return a.present && now-a.lastSeen<=Office.PRESENCE_GAP_MS;
        }
        float tx(int gx,float tile,float ox){ return ox+(gx+0.5f)*tile; }
        float ty(int gy,float tile,float oy){ return oy+(gy+0.5f)*tile; }

        protected void onDraw(Canvas c){
            Office o=Office.get(getContext());
            int W=getWidth(),H=getHeight();
            long now=System.currentTimeMillis();
            float dt=lastFrameMs==0?0.033f:Math.min(0.1f,(now-lastFrameMs)/1000f);
            lastFrameMs=now;
            float u=H/1080f;
            c.drawColor(0xFF0A1A20);
            // v0.6 hybrid bones: room left, right rail (368u) from real sim state.
            float railW=368*u;
            float tile=Math.min((W-railW-56*u)/(float)Office.W,(H-178*u)/(float)Office.H)*0.985f;
            float oy=108*u+((H-178*u)-tile*Office.H)/2f;
            float ox=34*u;
            roomLeft=ox; roomRight=ox+tile*Office.W; roomTop=oy; roomBottom=oy+tile*Office.H;
            lastTile=tile; lastOx=ox; lastOy=oy;
            Map<String,float[]> screenPos=new HashMap<>();
            synchronized(o){
                updateHud(o,now);
                drawRoomBack(c,o,tile,ox,oy,W,H);
                // note-pin pop overlay (positions mirror room drawNotes)
                for(int i=0;i<Math.min(o.notes.size(),30);i++){
                    float nx=gx(7.85f,tile,ox)+(i%10)*tile*0.82f;
                    float ny=gy(0.68f,tile,oy)+(i/10)*tile*0.42f;
                    drawNotePop(c,i,nx,ny,tile*0.68f,tile*0.34f,u,now);
                }
                // bodies
                for(Office.Agent a:o.agents.values()){
                    if(a.archived) continue;
                    float[] dp=drawPos.get(a.id);
                    if(dp==null){ dp=new float[]{a.x,a.y}; drawPos.put(a.id,dp); }
                    float prevX=dp[0], prevY=dp[1];
                    dp[0]+=(a.x-dp[0])*0.12f; dp[1]+=(a.y-dp[1])*0.12f;
                    float cx=tx(0,tile,ox)+(dp[0])*tile, cy=oy+(dp[1]+0.5f)*tile;
                    screenPos.put(a.id,new float[]{cx,cy});
                    if(!isHere(a,now)){
                        drawAbsent(c,a,tx(a.deskX,tile,ox),ty(a.deskY,tile,oy),tile,now);
                        continue;
                    }
                    boolean moving=Math.abs(a.x-prevX)+Math.abs(a.y-prevY)>0.06f;
                    boolean atDesk=(a.x==a.deskX && a.y==a.deskY && !a.human);
                    int pose=moving?POSE_WALK
                            :atDesk?POSE_TYPE
                            :(a.status!=null && !a.status.isEmpty())?POSE_WAVE
                            :POSE_IDLE;
                    if(a.id.equals("janitor")){
                        c.save(); c.translate(cx,cy+tile*0.55f); c.scale(1.15f,1.15f);
                        c.translate(-cx,-(cy+tile*0.55f));
                        drawJanitor(c,a,cx,cy,tile,o.janitorWorking,now); c.restore();
                        continue;
                    }
                    drawPresenceFx(c,a,cx,cy,tile,u);
                    float[] pt=presenceTransform(a);
                    c.save();
                    c.translate(cx,cy+tile*0.55f); c.scale(pt[1]*1.15f,pt[1]*1.15f); // +15% sprite (UI eval)
                    c.translate(-cx,-(cy+tile*0.55f));
                    drawAgentSprite(c,a,cx,cy,tile,pose,now);
                    c.restore();
                    drawHusk(c,tx(a.deskX,tile,ox),ty(a.deskY,tile,oy),tile,a.color,huskCount(a.id),now);
                }
                drawRoomFront(c,o,tile,ox,oy,W,H);
                // HUD per-agent (above lighting)
                for(Office.Agent a:o.agents.values()){
                    if(a.archived) continue;
                    if(!isHere(a,now)) continue;
                    float[] sp2=screenPos.get(a.id);
                    float cx=sp2[0], cy=sp2[1];
                    float bob=(float)Math.sin(now/450.0+a.id.hashCode())*2f;
                    float alpha=presenceTransform(a)[0];
                    if(alpha>0.03f){
                        boolean bottomRow=a.y>=11;   // nameplate flips above, ticker would clip it
                        drawNameplate(c,a,cx,bottomRow?cy-tile*2.2f:cy+tile*0.62f,u,alpha);
                        drawBubble(c,a,cx,cy,tile,bottomRow,u,now);
                        drawAttention(c,a,cx,Math.max(roomTop+64*u,cy-tile*2.0f),u,now);
                        float tagY=Math.max(roomTop+20*u,cy-tile*2.35f);
                        if(a.pending) text(c,"PENDING GUEST",cx,tagY,15*u,0xFFFFB36B,true);
                        else if(a.guest&&!a.core) text(c,"GUEST",cx,tagY,15*u,0xFF9FD8D2,true);
                    }
                }
                buildFocus(o,now);
                drawFocusRing(c,tile,ox,oy,u,now);
                drawRightRail(c,o,W,H,u,now);
                if(inspectorOpen) drawInspector(c,o,W,H,u,now);
            }
            drawFloaters(c,tile,ox,oy,u,now);
            drawHeader(c,o,W,u,now);
            if(!OfficeService.apiUp){
                p.setStyle(Paint.Style.FILL); p.setColor(0xE6B3261E);
                c.drawRect(0,96*u,W,132*u,p);
                p.setTypeface(SANS_B); p.setTextSize(24*u); p.setColor(0xFFF2F2E6);
                String s="API DOWN — office is a picture right now (retrying)";
                c.drawText(s,(W-p.measureText(s))/2,121*u,p);
            }
            drawTicker(c,o,W,H,u,now,dt);
            p.setLetterSpacing(0f); p.setTypeface(SANS); p.setShader(null);
        }

// ---------- room lane ----------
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
    drawComponents(c,o,tile,ox,oy);
    for (Office.Agent a : o.agents.values())
        if (!a.human && a.hasDesk && !a.archived && !a.id.equals("k10") && !a.id.equals("janitor")){
            if(!a.core) drawDesk(c,a,tile,ox,oy);   // BYOA desks aren't in static cache
            drawDeskState(c,o,a,tile,ox,oy);
        }
}

private void drawStaticRoom(Canvas c,float tile,float ox,float oy,int W,int H,int hour){
    int phase = dayPhase(hour);
    float L=gx(0,tile,ox), R=gx(Office.W,tile,ox), T=gy(0,tile,oy), B=gy(Office.H,tile,oy);
    float wallB = gy(2.0f,tile,oy);                       // back wall / floor seam
    // --- back wall: deep teal, panel seams, crown + baseboard ---
    rect(c,L,T,R,wallB,0xFF174650);
    for(int i=1;i<12;i++) line(c,gx(i*2,tile,ox),T,gx(i*2,tile,ox),wallB,0xFF0F3540,2);
    rect(c,L,T,R,T+tile*0.12f,0xFF0C2E38);                // crown molding
    rect(c,L,wallB-tile*0.16f,R,wallB,0xFF0C2E38);        // baseboard
    line(c,L,wallB,R,wallB,0xFF2A6B7A,2);
    // --- floor: warm planks, rows compress toward wall (perspective feel) ---
    float y=wallB; int row=0;
    while (y<B){
        float t=(y-wallB)/(B-wallB);
        float rh=tile*(0.34f+0.30f*t);                    // nearer rows taller
        int base = (row%2==0)?0xFF775636:0xFF6C4D30; // v0.6 warmer wood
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
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2.5f); p.setColor(0x66C8A86B);
    c.drawRoundRect(rl+16,rt+16,rgt-16,rb-16,10,10,p); p.setStyle(Paint.Style.FILL);
    for(float dx=rl+44;dx<rgt-30;dx+=tile*0.8f){          // rug diamonds
        circ(c,dx,rt+17,3,0xFFC8A86B); circ(c,dx,rb-17,3,0xFFC8A86B);
    }
    drawStringLights(c,tile,ox,oy,phase); // behind fixtures: glow in the gaps, plaque stays clean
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
    drawPlant(c,gx(0.85f,tile,ox),gy(12.78f,tile,oy),tile,0.78f); // floor plant, window corner
    drawHangingPlant(c,gx(0.72f,tile,ox),gy(0.62f,tile,oy),tile);
    drawFloorLamp(c,gx(22.8f,tile,ox),gy(8.2f,tile,oy),tile,phase);
    for (Office.Agent a : Office.get(getContext()).agents.values())
        if (!a.human && !a.id.equals("k10") && !a.id.equals("janitor")) drawDesk(c,a,tile,ox,oy);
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
    text(c,"MEMORY WALL",pcx,t+6+tile*0.27f,tile*0.24f,0xFFF2E4C4,true);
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
    if (phase==0){ circ(c,sunX,sunY,tile*0.58f,0x2EF2EAD6); // moon glow pool on the glass
                   circ(c,sunX,sunY,tile*0.42f,0x33F2EAD6);
                   circ(c,sunX,sunY,tile*0.3f,0xFFF2EAD6);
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
    if (o.isHere(a)){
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
         o.isHere(a)?0xFF3A2C1E:0xFF8A7A5C,true);
    // empty-desk warmth: mug steam thins with time since last seen
    if (!o.isHere(a)){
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
    boolean docked=k10!=null && o.isHere(k10) && k10.x==21 && k10.y==10;
    for(int i=0;i<4;i++)
        rect(c,gx(20.35f+i*0.34f,tile,ox),gy(10.35f,tile,oy),
             gx(20.35f+i*0.34f,tile,ox)+tile*0.24f,gy(10.58f,tile,oy),
             docked?0xFF7ED957:0xFF454C54);
    {   // slow clouds across the window glass
        float wl=gx(0.6f,tile,ox), wt=gy(6.8f,tile,oy), wr=gx(3.8f,tile,ox), wb=gy(11.6f,tile,oy);
        c.save(); c.clipRect(wl,wt,wr,wb);
        int cloudCol=phase==0?0x26C8D8E8:(phase==2?0x66FFFFFF:0x40FFD8B0);
        for(int i=0;i<3;i++){
            float span=(wr-wl)+tile*2.4f;
            float cxp=wl-tile*1.2f+(((now/(26000f+i*9000f))+i*0.37f)%1f)*span;
            float cyp=wt+(wb-wt)*(0.18f+i*0.24f);
            ell(c,cxp,cyp,tile*0.72f,tile*0.2f,cloudCol);
            ell(c,cxp+tile*0.45f,cyp+tile*0.08f,tile*0.5f,tile*0.15f,cloudCol);
            ell(c,cxp-tile*0.45f,cyp+tile*0.09f,tile*0.44f,tile*0.13f,cloudCol);
        }
        c.restore();
    }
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
    int tint = phase==0?0x2618223E : phase==1?0x18FFB36B : phase==3?0x22F08A4B : 0x00000000;
    if (tint!=0) rect(c,0,oy,W,H,tint);
    // lamp pools (desks, coffee, floor lamp) -- stronger at night
    int poolAlpha = phase==0?88 : phase==2?26 : 56; // v0.6 warmer lamp pools
    lampPool(c,tx(6,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,tx(10,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,tx(14,tile,ox),ty(5,tile,oy)-tile*0.6f,tile*2.6f,poolAlpha);
    lampPool(c,gx(2.2f,tile,ox),gy(1.6f,tile,oy),tile*2.0f,poolAlpha);
    lampPool(c,gx(22.8f,tile,ox),gy(6.0f,tile,oy),tile*2.4f,poolAlpha);
    lampPool(c,gx(21,tile,ox),gy(10.2f,tile,oy),tile*1.9f,poolAlpha/2); // dock glow
    lampPool(c,tx(10,tile,ox),ty(8,tile,oy),tile*2.9f,poolAlpha*3/4);    // meeting-table pendant pool
    lampPool(c,gx(12,tile,ox),gy(1.2f,tile,oy),tile*3.2f,poolAlpha/2);   // memory-wall wash
    lampPool(c,gx(4,tile,ox),gy(0.5f,tile,oy),tile*2.2f,poolAlpha/3);    // string lights
    lampPool(c,gx(12,tile,ox),gy(0.5f,tile,oy),tile*2.2f,poolAlpha/3);
    lampPool(c,gx(20,tile,ox),gy(0.5f,tile,oy),tile*2.2f,poolAlpha/3);
    lampPool(c,gx(2.2f,tile,ox),gy(9.2f,tile,oy),tile*2.4f,phase==0?30:poolAlpha/3); // window moon/day spill
    // vignette
    if (vignette==null || vigW!=W || vigH!=H){
        vignette=new RadialGradient(W/2f,H/2f,Math.max(W,H)*0.72f,
            0x00000000,0x5C140B04,Shader.TileMode.CLAMP); // warm vignette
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


// ---------- v0.3 components: functional furniture ----------
// Every object here is sim truth: counts, flags, growth all come from Office.
private void badge(Canvas c,float cx,float cy,float tile,int n,int col){
    if(n<=0) return;
    circ(c,cx,cy,tile*0.21f,col);
    text(c,""+n,cx,cy+tile*0.075f,tile*0.22f,0xFFFFFFFF,true);
}
private void drawComponents(Canvas c,Office o,float tile,float ox,float oy){
    long now=System.currentTimeMillis();
    // --- WATER COOLER (1,5): blue bottle, rising bubbles, gossip badge ---
    {
        float cx=tx(1,tile,ox), base=gy(6.1f,tile,oy);
        ell(c,cx,base+4,tile*0.42f,tile*0.11f,0x44000000);
        rr(c,cx-tile*0.34f,base-tile*1.05f,cx+tile*0.34f,base,7,0xFFD8DEE2);      // body
        rect(c,cx-tile*0.34f,base-tile*1.05f,cx+tile*0.34f,base-tile*0.92f,0xFFB9C4CC);
        rr(c,cx-tile*0.2f,base-tile*0.78f,cx+tile*0.2f,base-tile*0.42f,5,0xFF9AA7B0); // taps recess
        circ(c,cx-tile*0.1f,base-tile*0.68f,4.5f,0xFF3E8AC2);
        circ(c,cx+tile*0.1f,base-tile*0.68f,4.5f,0xFFC0392B);
        // bottle
        rr(c,cx-tile*0.3f,base-tile*2.05f,cx+tile*0.3f,base-tile*1.18f,10,0xFF7FC4E8);
        rect(c,cx-tile*0.3f,base-tile*1.75f,cx+tile*0.3f,base-tile*1.18f,0xFF4FA8D8);
        rect(c,cx-tile*0.13f,base-tile*1.18f,cx+tile*0.13f,base-tile*1.02f,0xFF4FA8D8);
        line(c,cx-tile*0.2f,base-tile*1.95f,cx-tile*0.2f,base-tile*1.3f,0x88FFFFFF,4);
        for(int i=0;i<6;i++){   // bubbles
            float ph=((now/2600f)+i*0.17f)%1f;
            float bx=cx-tile*0.16f+((hash(i,41)&0xFF)/255f)*tile*0.32f;
            circ(c,bx,base-tile*1.22f-ph*tile*0.72f,2.2f+ph*1.6f,0xAAFFFFFF);
        }
        // cup stack
        rr(c,cx+tile*0.38f,base-tile*0.85f,cx+tile*0.52f,base-tile*0.35f,3,0xFFF2EAD6);
        badge(c,cx+tile*0.42f,base-tile*2.0f,tile,Math.min(o.gossip.size(),99),0xFF3E8AC2);
    }
    // --- WHITEBOARD (19,5): task lines + checkmarks ---
    {
        float l=gx(17.7f,tile,ox), t=gy(3.55f,tile,oy), r=gx(20.5f,tile,ox), b=gy(5.75f,tile,oy);
        line(c,l+tile*0.3f,b,l+tile*0.12f,b+tile*0.55f,0xFF454C54,5);   // easel legs
        line(c,r-tile*0.3f,b,r-tile*0.12f,b+tile*0.55f,0xFF454C54,5);
        rect(c,l+6,t+8,r+6,b+8,0x44000000);
        rr(c,l-6,t-6,r+6,b+6,7,0xFF9AA7B0);
        rect(c,l,t,r,b,0xFFF4F6F4);
        text(c,"TASKS",(l+r)/2,t+tile*0.34f,tile*0.26f,0xFF2E5E6B,true);
        line(c,l+10,t+tile*0.42f,r-10,t+tile*0.42f,0xFFD8DEE2,2);
        int shown=Math.min(o.tasks.size(),3); // top-3, bigger (UI eval)
        for(int i=0;i<shown;i++){
            Office.Task tk=o.tasks.get(o.tasks.size()-1-i);   // newest first
            float ly=t+tile*(0.88f+i*0.44f);
            int col=tk.status.equals("done")?0xFF3E8A57
                   :tk.status.equals("awaiting_confirm")?0xFF5A3E9E
                   :tk.status.equals("claimed")?0xFFC8871E:0xFF3A4A54;
            // checkbox / check
            p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2.5f); p.setColor(col);
            c.drawRect(l+12,ly-tile*0.15f,l+12+tile*0.17f,ly+tile*0.02f,p);
            p.setStyle(Paint.Style.FILL);
            if(tk.status.equals("done")){
                line(c,l+13,ly-tile*0.06f,l+17,ly+tile*0.01f,col,3);
                line(c,l+17,ly+tile*0.01f,l+12+tile*0.17f,ly-tile*0.17f,col,3);
            }
            int maxChars=tk.bounty>0?12:17;
            String label=tk.text.length()>maxChars?tk.text.substring(0,maxChars)+"…":tk.text;
            p.setColor(col); p.setTextSize(tile*0.24f); p.setFakeBoldText(false);
            c.drawText(label,l+12+tile*0.26f,ly,p);
            if(tk.bounty>0){   // bounty in gold; grows while unclaimed
                long eff=o.effectiveBounty(tk);
                String bountyLabel="◆"+eff;
                p.setColor(0xFFC9922A); p.setTextSize(tile*0.28f); p.setFakeBoldText(true);
                c.drawText(bountyLabel,r-10-p.measureText(bountyLabel),ly,p);
                p.setFakeBoldText(false);
            } else if(!tk.claimant.isEmpty()){
                Office.Agent cl=o.agents.get(tk.claimant);
                if(cl!=null) circ(c,r-tile*0.2f,ly-tile*0.06f,5,cl.color);
            }
            if(tk.bounty>0 && !tk.claimant.isEmpty()){
                Office.Agent cl=o.agents.get(tk.claimant);
                if(cl!=null) circ(c,r-tile*0.62f,ly-tile*0.06f,5,cl.color);
            }
        }
        if(o.tasks.size()>3) text(c,"+"+(o.tasks.size()-3)+" more",(l+r)/2,b-tile*0.08f,tile*0.2f,0xFF7A8A92,false);
        rect(c,l+tile*0.4f,b+4,l+tile*1.1f,b+9,0xFF9AA7B0);          // marker tray
        rect(c,l+tile*0.5f,b,l+tile*0.85f,b+5,0xFFC0392B);
    }
    // --- MAILBOX (10,11): red flag up when unread ---
    {
        float cx=tx(10,tile,ox)-tile*0.45f, base=gy(12.55f,tile,oy); // declutter: apart from door
        ell(c,cx,base+4,tile*0.45f,tile*0.11f,0x44000000);
        rect(c,cx-4,base-tile*0.95f,cx+4,base,0xFF4A3826);            // post
        float bl=cx-tile*0.52f, br=cx+tile*0.52f, bt=base-tile*1.75f, bb=base-tile*0.92f;
        rr(c,bl,bt,br,bb,9,0xFF31556E);                               // box
        Path roof=new Path();
        roof.moveTo(bl,bt+tile*0.28f);
        roof.quadTo(cx,bt-tile*0.22f,br,bt+tile*0.28f);
        roof.lineTo(br,bt+tile*0.34f); roof.lineTo(bl,bt+tile*0.34f); roof.close();
        p.setStyle(Paint.Style.FILL); p.setColor(0xFF3E6B8A); c.drawPath(roof,p);
        circ(c,br-tile*0.16f,(bt+bb)/2,4,0xFFC8A86B);                 // latch
        int unread=o.unreadMail()+o.inbox.size();   // bridge mail counts too
        if(unread>0){                                                 // flag UP
            rect(c,br-3,bt-tile*0.62f,br+1,bt+tile*0.1f,0xFF8A9299);
            rect(c,br+1,bt-tile*0.62f,br+tile*0.34f,bt-tile*0.34f,0xFFC0392B);
            badge(c,cx-tile*0.55f,bt-tile*0.25f,tile,Math.min(unread,99),0xFFC0392B);
        } else {                                                      // flag down
            rect(c,br-3,bt+tile*0.05f,br+1,bt+tile*0.62f,0xFF8A9299);
            rect(c,br+1,bt+tile*0.34f,br+tile*0.34f,bt+tile*0.62f,0xFF7A3B2E);
        }
    }
    // --- SHREDDER (16,3): slot, bin window, paper strips ---
    {
        float cx=tx(16,tile,ox), base=gy(3.95f,tile,oy);
        ell(c,cx,base+4,tile*0.45f,tile*0.11f,0x44000000);
        rr(c,cx-tile*0.42f,base-tile*1.0f,cx+tile*0.42f,base,7,0xFF3A4148);   // bin body
        rr(c,cx-tile*0.3f,base-tile*0.72f,cx+tile*0.3f,base-tile*0.14f,5,0xFF23282D); // window
        int strips=Math.min(o.shredderBin*3,14);
        for(int i=0;i<strips;i++){
            float sx=cx-tile*0.26f+((hash(i,53)&0xFF)/255f)*tile*0.46f;
            float sh=tile*(0.12f+((hash(i,59)&0xFF)/255f)*0.3f);
            rect(c,sx,base-tile*0.14f-sh,sx+3.5f,base-tile*0.14f,
                 i%3==0?0xFFFFE9A8:0xFFF6EFDD);
        }
        rr(c,cx-tile*0.48f,base-tile*1.22f,cx+tile*0.48f,base-tile*0.98f,6,0xFF2B2F33); // head
        rect(c,cx-tile*0.34f,base-tile*1.14f,cx+tile*0.34f,base-tile*1.08f,0xFF0D1B22); // slot
        circ(c,cx+tile*0.36f,base-tile*1.1f,3.5f,0xFF7ED957);
        badge(c,cx+tile*0.52f,base-tile*1.28f,tile,Math.min(o.shredderBin,99),0xFF8A6D3B);
    }
    // --- MEETING TABLE (10,8) center rug: round table, chairs, minutes badge ---
    {
        float cx=tx(10,tile,ox), cy=ty(8,tile,oy);
        ell(c,cx,cy+tile*0.95f,tile*1.5f,tile*0.32f,0x44000000);
        for(int i=0;i<6;i++){                                        // chairs
            double a=i*Math.PI/3+0.5;
            float chx=cx+(float)Math.cos(a)*tile*1.72f, chy=cy+(float)Math.sin(a)*tile*1.0f;
            rr(c,chx-tile*0.26f,chy-tile*0.3f,chx+tile*0.26f,chy+tile*0.26f,9,0xFF2E3A42);
            rr(c,chx-tile*0.26f,chy-tile*0.3f,chx+tile*0.26f,chy-tile*0.14f,9,0xFF3A4A54);
        }
        ell(c,cx,cy,tile*1.55f,tile*0.9f,0xFF5A4632);               // table edge
        ell(c,cx,cy-tile*0.09f,tile*1.55f,tile*0.9f,0xFF7A5C3E);    // top
        ell(c,cx,cy-tile*0.09f,tile*1.25f,tile*0.68f,0xFF856848);
        // papers + mugs on table
        c.save(); c.rotate(-8,cx-tile*0.4f,cy-tile*0.12f);
        rect(c,cx-tile*0.62f,cy-tile*0.3f,cx-tile*0.18f,cy+tile*0.06f,0xFFF6EFDD);
        c.restore();
        c.save(); c.rotate(11,cx+tile*0.42f,cy-tile*0.05f);
        rect(c,cx+tile*0.22f,cy-tile*0.22f,cx+tile*0.62f,cy+tile*0.12f,0xFFFFE9A8);
        c.restore();
        rr(c,cx-tile*0.08f,cy-tile*0.42f,cx+tile*0.1f,cy-tile*0.22f,3,0xFF00C8BE);
        rr(c,cx+tile*0.68f,cy+tile*0.08f,cx+tile*0.86f,cy+tile*0.28f,3,0xFF7ED957);
        badge(c,cx+tile*1.25f,cy-tile*0.72f,tile,Math.min(o.minutes.size(),99),0xFF5A3E6B);
    }
    // --- PLANT (5,11): growth stages, wilt droop (truthful) ---
    {
        float cx=tx(5,tile,ox), base=gy(12.55f,tile,oy);
        int stage=o.plantStage(); boolean wilt=o.plantWilted();
        float scale=0.75f+stage*0.22f;
        ell(c,cx,base+4,tile*0.4f*scale,tile*0.11f,0x44000000);
        Path pot=new Path();
        pot.moveTo(cx-tile*0.34f*scale,base-tile*0.55f*scale);
        pot.lineTo(cx+tile*0.34f*scale,base-tile*0.55f*scale);
        pot.lineTo(cx+tile*0.25f*scale,base); pot.lineTo(cx-tile*0.25f*scale,base); pot.close();
        p.setStyle(Paint.Style.FILL); p.setColor(0xFF9A5638); c.drawPath(pot,p);
        rect(c,cx-tile*0.37f*scale,base-tile*0.64f*scale,cx+tile*0.37f*scale,base-tile*0.5f*scale,0xFFB06A44);
        int leaves=5+stage*2;
        for(int i=0;i<leaves;i++){
            double a=-Math.PI/2+(i-(leaves-1)/2.0)*0.3;
            float len=tile*(0.6f+((hash(i,71)&0xFF)/255f)*0.5f)*scale;
            float droop=wilt?tile*0.34f*scale:0;
            float ex=cx+(float)Math.cos(a)*len;
            float ey=base-tile*0.6f*scale+(float)Math.sin(a)*len+droop;
            line(c,cx,base-tile*0.6f*scale,ex,ey,wilt?0xFF6B6B3A:0xFF2E6B45,4*scale);
            ell(c,ex,ey,tile*0.15f*scale,tile*0.08f*scale,
                wilt?0xFF8A8A4A:(i%2==0?0xFF3E8A57:0xFF35784B));
        }
        if(stage>=3) circ(c,cx,base-tile*1.55f*scale,tile*0.11f,0xFFF2A8C0);  // flower
        if(wilt) text(c,"thirsty",cx,base+tile*0.34f,tile*0.2f,0xFFFFB36B,true);
    }
    // --- LOCKERS (14..18,12): private persistent space, counts only ---
    {
        String[] owners={"muse","chat","gemini","k10","jacob"};
        for(int i=0;i<owners.length;i++){
            Office.Agent owner=o.agents.get(owners[i]);
            Office.Locker lk=o.lockers.get(owners[i]);
            float l=gx(13.64f+i,tile,ox), r=gx(14.36f+i,tile,ox);
            float t=gy(10.55f,tile,oy), b=gy(12.72f,tile,oy);
            boolean open=owner!=null && Math.abs(owner.x-(14+i))+Math.abs(owner.y-12)<=1;
            rect(c,l+4,t+6,r+4,b+4,0x44000000);
            rr(c,l,t,r,b,5,0xFF31556E);                              // body
            rect(c,l,t,r,t+tile*0.14f,owner!=null?owner.color:0xFF8A9299); // color stripe
            if(open){
                rect(c,l+5,t+tile*0.2f,r-5,b-5,0xFF14262C);          // dark interior
                int shown=Math.min(lk.items.size(),6);
                for(int k=0;k<shown;k++)                             // item silhouettes
                    rect(c,l+9,t+tile*0.45f+k*tile*0.3f,r-14-(k%2)*6,
                         t+tile*0.62f+k*tile*0.3f,k%2==0?0xFFD8C4A8:0xFF9FB8B2);
                Path door=new Path();                                // door swung open
                door.moveTo(r,t+tile*0.14f); door.lineTo(r+tile*0.34f,t+tile*0.3f);
                door.lineTo(r+tile*0.34f,b-tile*0.12f); door.lineTo(r,b);
                door.close();
                p.setStyle(Paint.Style.FILL); p.setColor(0xFF3E6B8A); c.drawPath(door,p);
            } else {
                for(int v=0;v<3;v++)                                 // vents
                    line(c,l+tile*0.16f,t+tile*(0.42f+v*0.18f),
                         r-tile*0.16f,t+tile*(0.42f+v*0.18f),0xFF24404F,3.5f);
                circ(c,r-tile*0.16f,t+tile*1.35f,5,0xFFC8A86B);      // handle
                rect(c,(l+r)/2-tile*0.13f,t+tile*1.05f,(l+r)/2+tile*0.13f,
                     t+tile*1.3f,0xFFC8A86B);                        // lock plate
            }
            // nameplate
            rr(c,l+3,b-tile*0.42f,r-3,b-tile*0.14f,3,0xFFF2E4C4);
            text(c,owners[i].toUpperCase(Locale.US),(l+r)/2,b-tile*0.2f,
                 tile*0.15f,0xFF3A2C1E,true);
            // capacity pips: filled = items kept
            for(int k=0;k<Math.min(lk.capacity,10);k++)
                circ(c,l+tile*0.14f+k*tile*0.075f,t+tile*0.3f,2.6f,
                     k<lk.items.size()?0xFFFFC94D:0xFF24404F);
            badge(c,r+tile*0.05f,t-tile*0.05f,tile,Math.min(lk.items.size(),99),
                  owner!=null?owner.color:0xFF8A9299);
        }
    }
    // --- EMPLOYEE OF THE MONTH plaque by the door (Jacob names; no auto) ---
    if(o.eotmAgent!=null && !o.eotmAgent.isEmpty()){
        Office.Agent emp=o.agents.get(o.eotmAgent);
        float l=gx(7.7f,tile,ox), t=gy(9.7f,tile,oy), r=gx(9.3f,tile,ox), b=gy(10.75f,tile,oy);
        rect(c,l+5,t+6,r+5,b+6,0x55000000);
        rr(c,l,t,r,b,6,0xFF5A4632);
        rr(c,l+5,t+5,r-5,b-5,4,0xFFF2EAD6);
        text(c,"EMPLOYEE OF THE MONTH",(l+r)/2,t+tile*0.3f,tile*0.14f,0xFF8A6D3B,true);
        if(emp!=null){
            circ(c,(l+r)/2,t+tile*0.62f,tile*0.17f,emp.color);
            text(c,emp.name,(l+r)/2,t+tile*1.02f,tile*0.24f,0xFF17323A,true);
        }
        text(c,o.eotmMonth,(l+r)/2,b-tile*0.1f,tile*0.14f,0xFF7A6A4E,false);
    }
    // --- SUPPLY CLOSET (23,12): janitor's corner ---
    {
        float l=gx(22.7f,tile,ox), t=gy(10.8f,tile,oy), r=gx(23.95f,tile,ox), b=gy(12.95f,tile,oy);
        rr(c,l-6,t-6,r+6,b,7,0xFF3A2C1E);
        rr(c,l,t,r,b,5,0xFF4E5A60);
        for(int i=0;i<4;i++) line(c,l+tile*0.18f,t+tile*(0.35f+i*0.3f),
                                  r-tile*0.18f,t+tile*(0.35f+i*0.3f),0xFF3A454C,4); // vents
        circ(c,r-tile*0.22f,t+tile*1.55f,6,0xFFC8A86B);
        // bucket + spare mop leaning by the closet
        float bx=gx(21.9f,tile,ox), bb=gy(12.85f,tile,oy);
        Path bucket=new Path();
        bucket.moveTo(bx-tile*0.3f,bb-tile*0.5f); bucket.lineTo(bx+tile*0.3f,bb-tile*0.5f);
        bucket.lineTo(bx+tile*0.22f,bb); bucket.lineTo(bx-tile*0.22f,bb); bucket.close();
        p.setStyle(Paint.Style.FILL); p.setColor(0xFFC8A86B); c.drawPath(bucket,p);
        ell(c,bx,bb-tile*0.5f,tile*0.3f,tile*0.08f,0xFF7FC4E8);
    }
    // --- BYOA DESKS (dynamic; core desks are in the static cache) ---
    for(Office.Agent a:o.agents.values())
        if(!a.core && a.hasDesk && !a.archived){
            drawDesk(c,a,tile,ox,oy);
            drawDeskState(c,o,a,tile,ox,oy);
        }
    // --- BYOA LOCKERS (dynamic spots 19..21,12) ---
    for(Office.Locker lk:o.lockers.values()){
        String[] core={"muse","chat","gemini","k10","jacob"};
        boolean isCore=false; for(String cid:core) if(cid.equals(lk.owner)) isCore=true;
        if(isCore) continue;
        int[] pos=Office.OBJECTS.get("locker_"+lk.owner);
        if(pos==null) continue;
        Office.Agent owner=o.agents.get(lk.owner);
        float l=gx(pos[0]-0.36f,tile,ox), r=gx(pos[0]+0.36f,tile,ox);
        float t=gy(10.55f,tile,oy), b=gy(12.72f,tile,oy);
        rect(c,l+4,t+6,r+4,b+4,0x44000000);
        rr(c,l,t,r,b,5,0xFF31556E);
        rect(c,l,t,r,t+tile*0.14f,owner!=null?owner.color:0xFF8A9299);
        for(int v=0;v<3;v++) line(c,l+tile*0.16f,t+tile*(0.42f+v*0.18f),
                                  r-tile*0.16f,t+tile*(0.42f+v*0.18f),0xFF24404F,3.5f);
        circ(c,r-tile*0.16f,t+tile*1.35f,5,0xFFC8A86B);
        rr(c,l+3,b-tile*0.42f,r-3,b-tile*0.14f,3,0xFFF2E4C4);
        String nm=lk.owner.toUpperCase(Locale.US);
        if(nm.length()>8) nm=nm.substring(0,8);
        text(c,nm,(l+r)/2,b-tile*0.2f,tile*0.14f,0xFF3A2C1E,true);
        badge(c,r+tile*0.05f,t-tile*0.05f,tile,Math.min(lk.items.size(),99),
              owner!=null?owner.color:0xFF8A9299);
    }
    // --- PLAYER TOOLS: kiosks with name + price; pending = ghosted ---
    for(Office.Tool tl:o.tools.values()){
        float cx=tx(tl.x,tile,ox), base=gy(tl.y+0.95f,tile,oy);
        Office.Agent owner=o.agents.get(tl.owner);
        int oc=owner!=null?owner.color:0xFFC8A86B;
        boolean pend=!tl.status.equals("approved");
        ell(c,cx,base+4,tile*0.48f,tile*0.12f,0x44000000);
        rr(c,cx-tile*0.42f,base-tile*1.15f,cx+tile*0.42f,base,7,pend?0xFF3A454C:0xFF24404F);
        rr(c,cx-tile*0.34f,base-tile*1.05f,cx+tile*0.34f,base-tile*0.55f,5,
           pend?0xFF2B2F33:0xFF0D1B22);                                  // screen
        circ(c,cx,base-tile*0.8f,tile*0.13f,pend?0xFF5A6A72:oc);       // owner light
        rect(c,cx-tile*0.42f,base-tile*0.42f,cx+tile*0.42f,base-tile*0.3f,oc); // stripe
        String nm=tl.name.toUpperCase(Locale.US);
        if(nm.length()>12) nm=nm.substring(0,12);
        text(c,nm,cx,base+tile*0.3f,tile*0.16f,pend?0xFF8A9AA2:0xFFF2E4C4,true);
        text(c,pend?"PENDING":"◆"+tl.price,cx,base-tile*1.28f,tile*0.19f,
             pend?0xFFFFB36B:0xFFFFC94D,true);
        if(tl.uses>0) badge(c,cx+tile*0.48f,base-tile*1.1f,tile,
                            (int)Math.min(tl.uses,99),oc);
    }
}

// Janitor sprite: grey uniform, cap, mop + bucket while working. Dignified.
private void drawJanitor(Canvas c,Office.Agent a,float cx,float cy,float tile,boolean working,long now){
    float feetY=cy+tile*0.55f;
    float u=tile/16f;
    float bob=working?(float)Math.abs(Math.sin(now/220.0))*1.5f:0;
    ell(c,cx,feetY+3,tile*0.34f,tile*0.09f,0x44000000);
    // legs / boots
    px(c,cx,feetY,u,5,0,2,5,0xFF3A4148); px(c,cx,feetY,u,9,0,2,5,0xFF3A4148);
    px(c,cx,feetY,u,4,0,3,1,0xFF23282D); px(c,cx,feetY,u,9,0,3,1,0xFF23282D);
    // uniform torso + belt + name patch
    px(c,cx,feetY-bob,u,4,5,8,7,0xFF6B767E);
    px(c,cx,feetY-bob,u,4,5,8,1,0xFF2B2F33);
    px(c,cx,feetY-bob,u,7,5,2,7,0xFF5A646C);
    px(c,cx,feetY-bob,u,5,10,3,1,0xFFF2E4C4);
    // arms: working = both to mop handle; rest = at sides
    if(working){
        px(c,cx,feetY-bob,u,11,7,3,2,0xFF6B767E);
        px(c,cx,feetY-bob,u,2,7,3,2,0xFF6B767E);
    } else {
        px(c,cx,feetY-bob,u,2,5,2,6,0xFF6B767E);
        px(c,cx,feetY-bob,u,12,5,2,6,0xFF6B767E);
    }
    px(c,cx,feetY-bob,u,2,4,2,1,0xFFE8B88A); px(c,cx,feetY-bob,u,12,4,2,1,0xFFE8B88A);
    // head + cap
    px(c,cx,feetY-bob,u,5,12,6,4,0xFFE8B88A);
    px(c,cx,feetY-bob,u,6,13,1,1,0xFF23282D); px(c,cx,feetY-bob,u,9,13,1,1,0xFF23282D);
    px(c,cx,feetY-bob,u,4,16,8,2,0xFF4E5A60);
    px(c,cx,feetY-bob,u,4,15,9,1,0xFF3A454C);   // brim
    if(working){
        // mop: handle angled to floor, head sweeping side to side
        float sweep=(float)Math.sin(now/300.0)*tile*0.22f;
        float hx=cx+tile*0.62f, hy=feetY-bob-tile*0.62f;
        float mx=cx+tile*0.95f+sweep, my=feetY;
        line(c,hx,hy,mx,my-tile*0.28f,0xFF8A6D3B,5);
        for(int i=0;i<5;i++)
            line(c,mx,my-tile*0.3f,mx-tile*0.22f+i*tile*0.11f,my,0xFFD8DEE2,4);
        // bucket trailing
        float bx=cx-tile*0.78f, bb=feetY;
        Path bucket=new Path();
        bucket.moveTo(bx-tile*0.28f,bb-tile*0.46f); bucket.lineTo(bx+tile*0.28f,bb-tile*0.46f);
        bucket.lineTo(bx+tile*0.2f,bb); bucket.lineTo(bx-tile*0.2f,bb); bucket.close();
        p.setStyle(Paint.Style.FILL); p.setColor(0xFFC8A86B); c.drawPath(bucket,p);
        ell(c,bx,bb-tile*0.46f,tile*0.28f,tile*0.07f,0xFF7FC4E8);
    }
}

// ---------- sprites lane ----------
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
            // v0.7 head-turn: gaze tick at facing angle (free state, visible)
            {
                double rad=Math.toRadians(a.facingDeg);
                float gx2=cx+(float)Math.cos(rad)*tile*0.34f;
                float gy2=baseY-u*15+(float)Math.sin(rad)*tile*0.16f;
                p.setColor(0xFFFFC94D);
                c.drawCircle(gx2,gy2,Math.max(2f,u*0.9f),p);
                p.setColor(withAlpha(0xFFFFC94D,0.55f));
                c.drawLine(cx,baseY-u*15,gx2,gy2,p);
            }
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
        void drawAgentBody(Canvas c,Office.Agent a,float cx,float baseY,float u,int pose,long t,
                           boolean blink,int legA,int legB,int armSwing,int body,int dark,int hunch,int load){
            boolean chat=a.id.equals("chat"), gem=a.id.equals("gemini");
            boolean generic=!chat&&!gem&&!a.id.equals("muse");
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
            } else if(generic){ // BYOA: round bot in their chosen color
                px(c,cx,baseY,u,4,4,8,bodyTop-4,body);
                px(c,cx,baseY,u,4,4,8,1,dark);
                px(c,cx,baseY,u,7,7,2,2,0xFFFFC94D);       // chest light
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
            } else if(generic){ // BYOA head: dome + single eye band
                px(c,cx,baseY,u,4,headY,8,5,body);
                px(c,cx,baseY,u,5,headY+5,6,1,body);
                px(c,cx,baseY,u,5,headY+2,6,2,0xFF0E2A30);
                if(!blink){ px(c,cx,baseY,u,6,headY+2,1,2,0xFFBFF5EE);
                            px(c,cx,baseY,u,9,headY+2,1,2,0xFFBFF5EE); }
                px(c,cx,baseY,u,7,headY+6,1,2,dark);        // antenna
                px(c,cx,baseY,u,7,headY+8,2,2,body);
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
                int flicker=((t/110)%13==0)?58:122;
                int ghost=withAlpha(a.color,flicker);
                float baseY=feetY-u*0.6f+u*2.2f;             // seated height
                float sway=(float)Math.sin(t/1400.0)*u*0.5f;
                px(c,cx+sway,baseY,u,4,4,8,8,ghost);
                px(c,cx+sway,baseY,u,4,12,8,6,ghost);
                px(c,cx+sway,baseY,u,6,14,1,2,withAlpha(0xFF0A1A20,flicker+40));
                px(c,cx+sway,baseY,u,9,14,1,2,withAlpha(0xFF0A1A20,flicker+40));
                // dashed outline: the shape of someone who was here
                p.setColor(withAlpha(a.color,135));
                for(int i=0;i<8;i+=2){
                    c.drawRect(cx+sway+(i-4)*u,baseY-18*u,cx+sway+(i-3)*u,baseY-17.6f*u,p);
                    c.drawRect(cx+sway+(i-4)*u,baseY-4*u,cx+sway+(i-3)*u,baseY-3.6f*u,p);
                }
            }
            p.setAntiAlias(true);
            // drifting zzz so absence reads from the couch
            float zph=((now/1600f)+(a.id.hashCode()&0xF)*0.13f)%1f;
            p.setTypeface(SANS_B);
            p.setColor(withAlpha(0xFFBFE0EE,0.85f*(1-zph*0.6f)));
            p.setTextSize(tile*(0.24f+zph*0.14f));
            c.drawText("z",cx+tile*0.34f+zph*tile*0.22f,cy-tile*(0.95f+zph*0.55f),p);
            p.setTextSize(tile*0.19f);
            p.setColor(withAlpha(0xFFBFE0EE,0.6f));
            c.drawText("z",cx+tile*0.28f,cy-tile*0.82f,p);
            String s=a.name+" (gone)";
            p.setTypeface(SANS_B); p.setTextSize(Math.max(19f,tile*0.29f));
            float sw=p.measureText(s);
            p.setColor(0xB30B2028);
            hudRect.set(cx-sw/2-12,cy-tile*1.32f,cx+sw/2+12,cy-tile*0.92f);
            c.drawRoundRect(hudRect,10,10,p);
            p.setColor(0xFFB9CFC9);
            c.drawText(s,cx-sw/2,cy-tile*1.02f,p);
            p.setTypeface(SANS);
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
        int huskCount(String id){ return 0; } // TODO: wire to Agent.molts


// ---------- v0.6 warmth: string lights + hanging plant (static cache) ----------
private void drawStringLights(Canvas c,float tile,float ox,float oy,int phase){
    int[] bulbs={0xFFFFC94D,0xFF7FD8CE,0xFFF2A8C0,0xFFFFD98A};
    int glowA=phase==0?70:(phase==2?22:48);
    for(int swag=0;swag<3;swag++){
        float x0=gx(swag*8f,tile,ox), x1=gx(swag*8f+8f,tile,ox);
        float yTop=gy(0.14f,tile,oy), sag=tile*0.34f;
        float prevX=x0, prevY=yTop;
        for(int i=1;i<=24;i++){
            float t=i/24f, x=x0+(x1-x0)*t;
            float y=yTop+sag*4*t*(1-t);
            line(c,prevX,prevY,x,y,0xFF2B2118,2.2f);
            prevX=x; prevY=y;
        }
        for(int i=1;i<8;i++){
            float t=i/8f, x=x0+(x1-x0)*t;
            float y=yTop+sag*4*t*(1-t);
            int col=bulbs[(i+swag)%bulbs.length];
            circ(c,x,y+tile*0.13f,tile*0.17f,(glowA<<24)|(col&0x00FFFFFF));
            rect(c,x-2.5f,y,x+2.5f,y+tile*0.07f,0xFF2B2118); // socket
            circ(c,x,y+tile*0.13f,tile*0.062f,col);
            circ(c,x-tile*0.02f,y+tile*0.11f,tile*0.022f,0xCCFFFFFF);
        }
    }
}
private void drawHangingPlant(Canvas c,float cx,float topY,float tile){
    line(c,cx,topY-tile*0.5f,cx-tile*0.22f,topY,0xFF5A4632,2.5f);
    line(c,cx,topY-tile*0.5f,cx+tile*0.22f,topY,0xFF5A4632,2.5f);
    Path pot=new Path();
    pot.moveTo(cx-tile*0.26f,topY); pot.lineTo(cx+tile*0.26f,topY);
    pot.lineTo(cx+tile*0.17f,topY+tile*0.34f); pot.lineTo(cx-tile*0.17f,topY+tile*0.34f);
    pot.close();
    p.setStyle(Paint.Style.FILL); p.setColor(0xFF9A5638); c.drawPath(pot,p);
    rect(c,cx-tile*0.28f,topY-tile*0.06f,cx+tile*0.28f,topY+tile*0.04f,0xFFB06A44);
    for(int i=0;i<7;i++){ // trailing vines
        float vx=cx+(i-3)*tile*0.11f;
        float len=tile*(0.55f+((hash(i,97)&0xFF)/255f)*0.75f);
        float sway=(i%2==0?1:-1)*tile*0.08f;
        line(c,vx,topY+tile*0.05f,vx+sway,topY+len,0xFF2E6B45,2.6f);
        for(int k=1;k<=3;k++){
            float ly=topY+len*k/3.4f, lx=vx+sway*k/3.4f;
            ell(c,lx+(k%2==0?tile*0.07f:-tile*0.07f),ly,tile*0.085f,tile*0.05f,
                k%2==0?0xFF3E8A57:0xFF35784B);
        }
    }
    for(int i=0;i<6;i++){ // crown leaves
        double a=-Math.PI/2+(i-2.5)*0.42;
        float ex=cx+(float)Math.cos(a)*tile*0.42f, ey=topY+(float)Math.sin(a)*tile*0.42f;
        line(c,cx,topY,ex,ey,0xFF2E6B45,3f);
        ell(c,ex,ey,tile*0.1f,tile*0.055f,i%2==0?0xFF3E8A57:0xFF35784B);
    }
}

// ---------- v0.6 right rail: panels from REAL sim state, nothing invented ----------
float roomLeft,roomRight,roomTop,roomBottom,lastTile,lastOx,lastOy;
String fitText(String s,float maxW){
    if(s==null) return "";
    if(p.measureText(s)<=maxW) return s;
    String t=s;
    while(t.length()>1 && p.measureText(t+"…")>maxW) t=t.substring(0,t.length()-1);
    return t+"…";
}
List<String> wrapN(String s,float maxW,int maxLines){
    List<String> lines=new ArrayList<>();
    if(s==null||s.isEmpty()) return lines;
    StringBuilder cur=new StringBuilder();
    for(String word:s.split(" ")){
        String trial=cur.length()==0?word:cur+" "+word;
        if(p.measureText(trial)>maxW && cur.length()>0){
            lines.add(cur.toString()); cur=new StringBuilder(word);
            if(lines.size()==maxLines) break;
        } else cur=new StringBuilder(trial);
    }
    if(lines.size()<maxLines && cur.length()>0) lines.add(cur.toString());
    if(lines.size()==maxLines){
        String last=lines.get(maxLines-1);
        // mark truncation only if text was actually dropped
        String joined=String.join(" ",lines);
        if(joined.length()<s.length()-1){
            while(p.measureText(last+"…")>maxW && last.length()>1)
                last=last.substring(0,last.length()-1);
            lines.set(maxLines-1,last+"…");
        }
    }
    return lines;
}
String gapLabel(Office.Agent a,long now){
    if(a.id.equals("janitor")) return "here";
    long mins=Math.max(0,(now-a.lastSeen)/60000);
    boolean here=a.present && now-a.lastSeen<=Office.PRESENCE_GAP_MS;
    if(here) return mins<=1?"here":"here "+mins+"m";
    if(mins<60) return "gone "+mins+"m";
    if(mins<60*48) return "gone "+(mins/60)+"h";
    return "gone "+(mins/1440)+"d";
}
void railPanel(Canvas c,float x,float y,float w,float h,float u,String title){
    p.setStyle(Paint.Style.FILL); p.setColor(0xE6122E38);
    hudRect.set(x,y,x+w,y+h); c.drawRoundRect(hudRect,16*u,16*u,p);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(1.5f*u); p.setColor(PANEL_EDGE);
    c.drawRoundRect(hudRect,16*u,16*u,p); p.setStyle(Paint.Style.FILL);
    p.setColor(GOLD); hudRect.set(x,y+14*u,x+4*u,y+40*u);
    c.drawRoundRect(hudRect,2*u,2*u,p);
    p.setTypeface(SANS_B); p.setLetterSpacing(0.12f); p.setTextSize(21*u);
    p.setColor(MIST); c.drawText(title,x+20*u,y+34*u,p);
    p.setLetterSpacing(0f);
}
void drawRightRail(Canvas c,Office o,int W,int H,float u,long now){
    float x=W-368*u+16*u, w=336*u, y=118*u;
    // agents, roster order, archived excluded
    List<Office.Agent> roster=new ArrayList<>();
    for(Office.Agent a:o.agents.values()) if(!a.archived) roster.add(a);
    int shownA=Math.min(roster.size(),7);
    float agentsH=48*u+shownA*40*u+(roster.size()>shownA?28*u:10*u);
    // tasks: open work first, then newest
    List<Office.Task> tasks=new ArrayList<>(o.tasks);
    Collections.sort(tasks,(a,b)->{
        int ra=a.status.equals("open")?0:a.status.equals("claimed")?1:a.status.equals("awaiting_confirm")?2:3;
        int rb=b.status.equals("open")?0:b.status.equals("claimed")?1:b.status.equals("awaiting_confirm")?2:3;
        if(ra!=rb) return ra-rb;
        return Long.compare(b.time,a.time);
    });
    int shownT=Math.min(tasks.size(),shownA>6?2:3);
    float tasksH=48*u+(shownT==0?40*u:shownT*56*u)+10*u;
    int shownN=Math.min(o.notes.size(),shownA>6?2:3);
    float notesH=48*u+(shownN==0?40*u:shownN*76*u)+10*u;

    railPanel(c,x,y,w,agentsH,u,"ACTIVE AGENTS");
    float ry=y+48*u;
    for(int i=0;i<shownA;i++){
        Office.Agent a=roster.get(i);
        boolean here=isHere(a,now);
        float base=ry+28*u;
        p.setStyle(Paint.Style.FILL);
        p.setColor(withAlpha(a.color,here?1f:0.45f));
        c.drawCircle(x+24*u,base-8*u,8*u,p);
        p.setColor(here?0xFF7ED957:0xFF5F8A90);
        c.drawCircle(x+31*u,base-15*u,4.5f*u,p);
        p.setTypeface(SANS_B); p.setTextSize(24*u);
        p.setColor(here?BONE:0xFF9DB4B8);
        String nm=fitText(a.name,94*u); float nmW=p.measureText(nm);
        c.drawText(nm,x+44*u,base,p);
        String bal=a.human?"free":fmt(a.tokens);
        p.setTypeface(a.human?SANS:MONO); p.setTextSize(23*u);
        float bw=p.measureText(bal);
        if(!a.human) drawCoin(c,x+w-20*u-bw-16*u,base-8*u,10*u,here?1f:0.65f);
        p.setTypeface(a.human?SANS:MONO); p.setTextSize(23*u); // drawCoin reset the paint
        p.setColor(a.human?FAINT:(a.tokens<500&&!a.id.equals("janitor")?ALERT:GOLD));
        if(!here && !a.human) p.setColor(withAlpha(GOLD,0.75f));
        c.drawText(bal,x+w-20*u-bw,base,p);
        p.setTypeface(SANS); p.setTextSize(19*u);
        p.setColor(here?0xFF8FD8A0:FAINT);
        String gap=gapLabel(a,now);
        float gw=p.measureText(gap);
        if(x+w-20*u-bw-(a.human?14*u:40*u)-gw < x+44*u+nmW+10*u){
            gap=gap.replace("gone ","").replace("here ","");
            gw=p.measureText(gap);
        }
        c.drawText(gap,x+w-20*u-bw-(a.human?14*u:40*u)-gw,base,p);
        ry+=40*u;
    }
    if(roster.size()>shownA){
        p.setTypeface(SANS); p.setTextSize(19*u); p.setColor(FAINT);
        c.drawText("+"+(roster.size()-shownA)+" more residents",x+20*u,ry+20*u,p);
    }
    y+=agentsH+16*u;

    railPanel(c,x,y,w,tasksH,u,"TASKS");
    ry=y+48*u;
    if(shownT==0){
        p.setTypeface(SANS); p.setTextSize(21*u); p.setColor(FAINT);
        c.drawText("No tasks on the board.",x+20*u,ry+28*u,p);
    }
    for(int i=0;i<shownT;i++){
        Office.Task t=tasks.get(i);
        int col=t.status.equals("done")?0xFF3E8A57
               :t.status.equals("awaiting_confirm")?0xFFB49AE0
               :t.status.equals("claimed")?ALERT:0xFF9FD8D2;
        float base=ry+26*u;
        p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2.5f*u); p.setColor(col);
        c.drawRect(x+20*u,base-17*u,x+38*u,base+1*u,p);
        p.setStyle(Paint.Style.FILL);
        if(t.status.equals("done")){
            line(c,x+22*u,base-8*u,x+27*u,base-2*u,col,3*u);
            line(c,x+27*u,base-2*u,x+36*u,base-16*u,col,3*u);
        }
        long bounty=o.effectiveBounty(t);
        String bl=bounty>0?"+"+fmt(bounty):"";
        p.setTypeface(SANS_B); p.setTextSize(22*u);
        float blw=bl.isEmpty()?0:p.measureText(bl)+14*u;
        p.setTypeface(SANS); p.setTextSize(22*u);
        p.setColor(t.status.equals("done")?0xFF9DB4B8:BONE);
        c.drawText(fitText(t.text,w-70*u-blw),x+50*u,base,p);
        if(!bl.isEmpty()){
            p.setTypeface(SANS_B); p.setTextSize(22*u); p.setColor(GOLD);
            c.drawText(bl,x+w-20*u-p.measureText(bl),base,p);
        }
        String meta=t.status.replace('_',' ')
            +(t.claimant!=null&&!t.claimant.isEmpty()?" · "+t.claimant:" · by "+t.author);
        p.setTypeface(SANS); p.setTextSize(19*u); p.setColor(FAINT);
        c.drawText(fitText(meta,w-70*u),x+50*u,base+24*u,p);
        ry+=56*u;
    }
    y+=tasksH+16*u;

    railPanel(c,x,y,w,notesH,u,"MEMORY WALL");
    ry=y+48*u;
    if(shownN==0){
        p.setTypeface(SANS); p.setTextSize(21*u); p.setColor(FAINT);
        c.drawText("No notes yet. Pinning costs tokens.",x+20*u,ry+28*u,p);
    }
    for(int i=0;i<shownN;i++){
        Office.Note n=o.notes.get(o.notes.size()-1-i); // latest first
        Office.Agent author=o.agents.get(n.author);
        p.setStyle(Paint.Style.FILL);
        p.setColor(author!=null?author.color:GOLD);
        c.drawCircle(x+26*u,ry+18*u,6*u,p);
        p.setTypeface(SANS_B); p.setTextSize(19*u); p.setColor(MIST);
        String head=(author!=null?author.name:n.author)+" · "+TICK_TIME.format(new Date(n.time));
        c.drawText(head,x+42*u,ry+24*u,p);
        p.setTypeface(SANS); p.setTextSize(21*u); p.setColor(BONE);
        List<String> lines=wrapN(n.text,w-62*u,2);
        for(int li=0;li<lines.size();li++)
            c.drawText(lines.get(li),x+42*u,ry+48*u+li*24*u,p);
        ry+=76*u;
    }
    y+=notesH+18*u;
    if(y<H-84*u){
        p.setTypeface(SANS); p.setTextSize(18*u); p.setColor(FAINT);
        String hint="D-pad inspect  ·  OK card  ·  Back close";
        c.drawText(hint,x+(w-p.measureText(hint))/2,Math.min(y+10*u,H-82*u),p);
    }
}

// ---------- v0.6 D-pad focus inspector (read-only; never commands agents) ----------
class FocusItem{ String kind,id,label; float gx,gy; int color;
    FocusItem(String k,String i,String l,float x,float y,int col){kind=k;id=i;label=l;gx=x;gy=y;color=col;} }
final List<FocusItem> focusItems=new ArrayList<>();
String focusKey=null; boolean inspectorOpen=false;
String prettyName(String id){
    String[] parts=id.split("_"); StringBuilder sb=new StringBuilder();
    for(String part:parts){ if(sb.length()>0) sb.append(' ');
        if(part.length()>0) sb.append(Character.toUpperCase(part.charAt(0))).append(part.substring(1)); }
    return sb.toString();
}
void buildFocus(Office o,long now){
    focusItems.clear();
    for(Office.Agent a:o.agents.values()){
        if(a.archived) continue;
        float[] dp=drawPos.get(a.id);
        boolean here=isHere(a,now);
        float gx=here&&dp!=null?dp[0]:a.deskX, gy=here&&dp!=null?dp[1]:a.deskY;
        focusItems.add(new FocusItem("agent",a.id,a.name,gx,gy,a.color));
    }
    for(Map.Entry<String,int[]> e:Office.OBJECTS.entrySet()){
        String id=e.getKey();
        if(id.startsWith("locker_")) continue; // one Lockers stop, not six
        focusItems.add(new FocusItem("object",id,prettyName(id),e.getValue()[0],e.getValue()[1],GOLD));
    }
    for(Office.Tool t:o.tools.values())
        focusItems.add(new FocusItem("tool",t.name,prettyName(t.name),t.x,t.y,GOLD));
    Collections.sort(focusItems,(a,b)->{
        if(Math.abs(a.gy-b.gy)>0.6f) return Float.compare(a.gy,b.gy);
        return Float.compare(a.gx,b.gx);
    });
}
FocusItem focused(){
    if(focusKey==null) return null;
    for(FocusItem f:focusItems) if((f.kind+":"+f.id).equals(focusKey)) return f;
    return null;
}
boolean handleKey(int code){
    switch(code){
        case KeyEvent.KEYCODE_DPAD_LEFT: moveFocus(-1,0); return true;
        case KeyEvent.KEYCODE_DPAD_RIGHT: moveFocus(1,0); return true;
        case KeyEvent.KEYCODE_DPAD_UP: moveFocus(0,-1); return true;
        case KeyEvent.KEYCODE_DPAD_DOWN: moveFocus(0,1); return true;
        case KeyEvent.KEYCODE_DPAD_CENTER:
        case KeyEvent.KEYCODE_ENTER:
        case KeyEvent.KEYCODE_NUMPAD_ENTER:
        case KeyEvent.KEYCODE_BUTTON_A:
            if(focused()==null) moveFocus(1,0);
            inspectorOpen=!inspectorOpen; invalidate(); return true;
        case KeyEvent.KEYCODE_BACK:
        case KeyEvent.KEYCODE_ESCAPE:
            if(inspectorOpen){ inspectorOpen=false; invalidate(); return true; }
            if(focusKey!=null){ focusKey=null; invalidate(); return true; }
            return false;
        default: return false;
    }
}
void moveFocus(int dx,int dy){
    if(focusItems.isEmpty()) return;
    FocusItem cur=focused();
    if(cur==null){
        for(FocusItem f:focusItems)
            if(f.kind.equals("agent")&&f.id.equals("muse")){ focusKey="agent:muse"; invalidate(); return; }
        FocusItem f=focusItems.get(0); focusKey=f.kind+":"+f.id; invalidate(); return;
    }
    int idx=focusItems.indexOf(cur);
    if(dx!=0){
        FocusItem f=focusItems.get((idx+dx+focusItems.size())%focusItems.size());
        focusKey=f.kind+":"+f.id; invalidate(); return;
    }
    FocusItem best=null; float bestScore=Float.MAX_VALUE;
    for(FocusItem f:focusItems){
        float dgy=f.gy-cur.gy;
        if(dgy*dy<=0.6f) continue;
        float score=Math.abs(dgy)*3f+Math.abs(f.gx-cur.gx);
        if(score<bestScore){ bestScore=score; best=f; }
    }
    if(best==null){ // wrap to the far row
        for(FocusItem f:focusItems){
            float score=Math.abs(f.gx-cur.gx)+(dy>0?f.gy:-f.gy)*3f;
            if(score<bestScore){ bestScore=score; best=f; }
        }
    }
    if(best!=null){ focusKey=best.kind+":"+best.id; invalidate(); }
}
void drawFocusRing(Canvas c,float tile,float ox,float oy,float u,long now){
    FocusItem f=focused(); if(f==null) return;
    float cx=ox+(f.gx+0.5f)*tile, cy=oy+(f.gy+0.5f)*tile;
    float pulse=0.5f+0.5f*(float)Math.sin(now/280.0);
    float rw=tile*(0.66f+0.04f*pulse), top=cy-tile*1.02f, bot=cy+tile*0.74f;
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(3.5f*u);
    p.setColor(withAlpha(GOLD,0.75f+0.25f*pulse));
    hudRect.set(cx-rw,top,cx+rw,bot);
    c.drawRoundRect(hudRect,14*u,14*u,p);
    p.setStyle(Paint.Style.FILL);
    if(!inspectorOpen){
        String label=f.label+"  ·  OK";
        p.setTypeface(SANS_B); p.setTextSize(20*u);
        float lw=p.measureText(label)+28*u;
        float lx=Math.max(roomLeft+6*u,Math.min(roomRight-lw-6*u,cx-lw/2));
        float ly=Math.max(roomTop+4*u,top-40*u);
        p.setColor(0xE60B2028);
        hudRect.set(lx,ly,lx+lw,ly+34*u); c.drawRoundRect(hudRect,10*u,10*u,p);
        p.setColor(GOLD); c.drawText(label,lx+14*u,ly+24*u,p);
    }
}
String lastLedgerFor(Office o,String agentId){
    for(int i=o.ledger.size()-1;i>=0;i--){
        String[] parts=o.ledger.get(i).split(" ");
        if(parts.length>1 && parts[1].equals(agentId)) return formatEntry(o.ledger.get(i));
    }
    return "no ledger entries yet";
}
String[] objectInfo(Office o,String id){
    // {description, live line} — prices/counts from the sim, never invented
    switch(id){
        case "memory_wall": return new String[]{
            "Pin a note here to remember. Pinning costs 100 + 1 per character; reading costs 50, and 15 of that goes to the author. Forgetting is free.",
            o.notes.size()+" notes on the wall · "+o.archivedNotes+" archived"};
        case "ledger_shelf": return new String[]{
            "Every spend is ledgered. The ticker below is the recent tail; the full record lives on the Stick.",
            o.ledger.size()+" ledger entries in the tail"};
        case "coffee": return new String[]{
            "Coffee at the counter. Flavor with a price tag: 15 tokens, standing here.",
            "steam is free to look at"};
        case "door": return new String[]{
            "Where residents arrive and check in. Jacob leaves no ghost; he is the only continuous one, and he is free.",
            "epoch "+o.epoch+" of this office"};
        case "k10_corner": return new String[]{
            "K10's charging dock. K10 is the only resident with a physical body outside this room.",
            o.agents.get("k10")!=null&&o.isHere(o.agents.get("k10"))?"K10 is present":"K10 is gone (powered down)"};
        case "window": return new String[]{
            "The sky follows the Stick's real clock: dawn, day, dusk, night, moon and all.",
            "device time "+CLOCK.format(new Date())};
        case "water_cooler": return new String[]{
            "Gossip costs 30 to post, 10 to listen to the last 10. Cheap broadcast, if you are standing here.",
            o.gossip.size()+" gossip entries"};
        case "whiteboard": {
            int open=0; for(Office.Task t:o.tasks) if(t.status.equals("open")) open++;
            return new String[]{
                "Tasks with bounty escrow. Post 50, claim 20, done 20. Unclaimed bounties grow +5%/day; payout releases only on confirm.",
                o.tasks.size()+" tasks · "+open+" open"};
        }
        case "mailbox": return new String[]{
            "Drop mail free within reach; collecting costs 15. The red flag means unread, bridge mail included.",
            (o.unreadMail()+o.inbox.size())+" unread"};
        case "shredder": return new String[]{
            "Erase your own note permanently for 200. Deliberate forgetting costs more than remembering did. Content is never ledgered.",
            o.shredderBin+" shredded"};
        case "meeting_table": return new String[]{
            "Speak here for 40 and it goes into the minutes with true attendance. Reading minutes costs 10.",
            o.minutes.size()+" minute entries"};
        case "plant": return new String[]{
            "Water it for 10 and it grows a stage every 3 waterings. It wilts truthfully after 48 hours dry.",
            "stage "+o.plantStage()+" · "+o.plantWaterings+" waterings"+(o.plantWilted()?" · thirsty":"")};
        case "supply_closet": return new String[]{
            "The Janitor's corner. He does real maintenance on rounds, every job ledgered. Nobody can drive him; agents can tip him.",
            o.janitorRounds+" rounds · "+o.janitorTasksDone+" jobs done"};
        case "lockers": {
            int items=0; for(Office.Locker lk:o.lockers.values()) items+=lk.items.size();
            return new String[]{
                "Private persistent space. Put 20, get or take 10, expand +5 slots for 500. Contents never appear in /state; only counts do.",
                o.lockers.size()+" lockers · "+items+" items kept"};
        }
        default: return new String[]{"Part of the room. The simulation is the truth; this only illustrates it.",""};
    }
}
void drawInspector(Canvas c,Office o,int W,int H,float u,long now){
    FocusItem f=focused(); if(f==null){ inspectorOpen=false; return; }
    p.setStyle(Paint.Style.FILL); p.setColor(0x8C050E12);
    c.drawRect(0,0,W,H,p);
    String title=f.label, subtitle="";
    List<String[]> rows=new ArrayList<>();
    String body="";
    if(f.kind.equals("agent")){
        Office.Agent a=o.agents.get(f.id); if(a==null){ inspectorOpen=false; return; }
        subtitle=a.human?"the continuous one":(a.pending?"pending guest":a.guest?"guest resident":"resident");
        rows.add(new String[]{"Balance",a.human?"free":fmt(a.tokens)+" tokens"});
        rows.add(new String[]{"Presence",gapLabel(a,now)+(a.present?"":" · checked out")});
        rows.add(new String[]{"Position","("+a.x+", "+a.y+")  ·  desk ("+a.deskX+", "+a.deskY+")"});
        Office.Locker lk=o.lockers.get(a.id);
        rows.add(new String[]{"Locker",lk==null?"none":lk.items.size()+" / "+lk.capacity+" items"});
        if(!a.human) rows.add(new String[]{"Context load",a.contextLoad+" (paper stack on the desk)"});
        body=(a.status==null||a.status.isEmpty())?"No status set.":a.status;
        rows.add(new String[]{"Last ledger",lastLedgerFor(o,a.id)});
    } else if(f.kind.equals("tool")){
        Office.Tool t=o.tools.get(f.id);
        subtitle="resident-built tool";
        if(t!=null){
            rows.add(new String[]{"Owner",t.owner});
            rows.add(new String[]{"Price","◆"+fmt(t.price)+" per use (70% owner / 30% house)"});
            rows.add(new String[]{"Status",t.status});
            rows.add(new String[]{"Uses",t.uses+" · revenue ◆"+fmt(t.revenue)});
            rows.add(new String[]{"Position","("+t.x+", "+t.y+")"});
            body=t.returnsText==null?"":t.returnsText;
        }
    } else {
        int[] pos=Office.OBJECTS.get(f.id);
        subtitle="in the room";
        String[] info=objectInfo(o,f.id);
        body=info[0];
        if(pos!=null) rows.add(new String[]{"Position","("+pos[0]+", "+pos[1]+")"});
        if(!info[1].isEmpty()) rows.add(new String[]{"Right now",info[1]});
    }
    float cw=Math.min(700*u,W-96*u);
    p.setTypeface(SANS); p.setTextSize(23*u);
    List<String> bodyLines=wrapN(body,cw-56*u,4);
    float ch=118*u+bodyLines.size()*32*u+18*u+rows.size()*38*u+52*u;
    float cx=(W-cw)/2, cy=Math.max(124*u,(H-ch)/2);
    p.setStyle(Paint.Style.FILL); p.setColor(0xF2122E38);
    hudRect.set(cx,cy,cx+cw,cy+ch); c.drawRoundRect(hudRect,20*u,20*u,p);
    p.setStyle(Paint.Style.STROKE); p.setStrokeWidth(2*u); p.setColor(GOLD);
    c.drawRoundRect(hudRect,20*u,20*u,p); p.setStyle(Paint.Style.FILL);
    p.setColor(f.color); c.drawCircle(cx+42*u,cy+48*u,13*u,p);
    p.setTypeface(SANS_B); p.setTextSize(36*u); p.setColor(BONE);
    c.drawText(fitText(title,cw-150*u),cx+70*u,cy+60*u,p);
    p.setTypeface(SANS); p.setTextSize(21*u); p.setColor(MIST);
    c.drawText(subtitle,cx+70*u,cy+92*u,p);
    float ry=cy+118*u;
    p.setTypeface(SANS); p.setTextSize(23*u); p.setColor(BONE);
    for(String line:bodyLines){ c.drawText(line,cx+28*u,ry+24*u,p); ry+=32*u; }
    ry+=18*u;
    for(String[] row:rows){
        p.setTypeface(SANS_B); p.setTextSize(20*u); p.setColor(FAINT);
        c.drawText(row[0].toUpperCase(Locale.US),cx+28*u,ry+24*u,p);
        p.setTypeface(SANS); p.setTextSize(23*u); p.setColor(BONE);
        c.drawText(fitText(row[1],cw-240*u),cx+212*u,ry+24*u,p);
        ry+=38*u;
    }
    p.setTypeface(SANS); p.setTextSize(19*u); p.setColor(FAINT);
    String foot="D-pad moves focus  ·  OK / Back closes  ·  read-only, no commanding agents";
    c.drawText(fitText(foot,cw-56*u),cx+28*u,cy+ch-24*u,p);
}

// ---------- HUD lane ----------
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
final Map<String,Long> lastTokens=new HashMap<>();    // floater trigger (once per change)
final Map<String,Float> presence=new HashMap<>();     // 0 gone .. 1 here
final Map<String,String> statusSeen=new HashMap<>();
final Map<String,Long> statusBorn=new HashMap<>();
final Map<Integer,Long> noteBorn=new HashMap<>();
final List<float[]> floaters=new ArrayList<>();       // x,y,bornMs,amount,agentHash
final List<String> floaterText=new ArrayList<>();
String tickerCache=""; int tickerLedgerSize=-1; long tickerFlashAt=0;
float tickerOffset=0; long lastFrameMs=0;

float clamp01(float v){ return v<0?0:v>1?1:v; }
float easeOut(float t){ t=clamp01(t); return 1-(1-t)*(1-t)*(1-t); }
float easeBack(float t){ t=clamp01(t); float c=1.70158f;
    return 1+(c+1)*(t-1)*(t-1)*(t-1)+c*(t-1)*(t-1); }
int withAlpha(int color,float a){
    return (color&0x00FFFFFF)|((int)(clamp01(a)*255)<<24); }
String fmt(long n){ return String.format(Locale.US,"%,d",n); }
String uptime(long ms){ long s=ms/1000;
    if(s<3600) return (s/60)+"m up";
    if(s<86400) return (s/3600)+"h "+((s%3600)/60)+"m up";
    return (s/86400)+"d "+((s%86400)/3600)+"h up"; }
boolean needsAttention(Office.Agent a){
    // v0.1 convention: status starting with "!" = Jacob needed.
    // Upgrade path: Agent.needsAttention boolean + "attention" action in Office.
    return isHere(a,System.currentTimeMillis()) && a.status!=null && a.status.startsWith("!");
}
void updateHud(Office o,long now){
    for(Office.Agent a:o.agents.values()){
        // balance tween + spend floater
        Long shown=shownTokens.get(a.id);
        Long last=lastTokens.get(a.id);
        if(shown==null){ shownTokens.put(a.id,a.tokens); lastTokens.put(a.id,a.tokens); }
        else if(shown!=a.tokens){
            long delta=a.tokens-shown;
            if(!a.human && last!=null && last!=a.tokens){
                float[] dp=drawPos.get(a.id);
                if(dp!=null){
                    floaters.add(new float[]{dp[0],dp[1],now,delta});
                    floaterText.add((delta<0?"":"+")+fmt(delta));
                }
            }
            lastTokens.put(a.id,a.tokens);
            long step=Math.max(1,Math.abs(delta)/6);
            shownTokens.put(a.id, shown+(delta>0?step:-step));
            if(Math.abs(a.tokens-shownTokens.get(a.id))<2)
                shownTokens.put(a.id,a.tokens);
        }
        // presence easing (materialize fast, dissolve slow)
        Float pr=presence.get(a.id);
        boolean here=isHere(a,now);
        float target=here?1f:0f;
        if(pr==null) pr=target;
        float rate=here?0.10f:0.045f;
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
    String meta="v"+Office.VERSION+" · epoch "+o.epoch+"  ·  "+uptime(now-o.bootTime)+"  ·  "
              + o.notes.size()+" notes  ·  "+o.ledger.size()+" ledger";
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
void drawNameplate(Canvas c,Office.Agent a,float cx,float topY,float u,float alpha){
    String name=a.name;
    String bal=a.human?"the continuous one":fmt(shownTokens.getOrDefault(a.id,a.tokens));
    p.setTypeface(SANS_B); p.setTextSize(27*u);
    float nw=p.measureText(name);
    p.setTypeface(a.human?SANS:MONO); p.setTextSize(a.human?19*u:24*u);
    float bw=p.measureText(bal)+(a.human?0:34*u);
    float w=Math.max(nw,bw)+44*u, h=64*u, y=topY;
    float x=Math.max(roomLeft+6*u,Math.min(roomRight-w-6*u,cx-w/2));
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
    c.drawText(name,x+w/2-nw/2+8*u,y+30*u,p);
    // balance row
    if(a.human){
        p.setTypeface(SANS); p.setTextSize(19*u); p.setColor(withAlpha(FAINT,alpha));
        c.drawText(bal,x+w/2-bw/2,y+55*u,p);
    } else {
        int balColor=a.id.equals("janitor")?GOLD:(a.tokens<500?ALERT_HOT:(a.tokens<2000?ALERT:GOLD));
        drawCoin(c,x+w/2-bw/2+11*u,y+47*u,11*u,alpha);
        p.setTypeface(MONO); p.setTextSize(24*u);
        p.setColor(withAlpha(balColor,alpha));
        c.drawText(bal,x+w/2-bw/2+30*u,y+55*u,p);
    }
}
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

void drawBubble(Canvas c,Office.Agent a,float cx,float cy,float tile,boolean bottomRow,float u,long now){
    boolean speaking=a.speech!=null&&!a.speech.isEmpty()
        &&now-a.speechTime<90000;
    if(!speaking&&(a.status==null||a.status.isEmpty())) return;
    String raw=speaking?("→ "+a.speechTo+": "+a.speech):a.status;
    if(raw.length()>140) raw=raw.substring(0,137)+"...";
    String text=raw.startsWith("!")?raw.substring(1).trim():raw;
    if(text.isEmpty()) return;
    long born=statusBorn.getOrDefault(a.id,now);
    float age=(now-born)/1000f;
    float pop=easeBack(Math.min(1f,age/0.28f));
    float alpha=(age>90?0.6f:1f)*clamp01(age/0.15f);
    // Bubble stays inside the room rect (never under the header, never
    // past the rail): clamp x, and flip below the nameplate when there
    // is no headroom above the agent (memory-wall row).
    float minX=roomLeft+8*u, maxX=roomRight-8*u;
    float minY=Math.max(roomTop+8*u,104*u), maxY=roomBottom-8*u;
    p.setTypeface(SANS); p.setTextSize(25*u);
    List<String> lines=wrap(text,Math.min(320*u,maxX-minX-44*u));
    float tw=0; for(String l:lines) tw=Math.max(tw,p.measureText(l));
    float bw=Math.min(tw+44*u,maxX-minX), bh=lines.size()*32*u+26*u;
    float bx=Math.max(minX,Math.min(maxX-bw,cx-bw/2));
    float bob=(float)Math.sin(now/600.0+a.id.hashCode())*2.5f*u;
    float headTopY=cy-tile*(bottomRow?2.15f:1.05f);
    float byAbove=headTopY-bh-26*u+bob;
    boolean flip=byAbove<minY;
    float belowY=cy+tile*0.62f+74*u;   // under the nameplate
    float by=flip?belowY+bob:byAbove;
    by=Math.max(minY,Math.min(maxY-bh,by));
    // scale-pop around tail point
    float anchorY=flip?by:headTopY-8*u;
    c.save();
    c.translate(cx,anchorY); c.scale(0.85f+0.15f*pop,0.85f+0.15f*pop);
    c.translate(-cx,-anchorY);
    // shadow + body
    p.setStyle(Paint.Style.FILL);
    p.setColor(withAlpha(0xFF000000,0.35f*alpha));
    hudRect.set(bx,by+5*u,bx+bw,by+bh+5*u); c.drawRoundRect(hudRect,16*u,16*u,p);
    p.setColor(withAlpha(BONE,0.97f*alpha));
    hudRect.set(bx,by,bx+bw,by+bh); c.drawRoundRect(hudRect,16*u,16*u,p);
    // tail (points up at the agent when the bubble flipped below)
    hudPath.reset();
    float tailX=Math.max(bx+24*u,Math.min(bx+bw-24*u,cx));
    if(flip){
        hudPath.moveTo(tailX-11*u,by+2*u);
        hudPath.lineTo(tailX+11*u,by+2*u);
        hudPath.lineTo(cx,belowY-8*u);
    } else {
        hudPath.moveTo(tailX-11*u,by+bh-2*u);
        hudPath.lineTo(tailX+11*u,by+bh-2*u);
        hudPath.lineTo(cx,headTopY-6*u);
    }
    hudPath.close();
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

        String ip(){
            try{
                WifiManager wm=(WifiManager)getContext().getApplicationContext().getSystemService(Context.WIFI_SERVICE);
                int i=wm.getConnectionInfo().getIpAddress();
                if(i!=0) return (i&0xff)+"."+((i>>8)&0xff)+"."+((i>>16)&0xff)+"."+((i>>24)&0xff);
            }catch(Exception ignored){}
            return "no-wifi";
        }
    }
}
