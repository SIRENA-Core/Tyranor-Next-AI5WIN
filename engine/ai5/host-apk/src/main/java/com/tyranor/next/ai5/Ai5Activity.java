package com.tyranor.next.ai5;

import android.content.Intent;
import android.util.Log;

import org.libsdl.app.SDLActivity;

import java.util.ArrayList;

/**
 * SDL2 游戏窗口（非 exported，运行在 :game 进程）。
 * 把宿主传入的 GAME_DIR / GAME / ARGS 转换为 ai5-sdl2 的命令行参数（argv[1..]）。
 */
public class Ai5Activity extends SDLActivity {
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
}
