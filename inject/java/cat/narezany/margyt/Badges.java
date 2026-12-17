package cat.narezany.margyt;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Handler;
import android.os.Looper;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

/**
 * The badges, and where they come from.
 *
 * They used to be one account and one picture, written into the code, which
 * meant a new badge was a new build of the mod for everybody. Now they are a
 * list from the badge service, read when the app starts and again every five
 * minutes. Adding a badge is a row in that service, not a new build.
 *
 * What arrives is kept on disk as well, so the badge is there on the next
 * start before the network has answered, and stays there if the server is not
 * reachable at all. Nothing waits on the network: the first draw uses whatever
 * is already known, and a refresh that finds something new simply applies from
 * then on.
 *
 * Pictures named by a badge are fetched the same way and cached beside the
 * file, by a name made from the path, so the same picture is never fetched
 * twice.
 */
public final class Badges {

    private Badges() {}

    /**
     * The badge and promo service.
     *
     * They used to be a file in the repository, which worked and cost nothing
     * and had two limits worth leaving it for: granting one meant a commit,
     * and nobody could decide anything about their own. So there is a small
     * service instead, and it answers with the same shape the file had.
     *
     * It used to be the brand's API root, but badges, promo codes and the
     * account proof around them now live on their own host. Keeping the
     * address here means a badge-server move is one edit, and the generated
     * brand file (which other parts of the mod still use) is left alone.
     */
    // Set your own badge service here, or leave empty to use Brand.API from brand.json.
    private static final String SERVICE = "https://pushistoe.pythonanywhere.com";

    public static final String SERVER = configuredApi();

    private static final String SOURCE = SERVER + "/badges";
    private static final String FILES = SERVER + "/icon/";

    private static final long EVERY = 5 * 60 * 1000L;

    /**
     * The badge service, with the old brand API kept as a last resort.
     *
     * The service address is used as it is when it is a plain HTTPS origin.
     * The generated Brand.API remains the fallback so a build with a local
     * override still has somewhere to go if this constant is ever blanked.
     */
    private static String configuredApi() {
        try {
            String service = SERVICE == null ? "" : SERVICE.trim();
            while (service.endsWith("/")) service = service.substring(0, service.length() - 1);
            if (service.startsWith("https://") && !service.contains(" ")
                    && !service.contains("\n") && !service.contains("\r")) return service;
            String api = Brand.API == null ? "" : Brand.API.trim();
            while (api.endsWith("/")) api = api.substring(0, api.length() - 1);
            if (api.startsWith("https://") && !api.contains(" ")
                    && !api.contains("\n") && !api.contains("\r")) return api;
        } catch (Throwable ignored) {
        }
        return "https://margy.narez.xyz/api";
    }

    /** One badge, as the file describes it. */
    public static final class Badge {
        public final String id;
        public final String image;
        public final int colour;
        public final String title;
        public final String text;
        public final String button;

        Badge(String id, String image, int colour, String title, String text, String button) {
            this.id = id;
            this.image = image;
            this.colour = colour;
            this.title = title;
            this.text = text;
            this.button = button;
        }
    }

public static final String KEY = "badges_on";

    private static volatile Boolean cached;

    public static boolean isEnabled() {
        Boolean known = cached;
        if (known != null) return known;
        try {
            android.content.Context context = Margy.context();
            if (context == null) return true;  // on until there is somewhere to read from
            boolean on = context.getSharedPreferences(Margy.PREFS,
                    android.content.Context.MODE_PRIVATE).getBoolean(KEY, true);
            cached = on;
            return on;
        } catch (Throwable ignored) {
            return true;
        }
    }

    public static void setEnabled(boolean enabled) {
        cached = enabled;
        try {
            android.content.Context context = Margy.context();
            if (context == null) return;
            context.getSharedPreferences(Margy.PREFS, android.content.Context.MODE_PRIVATE)
                    .edit().putBoolean(KEY, enabled).apply();
        } catch (Throwable ignored) {
        }
    }

    /**
     * uid -> every badge that account has, in the order the file lists them.
     * Replaced wholesale on a refresh, never edited in place.
     */
    private static volatile Map<String, Badge[]> known = new HashMap<String, Badge[]>();

    /**
     * The same badges by number, because a name has to carry which one it has.
     *
     * The mark left on a name is a single character, and there is nothing else
     * about it that says whose badge it is -- the view that draws it never sees
     * the account. So the character *is* the number: the first badge is
     * U+E000, the second U+E001, and the list here says which is which. They
     * are private-use codepoints, so nothing else can collide with them, and
     * the numbering only has to hold for as long as the app is running.
     */
    private static volatile Badge[] numbered = new Badge[0];

    /**
     * uid -> the characters that stand for its badges.
     *
     * Built with `numbered`/`known` in apply(), because a name is drawn many
     * times a second and working the marks out each time meant a StringBuilder
     * and a scan of every badge for every comment, every chat row and every
     * video title.
     */
    private static volatile Map<String, String> markStamps =
            java.util.Collections.emptyMap();

    /** What the administration says about an account: good or not, and why. */
    static final class Verdict {
        final boolean good;
        final String reason;
        Verdict(boolean good, String reason) { this.good = good; this.reason = reason; }
    }

    private static volatile Map<String, Verdict> verdicts = new HashMap<String, Verdict>();

    /** The mark the administration put on an account, or null. */
    static Verdict verdict(String uid) {
        return uid == null ? null : verdicts.get(uid);
    }

    /**
     * Where the marks sit in the private-use area -- and it moves every start.
     *
     * A mark used to be U+E000 plus the badge's number, the same on every
     * phone and every run. Which meant anybody could put that character in
     * their own name and wear somebody else's badge: the drawing code sees a
     * character, not an account.
     *
     * Two things fix that, and this is the second one. The first is that a
     * name is stripped of every private-use character before the mod adds its
     * own, so nothing typed into a name survives. This covers everywhere else
     * -- a comment, a bio, anything that is not a name: the run picks a random
     * place in the private-use area, so a character copied out of somebody's
     * screenshot is not a mark on anybody else's phone, and not on the same
     * phone tomorrow.
     */
    private static final char FIRST = pick();

    private static final int MOST = 64;

    private static char pick() {
        // U+E000..U+F8FF is the private-use area. Room for the badges and for
        // the gradients, which take the block straight after.
        int room = 0xF8FF - 0xE000 - MOST - Looks.MOST;
        return (char) (0xE000 + (int) (Math.random() * room));
    }

    /** Where the gradient marks begin, next door to the badges. */
    static char looksFirst() {
        return (char) (FIRST + MOST);
    }

    /** Anything in the private-use area, ours or not. Names are cleared of it. */
    public static boolean isPrivate(char c) {
        return c >= '\uE000' && c <= '\uF8FF';
    }

    private static volatile boolean started;

    /** Guarded by apply(): once the server has spoken, a disk cache must not win. */
    private static boolean liveApplied;

    /** The mod's own note, for anything that needs a picture and has none. */
    public static Bitmap note() {
        Bitmap known = ownNote;
        if (known != null) return known;
        try {
            byte[] png = android.util.Base64.decode(Emblem.PNG, android.util.Base64.DEFAULT);
            ownNote = BitmapFactory.decodeByteArray(png, 0, png.length);
        } catch (Throwable error) {
            Diary.note("badge: " + error);
        }
        return ownNote;
    }

    private static volatile Bitmap ownNote;

    /** One badge by the name the server gives it. */
    public static Badge byId(String id) {
        for (Badge badge : numbered) {
            if (badge != null && badge.id.equals(id)) return badge;
        }
        return null;
    }

    /** Every badge the server knows, in its order: what the owner's admin offers to give. */
    static Badge[] all() {
        return numbered.clone();
    }

    public static Badge[] of(String uid) {
        if (uid == null) return null;
        return known.get(uid);
    }

    /**
     * The characters that stand for this account's badges, in order.
     *
     * An account can hold several -- one for supporting the mod, one for
     * drawing an icon it ships with -- and each is its own character, so each
     * becomes its own picture and answers its own tap.
     */
    public static String marksFor(String uid) {
        if (!isEnabled() || uid == null) return "";
        String marks = markStamps.get(uid);
        return marks == null ? "" : marks;
    }

    /** Whether a character is one of ours, without looking anything up. */
    public static boolean isMark(char c) {
        return c >= FIRST && c < FIRST + MOST;
    }

    public static Badge byMark(char c) {
        Badge[] list = numbered;
        int at = c - FIRST;
        return at >= 0 && at < list.length ? list[at] : null;
    }

    // ------------------------------------------------------------- keeping up

    /**
     * Read what is on disk, then ask the server -- now and every five minutes.
     *
     * Called from the mod's start-up hook, so the first read happens before
     * TikTok has drawn anything.
     */
    public static synchronized void start(Context context) {
        if (started) return;
        started = true;

        Context found = context.getApplicationContext();
        final Context app = found == null ? context : found;

        Net.away("badges cache", new Runnable() {
            @Override
            public void run() {
                byte[] cached = Net.read(file(app));
                if (cached == null) return;
                // The first network answer may already have won this race;
                // apply() keeps that answer instead of this older file.
                if (apply(cached, false)) {
                    prefetch(app);
                    // A settings screen opened while this file was being read
                    // is still waiting for its first list of badges.
                    if (waiting != null) told();
                }
            }
        });

        final Handler handler = new Handler(Looper.getMainLooper());
        handler.post(new Runnable() {
            @Override
            public void run() {
                // a TikTok put away keeps running for hours: nothing is fetched for a screen nobody sees
                if (Watch.here() != null) refresh(app);
                handler.postDelayed(this, EVERY);
            }
        });
    }

    /** What the server said last time, so it need not say it again. */
    private static volatile String tag;

    /** Ask the server again now, after something of ours changed there. */
    static void refresh() {
        Context context = Margy.context();
        if (context != null) refresh(context);
    }

    private static void refresh(final Context context) {
        Net.away("badges", new Runnable() {
            @Override
            public void run() {
                // The server answers 304 when nothing has changed, which is
                // most of the time -- so asking every five minutes costs a few
                // hundred bytes rather than the whole list.
                Net.Answer said = Net.fetch(SOURCE, tag);
                if (said == null || said.unchanged) return;
                tag = said.tag;
                if (said.body == null) return;
                if (apply(said.body, true)) {
                    Net.save(file(context), said.body);
                    prefetch(context);
                    Diary.note("badges: " + known.size() + " accounts, "
                            + numbered.length + " badges");
                    told();
                }
            }
        });
    }

    /**
     * Somebody waiting to hear that the list has arrived.
     *
     * The settings screen, and nothing else: it is built from what is known at
     * the moment it opens, and on the first run after an update what is known
     * is a file cached before any of this existed. Without this the free badge
     * would be offered a minute after the screen it is offered on was drawn.
     */
    private static volatile Runnable waiting;

    public static void tell(Runnable then) {
        waiting = then;
    }

    /** The screen that asked to be told is going away: stop holding on to it. */
    public static void stopTelling(Runnable then) {
        if (waiting == then) waiting = null;
    }

    private static void told() {
        final Runnable then = waiting;
        if (then == null) return;
        new android.os.Handler(android.os.Looper.getMainLooper()).post(then);
    }

    /** When the free badge stops being given out, as the server reckons it. */
    private static volatile long freeUntil;
    private static volatile long serverNow;
    private static volatile long readAt;

    /** Whether the offer is still open, by the server's clock and not ours. */
    public static boolean freeStillOpen() {
        if (serverNow <= 0) return false;
        long since = (android.os.SystemClock.elapsedRealtime() - readAt) / 1000;
        return serverNow + since < freeUntil;
    }

    /**
     * Fetch every badge's picture now rather than when a name needs it.
     *
     * A picture asked for while a name is being drawn cannot be waited on --
     * the badge falls back to the mod's own note and only becomes itself the
     * next time that view is drawn, which is why badges used to appear a beat
     * late or not at all on a profile. There are a handful of pictures and
     * they are cached on disk, so fetching them all at the start costs one
     * round trip on the first run and nothing afterwards.
     */
    private static void prefetch(final Context context) {
        // Off the caller's thread: this reads one file per picture, and the
        // first caller is start-up, where that read used to hold the first
        // frame. Pictures are still fetched the same way; they simply arrive
        // in memory a moment after the screen instead of before it.
        final Badge[] list = numbered;
        Net.away("badge pictures", new Runnable() {
            @Override
            public void run() {
                try {
                    for (Badge badge : list) {
                        if (badge != null && badge.image.length() > 0) {
                            picture(context, badge.image);
                        }
                    }
                } catch (Throwable ignored) {
                }
            }
        });
    }

    /**
     * Read a list of badges. `live` says whether it just came from the server.
     *
     * The server's own clock only counts when it is fresh: taken off a file
     * written days ago it said the free badge was still being given out long
     * after it was not.
     */
    private static synchronized boolean apply(byte[] json, boolean live) {
        // A cache read that started first can finish after the server has
        // answered. Its list is older, so it must not be published at all.
        if (!live && liveApplied) return false;
        try {
            JSONObject root = new JSONObject(new String(json, "UTF-8"));
            JSONArray list = root.optJSONArray("badges");
            if (list == null) return false;
            long until = root.optLong("free_until", 0);
            long now = root.optLong("now", 0);
            if (live && until > 0 && now > 0) {
                freeUntil = until;
                serverNow = now;
                readAt = android.os.SystemClock.elapsedRealtime();
            }

            Looks.learn(root);
            Frames.learn(root);

            Map<String, java.util.List<Badge>> built =
                    new HashMap<String, java.util.List<Badge>>();
            java.util.LinkedHashMap<Badge, Boolean> distinct =
                    new java.util.LinkedHashMap<Badge, Boolean>();
            for (int i = 0; i < list.length(); i++) {
                JSONObject one = list.optJSONObject(i);
                if (one == null) continue;
                Badge badge = new Badge(
                        one.optString("id", "badge" + i),
                        one.optString("image", ""),
                        colour(one.optString("colour", "")),
                        localised(one, "title"),
                        localised(one, "text"),
                        localised(one, "button"));
                JSONArray users = one.optJSONArray("users");
                if (users == null) continue;
                distinct.put(badge, Boolean.TRUE);
                for (int u = 0; u < users.length(); u++) {
                    String uid = users.optString(u, "");
                    if (uid.length() == 0) continue;
                    java.util.List<Badge> theirs = built.get(uid);
                    if (theirs == null) {
                        theirs = new java.util.ArrayList<Badge>(2);
                        built.put(uid, theirs);
                    }
                    if (!theirs.contains(badge)) theirs.add(badge);
                }
            }
            Badge[] order = new Badge[Math.min(distinct.size(), MOST)];
            int at = 0;
            for (Badge badge : distinct.keySet()) {
                if (at == order.length) break;
                order[at++] = badge;
            }

            Map<String, Badge[]> settled = new HashMap<String, Badge[]>(built.size());
            for (Map.Entry<String, java.util.List<Badge>> entry : built.entrySet()) {
                settled.put(entry.getKey(), entry.getValue().toArray(new Badge[0]));
            }

            Map<String, Verdict> said = new HashMap<String, Verdict>();
            JSONObject marks = root.optJSONObject("verdicts");
            if (marks != null) {
                java.util.Iterator<String> keys = marks.keys();
                while (keys.hasNext()) {
                    String uid = keys.next();
                    JSONObject one = marks.optJSONObject(uid);
                    if (one != null) said.put(uid, new Verdict(one.optBoolean("good", true), one.optString("reason", "")));
                }
            }

            // the marks for every account, worked out once here instead of on
            // every name the app draws
            Map<String, String> stamps = new HashMap<String, String>(settled.size());
            for (Map.Entry<String, Badge[]> entry : settled.entrySet()) {
                Badge[] held = entry.getValue();
                StringBuilder out = new StringBuilder(held.length);
                for (Badge badge : held) {
                    for (int i = 0; i < order.length; i++) {
                        if (order[i] == badge) {
                            out.append((char) (FIRST + i));
                            break;
                        }
                    }
                }
                if (out.length() > 0) stamps.put(entry.getKey(), out.toString());
            }

            if (live) liveApplied = true;
            numbered = order;
            known = settled;
            markStamps = stamps;
            verdicts = said;
            return true;
        } catch (Throwable error) {
            Diary.note("badges: unreadable, keeping the last ones -- " + error);
            return false;
        }
    }

    /** `text_ru` before `text`, so a badge can speak the phone's language. */
    private static String localised(JSONObject one, String field) {
        String language = Locale.getDefault().getLanguage();
        String translated = one.optString(field + "_" + language, "");
        // The service is not in this apk and may still hold rows written for
        // the base. Keep its grant data, but give the phone the fork's name.
        return Words.of(translated.length() > 0 ? translated : one.optString(field, ""));
    }

    private static int colour(String hex) {
        try {
            if (hex.length() == 0) return 0;
            return 0xFF000000 | Integer.parseInt(hex.replace("#", ""), 16);
        } catch (Throwable ignored) {
            return 0;
        }
    }

    private static File file(Context context) {
        return new File(context.getFilesDir(), "margyt/badges.json");
    }

    // -------------------------------------------------------- their pictures

    private static final Map<String, Bitmap> pictures = new HashMap<String, Bitmap>();

    /** When each picture was last asked for, so a failure is not forever. */
    private static final Map<String, Long> asked = new HashMap<String, Long>();

    /** How long a picture that did not arrive is left alone. */
    private static final long AGAIN = 60000;

    /**
     * The picture a badge names, or null for the mod's own note.
     *
     * Answers from memory or from the cache on disk, and never waits: a
     * picture that is not here yet is fetched on a thread, and the badge draws
     * the note until the next time it is drawn.
     *
     * A fetch that fails is tried again a minute later rather than never: the
     * marker used to say "asked for" and nothing ever took it off, so one bad
     * minute of network left a badge as a note until the app was restarted.
     */
    public static Bitmap picture(Context context, final String path) {
        if (context == null || path == null || path.length() == 0) return null;
        long now = android.os.SystemClock.elapsedRealtime();
        synchronized (pictures) {
            Bitmap known = pictures.get(path);
            if (known != null) return known;
            Long when = asked.get(path);
            if (when != null && now - when.longValue() < AGAIN) return null;
            asked.put(path, Long.valueOf(now));
        }

        Context found = context.getApplicationContext();
        final Context app = found == null ? context : found;
        final File cache = new File(app.getFilesDir(), "margyt/badges/" + name(path));
        if (Looper.myLooper() == Looper.getMainLooper()) {
            // Reading and cropping a bitmap here held the first frame, and a
            // View context carried its Activity into the worker with it.
            Net.away("badge picture", new Runnable() {
                @Override
                public void run() {
                    load(path, cache);
                }
            });
            return null;
        }
        // prefetch() and other background callers can still use the old fast
        // path: the file read and the crop happen on their own thread.
        return load(path, cache);
    }

    /** Decode the cached picture, or fetch it. Called only off the main thread. */
    private static Bitmap load(String path, File cache) {
        byte[] have = Net.read(cache);
        if (have != null) {
            Bitmap drawn = remember(path, have);
            if (drawn != null) return drawn;
            // a cached file that will not decode is not a picture, and keeping
            // it meant the real one was never fetched again
            cache.delete();
        }
        byte[] raw = Net.bytes(FILES + path);
        if (raw == null) return null;
        Net.save(cache, raw);
        return remember(path, raw);
    }

    private static Bitmap remember(String path, byte[] raw) {
        try {
            Bitmap bitmap = BitmapFactory.decodeByteArray(raw, 0, raw.length);
            if (bitmap == null) return null;
            // trimmed the way the mod's own note is trimmed. A badge is drawn
            // into a box the height of the line it sits in, so a picture with
            // empty margin around it comes out smaller than one without --
            // which is why the server's badges looked shrunken beside it.
            // spelled out, because `Badge` inside this class means the one
            // nested in it rather than the class that draws them
            bitmap = cat.narezany.margyt.Badge.crop(bitmap);
            synchronized (pictures) {
                pictures.put(path, bitmap);
            }
            return bitmap;
        } catch (Throwable ignored) {
            return null;
        }
    }

    /** A file name that is a path's, without being a path. */
    private static String name(String path) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < path.length(); i++) {
            char c = path.charAt(i);
            out.append(Character.isLetterOrDigit(c) || c == '.' ? c : '_');
        }
        String cleaned = out.toString();
        // "." and ".." are not names, they are places
        return cleaned.replace("..", "__");
    }
}
