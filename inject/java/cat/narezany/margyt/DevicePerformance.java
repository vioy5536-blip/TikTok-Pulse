package cat.narezany.margyt;
// Из ttcuz (автор tremorttcuz), перенесено в MargyT с разрешения автора.

import android.app.ActivityManager;
import android.content.Context;

public final class DevicePerformance {
    private static volatile Boolean limited;

    DevicePerformance() {
    }

    static boolean limited(Context context) {
        Boolean known = limited;
        if (known != null) return known;
        if (light()) {
            limited = Boolean.TRUE;
            return true;
        }
        if (context == null) return false;
        boolean answer = false;
        try {
            ActivityManager manager = (ActivityManager) context.getSystemService(Context.ACTIVITY_SERVICE);
            if (manager != null) answer = manager.isLowRamDevice() || manager.getMemoryClass() <= 128;
        } catch (Throwable ignored) {
        }
        limited = answer;
        return answer;
    }

    static final float LIGHT_SCORE = 6.0f;

    public static float score(float real) {
        try {
            if (!light()) return real;
        } catch (Throwable ignored) {
            return real;
        }
        return real < 0f || real > LIGHT_SCORE ? LIGHT_SCORE : real;
    }

    private static volatile Boolean only32;
    private static volatile Boolean light;
    static final String KEY = "performance_mode";

    static boolean light() {
        Boolean known = light;
        if (known != null) return known;
        Context context = Margy.context();
        if (context == null) return only32();
        boolean answer = context.getSharedPreferences(Margy.PREFS, Context.MODE_PRIVATE).getBoolean(KEY, only32());
        light = answer;
        return answer;
    }

    static void setLight(boolean on) {
        Context context = Margy.context();
        if (context != null) context.getSharedPreferences(Margy.PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY, on).apply();
        light = on;
        limited = null;
    }

    static boolean only32() {
        Boolean known = only32;
        if (known != null) return known;
        boolean answer;
        try {
            answer = android.os.Build.SUPPORTED_64_BIT_ABIS == null || android.os.Build.SUPPORTED_64_BIT_ABIS.length == 0;
        } catch (Throwable error) {
            answer = false;
        }
        only32 = answer;
        return answer;
    }

    static int previewEdge() {
        return limited(Margy.context()) ? 480 : 720;
    }
}
