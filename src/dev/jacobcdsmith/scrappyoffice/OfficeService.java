package dev.jacobcdsmith.scrappyoffice;

import android.app.*;
import android.content.*;
import android.net.wifi.WifiManager;
import android.os.*;
import org.json.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

public class OfficeService extends Service {
    public static volatile boolean apiUp = false;
    public static volatile String serverError = null;
    private ServerSocket server;
    private volatile boolean running;
    static final int HTTP_WORKERS = 8;
    static final int HTTP_QUEUE = 32;
    private final ExecutorService pool = createHttpPool();

    // Bounded queue: a fixed pool alone still queues without limit, so a
    // burst (or slow-loris trickle) grows memory instead of shedding load.
    // AbortPolicy makes saturation an explicit RejectedExecutionException
    // at accept time, answered with 503 below.
    static ExecutorService createHttpPool() {
        return new ThreadPoolExecutor(HTTP_WORKERS, HTTP_WORKERS, 0L,
            TimeUnit.MILLISECONDS, new ArrayBlockingQueue<>(HTTP_QUEUE),
            new ThreadPoolExecutor.AbortPolicy());
    }
    private PowerManager.WakeLock wakeLock;
    private WifiManager.WifiLock wifiLock;
    public IBinder onBind(Intent i){ return null; }

    public int onStartCommand(Intent intent, int flags, int startId) {
        NotificationManager nm=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
        if (Build.VERSION.SDK_INT>=26)
            nm.createNotificationChannel(new NotificationChannel("office","Scrappy Office",NotificationManager.IMPORTANCE_LOW));
        Notification n=new Notification.Builder(this,"office")
            .setContentTitle("Scrappy Office").setContentText("The office is open on port "+Office.PORT)
            .setSmallIcon(android.R.drawable.ic_dialog_info).build();
        startForeground(1,n);
        acquireLocks();
        if (!running) { running=true; new Thread(this::serve).start(); }
        return START_STICKY;
    }

    private void acquireLocks() {
        try {
            if (wakeLock==null) {
                PowerManager pm=(PowerManager)getSystemService(POWER_SERVICE);
                wakeLock=pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"scrappy-office:cpu");
                wakeLock.setReferenceCounted(false);
            }
            if (!wakeLock.isHeld()) wakeLock.acquire();
        } catch(Exception ignored){}
        try {
            if (wifiLock==null) {
                WifiManager wm=(WifiManager)getApplicationContext().getSystemService(WIFI_SERVICE);
                wifiLock=wm.createWifiLock(WifiManager.WIFI_MODE_FULL,"scrappy-office:wifi");
                wifiLock.setReferenceCounted(false);
            }
            if (!wifiLock.isHeld()) wifiLock.acquire();
        } catch(Exception ignored){}
    }

    public void onDestroy() {
        running=false; apiUp=false;
        try { if(server!=null) server.close(); } catch(Exception ignored){}
        pool.shutdownNow();
        try { if(wakeLock!=null && wakeLock.isHeld()) wakeLock.release(); } catch(Exception ignored){}
        try { if(wifiLock!=null && wifiLock.isHeld()) wifiLock.release(); } catch(Exception ignored){}
        super.onDestroy();
    }

    // Supervisor: bind/accept failures retry with backoff, never die silently.
    private void serve() {
        Office office=Office.get(this);
        long backoff=2000;
        while (running) {
            try {
                server=new ServerSocket();
                server.setReuseAddress(true);
                server.bind(new InetSocketAddress(Office.PORT));
                apiUp=true; serverError=null; backoff=2000;
                while (running) {
                    final Socket s=server.accept();
                    try { pool.execute(()->handle(office,s)); }
                    catch(RejectedExecutionException e){
                        // Explicit rejection, not a silent close: tell the
                        // caller we are saturated so it can back off/retry.
                        try { s.setSoTimeout(1000);
                              respond(s,503,"{\"error\":\"server busy: worker queue full\"}"); }
                        catch(Exception ignored){}
                        try{s.close();}catch(Exception ignored){}
                    }
                }
            } catch(Exception e) {
                apiUp=false; serverError=String.valueOf(e);
                try { if(server!=null) server.close(); } catch(Exception ignored){}
                if (!running) break;
                try { Thread.sleep(backoff); } catch(InterruptedException ignored){}
                backoff=Math.min(30000,backoff*2);
            }
        }
        apiUp=false;
    }

    private void respond(Socket s,int code,String out) throws Exception {
        byte[] bytes=out.getBytes(StandardCharsets.UTF_8);
        String reason;
        switch(code){
            case 200: reason="OK"; break;
            case 202: reason="Accepted"; break;
            case 400: reason="Bad Request"; break;
            case 401: reason="Unauthorized"; break;
            case 404: reason="Not Found"; break;
            case 405: reason="Method Not Allowed"; break;
            case 413: reason="Payload Too Large"; break;
            case 431: reason="Request Header Fields Too Large"; break;
            case 503: reason="Service Unavailable"; break;
            default:  reason="Status"; break;
        }
        OutputStream os=s.getOutputStream();
        os.write(("HTTP/1.1 "+code+" "+reason+"\r\nContent-Type: application/json\r\nContent-Length: "+bytes.length+"\r\n"
            +(code==503?"Retry-After: 1\r\n":"")+"Connection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        os.write(bytes); os.flush();
    }

    // Read one header line as raw bytes (CRLF or LF terminated), capped.
    // Headers and body share one stream, so nothing may buffer past the
    // header/body boundary the way a BufferedReader would.
    static String readLine(InputStream in,int maxBytes) throws IOException {
        ByteArrayOutputStream buf=new ByteArrayOutputStream();
        int c; boolean any=false;
        while((c=in.read())>=0){
            any=true;
            if(c=='\n') break;
            buf.write(c);
            if(buf.size()>maxBytes) throw new IOException("line too large");
        }
        if(!any) return null;
        byte[] b=buf.toByteArray(); int n=b.length;
        if(n>0 && b[n-1]=='\r') n--;
        return new String(b,0,n,StandardCharsets.UTF_8);
    }

    // Content-Length counts bytes, not chars: read exactly that many
    // bytes, then decode UTF-8 once. (Reading len chars from a Reader
    // over-reads/hangs on any multibyte body.)
    static byte[] readExactly(InputStream in,int len) throws IOException {
        byte[] body=new byte[len]; int off=0;
        while(off<len){
            int r=in.read(body,off,len-off);
            if(r<0) throw new EOFException("short body: "+off+" of "+len+" bytes");
            off+=r;
        }
        return body;
    }

    private void handle(Office office, Socket s) {
        try {
            s.setSoTimeout(5000);
            InputStream in=new BufferedInputStream(s.getInputStream());
            String line;
            try { line=readLine(in,8192); }
            catch(IOException e){ respond(s,431,"{\"error\":\"request line too large\"}"); s.close(); return; }
            if(line==null){s.close();return;}
            String[] parts=line.split(" ");
            if(parts.length<2){ respond(s,400,"{\"error\":\"malformed request line\"}"); s.close(); return; }
            String method=parts[0], path=parts[1];
            String route=path.split("\\?",2)[0];
            int len=0, headerLines=0, headerBytes=0; String h, agentToken=null, auth=null, toolsHdr=null;
            while(true){
                try { h=readLine(in,8192); }
                catch(IOException e){ respond(s,431,"{\"error\":\"headers too large\"}"); s.close(); return; }
                if(h==null || h.isEmpty()) break;
                if(++headerLines>32 || (headerBytes+=h.getBytes(StandardCharsets.UTF_8).length)>8192){
                    respond(s,431,"{\"error\":\"headers too large\"}"); s.close(); return;
                }
                if(h.toLowerCase().startsWith("authorization:"))
                    auth=h.substring(h.indexOf(':')+1).trim();
                if(h.toLowerCase().startsWith("x-agent-token:"))
                    agentToken=h.substring(h.indexOf(':')+1).trim();
                if(h.toLowerCase().startsWith("x-office-tools:"))
                    toolsHdr=h.substring(h.indexOf(':')+1).trim();
                if(h.toLowerCase().startsWith("content-length:")){
                    try { len=Integer.parseInt(h.split(":")[1].trim()); }
                    catch(Exception e){ respond(s,400,"{\"error\":\"bad content-length\"}"); s.close(); return; }
                }
            }
            if(len<0 || len>65536){ respond(s,413,"{\"error\":\"body too large: max 65536\"}"); s.close(); return; }
            String body;
            try { body=new String(readExactly(in,len),StandardCharsets.UTF_8); }
            catch(EOFException e){ respond(s,400,"{\"error\":\"incomplete body\"}"); s.close(); return; }
            String out; int code=200;
            try {
                if (route.equals("/healthz")||route.equals("/health")) {
                    out=new JSONObject().put("ok",true).put("service","scrappy-office")
                        .put("version",Office.VERSION).put("tools",Mcp.TOOLS.length).toString(2);
                } else if (route.equals("/mcp")) {
                    // MCP streamable HTTP on the stick. Bearer token -> agent.
                    String bearer=(auth!=null&&auth.startsWith("Bearer "))
                        ?auth.substring(7).trim():null;
                    String mcpAgent=office.agentForBearer(bearer);
                    if(mcpAgent==null){
                        code=401;
                        out="{\"jsonrpc\":\"2.0\",\"id\":null,\"error\":{\"code\":-32001,"
                            +"\"message\":\"unauthorized: bearer token required\"}}";
                    } else if(!method.equals("POST")){
                        code=405; out="{\"error\":\"POST JSON-RPC to /mcp\"}";
                    } else {
                        Mcp mcp=new Mcp(office);
                        boolean allTools="all".equalsIgnoreCase(toolsHdr==null?"":toolsHdr)
                            ||path.contains("tools=all");
                        String trimmed=body.trim();
                        if(trimmed.startsWith("[")){
                            JSONArray batch=new JSONArray(trimmed), respArr=new JSONArray();
                            for(int i=0;i<batch.length();i++){
                                JSONObject resp=mcp.handle(mcpAgent,batch.getJSONObject(i),allTools);
                                if(resp!=null) respArr.put(resp);
                            }
                            if(respArr.length()==0){ code=202; out=""; }
                            else out=respArr.toString();
                        } else {
                            JSONObject resp=mcp.handle(mcpAgent,new JSONObject(trimmed),allTools);
                            if(resp==null){ code=202; out=""; }
                            else out=resp.toString();
                        }
                    }
                } else if (route.equals("/")||route.equals("/state")) out=office.state().toString(2);
                else if (route.equals("/look")) {
                    String agent="muse";
                    if(path.contains("agent=")) agent=URLDecoder.decode(path.split("agent=")[1].split("&")[0],"UTF-8");
                    out=office.look(agent).toString(2);
                } else if (route.equals("/ledger")) {
                    StringBuilder sb=new StringBuilder();
                    synchronized(office){ for(String l:office.ledger) sb.append(l).append("\n"); }
                    out=sb.toString();
                } else if (route.equals("/act") && method.equals("POST")) {
                    out=office.act(new JSONObject(body),agentToken).toString(2);
                } else if (route.equals("/checkin") && method.equals("POST")) {
                    out=office.checkin(new JSONObject(body),agentToken).toString(2);
                } else if (route.equals("/approve") && method.equals("POST")) {
                    out=office.approveAgent(new JSONObject(body),agentToken).toString(2);
                } else if (route.equals("/checkout") && method.equals("POST")) {
                    out=office.checkout(new JSONObject(body),agentToken).toString(2);
                } else if (route.equals("/inbox") && method.equals("POST")) {
                    out=office.postInbox(new JSONObject(body),agentToken).toString(2);
                } else if (route.equals("/nudge") && method.equals("POST")) {
                    // Explicit user nudge: always wakes (wake floor).
                    out=office.postInbox(new JSONObject(body).put("nudge",true),agentToken).toString(2);
                } else if (route.equals("/inbox") && method.equals("GET")) {
                    String agent="muse";
                    if(path.contains("agent=")) agent=URLDecoder.decode(path.split("agent=")[1].split("&")[0],"UTF-8");
                    out=office.drainInbox(agent,agentToken).toString(2);
                } else if (route.equals("/outbox") && method.equals("POST")) {
                    out=office.postOutbox(new JSONObject(body)).toString(2);
                } else if (route.equals("/outbox") && method.equals("GET")) {
                    out=office.drainOutbox().toString(2);
                } else { code=404; out="{\"error\":\"not found\",\"routes\":[\"GET /state\",\"GET /look?agent=muse\",\"POST /act\",\"GET /ledger\",\"POST /inbox\",\"GET /inbox?agent=muse\",\"POST /outbox\",\"GET /outbox\",\"POST /checkin\",\"POST /approve\",\"POST /checkout\",\"POST /mcp\",\"GET /healthz\"]}"; }
            } catch(Exception e){ code=400; out=new JSONObject().put("error",String.valueOf(e.getMessage())).toString(); }
            respond(s,code,out);
            s.close();
        } catch(Exception ignored){ try{s.close();}catch(Exception ignored2){} }
    }
}
