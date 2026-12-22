package dev.jacobcdsmith.scrappyoffice;
import org.json.*;
import java.io.File;
import java.nio.file.Files;

/** Plain-main tests: sensory packet, reach gating, felt refusal, wake.
 *  javac -cp <android.jar> -d /tmp/classes $(find src -name '*.java') tests/SensoryGateTest.java
 *  java -cp /tmp/classes:<android.jar> dev.jacobcdsmith.scrappyoffice.SensoryGateTest */
public class SensoryGateTest {
    static void check(boolean ok,String n){ if(!ok){System.out.println("FAIL: "+n);System.exit(1);} System.out.println("ok: "+n); }
    public static void main(String[] args) throws Exception {
        check(Office.relCue(10,5,12,5).equals("2E"),"relCue 2E");
        check(Office.relCue(10,5,7,4).equals("3W1N"),"relCue 3W1N");
        check(Office.relCue(5,5,5,5).equals("here"),"relCue here");
        check(Office.isGated("office_pin")&&Office.isGated("office_locker_get")
            &&!Office.isGated("office_move")&&!Office.isGated("office_coffee")
            &&!Office.isGated("office_talk"),"gated classification body vs furniture");

        File dir=Files.createTempDirectory("office-test").toFile();
        Office o=new Office(dir);
        Mcp mcp=new Mcp(o);
        // muse starts (6,5): far from wall (12,1), locker (14,12), board (19,5)
        JSONObject sense=o.sense("muse");
        System.out.println("sensory:\n"+sense.getString("sensory"));
        check(sense.getInt("sensory_tokens_est")<=60,"packet <=60 est tokens ("+sense.getInt("sensory_tokens_est")+")");
        check(sense.getString("sensory").contains("memory_wall ("),"relative cue in packet");
        JSONObject again=o.sense("muse");
        check(again.getBoolean("unchanged")&&again.getString("sensory").equals("Same quiet room."),
            "unchanged felt delta");
        check(!again.getBoolean("wake"),"empty wake:false");

        // tools/list filtered far vs at wall
        JSONObject list=mcp.handle("muse",new JSONObject(
            "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/list\"}"));
        JSONArray tools=list.getJSONObject("result").getJSONArray("tools");
        boolean hasPin=false,hasMove=false,hasSense=false,hasLocker=false;
        for(int i=0;i<tools.length();i++){ String n=tools.getJSONObject(i).getString("name");
            if(n.equals("office_pin"))hasPin=true; if(n.equals("office_move"))hasMove=true;
            if(n.equals("office_sense"))hasSense=true; if(n.equals("office_locker_get"))hasLocker=true; }
        System.out.println("tools far: "+tools.length()+" of "+Mcp.TOOLS.length);
        check(!hasPin&&!hasLocker&&hasMove&&hasSense,"far: furniture hidden, body verbs loaded");
        int farCount=tools.length(), farChars=tools.toString().length();

        // enforcement: calling hidden tool far -> felt refusal, no charge
        long bal=o.agents.get("muse").tokens;
        String refusal="";
        try{ mcp.callTool("muse","office_pin",new JSONObject().put("text","hi")); }
        catch(Exception e){ refusal=e.getMessage(); }
        check(refusal.startsWith("too far: memory_wall ("),"felt refusal: "+refusal);
        check(o.agents.get("muse").tokens==bal,"refusal charged nothing");

        // walk to wall: pin appears, delta bundled
        JSONObject mv=mcp.callTool("muse","office_move",
            new JSONObject().put("target","memory_wall"));
        check(mv.has("delta")&&mv.getJSONObject("delta").has("sensory"),"act delta bundled");
        check(mv.getJSONObject("delta").getJSONArray("reachable_tools").toString()
            .contains("office_pin"),"delta reachable_tools includes pin at wall");
        list=mcp.handle("muse",new JSONObject(
            "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/list\"}"));
        tools=list.getJSONObject("result").getJSONArray("tools");
        hasPin=false; for(int i=0;i<tools.length();i++)
            if(tools.getJSONObject(i).getString("name").equals("office_pin"))hasPin=true;
        check(hasPin,"at wall: pin schema exposed");
        System.out.println("tools at wall: "+tools.length()+" schema chars far="+farChars
            +" all="+Mcp.TOOLS.length);
        JSONObject pin=mcp.callTool("muse","office_pin",
            new JSONObject().put("text","sensory test note"));
        check(pin.getBoolean("ok"),"pin works in reach");

        // empty talk poll free + wake false; inbox poll no presence fake
        bal=o.agents.get("muse").tokens;
        JSONObject ti=mcp.callTool("muse","office_talk_inbox",new JSONObject());
        check(ti.getLong("cost")==0&&!ti.getBoolean("wake")
            &&o.agents.get("muse").tokens==bal,"empty talk poll free, wake:false");
        o.agents.get("chat").lastSeen=System.currentTimeMillis()-3600000;
        JSONObject ib=o.drainInbox("chat");
        check(!ib.getBoolean("wake")&&System.currentTimeMillis()-o.agents.get("chat").lastSeen>3500000,
            "empty inbox poll does not fake presence");

        // compact look = sense packet, far smaller than full look
        JSONObject compact=mcp.callTool("muse","office_look",
            new JSONObject().put("compact",true));
        JSONObject full=o.look("muse");
        System.out.println("compact chars="+compact.toString().length()
            +" full look chars="+full.toString().length()
            +" full sensory_tokens_est="+full.getInt("sensory_tokens_est"));
        check(compact.toString().length()<full.toString().length()/3,"compact << full look");
        check(full.has("sensory"),"full look carries sensory field (backward compatible)");

        // safeguards: ?tools=all full list far away, enforcement stays
        o.agents.get("muse").x=6; o.agents.get("muse").y=5; // back to desk, far
        JSONObject allList=mcp.handle("muse",new JSONObject(
            "{\"jsonrpc\":\"2.0\",\"id\":3,\"method\":\"tools/list\"}"),true);
        JSONArray allTools=allList.getJSONObject("result").getJSONArray("tools");
        check(allTools.length()==Mcp.TOOLS.length
            &&allList.getJSONObject("result").getString("tools_mode").equals("all"),
            "tools=all returns full "+Mcp.TOOLS.length+" far from furniture");
        bal=o.agents.get("muse").tokens; refusal="";
        try{ mcp.callTool("muse","office_pin",new JSONObject().put("text","hi")); }
        catch(Exception e){ refusal=e.getMessage(); }
        check(refusal.startsWith("too far:")&&o.agents.get("muse").tokens==bal,
            "all-mode enforcement unchanged, refusal uncharged");

        // safeguards: explicit nudge wakes through unchanged/wake:false
        o.sense("chat"); JSONObject quiet=o.sense("chat");
        check(quiet.getBoolean("unchanged")&&!quiet.getBoolean("wake"),
            "quiet room wake:false before nudge");
        o.postInbox(new JSONObject().put("to","chat").put("from","jacob")
            .put("text","wake up").put("nudge",true));
        JSONObject nudged=o.sense("chat");
        check(nudged.getBoolean("wake")&&nudged.getBoolean("nudge"),
            "nudge wakes despite unchanged packet");
        JSONObject drained=o.drainInbox("chat");
        check(drained.getBoolean("wake")&&drained.getBoolean("nudge")
            &&drained.getJSONArray("messages").getJSONObject(0).getBoolean("nudge"),
            "drain carries nudge flag + wake");
        // guardrail 1: 1-step recovery cue, larger axis wins, tie horizontal
        check(Office.nextStepDir(6,5,12,1).equals("east"),"cue larger axis east (6E4N)");
        check(Office.nextStepDir(6,5,7,1).equals("north"),"cue larger axis north");
        check(Office.nextStepDir(6,5,6,9).equals("south"),"cue south");
        check(Office.nextStepDir(6,5,1,6).equals("west"),"cue west");
        check(Office.nextStepDir(0,0,3,3).equals("east"),"cue tie -> east (deterministic)");
        check(Office.nextStepDir(0,0,-3,3).equals("west"),"cue tie -> west (deterministic)");
        check(Office.nextStepDir(4,4,4,4).equals(""),"cue here -> empty");
        o.agents.get("muse").x=6; o.agents.get("muse").y=5;
        refusal="";
        try{ mcp.callTool("muse","office_pin",new JSONObject().put("text","hi")); }
        catch(Exception e){ refusal=e.getMessage(); }
        check(refusal.equals("too far: memory_wall (6E4N) - try move east"),
            "gate refusal exact recovery cue: "+refusal);
        // act path refusal carries same cue (locker far)
        refusal="";
        try{ mcp.callTool("muse","office_locker_get",new JSONObject()); }
        catch(Exception e){ refusal=e.getMessage(); }
        check(refusal.startsWith("too far: locker_muse (")&&refusal.contains(" - try move "),
            "locker refusal recovery cue: "+refusal);

        // guardrail 3: static NSEW enum in office_move schema, no name enum
        String moveSchema="";
        for(String[] t:Mcp.TOOLS) if(t[0].equals("office_move")) moveSchema=t[2];
        check(moveSchema.contains("\"enum\": [\"north\", \"south\", \"east\", \"west\"]"),
            "office_move static direction enum present");
        check(!moveSchema.contains("kai")&&!moveSchema.contains("muse\""),
            "no dynamic agent-name enum in schema (cache-stable)");
        // cue is executable: direction step + direction-as-target step
        JSONObject step=mcp.callTool("muse","office_move",
            new JSONObject().put("direction","east"));
        check(step.getInt("x")==7&&step.getInt("y")==5,"move direction east steps 1 tile");
        step=mcp.callTool("muse","office_move",new JSONObject().put("target","west"));
        check(step.getInt("x")==6&&step.getInt("y")==5,"move target west steps back");

        // guardrail 3: fuzzy recipient names (Qwen3 copied "Kai (2E)" verbatim)
        o.agents.put("kai",new Office.Agent("kai","Kai",0,8,5));
        check("kai".equals(o.resolveResident("Kai (2E)")),"fuzzy Kai (2E) -> kai");
        check("kai".equals(o.resolveResident("  KAI. ")),"fuzzy case/punct -> kai");
        check("kai".equals(o.resolveResident("Kai 2E")),"fuzzy bare cue suffix -> kai");
        JSONObject talk=mcp.callTool("muse","office_talk",
            new JSONObject().put("to","Kai (2E)").put("text","hi kai"));
        check(talk.getJSONObject("talk").getJSONArray("to").getString(0).equals("kai"),
            "talk to 'Kai (2E)' delivered to kai");
        refusal="";
        try{ mcp.callTool("muse","office_talk",
            new JSONObject().put("to","Zorp (9W)").put("text","hi")); }
        catch(Exception e){ refusal=e.getMessage(); }
        check(refusal.startsWith("unknown recipient Zorp (9W) - nearby: ")
            &&refusal.contains("kai"),"no-match refusal names valid nearby: "+refusal);
        o.agents.put("kai2",new Office.Agent("kai2","Kai",0,9,5));
        check(o.resolveResident("Kai")==null,"ambiguous name -> no match");
        o.agents.remove("kai2");
        System.out.println("ALL TESTS PASSED");
        System.exit(0);
    }
}
