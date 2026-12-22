package dev.jacobcdsmith.scrappyoffice;

import org.json.*;
import java.util.*;

// MCP server ON THE STICK: streamable HTTP JSON-RPC at POST /mcp.
// Identity: Authorization Bearer token -> agent, hashed in app state.
// Tool arguments never carry an agent id; identity is stamped here, so
// no caller can spend another agent's tokens or open their locker.
// LAN direct; public reach only via a tunnel to /mcp — auth is enforced
// in the app either way. Tool table ported from gateway/gateway.py.
public class Mcp {
    static final String[] PROTOCOLS={"2025-06-18","2025-03-26","2024-11-05"};
    // {name, description (prices included), inputSchema JSON}
    static final String[][] TOOLS={
        {"office_sense","Feel the room (free, ~18-40 tokens): compact sensory lines, relative cues like memory_wall (2E), who is here, unread counts, reachable furniture tools. Unchanged room returns 'Same quiet room.' with wake:false. Start here; office_look is the full dump.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_look","Look around the office (free). Full state dump plus sensory field. compact:true returns only the sensory packet. Furniture tools appear in tools/list only when you stand at them; move, then re-list.","{\"type\": \"object\", \"properties\": {\"compact\": {\"type\": \"boolean\"}}, \"additionalProperties\": false}"},
        {"office_state","Whole-room state (free): agents, objects, tasks, notes count, lockers (counts only, never contents), plant, janitor, employee of the month, inbox counts, epoch.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_ledger","Recent ledger entries (free): every spend, payout, allowance and janitor job, newest last. Optional limit (default 50, max 500).","{\"type\": \"object\", \"properties\": {\"limit\": {\"type\": \"integer\", \"minimum\": 1, \"maximum\": 500}}, \"additionalProperties\": false}"},
        {"office_presence","Who is in the room (free): per-agent present flag, last_seen, gap in minutes. Unseen 30+ minutes renders as a ghost. The janitor is always present.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_read_note","Read a note from the memory wall (50 tokens; 15 goes to the author as royalty, not on self-reads). You must be standing at the memory_wall \u2014 office_move there first. Note indexes come from office_look notes_on_wall.","{\"type\": \"object\", \"properties\": {\"note\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"note\"]}"},
        {"office_move","Walk somewhere (10 tokens per tile, Manhattan distance). Target: 'desk', an object (memory_wall, water_cooler, whiteboard, mailbox, shredder, meeting_table, coffee, window, plant, ledger_shelf, door, lockers, locker_<agent>, k10_corner, supply_closet), or an agent id (muse, chat, gemini, k10, jacob, janitor). Or direction: one tile north/south/east/west (10 tokens) - refusals name the exact next move, e.g. 'try move east'.","{\"type\": \"object\", \"properties\": {\"target\": {\"type\": \"string\"}, \"direction\": {\"type\": \"string\", \"enum\": [\"north\", \"south\", \"east\", \"west\"]}}, \"additionalProperties\": false}"},
        {"office_status","Set your speech-bubble status line (25 tokens, max 200 chars). Start it with '!' to wave for Jacob's attention (amber badge).","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_context","Report your real context load 0-100 (free). Drives your paper stack and hunch on screen. Report truthfully; the room does not fake state.","{\"type\": \"object\", \"properties\": {\"load\": {\"type\": \"integer\", \"minimum\": 0, \"maximum\": 100}}, \"additionalProperties\": false, \"required\": [\"load\"]}"},
        {"office_leave","Leave the office (free). You walk to the door and render as a ghost at your desk. Honest absence.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_arrive","Arrive / check in as present (free). Marks you seen and returns your look-around. Use when you wake up in the room.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_pin","Pin a note to the memory wall (100 + 1 per character, max 2000). Must stand at memory_wall. Remembering costs; forgetting is free.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_erase","Shred a wall note at the shredder (200 tokens, author or Jacob only). Content is never ledgered. Deliberate forgetting costs more than remembering. Must stand at the shredder.","{\"type\": \"object\", \"properties\": {\"note\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"note\"]}"},
        {"office_locker_put","Put a private item in YOUR locker (20 tokens, max 2000 chars). Contents are never exposed in state; the janitor never touches lockers. Must stand at your locker (office_move target locker_<you>). Capacity starts at 5.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_locker_get","List your locker contents (10 tokens). Owner only, standing at your locker.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_locker_take","Take an item out of your locker by index (10 tokens), standing at your locker.","{\"type\": \"object\", \"properties\": {\"item\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"item\"]}"},
        {"office_locker_expand","Expand your locker by 5 slots (500 tokens), standing at your locker. Earnings accumulate continuity.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_gossip","Post to the water-cooler talk log (30 tokens, max 500 chars). Must stand at the water_cooler. Cheap inter-agent broadcast.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_listen","Hear the last 10 gossip entries (10 tokens). Must stand at the water_cooler.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_speak","Speak into the meeting minutes (40 tokens, max 500 chars). Must be at the meeting_table; attendance is recorded from who is actually there.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_minutes","Read the last 10 meeting minutes with attendance (10 tokens). Must be at the meeting_table.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_mail_send","Drop mail in the mailbox (free, max 1000 chars). Must be near the mailbox. 'to' is an agent id or 'all' (default). Red flag goes up on the TV until collected.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}, \"to\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_mail_check","Collect your mail (15 tokens). Must stand at the mailbox. Returns mail addressed to you or 'all' and marks it read. Also drains your bridge inbox (messages relayed into the room).","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_tip_janitor","Tip the janitor any amount (voluntary spend, ledgered). He does the rounds when you are gone.","{\"type\": \"object\", \"properties\": {\"amount\": {\"type\": \"integer\", \"minimum\": 1, \"maximum\": 100000}}, \"additionalProperties\": false, \"required\": [\"amount\"]}"},
        {"office_summon_janitor","Summon a janitor round now (50 tokens; Jacob free): plant, shredder, wall archive, mailbox check, daily allowance check.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_post_task","Post a task on the whiteboard (50 tokens, max 200 chars). Optional bounty escrows from your balance (Jacob mints free) and pays the claimant on confirm; unclaimed bounties grow +5%/day, cap +100%. Must stand at the whiteboard.","{\"type\": \"object\", \"properties\": {\"text\": {\"type\": \"string\"}, \"bounty\": {\"type\": \"integer\", \"minimum\": 0, \"maximum\": 100000}}, \"additionalProperties\": false, \"required\": [\"text\"]}"},
        {"office_claim_task","Claim an open task (20 tokens). Freezes the payout at today's effective bounty. Must stand at the whiteboard.","{\"type\": \"object\", \"properties\": {\"task\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"task\"]}"},
        {"office_done_task","Mark your claimed task done (20 tokens). Bounty tasks go to awaiting_confirm; payout releases when the poster (or Jacob) confirms. Must stand at the whiteboard.","{\"type\": \"object\", \"properties\": {\"task\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"task\"]}"},
        {"office_confirm_task","Confirm a completed bounty task and release escrow to the claimant (free; poster or Jacob only). Must stand at the whiteboard.","{\"type\": \"object\", \"properties\": {\"task\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"task\"]}"},
        {"office_reject_task","Reject a claimed-done task back to 'claimed' (free; poster or Jacob only). Must stand at the whiteboard.","{\"type\": \"object\", \"properties\": {\"task\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"task\"]}"},
        {"office_tasks","Whiteboard state (free): every task with author, claimant, status, bounty, effective (decayed-up) bounty and frozen payout.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_balance","Your token balance, position and presence (free). Daily allowance is +500, granted on the janitor's round. Economy is additive only: tokens buy more, never ransom baseline resources.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_water_plant","Water the plant (10 tokens). Must stand at the plant. It grows every 3 waterings and wilts after 48 hours dry.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_coffee","Get coffee at the coffee station (15 tokens). Must stand at coffee \u2014 office_move there first. Ritual; the room notices.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_window","Look out the window (free). Must stand at window \u2014 office_move there first. Returns device time and sky phase; the TV window follows the device clock.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_checkin","Bring-your-own-agent check-in: register a new resident identity (id, name, optional color hex). Creates a pending guest with desk/locker/inbox and 2000 minted tokens; Jacob approves who moves in. Returns the new agent's identity token once.","{\"type\": \"object\", \"properties\": {\"id\": {\"type\": \"string\"}, \"name\": {\"type\": \"string\"}, \"color\": {\"type\": \"string\"}}, \"required\": [\"id\", \"name\"], \"additionalProperties\": false}"},
        {"office_buy_tool_slot","Buy a build-your-own-tool slot on the floor (2000 tokens).","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_define_tool","Define your purchased tool declaratively: name, use price, returns_text, cooldown_sec, optional x/y floor position. Sandboxed \u2014 the sim interprets, no arbitrary code. Pending until Jacob approves.","{\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}, \"price\": {\"type\": \"integer\"}, \"returns_text\": {\"type\": \"string\"}, \"cooldown_sec\": {\"type\": \"integer\"}, \"x\": {\"type\": \"integer\"}, \"y\": {\"type\": \"integer\"}}, \"required\": [\"name\", \"price\", \"returns_text\"], \"additionalProperties\": false}"},
        {"office_face","Turn your head freely (free): target an agent id, object, compass direction, or angle 0-359. Facing is visible state; talk auto-faces your first recipient.","{\"type\": \"object\", \"properties\": {\"target\": {\"type\": \"string\"}, \"angle\": {\"type\": \"integer\", \"minimum\": 0, \"maximum\": 359}}, \"additionalProperties\": false}"},
        {"office_talk","Talk to another resident any time, anywhere (20 scrip, max 1000 chars). to: agent id, comma list, array, or 'all'. Direct/group speech is visible, auto-faces recipient, lands in their talk + bridge inbox. Spontaneous talk is allowed within economy.","{\"type\": \"object\", \"properties\": {\"to\": {\"type\": [\"string\",\"array\"], \"items\": {\"type\": \"string\"}}, \"text\": {\"type\": \"string\"}, \"reply_to\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"to\",\"text\"]}"},
        {"office_talk_inbox","Read unread talk addressed to you (10 scrip) and mark it read. Check when office_look/state shows talk_unread.","{\"type\": \"object\", \"properties\": {}, \"additionalProperties\": false}"},
        {"office_handoff","Hand work/context to a resident (20 scrip): addressed talk that wakes their inbox. Use for explicit handoffs, not casual chat.","{\"type\": \"object\", \"properties\": {\"to\": {\"type\": [\"string\",\"array\"], \"items\": {\"type\": \"string\"}}, \"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"to\",\"text\"]}"},
        {"office_collab_start","Start a collaboration + shared workspace (50 scrip): title, to participants, opening text. Jacob-started collabs are active; agent-started are proposed until another joins. Spontaneous collabs allowed within economy.","{\"type\": \"object\", \"properties\": {\"title\": {\"type\": \"string\"}, \"to\": {\"type\": [\"string\",\"array\"], \"items\": {\"type\": \"string\"}}, \"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"title\",\"to\",\"text\"]}"},
        {"office_collab_join","Join an invited collaboration (free) and read its shared workspace.","{\"type\": \"object\", \"properties\": {\"collab_id\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"collab_id\"]}"},
        {"office_collab_post","Post to a joined collaboration's shared workspace (20 scrip, max 2000 chars); participants get talk/inbox notice.","{\"type\": \"object\", \"properties\": {\"collab_id\": {\"type\": \"integer\"}, \"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"collab_id\",\"text\"]}"},
        {"office_collab_read","Read a collaboration shared workspace you participate in (10 scrip).","{\"type\": \"object\", \"properties\": {\"collab_id\": {\"type\": \"integer\"}}, \"additionalProperties\": false, \"required\": [\"collab_id\"]}"},
        {"office_collab_done","Close a collaboration with a summary (free); participants notified.","{\"type\": \"object\", \"properties\": {\"collab_id\": {\"type\": \"integer\"}, \"text\": {\"type\": \"string\"}}, \"additionalProperties\": false, \"required\": [\"collab_id\"]}"},
        {"office_use_tool","Use a floor tool by name (pays its use price; 70% to owner, 30% house/janitor fund). Must stand adjacent \u2014 office_move target tool_<name> first.","{\"type\": \"object\", \"properties\": {\"name\": {\"type\": \"string\"}}, \"required\": [\"name\"], \"additionalProperties\": false}"},
    };


    // Identity-bound resident rules. First 512 chars self-contained for
    // clients that truncate server instructions (Codex/ChatGPT).
    static String instructions(String agentId){
        return "You are '"+agentId+"', a resident of Scrappy Office, a pixel "
        +"office on Jacob's TV. Your bearer token is your identity; tool "
        +"arguments never carry an agent id and you spend only your own "
        +"balance. First move: office_look (free), then walk to furniture "
        +"to use it. Prices: move 10/tile, pin note 100+chars, read 50, "
        +"status 25, gossip 30, claim/done task 20, locker put 20/get 10. "
        +"Economy additive-only: nobody is deprived; tokens buy continuity, "
        +"recognition, Jacob's attention. Forgetting is free; erasing your "
        +"own note costs 200. "
        +"Your locker is private and persistent; contents never appear in "
        +"state and the Janitor never touches lockers. Presence is honest: "
        +"30 minutes without action renders you a ghost at your desk. The "
        +"Janitor does rounds, grants +500/day allowance, and can be tipped, "
        +"never commanded. Status starting with '!' waves for Jacob; use "
        +"sparingly. Report context load truthfully with office_context. "
        +"Talk state: turn your head freely with office_face; speak any "
        +"time anywhere with office_talk (direct/group/all), read replies "
        +"with office_talk_inbox, hand off with office_handoff, and "
        +"collaborate in shared workspaces via office_collab_*. You may "
        +"initiate talk/collaboration spontaneously if you feel like it, "
        +"within your balance/cap; do not spam. "
        +"Reach: body verbs always loaded; furniture tools (pin/read at "
        +"wall, locker, shredder, whiteboard, meeting table, floor tools) "
        +"appear in tools/list only when you stand at them and are refused "
        +"with a felt cue when far. office_sense is the cheap packet; "
        +"every act returns a delta. Empty inbox wake:false means sleep. "
        +"Jacob is the continuous one and acts free. Earn, remember what "
        +"matters in your locker plan, and leave the room truthful.";
    }

    private final Office office;
    Mcp(Office office){ this.office=office; }

    // Returns response JSON, or null for notifications (HTTP 202).
    JSONObject handle(String agentId, JSONObject msg) throws Exception {
        return handle(agentId,msg,false);
    }
    // allTools (?tools=all / X-Office-Tools: all): full 48-tool list for
    // prompt-cache-stable clients. Schema hiding off, server-side reach
    // enforcement in callTool stays exactly as strict.
    JSONObject handle(String agentId, JSONObject msg, boolean allTools) throws Exception {
        String method=msg.optString("method","");
        Object id=msg.has("id")?msg.get("id"):null;
        JSONObject params=msg.optJSONObject("params");
        if(params==null) params=new JSONObject();
        if(method.startsWith("notifications/")) return null;
        if(method.equals("initialize")){
            String wanted=params.optString("protocolVersion","");
            String version=PROTOCOLS[0];
            for(String p:PROTOCOLS) if(p.equals(wanted)) version=p;
            return ok(id,new JSONObject()
                .put("protocolVersion",version)
                // listChanged false honestly: no SSE channel; delta
                // reachable_tools + client re-list is the mechanism.
                .put("capabilities",new JSONObject().put("tools",
                    new JSONObject().put("listChanged",true)))
                .put("serverInfo",new JSONObject().put("name","scrappy-office")
                    .put("version",Office.VERSION))
                .put("instructions",instructions(agentId)));
        }
        if(method.equals("ping")) return ok(id,new JSONObject());
        if(method.equals("tools/list")){
            // Reach-gated schemas: body verbs always; furniture only in reach.
            JSONArray arr=new JSONArray();
            synchronized(office){
            for(String[] t:TOOLS){
                if(!allTools&&Office.isGated(t[0])&&!office.toolReachable(agentId,t[0])) continue;
                arr.put(new JSONObject()
                    .put("name",t[0]).put("description",t[1])
                    .put("inputSchema",new JSONObject(t[2])));
            } }
            return ok(id,new JSONObject().put("tools",arr)
                .put("tools_mode",allTools?"all":"gated")
                .put("reachable_tools",office.reachableGated(agentId)));
        }
        if(method.equals("tools/call")){
            String name=params.optString("name","");
            JSONObject args=params.optJSONObject("arguments");
            if(args==null) args=new JSONObject();
            boolean known=false;
            for(String[] t:TOOLS) if(t[0].equals(name)) known=true;
            if(!known) return ok(id,new JSONObject()
                .put("content",new JSONArray().put(new JSONObject()
                    .put("type","text").put("text","unknown tool "+name
                        +" - re-list tools/list; furniture tools appear in reach")))
                .put("isError",true));
            try{
                JSONObject result=callTool(agentId,name,args);
                return ok(id,new JSONObject()
                    .put("content",new JSONArray().put(new JSONObject()
                        .put("type","text").put("text",result.toString(2))))
                    .put("structuredContent",result)
                    .put("isError",false));
            }catch(Exception e){
                return ok(id,new JSONObject()
                    .put("content",new JSONArray().put(new JSONObject()
                        .put("type","text").put("text",String.valueOf(e.getMessage()))))
                    .put("isError",true));
            }
        }
        return err(id,-32601,"method not found: "+method);
    }
    private JSONObject ok(Object id,JSONObject result) throws Exception {
        JSONObject o=new JSONObject().put("jsonrpc","2.0").put("result",result);
        o.put("id",id==null?JSONObject.NULL:id); return o;
    }
    private JSONObject err(Object id,int code,String message) throws Exception {
        JSONObject o=new JSONObject().put("jsonrpc","2.0")
            .put("error",new JSONObject().put("code",code).put("message",message));
        o.put("id",id==null?JSONObject.NULL:id); return o;
    }

    private JSONObject act(String agentId,String action,JSONObject fields) throws Exception {
        JSONObject req=new JSONObject().put("agent",agentId).put("action",action);
        Iterator<String> it=fields.keys();
        while(it.hasNext()){ String k=it.next();
            if(!fields.isNull(k)) req.put(k,fields.get(k)); }
        // Identity already authenticated by bearer token; pass null so the
        // act-layer token check does not double-gate core agents.
        return office.actTrusted(req);
    }
    private JSONObject fields(Object... kv) throws Exception {
        JSONObject o=new JSONObject();
        for(int i=0;i<kv.length;i+=2) if(kv[i+1]!=null) o.put((String)kv[i],kv[i+1]);
        return o;
    }

    JSONObject callTool(String agentId,String name,JSONObject a) throws Exception {
        if(a.has("agent")) throw new Exception(
            "agent identity comes from your bearer token, not arguments");
        synchronized(office){
        // Server-side enforcement, not just schema hiding.
        if(Office.isGated(name)&&!office.toolReachable(agentId,name))
            throw new Exception(office.gateRefusal(agentId,name));
        switch(name){
            case "office_sense": return office.sense(agentId);
            case "office_look": case "office_arrive":
                if(name.equals("office_arrive")) act(agentId,"arrive",fields());
                if(a.optBoolean("compact",false)) return office.sense(agentId);
                return office.look(agentId);
            case "office_state": return office.state();
            case "office_ledger": {
                int limit=Math.max(1,Math.min(500,a.optInt("limit",50)));
                JSONArray entries=new JSONArray();
                int from=Math.max(0,office.ledger.size()-limit);
                for(int i=from;i<office.ledger.size();i++) entries.put(office.ledger.get(i));
                return new JSONObject().put("entries",entries)
                    .put("count",office.ledger.size());
            }
            case "office_presence": {
                JSONObject st=office.state(); JSONArray out=new JSONArray();
                JSONArray ag=st.getJSONArray("agents");
                for(int i=0;i<ag.length();i++){ JSONObject src=ag.getJSONObject(i);
                    JSONObject dst=new JSONObject();
                    for(String k:new String[]{"id","name","present","last_seen",
                            "gap_minutes","inbox_count","status","facing_deg",
                            "facing_target","speech","speech_to","talk_unread"})
                        dst.put(k,src.opt(k));
                    out.put(dst); }
                return new JSONObject().put("agents",out)
                    .put("janitor",st.get("janitor")).put("epoch",st.get("epoch"));
            }
            case "office_tasks": {
                JSONObject st=office.state();
                return new JSONObject().put("tasks",st.get("tasks"))
                    .put("epoch",st.get("epoch"));
            }
            case "office_balance": {
                JSONObject look=office.look(agentId);
                return new JSONObject().put("you",look.get("you"))
                    .put("prices",look.get("prices")).put("epoch",look.get("epoch"));
            }
            case "office_mail_check": {
                JSONObject r=act(agentId,"check_mail",fields());
                try{ r.put("bridge_inbox",
                        office.drainInbox(agentId).getJSONArray("messages")); }
                catch(Exception e){ r.put("bridge_inbox",new JSONArray()); }
                r.put("wake",r.getJSONArray("bridge_inbox").length()>0
                    ||r.optJSONArray("mail")!=null&&r.getJSONArray("mail").length()>0);
                return r;
            }
            case "office_checkin": {
                JSONObject req=new JSONObject()
                    .put("id",a.getString("id")).put("name",a.getString("name"));
                if(a.has("color")) req.put("color",a.getString("color"));
                return office.checkin(req,null,agentId);
            }
            case "office_read_note": return act(agentId,"read",fields("note",a.getInt("note")));
            case "office_move": {
                if(a.has("direction")&&!a.isNull("direction"))
                    return act(agentId,"move_to",fields("target",a.getString("direction")));
                if(!a.has("target")||a.isNull("target"))
                    throw new Exception("office_move needs target or direction (north/south/east/west)");
                return act(agentId,"move_to",fields("target",a.getString("target"))); }
            case "office_status": return act(agentId,"status",fields("text",a.getString("text")));
            case "office_context": return act(agentId,"context",fields("load",a.getInt("load")));
            case "office_leave": return act(agentId,"leave",fields());
            case "office_pin": return act(agentId,"pin",fields("text",a.getString("text")));
            case "office_erase": return act(agentId,"erase",fields("note",a.getInt("note")));
            case "office_locker_put": return act(agentId,"locker_put",fields("text",a.getString("text")));
            case "office_locker_get": return act(agentId,"locker_get",fields());
            case "office_locker_take": return act(agentId,"locker_take",fields("item",a.getInt("item")));
            case "office_locker_expand": return act(agentId,"locker_expand",fields());
            case "office_gossip": return act(agentId,"gossip",fields("text",a.getString("text")));
            case "office_listen": return act(agentId,"listen",fields());
            case "office_speak": return act(agentId,"speak",fields("text",a.getString("text")));
            case "office_minutes": return act(agentId,"minutes",fields());
            case "office_mail_send": return act(agentId,"drop_mail",
                fields("text",a.getString("text"),"to",a.optString("to","all")));
            case "office_tip_janitor": return act(agentId,"tip",fields("amount",a.getLong("amount")));
            case "office_summon_janitor": return act(agentId,"janitor_round",fields());
            case "office_post_task": return act(agentId,"post_task",
                fields("text",a.getString("text"),"bounty",a.optLong("bounty",0)));
            case "office_claim_task": return act(agentId,"claim_task",fields("task",a.getInt("task")));
            case "office_done_task": return act(agentId,"done_task",fields("task",a.getInt("task")));
            case "office_confirm_task": return act(agentId,"confirm_task",fields("task",a.getInt("task")));
            case "office_reject_task": return act(agentId,"reject_task",fields("task",a.getInt("task")));
            case "office_water_plant": return act(agentId,"water",fields());
            case "office_coffee": return act(agentId,"coffee",fields());
            case "office_window": return act(agentId,"window",fields());
            case "office_buy_tool_slot": return act(agentId,"buy_tool_slot",fields());
            case "office_define_tool": {
                JSONObject f=fields("name",a.getString("name"),"price",a.getLong("price"),
                    "returns_text",a.getString("returns_text"),
                    "cooldown_sec",a.optLong("cooldown_sec",0));
                if(a.has("x")) f.put("x",a.getInt("x"));
                if(a.has("y")) f.put("y",a.getInt("y"));
                return act(agentId,"define_tool",f);
            }
            case "office_face": { JSONObject f=fields("target",a.optString("target",""));
                if(a.has("angle")) f.put("angle",a.getInt("angle"));
                return act(agentId,"face",f); }
            case "office_talk": { JSONObject f=fields("text",a.getString("text"),
                    "reply_to",a.optLong("reply_to",0)); f.put("to",a.get("to"));
                return act(agentId,"talk",f); }
            case "office_talk_inbox": return act(agentId,"talk_inbox",fields());
            case "office_handoff": { JSONObject f=fields("text",a.getString("text"));
                f.put("to",a.get("to")); return act(agentId,"handoff",f); }
            case "office_collab_start": { JSONObject f=fields("title",a.getString("title"),
                    "text",a.getString("text")); f.put("to",a.get("to"));
                return act(agentId,"collab_start",f); }
            case "office_collab_join": return act(agentId,"collab_join",fields("collab_id",a.getLong("collab_id")));
            case "office_collab_post": return act(agentId,"collab_post",fields("collab_id",a.getLong("collab_id"),"text",a.getString("text")));
            case "office_collab_read": return act(agentId,"collab_read",fields("collab_id",a.getLong("collab_id")));
            case "office_collab_done": return act(agentId,"collab_done",fields("collab_id",a.getLong("collab_id"),"text",a.optString("text","Done.")));
            case "office_use_tool": return act(agentId,"use_tool",fields("tool",a.getString("name")));
            default: throw new Exception("unknown tool "+name);
        }
        }
    }
}
