package cat.narezany.margyt;

import android.content.Context;
import android.content.Intent;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;

import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.List;
import java.util.WeakHashMap;

/**
 * Everything known about a video, any video: a round button beside the share button of
 * the feed opens it, as a page of TikTok Pulse's settings. The numbers are what TikTok's own
 * post object carries; nothing is asked of the network.
 */
final class VideoStats {

    private VideoStats() {}

    static final String EXTRA = "margyt_video_stats";
    private static final int TAG = 0x7e0d0441;

    /** Opens the stats of a post: from the date under the author, in any feed. */
    static void open(Context context, Object post) {
        if (post == null || context == null) return;
        Intent intent = new Intent(context, SettingsActivity.class);
        intent.putExtra(EXTRA, read(post));
        if (!(context instanceof android.app.Activity)) intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        context.startActivity(intent);
    }

    // ------------------------------------------------------------ the numbers

    static final String[] COUNTS = {"play", "digg", "comment", "share", "collect", "download", "forward", "repost", "lose", "lose_comment"};
    private static final String[] GETTERS = {"getPlayCount", "getDiggCount", "getCommentCount", "getShareCount", "getCollectCount",
            "getDownloadCount", "getForwardCount", "getRepostCount", "getLoseCount", "getLoseCommentCount"};

    /** A URL model's published byte size, when TikTok sent one. */
    private static long sizeOf(Object url) {
        long size = NativeRead.number(NativeRead.get(url, "getSize"));
        return size > 0 && size < 20L * 1024L * 1024L * 1024L ? size : 0;
    }

    /** What the page shows, copied out of the post: no model object is kept alive. */
    static Bundle read(Object post) {
        Bundle out = new Bundle();
        out.putString("aid", NativeRead.aid(post));
        out.putString("desc", NativeRead.string(NativeRead.get(post, "getDesc")));
        long created = NativeRead.number(NativeRead.get(post, "getCreateTime"));
        // Some payloads carry milliseconds; the page always speaks in seconds.
        if (created > 100000000000L) created /= 1000L;
        out.putLong("created", created);
        out.putString("region", NativeRead.string(NativeRead.get(post, "getRegion")));
        out.putString("language", NativeRead.string(NativeRead.get(post, "getDescLanguage")));
        out.putString("share_url", NativeRead.string(NativeRead.get(post, "getShareUrl")));
        out.putLong("type", NativeRead.number(NativeRead.get(post, "getAwemeType")));
        Object ad = NativeRead.get(post, "isAd");
        out.putBoolean("ad", ad instanceof Boolean && (Boolean) ad);
        // every post carries an AIGCInfo; it is AI only when it says so (a label, or made by AI)
        Object aigc = NativeRead.get(post, "getAigcInfo");
        boolean ai = NativeRead.number(NativeRead.get(aigc, "getAIGCLabelType")) > 0;
        if (!ai && aigc != null) {
            try {
                java.lang.reflect.Field made = aigc.getClass().getDeclaredField("createByAI");
                made.setAccessible(true);
                ai = made.getBoolean(aigc);
            } catch (Throwable ignored) {
            }
        }
        out.putBoolean("ai", ai);
        Object author = NativeRead.get(post, "getAuthor");
        out.putString("author", NativeRead.string(NativeRead.get(author, "getNickname")));
        out.putString("handle", NativeRead.string(NativeRead.get(author, "getUniqueId")));
        out.putString("uid", NativeRead.uid(author));
        out.putLong("followers", NativeRead.number(NativeRead.get(author, "getFollowerCount")));
        Object stats = NativeRead.get(post, "getStatistics");
        for (int i = 0; i < COUNTS.length; i++) out.putLong(COUNTS[i], NativeRead.number(NativeRead.get(stats, GETTERS[i])));
        Object video = NativeRead.get(post, "getVideo");
        out.putLong("duration", NativeRead.number(NativeRead.get(video, "getDuration")));
        long width = NativeRead.number(NativeRead.get(video, "getWidth"));
        long height = NativeRead.number(NativeRead.get(video, "getHeight"));
        Object play = NativeRead.get(video, "getPlayAddr");
        if (width <= 0) width = NativeRead.number(NativeRead.get(play, "getWidth"));
        if (height <= 0) height = NativeRead.number(NativeRead.get(play, "getHeight"));
        out.putString("ratio", NativeRead.string(NativeRead.get(video, "getRatio")));
        out.putString("format", NativeRead.string(NativeRead.get(video, "getFormat")));
        long size = Math.max(sizeOf(play), Math.max(
                sizeOf(NativeRead.get(video, "getDownloadAddr")),
                sizeOf(NativeRead.get(video, "getDownloadNoWatermarkAddr"))));
        Object rates = NativeRead.get(video, "getBitRate");
        long best = 0;
        int qualities = 0;
        if (rates instanceof List) {
            for (Object rate : (List<?>) rates) {
                qualities++;
                best = Math.max(best, NativeRead.number(NativeRead.get(rate, "getBitRate")));
                size = Math.max(size, NativeRead.number(NativeRead.get(rate, "getSize")));
                size = Math.max(size, sizeOf(NativeRead.get(rate, "getPlayAddr")));
            }
        }
        out.putLong("bitrate", best);
        out.putInt("qualities", qualities);
        Object images = NativeRead.get(post, "getImageInfos");
        int imageCount = images instanceof List ? ((List<?>) images).size() : 0;
        if (imageCount > 0 && width <= 0 && images instanceof List) {
            Object first = ((List<?>) images).get(0);
            width = NativeRead.number(NativeRead.get(first, "getWidth"));
            height = NativeRead.number(NativeRead.get(first, "getHeight"));
        }
        out.putLong("width", width);
        out.putLong("height", height);
        out.putLong("size", size);
        out.putInt("images", imageCount);
        Object music = NativeRead.get(post, "getMusic");
        out.putString("music", NativeRead.string(NativeRead.get(music, "getMusicName")).length() > 0
                ? NativeRead.string(NativeRead.get(music, "getMusicName")) : NativeRead.string(NativeRead.get(music, "getTitle")));
        out.putString("music_author", NativeRead.string(NativeRead.get(music, "getAuthorName")));
        Object challenges = NativeRead.get(post, "getChallengeList");
        ArrayList<String> tags = new ArrayList<>();
        if (challenges instanceof List) {
            for (Object one : (List<?>) challenges) {
                String name = NativeRead.string(NativeRead.get(one, "getChallengeName"));
                if (name.length() > 0) tags.add(name);
            }
        }
        // TikTok's list holds only the hashtags it made into challenges: the caption has them all
        java.util.regex.Matcher hash = java.util.regex.Pattern.compile("#([\\p{L}\\p{N}_]+)")
                .matcher(NativeRead.string(NativeRead.get(post, "getDesc")));
        while (hash.find()) {
            boolean known = false;
            for (String tag : tags) if (tag.equalsIgnoreCase(hash.group(1))) { known = true; break; }
            if (!known) tags.add(hash.group(1));
        }
        out.putStringArrayList("tags", tags);
        return out;
    }
}
