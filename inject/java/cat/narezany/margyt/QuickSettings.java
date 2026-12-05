package cat.narezany.margyt;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.SystemClock;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * The few switches people reach for most, opened by holding Home on the capsule bar.
 *
 * It reads and writes the same settings the full screen does; nothing here is a
 * second copy. The sheet is dark on purpose, over a dim scrim, and its bottom
 * padding follows the navigation-bar inset so the last row and the button are
 * never under the system bar.
 */
final class QuickSettings {

    private QuickSettings() {}

    private interface Set {
        void set(boolean on);
    }

    static void show(Activity activity) {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) return;
        try {
            new Sheet(activity).open();
        } catch (Throwable error) {
            Diary.note("quick settings: " + error);
        }
    }

    private static final class Sheet {
        private final Activity activity;
        private final Dialog dialog;
        private final LinearLayout sheet;
        private final float density;
        private final long[] ready = {0L};

        Sheet(Activity activity) {
            this.activity = activity;
            density = activity.getResources().getDisplayMetrics().density;
            dialog = new Dialog(activity);
            dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
            dialog.setCanceledOnTouchOutside(false);

            FrameLayout root = new FrameLayout(activity);
            root.setBackgroundColor(0x99000000);
            root.setClickable(true);
            root.setOnClickListener(v -> {
                // the finger that opened the sheet is still down; its UP must not close it
                if (SystemClock.uptimeMillis() >= ready[0]) dialog.dismiss();
            });
            root.setLayoutParams(new ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

            sheet = new LinearLayout(activity);
            sheet.setOrientation(LinearLayout.VERTICAL);
            GradientDrawable back = new GradientDrawable();
            back.setColor(0xFF1C1C1F);
            back.setCornerRadii(new float[]{dp(26), dp(26), dp(26), dp(26), 0, 0, 0, 0});
            sheet.setBackground(back);
            sheet.setClickable(true);
            sheet.setOnClickListener(v -> { });
            FrameLayout.LayoutParams where = new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM);
            root.addView(sheet, where);

            build();

            root.setOnApplyWindowInsetsListener((v, insets) -> {
                int bottom = 0;
                try {
                    if (Build.VERSION.SDK_INT >= 30) {
                        bottom = insets.getInsets(WindowInsets.Type.navigationBars()).bottom;
                    } else {
                        bottom = insets.getSystemWindowInsetBottom();
                    }
                } catch (Throwable ignored) {
                }
                sheet.setPadding(dp(16), dp(14), dp(16), dp(14) + bottom);
                return insets;
            });
            root.requestApplyInsets();
            dialog.setContentView(root);
        }

        private void open() {
            dialog.show();
            ready[0] = SystemClock.uptimeMillis() + 450L;
            Window window = dialog.getWindow();
            if (window != null) {
                window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
                window.setDimAmount(0f);
                window.setStatusBarColor(Color.TRANSPARENT);
                window.setNavigationBarColor(Color.TRANSPARENT);
                if (Build.VERSION.SDK_INT >= 30) {
                    window.setDecorFitsSystemWindows(false);
                } else {
                    window.getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE
                            | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
                }
                WindowManager.LayoutParams params = window.getAttributes();
                params.width = ViewGroup.LayoutParams.MATCH_PARENT;
                params.height = ViewGroup.LayoutParams.MATCH_PARENT;
                params.gravity = Gravity.BOTTOM;
                window.setAttributes(params);
            }
            sheet.setTranslationY(dp(36));
            sheet.animate().translationY(0f).setDuration(220L).start();
        }

        private void build() {
            View grabber = new View(activity);
            GradientDrawable grab = new GradientDrawable();
            grab.setColor(0x66FFFFFF);
            grab.setCornerRadius(dp(2));
            grabber.setBackground(grab);
            LinearLayout.LayoutParams grabWhere = new LinearLayout.LayoutParams(dp(38), dp(4));
            grabWhere.gravity = Gravity.CENTER_HORIZONTAL;
            grabWhere.bottomMargin = dp(12);
            sheet.addView(grabber, grabWhere);

            TextView title = new TextView(activity);
            title.setText(Local.of("Быстрые настройки"));
            title.setTextColor(0xFFFFFFFF);
            title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 22);
            title.setTypeface(android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL));
            sheet.addView(title);

            TextView note = new TextView(activity);
            note.setText(Local.of("Самое нужное под рукой"));
            note.setTextColor(0x99FFFFFF);
            note.setTextSize(TypedValue.COMPLEX_UNIT_SP, 13);
            LinearLayout.LayoutParams noteWhere = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            noteWhere.bottomMargin = dp(10);
            sheet.addView(note, noteWhere);

            LinearLayout list = new LinearLayout(activity);
            list.setOrientation(LinearLayout.VERTICAL);
            GradientDrawable cardBack = new GradientDrawable();
            cardBack.setColor(0xFF252529);
            cardBack.setCornerRadius(dp(20));
            list.setBackground(cardBack);

            addToggle(list, "download", Text.NO_WATERMARK,
                    Local.of("Видео без водяного знака"), Download.isEnabled(), Download::setEnabled, true);
            addToggle(list, "favorite_border", Text.BADGES_ON,
                    Local.of("Показывать значки и градиент"), Badges.isEnabled(), Badges::setEnabled, true);
            addToggle(list, "tune", Local.of("Капсула навигации"),
                    Local.of("Нижняя панель одной капсулой"), NavBar.isEnabled(), NavBar::setEnabled, false);
            addToggle(list, "palette", Text.THEME,
                    Local.of("Цвета TikTok из обоев"), Themes.isEnabled(), Themes::setEnabled, true);
            addToggle(list, "fast_forward", Local.of("Пропуск рекламы"),
                    Local.of("Пропускать отмеченную рекламу"), SponsorBlock.enabled(),
                    on -> SponsorBlock.set(SponsorBlock.KEY_ON, on), false);
            addToggle(list, "visibility_off", Text.DIM,
                    Local.of("Приглушение по глазу"), Dim.isConfigured(), Dim::setEnabled, false);
            addToggle(list, "animation", Local.of("Защита от укачивания"),
                    Local.of("Точки по краям экрана"), MotionCues.enabled(),
                    on -> MotionCues.setEnabled(activity, on), false);
            addToggle(list, "account_circle", Text.AVATAR_SPIN,
                    Local.of("Форма аватарки вращается"), AvatarShape.spins(),
                    on -> AvatarShape.setSpin(activity, on), false);
            addToggle(list, "animation", Text.FUN_TILCAYO_RUN,
                    Local.of("Манулы бегают внизу экрана"), TilcayoRun.isOn(activity),
                    on -> TilcayoRun.set(activity, on), false);
            sheet.addView(list);

            TextView all = new TextView(activity);
            all.setText(Local.of("Все настройки TikTok Pulse"));
            all.setTextColor(onAccent(Accent.colour()));
            all.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
            all.setTypeface(android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL));
            all.setGravity(Gravity.CENTER);
            all.setPadding(dp(16), dp(14), dp(16), dp(14));
            GradientDrawable button = new GradientDrawable();
            button.setColor(Accent.colour());
            button.setCornerRadius(dp(22));
            all.setBackground(button);
            all.setOnClickListener(v -> {
                dialog.dismiss();
                try {
                    activity.startActivity(new Intent(activity, SettingsActivity.class));
                } catch (Throwable ignored) {
                }
            });
            Motion.press(all);
            LinearLayout.LayoutParams allWhere = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            allWhere.topMargin = dp(12);
            sheet.addView(all, allWhere);
        }

        private void addToggle(LinearLayout list, String icon, String title, String detail,
                               boolean on, final Set setter, boolean dividerAbove) {
            if (dividerAbove) {
                View line = new View(activity);
                line.setBackgroundColor(0x18FFFFFF);
                list.addView(line, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(1))));
            }
            LinearLayout row = new LinearLayout(activity);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(12), dp(9), dp(12), dp(9));

            ImageView badge = new ImageView(activity);
            badge.setImageDrawable(SettingsGlyph.make(icon, Accent.colour()));
            badge.setPadding(dp(9), dp(9), dp(9), dp(9));
            GradientDrawable badgeBack = new GradientDrawable();
            badgeBack.setShape(GradientDrawable.OVAL);
            badgeBack.setColor((Accent.colour() & 0xFFFFFF) | 0x33000000);
            badge.setBackground(badgeBack);
            LinearLayout.LayoutParams badgeWhere = new LinearLayout.LayoutParams(dp(40), dp(40));
            badgeWhere.rightMargin = dp(12);
            row.addView(badge, badgeWhere);

            LinearLayout words = new LinearLayout(activity);
            words.setOrientation(LinearLayout.VERTICAL);
            TextView name = new TextView(activity);
            name.setText(title);
            name.setTextColor(0xFFFFFFFF);
            name.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
            name.setSingleLine(true);
            name.setEllipsize(android.text.TextUtils.TruncateAt.END);
            words.addView(name);
            TextView why = new TextView(activity);
            why.setText(detail);
            why.setTextColor(0x99FFFFFF);
            why.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12.5f);
            why.setSingleLine(true);
            why.setEllipsize(android.text.TextUtils.TruncateAt.END);
            words.addView(why);
            row.addView(words, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f));

            M3Switch toggle = new M3Switch(activity);
            toggle.colours(Accent.colour(), 0x99FFFFFF, 0xFF252529);
            toggle.setChecked(on);
            toggle.setContentDescription(title);
            toggle.setOnChanged(setter::set);
            row.addView(toggle, new LinearLayout.LayoutParams(dp(52), dp(32)));
            row.setOnClickListener(v -> toggle.performClick());
            list.addView(row);
        }

        private int onAccent(int colour) {
            int red = (colour >> 16) & 0xFF, green = (colour >> 8) & 0xFF, blue = colour & 0xFF;
            return (red * 299 + green * 587 + blue * 114) / 1000 > 150 ? 0xFF111111 : 0xFFFFFFFF;
        }

        private int dp(float value) {
            return Math.round(value * density);
        }
    }
}
