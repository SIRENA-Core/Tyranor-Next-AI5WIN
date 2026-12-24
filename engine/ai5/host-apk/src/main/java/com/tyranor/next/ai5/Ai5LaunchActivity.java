package com.tyranor.next.ai5;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.util.Log;

import java.io.File;

/**
 * 唯一外部入口（exported）。校验 GAME_DIR 后拉起隔离在 :game 进程的游戏窗口。
 */
public class Ai5LaunchActivity extends Activity {
    public static final String ACTION_LAUNCH_AI5 = "com.tyranor.next.action.LAUNCH_AI5";
    public static final String EXTRA_GAME_DIR = "GAME_DIR";
    public static final String EXTRA_GAME = "GAME";
    public static final String EXTRA_ARGS = "ARGS";

    private static final String TAG = "TyranorAI5";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        String gameDir = intent != null ? intent.getStringExtra(EXTRA_GAME_DIR) : null;
        if (gameDir == null || gameDir.isEmpty()) {
            Log.e(TAG, "Missing GAME_DIR");
            finish();
            return;
        }
        if (!isSafeAbsolutePath(gameDir)) {
            Log.e(TAG, "Invalid GAME_DIR: " + gameDir);
            finish();
            return;
        }
        File dir = new File(gameDir);
        if (!dir.isDirectory()) {
            Log.e(TAG, "GAME_DIR is not a directory: " + gameDir);
            finish();
            return;
        }
        Intent game = new Intent(this, Ai5Activity.class);
        game.putExtras(intent);
        startActivity(game);
        finish();
    }

    /** 只接受绝对路径，拒绝 . / .. 段与控制字符。 */
    static boolean isSafeAbsolutePath(String path) {
        if (path == null || path.isEmpty() || !path.startsWith("/")) {
            return false;
        }
        for (int i = 0; i < path.length(); i++) {
            char c = path.charAt(i);
            if (c < 0x20 || c == 0x7f) {
                return false;
            }
        }
        for (String segment : path.split("/")) {
            if (segment.equals(".") || segment.equals("..")) {
                return false;
            }
        }
        return true;
    }
}
