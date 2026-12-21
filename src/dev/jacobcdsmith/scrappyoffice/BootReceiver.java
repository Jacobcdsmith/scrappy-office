package dev.jacobcdsmith.scrappyoffice;
import android.content.*;
import android.os.Build;
public class BootReceiver extends BroadcastReceiver {
    public void onReceive(Context ctx, Intent i){
        Intent s=new Intent(ctx,OfficeService.class);
        if (Build.VERSION.SDK_INT>=26) ctx.startForegroundService(s); else ctx.startService(s);
    }
}
