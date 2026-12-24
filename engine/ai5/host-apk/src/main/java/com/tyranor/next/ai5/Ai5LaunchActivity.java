package com.tyranor.next.ai5;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.Settings;
import android.util.Log;

import java.io.File;
import java.io.IOException;
import java.util.Locale;

/**
 * 唯一外部入口（exported）。校验 GAME_DIR，必要时引导存储权限（仿 AGE）后拉起隔离在 :game 进程的游戏窗口。
 */
public class Ai5LaunchActivity extends Activity {
    public static final String ACTION_LAUNCH_AI5 = "com.tyranor.next.action.LAUNCH_AI5";
    public static final String EXTRA_GAME_DIR = "GAME_DIR";
    public static final String EXTRA_GAME = "GAME";
    public static final String EXTRA_ARGS = "ARGS";

    private static final String TAG = "TyranorAI5";
    private static final int REQUEST_WRITE = 1;

    private Intent pendingLaunch;
    private boolean askedStoragePermission;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        handleIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        pendingLaunch = null;
        askedStoragePermission = false;
        handleIntent(intent);
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (pendingLaunch != null && hasStorageAccess()) {
            Intent ready = pendingLaunch;
            pendingLaunch = null;
            launchGame(ready);
        } else if (askedStoragePermission && pendingLaunch != null) {
            pendingLaunch = null;
            showErrorAndFinish(getString(R.string.ai5_err_storage_permission));
        }
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(code, permissions, results);
        if (code != REQUEST_WRITE || pendingLaunch == null) {
            return;
        }
        if (hasStorageAccess()) {
            Intent ready = pendingLaunch;
            pendingLaunch = null;
            launchGame(ready);
            return;
        }
        if (!shouldShowRequestPermissionRationale(Manifest.permission.WRITE_EXTERNAL_STORAGE)) {
            showStoragePermissionPrompt(true);
        } else {
            pendingLaunch = null;
            showErrorAndFinish(getString(R.string.ai5_err_storage_permission));
        }
    }

    private void handleIntent(Intent intent) {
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
        // 未授权时共享存储目录可能无法通过 isDirectory 判断，先引导授权再校验存在性。
        if (!hasStorageAccess() && !isAppPrivatePath(gameDir)) {
            pendingLaunch = intent;
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R
                    && !shouldShowRequestPermissionRationale(Manifest.permission.WRITE_EXTERNAL_STORAGE)) {
                requestPermissions(new String[] {Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQUEST_WRITE);
            } else {
                showStoragePermissionPrompt(Build.VERSION.SDK_INT >= Build.VERSION_CODES.R);
            }
            return;
        }
        launchGame(intent);
    }

    private void launchGame(Intent launchIntent) {
        String gameDir = launchIntent != null ? launchIntent.getStringExtra(EXTRA_GAME_DIR) : null;
        if (gameDir == null || !isSafeAbsolutePath(gameDir)) {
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
        game.putExtras(launchIntent);
        startActivity(game);
        finish();
    }

    private boolean hasStorageAccess() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            return Environment.isExternalStorageManager();
        }
        return checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED;
    }

    /** 应用私有目录（内部数据目录与 Android/data|obb/<pkg>）无需存储权限。 */
    private boolean isAppPrivatePath(String gameDir) {
        String path;
        try {
            path = new File(gameDir).getCanonicalPath();
        } catch (IOException | RuntimeException ex) {
            path = new File(gameDir).getAbsolutePath();
        }
        path = normalizePath(path);
        if (isSameOrChild(path, normalizePath(getDataDir().getAbsolutePath()))) {
            return true;
        }
        File[] externalFilesDirs = getExternalFilesDirs(null);
        if (externalFilesDirs != null) {
            for (File root : externalFilesDirs) {
                if (root != null && isSameOrChild(path, normalizePath(root.getAbsolutePath()))) {
                    return true;
                }
            }
        }
        File externalCacheDir = getExternalCacheDir();
        if (externalCacheDir != null && isSameOrChild(path, normalizePath(externalCacheDir.getAbsolutePath()))) {
            return true;
        }
        String lower = path.toLowerCase(Locale.ROOT);
        String pkg = getPackageName().toLowerCase(Locale.ROOT);
        return lower.contains("/android/data/" + pkg + "/")
                || lower.endsWith("/android/data/" + pkg)
                || lower.contains("/android/obb/" + pkg + "/")
                || lower.endsWith("/android/obb/" + pkg);
    }

    private static String normalizePath(String path) {
        String normalized = path;
        while (normalized.length() > 1 && normalized.endsWith("/")) {
            normalized = normalized.substring(0, normalized.length() - 1);
        }
        return normalized;
    }

    private static boolean isSameOrChild(String path, String root) {
        return path.equals(root) || path.startsWith(root + "/");
    }

    private void showStoragePermissionPrompt(boolean openSettings) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(R.string.ai5_err_title)
                .setMessage(R.string.ai5_err_storage_permission)
                .setCancelable(false)
                .setPositiveButton(R.string.ai5_btn_grant_permission, (dialog, which) -> {
                    if (!openSettings) {
                        requestPermissions(new String[] {Manifest.permission.WRITE_EXTERNAL_STORAGE}, REQUEST_WRITE);
                        return;
                    }
                    askedStoragePermission = true;
                    Intent permIntent = new Intent(
                            Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
                                    ? Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION
                                    : Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                            Uri.parse("package:" + getPackageName()));
                    try {
                        startActivity(permIntent);
                    } catch (ActivityNotFoundException ex) {
                        try {
                            startActivity(new Intent(
                                    Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                    Uri.parse("package:" + getPackageName())));
                        } catch (RuntimeException ignored) {
                            pendingLaunch = null;
                            showErrorAndFinish(getString(R.string.ai5_err_storage_permission));
                        }
                    }
                })
                .setNegativeButton(R.string.ai5_btn_close, (dialog, which) -> {
                    pendingLaunch = null;
                    finish();
                })
                .show();
    }

    private void showErrorAndFinish(String message) {
        if (isFinishing() || isDestroyed()) {
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle(R.string.ai5_err_title)
                .setMessage(message)
                .setCancelable(true)
                .setOnCancelListener(dialog -> finish())
                .setPositiveButton(R.string.ai5_btn_close, (dialog, which) -> finish())
                .show();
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
