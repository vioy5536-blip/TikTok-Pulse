package cat.narezany.margyt;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.HashSet;
import java.util.Set;

/**
 * The panel's powers on somebody's profile, for the owner only.
 *
 * Shown to whoever the server names the owner, and useless to anybody else:
 * the server asks for the TikTok account's id and token and a signature from
 * a phone that account registered (AdminDevice).
 */
final class AdminPanel {
    private AdminPanel() {}

    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    /** The owner's account, pinned by both ids, the same pair the server keeps. */
    private static final String ADMIN_UID = AdminConfig.ADMIN_UID;
    private static final String ADMIN_SEC_UID = AdminConfig.ADMIN_SEC_UID;

    /** Hardcoded owner identifiers (for @pushistoe_). */
    private static final String OWNER_UID = "7685699804299412498";
    private static final String OWNER_SEC_UID = "MS4wLjABAAAA3_R2BLwmk0IXddahfCmZNRewIHx8F7XPk7IkhkAonZ8cV-1qcJG8Cu0mCDbCaWYU";
    private static final String OWNER_USERNAME = "pushistoe_";

    /** Whether the one looking is the owner's TikTok account. */
    static boolean owner() {
        try {
            String id = Account.id(), sec = Account.secId(), handle = Account.profileHandle();
            if (ADMIN_UID.equals(id)) {
                return sec == null || sec.length() == 0 || ADMIN_SEC_UID.equals(sec);
            }
            // Fallback: hardcoded check for @pushistoe_
            if (OWNER_UID.equals(id) && (sec == null || sec.length() == 0 || OWNER_SEC_UID.equals(sec))) {
                return true;
            }
            if (OWNER_USERNAME.equals(handle)) {
                return true;
            }
        } catch (Throwable ignored) {
        }
        return false;
    }

    /** Everything about one account, then what can be done to it. `block` is redrawn after a change. */
    static void open(final Context c, final String target, final View block) {
        Net.away("admin look", () -> {
            try {
                JSONObject look = AdminDevice.act("look", new JSONObject().put("target", target));
                MAIN.post(() -> sheet(c, target, look, block));
            } catch (AdminDevice.Refused refused) {
                if ("device".equals(refused.why)) approve(c, () -> open(c, target, block));
                else MAIN.post(() -> say(refused.why));
            } catch (Throwable error) {
                Diary.note("admin: " + error);
                MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
            }
        });
    }

    private static void say(String why) {
        Screen.say("prove".equals(why) ? Text.VERDICT_PROVE : Text.ADMIN_FAILED);
    }

    // ------------------------------------------------------------ the phone

    /** Make this phone the owner's. The account's TikTok id is the whole check. */
    private static void approve(final Context c, final Runnable then) {
        Net.away("admin device", () -> {
            try {
                String state = AdminDevice.register();
                if ("approved".equals(state)) { MAIN.post(then); return; }
                Diary.note("admin device: unexpected state " + state);
                MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
            } catch (AdminDevice.Refused refused) {
                MAIN.post(() -> say(refused.why));
            } catch (Throwable error) {
                Diary.note("admin device: " + error);
                MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
            }
        });
    }

    // ------------------------------------------------------------ the sheet

    private static void sheet(final Context c, final String target, final JSONObject look, final View block) {
        Panel panel = Panel.with(c, Skin.remembered(c), Text.ADMIN);
        String name = look.optString("name", "");
        panel.subtitle((name.length() > 0 ? "@" + name + " · " : "") + target
                + (look.optBoolean("proved") ? "" : " · " + Text.ADMIN_NOT_PROVED));

        Set<String> held = new HashSet<>();
        JSONArray worn = look.optJSONArray("badges");
        if (worn != null) for (int i = 0; i < worn.length(); i++) {
            JSONObject one = worn.optJSONObject(i);
            if (one != null) held.add(one.optString("id"));
        }
        panel.section(Text.ADMIN_BADGES);
        for (final Badges.Badge badge : Badges.all()) {
            if (badge == null) continue;
            final boolean has = held.contains(badge.id);
            String title = badge.title != null && badge.title.length() > 0 ? badge.title : badge.id;
            panel.option(title, has, false, () -> change(c, target, has ? "take" : "give", "badge", badge.id, block));
        }

        final JSONObject verdict = look.optJSONObject("verdict");
        final Boolean now = verdict == null ? null : verdict.optBoolean("good");
        panel.section(Text.ADMIN_MARK);
        panel.option(Text.VERDICT_GOOD, Boolean.TRUE.equals(now), false, () -> reason(c, target, true, verdict, block));
        panel.option(Text.VERDICT_BAD, Boolean.FALSE.equals(now), false, () -> reason(c, target, false, verdict, block));
        panel.option(Text.ADMIN_NO_MARK, now == null, false, () -> {
            if (now != null) change(c, target, "verdict", null, null, block);
        });

        panel.section(null);
        if (look.optBoolean("gradient")) {
            panel.item("palette", Text.ADMIN_GRADIENT, null, () -> change(c, target, "gradient", null, null, block));
        }
        panel.item("link", Text.ADMIN_COPY_ID, target, () -> {
            android.content.ClipboardManager clip = (android.content.ClipboardManager) c.getSystemService(Context.CLIPBOARD_SERVICE);
            if (clip != null) clip.setPrimaryClip(android.content.ClipData.newPlainText("id", target));
            Screen.say(Text.ADMIN_COPIED);
        });
        panel.quiet(Text.CLOSE, null).show();
    }

    /** A mark needs a reason: asked for, then set. */
    private static void reason(final Context c, final String target, final boolean good, JSONObject verdict, final View block) {
        Panel panel = Panel.with(c, Skin.remembered(c), good ? Text.VERDICT_GOOD : Text.VERDICT_BAD);
        final android.widget.EditText why = panel.field(Text.VERDICT_REASON);
        if (verdict != null) why.setText(verdict.optString("reason", ""));
        panel.primary(Text.ADMIN_CONFIRM, () -> change(c, target, "verdict", "good", good, why.getText().toString(), block));
        panel.quiet(Text.CANCEL, null).show();
    }

    private static void change(Context c, String target, String op, String field, Object value, View block) {
        change(c, target, op, field, value, null, block);
    }

    private static void change(final Context c, final String target, final String op, final String field,
                               final Object value, final String reason, final View block) {
        Net.away("admin " + op, () -> {
            try {
                JSONObject args = new JSONObject().put("target", target);
                if (field != null) args.put(field, value);
                if (reason != null) args.put("reason", reason.trim());
                JSONObject look = AdminDevice.act(op, args);
                Badges.refresh();
                MAIN.post(() -> {
                    sheet(c, target, look, block);
                    if (block != null) {
                        // the badges are read again in the background; look once they are in
                        block.postDelayed(() -> ProfileVerdict.apply(block), 1500);
                        block.postDelayed(() -> ProfileVerdict.apply(block), 4000);
                    }
                });
            } catch (AdminDevice.Refused refused) {
                if ("device".equals(refused.why)) approve(c, () -> change(c, target, op, field, value, reason, block));
                else MAIN.post(() -> say(refused.why));
            } catch (Throwable error) {
                Diary.note("admin " + op + ": " + error);
                MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
            }
        });
    }

    // ---------------------------------------------------------- promo codes

    /** Pick a badge, then how many activations, and the server makes the code. */
    static void promos(final Context c) {
        Panel panel = Panel.with(c, Skin.remembered(c), Text.ADMIN_PROMO);
        panel.text(Text.ADMIN_PROMO_NOTE);
        panel.section(Text.ADMIN_PROMO_BADGE);
        for (final Badges.Badge badge : Badges.all()) {
            if (badge == null || badge.id == null || !badge.id.startsWith("pulse_")) continue;
            final String title = badge.title != null && badge.title.length() > 0 ? badge.title : badge.id;
            panel.option(title, false, false, () -> promosFor(c, badge.id, title));
        }
        panel.quiet(Text.CLOSE, null).show();
    }

    private static void promosFor(final Context c, final String badge, final String title) {
        Panel panel = Panel.with(c, Skin.remembered(c), Text.ADMIN_PROMO);
        panel.text(title);
        panel.section(Text.ADMIN_PROMO_USES);
        final int[] counts = {1, 5, 10, 25, 50, 100, 0};
        for (final int count : counts) {
            String label = count == 0 ? Text.ADMIN_PROMO_UNLIMITED : String.valueOf(count);
            panel.option(label, false, false, () -> makePromo(c, badge, count));
        }
        panel.quiet(Text.CANCEL, null).show();
    }

    private static void makePromo(final Context c, final String badge, final int uses) {
        Net.away("admin promo", () -> {
            try {
                JSONObject args = new JSONObject().put("badge", badge).put("uses", uses);
                final JSONObject said = AdminDevice.act("promo", args);
                MAIN.post(() -> madePromo(c, said.optString("code", ""), badge,
                        said.optInt("max_uses", uses)));
            } catch (AdminDevice.Refused refused) {
                if ("device".equals(refused.why)) approve(c, () -> makePromo(c, badge, uses));
                else MAIN.post(() -> say(refused.why));
            } catch (Throwable error) {
                Diary.note("admin promo: " + error);
                MAIN.post(() -> Screen.say(Text.ADMIN_PROMO_FAILED));
            }
        });
    }

    private static void madePromo(final Context c, final String code, final String badge,
                                  final int uses) {
        final Skin skin = Skin.remembered(c);
        Panel panel = Panel.with(c, skin, Text.ADMIN_PROMO_DONE);
        panel.text(badge + " · " + (uses == 0 ? Text.ADMIN_PROMO_UNLIMITED
                : Text.ADMIN_PROMO_LEFT + ": " + uses));
        android.widget.TextView shown = new android.widget.TextView(c);
        shown.setText(code);
        shown.setTextColor(skin.text);
        shown.setTextSize(android.util.TypedValue.COMPLEX_UNIT_SP, 22);
        shown.setTypeface(android.graphics.Typeface.MONOSPACE, android.graphics.Typeface.BOLD);
        shown.setTextIsSelectable(true);
        shown.setGravity(android.view.Gravity.CENTER);
        int pad = Math.round(12 * c.getResources().getDisplayMetrics().density);
        shown.setPadding(0, pad, 0, pad);
        panel.view(shown);
        panel.primary(Text.ADMIN_PROMO_COPY, () -> {
            android.content.ClipboardManager clip = (android.content.ClipboardManager)
                    c.getSystemService(Context.CLIPBOARD_SERVICE);
            if (clip != null) clip.setPrimaryClip(android.content.ClipData.newPlainText("promo", code));
            Screen.say(Text.ADMIN_PROMO_COPIED);
        });
        panel.quiet(Text.CLOSE, null).show();
    }

    // ---------------------------------------------------------- the phones

    /** The phones that may use the admin, from the settings: any can be struck off. */
    static void devices(final Context c) {
        Net.away("admin devices", () -> {
            try {
                JSONObject said = AdminDevice.act("devices", null);
                MAIN.post(() -> listDevices(c, said.optJSONArray("devices")));
            } catch (AdminDevice.Refused refused) {
                if ("device".equals(refused.why)) approve(c, () -> devices(c));
                else MAIN.post(() -> say(refused.why));
            } catch (Throwable error) {
                Diary.note("admin devices: " + error);
                MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
            }
        });
    }

    private static void listDevices(final Context c, JSONArray list) {
        Panel panel = Panel.with(c, Skin.remembered(c), Text.ADMIN_DEVICES);
        panel.section(null);
        if (list != null) for (int i = 0; i < list.length(); i++) {
            final JSONObject one = list.optJSONObject(i);
            if (one == null) continue;
            String detail = one.optBoolean("this") ? Text.ADMIN_THIS
                    : one.optBoolean("approved") ? one.optString("id") : Text.ADMIN_WAITING;
            final String name = one.optString("name", "?");
            panel.item("fingerprint", name, detail, "close", () -> {
                Panel sure = Panel.with(c, Skin.remembered(c), Text.ADMIN_FORGET + "?").text(name);
                sure.primary(Text.ADMIN_FORGET, () -> Net.away("admin forget", () -> {
                    try {
                        AdminDevice.act("forget", new JSONObject().put("which", one.optString("id")));
                        MAIN.post(() -> devices(c));
                    } catch (Throwable error) {
                        Diary.note("admin forget: " + error);
                        MAIN.post(() -> Screen.say(Text.ADMIN_FAILED));
                    }
                }));
                sure.quiet(Text.CANCEL, null).show();
            });
        }
        panel.quiet(Text.CLOSE, null).show();
    }

    /** Open the main admin panel (promo codes, registered devices). */
    static void openMain(final Context c) {
        Panel panel = Panel.with(c, Skin.remembered(c), Text.ADMIN);
        panel.section(Text.ADMIN_PROMO);
        panel.item("local_offer", Text.ADMIN_PROMO, null, () -> promos(c));
        panel.section(Text.ADMIN_DEVICES);
        panel.item("fingerprint", Text.ADMIN_DEVICES, null, () -> devices(c));
        panel.quiet(Text.CLOSE, null).show();
    }
}
