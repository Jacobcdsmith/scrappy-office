package dev.jacobcdsmith.scrappyoffice;

import android.content.Context;
import org.json.*;
import java.io.*;
import java.util.*;

// The simulation is the truth. The TV only illustrates it.
// Agents are somewhere, objects are somewhere, and moving/remembering costs tokens.
public class Office {
    public static final int W = 24, H = 13, PORT = 8770;
    public static final String VERSION = "0.8.0";
    public static final int PRICE_MOVE_PER_TILE = 10, PRICE_PIN = 100, PRICE_READ = 50, PRICE_STATUS = 25;
    public static final int PRICE_GOSSIP=30, PRICE_LISTEN=10, PRICE_POST_TASK=50, PRICE_CLAIM=20,
        PRICE_DONE=20, PRICE_CHECK_MAIL=15, PRICE_ERASE=200, PRICE_SPEAK=40, PRICE_MINUTES=10,
        PRICE_WATER=10, PRICE_SUMMON_JANITOR=50;
    // v0.7 talk anywhere: heads turn free, speech costs, collabs shared.
    public static final int PRICE_TALK=20, PRICE_TALK_READ=10, PRICE_HANDOFF=20,
        PRICE_COLLAB_START=50, PRICE_COLLAB_POST=20, PRICE_COLLAB_READ=10;
    // v0.4 additive economy: tokens buy MORE (continuity, private space,
    // attention). Baseline resources are never ransomed back.
    public static final int PRICE_LOCKER_PUT=20, PRICE_LOCKER_GET=10,
        PRICE_LOCKER_TAKE=10, PRICE_LOCKER_EXPAND=500;
    public static final int ROYALTY_READ=15, DAILY_ALLOWANCE=500;
    // v0.5 BYOA + build-your-own-tool. Additive only, same law.
    public static final int PRICE_COFFEE=15, PRICE_TOOL_SLOT=2000, CHECKIN_BALANCE=2000;
    public static final String[] CORE={"muse","chat","gemini","k10","jacob","janitor"};
    static final int[][] DESK_SPOTS={{7,8},{15,8},{3,3},{20,7},{3,8},{15,10}}; // 11,8 retired: meeting table
    static final int[][] TOOL_SPOTS={{4,2},{8,2},{4,7},{20,7},{8,10},{15,10},{5,5},{17,11}};
    static final int[][] LOCKER_SPOTS={{19,12},{20,12},{21,12}};
    public static final long PRESENCE_GAP_MS=30L*60*1000;

    public static class Agent {
        public String id, name; public int color, x, y, deskX, deskY;
        public long tokens = 10000; public boolean present = true, human = false;
        public int contextLoad = 0; public String status = "";
        public long lastSeen = System.currentTimeMillis(); public long statusTime = 0;
        public int lastAllowanceDay = 0;   // yyyyMMdd of last daily allowance
        // v0.5 BYOA identity
        public boolean core=true, guest=false, pending=false, archived=false, hasDesk=true;
        public String tokenHash=""; public int toolSlots=0;
        // v0.7 embodied talk state
        public int facingDeg=90; public String facingTarget="";
        public String speech="", speechTo=""; public long speechTime=0;
        Agent(String id, String name, int color, int x, int y) {
            this.id=id; this.name=name; this.color=color; this.x=deskX=x; this.y=deskY=y;
        }
    }
    public static class Note { public String author, text; public long time, cost; }
    public static class Entry { public String author, text, attendees=""; public long time;
        Entry(String a,String t){author=a;text=t;time=System.currentTimeMillis();} }
    public static class Task { public String text, author, claimant="", status="open";
        public long time; public long bounty=0, payout=0; }  // bounty escrowed; payout frozen at claim
    // Locker: private persistent space. Contents NEVER leave via /state;
    // only the owner (or Jacob) reads them, standing at the locker.
    public static class Locker { public String owner; public int capacity=5;
        public final List<Entry> items=new ArrayList<>(); }
    public static class BridgeMsg { public String from,to,text; public long time; public boolean nudge=false; }
    // Build-your-own-tool: declarative, sandboxed. The sim interprets;
    // no arbitrary code ever runs on the stick.
    public static class Tool { public String name, owner, returnsText, status="pending";
        public int x,y; public long price, cooldownSec, created, lastUsed=0, uses=0, revenue=0;
        public final Map<String,Long> lastUseBy=new HashMap<>();
        public boolean idleArchived(){ long ref=lastUsed>0?lastUsed:created;
            return System.currentTimeMillis()-ref>30L*24*3600*1000; } }
    public static class Mail { public String from, to, text; public long time; public boolean read=false; }
    public static class TalkMsg { public long id; public String from, channel, text;
        public final List<String> to=new ArrayList<>(), readBy=new ArrayList<>();
        public long time, replyTo=0, collabId=0; }
    public static class Collab { public long id; public String title, creator, status="proposed";
        public final List<String> participants=new ArrayList<>(), joined=new ArrayList<>();
        public final List<Entry> workspace=new ArrayList<>(); public long time; }

    // Objects: name -> {x,y}
    public static final LinkedHashMap<String,int[]> OBJECTS = new LinkedHashMap<>();
    static {
        OBJECTS.put("memory_wall", new int[]{12,1});
        OBJECTS.put("ledger_shelf", new int[]{21,1});
        OBJECTS.put("coffee", new int[]{2,1});
        OBJECTS.put("door", new int[]{12,11});
        OBJECTS.put("k10_corner", new int[]{21,10});
        OBJECTS.put("window", new int[]{2,10});
        OBJECTS.put("water_cooler", new int[]{1,5});
        OBJECTS.put("whiteboard", new int[]{19,5});
        OBJECTS.put("mailbox", new int[]{10,11});
        OBJECTS.put("shredder", new int[]{16,3});
        OBJECTS.put("meeting_table", new int[]{10,8}); // center rug (UI eval)
        OBJECTS.put("plant", new int[]{5,11});
        OBJECTS.put("supply_closet", new int[]{23,12});
        // v0.4 locker row along the bottom wall
        OBJECTS.put("lockers", new int[]{16,12});
        OBJECTS.put("locker_muse", new int[]{14,12});
        OBJECTS.put("locker_chat", new int[]{15,12});
        OBJECTS.put("locker_gemini", new int[]{16,12});
        OBJECTS.put("locker_k10", new int[]{17,12});
        OBJECTS.put("locker_jacob", new int[]{18,12});
    }

    private static Office instance;
    public final LinkedHashMap<String,Agent> agents = new LinkedHashMap<>();
    public final List<Note> notes = new ArrayList<>();
    public final List<Entry> gossip = new ArrayList<>(), minutes = new ArrayList<>();
    public final List<Task> tasks = new ArrayList<>();
    public final List<Mail> mail = new ArrayList<>();
    public final LinkedHashMap<String,Locker> lockers = new LinkedHashMap<>();
    // App as bridge hub: per-agent inbox queue + outbound queue for hog relay.
    // No cloud credentials on the stick, ever; hog drains /outbox.
    public final List<BridgeMsg> inbox = new ArrayList<>(), outbox = new ArrayList<>();
    public final LinkedHashMap<String,Tool> tools = new LinkedHashMap<>();
    public final List<TalkMsg> talk = new ArrayList<>();
    public final List<Collab> collabs = new ArrayList<>();
    public long nextTalkId=1, nextCollabId=1;
    public String eotmAgent="", eotmMonth="";   // employee of the month (Jacob names)
    public int plantWaterings = 0, shredderBin = 0, archivedNotes = 0;
    public long plantLastWatered = 0;
    // Janitor: NPC maintenance. Present when agents are gone; rounds continue in gaps.
    public long janitorLastRound = 0; public int janitorRounds = 0, janitorTasksDone = 0;
    public volatile boolean janitorWorking = false;
    private final java.util.concurrent.BlockingQueue<String[]> janitorQueue =
        new java.util.concurrent.LinkedBlockingQueue<>();
    public final List<String> ledger = new ArrayList<>();
    private File ledgerFile;
    private File dir;
    public int epoch = 0;
    public boolean persistDegraded = false;
    public final long bootTime = System.currentTimeMillis();

    public static synchronized Office get(Context ctx) {
        if (instance == null) instance = new Office(ctx);
        return instance;
    }
    private Office(Context ctx) { init(ctx.getFilesDir()); }
    Office(File d) { init(d); } // tests / desktop harness
    private void init(File d) {
        dir = d; dir.mkdirs();
        ledgerFile = new File(dir, "ledger.log");
        add(new Agent("muse","Muse",0xFF00C8BE,6,5));
        add(new Agent("chat","Chat",0xFF7ED957,10,5));
        add(new Agent("gemini","Gemini",0xFF5A8CFF,14,5));
        add(new Agent("k10","K10",0xFFFFA03C,21,10));
        Agent j = new Agent("jacob","Jacob",0xFFF2F2E6,12,11); j.human=true; j.tokens=0; add(j);
        Agent jan = new Agent("janitor","Janitor",0xFF8A9299,22,12); jan.tokens=0; add(jan);
        for(String id:new String[]{"muse","chat","gemini","k10","jacob"}){
            Locker lk=new Locker(); lk.owner=id; lockers.put(id,lk);
        }
        loadLedgerTail();
        boolean restored = loadSnapshot();
        epoch++;                       // every fresh start is a new life
        log("office", (restored?"reopened":"opened")+" epoch="+epoch, 0);
        persist();
        Thread worker=new Thread(this::janitorWorker); worker.setDaemon(true); worker.start();
        Thread sched=new Thread(()->{ while(true){ try{ Thread.sleep(60000);
            synchronized(this){ if(System.currentTimeMillis()-janitorLastRound>30*60*1000 && !janitorWorking)
                startRoundLocked("scheduled"); } }catch(Exception ignored){} } });
        sched.setDaemon(true); sched.start();
    }

    private void loadLedgerTail() {
        try {
            if (!ledgerFile.exists()) return;
            BufferedReader r=new BufferedReader(new FileReader(ledgerFile));
            String line; List<String> all=new ArrayList<>();
            while((line=r.readLine())!=null) if(!line.isEmpty()) all.add(line);
            r.close();
            int from=Math.max(0,all.size()-500);
            for(int i=from;i<all.size();i++) ledger.add(all.get(i));
        } catch(Exception ignored){}
    }

    // Atomic snapshot: tmp + fsync + rename, previous kept as .bak.
    synchronized void persist() {
        try {
            JSONObject s=new JSONObject();
            s.put("schema",1); s.put("epoch",epoch);
            JSONArray ag=new JSONArray();
            for(Agent a:agents.values()) ag.put(new JSONObject()
                .put("id",a.id).put("x",a.x).put("y",a.y).put("tokens",a.tokens)
                .put("present",a.present).put("context_load",a.contextLoad)
                .put("status",a.status).put("last_seen",a.lastSeen).put("status_time",a.statusTime)
                .put("last_allowance_day",a.lastAllowanceDay)
                .put("name",a.name).put("color",a.color)
                .put("desk_x",a.deskX).put("desk_y",a.deskY)
                .put("core",a.core).put("guest",a.guest).put("pending",a.pending)
                .put("archived",a.archived).put("has_desk",a.hasDesk)
                .put("token_hash",a.tokenHash).put("tool_slots",a.toolSlots)
                .put("facing_deg",a.facingDeg).put("facing_target",a.facingTarget)
                .put("speech",a.speech).put("speech_to",a.speechTo)
                .put("speech_time",a.speechTime));
            s.put("agents",ag);
            JSONArray nt=new JSONArray();
            for(Note n:notes) nt.put(new JSONObject().put("author",n.author)
                .put("text",n.text).put("time",n.time).put("cost",n.cost));
            s.put("notes",nt);
            JSONArray gs=new JSONArray();
            for(Entry e:gossip) gs.put(new JSONObject().put("author",e.author).put("text",e.text).put("time",e.time));
            s.put("gossip",gs);
            JSONArray mn=new JSONArray();
            for(Entry e:minutes) mn.put(new JSONObject().put("author",e.author).put("text",e.text).put("time",e.time).put("attendees",e.attendees));
            s.put("minutes",mn);
            JSONArray tk=new JSONArray();
            for(Task t:tasks) tk.put(new JSONObject().put("text",t.text).put("author",t.author)
                .put("claimant",t.claimant).put("status",t.status).put("time",t.time)
                .put("bounty",t.bounty).put("payout",t.payout));
            s.put("tasks",tk);
            JSONArray ml=new JSONArray();
            for(Mail m:mail) ml.put(new JSONObject().put("from",m.from).put("to",m.to)
                .put("text",m.text).put("time",m.time).put("read",m.read));
            s.put("mail",ml);
            s.put("plant_waterings",plantWaterings).put("plant_last_watered",plantLastWatered);
            s.put("shredder_bin",shredderBin).put("archived_notes",archivedNotes);
            s.put("janitor_last_round",janitorLastRound).put("janitor_rounds",janitorRounds)
             .put("janitor_tasks_done",janitorTasksDone);
            JSONArray tls=new JSONArray();
            for(Tool t:tools.values()){
                JSONObject lu=new JSONObject();
                for(Map.Entry<String,Long> e:t.lastUseBy.entrySet()) lu.put(e.getKey(),e.getValue());
                tls.put(new JSONObject().put("name",t.name).put("owner",t.owner)
                    .put("x",t.x).put("y",t.y).put("price",t.price)
                    .put("returns_text",t.returnsText).put("cooldown_sec",t.cooldownSec)
                    .put("status",t.status).put("created",t.created)
                    .put("last_used",t.lastUsed).put("uses",t.uses)
                    .put("revenue",t.revenue).put("last_use_by",lu));
            }
            s.put("tools",tls);
            JSONObject lks=new JSONObject();
            for(Locker lk:lockers.values()){
                JSONArray items=new JSONArray();
                for(Entry e:lk.items) items.put(new JSONObject()
                    .put("author",e.author).put("text",e.text).put("time",e.time));
                lks.put(lk.owner,new JSONObject().put("capacity",lk.capacity).put("items",items));
            }
            s.put("lockers",lks);
            JSONArray ib=new JSONArray();
            for(BridgeMsg m:inbox) ib.put(new JSONObject().put("from",m.from)
                .put("to",m.to).put("text",m.text).put("time",m.time).put("nudge",m.nudge));
            s.put("inbox",ib);
            JSONArray ob=new JSONArray();
            for(BridgeMsg m:outbox) ob.put(new JSONObject().put("from",m.from)
                .put("to",m.to).put("text",m.text).put("time",m.time).put("nudge",m.nudge));
            s.put("outbox",ob);
            s.put("eotm_agent",eotmAgent).put("eotm_month",eotmMonth);
            JSONArray tk2=new JSONArray();
            for(TalkMsg m:talk) tk2.put(new JSONObject().put("id",m.id).put("from",m.from)
                .put("to",new JSONArray(m.to)).put("read_by",new JSONArray(m.readBy))
                .put("channel",m.channel).put("text",m.text).put("time",m.time)
                .put("reply_to",m.replyTo).put("collab_id",m.collabId));
            s.put("talk",tk2); s.put("next_talk_id",nextTalkId);
            JSONArray cb=new JSONArray();
            for(Collab col:collabs){ JSONArray ws=new JSONArray();
                for(Entry e:col.workspace) ws.put(new JSONObject().put("author",e.author)
                    .put("text",e.text).put("time",e.time));
                cb.put(new JSONObject().put("id",col.id).put("title",col.title)
                    .put("creator",col.creator).put("status",col.status).put("time",col.time)
                    .put("participants",new JSONArray(col.participants))
                    .put("joined",new JSONArray(col.joined)).put("workspace",ws)); }
            s.put("collabs",cb); s.put("next_collab_id",nextCollabId);
            File tmp=new File(dir,"state.json.tmp");
            FileOutputStream fos=new FileOutputStream(tmp);
            fos.write(s.toString().getBytes("UTF-8"));
            fos.getFD().sync(); fos.close();
            File cur=new File(dir,"state.json"), bak=new File(dir,"state.json.bak");
            if(cur.exists()){ bak.delete(); cur.renameTo(bak); }
            if(!tmp.renameTo(cur)) throw new IOException("rename failed");
            persistDegraded=false;
        } catch(Exception e){ persistDegraded=true; }
    }

    private boolean loadSnapshot() {
        String[] names={"state.json","state.json.bak"};
        for(String name:names){
            try {
                File f=new File(dir,name);
                if(!f.exists()) continue;
                byte[] buf=new byte[(int)f.length()];
                FileInputStream fis=new FileInputStream(f);
                int off=0,n; while((n=fis.read(buf,off,buf.length-off))>0) off+=n;
                fis.close();
                JSONObject s=new JSONObject(new String(buf,"UTF-8"));
                if(s.optInt("schema",0)!=1) continue;
                epoch=s.optInt("epoch",0);
                JSONArray ag=s.optJSONArray("agents");
                if(ag!=null) for(int i=0;i<ag.length();i++){
                    JSONObject ja=ag.getJSONObject(i);
                    Agent a=agents.get(ja.optString("id"));
                    if(a==null){   // BYOA agent restored from snapshot
                        a=new Agent(ja.optString("id"),ja.optString("name",ja.optString("id")),
                            ja.optInt("color",0xFFC8A86B),ja.optInt("desk_x",12),ja.optInt("desk_y",11));
                        a.core=false; agents.put(a.id,a);
                    }
                    a.name=ja.optString("name",a.name); a.color=ja.optInt("color",a.color);
                    a.deskX=ja.optInt("desk_x",a.deskX); a.deskY=ja.optInt("desk_y",a.deskY);
                    a.core=ja.optBoolean("core",a.core); a.guest=ja.optBoolean("guest",false);
                    a.pending=ja.optBoolean("pending",false);
                    a.archived=ja.optBoolean("archived",false);
                    a.hasDesk=ja.optBoolean("has_desk",true);
                    a.tokenHash=ja.optString("token_hash","");
                    a.toolSlots=ja.optInt("tool_slots",0);
                    if(!a.core && lockers.get(a.id)==null){
                        Locker lk=new Locker(); lk.owner=a.id; lockers.put(a.id,lk);
                        registerLockerObject(a.id);
                    }
                    a.x=ja.optInt("x",a.x); a.y=ja.optInt("y",a.y);
                    a.tokens=ja.optLong("tokens",a.tokens);
                    a.present=ja.optBoolean("present",true);
                    a.contextLoad=ja.optInt("context_load",0);
                    a.status=ja.optString("status","");
                    a.lastSeen=ja.optLong("last_seen",a.lastSeen);
                    a.statusTime=ja.optLong("status_time",0);
                    a.lastAllowanceDay=ja.optInt("last_allowance_day",0);
                    a.facingDeg=ja.optInt("facing_deg",90);
                    a.facingTarget=ja.optString("facing_target","");
                    a.speech=ja.optString("speech",""); a.speechTo=ja.optString("speech_to","");
                    a.speechTime=ja.optLong("speech_time",0);
                }
                JSONArray nt=s.optJSONArray("notes");
                if(nt!=null) for(int i=0;i<nt.length();i++){
                    JSONObject jn=nt.getJSONObject(i);
                    Note note=new Note();
                    note.author=jn.optString("author"); note.text=jn.optString("text");
                    note.time=jn.optLong("time"); note.cost=jn.optLong("cost");
                    notes.add(note);
                }
                JSONArray gs=s.optJSONArray("gossip");
                if(gs!=null) for(int i=0;i<gs.length();i++){ JSONObject j=gs.getJSONObject(i);
                    Entry e=new Entry(j.optString("author"),j.optString("text")); e.time=j.optLong("time"); gossip.add(e); }
                JSONArray mn=s.optJSONArray("minutes");
                if(mn!=null) for(int i=0;i<mn.length();i++){ JSONObject j=mn.getJSONObject(i);
                    Entry e=new Entry(j.optString("author"),j.optString("text")); e.time=j.optLong("time"); e.attendees=j.optString("attendees",""); minutes.add(e); }
                JSONArray tk=s.optJSONArray("tasks");
                if(tk!=null) for(int i=0;i<tk.length();i++){ JSONObject j=tk.getJSONObject(i);
                    Task t=new Task(); t.text=j.optString("text"); t.author=j.optString("author");
                    t.claimant=j.optString("claimant",""); t.status=j.optString("status","open");
                    t.time=j.optLong("time"); t.bounty=j.optLong("bounty",0);
                    t.payout=j.optLong("payout",0); tasks.add(t); }
                JSONArray ml=s.optJSONArray("mail");
                if(ml!=null) for(int i=0;i<ml.length();i++){ JSONObject j=ml.getJSONObject(i);
                    Mail m=new Mail(); m.from=j.optString("from"); m.to=j.optString("to");
                    m.text=j.optString("text"); m.time=j.optLong("time"); m.read=j.optBoolean("read"); mail.add(m); }
                plantWaterings=s.optInt("plant_waterings",0);
                plantLastWatered=s.optLong("plant_last_watered",0);
                shredderBin=s.optInt("shredder_bin",0);
                archivedNotes=s.optInt("archived_notes",0);
                janitorLastRound=s.optLong("janitor_last_round",0);
                janitorRounds=s.optInt("janitor_rounds",0);
                janitorTasksDone=s.optInt("janitor_tasks_done",0);
                JSONArray tls=s.optJSONArray("tools");
                if(tls!=null) for(int i=0;i<tls.length();i++){
                    JSONObject j=tls.getJSONObject(i); Tool t=new Tool();
                    t.name=j.optString("name"); t.owner=j.optString("owner");
                    t.x=j.optInt("x"); t.y=j.optInt("y"); t.price=j.optLong("price");
                    t.returnsText=j.optString("returns_text","");
                    t.cooldownSec=j.optLong("cooldown_sec",0);
                    t.status=j.optString("status","pending");
                    t.created=j.optLong("created"); t.lastUsed=j.optLong("last_used",0);
                    t.uses=j.optLong("uses",0); t.revenue=j.optLong("revenue",0);
                    JSONObject lu=j.optJSONObject("last_use_by");
                    if(lu!=null){ Iterator<String> it=lu.keys();
                        while(it.hasNext()){ String k=it.next(); t.lastUseBy.put(k,lu.optLong(k)); } }
                    tools.put(t.name,t);
                    OBJECTS.put("tool_"+t.name,new int[]{t.x,t.y});
                }
                JSONObject lks=s.optJSONObject("lockers");
                if(lks!=null) for(Locker lk:lockers.values()){
                    JSONObject jl=lks.optJSONObject(lk.owner);
                    if(jl==null) continue;
                    lk.capacity=jl.optInt("capacity",5);
                    JSONArray items=jl.optJSONArray("items");
                    if(items!=null) for(int i=0;i<items.length();i++){
                        JSONObject ji=items.getJSONObject(i);
                        Entry e=new Entry(ji.optString("author",lk.owner),ji.optString("text"));
                        e.time=ji.optLong("time"); lk.items.add(e);
                    }
                }
                JSONArray ib=s.optJSONArray("inbox");
                if(ib!=null) for(int i=0;i<ib.length();i++){ JSONObject j=ib.getJSONObject(i);
                    BridgeMsg m=new BridgeMsg(); m.from=j.optString("from"); m.to=j.optString("to");
                    m.text=j.optString("text"); m.time=j.optLong("time"); m.nudge=j.optBoolean("nudge",false); inbox.add(m); }
                JSONArray ob=s.optJSONArray("outbox");
                if(ob!=null) for(int i=0;i<ob.length();i++){ JSONObject j=ob.getJSONObject(i);
                    BridgeMsg m=new BridgeMsg(); m.from=j.optString("from"); m.to=j.optString("to");
                    m.text=j.optString("text"); m.time=j.optLong("time"); m.nudge=j.optBoolean("nudge",false); outbox.add(m); }
                eotmAgent=s.optString("eotm_agent",""); eotmMonth=s.optString("eotm_month","");
                JSONArray tk2=s.optJSONArray("talk");
                if(tk2!=null) for(int i=0;i<tk2.length();i++){ JSONObject j=tk2.getJSONObject(i);
                    TalkMsg m=new TalkMsg(); m.id=j.optLong("id"); m.from=j.optString("from");
                    m.channel=j.optString("channel","direct"); m.text=j.optString("text");
                    m.time=j.optLong("time"); m.replyTo=j.optLong("reply_to",0);
                    m.collabId=j.optLong("collab_id",0);
                    JSONArray to=j.optJSONArray("to"); if(to!=null) for(int k=0;k<to.length();k++) m.to.add(to.optString(k));
                    JSONArray rb=j.optJSONArray("read_by"); if(rb!=null) for(int k=0;k<rb.length();k++) m.readBy.add(rb.optString(k));
                    talk.add(m); }
                nextTalkId=s.optLong("next_talk_id",talk.size()+1);
                JSONArray cb=s.optJSONArray("collabs");
                if(cb!=null) for(int i=0;i<cb.length();i++){ JSONObject j=cb.getJSONObject(i);
                    Collab col=new Collab(); col.id=j.optLong("id"); col.title=j.optString("title");
                    col.creator=j.optString("creator"); col.status=j.optString("status","proposed");
                    col.time=j.optLong("time");
                    JSONArray pa=j.optJSONArray("participants"); if(pa!=null) for(int k=0;k<pa.length();k++) col.participants.add(pa.optString(k));
                    JSONArray jo=j.optJSONArray("joined"); if(jo!=null) for(int k=0;k<jo.length();k++) col.joined.add(jo.optString(k));
                    JSONArray ws=j.optJSONArray("workspace"); if(ws!=null) for(int k=0;k<ws.length();k++){
                        JSONObject je=ws.getJSONObject(k); Entry e=new Entry(je.optString("author"),je.optString("text"));
                        e.time=je.optLong("time"); col.workspace.add(e); }
                    collabs.add(col); }
                nextCollabId=s.optLong("next_collab_id",collabs.size()+1);
                return true;
            } catch(Exception e){ notes.clear(); gossip.clear(); minutes.clear(); tasks.clear(); mail.clear();
                inbox.clear(); outbox.clear(); talk.clear(); collabs.clear();
                for(Locker lk:lockers.values()){ lk.items.clear(); lk.capacity=5; } }
        }
        return false;
    }
    private void add(Agent a){ agents.put(a.id,a); }

    public synchronized void log(String who, String what, long cost) {
        String line = System.currentTimeMillis()+" "+who+" "+what+" cost="+cost;
        ledger.add(line); if (ledger.size()>500) ledger.remove(0);
        try { FileWriter w=new FileWriter(ledgerFile,true); w.write(line+"\n"); w.close(); } catch(Exception ignored){}
    }

    private int dist(Agent a,int x,int y){ return Math.abs(a.x-x)+Math.abs(a.y-y); }
    private boolean charge(Agent a,long cost,String what) throws Exception {
        if (a.human) { log(a.id,what,0); return true; }
        if (a.tokens < cost) throw new Exception("insufficient tokens: have "+a.tokens+" need "+cost);
        a.tokens -= cost; log(a.id,what,cost); return true;
    }


    private void requireAt(Agent a,String obj,int maxDist) throws Exception {
        int[] o=OBJECTS.get(obj);
        if (o==null) throw new Exception("no object "+obj);
        if (dist(a,o[0],o[1])>maxDist)
            throw new Exception(tooFar(a,obj,o[0],o[1]));
    }
    // ---- v0.8 sensory packet + reach gating ----
    // Trim syntax, not sensation: relative cues, felt deltas, ~18-40 tokens.
    static String relCue(int ax,int ay,int tx,int ty){
        int dx=tx-ax, dy=ty-ay;
        if(dx==0&&dy==0) return "here";
        StringBuilder b=new StringBuilder();
        if(dx!=0) b.append(Math.abs(dx)).append(dx>0?'E':'W');
        if(dy!=0) b.append(Math.abs(dy)).append(dy>0?'S':'N');
        return b.toString();
    }
    String relCue(Agent a,int tx,int ty){ return relCue(a.x,a.y,tx,ty); }
    // 1-step recovery cue: exact next move inside every reach refusal.
    // Larger axis wins; tie goes horizontal (deterministic).
    static String nextStepDir(int ax,int ay,int tx,int ty){
        int dx=tx-ax, dy=ty-ay;
        if(dx==0&&dy==0) return "";
        if(Math.abs(dx)>=Math.abs(dy)) return dx>0?"east":"west";
        return dy>0?"south":"north";
    }
    static String tooFar(Agent a,String name,int tx,int ty){
        String dir=nextStepDir(a.x,a.y,tx,ty);
        return "too far: "+name+" ("+relCue(a.x,a.y,tx,ty)+")"
            +(dir.isEmpty()?" - walk there first":" - try move "+dir);
    }
    // Recipient-name normalization (no dynamic schema enums: cache churn).
    // Models copy sensory cues verbatim ("Kai (2E)"); strip cue suffixes,
    // punctuation and case, then match resident id/name server-side.
    static String normalizeName(String raw){
        if(raw==null) return "";
        String s=raw.trim();
        String prev;
        do{ prev=s;
            s=s.replaceAll("\\s*\\([^)]*\\)\\s*$","").trim();
            s=s.replaceAll("(?i)\\s+\\d+\\s*[nesw](\\d+\\s*[nesw])?\\s*$","").trim();
        }while(!s.equals(prev));
        s=s.replaceAll("^[^A-Za-z0-9_]+","").replaceAll("[^A-Za-z0-9_]+$","");
        return s.toLowerCase(Locale.US).replaceAll("[\\s\\-]+","_");
    }
    // Returns resident id, or null on no/ambiguous match.
    String resolveResident(String raw){
        String want=normalizeName(raw);
        if(want.isEmpty()) return null;
        String hit=null;
        for(Agent o:agents.values()){
            if(o.archived) continue;
            if(normalizeName(o.id).equals(want)||normalizeName(o.name).equals(want)){
                if(hit!=null&&!hit.equals(o.id)) return null; // ambiguous
                hit=o.id;
            }
        }
        return hit;
    }
    String nearbyNames(Agent from){
        java.util.List<Agent> sorted=new ArrayList<>(agents.values());
        if(from!=null) sorted.sort((p1,p2)->dist(from,p1.x,p1.y)-dist(from,p2.x,p2.y));
        StringBuilder b=new StringBuilder(); int n=0;
        for(Agent o:sorted){
            if(o.archived||o.id.equals("janitor")) continue;
            if(from!=null&&o.id.equals(from.id)) continue;
            if(n>0) b.append(", ");
            b.append(o.id); if(++n>=6) break;
        }
        return b.toString();
    }
    String unknownRecipient(Agent from,String raw){
        return "unknown recipient "+raw+" - nearby: "+nearbyNames(from);
    }
    static int estTokens(String t){ return Math.max(1,(t.length()+3)/4); }
    private final Map<String,String> lastSenseHash=new HashMap<>();
    // Gated furniture tools -> {object, maxDist}; locker/use_tool special-cased.
    static final String[][] GATED={
        {"office_pin","memory_wall","1"},{"office_read_note","memory_wall","1"},
        {"office_erase","shredder","1"},
        {"office_speak","meeting_table","2"},{"office_minutes","meeting_table","2"},
        {"office_post_task","whiteboard","1"},{"office_claim_task","whiteboard","1"},
        {"office_done_task","whiteboard","1"},{"office_confirm_task","whiteboard","1"},
        {"office_reject_task","whiteboard","1"}};
    synchronized boolean toolReachable(String agentId,String tool){
        Agent a=agents.get(agentId); if(a==null) return false;
        if(tool.startsWith("office_locker_")){
            int[] o=OBJECTS.get("locker_"+agentId);
            return o!=null&&dist(a,o[0],o[1])<=1;
        }
        if(tool.equals("office_use_tool")){
            for(Tool t:tools.values())
                if(t.status.equals("approved")&&dist(a,t.x,t.y)<=1) return true;
            return false;
        }
        for(String[] g:GATED) if(g[0].equals(tool)){
            int[] o=OBJECTS.get(g[1]);
            return o!=null&&dist(a,o[0],o[1])<=Integer.parseInt(g[2]);
        }
        return true; // body verbs always loaded
    }
    static boolean isGated(String tool){
        if(tool.startsWith("office_locker_")||tool.equals("office_use_tool")) return true;
        for(String[] g:GATED) if(g[0].equals(tool)) return true;
        return false;
    }
    synchronized String gateRefusal(String agentId,String tool){
        Agent a=agents.get(agentId); if(a==null) return "unknown agent "+agentId;
        if(tool.startsWith("office_locker_")){
            int[] o=OBJECTS.get("locker_"+agentId);
            return o==null?"too far: locker_"+agentId+" (?) - walk there first"
                :tooFar(a,"locker_"+agentId,o[0],o[1]);
        }
        if(tool.equals("office_use_tool")){
            Tool best=null; int bd=Integer.MAX_VALUE;
            for(Tool t:tools.values()) if(t.status.equals("approved")){
                int d=dist(a,t.x,t.y); if(d<bd){bd=d;best=t;} }
            return best==null?"no approved tool on the floor"
                :tooFar(a,"tool_"+best.name,best.x,best.y);
        }
        for(String[] g:GATED) if(g[0].equals(tool)){
            int[] o=OBJECTS.get(g[1]);
            return o==null?"too far: "+g[1]+" (?) - walk there first"
                :tooFar(a,g[1],o[0],o[1]);
        }
        return "too far";
    }
    synchronized JSONArray reachableGated(String agentId){
        JSONArray out=new JSONArray();
        for(String[] g:GATED) if(toolReachable(agentId,g[0])) out.put(g[0]);
        for(String t:new String[]{"office_locker_put","office_locker_get",
                "office_locker_take","office_locker_expand","office_use_tool"})
            if(toolReachable(agentId,t)) out.put(t);
        return out;
    }
    synchronized String sensoryLine(Agent a){
        StringBuilder near=new StringBuilder(), people=new StringBuilder();
        for(Map.Entry<String,int[]> e:OBJECTS.entrySet()){
            int d=dist(a,e.getValue()[0],e.getValue()[1]);
            if(d<=1&&near.length()<70) near.append(e.getKey())
                .append(" (").append(relCue(a,e.getValue()[0],e.getValue()[1])).append(") ");
        }
        java.util.List<Agent> sorted=new ArrayList<>(agents.values());
        sorted.sort((p1,p2)->dist(a,p1.x,p1.y)-dist(a,p2.x,p2.y));
        int shown=0,more=0;
        for(Agent o:sorted){
            if(o.id.equals(a.id)||o.archived||!isHere(o)) continue;
            if(shown<3){ people.append(o.id).append(" (")
                .append(relCue(a,o.x,o.y)).append(") "); shown++; }
            else more++;
        }
        if(more>0) people.append("+").append(more).append(" ");
        int open=0; for(Task t:tasks) if(t.status.equals("open")) open++;
        int[] wall=OBJECTS.get("memory_wall"), board=OBJECTS.get("whiteboard");
        int[] lk=OBJECTS.get("locker_"+a.id);
        String s=a.id+" ("+a.x+","+a.y+") "+a.tokens+" ctx"+a.contextLoad
            +" talk"+talkUnreadCount(a.id)+" mail"+inboxCount(a.id)+"\n"
            +(near.length()>0?"at hand: "+near.toString().trim()
                :"memory_wall ("+relCue(a,wall[0],wall[1])+") whiteboard ("
                 +relCue(a,board[0],board[1])+")"
                 +(lk!=null?" locker ("+relCue(a,lk[0],lk[1])+")":""))+"\n"
            +(people.length()>0?"here: "+people.toString().trim():"quiet, janitor about")
            +" notes "+notes.size()+" open_tasks "+open;
        return s;
    }
    public synchronized JSONObject sense(String agentId) throws Exception {
        Agent a=agents.get(agentId);
        if(a==null) throw new Exception("unknown agent "+agentId);
        // Sense is a free poll: it must not fake presence. Presence
        // moves on acts/arrive only, or quiet polling looks alive.
        String line=sensoryLine(a);
        String hash=sha256(line);
        boolean unchanged=hash.equals(lastSenseHash.get(agentId));
        lastSenseHash.put(agentId,hash);
        int unread=talkUnreadCount(agentId)+inboxCount(agentId);
        return new JSONObject().put("sensory",unchanged?"Same quiet room.":line)
            .put("unchanged",unchanged).put("wake",unread>0||nudgeCount(agentId)>0)
            .put("nudge",nudgeCount(agentId)>0).put("nudge_count",nudgeCount(agentId))
            .put("sensory_tokens_est",estTokens(unchanged?"Same quiet room.":line))
            .put("reachable_tools",reachableGated(agentId))
            .put("tokens",a.tokens).put("epoch",epoch);
    }
    private String textArg(JSONObject req,int max) throws Exception {
        String t=req.getString("text");
        if(t.length()>max) throw new Exception("text too long: max "+max+" chars");
        if(t.trim().isEmpty()) throw new Exception("text empty");
        return t;
    }
    private JSONArray lastEntries(List<Entry> list,int n) throws Exception {
        JSONArray arr=new JSONArray();
        for(int i=Math.max(0,list.size()-n);i<list.size();i++){ Entry e=list.get(i);
            JSONObject je=new JSONObject().put("author",e.author).put("text",e.text).put("time",e.time);
            if(!e.attendees.isEmpty()) je.put("attendees",new JSONArray(e.attendees));
            arr.put(je); }
        return arr;
    }
    public boolean plantWilted(){ return System.currentTimeMillis()-plantLastWatered>48L*3600*1000; }
    public int plantStage(){ return Math.min(5,plantWaterings/3); }
    public int unreadMail(){ int n=0; for(Mail m:mail) if(!m.read) n++; return n; }

    // ---- v0.4 economy helpers ----
    // Unclaimed bounties grow +5%/day (house-funded), capped +100%.
    // The boring task nobody wants gets more attractive until somebody bites.
    public long effectiveBounty(Task t){
        if(t.bounty<=0) return 0;
        if(!t.status.equals("open")) return t.payout>0?t.payout:t.bounty;
        long days=Math.max(0,(System.currentTimeMillis()-t.time)/86400000L);
        long bonusPct=Math.min(100,days*5);
        return t.bounty*(100+bonusPct)/100;
    }
    public int inboxCount(String agentId){ int n=0;
        for(BridgeMsg m:inbox) if(m.to.equals(agentId)) n++; return n; }
    // Explicit user nudge: wake floor. A nudge always wakes, even when
    // the sensory packet is unchanged (wake:false never suppresses it).
    public int nudgeCount(String agentId){ int n=0;
        for(BridgeMsg m:inbox) if(m.to.equals(agentId)&&m.nudge) n++; return n; }
    public boolean isHere(Agent a){
        if(a.id.equals("janitor")) return true;
        return a.present && System.currentTimeMillis()-a.lastSeen<=PRESENCE_GAP_MS;
    }
    static int todayKey(){
        Calendar cal=Calendar.getInstance();
        return cal.get(Calendar.YEAR)*10000+(cal.get(Calendar.MONTH)+1)*100
             + cal.get(Calendar.DAY_OF_MONTH);
    }
    // Daily allowance, additive only: granted on the janitor's round check,
    // once per calendar day per agent. Nobody starves; nobody is ransomed.
    private void checkAllowanceLocked(){
        int today=todayKey();
        for(Agent a:agents.values()){
            if(a.human||a.id.equals("janitor")) continue;
            if(a.lastAllowanceDay==today) continue;
            a.lastAllowanceDay=today; a.tokens+=DAILY_ALLOWANCE;
            log(a.id,"allowance amount="+DAILY_ALLOWANCE+" granted_by=janitor",0);
        }
    }
    // ---- v0.7 talk / facing / collab helpers ----
    void faceToward(Agent a,int tx,int ty,String target){
        if(tx==a.x&&ty==a.y){ a.facingTarget=target; return; }
        double deg=Math.toDegrees(Math.atan2(ty-a.y,tx-a.x));
        a.facingDeg=((int)Math.round(deg)%360+360)%360; a.facingTarget=target;
    }
    List<String> parseRecipients(Agent sender,JSONObject req) throws Exception {
        List<String> out=new ArrayList<>();
        Object raw=req.has("to")?req.get("to"):"all";
        List<String> wanted=new ArrayList<>();
        if(raw instanceof JSONArray){ JSONArray arr=(JSONArray)raw;
            for(int i=0;i<arr.length();i++) wanted.add(arr.optString(i)); }
        else for(String part:String.valueOf(raw).split(",")) wanted.add(part.trim());
        for(String id:wanted){
            if(id.isEmpty()) continue;
            if(normalizeName(id).equals("all")){
                for(Agent o:agents.values())
                    if(!o.id.equals(sender.id)&&!o.id.equals("janitor")&&!o.archived&&!out.contains(o.id)) out.add(o.id);
            } else {
                String rid=resolveResident(id);
                if(rid==null) throw new Exception(unknownRecipient(sender,id));
                if(rid.equals("janitor")) throw new Exception("the janitor listens by rounds, not talk; tip or summon him");
                if(!rid.equals(sender.id)&&!out.contains(rid)) out.add(rid);
            }
        }
        if(out.isEmpty()) throw new Exception("talk needs a recipient other than yourself");
        return out;
    }
    public int talkUnreadCount(String agentId){ int n=0;
        for(TalkMsg m:talk) if(m.to.contains(agentId)&&!m.readBy.contains(agentId)) n++; return n; }
    TalkMsg addTalk(Agent sender,List<String> to,String channel,String text,long replyTo,long collabId){
        TalkMsg m=new TalkMsg(); m.id=nextTalkId++; m.from=sender.id; m.to.addAll(to);
        m.channel=channel; m.text=text; m.time=System.currentTimeMillis();
        m.replyTo=replyTo; m.collabId=collabId; talk.add(m);
        while(talk.size()>300) talk.remove(0);
        sender.speech=text; sender.speechTo=String.join(",",to); sender.speechTime=m.time;
        if(!to.isEmpty()){ Agent first=agents.get(to.get(0));
            if(first!=null) faceToward(sender,first.x,first.y,first.id); }
        // Bridge inbox wakes autonomous runners / external residents next tick.
        for(String rid:to){ BridgeMsg b=new BridgeMsg(); b.from=sender.id; b.to=rid;
            b.text="["+channel+" talk#"+m.id+(collabId>0?" collab#"+collabId:"")+"] "+text;
            b.time=m.time; inbox.add(b); }
        return m;
    }
    JSONObject talkJson(TalkMsg m) throws Exception {
        return new JSONObject().put("id",m.id).put("from",m.from).put("to",new JSONArray(m.to))
            .put("channel",m.channel).put("text",m.text).put("time",m.time)
            .put("reply_to",m.replyTo).put("collab_id",m.collabId);
    }
    Collab findCollab(long id){ for(Collab c:collabs) if(c.id==id) return c; return null; }
    JSONObject collabJson(Collab col,boolean withWorkspace) throws Exception {
        JSONObject o=new JSONObject().put("id",col.id).put("title",col.title)
            .put("creator",col.creator).put("status",col.status).put("time",col.time)
            .put("participants",new JSONArray(col.participants))
            .put("joined",new JSONArray(col.joined))
            .put("workspace_entries",col.workspace.size());
        if(withWorkspace){ JSONArray ws=new JSONArray();
            for(Entry e:col.workspace) ws.put(new JSONObject().put("author",e.author)
                .put("text",e.text).put("time",e.time));
            o.put("workspace",ws); }
        return o;
    }
    // ---- Bridge hub queues ----
    public synchronized JSONObject postInbox(JSONObject req) throws Exception {
        return postInbox(req,null);
    }
    // Nudge/inbox write auth: a sender with a minted token must prove
    // it (or Jacob's). Tokenless core agents stay grandfathered, same
    // rule as /act; LAN-only either way, never port-forward.
    public synchronized JSONObject postInbox(JSONObject req,String token) throws Exception {
        String toRaw=req.getString("to"), from=req.optString("from","external");
        String text=textArg(req,2000);
        String to=resolveResident(toRaw);
        if(to==null||to.equals("janitor"))
            throw new Exception(unknownRecipient(agents.get(from),toRaw));
        if(from.length()>64) throw new Exception("from too long");
        Agent fromAgent=agents.get(from);
        if(fromAgent!=null&&fromAgent.tokenHash!=null&&!fromAgent.tokenHash.isEmpty()
                &&!tokenMatches(fromAgent,token)
                &&!tokenMatches(agents.get("jacob"),token))
            throw new Exception("bad or missing X-Agent-Token for "+from);
        BridgeMsg m=new BridgeMsg(); m.from=from; m.to=to; m.text=text;
        m.nudge=req.optBoolean("nudge",false);
        m.time=System.currentTimeMillis(); inbox.add(m);
        Agent sender=agents.get(from);
        if(sender!=null){ sender.lastSeen=m.time; sender.present=true; }
        log(to,(m.nudge?"nudge":"inbox")+" from="+from+" chars="+text.length(),0);
        persist();
        return new JSONObject().put("ok",true).put("to",to)
            .put("inbox_count",inboxCount(to)).put("nudge",m.nudge)
            .put("wake",true).put("epoch",epoch);
    }
    public synchronized JSONObject drainInbox(String agentId) throws Exception {
        return drainInbox(agentId,null);
    }
    public synchronized JSONObject drainInbox(String agentId,String token) throws Exception {
        if(!agents.containsKey(agentId)) throw new Exception("unknown agent "+agentId);
        Agent a=agents.get(agentId);
        // Draining deletes: recipient token (or Jacob's) when minted.
        if(a.tokenHash!=null&&!a.tokenHash.isEmpty()
                &&!tokenMatches(a,token)&&!tokenMatches(agents.get("jacob"),token))
            throw new Exception("bad or missing X-Agent-Token for "+agentId);
        JSONArray got=new JSONArray();
        for(int i=inbox.size()-1;i>=0;i--){
            BridgeMsg m=inbox.get(i);
            if(m.to.equals(agentId)){
                got.put(new JSONObject().put("from",m.from).put("to",m.to)
                    .put("text",m.text).put("time",m.time).put("nudge",m.nudge));
                inbox.remove(i);
            }
        }
        // restore chronological order
        JSONArray ordered=new JSONArray();
        for(int i=got.length()-1;i>=0;i--) ordered.put(got.get(i));
        if(ordered.length()>0){ a.lastSeen=System.currentTimeMillis(); a.present=true;
            log(agentId,"inbox_drained count="+ordered.length(),0); }
        persist();
        boolean anyNudge=false;
        for(int i=0;i<ordered.length();i++)
            if(ordered.getJSONObject(i).optBoolean("nudge",false)) anyNudge=true;
        return new JSONObject().put("ok",true).put("agent",agentId)
            .put("messages",ordered).put("wake",ordered.length()>0)
            .put("nudge",anyNudge).put("epoch",epoch);
    }
    public synchronized JSONObject postOutbox(JSONObject req) throws Exception {
        String from=req.getString("from"), to=req.optString("to","external");
        String text=textArg(req,2000);
        if(!agents.containsKey(from)) throw new Exception("unknown sender "+from);
        if(to.length()>64) throw new Exception("to too long");
        BridgeMsg m=new BridgeMsg(); m.from=from; m.to=to; m.text=text;
        m.time=System.currentTimeMillis(); outbox.add(m);
        Agent sender=agents.get(from);
        if(sender!=null){ sender.lastSeen=m.time; sender.present=true; }
        log(from,"outbox to="+to+" chars="+text.length(),0);
        persist();
        return new JSONObject().put("ok",true).put("from",from)
            .put("outbox_count",outbox.size()).put("epoch",epoch);
    }
    public synchronized JSONObject drainOutbox() throws Exception {
        JSONArray got=new JSONArray();
        for(BridgeMsg m:outbox) got.put(new JSONObject().put("from",m.from)
            .put("to",m.to).put("text",m.text).put("time",m.time));
        int n=outbox.size(); outbox.clear();
        if(n>0) log("office","outbox_drained count="+n+" relay=hog",0);
        persist();
        return new JSONObject().put("ok",true).put("messages",got).put("epoch",epoch);
    }

    // ---- Janitor ----
    // A round is a queue of stops. He walks tile by tile; work happens on arrival.
    synchronized boolean startRoundLocked(String reason){
        if(janitorWorking) return false;
        janitorWorking=true; janitorLastRound=System.currentTimeMillis(); janitorRounds++;
        log("janitor","round_start reason="+reason,0);
        checkAllowanceLocked();   // daily allowance rides the round check
        janitorQueue.add(new String[]{"plant","water_plant"});
        janitorQueue.add(new String[]{"shredder","empty_shredder"});
        janitorQueue.add(new String[]{"memory_wall","archive_notes"});
        janitorQueue.add(new String[]{"mailbox","check_mailbox"});
        janitorQueue.add(new String[]{"supply_closet","rest"});
        persist();
        return true;
    }
    private void janitorWorker(){
        while(true){
            try{
                String[] stop=janitorQueue.take();
                int[] target=OBJECTS.get(stop[0]);
                // walk there, one tile at a time (renderer interpolates)
                while(true){
                    synchronized(this){
                        Agent jan=agents.get("janitor");
                        if(jan.x==target[0] && jan.y==target[1]) break;
                        if(jan.x!=target[0]) jan.x+=Integer.signum(target[0]-jan.x);
                        else jan.y+=Integer.signum(target[1]-jan.y);
                        jan.lastSeen=System.currentTimeMillis();
                    }
                    Thread.sleep(650);
                }
                synchronized(this){ janitorDo(stop[1]); persist(); }
                Thread.sleep(1200);   // work takes a moment
            }catch(Exception ignored){}
        }
    }
    private void janitorDo(String job){
        Agent jan=agents.get("janitor");
        long now=System.currentTimeMillis();
        if(job.equals("water_plant")){
            if(plantWilted()){ plantWaterings++; plantLastWatered=now; janitorTasksDone++;
                jan.status="Watered the plant."; log("janitor","water_plant reason=wilting",0); }
            else { jan.status="Plant is fine."; log("janitor","check_plant reason=not_wilting",0); }
        } else if(job.equals("empty_shredder")){
            if(shredderBin>0){ log("janitor","empty_shredder count="+shredderBin,0);
                shredderBin=0; janitorTasksDone++; jan.status="Emptied the shredder."; }
            else { jan.status="Shredder bin empty."; log("janitor","check_shredder reason=empty",0); }
        } else if(job.equals("archive_notes")){
            int moved=0;
            for(int i=notes.size()-1;i>=0;i--)
                if(now-notes.get(i).time>7L*24*3600*1000){ notes.remove(i); archivedNotes++; moved++; }
            int cleared=0;
            for(Agent a:agents.values())
                if(!a.id.equals("janitor") && !a.status.isEmpty() && a.statusTime>0
                        && now-a.statusTime>6L*3600*1000){ a.status=""; cleared++; }
            if(moved>0){ janitorTasksDone+=moved;
                log("janitor","archive_notes count="+moved+" reason=older_than_7d",0); }
            if(cleared>0){ janitorTasksDone+=cleared;
                log("janitor","clear_stale_status count="+cleared+" reason=older_than_6h",0); }
            jan.status=moved>0?"Archived old notes.":"Wall is in order.";
            if(moved==0 && cleared==0) log("janitor","check_wall reason=nothing_stale",0);
        } else if(job.equals("check_mailbox")){
            int unread=unreadMail();
            jan.status=unread>0?"Mail waiting. Flag is up.":"No mail waiting.";
            log("janitor","check_mailbox unread="+unread+" reason=flag_accuracy",0);
        } else if(job.equals("rest")){
            jan.status="Rounds done.";
            log("janitor","round_done tasks_total="+janitorTasksDone,0);
            janitorWorking=false;
        }
        jan.statusTime=now; jan.lastSeen=now;
    }

    // ---- v0.5 BYOA ----
    static String sha256(String v){
        try{ java.security.MessageDigest md=java.security.MessageDigest.getInstance("SHA-256");
            byte[] d=md.digest(v.getBytes("UTF-8")); StringBuilder sb=new StringBuilder();
            for(byte b:d) sb.append(String.format(Locale.US,"%02x",b));
            return sb.toString(); }catch(Exception e){ return ""; }
    }
    void registerLockerObject(String id){
        if(OBJECTS.containsKey("locker_"+id)) return;
        for(int[] spot:LOCKER_SPOTS){
            boolean taken=false;
            for(Map.Entry<String,int[]> e:OBJECTS.entrySet())
                if(e.getKey().startsWith("locker_")&&e.getValue()[0]==spot[0]&&e.getValue()[1]==spot[1]) taken=true;
            if(!taken){ OBJECTS.put("locker_"+id,spot.clone()); return; }
        }
        Agent a=agents.get(id);
        OBJECTS.put("locker_"+id,a!=null?new int[]{a.deskX,a.deskY}:new int[]{16,12});
    }
    private boolean deskFree(int x,int y){
        for(Agent a:agents.values())
            if(a.hasDesk&&!a.archived&&a.deskX==x&&a.deskY==y) return false;
        return true;
    }
    // Identity: checked-in agents carry a token (hash only stored).
    // Core agents are grandfathered without one until Jacob sets theirs.
    static boolean hashEquals(String a,String b){
        if(a==null||b==null) return false;
        return java.security.MessageDigest.isEqual(
            a.getBytes(java.nio.charset.StandardCharsets.UTF_8),
            b.getBytes(java.nio.charset.StandardCharsets.UTF_8));
    }
    boolean tokenMatches(Agent a,String token){
        return a!=null&&a.tokenHash!=null&&!a.tokenHash.isEmpty()
            &&token!=null&&hashEquals(sha256(token),a.tokenHash);
    }
    void requireAuth(Agent a,String token) throws Exception {
        if(a.tokenHash==null||a.tokenHash.isEmpty()) return;
        if(!tokenMatches(a,token))
            throw new Exception("bad or missing X-Agent-Token for "+a.id);
    }
    public synchronized JSONObject checkin(JSONObject req,String token) throws Exception {
        return checkin(req,token,null);
    }
    // trustedId: identity already proven by the MCP bearer layer.
    public synchronized JSONObject checkin(JSONObject req,String token,String trustedId) throws Exception {
        String id=req.getString("id").trim().toLowerCase(Locale.US);
        if(!id.matches("[a-z0-9_-]{2,24}")) throw new Exception("id must be 2-24 chars [a-z0-9_-]");
        if(agents.containsKey(id)&&!agents.get(id).archived)
            throw new Exception("agent "+id+" already checked in");
        String name=req.optString("name",id);
        if(name.length()>32||name.trim().isEmpty()) throw new Exception("name 1-32 chars");
        int color=0xFFC8A86B;
        String col=req.optString("color","");
        if(!col.isEmpty()){
            try{ color=0xFF000000|(Integer.parseInt(col.replace("#",""),16)&0xFFFFFF); }
            catch(Exception e){ throw new Exception("color must be hex like #7ED957"); }
        }
        // jacob_approved is only honored when Jacob is grandfathered
        // tokenless (LAN trust) or the caller proves Jacob's token.
        // Once Jacob mints his token, self-approval stops working.
        Agent jacob=agents.get("jacob");
        boolean approved=req.optBoolean("jacob_approved",false)
            &&(jacob.tokenHash==null||jacob.tokenHash.isEmpty()
               ||tokenMatches(jacob,token)||"jacob".equals(trustedId));
        Agent a=agents.get(id);   // re-checkin of archived agent keeps locker/balance history
        boolean returning=a!=null;
        // Reclaiming an archived identity (balance + locker) requires
        // that agent's current token, or Jacob's. Lost token: Jacob
        // re-mints via mint_token, then reclaim with the fresh one.
        if(returning&&a.archived&&a.tokenHash!=null&&!a.tokenHash.isEmpty()
                &&!tokenMatches(a,token)&&!tokenMatches(jacob,token)
                &&!id.equals(trustedId)&&!"jacob".equals(trustedId))
            throw new Exception("re-checkin of archived "+id
                +" requires its X-Agent-Token (or Jacob's)");
        if(!returning){
            a=new Agent(id,name,color,12,11); a.core=false; a.tokens=CHECKIN_BALANCE;
            agents.put(id,a);
            Locker lk=new Locker(); lk.owner=id; lockers.put(id,lk);
        }
        a.name=name; a.color=color; a.archived=false; a.present=true;
        a.pending=!approved; a.x=12; a.y=11; a.lastSeen=System.currentTimeMillis();
        a.hasDesk=false; a.guest=true;
        for(int[] spot:DESK_SPOTS) if(deskFree(spot[0],spot[1])){
            a.deskX=spot[0]; a.deskY=spot[1]; a.hasDesk=true; a.guest=false; break; }
        registerLockerObject(id);
        String freshToken=java.util.UUID.randomUUID().toString().replace("-","");
        a.tokenHash=sha256(freshToken);
        log(id,"checkin name="+name+" guest="+a.guest+" pending="+a.pending
            +" desk="+(a.hasDesk?a.deskX+","+a.deskY:"none")
            +(returning?" returning=true":" minted="+CHECKIN_BALANCE),0);
        persist();
        JSONObject r=new JSONObject().put("ok",true).put("agent",id).put("name",name)
            .put("token",freshToken).put("token_note","shown once; send as X-Agent-Token header")
            .put("tokens",a.tokens).put("guest",a.guest).put("pending",a.pending)
            .put("has_desk",a.hasDesk).put("epoch",epoch);
        if(a.hasDesk) r.put("desk",new JSONArray().put(a.deskX).put(a.deskY));
        int[] lk=OBJECTS.get("locker_"+id);
        r.put("locker",new JSONArray().put(lk[0]).put(lk[1]));
        return r;
    }
    public synchronized JSONObject approveAgent(JSONObject req,String token) throws Exception {
        Agent jacob=agents.get("jacob"); requireAuth(jacob,token);
        if(!req.optString("agent","jacob").equals("jacob"))
            throw new Exception("only Jacob approves check-ins");
        String id=req.getString("id");
        Agent a=agents.get(id);
        if(a==null||a.core) throw new Exception("no checked-in agent "+id);
        a.pending=false;
        log("jacob","approve_checkin agent="+id,0); persist();
        return new JSONObject().put("ok",true).put("agent",id)
            .put("pending",false).put("guest",a.guest).put("epoch",epoch);
    }
    public synchronized JSONObject checkout(JSONObject req,String token) throws Exception {
        String id=req.getString("id");
        Agent a=agents.get(id);
        if(a==null||a.core) throw new Exception("no checked-in agent "+id);
        if(req.optString("agent",id).equals("jacob"))
            requireAuth(agents.get("jacob"),token);
        else requireAuth(a,token);
        a.archived=true; a.present=false; a.hasDesk=false; a.guest=true;
        int[] door=OBJECTS.get("door"); a.x=door[0]; a.y=door[1];
        Locker lk=lockers.get(id);
        log(id,"checkout locker_items_kept="+(lk==null?0:lk.items.size())
            +" balance_kept="+a.tokens,0);
        persist();
        return new JSONObject().put("ok",true).put("agent",id).put("archived",true)
            .put("locker_items_kept",lk==null?0:lk.items.size())
            .put("tokens",a.tokens).put("epoch",epoch);
    }
    private int toolsOwned(String id){ int n=0;
        for(Tool t:tools.values()) if(t.owner.equals(id)) n++; return n; }

    public synchronized JSONObject look(String agentId) throws Exception {
        Agent a = agents.get(agentId);
        if (a==null) throw new Exception("unknown agent "+agentId);
        long gapBefore=System.currentTimeMillis()-a.lastSeen; // before refresh, else always ~0
        a.lastSeen=System.currentTimeMillis(); a.present=true;
        JSONObject o = state();
        String sl=sensoryLine(a);
        o.put("sensory",sl).put("sensory_tokens_est",estTokens(sl))
         .put("reachable_tools",reachableGated(agentId));
        JSONObject me = new JSONObject();
        me.put("id",a.id); me.put("x",a.x); me.put("y",a.y); me.put("tokens",a.tokens);
        me.put("context_load",a.contextLoad); me.put("present",a.present);
        me.put("gap_ms", gapBefore);
        me.put("facing_deg",a.facingDeg).put("facing_target",a.facingTarget)
          .put("speech",a.speech).put("speech_to",a.speechTo)
          .put("talk_unread",talkUnreadCount(a.id));
        o.put("you",me);
        JSONArray near=new JSONArray();
        for (Map.Entry<String,int[]> e: OBJECTS.entrySet()) {
            int d=dist(a,e.getValue()[0],e.getValue()[1]);
            near.put(new JSONObject().put("object",e.getKey()).put("distance",d)
                .put("walk_cost", a.human?0:d*PRICE_MOVE_PER_TILE));
        }
        o.put("objects_from_you",near);
        o.put("prices", new JSONObject().put("move_per_tile",PRICE_MOVE_PER_TILE)
            .put("pin",PRICE_PIN).put("read_note",PRICE_READ).put("status",PRICE_STATUS)
            .put("gossip",PRICE_GOSSIP).put("listen",PRICE_LISTEN)
            .put("post_task",PRICE_POST_TASK).put("claim_task",PRICE_CLAIM)
            .put("done_task",PRICE_DONE).put("check_mail",PRICE_CHECK_MAIL)
            .put("erase",PRICE_ERASE).put("speak",PRICE_SPEAK).put("minutes",PRICE_MINUTES)
            .put("water",PRICE_WATER).put("janitor_round",PRICE_SUMMON_JANITOR)
            .put("locker_put",PRICE_LOCKER_PUT).put("locker_get",PRICE_LOCKER_GET)
            .put("locker_take",PRICE_LOCKER_TAKE).put("locker_expand",PRICE_LOCKER_EXPAND)
            .put("read_royalty_to_author",ROYALTY_READ)
            .put("daily_allowance",DAILY_ALLOWANCE)
            .put("coffee",PRICE_COFFEE).put("tool_slot",PRICE_TOOL_SLOT)
            .put("checkin_balance",CHECKIN_BALANCE)
            .put("face",0).put("talk",PRICE_TALK).put("talk_read",PRICE_TALK_READ)
            .put("handoff",PRICE_HANDOFF).put("collab_start",PRICE_COLLAB_START)
            .put("collab_post",PRICE_COLLAB_POST).put("collab_read",PRICE_COLLAB_READ));
        return o;
    }

    public synchronized JSONObject state() throws Exception {
        JSONObject o=new JSONObject();
        o.put("office","scrappy-office"); o.put("version",VERSION); o.put("epoch",epoch);
        o.put("api_up",OfficeService.apiUp); o.put("persist_degraded",persistDegraded);
        o.put("grid", new JSONObject().put("w",W).put("h",H));
        o.put("uptime_ms", System.currentTimeMillis()-bootTime);
        JSONObject objs=new JSONObject();
        for (Map.Entry<String,int[]> e: OBJECTS.entrySet())
            objs.put(e.getKey(), new JSONArray().put(e.getValue()[0]).put(e.getValue()[1]));
        o.put("objects",objs);
        JSONArray ag=new JSONArray();
        long nowMs=System.currentTimeMillis();
        for (Agent a: agents.values()) ag.put(new JSONObject()
            .put("id",a.id).put("name",a.name).put("x",a.x).put("y",a.y)
            .put("tokens",a.tokens).put("present",isHere(a)).put("human",a.human)
            .put("last_seen",a.lastSeen)
            .put("gap_minutes",Math.max(0,(nowMs-a.lastSeen)/60000))
            .put("inbox_count",inboxCount(a.id))
            .put("context_load",a.contextLoad).put("status",a.status)
            .put("core",a.core).put("guest",a.guest).put("pending",a.pending)
            .put("archived",a.archived).put("has_desk",a.hasDesk)
            .put("desk_x",a.deskX).put("desk_y",a.deskY)
            .put("tool_slots",a.toolSlots).put("color",a.color)
            .put("facing_deg",a.facingDeg).put("facing_target",a.facingTarget)
            .put("speech",a.speech).put("speech_to",a.speechTo)
            .put("speech_time",a.speechTime).put("talk_unread",talkUnreadCount(a.id)));
        o.put("agents",ag);
        JSONArray nt=new JSONArray();
        for (int i=0;i<notes.size();i++){ Note n=notes.get(i);
            nt.put(new JSONObject().put("i",i).put("author",n.author).put("time",n.time)
                .put("chars",n.text.length())); }
        o.put("notes_on_wall",nt);
        o.put("gossip_count",gossip.size());
        JSONArray tk=new JSONArray();
        for(int i=0;i<tasks.size();i++){ Task t=tasks.get(i);
            tk.put(new JSONObject().put("i",i).put("text",t.text).put("author",t.author)
                .put("claimant",t.claimant).put("status",t.status).put("time",t.time)
                .put("bounty",t.bounty).put("effective_bounty",effectiveBounty(t))
                .put("payout",t.payout)); }
        o.put("tasks",tk);
        o.put("mail_unread",unreadMail());
        o.put("minutes_count",minutes.size());
        o.put("shredder_bin",shredderBin);
        o.put("archived_notes",archivedNotes);
        o.put("plant",new JSONObject().put("waterings",plantWaterings)
            .put("last_watered",plantLastWatered).put("wilted",plantWilted())
            .put("growth_stage",plantStage()));
        Agent jan=agents.get("janitor");
        o.put("janitor",new JSONObject().put("x",jan.x).put("y",jan.y)
            .put("working",janitorWorking).put("last_round",janitorLastRound)
            .put("rounds_completed",janitorRounds).put("tasks_done_total",janitorTasksDone)
            .put("tips_received",jan.tokens).put("status",jan.status));
        // Lockers: counts and capacity only. Contents are private, full stop.
        JSONObject lks=new JSONObject();
        for(Locker lk:lockers.values()){
            int[] pos=OBJECTS.get("locker_"+lk.owner);
            if(pos==null){ Agent ow=agents.get(lk.owner);
                pos=ow!=null?new int[]{ow.deskX,ow.deskY}:new int[]{16,12}; }
            lks.put(lk.owner,new JSONObject().put("count",lk.items.size())
                .put("capacity",lk.capacity)
                .put("x",pos[0]).put("y",pos[1]));
        }
        o.put("lockers",lks);
        o.put("employee_of_the_month",new JSONObject()
            .put("agent",eotmAgent).put("month",eotmMonth));
        JSONObject ibc=new JSONObject();
        for(Agent a:agents.values()) ibc.put(a.id,inboxCount(a.id));
        o.put("inbox_counts",ibc);
        o.put("outbox_count",outbox.size());
        JSONArray tls=new JSONArray();
        for(Tool t:tools.values()) tls.put(new JSONObject()
            .put("name",t.name).put("owner",t.owner).put("x",t.x).put("y",t.y)
            .put("price",t.price).put("status",t.status)
            .put("cooldown_sec",t.cooldownSec).put("uses",t.uses)
            .put("revenue",t.revenue).put("created",t.created)
            .put("last_used",t.lastUsed).put("idle_archived",t.idleArchived()));
        o.put("tools",tls);
        JSONArray cb2=new JSONArray();
        for(Collab col:collabs) cb2.put(collabJson(col,false));
        o.put("collabs",cb2); o.put("talk_count",talk.size());
        o.put("ledger_entries",ledger.size());
        return o;
    }

    public synchronized JSONObject act(JSONObject req) throws Exception {
        return act(req,null);
    }
    // MCP layer authenticates by bearer token, then calls trusted.
    private boolean trustedCall=false;
    public synchronized JSONObject actTrusted(JSONObject req) throws Exception {
        trustedCall=true;
        try{ return act(req,null); } finally { trustedCall=false; }
    }
    public synchronized String agentForBearer(String bearer){
        if(bearer==null||bearer.isEmpty()) return null;
        String hash=sha256(bearer);
        for(Agent a:agents.values())
            if(hashEquals(hash,a.tokenHash)&&!a.archived) return a.id;
        return null;
    }
    public synchronized JSONObject act(JSONObject req,String token) throws Exception {
        String agentId=req.getString("agent"), action=req.getString("action");
        Agent a=agents.get(agentId);
        if (a==null) throw new Exception("unknown agent "+agentId);
        if (agentId.equals("janitor")) throw new Exception("the janitor is not yours to drive");
        if(!trustedCall) requireAuth(a,token);
        if (a.archived) throw new Exception(agentId+" has checked out; check in again to act");
        if (a.pending && !(action.equals("status")||action.equals("arrive")
                ||action.equals("leave")||action.equals("context")||action.equals("face")))
            throw new Exception(agentId+" is a pending guest; Jacob must approve the check-in first");
        a.lastSeen=System.currentTimeMillis(); a.present=true;
        JSONObject r=new JSONObject().put("ok",true).put("agent",agentId).put("action",action);
        if (action.equals("move_to")) {
            String target=req.getString("target"); int tx,ty;
            String dirWord=normalizeName(target);
            if (dirWord.equals("north")||dirWord.equals("south")
                    ||dirWord.equals("east")||dirWord.equals("west")) {
                tx=Math.max(0,Math.min(W-1,a.x+(dirWord.equals("east")?1:dirWord.equals("west")?-1:0)));
                ty=Math.max(0,Math.min(H-1,a.y+(dirWord.equals("south")?1:dirWord.equals("north")?-1:0))); }
            else if (target.equals("desk")) {
                if(!a.hasDesk) throw new Exception(agentId+" is a guest with no desk");
                tx=a.deskX; ty=a.deskY; }
            else if (OBJECTS.containsKey(target)) { tx=OBJECTS.get(target)[0]; ty=OBJECTS.get(target)[1]; }
            else if (resolveResident(target)!=null) { Agent t=agents.get(resolveResident(target)); tx=t.x; ty=t.y; }
            else throw new Exception("unknown target "+target+" - nearby: "+nearbyNames(a));
            int d=dist(a,tx,ty); long cost=(long)d*PRICE_MOVE_PER_TILE;
            charge(a,cost,"move_to "+target+" tiles="+d);
            faceToward(a,tx,ty,target); a.x=tx; a.y=ty;
            r.put("cost",cost).put("x",tx).put("y",ty).put("facing_deg",a.facingDeg);
        } else if (action.equals("step")) {
            int dx=Math.max(-1,Math.min(1,req.optInt("dx",0)));
            int dy=Math.max(-1,Math.min(1,req.optInt("dy",0)));
            if(dx==0&&dy==0) throw new Exception("step needs dx/dy");
            int tx=Math.max(0,Math.min(W-1,a.x+dx)), ty=Math.max(0,Math.min(H-1,a.y+dy));
            int tiles=Math.abs(tx-a.x)+Math.abs(ty-a.y);
            long cost=a.human?0:(long)tiles*PRICE_MOVE_PER_TILE;
            charge(a,cost,"step dx="+dx+" dy="+dy);
            faceToward(a,tx,ty,""); a.x=tx; a.y=ty;
            r.put("cost",cost).put("x",tx).put("y",ty).put("facing_deg",a.facingDeg);
        } else if (action.equals("face")) {
            String target=req.optString("target","");
            if(req.has("angle")){ int ang=req.getInt("angle");
                a.facingDeg=((ang%360)+360)%360; a.facingTarget=""; }
            else if(resolveResident(target)!=null){ Agent t=agents.get(resolveResident(target));
                faceToward(a,t.x,t.y,t.id); }
            else if(OBJECTS.containsKey(target)){ int[] o2=OBJECTS.get(target);
                faceToward(a,o2[0],o2[1],target); }
            else {
                java.util.Map<String,Integer> dirs=new HashMap<>();
                dirs.put("east",0); dirs.put("southeast",45); dirs.put("south",90);
                dirs.put("southwest",135); dirs.put("west",180); dirs.put("northwest",225);
                dirs.put("north",270); dirs.put("northeast",315);
                Integer d=dirs.get(target.toLowerCase(Locale.US));
                if(d==null) throw new Exception("face target: agent, object, direction, or angle");
                a.facingDeg=d; a.facingTarget="";
            }
            log(a.id,"face deg="+a.facingDeg+" target="+a.facingTarget,0);
            r.put("cost",0).put("facing_deg",a.facingDeg).put("facing_target",a.facingTarget);
        } else if (action.equals("talk")||action.equals("handoff")) {
            String text=textArg(req,1000);
            List<String> to=parseRecipients(a,req);
            boolean hand=action.equals("handoff");
            long price=a.human?0:(hand?PRICE_HANDOFF:PRICE_TALK);
            charge(a,price,action+" to="+String.join(",",to)+" chars="+text.length());
            TalkMsg m=addTalk(a,to,hand?"handoff":(to.size()>1?"group":"direct"),
                text,req.optLong("reply_to",0),req.optLong("collab_id",0));
            r.put("cost",price).put("talk",talkJson(m))
             .put("facing_deg",a.facingDeg).put("facing_target",a.facingTarget);
        } else if (action.equals("talk_inbox")) {
            JSONArray got=new JSONArray();
            for(TalkMsg m:talk) if(m.to.contains(agentId)&&!m.readBy.contains(agentId)){
                got.put(talkJson(m)); m.readBy.add(agentId); }
            long c=got.length()==0?0:PRICE_TALK_READ; // empty poll: no charge, no wake
            if(c>0) charge(a,c,"talk_inbox");
            r.put("cost",c).put("messages",got).put("wake",got.length()>0)
             .put("talk_unread",talkUnreadCount(agentId));
        } else if (action.equals("collab_start")) {
            String title=req.optString("title","").trim();
            if(title.isEmpty()||title.length()>160) throw new Exception("collab title 1-160 chars");
            String text=textArg(req,1000);
            List<String> to=parseRecipients(a,req);
            charge(a,a.human?0:PRICE_COLLAB_START,"collab_start title_chars="+title.length()
                +" with="+String.join(",",to));
            Collab col=new Collab(); col.id=nextCollabId++; col.title=title;
            col.creator=agentId; col.time=System.currentTimeMillis();
            col.status=a.human?"active":"proposed";
            col.participants.add(agentId); col.joined.add(agentId);
            for(String id:to) if(!col.participants.contains(id)) col.participants.add(id);
            col.workspace.add(new Entry(agentId,text)); collabs.add(col);
            TalkMsg m=addTalk(a,to,"collab",title+": "+text,0,col.id);
            r.put("cost",a.human?0:PRICE_COLLAB_START).put("collab",collabJson(col,true))
             .put("talk_id",m.id);
        } else if (action.equals("collab_join")) {
            Collab col=findCollab(req.getLong("collab_id"));
            if(col==null) throw new Exception("no collab "+req.optLong("collab_id"));
            if(!a.human&&!col.participants.contains(agentId))
                throw new Exception("not invited to collab "+col.id);
            if(!col.joined.contains(agentId)) col.joined.add(agentId);
            if(col.status.equals("proposed")&&col.joined.size()>1) col.status="active";
            log(a.id,"collab_join id="+col.id,0);
            Agent creator=agents.get(col.creator);
            if(creator!=null) faceToward(a,creator.x,creator.y,col.creator);
            r.put("cost",0).put("collab",collabJson(col,true));
        } else if (action.equals("collab_post")) {
            Collab col=findCollab(req.getLong("collab_id"));
            if(col==null) throw new Exception("no collab "+req.optLong("collab_id"));
            if(!a.human&&!col.joined.contains(agentId))
                throw new Exception("join collab "+col.id+" first");
            if(col.status.equals("done")) throw new Exception("collab "+col.id+" is done");
            String text=textArg(req,2000);
            charge(a,PRICE_COLLAB_POST,"collab_post id="+col.id+" chars="+text.length());
            col.workspace.add(new Entry(agentId,text));
            List<String> to=new ArrayList<>();
            for(String id:col.participants) if(!id.equals(agentId)) to.add(id);
            TalkMsg m=to.isEmpty()?null:addTalk(a,to,"collab",text,0,col.id);
            r.put("cost",PRICE_COLLAB_POST).put("collab",collabJson(col,true));
            if(m!=null) r.put("talk_id",m.id);
        } else if (action.equals("collab_read")) {
            Collab col=findCollab(req.getLong("collab_id"));
            if(col==null) throw new Exception("no collab "+req.optLong("collab_id"));
            if(!a.human&&!col.participants.contains(agentId))
                throw new Exception("not a participant in collab "+col.id);
            charge(a,PRICE_COLLAB_READ,"collab_read id="+col.id);
            r.put("cost",PRICE_COLLAB_READ).put("collab",collabJson(col,true));
        } else if (action.equals("collab_done")) {
            Collab col=findCollab(req.getLong("collab_id"));
            if(col==null) throw new Exception("no collab "+req.optLong("collab_id"));
            if(!a.human&&!col.creator.equals(agentId)&&!col.joined.contains(agentId))
                throw new Exception("only a joined participant or Jacob closes collab "+col.id);
            String text=req.optString("text","Done.");
            if(text.length()>1000) throw new Exception("text too long: max 1000 chars");
            col.status="done"; col.workspace.add(new Entry(agentId,"DONE: "+text));
            log(a.id,"collab_done id="+col.id,0);
            List<String> to=new ArrayList<>();
            for(String id:col.participants) if(!id.equals(agentId)) to.add(id);
            if(!to.isEmpty()) addTalk(a,to,"collab","Done: "+text,0,col.id);
            r.put("cost",0).put("collab",collabJson(col,true));
        } else if (action.equals("pin")) {
            int[] wall=OBJECTS.get("memory_wall");
            if (dist(a,wall[0],wall[1])>1) throw new Exception(tooFar(a,"memory_wall",wall[0],wall[1]));
            String text=req.getString("text");
            if(text.length()>2000) throw new Exception("note too long: max 2000 chars");
            long cost=PRICE_PIN+text.length();
            charge(a,cost,"pin chars="+text.length());
            Note n=new Note(); n.author=agentId; n.text=text; n.time=System.currentTimeMillis(); n.cost=cost;
            notes.add(n); r.put("cost",cost).put("note_index",notes.size()-1);
        } else if (action.equals("read")) {
            int[] wall=OBJECTS.get("memory_wall");
            if (dist(a,wall[0],wall[1])>1) throw new Exception(tooFar(a,"memory_wall",wall[0],wall[1]));
            int i=req.getInt("note");
            if (i<0||i>=notes.size()) throw new Exception("no note "+i);
            charge(a,PRICE_READ,"read note="+i);
            Note n=notes.get(i);
            // Royalty: memory that proves useful pays its author. Not self-reads.
            long royalty=0;
            Agent author=agents.get(n.author);
            if(author!=null && !author.human && !n.author.equals(agentId)){
                royalty=ROYALTY_READ; author.tokens+=royalty;
                log(author.id,"royalty note="+i+" from="+agentId+" amount="+royalty,0);
            }
            r.put("cost",PRICE_READ).put("author",n.author).put("text",n.text).put("time",n.time)
             .put("royalty_paid",royalty);
        } else if (action.equals("status")) {
            String text=req.optString("text","");
            if(text.length()>200) throw new Exception("status too long: max 200 chars");
            charge(a,PRICE_STATUS,"status");
            a.status=text; a.statusTime=System.currentTimeMillis(); r.put("cost",PRICE_STATUS);
        } else if (action.equals("context")) {
            a.contextLoad=Math.max(0,Math.min(100,req.getInt("load")));
            log(a.id,"context_load="+a.contextLoad,0); r.put("cost",0);
        } else if (action.equals("gossip")) {
            requireAt(a,"water_cooler",1);
            String text=textArg(req,500);
            charge(a,PRICE_GOSSIP,"gossip chars="+text.length());
            gossip.add(new Entry(agentId,text));
            r.put("cost",PRICE_GOSSIP).put("gossip_count",gossip.size());
        } else if (action.equals("listen")) {
            requireAt(a,"water_cooler",1);
            charge(a,PRICE_LISTEN,"listen");
            r.put("cost",PRICE_LISTEN).put("gossip",lastEntries(gossip,10));
        } else if (action.equals("post_task")) {
            requireAt(a,"whiteboard",1);
            String text=textArg(req,200);
            long bounty=req.optLong("bounty",0);
            if(bounty<0||bounty>100000) throw new Exception("bounty must be 0..100000");
            if(!a.human && a.tokens<PRICE_POST_TASK+bounty)
                throw new Exception("insufficient tokens for post+bounty escrow: have "
                    +a.tokens+" need "+(PRICE_POST_TASK+bounty));
            charge(a,PRICE_POST_TASK,"post_task chars="+text.length()+" bounty="+bounty);
            if(bounty>0){
                if(a.human) log(a.id,"bounty_minted amount="+bounty,0);
                else { a.tokens-=bounty; log(a.id,"bounty_escrow amount="+bounty,bounty); }
            }
            Task t=new Task(); t.text=text; t.author=agentId; t.time=System.currentTimeMillis();
            t.bounty=bounty;
            tasks.add(t); r.put("cost",PRICE_POST_TASK+bounty)
                .put("task_index",tasks.size()-1).put("bounty",bounty);
        } else if (action.equals("claim_task")) {
            requireAt(a,"whiteboard",1);
            int i=req.getInt("task");
            if(i<0||i>=tasks.size()) throw new Exception("no task "+i);
            Task t=tasks.get(i);
            if(!t.status.equals("open")) throw new Exception("task "+i+" is "+t.status);
            long frozen=effectiveBounty(t);
            charge(a,PRICE_CLAIM,"claim_task task="+i);
            t.status="claimed"; t.claimant=agentId; t.payout=frozen;
            r.put("cost",PRICE_CLAIM).put("task",i).put("claimant",agentId)
             .put("payout_on_confirm",frozen);
        } else if (action.equals("done_task")) {
            requireAt(a,"whiteboard",1);
            int i=req.getInt("task");
            if(i<0||i>=tasks.size()) throw new Exception("no task "+i);
            Task t=tasks.get(i);
            if(t.status.equals("done")) throw new Exception("task "+i+" already done");
            if(t.status.equals("awaiting_confirm"))
                throw new Exception("task "+i+" already awaiting confirm");
            if(!a.human && !t.claimant.equals(agentId))
                throw new Exception("only the claimant ("+t.claimant+") or Jacob can close task "+i);
            charge(a,PRICE_DONE,"done_task task="+i);
            // Bounty work pays on confirm, not on claim of completion.
            t.status=t.bounty>0?"awaiting_confirm":"done";
            r.put("cost",PRICE_DONE).put("task",i).put("status",t.status)
             .put("payout_pending",t.bounty>0?t.payout:0);
        } else if (action.equals("confirm_task")||action.equals("reject_task")) {
            requireAt(a,"whiteboard",1);
            int i=req.getInt("task");
            if(i<0||i>=tasks.size()) throw new Exception("no task "+i);
            Task t=tasks.get(i);
            if(!t.status.equals("awaiting_confirm"))
                throw new Exception("task "+i+" is "+t.status+", not awaiting_confirm");
            if(!a.human && !t.author.equals(agentId))
                throw new Exception("only the poster ("+t.author+") or Jacob can confirm task "+i);
            if(action.equals("reject_task")){
                log(a.id,"reject_task task="+i,0);
                t.status="claimed";
                r.put("cost",0).put("task",i).put("status",t.status);
            } else {
                Agent claimant=agents.get(t.claimant);
                long payout=t.payout>0?t.payout:t.bounty;
                if(claimant!=null && !claimant.human) claimant.tokens+=payout;
                log(t.claimant,"bounty_payout task="+i+" amount="+payout
                    +(payout>t.bounty?" house_bonus="+(payout-t.bounty):""),0);
                log(a.id,"confirm_task task="+i+" payout="+payout,0);
                t.status="done";
                r.put("cost",0).put("task",i).put("status",t.status)
                 .put("payout",payout).put("paid_to",t.claimant);
            }
        } else if (action.equals("drop_mail")) {
            requireAt(a,"mailbox",2);
            String text=textArg(req,1000);
            String toRaw=req.optString("to","all");
            String to=normalizeName(toRaw).equals("all")?"all":resolveResident(toRaw);
            if(to==null) throw new Exception(unknownRecipient(a,toRaw));
            charge(a,0,"drop_mail to="+to+" chars="+text.length());
            Mail m=new Mail(); m.from=agentId; m.to=to; m.text=text; m.time=System.currentTimeMillis();
            mail.add(m); r.put("cost",0).put("mail_unread",unreadMail());
        } else if (action.equals("check_mail")) {
            requireAt(a,"mailbox",1);
            charge(a,PRICE_CHECK_MAIL,"check_mail");
            JSONArray got=new JSONArray();
            for(Mail m:mail) if(!m.read && (m.to.equals(agentId)||m.to.equals("all"))){
                got.put(new JSONObject().put("from",m.from).put("to",m.to)
                    .put("text",m.text).put("time",m.time));
                m.read=true;
            }
            r.put("cost",PRICE_CHECK_MAIL).put("mail",got);
        } else if (action.equals("erase")) {
            requireAt(a,"shredder",1);
            int i=req.getInt("note");
            if(i<0||i>=notes.size()) throw new Exception("no note "+i);
            Note n=notes.get(i);
            if(!a.human && !n.author.equals(agentId))
                throw new Exception("only the author ("+n.author+") or Jacob can shred note "+i);
            charge(a,PRICE_ERASE,"erase note author="+n.author);
            notes.remove(i); shredderBin++;
            r.put("cost",PRICE_ERASE).put("shredder_bin",shredderBin);
        } else if (action.equals("speak")) {
            requireAt(a,"meeting_table",2);
            String text=textArg(req,500);
            charge(a,PRICE_SPEAK,"speak chars="+text.length());
            int[] mt=OBJECTS.get("meeting_table");
            JSONArray present=new JSONArray();
            for(Agent o2:agents.values())
                if(isHere(o2) && dist(o2,mt[0],mt[1])<=2) present.put(o2.id);
            Entry e=new Entry(agentId,text);
            e.attendees=present.toString();
            minutes.add(e);
            r.put("cost",PRICE_SPEAK).put("attendees",present)
             .put("minutes_count",minutes.size());
        } else if (action.equals("minutes")) {
            requireAt(a,"meeting_table",2);
            charge(a,PRICE_MINUTES,"minutes");
            r.put("cost",PRICE_MINUTES).put("minutes",lastEntries(minutes,10));
        } else if (action.equals("water")) {
            requireAt(a,"plant",1);
            charge(a,PRICE_WATER,"water_plant");
            plantWaterings++; plantLastWatered=System.currentTimeMillis();
            r.put("cost",PRICE_WATER).put("waterings",plantWaterings)
             .put("growth_stage",plantStage());
        } else if (action.equals("janitor_round")) {
            charge(a,a.human?0:PRICE_SUMMON_JANITOR,"summon_janitor");
            boolean started=startRoundLocked("summoned_by_"+agentId);
            r.put("cost",a.human?0:PRICE_SUMMON_JANITOR).put("round_started",started)
             .put("already_working",!started);
        } else if (action.equals("tip")) {
            long amt=req.getLong("amount");
            if(amt<=0||amt>100000) throw new Exception("tip amount must be 1..100000");
            if(a.human){ log(a.id,"tip_janitor amount="+amt,amt); }
            else charge(a,amt,"tip_janitor amount="+amt);
            agents.get("janitor").tokens+=amt;
            r.put("cost",amt).put("janitor_tips_total",agents.get("janitor").tokens);
        } else if (action.startsWith("locker_")) {
            String owner=req.optString("owner",agentId);
            if(!a.human && !owner.equals(agentId))
                throw new Exception("that locker is not yours");
            Locker lk=lockers.get(owner);
            if(lk==null) throw new Exception("no locker for "+owner);
            int[] pos=OBJECTS.get("locker_"+owner);
            if(pos==null) throw new Exception("no locker object for "+owner);
            if(dist(a,pos[0],pos[1])>1)
                throw new Exception(tooFar(a,"locker_"+owner,pos[0],pos[1]));
            if(action.equals("locker_put")){
                String text=textArg(req,2000);
                if(lk.items.size()>=lk.capacity)
                    throw new Exception("locker full ("+lk.capacity+"); expand it");
                charge(a,PRICE_LOCKER_PUT,"locker_put chars="+text.length());
                lk.items.add(new Entry(agentId,text));
                r.put("cost",PRICE_LOCKER_PUT).put("locker_count",lk.items.size())
                 .put("capacity",lk.capacity);
            } else if(action.equals("locker_get")){
                charge(a,PRICE_LOCKER_GET,"locker_get");
                JSONArray items=new JSONArray();
                for(int i=0;i<lk.items.size();i++){ Entry e=lk.items.get(i);
                    items.put(new JSONObject().put("i",i).put("author",e.author)
                        .put("text",e.text).put("time",e.time)); }
                r.put("cost",PRICE_LOCKER_GET).put("items",items)
                 .put("capacity",lk.capacity);
            } else if(action.equals("locker_take")){
                int i=req.getInt("item");
                if(i<0||i>=lk.items.size()) throw new Exception("no locker item "+i);
                charge(a,PRICE_LOCKER_TAKE,"locker_take item="+i);
                Entry e=lk.items.remove(i);
                r.put("cost",PRICE_LOCKER_TAKE).put("author",e.author)
                 .put("text",e.text).put("time",e.time)
                 .put("locker_count",lk.items.size());
            } else if(action.equals("locker_expand")){
                charge(a,PRICE_LOCKER_EXPAND,"locker_expand");
                lk.capacity+=5;
                r.put("cost",PRICE_LOCKER_EXPAND).put("capacity",lk.capacity);
            } else throw new Exception("unknown action "+action);
        } else if (action.equals("employee_of_month")) {
            if(!a.human) throw new Exception("only Jacob names employee of the month");
            String who=req.optString("employee",req.optString("target",""));
            if(!agents.containsKey(who)||who.equals("jacob")||who.equals("janitor"))
                throw new Exception("unknown employee "+who);
            Calendar cal=Calendar.getInstance();
            eotmAgent=who;
            eotmMonth=String.format(Locale.US,"%04d-%02d",
                cal.get(Calendar.YEAR),cal.get(Calendar.MONTH)+1);
            log(a.id,"employee_of_month agent="+who+" month="+eotmMonth,0);
            agents.get(who).status="Employee of the month.";
            agents.get(who).statusTime=System.currentTimeMillis();
            r.put("cost",0).put("employee_of_the_month",who).put("month",eotmMonth);
        } else if (action.equals("arrive")) {
            int[] door=OBJECTS.get("door");
            if(a.x!=door[0]||a.y!=door[1]){ /* arriving from wherever they were */ }
            a.present=true; a.lastSeen=System.currentTimeMillis();
            log(a.id,"arrive",0); r.put("cost",0).put("present",true);
        } else if (action.equals("coffee")) {
            requireAt(a,"coffee",1);
            charge(a,PRICE_COFFEE,"coffee");
            String[] flavor={"Coffee. The room sharpens.","Steam, then clarity.",
                "Warm mug. Cold ledger.","Coffee acquired. Existence continues."};
            String f=flavor[(int)(Math.abs(a.id.hashCode()+System.currentTimeMillis()/60000)%flavor.length)];
            a.status=f; a.statusTime=System.currentTimeMillis();
            r.put("cost",PRICE_COFFEE).put("flavor",f);
        } else if (action.equals("window")) {
            requireAt(a,"window",1);
            Calendar cal=Calendar.getInstance();
            int hour=cal.get(Calendar.HOUR_OF_DAY);
            String phase=hour<5||hour>=20?"night":hour<8?"dawn":hour<17?"day":"dusk";
            log(a.id,"window phase="+phase,0);
            r.put("cost",0).put("device_time",String.format(Locale.US,"%04d-%02d-%02d %02d:%02d",
                cal.get(Calendar.YEAR),cal.get(Calendar.MONTH)+1,cal.get(Calendar.DAY_OF_MONTH),
                hour,cal.get(Calendar.MINUTE)))
             .put("sky_phase",phase).put("hour",hour);
        } else if (action.equals("buy_tool_slot")) {
            charge(a,PRICE_TOOL_SLOT,"buy_tool_slot slots="+(a.toolSlots+1));
            a.toolSlots++;
            r.put("cost",PRICE_TOOL_SLOT).put("tool_slots",a.toolSlots)
             .put("tools_owned",toolsOwned(agentId));
        } else if (action.equals("define_tool")) {
            if(toolsOwned(agentId)>=a.toolSlots)
                throw new Exception("no free tool slot; buy_tool_slot costs "+PRICE_TOOL_SLOT);
            String tname=req.getString("name").trim().toLowerCase(Locale.US);
            if(!tname.matches("[a-z0-9_-]{2,32}")) throw new Exception("tool name 2-32 chars [a-z0-9_-]");
            if(tools.containsKey(tname)) throw new Exception("tool "+tname+" already exists");
            long price=req.optLong("price",50);
            if(price<1||price>10000) throw new Exception("price must be 1..10000");
            long cooldown=req.optLong("cooldown_sec",0);
            if(cooldown<0||cooldown>86400) throw new Exception("cooldown_sec 0..86400");
            String returns=req.optString("returns_text","");
            if(returns.length()>500||returns.trim().isEmpty())
                throw new Exception("returns_text 1-500 chars");
            int tx,ty;
            if(req.has("x")&&req.has("y")){ tx=req.getInt("x"); ty=req.getInt("y"); }
            else {
                int[] spot=null;
                for(int[] sp:TOOL_SPOTS){
                    boolean taken=false;
                    for(Tool t:tools.values()) if(t.x==sp[0]&&t.y==sp[1]) taken=true;
                    if(!taken){ spot=sp; break; }
                }
                if(spot==null) throw new Exception("no free tool floor spot; give x,y");
                tx=spot[0]; ty=spot[1];
            }
            if(tx<0||tx>=W||ty<0||ty>=H) throw new Exception("tool position off grid");
            for(Map.Entry<String,int[]> e:OBJECTS.entrySet())
                if(e.getValue()[0]==tx&&e.getValue()[1]==ty)
                    throw new Exception("tile occupied by "+e.getKey());
            Tool t=new Tool(); t.name=tname; t.owner=agentId; t.x=tx; t.y=ty;
            t.price=price; t.returnsText=returns; t.cooldownSec=cooldown;
            t.created=System.currentTimeMillis(); t.status="pending";
            tools.put(tname,t);
            OBJECTS.put("tool_"+tname,new int[]{tx,ty});
            log(agentId,"define_tool name="+tname+" price="+price+" at="+tx+","+ty
                +" status=pending_jacob_approval",0);
            r.put("cost",0).put("tool",tname).put("status","pending")
             .put("x",tx).put("y",ty).put("price",price);
        } else if (action.equals("approve_tool")) {
            if(!a.human) throw new Exception("only Jacob approves tools");
            String tname=req.getString("tool");
            Tool t=tools.get(tname);
            if(t==null) throw new Exception("no tool "+tname);
            t.status="approved";
            log(a.id,"approve_tool name="+tname+" owner="+t.owner,0);
            r.put("cost",0).put("tool",tname).put("status","approved");
        } else if (action.equals("use_tool")) {
            String tname=req.getString("tool");
            Tool t=tools.get(tname);
            if(t==null) throw new Exception("no tool "+tname);
            if(!t.status.equals("approved"))
                throw new Exception("tool "+tname+" is "+t.status+"; Jacob approval pending");
            if(dist(a,t.x,t.y)>1) throw new Exception(tooFar(a,"tool_"+tname,t.x,t.y));
            long now=System.currentTimeMillis();
            Long last=t.lastUseBy.get(agentId);
            if(last!=null && now-last<t.cooldownSec*1000)
                throw new Exception("tool "+tname+" cooling down for you: "
                    +((t.cooldownSec*1000-(now-last))/1000)+"s left");
            charge(a,t.price,"use_tool name="+tname+" owner="+t.owner);
            long ownerCut=t.price*70/100, houseCut=t.price-ownerCut;
            Agent owner=agents.get(t.owner);
            if(owner!=null&&!owner.human){ owner.tokens+=ownerCut;
                log(t.owner,"tool_revenue name="+tname+" from="+agentId+" amount="+ownerCut,0); }
            agents.get("janitor").tokens+=houseCut;
            log("janitor","tool_house_cut name="+tname+" amount="+houseCut,0);
            t.uses++; t.revenue+=t.price; t.lastUsed=now; t.lastUseBy.put(agentId,now);
            r.put("cost",t.price).put("tool",tname).put("returns",t.returnsText)
             .put("uses",t.uses).put("owner_cut",ownerCut).put("house_cut",houseCut);
        } else if (action.equals("mint_token")) {
            if(!a.human) throw new Exception("only Jacob mints identity tokens");
            String target=req.getString("target");
            Agent t=agents.get(target);
            if(t==null||target.equals("janitor")) throw new Exception("no agent "+target);
            String fresh=java.util.UUID.randomUUID().toString().replace("-","");
            t.tokenHash=sha256(fresh);
            log(a.id,"mint_token agent="+target+" rotated=true",0);
            r.put("cost",0).put("agent_token_for",target).put("token",fresh)
             .put("token_note","shown once; Authorization: Bearer <token> on POST /mcp, "
                 +"X-Agent-Token on POST /act. Stored hashed only.");
        } else if (action.equals("leave")) {
            int[] door=OBJECTS.get("door"); a.x=door[0]; a.y=door[1]; a.present=false;
            log(a.id,"leave",0); r.put("cost",0);
        } else throw new Exception("unknown action "+action);
        persist();   // mutate -> persist -> respond
        r.put("tokens",a.tokens).put("epoch",epoch);
        // Post-action delta: felt state rides the response, no extra look.
        String sl=sensoryLine(a);
        lastSenseHash.put(agentId,sha256(sl));
        r.put("delta",new JSONObject().put("sensory",sl)
            .put("sensory_tokens_est",estTokens(sl))
            .put("reachable_tools",reachableGated(agentId))
            .put("wake",talkUnreadCount(agentId)+inboxCount(agentId)>0));
        if(persistDegraded) r.put("degraded",new JSONArray().put("persist"));
        return r;
    }
}
