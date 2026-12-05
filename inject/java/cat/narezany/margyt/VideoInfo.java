package cat.narezany.margyt;

import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.os.Bundle;

import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.TimeZone;

/**
 * The small facts about one video, read from the post TikTok has already
 * handed to the feed.
 *
 * Nothing here asks the network for anything: every value comes from the
 * Aweme, its author, its Video and the URL models it already carries. Missing
 * values are shown as an em dash rather than guessed, and the exact time is
 * written in the phone's own time zone down to the second.
 */
final class VideoInfo {

    private VideoInfo() {}

    static void show(Context context, Object post) {
        if (context == null || post == null) return;
        try {
            Bundle s = VideoStats.read(post);
            Skin skin = Skin.remembered(context);
            Panel panel = Panel.with(context, skin, Local.of("Инфо о видео"));

            String desc = s.getString("desc", "");
            if (desc.length() > 800) desc = desc.substring(0, 797).trim() + "…";
            if (desc.length() > 0) panel.text(desc);

            // These are TikTok's own totals, the same numbers everyone sees on the video:
            // a like from a phone without the mod is already counted in them.
            panel.section(Local.of("Счётчики TikTok"))
                    .info("play_circle", count(s.getLong("play")), Local.of("Просмотры"),
                            copy(context, count(s.getLong("play"))))
                    .info("favorite_border", count(s.getLong("digg")), Local.of("Лайки"),
                            copy(context, count(s.getLong("digg"))))
                    .info("chat", count(s.getLong("comment")), Local.of("Комментарии"),
                            copy(context, count(s.getLong("comment"))))
                    .info("share", count(s.getLong("share")), Local.of("Поделились"),
                            copy(context, count(s.getLong("share"))))
                    .info("bookmark", count(s.getLong("collect")), Local.of("Сохранили"),
                            copy(context, count(s.getLong("collect"))));

            long created = s.getLong("created");
            String when = created > 0 ? localTime(created) : "—";
            String zone = timeZone();
            panel.section(Local.of("Публикация"))
                    .info("schedule", when, Local.of("Дата и время") + " · " + zone,
                            copy(context, created > 0 ? when + " (" + zone + ")" : "—"))
                    .info("public", created > 0 ? utcTime(created) : "—", "UTC",
                            copy(context, created > 0 ? utcTime(created) : "—"));
            if (created > 0) panel.info("timeline", String.valueOf(created), "Unix",
                    copy(context, String.valueOf(created)));

            String aid = value(s.getString("aid", ""));
            String link = value(s.getString("share_url", ""));
            if (link.length() == 0 && !aid.equals("—")) link = linkOf(s);
            panel.section(Local.of("Видео"))
                    .info("fingerprint", aid, Local.of("ID видео"), copy(context, aid))
                    .info("link", link, Local.of("Ссылка"), copy(context, link));

            String author = value(s.getString("author", ""));
            String handle = s.getString("handle", "");
            String uid = s.getString("uid", "");
            String who = author;
            if (!handle.equals("") && !author.equals("—")) who = author + " · @" + handle;
            else if (!handle.equals("")) who = "@" + handle;
            panel.section(Local.of("Автор"))
                    .info("account_circle", who, Local.of("Автор"), copy(context, who));
            if (!uid.equals("")) panel.info("fingerprint", uid, Local.of("ID автора"), copy(context, uid));

            long duration = s.getLong("duration");
            long width = s.getLong("width"), height = s.getLong("height");
            long size = s.getLong("size");
            long bitrate = s.getLong("bitrate");
            int qualities = s.getInt("qualities");
            String resolution = width > 0 && height > 0 ? width + " × " + height : "—";
            String length = durationText(duration);
            String weight = sizeText(size);
            String speed = bitrate > 0 ? decimal(bitrate / 1_000_000.0, 1) + " " + Local.of("Мбит/с") : "—";
            panel.section(Local.of("Технические данные"))
                    .info("movie", length, Local.of("Длительность"), copy(context, length))
                    .info("hd", resolution, Local.of("Разрешение"), copy(context, resolution))
                    .info("save", weight, Local.of("Вес файла"), copy(context, weight))
                    .info("speed", speed, Local.of("Битрейт"), copy(context, speed));
            if (qualities > 0) panel.info("tune", String.valueOf(qualities), Local.of("Вариантов качества"),
                    copy(context, String.valueOf(qualities)));
            String format = value(s.getString("format", ""));
            if (!format.equals("—")) panel.info("description", format.toUpperCase(Locale.ROOT),
                    Local.of("Формат"), copy(context, format));

            String region = region(s.getString("region", ""));
            String language = language(s.getString("language", ""));
            panel.section(Local.of("Прочее"))
                    .info("public", region, Local.of("Регион"), copy(context, region))
                    .info("language", language, Local.of("Язык описания"), copy(context, language));
            int images = s.getInt("images");
            if (images > 0) panel.info("photo_library", String.valueOf(images), Local.of("Фото в карусели"),
                    copy(context, String.valueOf(images)));
            String music = value(s.getString("music", ""));
            if (!music.equals("—") || !s.getString("music_author", "").equals("")) {
                String sound = music;
                if (!s.getString("music_author", "").equals(""))
                    sound += (sound.equals("—") ? "" : " · ") + s.getString("music_author", "");
                panel.info("music_note", sound, Local.of("Звук"), copy(context, sound));
            }
            java.util.ArrayList<String> tags = s.getStringArrayList("tags");
            if (tags != null && !tags.isEmpty()) {
                StringBuilder all = new StringBuilder();
                for (String tag : tags) all.append(all.length() > 0 ? " " : "").append('#').append(tag);
                panel.info("tag", all.toString(), Local.of("Хэштеги"), copy(context, all.toString()));
            }
            if (s.getBoolean("ad")) panel.info("info", Local.of("да"), Local.of("Реклама"), null);
            if (s.getBoolean("ai")) panel.info("auto_awesome", Local.of("да"), Local.of("Сделано с ИИ"), null);

            final String everything = all(s, when, zone, resolution, length, weight, speed, region, language);
            panel.primary(Local.of("Скопировать всё"), copy(context, everything))
                    .quiet(Local.of("Закрыть"), null)
                    .show();
        } catch (Throwable error) {
            Diary.note("video info: " + error);
        }
    }

    private static String all(Bundle s, String when, String zone, String resolution, String length,
                              String weight, String speed, String region, String language) {
        StringBuilder out = new StringBuilder();
        out.append(Local.of("Инфо о видео")).append('\n');
        out.append(Local.of("ID видео")).append(": ").append(value(s.getString("aid", ""))).append('\n');
        out.append(Local.of("Просмотры")).append(": ").append(count(s.getLong("play"))).append('\n');
        out.append(Local.of("Лайки")).append(": ").append(count(s.getLong("digg"))).append('\n');
        out.append(Local.of("Комментарии")).append(": ").append(count(s.getLong("comment"))).append('\n');
        out.append(Local.of("Дата и время")).append(": ").append(when).append(" (").append(zone).append(")\n");
        out.append(Local.of("Автор")).append(": ").append(value(s.getString("author", "")));
        if (!s.getString("handle", "").equals("")) out.append(" · @").append(s.getString("handle", ""));
        out.append('\n');
        out.append(Local.of("Длительность")).append(": ").append(length).append('\n');
        out.append(Local.of("Разрешение")).append(": ").append(resolution).append('\n');
        out.append(Local.of("Вес файла")).append(": ").append(weight).append('\n');
        out.append(Local.of("Битрейт")).append(": ").append(speed).append('\n');
        out.append(Local.of("Регион")).append(": ").append(region).append('\n');
        out.append(Local.of("Язык описания")).append(": ").append(language).append('\n');
        String link = s.getString("share_url", "");
        if (link == null || link.length() == 0) link = linkOf(s);
        out.append(Local.of("Ссылка")).append(": ").append(link).append('\n');
        return out.toString();
    }

    private static String linkOf(Bundle s) {
        String aid = s.getString("aid", "");
        if (aid == null || aid.length() == 0) return "—";
        String handle = s.getString("handle", "");
        return "https://www.tiktok.com/@" + (handle != null && handle.length() > 0 ? handle : "_")
                + (s.getInt("images") > 0 ? "/photo/" : "/video/") + aid;
    }

    private static Panel.Click copy(final Context context, final String text) {
        return () -> {
            try {
                ClipboardManager board = (ClipboardManager) context.getSystemService(Context.CLIPBOARD_SERVICE);
                if (board != null) board.setPrimaryClip(ClipData.newPlainText("TikTok Pulse", text));
                Screen.say(Text.COPIED);
            } catch (Throwable error) {
                Diary.note("video info copy: " + error);
            }
        };
    }

    private static String value(String text) {
        return text == null || text.length() == 0 ? "—" : text;
    }

    /** A public counter: grouped by the phone's locale, never abbreviated on this page. */
    private static String count(long value) {
        return String.format(Locale.getDefault(), "%,d", value).replace(',', '\u00A0');
    }

    private static String localTime(long seconds) {
        return format("dd.MM.yyyy HH:mm:ss", seconds, TimeZone.getDefault());
    }

    private static String utcTime(long seconds) {
        return format("dd.MM.yyyy HH:mm:ss", seconds, TimeZone.getTimeZone("UTC"));
    }

    private static String format(String pattern, long seconds, TimeZone zone) {
        SimpleDateFormat format = new SimpleDateFormat(pattern, Locale.getDefault());
        format.setTimeZone(zone);
        return format.format(new Date(seconds * 1000L));
    }

    private static String timeZone() {
        TimeZone zone = TimeZone.getDefault();
        int offset = zone.getOffset(System.currentTimeMillis());
        int minutes = Math.abs(offset) / 60000;
        return "UTC" + (offset < 0 ? "−" : "+") + two(minutes / 60) + ":" + two(minutes % 60)
                + " · " + zone.getID();
    }

    private static String two(int value) {
        return value < 10 ? "0" + value : String.valueOf(value);
    }

    private static String durationText(long millis) {
        if (millis <= 0) return "—";
        long total = millis / 1000L;
        long hours = total / 3600L, minutes = (total % 3600L) / 60L, seconds = total % 60L;
        String clock = hours > 0
                ? String.format(Locale.ROOT, "%d:%02d:%02d", hours, minutes, seconds)
                : String.format(Locale.ROOT, "%d:%02d", minutes, seconds);
        String count = millis % 1000L == 0
                ? String.valueOf(total) : decimal(millis / 1000.0, 1);
        return count + " " + Local.of("с") + " · " + clock;
    }

    private static String sizeText(long bytes) {
        if (bytes <= 0) return "—";
        if (bytes < 1024L) return bytes + " " + Local.of("Б");
        double kb = bytes / 1024.0;
        if (kb < 1024.0) return decimal(kb, 1) + " " + Local.of("КБ");
        double mb = kb / 1024.0;
        if (mb < 1024.0) return decimal(mb, 2) + " " + Local.of("МБ");
        return decimal(mb / 1024.0, 2) + " " + Local.of("ГБ");
    }

    private static String decimal(double value, int places) {
        return String.format(Locale.ROOT, "%." + places + "f", value).replace('.', ',');
    }

    private static String region(String code) {
        if (code == null || code.length() != 2) return "—";
        String upper = code.toUpperCase(Locale.ROOT);
        String name = new Locale("", upper).getDisplayCountry(Locale.getDefault());
        return Dates.flag(upper) + " " + (name.length() > 0 ? name : upper);
    }

    private static String language(String code) {
        if (code == null || code.length() == 0) return "—";
        Locale locale;
        try {
            locale = code.indexOf('-') >= 0 ? Locale.forLanguageTag(code) : new Locale(code);
        } catch (Throwable ignored) {
            locale = new Locale(code);
        }
        String name = locale.getDisplayLanguage(Locale.getDefault());
        return name.length() > 0 && !name.equals(code) ? name + " · " + code : code;
    }
}
