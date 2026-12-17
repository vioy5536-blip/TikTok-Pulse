package cat.narezany.margyt;

import android.app.Activity;
import android.content.Context;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import java.lang.ref.WeakReference;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;

/**
 * Where a video was left, and a moment to go back to it.
 *
 * The position is heard from the player's own progress events -- no polling,
 * and nothing that depends on the glass design being on. What is kept is a
 * small map in memory, at most two hundred videos, oldest gone first: a video
 * watched past two seconds and not within a second of its end is worth
 * returning to. Swipe to another video and the old one is written down; swipe
 * back and a small chip says the time it was left at, for five seconds. A new
 * swipe takes the chip away and starts the five seconds again.
 *
 * Nothing is written to disk and nothing is sent anywhere. Leaving the screen,
 * changing account or switching the setting off clears it all. An ordinary
 * in-screen pause does not save anything, so no chip appears after it.
 */
public final class ResumeWatch {

    private ResumeWatch() {}

    public static final String KEY = "player_resume";

    /** Worth keeping only after this much was watched (two seconds). */
    private static final long AFTER = 2000L;
    /** ...and not this close to the end, which is a video finished, not left. */
    private static final long BEFORE_END = 1000L;
    private static final long SHOWN = 5000L;
    private static final int MOST = 200;
    private static final long DURATION_EVERY = 2000L;

    private static final LinkedHashMap<String, Long> positions =
            new LinkedHashMap<String, Long>(64, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, Long> eldest) {
                    return size() > MOST;
                }
            };

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final String TAG = "margyt-resume-chip";

    private static String aid = "";
    private static long position = -1L, duration = -1L, durationRead;
    private static Runnable hide;
    private static WeakReference<TextView> chip = new WeakReference<>(null);
    /** Playback is actually running: the chip is only ever shown into a playing video. */
    private static boolean playing;
    /** The video the showing chip belongs to, so a late pause of the previous one cannot hide it. */
    private static String chipId;

    // ------------------------------------------------------------ the setting

    public static boolean enabled() {
        try {
            Context context = Margy.context();
            return context == null || AccountAppearance.prefs(context).getBoolean(KEY, true);
        } catch (Throwable ignored) {
            return true;
        }
    }

    public static void set(boolean on) {
        try {
            Context context = Margy.context();
            if (context != null) AccountAppearance.prefs(context).edit().putBoolean(KEY, on).apply();
        } catch (Throwable ignored) {
        }
        if (!on) {
            synchronized (positions) {
                positions.clear();
            }
            cancel();
        }
    }

    // ------------------------------------------------------------ hearing it

    /** A progress event: the position of the video playing, as TikTok reports it. */
    public static void progress(Object controller, String id, long time) {
        if (id == null || id.length() == 0 || time < 0) return;
        if (Looper.myLooper() != Looper.getMainLooper()) {
            MAIN.post(() -> progress(controller, id, time));
            return;
        }
        if (!enabled()) return;
        if (!id.equals(aid)) {
            switchTo(id);
        }
        position = time;
        long now = SystemClock.uptimeMillis();
        if (duration <= 0 || now - durationRead >= DURATION_EVERY) {
            durationRead = now;
            duration = length();
        }
        // a video run to its end is not one to return to
        if (duration > 0 && time >= duration - BEFORE_END) {
            synchronized (positions) {
                positions.remove(id);
            }
        }
    }

    /** Playback resumed: the same video, or another one. */
    public static void resumed(Object controller, String id) {
        if (id == null || id.length() == 0) return;
        if (Looper.myLooper() != Looper.getMainLooper()) {
            MAIN.post(() -> resumed(controller, id));
            return;
        }
        if (!enabled()) return;
        playing = true;
        if (!id.equals(aid)) {
            switchTo(id);
            position = PlayerTools.position(PlayerTools.manager());
            duration = length();
            durationRead = SystemClock.uptimeMillis();
            return;
        }
        Long kept = kept(id);
        if (kept != null) offer(id, kept);
    }

    /** Playback paused or stopped: an ordinary in-screen pause does not save the
     * position -- only leaving the video (swipe or screen away) does, so no
     * continue chip can reappear after a plain pause/resume of the same video. */
    public static void paused(Object controller, String id) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            MAIN.post(() -> paused(controller, id));
            return;
        }
        if (id != null && id.equals(aid)) {
            playing = false;
            // a paused video has no chip on it: take any showing chip of this video away
            if (id.equals(chipId)) cancel();
        }
    }

    /** The screen went away: write down what was playing and take the chip off. */
    public static void left() {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            MAIN.post(ResumeWatch::left);
            return;
        }
        playing = false;
        keep(aid, position, duration);
        cancel();
    }

    public static void accountChanged() {
        synchronized (positions) {
            positions.clear();
        }
        aid = "";
        position = -1L;
        duration = -1L;
        playing = false;
        cancel();
    }

    /** Сброс показанного чипа при переключении стиля оформления. */
    public static void styleChanged() {
        cancel();
    }

    private static void switchTo(String id) {
        keep(aid, position, duration);
        aid = id;
        position = -1L;
        duration = -1L;
        durationRead = 0L;
        // a new swipe is a new five seconds, or none at all
        cancel();
        Long kept = kept(id);
        if (kept != null) offer(id, kept);
    }

    private static Long kept(String id) {
        if (id == null || id.length() == 0) return null;
        synchronized (positions) {
            return positions.get(id);
        }
    }

    private static void keep(String id, long at, long length) {
        if (id == null || id.length() == 0 || at <= AFTER) return;
        synchronized (positions) {
            if (length > 0 && at >= length - BEFORE_END) positions.remove(id);
            else positions.put(id, at);
        }
    }

    private static long length() {
        try {
            Object manager = PlayerTools.manager();
            return manager == null ? -1L : PlayerTools.duration(manager);
        } catch (Throwable ignored) {
            return -1L;
        }
    }

    // ------------------------------------------------------------ the chip

    private static void offer(final String id, final long at) {
        if (!enabled() || !playing || chip.get() != null) return;
        Activity activity = Watch.here();
        if (activity == null || activity.isFinishing()) return;
        if (!"com.ss.android.ugc.aweme.main.MainActivity".equals(activity.getClass().getName())) return;
        final ViewGroup decor = (ViewGroup) activity.getWindow().getDecorView();
        View old = decor.findViewWithTag(TAG);
        if (old != null) decor.removeView(old);
        // the chip is about to be shown: consume the pending resume so it cannot
        // reappear on a later ordinary pause/resume of this same video
        synchronized (positions) {
            positions.remove(id);
        }

        final Skin skin = Skin.remembered(activity);
        final UiStyle style = Design.style();
        float unit = activity.getResources().getDisplayMetrics().density;
        final TextView pill = new TextView(activity);
        pill.setTag(TAG);
        pill.setText(Text.RESUME_CHIP + " · " + clock(at));
        // текст непрозрачный, чтобы оставаться читаемым поверх любого кадра видео
        pill.setTextColor(0xFF000000 | (skin.text & 0xFFFFFF));
        pill.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
        pill.setPadding(Math.round(16 * unit), Math.round(9 * unit), Math.round(16 * unit), Math.round(9 * unit));
        // радиус углов — от стиля, одинаково для всех режимов
        float radius = style.card * unit;
        // базовый цвет карты с замером экрана, прозрачность под материал стиля
        int base = skin.card & 0xFFFFFF;
        int alpha;
        if (Design.glass()) alpha = 0x38;          // liquid glass: преимущественно прозрачный
        else if (Design.fluent()) alpha = 0x99;    // fluent: акрил, притінений
        else alpha = 0xF0;                          // md3: сплошная карточка
        GradientDrawable ground = new GradientDrawable();
        ground.setColor(alpha << 24 | base);
        ground.setCornerRadius(radius);
        // обводка: стеклу — тонкий светлый блик, фленту — мягкая границя, md3 — акцентный край
        int strokeColour;
        float strokeWidth;
        if (Design.glass()) {
            strokeColour = 0x4DFFFFFF;
            strokeWidth = Math.max(1f, unit * 0.5f);
        } else if (Design.fluent()) {
            strokeColour = 0x3A000000 | (Accent.colour() & 0x00FFFFFF);
            strokeWidth = Math.max(1f, unit);
        } else {
            strokeColour = 0x66000000 | (Accent.colour() & 0x00FFFFFF);
            strokeWidth = Math.max(1f, Math.round(unit));
        }
        ground.setStroke(Math.round(strokeWidth), strokeColour);
        // стилевая поверхность: стекло над видео, акрил во Fluent, сплошной градиент для остальных
        pill.setBackground(new Design.Surface(pill, ground));
        Fonts.apply(pill);
        pill.setOnClickListener(v -> {
            cancel();
            Object manager = PlayerTools.manager();
            if (manager != null && id.equals(PlayerTools.aid())) {
                PlayerTools.seekTo(manager, at, PlayerTools.duration(manager));
            }
            synchronized (positions) {
                positions.remove(id);
            }
        });
        FrameLayout.LayoutParams place = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        place.bottomMargin = Math.round(150 * unit);
        decor.addView(pill, place);
        pill.setAlpha(0f);
        pill.animate().alpha(1f).setDuration(160).start();
        chip = new WeakReference<>(pill);
        chipId = id;
        hide = () -> {
            TextView shown = chip.get();
            chip = new WeakReference<>(null);
            chipId = null;
            hide = null;
            if (shown == null) return;
            shown.animate().alpha(0f).setDuration(200)
                    .withEndAction(() -> {
                        ViewGroup parent = shown.getParent() instanceof ViewGroup ? (ViewGroup) shown.getParent() : null;
                        if (parent != null) parent.removeView(shown);
                    }).start();
        };
        MAIN.postDelayed(hide, SHOWN);
    }

    private static void cancel() {
        if (hide != null) MAIN.removeCallbacks(hide);
        hide = null;
        chipId = null;
        TextView shown = chip.get();
        chip = new WeakReference<>(null);
        if (shown == null) return;
        ViewGroup parent = shown.getParent() instanceof ViewGroup ? (ViewGroup) shown.getParent() : null;
        if (parent != null) parent.removeView(shown);
    }

    private static String clock(long millis) {
        long total = Math.max(0L, millis) / 1000L;
        long hours = total / 3600L, minutes = (total % 3600L) / 60L, seconds = total % 60L;
        return hours > 0
                ? String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, seconds)
                : String.format(Locale.ROOT, "%d:%02d", minutes, seconds);
    }
}
