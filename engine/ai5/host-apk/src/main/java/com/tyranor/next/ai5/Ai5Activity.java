package com.tyranor.next.ai5;

import android.app.Dialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Bundle;
import android.util.Log;
import android.util.SparseArray;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.libsdl.app.SDLActivity;

import java.util.ArrayList;

/**
 * SDL2 游戏窗口（非 exported，运行在 :game 进程）。
 * 把宿主传入的 GAME_DIR / GAME / ARGS 转换为 ai5-sdl2 的命令行参数（argv[1..]）。
 */
public class Ai5Activity extends SDLActivity {
    // MD3 深色基线配色（无需引入 AndroidX / Material 组件库）
    private static final int MD3_SURFACE_CONTAINER_HIGH = 0xFF2B2930;
    private static final int MD3_ON_SURFACE = 0xFFE6E0E9;
    private static final int MD3_ON_SURFACE_VARIANT = 0xFFCAC4D0;
    private static final int MD3_PRIMARY = 0xFFD0BCFF;
    private static final int MD3_SECONDARY_CONTAINER = 0xFF4A4458;
    private static final int MD3_ON_SECONDARY_CONTAINER = 0xFFE8DEF8;
    @Override
    protected String[] getLibraries() {
        return new String[] {
            "SDL2",
            "SDL2_ttf",
            "SDL2_mixer",
            "main"
        };
    }

    /**
     * ai5-sdl2 以 SDL_WINDOW_RESIZABLE 创建窗口，SDL 默认会把方向设为 FULL_USER 跟随传感器。
     * AI5 游戏为 4:3 横屏，这里固定为左右翻转的横屏（SENSOR_LANDSCAPE）。
     */
    @Override
    public void setOrientationBis(int w, int h, boolean resizable, String hint) {
        super.setOrientationBis(w, h, false, "LandscapeLeft LandscapeRight");
    }

    @Override
    protected String[] getArguments() {
        ArrayList<String> args = new ArrayList<>();
        String game = getIntent().getStringExtra(Ai5LaunchActivity.EXTRA_GAME);
        if (game != null && !game.isEmpty()) {
            args.add("--game");
            args.add(game);
        }
        String extra = getIntent().getStringExtra(Ai5LaunchActivity.EXTRA_ARGS);
        if (extra != null && !extra.isEmpty()) {
            for (String token : extra.trim().split("\\s+")) {
                if (!token.isEmpty()) {
                    args.add(token);
                }
            }
        }
        String gameDir = getIntent().getStringExtra(Ai5LaunchActivity.EXTRA_GAME_DIR);
        if (gameDir != null && !gameDir.isEmpty()) {
            args.add(gameDir);
        }
        return args.toArray(new String[0]);
    }

    /**
     * 供引擎 restart() 经 JNI 调用（补丁 0003）：以原启动参数重新拉起游戏窗口并退出当前进程。
     * Android 上 execv 不可用，臭作（shuusaku）的「Restart」菜单依赖此方法。
     */
    public void relaunchGame() {
        Log.i("TyranorAI5", "relaunchGame");
        Intent relaunch = new Intent(this, Ai5LaunchActivity.class);
        relaunch.setAction(Ai5LaunchActivity.ACTION_LAUNCH_AI5);
        relaunch.putExtras(getIntent());
        relaunch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TASK);
        startActivity(relaunch);
        finish();
        android.os.Process.killProcess(android.os.Process.myPid());
    }

    private float dp(float value) {
        return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value,
                getResources().getDisplayMetrics());
    }

    /**
     * 复写 SDLActivity 的弹窗创建逻辑，改为 MD3 风格 Dialog（错误/确认等所有 SDL 消息框，
     * 基类 messageboxShowMessageBox 的线程阻塞与返回值语义保持不变）。
     */
    @Override
    protected void messageboxCreateAndShow(Bundle args) {
        final String title = args.getString("title");
        final String message = args.getString("message");
        final int[] buttonFlags = args.getIntArray("buttonFlags");
        final int[] buttonIds = args.getIntArray("buttonIds");
        final String[] buttonTexts = args.getStringArray("buttonTexts");
        if (buttonFlags == null || buttonIds == null || buttonTexts == null) {
            return;
        }

        final Dialog dialog = new Dialog(this, android.R.style.Theme_Material_Dialog);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCancelable(false);
        dialog.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override
            public void onDismiss(DialogInterface d) {
                synchronized (messageboxSelection) {
                    messageboxSelection.notify();
                }
            }
        });

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = (int) dp(24);
        root.setPadding(pad, pad, pad, pad);
        GradientDrawable background = new GradientDrawable();
        background.setColor(MD3_SURFACE_CONTAINER_HIGH);
        background.setCornerRadius(dp(28));
        root.setBackground(background);

        boolean hasTitle = title != null && !title.isEmpty();
        boolean hasMessage = message != null && !message.isEmpty();
        if (hasTitle) {
            TextView titleView = new TextView(this);
            titleView.setText(title);
            titleView.setTextColor(MD3_ON_SURFACE);
            titleView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 24);
            titleView.setTypeface(Typeface.create("sans-serif", Typeface.NORMAL));
            titleView.setIncludeFontPadding(false);
            root.addView(titleView, new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        }
        if (hasMessage) {
            TextView messageView = new TextView(this);
            messageView.setText(message);
            messageView.setTextColor(MD3_ON_SURFACE_VARIANT);
            messageView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            messageView.setLineSpacing(dp(4), 1.0f);
            messageView.setIncludeFontPadding(false);
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            if (hasTitle) {
                lp.topMargin = (int) dp(16);
            }
            root.addView(messageView, lp);
        }

        final SparseArray<TextView> keyMapping = new SparseArray<>();
        LinearLayout buttonRow = new LinearLayout(this);
        buttonRow.setOrientation(LinearLayout.HORIZONTAL);
        buttonRow.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
        for (int i = 0; i < buttonTexts.length; i++) {
            final int id = buttonIds[i];
            boolean emphasized = (buttonFlags[i] & 0x00000001) != 0 || buttonTexts.length == 1;
            TextView button = createMd3Button(buttonTexts[i], emphasized);
            button.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    messageboxSelection[0] = id;
                    dialog.dismiss();
                }
            });
            if ((buttonFlags[i] & 0x00000001) != 0) {
                keyMapping.put(KeyEvent.KEYCODE_ENTER, button);
            }
            if ((buttonFlags[i] & 0x00000002) != 0) {
                keyMapping.put(KeyEvent.KEYCODE_ESCAPE, button);
            }
            LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, (int) dp(40));
            if (i > 0) {
                blp.leftMargin = (int) dp(8);
            }
            buttonRow.addView(button, blp);
        }
        if (buttonTexts.length > 0) {
            LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
            rowLp.topMargin = (int) dp(24);
            root.addView(buttonRow, rowLp);
        }

        dialog.setContentView(root);
        dialog.setOnKeyListener(new DialogInterface.OnKeyListener() {
            @Override
            public boolean onKey(DialogInterface d, int keyCode, KeyEvent event) {
                TextView button = keyMapping.get(keyCode);
                if (button != null) {
                    if (event.getAction() == KeyEvent.ACTION_UP) {
                        button.performClick();
                    }
                    return true;
                }
                return false;
            }
        });
        dialog.show();

        Window window = dialog.getWindow();
        if (window != null) {
            window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
            int screenWidth = getResources().getDisplayMetrics().widthPixels;
            int maxWidth = (int) dp(560);
            int width = Math.min(Math.max(screenWidth - (int) dp(48), (int) dp(280)), maxWidth);
            window.setLayout(width, ViewGroup.LayoutParams.WRAP_CONTENT);
            window.setDimAmount(0.5f);
            window.addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND);
            window.setGravity(Gravity.CENTER);
        }
    }

    private TextView createMd3Button(String text, boolean emphasized) {
        TextView button = new TextView(this);
        button.setText(text);
        button.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setLetterSpacing(0.01f);
        button.setGravity(Gravity.CENTER);
        button.setClickable(true);
        button.setFocusable(true);
        button.setSingleLine(true);
        button.setIncludeFontPadding(false);
        int hPad = (int) dp(20);
        button.setPadding(hPad, 0, hPad, 0);

        GradientDrawable mask = new GradientDrawable();
        mask.setColor(Color.WHITE);
        mask.setCornerRadius(dp(20));
        if (emphasized) {
            GradientDrawable shape = new GradientDrawable();
            shape.setColor(MD3_SECONDARY_CONTAINER);
            shape.setCornerRadius(dp(20));
            button.setTextColor(MD3_ON_SECONDARY_CONTAINER);
            button.setBackground(new RippleDrawable(
                    ColorStateList.valueOf(0x33E8DEF8), shape, mask));
        } else {
            button.setTextColor(MD3_PRIMARY);
            button.setBackground(new RippleDrawable(
                    ColorStateList.valueOf(0x33D0BCFF), null, mask));
        }
        return button;
    }
}
