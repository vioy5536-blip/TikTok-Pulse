package cat.narezany.margyt;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.Drawable;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.view.ViewGroup;
import android.widget.ImageView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Proxy;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.WeakHashMap;

/**
 * The streak pet in chats, worn as one of the mod's own manuls.
 *
 * TikTok draws the pet itself; nothing here is laid over the screen. What is
 * done is small: where a row or a conversation already has the pet's picture,
 * that picture is swapped for the chosen manul, and swapped back when the row
 * is bound to somebody else or the mode goes back to standard. The state lives
 * on the row as a tag, so a recycled cell is noticed at once -- the native bind
 * puts its own drawable back, the tag no longer matches, and the pet is worn
 * again on the next pass.
 *
 * The picture is chosen per account (AccountAppearance), copied out of the
 * picker into the app's own files through a temporary file that is decoded and
 * measured before it is trusted, and falls back to the bundled manul whenever
 * the custom one is missing or cannot be read.
 *
 * This release draws the pet with a Spark/KitView widget, not an ImageView: the
 * picture is a downloaded bundle rendered inside the container TikTok calls
 * `xkg` (a FrameLayout, LX/06u5). So the manul is worn there -- an ImageView laid
 * over the widget inside that container, the native children hidden, the overlay
 * kept on top as the widget adds its own view. The widget assembly
 * (StreakPetWidgetAssem) is mounted in the open chat, in the inbox row and in the
 * streak panel alike, so the same container is dressed wherever the pet appears.
 * A recycled row is noticed by its tag and re-dressed on bind; turning the mode
 * back to standard takes the overlay off and gives the native children back.
 *
 * Where a release has no such container the older ImageView search is kept as a
 * fallback; and if neither finds the pet, nothing is changed -- no overlay, no
 * crash, the native pet stays as it was.
 */
public final class Seriychik {

    private Seriychik() {}

    public static final String KEY_MODE = "seriychik_mode";
    public static final String KEY_PRESET = "seriychik_preset";

    public static final String MODE_STANDARD = "standard";
    public static final String MODE_PULSE = "pulse";

    public static final String MANUL = "manul";
    public static final String GOLD = "gold";
    public static final String NEWYEAR = "newyear";
    public static final String CUSTOM = "custom";

    /** The bundled manuls, in the order they are tried: the running manul first. */
    private static final String[] MANUL_ASSETS = {"margyt/manul_run.png", "margyt/manulik.png"};
    private static final String GOLD_ASSET = "margyt/manul_run_gold.png";
    private static final String NEWYEAR_ASSET = "margyt/manul_run_newyear.png";
    private static final String FILE_NAME = "seriychik-custom";

    private static final long MOST_BYTES = 8L * 1024 * 1024;
    private static final int LEAST_SIDE = 8, MOST_SIDE = 8192;

    /** The row's own state: what was worn, and what TikTok had there before. */
    private static final int TAG = 0x7e0c0460;
    /** The container's own state: the overlay worn over the Spark widget. */
    private static final int BOX = 0x7e0c0461;
    /** A row/chat root's cached lookup of the pet container. */
    private static final int BOX_FIND = 0x7e0c0462;

    /** The container TikTok puts the pet widget in, by the name it gives it. */
    private static final String BOX_NAME = "xkg";
    /** The id that name carries in 47.2.41, only if the name itself is not found. */
    private static final int BOX_ID_47_2_41 = 0x7f0a7e74;
    private static volatile int boxId;
    private static volatile boolean boxAsked;

    private static final class State {
        final WeakReference<ImageView> target;
        final Drawable original;
        final ImageView.ScaleType scale;
        final BitmapDrawable worn;

        State(ImageView target, Drawable original, ImageView.ScaleType scale, BitmapDrawable worn) {
            this.target = new WeakReference<>(target);
            this.original = original;
            this.scale = scale;
            this.worn = worn;
        }

        /** Still ours: the view is there and nobody has bound anything else over it. */
        boolean alive() {
            ImageView view = target.get();
            return view != null && view.isAttachedToWindow() && view.getDrawable() == worn;
        }

        void restore() {
            ImageView view = target.get();
            if (view == null) return;
            try {
                view.setImageDrawable(original);
                if (scale != null) view.setScaleType(scale);
            } catch (Throwable ignored) {
                // a view already taken apart is left as it is
            }
        }
    }

    /**
     * The manul worn over the pet widget inside its container. The native
     * children (the KitView among them) are hidden, not removed, and given back
     * on restore; the overlay is kept the last child so a view the widget adds
     * later never covers it.
     */
    private static final class BoxState implements ViewGroup.OnHierarchyChangeListener {
        final WeakReference<ViewGroup> box;
        final ImageView overlay;
        final BitmapDrawable worn;
        final String key;
        final Map<View, Integer> hidden = new HashMap<>();

        BoxState(ViewGroup box, ImageView overlay, BitmapDrawable worn, String key) {
            this.box = new WeakReference<>(box);
            this.overlay = overlay;
            this.worn = worn;
            this.key = key;
        }

        /** Still ours: the container is there, the overlay is on top, nobody bound over it. */
        boolean alive() {
            ViewGroup parent = box.get();
            return parent != null && parent.isAttachedToWindow()
                    && overlay.getParent() == parent
                    && parent.getChildAt(parent.getChildCount() - 1) == overlay
                    && overlay.getDrawable() == worn;
        }

        /**
         * The widget may show its own picture again when a resource lands, without
         * adding or removing a view. The overlay is still ours then, but the native
         * pet would show through its transparent corners, so the next pass puts the
         * native children back down and the overlay back on top.
         */
        void assertWorn() {
            ViewGroup parent = box.get();
            if (parent == null) return;
            try {
                for (Map.Entry<View, Integer> entry : hidden.entrySet()) {
                    View child = entry.getKey();
                    if (child != overlay && child.getParent() == parent
                            && child.getVisibility() == View.VISIBLE) {
                        child.setVisibility(View.INVISIBLE);
                    }
                }
                if (parent.getChildAt(parent.getChildCount() - 1) != overlay) {
                    parent.bringChildToFront(overlay);
                }
            } catch (Throwable ignored) {
                // a container already taken apart is left as it is
            }
        }

        void restore() {
            ViewGroup parent = box.get();
            if (parent == null) return;
            try {
                parent.setOnHierarchyChangeListener(null);
                parent.removeView(overlay);
                for (Map.Entry<View, Integer> entry : hidden.entrySet()) {
                    View child = entry.getKey();
                    if (child.getParent() == parent) child.setVisibility(entry.getValue());
                }
            } catch (Throwable ignored) {
                // a container already taken apart is left as it is
            }
        }

        @Override
        public void onChildViewAdded(View parent, View child) {
            if (child == overlay) return;
            ViewGroup parentBox = box.get();
            if (parentBox == null || parent != parentBox) return;
            // the widget laid its own view in after us: hide it and stay on top
            if (!hidden.containsKey(child)) hidden.put(child, child.getVisibility());
            if (child.getVisibility() == View.VISIBLE) child.setVisibility(View.INVISIBLE);
            parentBox.bringChildToFront(overlay);
        }

        @Override
        public void onChildViewRemoved(View parent, View child) {
            if (child == overlay) {
                ViewGroup parentBox = box.get();
                if (parentBox != null) {
                    // the overlay is gone: give the native children their visibility back,
                    // so a container worn again later starts from the true native state
                    for (Map.Entry<View, Integer> entry : hidden.entrySet()) {
                        View nativeChild = entry.getKey();
                        if (nativeChild.getParent() == parentBox) nativeChild.setVisibility(entry.getValue());
                    }
                    parentBox.setTag(BOX, null);
                }
            } else {
                hidden.remove(child);
            }
        }
    }

    private static final Map<View, WeakReference<State>> rows = new WeakHashMap<>();
    private static final Map<View, WeakReference<BoxState>> boxes = new WeakHashMap<>();
    /** The widget assembly and the container it was given, so onDestroy can let it go. */
    private static final Map<Object, WeakReference<View>> widgets = new WeakHashMap<>();
    private static final HashMap<Integer, String> NAMES = new HashMap<>();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private static volatile Bitmap cached;
    private static volatile String cachedKey = "";

    // ------------------------------------------------------------ the choice

    private static SharedPreferences prefs(Context context) {
        return AccountAppearance.prefs(context);
    }

    public static String mode(Context context) {
        try {
            String saved = prefs(context).getString(KEY_MODE, MODE_PULSE);
            return MODE_STANDARD.equals(saved) ? MODE_STANDARD : MODE_PULSE;
        } catch (Throwable ignored) {
            return MODE_PULSE;
        }
    }

    public static boolean isPulse(Context context) {
        return MODE_PULSE.equals(mode(context));
    }

    public static void setMode(Context context, String value) {
        try {
            prefs(context).edit().putString(KEY_MODE,
                    MODE_STANDARD.equals(value) ? MODE_STANDARD : MODE_PULSE).apply();
        } catch (Throwable ignored) {
        }
        reload();
    }

    public static String preset(Context context) {
        try {
            String saved = prefs(context).getString(KEY_PRESET, MANUL);
            if (GOLD.equals(saved) || NEWYEAR.equals(saved) || CUSTOM.equals(saved)) return saved;
        } catch (Throwable ignored) {
        }
        return MANUL;
    }

    public static void setPreset(Context context, String value) {
        String next = GOLD.equals(value) || NEWYEAR.equals(value) || CUSTOM.equals(value) ? value : MANUL;
        try {
            prefs(context).edit().putString(KEY_PRESET, next).apply();
        } catch (Throwable ignored) {
        }
        reload();
    }

    /** Gold is for those who supported the work, as the running manul's gold is. */
    private static boolean goldAllowed() {
        try {
            return Mine.holds(Tester.SUPPORTER);
        } catch (Throwable ignored) {
            return false;
        }
    }

    public static File file(Context context) {
        return AccountAppearance.file(context, FILE_NAME);
    }

    // ------------------------------------------------------------ the picture

    /** The manul worn now, decoded once and kept until something changes. */
    public static Bitmap picture(Context context) {
        if (context == null) return null;
        String preset = preset(context);
        String key = key(context, preset);
        Bitmap known = cached;
        if (known != null && !known.isRecycled() && key.equals(cachedKey)) return known;
        Bitmap made = load(context, preset);
        if (made == null && !MANUL.equals(preset)) made = load(context, MANUL);
        if (made == null) made = TilcayoRun.picture(context, "classic");
        cached = made;
        cachedKey = key;
        return made;
    }

    /** One preset's picture for the settings cards, without touching the cache. */
    public static Bitmap previewFor(Context context, String preset) {
        // The gold tile shows the gold picture even when it is locked: the lock
        // dims the tile, it does not turn it into the ordinary manul.
        Bitmap made = GOLD.equals(preset) ? asset(context, GOLD_ASSET) : load(context, preset);
        if (made == null && !MANUL.equals(preset)) made = load(context, MANUL);
        if (made == null) made = TilcayoRun.picture(context, "classic");
        return made;
    }

    /**
     * The manul for this screen's own preview. The chat mockup only shows its
     * sticker while the pet is worn, so on its own it leaves the menu without a
     * manul at all in standard mode. This screen is where the manul is chosen:
     * it shows the chosen picture whatever the mode, the same one the tile shows.
     */
    public static Bitmap menuPicture(Context context) {
        return previewFor(context, preset(context));
    }

    private static String key(Context context, String preset) {
        File custom = file(context);
        long stamp = custom.isFile() ? custom.lastModified() ^ custom.length() : 0L;
        return preset + '|' + stamp + '|' + goldAllowed();
    }

    private static Bitmap load(Context context, String preset) {
        if (context == null) return null;
        if (CUSTOM.equals(preset)) return readCustom(context);
        if (GOLD.equals(preset)) {
            if (!goldAllowed()) return null;
            return asset(context, GOLD_ASSET);
        }
        if (NEWYEAR.equals(preset)) return asset(context, NEWYEAR_ASSET);
        for (String name : MANUL_ASSETS) {
            Bitmap made = asset(context, name);
            if (made != null) return made;
        }
        return null;
    }

    private static Bitmap asset(Context context, String name) {
        try (InputStream in = context.getAssets().open(name)) {
            return BitmapFactory.decodeStream(in);
        } catch (Throwable error) {
            Diary.note("seriychik asset " + name + ": " + error);
            return null;
        }
    }

    /** The custom file, only if it is really a picture of a sensible size. */
    private static Bitmap readCustom(Context context) {
        File file = file(context);
        if (!file.isFile()) return null;
        try {
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(file.getAbsolutePath(), bounds);
            if (!sane(bounds.outWidth, bounds.outHeight)) return null;
            BitmapFactory.Options decode = new BitmapFactory.Options();
            decode.inSampleSize = sample(bounds.outWidth, bounds.outHeight);
            Bitmap made = BitmapFactory.decodeFile(file.getAbsolutePath(), decode);
            if (made == null || made.isRecycled()) return null;
            return made;
        } catch (Throwable error) {
            Diary.note("seriychik custom: " + error);
            return null;
        }
    }

    private static boolean sane(int width, int height) {
        return width >= LEAST_SIDE && height >= LEAST_SIDE && width <= MOST_SIDE && height <= MOST_SIDE;
    }

    private static int sample(int width, int height) {
        int sample = 1;
        while (Math.max(width, height) / (sample * 2) >= 512) sample *= 2;
        return sample;
    }

    /**
     * The picker's picture, copied safely: a temporary file first, decoded and
     * measured before it is trusted, renamed into place only then. Anything
     * that goes wrong leaves the previous picture -- or the bundled manul.
     */
    public static boolean take(Context context, Uri source) {
        if (context == null || source == null) return false;
        File out = file(context);
        File parent = out.getParentFile();
        if (parent != null) parent.mkdirs();
        File temporary = new File(parent, out.getName() + ".tmp");
        try {
            InputStream in = context.getContentResolver().openInputStream(source);
            if (in == null) return false;
            FileOutputStream sink = new FileOutputStream(temporary);
            try {
                byte[] buffer = new byte[16384];
                int read;
                long total = 0;
                while ((read = in.read(buffer)) > 0) {
                    total += read;
                    if (total > MOST_BYTES) return false;
                    sink.write(buffer, 0, read);
                }
            } finally {
                sink.close();
                in.close();
            }
            BitmapFactory.Options bounds = new BitmapFactory.Options();
            bounds.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(temporary.getAbsolutePath(), bounds);
            if (!sane(bounds.outWidth, bounds.outHeight)) return false;
            BitmapFactory.Options decode = new BitmapFactory.Options();
            decode.inSampleSize = sample(bounds.outWidth, bounds.outHeight);
            Bitmap test = BitmapFactory.decodeFile(temporary.getAbsolutePath(), decode);
            if (test == null || test.isRecycled()) return false;
            if (!temporary.renameTo(out)) return false;
            prefs(context).edit().putString(KEY_PRESET, CUSTOM).apply();
            reload();
            return true;
        } catch (Throwable error) {
            Diary.note("seriychik take: " + error);
            return false;
        } finally {
            if (temporary.isFile()) temporary.delete();
        }
    }

    /** What the technical line under the cards says. */
    public static String describe(Context context) {
        String preset = preset(context);
        StringBuilder said = new StringBuilder();
        said.append(isPulse(context) ? Text.SERIYCHIK_PULSE : Text.SERIYCHIK_STANDARD);
        said.append(" · ").append(preset);
        if (CUSTOM.equals(preset)) {
            File file = file(context);
            if (file.isFile()) {
                said.append(" · ").append(file.length() / 1024L).append(' ').append(Local.of("КБ"));
                if (readCustom(context) == null) said.append(" · ").append(Local.of("откат: манул"));
            } else {
                said.append(" · ").append(Local.of("файла нет, откат: манул"));
            }
        } else if (GOLD.equals(preset) && !goldAllowed()) {
            said.append(" · ").append(Local.of("откат: манул"));
        }
        said.append(" · ").append(file(context).getAbsolutePath());
        return said.toString();
    }

    // ------------------------------------------------------------ wearing it

    /** A conversation row of the inbox, looked at on every frame the list is. */
    public static void row(View root) {
        wear(root, 6, 160);
    }

    /** The conversation itself, looked at when the screen is laid out again. */
    public static void chat(ViewGroup root) {
        wear(root, 10, 400);
    }

    /** A row bound to somebody else: forget the cached container and dress it again. */
    public static void bind(View itemView) {
        if (itemView == null) return;
        itemView.setTag(BOX_FIND, null);
        row(itemView);
    }

    /** The pet container itself, met anywhere in a watched screen (the streak panel). */
    public static void box(ViewGroup container) {
        wearBox(container);
    }

    /**
     * The widget assembly was laid out: the container it holds the pet in is
     * dressed now, and remembered so its onDestroy can let it go. The same
     * assembly is mounted in the chat, the inbox row and the streak panel.
     */
    public static void widget(Object assem, View root) {
        if (root == null) return;
        int id = boxId(root.getContext());
        if (id == 0) return;
        View found = root.findViewById(id);
        if (!(found instanceof ViewGroup)) return;
        ViewGroup container = (ViewGroup) found;
        if (assem != null) {
            synchronized (widgets) {
                widgets.put(assem, new WeakReference<>(container));
            }
        }
        wearBox(container);
    }

    /** The widget assembly went away: give its container back to TikTok. */
    public static void widgetGone(Object assem) {
        if (assem == null) return;
        WeakReference<View> held;
        synchronized (widgets) {
            held = widgets.remove(assem);
        }
        View container = held == null ? null : held.get();
        if (container instanceof ViewGroup) {
            Object state = container.getTag(BOX);
            if (state instanceof BoxState) releaseBox((ViewGroup) container, (BoxState) state);
        }
    }

    /**
     * The pet resource is on its way: the callback the download hands back is
     * wrapped so that, the moment it lands, the manul is dressed again over
     * whatever the widget is about to put in the container. The native callback
     * is invoked exactly as it would have been; in standard mode it is left
     * untouched. Anything unexpected leaves the original callback in place.
     */
    public static Object resource(Object callback) {
        if (callback == null) return null;
        try {
            Context context = Margy.context();
            if (context == null || !isPulse(context)) return callback;
            Class<?> one = Class.forName("kotlin.jvm.functions.Function1");
            if (!one.isInstance(callback)) return callback;
            return Proxy.newProxyInstance(one.getClassLoader(), new Class<?>[]{one},
                    (proxy, method, args) -> {
                        String name = method.getName();
                        if ("invoke".equals(name)) {
                            try {
                                return method.invoke(callback, args);
                            } catch (InvocationTargetException error) {
                                throw error.getCause();
                            } finally {
                                MAIN.post(() -> refreshBoxes());
                            }
                        }
                        if ("toString".equals(name)) return "seriychik-resource";
                        if ("hashCode".equals(name)) return System.identityHashCode(proxy);
                        if ("equals".equals(name)) return proxy == (args == null ? null : args[0]);
                        return null;
                    });
        } catch (Throwable ignored) {
            return callback;
        }
    }

    private static void wear(View root, int depth, int budget) {
        if (root == null || !root.isAttachedToWindow()) return;
        Context context = root.getContext();
        if (context == null) return;
        int id = boxId(context);
        if (id != 0) {
            // this release renders the pet in the xkg container: dress that
            ViewGroup container = boxIn(root, id);
            if (container != null) {
                wearBox(container);
                return;
            }
            Object held = root.getTag(TAG);
            if (held instanceof State) release(root, (State) held);
            return;
        }
        // no such container in this release: the older ImageView search stands
        Object held = root.getTag(TAG);
        State state = held instanceof State ? (State) held : null;
        if (!isPulse(context)) {
            if (state != null) release(root, state);
            return;
        }
        // still worn by us and nobody has bound over it: nothing to do this frame
        if (state != null && state.alive()) return;
        Bitmap pet = picture(context);
        if (pet == null || pet.isRecycled()) {
            if (state != null) release(root, state);
            return;
        }
        ImageView found = find(root, depth, new int[]{budget});
        if (found == null) {
            // TikTok's pet is not a picture this release can reach: leave it alone
            if (state != null) release(root, state);
            return;
        }
        if (state != null) state.restore();
        try {
            Drawable original = found.getDrawable();
            ImageView.ScaleType scale = found.getScaleType();
            BitmapDrawable worn = new BitmapDrawable(found.getResources(), pet);
            found.setImageDrawable(worn);
            found.setScaleType(ImageView.ScaleType.FIT_CENTER);
            State made = new State(found, original, scale, worn);
            root.setTag(TAG, made);
            synchronized (rows) {
                rows.put(root, new WeakReference<>(made));
            }
        } catch (Throwable error) {
            Diary.note("seriychik wear: " + error);
        }
    }

    /** The container's id, by the name TikTok gives it; the known id only as a fallback. */
    private static int boxId(Context context) {
        if (boxAsked) return boxId;
        boxAsked = true;
        int id = 0;
        try {
            if (context != null) {
                android.content.res.Resources resources = context.getResources();
                id = resources.getIdentifier(BOX_NAME, "id", context.getPackageName());
                if (id == 0) {
                    // accept the written id only while it still names the container
                    if (BOX_NAME.equals(resources.getResourceEntryName(BOX_ID_47_2_41))) {
                        id = BOX_ID_47_2_41;
                    }
                }
            }
        } catch (Throwable ignored) {
            id = 0;
        }
        boxId = id;
        return id;
    }

    /** The pet container under a root, remembered while it stays on the screen. */
    private static ViewGroup boxIn(View root, int id) {
        Object cached = root.getTag(BOX_FIND);
        if (cached instanceof ViewGroup && ((ViewGroup) cached).isAttachedToWindow()) {
            return (ViewGroup) cached;
        }
        View found = root.findViewById(id);
        ViewGroup container = found instanceof ViewGroup ? (ViewGroup) found : null;
        root.setTag(BOX_FIND, container);
        return container;
    }

    /** Dress the manul over the widget inside its container, or take it off. */
    private static void wearBox(ViewGroup container) {
        if (container == null) return;
        Context context = container.getContext();
        if (context == null) return;
        Object held = container.getTag(BOX);
        BoxState state = held instanceof BoxState ? (BoxState) held : null;
        if (!isPulse(context)) {
            if (state != null) releaseBox(container, state);
            return;
        }
        String key = key(context, preset(context));
        if (state != null && state.alive() && key.equals(state.key)) {
            // still ours: the widget may have shown its own picture again since
            state.assertWorn();
            return;
        }
        Bitmap pet = picture(context);
        if (pet == null || pet.isRecycled()) {
            if (state != null) releaseBox(container, state);
            return;
        }
        if (state != null) state.restore();
        try {
            ImageView overlay = new ImageView(context);
            BitmapDrawable worn = new BitmapDrawable(container.getResources(), pet);
            overlay.setImageDrawable(worn);
            overlay.setScaleType(ImageView.ScaleType.FIT_CENTER);
            BoxState made = new BoxState(container, overlay, worn, key);
            for (int i = 0; i < container.getChildCount(); i++) {
                View child = container.getChildAt(i);
                made.hidden.put(child, child.getVisibility());
                if (child.getVisibility() == View.VISIBLE) child.setVisibility(View.INVISIBLE);
            }
            container.setOnHierarchyChangeListener(made);
            container.addView(overlay, new ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            container.setTag(BOX, made);
            synchronized (boxes) {
                boxes.put(container, new WeakReference<>(made));
            }
        } catch (Throwable error) {
            Diary.note("seriychik box: " + error);
        }
    }

    private static void releaseBox(ViewGroup container, BoxState state) {
        state.restore();
        container.setTag(BOX, null);
        synchronized (boxes) {
            boxes.remove(container);
        }
    }

    /** Dress every container again, e.g. when a resource lands or the choice changes. */
    private static void refreshBoxes() {
        final List<View> worn;
        synchronized (boxes) {
            worn = new ArrayList<>(boxes.keySet());
        }
        for (View container : worn) {
            if (container instanceof ViewGroup && container.isAttachedToWindow()) {
                wearBox((ViewGroup) container);
            }
        }
    }

    private static void release(View root, State state) {
        state.restore();
        root.setTag(TAG, null);
        synchronized (rows) {
            rows.remove(root);
        }
    }

    /** The pet's own picture view, by the name TikTok gives its resource. */
    private static ImageView find(View view, int depth, int[] budget) {
        if (view == null || depth < 0 || budget[0]-- <= 0 || view.getVisibility() != View.VISIBLE) return null;
        if (view instanceof ImageView && named((ImageView) view)) return (ImageView) view;
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                ImageView found = find(group.getChildAt(i), depth - 1, budget);
                if (found != null) return found;
            }
        }
        return null;
    }

    private static boolean named(ImageView view) {
        String type = view.getClass().getName();
        if (type.contains("StreakBadgeView") || type.contains("StreakPet")) return true;
        int id = view.getId();
        if (id == 0 || id == View.NO_ID) return false;
        String name = nameOf(view.getContext(), id);
        return name != null && (name.contains("streak_pet") || name.contains("streak"));
    }

    private static String nameOf(Context context, int id) {
        Integer key = id;
        String known = NAMES.get(key);
        if (known != null) return known.length() == 0 ? null : known;
        String name = "";
        try {
            name = context.getResources().getResourceEntryName(id);
        } catch (Throwable ignored) {
            // a resource with no name this release knows: not the pet
        }
        if (name == null) name = "";
        NAMES.put(key, name);
        return name.length() == 0 ? null : name;
    }

    // ------------------------------------------------------------ keeping up

    /** A change of choice, account or backup: forget the picture, dress the rows again. */
    public static void reload() {
        cached = null;
        cachedKey = "";
        final List<View> roots;
        synchronized (rows) {
            roots = new ArrayList<>(rows.keySet());
        }
        for (final View root : roots) {
            if (root == null) continue;
            MAIN.post(() -> {
                Object held = root.getTag(TAG);
                if (held instanceof State) release(root, (State) held);
                root.setTag(BOX_FIND, null);
                if (root instanceof ViewGroup) chat((ViewGroup) root);
                else row(root);
            });
        }
        MAIN.post(() -> refreshBoxes());
    }

    static void accountChanged() {
        reload();
    }
}
