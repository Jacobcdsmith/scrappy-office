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
    private final ExecutorService pool = Executors.newFixedThreadPool(8);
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
                    catch(RejectedExecutionException e){ try{s.close();}catch(Exception ignored){} }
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
        OutputStream os=s.getOutputStream();
        os.write(("HTTP/1.1 "+code+" OK\r\nContent-Type: application/json\r\nContent-Length: "+bytes.length+"\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.UTF_8));
        os.write(bytes); os.flush();
    }

    private void handle(Office office, Socket s) {
        try {
            s.setSoTimeout(5000);
            BufferedReader in=new BufferedReader(new InputStreamReader(s.getInputStream(),StandardCharsets.UTF_8));
            String line=in.readLine();
            if(line==null){s.close();return;}
            String[] parts=line.split(" ");
            if(parts.length<2){ respond(s,400,"{\"error\":\"malformed request line\"}"); s.close(); return; }
            String method=parts[0], path=parts[1];
            int len=0, headerLines=0, headerBytes=0; String h, agentToken=null, auth=null;
            while((h=in.readLine())!=null && !h.isEmpty()){
                if(++headerLines>32 || (headerBytes+=h.length())>8192){
                    respond(s,431,"{\"error\":\"headers too large\"}"); s.close(); return;
                }
                if(h.toLowerCase().startsWith("authorization:"))
                    auth=h.substring(h.indexOf(':')+1).trim();
                if(h.toLowerCase().startsWith("x-agent-token:"))
                    agentToken=h.substring(h.indexOf(':')+1).trim();
                if(h.toLowerCase().startsWith("content-length:")){
                    try { len=Integer.parseInt(h.split(":")[1].trim()); }
                    catch(Exception e){ respond(s,400,"{\"error\":\"bad content-length\"}"); s.close(); return; }
                }
            }
            if(len<0 || len>65536){ respond(s,413,"{\"error\":\"body too large: max 65536\"}"); s.close(); return; }
            StringBuilder body=new StringBuilder();
            for(int i=0;i<len;i++){ int c=in.read(); if(c<0)break; body.append((char)c); }
            String out; int code=200;
            try {
                if (path.equals("/healthz")||path.equals("/health")) {
                    out=new JSONObject().put("ok",true).put("service","scrappy-office")
                        .put("version","0.5.1").put("tools",Mcp.TOOLS.length).toString(2);
                } else if (path.startsWith("/mcp")) {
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
                        String trimmed=body.toString().trim();
                        if(trimmed.startsWith("[")){
                            JSONArray batch=new JSONArray(trimmed), respArr=new JSONArray();
                            for(int i=0;i<batch.length();i++){
                                JSONObject resp=mcp.handle(mcpAgent,batch.getJSONObject(i));
                                if(resp!=null) respArr.put(resp);
                            }
                            if(respArr.length()==0){ code=202; out=""; }
                            else out=respArr.toString();
                        } else {
                            JSONObject resp=mcp.handle(mcpAgent,new JSONObject(trimmed));
                            if(resp==null){ code=202; out=""; }
                            else out=resp.toString();
                        }
                    }
                } else if (path.equals("/")||path.equals("/state")) out=office.state().toString(2);
                else if (path.startsWith("/look")) {
                    String agent="muse";
                    if(path.contains("agent=")) agent=URLDecoder.decode(path.split("agent=")[1].split("&")[0],"UTF-8");
                    out=office.look(agent).toString(2);
                } else if (path.equals("/ledger")) {
                    StringBuilder sb=new StringBuilder();
                    synchronized(office){ for(String l:office.ledger) sb.append(l).append("\n"); }
                    out=sb.toString();
                } else if (path.equals("/act") && method.equals("POST")) {
                    out=office.act(new JSONObject(body.toString()),agentToken).toString(2);
                } else if (path.equals("/checkin") && method.equals("POST")) {
                    out=office.checkin(new JSONObject(body.toString())).toString(2);
                } else if (path.equals("/approve") && method.equals("POST")) {
                    out=office.approveAgent(new JSONObject(body.toString()),agentToken).toString(2);
                } else if (path.equals("/checkout") && method.equals("POST")) {
                    out=office.checkout(new JSONObject(body.toString()),agentToken).toString(2);
                } else if (path.equals("/inbox") && method.equals("POST")) {
                    out=office.postInbox(new JSONObject(body.toString())).toString(2);
                } else if (path.startsWith("/inbox") && method.equals("GET")) {
                    String agent="muse";
                    if(path.contains("agent=")) agent=URLDecoder.decode(path.split("agent=")[1].split("&")[0],"UTF-8");
                    out=office.drainInbox(agent).toString(2);
                } else if (path.equals("/outbox") && method.equals("POST")) {
                    out=office.postOutbox(new JSONObject(body.toString())).toString(2);
                } else if (path.equals("/outbox") && method.equals("GET")) {
                    out=office.drainOutbox().toString(2);
                } else { code=404; out="{\"error\":\"not found\",\"routes\":[\"GET /state\",\"GET /look?agent=muse\",\"POST /act\",\"GET /ledger\",\"POST /inbox\",\"GET /inbox?agent=muse\",\"POST /outbox\",\"GET /outbox\",\"POST /checkin\",\"POST /approve\",\"POST /checkout\",\"POST /mcp\",\"GET /healthz\"]}"; }
            } catch(Exception e){ code=400; out=new JSONObject().put("error",String.valueOf(e.getMessage())).toString(); }
            respond(s,code,out);
            s.close();
        } catch(Exception ignored){ try{s.close();}catch(Exception ignored2){} }
    }
}
