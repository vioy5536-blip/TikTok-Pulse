package cat.narezany.margyt;

/**
 * A diagnostic tap on the one request behind a profile's own video list.
 *
 * `/aweme/v1/aweme/post/` is signed and its answer is parsed into the profile
 * grid. When the grid says "something went wrong", the useful question is
 * whether TikTok refused the request (status/body) or answered with an empty
 * page the parser mishandled. This prints only that one endpoint, and only in
 * a profiling build, so an ordinary release stays quiet.
 */
public final class PostLog {

    private PostLog() {}

    private static final String NEEDLE = "/aweme/v1/aweme/post/";

    /**
     * Whether an anti-crawler event should keep the profile's post list in
     * its "something went wrong" state.
     *
     * A refused profile-post request is shown as an empty grid rather than as
     * a fatal error: the account has videos, and the next pull-to-refresh is
     * allowed to ask again. Other profile lists keep TikTok's own answer.
     */
    public static boolean antiCrawler(String url) {
        if (url == null) return false;
        if (Version.PROFILE) {
            android.util.Log.i("PulsePost", "antiCrawler " + url);
            Diary.note("post antiCrawler " + url);
        }
        if (url.indexOf(NEEDLE) >= 0) return false;
        return url.indexOf("/aweme/v1/aweme/favorite/") >= 0
                || url.indexOf("/aweme/v1/aweme/listcollection/") >= 0;
    }

    /** Called at the return of the native call interceptor. */
    public static void see(Object call, Object response) {
        if (!Version.PROFILE || call == null || response == null) return;
        try {
            Object request = field(call, "mOriginalRequest");
            String url = string(invoke(request, "url"));
            if (url.length() == 0) url = string(invoke(request, "getUrl"));
            if (url.indexOf(NEEDLE) < 0) return;
            if (field(response, "LIZIZ") == null) {
                Object inner = field(response, "LIZ");
                if (inner != null) response = inner;
            }

            int code = number(field(response, "LIZIZ"));
            String message = string(field(response, "LIZ"));
            String body = string(field(response, "LIZJ"));
            if (body.length() == 0) body = body(field(response, "LJ"));
            if (body.length() > 700) body = body.substring(0, 700);
            String said = "aweme/post " + code + " " + message + " " + body;
            android.util.Log.i("PulsePost", said);
            Diary.note(said);
        } catch (Throwable error) {
            Diary.note("post log: " + error);
        }
    }

    private static String body(Object held) {
        if (held == null) return "";
        if (held instanceof String) return (String) held;
        if (held instanceof byte[]) return new String((byte[]) held);
        String text = string(invoke(held, "string"));
        if (text.length() > 0) return text;
        Object bytes = invoke(held, "bytes");
        if (bytes instanceof byte[]) return new String((byte[]) bytes);
        return String.valueOf(held);
    }

    private static Object field(Object object, String name) {
        if (object == null) return null;
        try {
            java.lang.reflect.Field field = object.getClass().getField(name);
            field.setAccessible(true);
            return field.get(object);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static Object invoke(Object object, String name) {
        if (object == null || name == null) return null;
        try {
            java.lang.reflect.Method method = object.getClass().getMethod(name);
            method.setAccessible(true);
            return method.invoke(object);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static String string(Object value) {
        return value instanceof String ? (String) value : "";
    }

    private static int number(Object value) {
        return value instanceof Number ? ((Number) value).intValue() : 0;
    }
}
