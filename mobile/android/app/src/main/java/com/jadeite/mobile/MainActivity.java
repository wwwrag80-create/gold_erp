package com.jadeite.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.graphics.Canvas;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.print.PrintAttributes;
import android.print.PrintDocumentAdapter;
import android.print.PrintManager;
import android.provider.DocumentsContract;
import android.provider.MediaStore;
import android.provider.Settings;
import android.util.Base64;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.window.OnBackInvokedDispatcher;
import android.widget.Toast;

import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import androidx.webkit.WebViewAssetLoader;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * ÀUR — حسابات الذهب للمندوب (الجوال): الواجهة كلها صفحاتٌ داخل التطبيق (assets/web) تُعرض في
 * WebView، وبياناتها في الجوال (IndexedDB). هذا الملف يضيف ما لا تقدر عليه
 * الصفحة وحدها: المشاركة صورةً، والطباعة وحفظ PDF، والنسخ الاحتياطي في
 * مجلدٍ خارج التطبيق (يبقى بعد حذفه)، والتحديث من GitHub.
 */
public class MainActivity extends Activity {

    static final String HOST = "appassets.androidplatform.net";
    static final String BASE = "https://" + HOST + "/assets/web/";
    static final String EXTRA_UPDATE = "jadeite.update";
    static final int REQ_PICK = 11;
    static final int REQ_SAVE = 12;
    static final int REQ_TREE = 13;
    static final int REQ_RESTORE = 14;
    static final int REQ_NOTIFY = 15;

    WebView web;
    FrameLayout root;
    Ads ads;                        // شريط AdMob أسفل الشاشة (Ads.java)
    WebViewAssetLoader loader;
    ValueCallback<Uri[]> pickCallback;
    Uri cameraUri;                  // صورة الكاميرا المنتظرة لاختيار «صورة الطقم»
    File cameraFile;                // ملفّها — ويُحفظ مساره فيبقى ولو أُغلق التطبيق في الخلفية
    String pendingCameraB64;        // صورة كاميرا وصلت والصفحة لم تجهز بعد
    byte[] pendingSave;
    WebView printView;              // يبقى حيّاً حتى تنتهي الطباعة
    boolean pageReady;
    boolean openUpdateWhenReady;
    File pendingInstall;            // ينتظر إذن «تثبيت التطبيقات» من الإعدادات
    final Handler ui = new Handler(Looper.getMainLooper());
    final ExecutorService bg = Executors.newSingleThreadExecutor();
    final ExecutorService backupQ = Executors.newSingleThreadExecutor();

    boolean debuggable() {
        return (getApplicationInfo().flags & ApplicationInfo.FLAG_DEBUGGABLE) != 0;
    }

    @Override
    protected void onCreate(Bundle state) {
        // لالتقاط صفحة المستند كاملةً صورةً — قبل إنشاء أي WebView
        WebView.enableSlowWholeDocumentDraw();
        super.onCreate(state);
        // نسخة الاختبار وحدها (debuggable) تُفحص صفحاتها آلياً من الحاسب
        if (debuggable()) WebView.setWebContentsDebuggingEnabled(true);
        loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();

        root = new FrameLayout(this);
        web = new WebView(this);
        root.addView(web, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        // الصفحة فوق، وشريط الإعلان تحتها (مطويٌّ حتى يصل إعلان) — لا يغطّي شيئاً منها
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.addView(root, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        FrameLayout adBar = new FrameLayout(this);
        adBar.setBackgroundColor(getColor(R.color.surface));
        page.addView(adBar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        setContentView(page);
        ads = new Ads(this, adBar);
        edgeToEdge(page);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setTextZoom(100);
        // 1.17: مظهرٌ فاتح ثابت — لا يُعتِّم النظامُ الصفحةَ في الوضع الليلي
        try {
            if (Build.VERSION.SDK_INT >= 29 && Build.VERSION.SDK_INT < 33) s.setForceDark(WebSettings.FORCE_DARK_OFF);
            if (Build.VERSION.SDK_INT >= 33) s.setAlgorithmicDarkeningAllowed(false);
        } catch (Throwable ignored) { /* WebView قديم */ }
        web.setWebViewClient(new LocalClient(() -> {
            pageReady = true;
            if (openUpdateWhenReady) {
                openUpdateWhenReady = false;
                emit("openUpdate", new JSONObject());
            }
            if (pendingCameraB64 != null) {
                final String b64 = pendingCameraB64;
                pendingCameraB64 = null;
                // بعد أن تُرسم شاشة الفاتورة من مسوّدتها
                ui.postDelayed(() -> emit("cameraPhoto", obj("b64", b64)), 1500);
            }
        }));
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (pickCallback != null) pickCallback.onReceiveValue(null);
                pickCallback = callback;
                cameraUri = null;
                cameraFile = null;
                String[] acc = params.getAcceptTypes();
                boolean image = acc != null && acc.length > 0 && acc[0] != null && acc[0].startsWith("image");
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType(image ? "image/*" : "*/*");
                // صور الطقم: أكثر من صورةٍ من المعرض في مرّةٍ واحدة
                if (image && params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE) {
                    i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true);
                }
                Intent chooser = Intent.createChooser(i, image ? Lang.t(MainActivity.this, "صورة الطقم", "Set photo") : Lang.t(MainActivity.this, "اختر ملف النسخة الاحتياطية", "Choose the backup file"));
                if (image) {
                    // الكاميرا بجانب المعرض: الصورة تُكتب في ملفٍ مؤقت داخل التطبيق
                    try {
                        File dir = new File(getCacheDir(), "camera");
                        if (!dir.exists()) dir.mkdirs();
                        File[] old = dir.listFiles();
                        if (old != null) for (File x : old) x.delete();
                        File f = new File(dir, "shot-" + System.currentTimeMillis() + ".jpg");
                        cameraUri = FileProvider.getUriForFile(MainActivity.this, getPackageName() + ".files", f);
                        cameraFile = f;
                        // بعض الجوالات تُغلق التطبيق في الخلفية والكاميرا مفتوحة (ذاكرةٌ قليلة):
                        // مسار الصورة يُحفظ فتصل الصورة ولو أُعيد فتحه
                        getSharedPreferences("camera", MODE_PRIVATE).edit()
                                .putString("path", f.getAbsolutePath()).apply();
                        Intent cam = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
                        cam.putExtra(MediaStore.EXTRA_OUTPUT, cameraUri);
                        cam.setClipData(ClipData.newRawUri("", cameraUri));
                        cam.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        if (cam.resolveActivity(getPackageManager()) != null) {
                            chooser.putExtra(Intent.EXTRA_INITIAL_INTENTS, new Intent[]{cam});
                        } else { cameraUri = null; cameraFile = null; }
                    } catch (Exception e) {
                        cameraUri = null;
                        cameraFile = null;
                    }
                }
                try {
                    startActivityForResult(chooser, REQ_PICK);
                } catch (ActivityNotFoundException e) {
                    pickCallback = null;
                    return false;
                }
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "AndroidBridge");
        if (state != null) web.restoreState(state);
        else web.loadUrl(BASE + "index.html");

        if (BuildConfig.SELF_UPDATE) {
            Updater.ensureChannel(this);
            Updater.schedule(this);
        } else {
            Updater.cancel(this);
        }
        ads.start();
        // الرجوع (أندرويد 13+ بالإيماءة الجديدة): صفحةٌ للوراء، أو إلى الخلفية كما كان
        if (Build.VERSION.SDK_INT >= 33) {
            getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, this::goBack);
        }
        // النشر خرج من التطبيق (إلى GitHub): لا يبقى مفتاح نشرٍ قديم في أي جوال
        getSharedPreferences("publisher", MODE_PRIVATE).edit().clear().apply();
        handleIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        handleIntent(intent);
    }

    void handleIntent(Intent i) {
        if (i == null || !i.getBooleanExtra(EXTRA_UPDATE, false)) return;
        i.removeExtra(EXTRA_UPDATE);
        if (pageReady) emit("openUpdate", new JSONObject());
        else openUpdateWhenReady = true;
    }

    @Override
    protected void onPause() {
        ads.pause();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        ads.destroy();
        super.onDestroy();
    }

    @Override
    protected void onResume() {
        super.onResume();
        ads.resume();
        // رجع من إعداد «السماح بالتثبيت» — يُكمل التثبيت إن أُذن له
        if (pendingInstall != null && canInstall()) {
            File f = pendingInstall;
            pendingInstall = null;
            launchInstall(f);
        }
    }

    /** حدثٌ من الأصل إلى الصفحة: window.__native(اسم، بيانات). */
    void emit(String event, JSONObject data) {
        ui.post(() -> web.evaluateJavascript("window.__native&&window.__native("
                + JSONObject.quote(event) + "," + data.toString() + ")", null));
    }

    /** مصادر سعر الذهب المسموحة — كشريط البرنامج (`ui/widgets/gold_price.py`). */
    static boolean goldSourceAllowed(String url) {
        return url.startsWith("https://api.gold-api.com/")
                || url.startsWith("https://api.metalpriceapi.com/")
                || url.startsWith("https://data-asg.goldprice.org/");
    }

    static double fetchGold(String url, JSONArray path) throws Exception {
        java.net.HttpURLConnection c = (java.net.HttpURLConnection) new java.net.URL(url).openConnection();
        c.setConnectTimeout(6000);
        c.setReadTimeout(6000);
        c.setRequestProperty("User-Agent", "Mozilla/5.0");
        c.setRequestProperty("Accept", "application/json");
        try {
            int code = c.getResponseCode();
            if (code != 200) throw new Exception("HTTP " + code);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try (java.io.InputStream in = c.getInputStream()) {
                byte[] buf = new byte[8192];
                int n;
                while ((n = in.read(buf)) > 0 && out.size() < 262144) out.write(buf, 0, n);
            }
            Object cur = new org.json.JSONTokener(out.toString("UTF-8")).nextValue();
            for (int i = 0; i < path.length(); i++) {
                Object k = path.get(i);
                if (k instanceof Number) cur = ((JSONArray) cur).get(((Number) k).intValue());
                else cur = ((JSONObject) cur).get(String.valueOf(k));
            }
            double v = cur instanceof Number ? ((Number) cur).doubleValue() : Double.parseDouble(String.valueOf(cur));
            return (v > 0 && !Double.isNaN(v) && !Double.isInfinite(v)) ? v : 0;
        } finally {
            c.disconnect();
        }
    }

    static JSONObject obj(Object... kv) {
        JSONObject o = new JSONObject();
        try {
            for (int i = 0; i + 1 < kv.length; i += 2) o.put(String.valueOf(kv[i]), kv[i + 1]);
        } catch (Exception ignored) { }
        return o;
    }

    /** يخدم ملفات الواجهة من داخل التطبيق، ويفتح ما سواها (اتصال، واتساب) خارجه. */
    class LocalClient extends WebViewClient {
        final Runnable onLoaded;

        LocalClient(Runnable onLoaded) { this.onLoaded = onLoaded; }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
            return loader.shouldInterceptRequest(req.getUrl());
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest req) {
            Uri u = req.getUrl();
            if (HOST.equals(u.getHost())) return false;
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, u));
            } catch (ActivityNotFoundException e) {
                toast(Lang.t(MainActivity.this, "لا يوجد تطبيق يفتح هذا الرابط", "No app can open this link"));
            }
            return true;
        }

        @Override
        public void onPageFinished(WebView view, String url) {
            if (onLoaded != null) onLoaded.run();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        goBack();
    }

    void goBack() {
        if (web.canGoBack()) web.goBack();
        else moveTaskToBack(true);
    }

    /**
     * أندرويد 15+ يرسم التطبيق تحت شريطي النظام (API 35/36): الصفحة تُزاح عنهما
     * وعن لوحة المفاتيح بقدرهما، وما تحتهما بلون الشريط (surface) — فيبقى المظهر
     * كما كان على كل الإصدارات.
     */
    void edgeToEdge(View page) {
        WindowCompat.setDecorFitsSystemWindows(getWindow(), false);
        page.setBackgroundColor(getColor(R.color.surface));
        boolean night = (getResources().getConfiguration().uiMode
                & android.content.res.Configuration.UI_MODE_NIGHT_MASK)
                == android.content.res.Configuration.UI_MODE_NIGHT_YES;
        WindowInsetsControllerCompat c = new WindowInsetsControllerCompat(getWindow(), page);
        c.setAppearanceLightStatusBars(!night);
        c.setAppearanceLightNavigationBars(!night);
        ViewCompat.setOnApplyWindowInsetsListener(page, (v, wi) -> {
            Insets bars = wi.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
            Insets ime = wi.getInsets(WindowInsetsCompat.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, Math.max(bars.bottom, ime.bottom));
            return WindowInsetsCompat.CONSUMED;
        });
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        Uri uri = data == null ? null : data.getData();
        if (req == REQ_PICK) {
            // ══ صورة الكاميرا (1.13.2) ══ ملفّنا وقد كُتبت فيه الصورة هو المصدر أولاً: بعض
            // الكاميرات تُعيد مع الصورة رابطاً لمعرضها لا يُقرأ من التطبيق، وبعضها لا تكتب في
            // الملف وتُعيد صورةً مصغّرة في «data»، وبعض الجوالات تُغلق التطبيق في الخلفية
            // والكاميرا مفتوحة فيضيع رابط الاختيار — فتصل الصورة الصفحةَ حدثاً
            File cf = cameraFile;
            if (cf == null) {
                String cp = getSharedPreferences("camera", MODE_PRIVATE).getString("path", null);
                if (cp != null) cf = new File(cp);
            }
            boolean camOk = cf != null && cf.exists() && cf.length() > 0;
            if (!camOk && res == RESULT_OK && cf != null && data != null && data.getExtras() != null) {
                try {
                    Object bm = data.getExtras().get("data");
                    if (bm instanceof Bitmap) {
                        try (FileOutputStream fo = new FileOutputStream(cf)) {
                            ((Bitmap) bm).compress(Bitmap.CompressFormat.JPEG, 92, fo);
                        }
                        camOk = cf.length() > 0;
                    }
                } catch (Exception ignore) { /* لا صورة */ }
            }
            if (pickCallback != null) {
                Uri[] got = null;
                if (res == RESULT_OK) {
                    ArrayList<Uri> list = new ArrayList<>();
                    if (camOk) {
                        list.add(FileProvider.getUriForFile(this, getPackageName() + ".files", cf));
                    } else {
                        // عدة صور من المعرض تأتي في ClipData، والواحدة في getData
                        ClipData clip = data == null ? null : data.getClipData();
                        if (clip != null) {
                            for (int k = 0; k < clip.getItemCount() && list.size() < 10; k++) {
                                Uri u = clip.getItemAt(k).getUri();
                                if (u != null && !u.equals(cameraUri) && !list.contains(u)) list.add(u);
                            }
                        }
                        if (list.isEmpty() && uri != null && !uri.equals(cameraUri)) list.add(uri);
                    }
                    if (!list.isEmpty()) got = list.toArray(new Uri[0]);
                }
                pickCallback.onReceiveValue(got);
                pickCallback = null;
            } else if (res == RESULT_OK && camOk) {
                final File shot = cf;
                bg.execute(() -> {
                    String b64 = scaledJpegB64(shot, 1800);
                    if (b64 == null) return;
                    ui.post(() -> {
                        if (pageReady) ui.postDelayed(() -> emit("cameraPhoto", obj("b64", b64)), 1500);
                        else pendingCameraB64 = b64;
                    });
                });
            }
            cameraUri = null;
            cameraFile = null;
            getSharedPreferences("camera", MODE_PRIVATE).edit().remove("path").apply();
        } else if (req == REQ_SAVE) {
            byte[] bytes = pendingSave;
            pendingSave = null;
            if (res != RESULT_OK || uri == null || bytes == null) return;
            try (OutputStream os = getContentResolver().openOutputStream(uri)) {
                if (os == null) throw new Exception("تعذّر فتح الملف");
                os.write(bytes);
                toast(Lang.t(MainActivity.this, "حُفظت النسخة الاحتياطية", "Backup saved"));
            } catch (Exception e) {
                toast(Lang.t(MainActivity.this, "تعذّر الحفظ: ", "Couldn't save: ") + e.getMessage());
            }
        } else if (req == REQ_TREE) {
            if (res != RESULT_OK || uri == null) {
                emit("backupFolder", obj("ok", false));
                return;
            }
            try {
                BackupFolder.set(this, uri);
                emit("backupFolder", obj("ok", true, "name", BackupFolder.name(this)));
            } catch (Exception e) {
                emit("backupFolder", obj("ok", false, "error", String.valueOf(e.getMessage())));
            }
        } else if (req == REQ_RESTORE) {
            if (res != RESULT_OK || uri == null) {
                emit("restore", obj("ok", false));
                return;
            }
            bg.execute(() -> {
                try {
                    BackupFolder.set(this, uri);
                    String[] r = BackupFolder.readLatest(this, uri);
                    if (r == null) {
                        emit("restore", obj("ok", false, "error",
                                "لا توجد نسخةٌ من بيانات التطبيق في هذا المجلد", "name", BackupFolder.name(this)));
                    } else {
                        emit("restore", obj("ok", true, "file", r[0], "text", r[1], "name", BackupFolder.name(this)));
                    }
                } catch (Exception e) {
                    emit("restore", obj("ok", false, "error", String.valueOf(e.getMessage())));
                }
            });
        }
    }

    void toast(String msg) {
        ui.post(() -> Toast.makeText(MainActivity.this, msg, Toast.LENGTH_LONG).show());
    }

    /** صورة الكاميرا مصغّرةً (أطول ضلعٍ `max`) ومستقيمةً حسب اتجاه التصوير — JPEG بـBase64. */
    static String scaledJpegB64(File f, int max) {
        try {
            BitmapFactory.Options o = new BitmapFactory.Options();
            o.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(f.getAbsolutePath(), o);
            int sample = 1;
            while (Math.max(o.outWidth, o.outHeight) / sample > max * 2) sample *= 2;
            BitmapFactory.Options o2 = new BitmapFactory.Options();
            o2.inSampleSize = sample;
            Bitmap bm = BitmapFactory.decodeFile(f.getAbsolutePath(), o2);
            if (bm == null) return null;
            float scale = Math.min(1f, (float) max / Math.max(bm.getWidth(), bm.getHeight()));
            Matrix m = new Matrix();
            m.postScale(scale, scale);
            int rot = 0;
            try {
                int or = new ExifInterface(f.getAbsolutePath()).getAttributeInt(
                        ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
                rot = or == ExifInterface.ORIENTATION_ROTATE_90 ? 90
                        : or == ExifInterface.ORIENTATION_ROTATE_180 ? 180
                        : or == ExifInterface.ORIENTATION_ROTATE_270 ? 270 : 0;
            } catch (Exception ignore) { /* بلا اتجاه */ }
            if (rot != 0) m.postRotate(rot);
            Bitmap out = Bitmap.createBitmap(bm, 0, 0, bm.getWidth(), bm.getHeight(), m, true);
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            out.compress(Bitmap.CompressFormat.JPEG, 85, bo);
            return Base64.encodeToString(bo.toByteArray(), Base64.NO_WRAP);
        } catch (Throwable e) {
            return null;
        }
    }

    File shareFile(String name, byte[] bytes) throws Exception {
        File dir = new File(getCacheDir(), "share");
        if (!dir.exists() && !dir.mkdirs()) throw new Exception("تعذّر تجهيز الملف");
        File f = new File(dir, name.replaceAll("[\\\\/:*?\"<>|]", "_"));
        try (FileOutputStream fo = new FileOutputStream(f)) {
            fo.write(bytes);
        }
        return f;
    }

    void sendFile(File f, String mime, String title) {
        Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType(mime);
        i.putExtra(Intent.EXTRA_STREAM, uri);
        // ClipData مع الإذن: نافذة المشاركة نفسها تقرأ الملف فتعرض معاينته،
        // والتطبيق المستقبِل (واتساب…) يقرؤه كذلك
        i.setClipData(ClipData.newRawUri(f.getName(), uri));
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(i, title));
    }

    /** صفحة المستند في WebView مخفيٍّ خلف الواجهة — للطباعة أو للالتقاط صورةً. */
    WebView hiddenPage(String html, int widthPx, Runnable onLoaded) {
        WebView v = new WebView(this);
        v.getSettings().setJavaScriptEnabled(false);
        v.getSettings().setTextZoom(100);
        v.getSettings().setUseWideViewPort(true);
        v.getSettings().setLoadWithOverviewMode(true);
        v.setBackgroundColor(Color.WHITE);
        v.setWebViewClient(new LocalClient(onLoaded));
        root.addView(v, 0, new FrameLayout.LayoutParams(widthPx, ViewGroup.LayoutParams.WRAP_CONTENT));
        v.loadDataWithBaseURL(BASE, html, "text/html", "utf-8", null);
        return v;
    }

    void capture(String html, String name) { capture(html, name, null); }

    /** 1.17: صورة الفاتورة إلى واتساب مباشرةً ومعها نصّها العربي — بلا نافذة المشاركة
     *  (كانت تظهر بلغة الجهاز الإنجليزية، ويُرسَل النص وحده بلا صورة). */
    void sendWhatsApp(File f, String text) {
        Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", f);
        Intent i = new Intent(Intent.ACTION_SEND);
        i.setType("image/png");
        i.putExtra(Intent.EXTRA_STREAM, uri);
        if (text != null && !text.isEmpty()) i.putExtra(Intent.EXTRA_TEXT, text);
        i.setClipData(ClipData.newRawUri(f.getName(), uri));
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        for (String pkg : new String[]{"com.whatsapp", "com.whatsapp.w4b"}) {
            try {
                getPackageManager().getPackageInfo(pkg, 0);
                i.setPackage(pkg);
                startActivity(i);
                return;
            } catch (Exception ignored) { /* غير مثبّت — التالي */ }
        }
        i.setPackage(null);
        startActivity(Intent.createChooser(i, "إرسال"));
    }

    void capture(String html, String name, final String waText) {
        // الصفحة بعرض 1000 (الفاتورة) — أو بعرض الجوال كما تعلنه (`page-width`، كشف الحساب)
        int pw = 1000;
        Matcher pm = Pattern.compile("<!--page-width:(\\d{3,4})-->").matcher(html);
        if (pm.find()) pw = Math.max(320, Math.min(1000, Integer.parseInt(pm.group(1))));
        final int pageW = pw;
        final int widthPx = 1080;                       // الصورة بعرض 1080 دائماً
        final String page = html.replace("width=device-width,initial-scale=1", "width=" + pageW);
        final WebView[] ref = new WebView[1];
        ref[0] = hiddenPage(page, widthPx, () -> ui.postDelayed(() -> {
            WebView v = ref[0];
            int h = (int) Math.ceil(v.getContentHeight() * widthPx / (float) pageW);
            if (h <= 0) h = 1400;
            // صورةٌ أطول من هذا تُثقل ذاكرة الجوال — والكشف الطويل له «طباعة / PDF»
            if (h > 9000) {
                h = 9000;
                toast(Lang.t(MainActivity.this, "المستند طويل: الصورة تعرض أوله — استعمل «طباعة / PDF» للكامل", "Long document: the image shows its start — use “Print / PDF” for all of it"));
            }
            v.setLayoutParams(new FrameLayout.LayoutParams(widthPx, h));
            v.measure(View.MeasureSpec.makeMeasureSpec(widthPx, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(h, View.MeasureSpec.EXACTLY));
            v.layout(0, 0, widthPx, h);
            final int fh = h;
            ui.postDelayed(() -> {
                try {
                    Bitmap bmp = Bitmap.createBitmap(widthPx, fh, Bitmap.Config.ARGB_8888);
                    Canvas c = new Canvas(bmp);
                    c.drawColor(Color.WHITE);
                    v.draw(c);
                    java.io.ByteArrayOutputStream bo = new java.io.ByteArrayOutputStream();
                    bmp.compress(Bitmap.CompressFormat.PNG, 100, bo);
                    bmp.recycle();
                    File png = shareFile(name + ".png", bo.toByteArray());
                    if (waText != null) sendWhatsApp(png, waText);
                    else sendFile(png, "image/png", Lang.t(MainActivity.this, "مشاركة المستند", "Share the document"));
                } catch (Throwable e) {
                    toast(Lang.t(MainActivity.this, "تعذّر تجهيز الصورة: ", "Couldn't prepare the image: ") + e.getMessage());
                } finally {
                    root.removeView(v);
                    v.destroy();
                }
            }, 350);
        }, 450));
    }

    /**
     * نافذة اختيار مجلد — تفتح على «Documents» في ذاكرة الجوال (مكانٌ يبقى بعد حذف التطبيق)،
     * وللاسترجاع على مجلد «ÀUR» نفسه إن وُجد: «استخدام هذا المجلد» ثم «سماح» وحسب.
     */
    void openTree(int req, String event) {
        Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
        i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION
                | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
        if (Build.VERSION.SDK_INT >= 26) {
            boolean auto = false;
            try { auto = req == REQ_RESTORE && BackupFolder.autoSupported() && BackupFolder.autoDirFile().isDirectory(); }
            catch (Exception ignored) { }
            i.putExtra(DocumentsContract.EXTRA_INITIAL_URI, DocumentsContract.buildDocumentUri(
                    "com.android.externalstorage.documents",
                    auto ? "primary:Documents/" + BackupFolder.AUTO_NAME : "primary:Documents"));
        }
        try {
            startActivityForResult(i, req);
        } catch (ActivityNotFoundException e) {
            emit(event, obj("ok", false, "error", "لا يدعم الجهاز اختيار مجلد"));
        }
    }

    // ══ التحديث ══
    boolean canInstall() {
        return Build.VERSION.SDK_INT < 26 || getPackageManager().canRequestPackageInstalls();
    }

    void launchInstall(File f) {
        try {
            startActivity(Updater.installIntent(this, f));
        } catch (Exception e) {
            emit("update", obj("error", "تعذّر فتح نافذة التثبيت: " + e.getMessage()));
        }
    }

    void installFile(File f) {
        ui.post(() -> {
            if (!canInstall()) {
                pendingInstall = f;
                toast(Lang.t(MainActivity.this, "اسمح للتطبيق بتثبيت التحديثات، ثم ارجع", "Allow the app to install updates, then come back"));
                try {
                    startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + getPackageName())));
                } catch (Exception e) {
                    launchInstall(f);
                }
                return;
            }
            launchInstall(f);
        });
    }

    class Bridge {
        @JavascriptInterface
        public void setLang(String lang) {
            Lang.set(MainActivity.this, lang);
        }

        @JavascriptInterface
        public String getLang() {
            return Lang.get(MainActivity.this);
        }

        @JavascriptInterface
        public String appVersion() {
            return BuildConfig.VERSION_NAME;
        }

        /** سعر الأونصة لرأس الرئيسية: يجلبه التطبيق نفسه (فلا تمنعه قيود المتصفح)
         *  من مصادر الصفحة بالترتيب — وهي مصادر البرنامج نفسها، ولا يُقبل غيرها —
         *  ثم يعيد الحدث «gold» بالسعر بالدولار أو بالخطأ. لا يُرسَل معه شيءٌ من بيانات المستخدم. */
        @JavascriptInterface
        public void goldPrice(String sourcesJson) {
            new Thread(() -> {
                String err = "no price";
                try {
                    JSONArray src = new JSONArray(sourcesJson);
                    for (int i = 0; i < src.length(); i++) {
                        JSONArray it = src.getJSONArray(i);
                        String url = it.getString(0);
                        if (!goldSourceAllowed(url)) continue;
                        try {
                            double v = fetchGold(url, it.getJSONArray(1));
                            if (v > 0) { emit("gold", obj("usd", v)); return; }
                        } catch (Exception e) { err = String.valueOf(e.getMessage()); }
                    }
                } catch (Exception e) { err = String.valueOf(e.getMessage()); }
                emit("gold", obj("error", err));
            }).start();
        }

        /** الصفحة عند كل شاشة: هل تناسبها الإعلانات؟ (التصفّح نعم، الإدخال لا) */
        @JavascriptInterface
        public void setAds(boolean on) {
            ui.post(() -> ads.setWanted(on));
        }

        @JavascriptInterface
        public String adsState() {
            return ads.state().toString();
        }

        /** «خيارات الخصوصية للإعلانات» (من «المزيد»، حيث يلزمها القانون) */
        @JavascriptInterface
        public void adsPrivacy() {
            ui.post(() -> ads.showPrivacy());
        }

        @JavascriptInterface
        public void shareText(String text) {
            ui.post(() -> {
                Intent i = new Intent(Intent.ACTION_SEND);
                i.setType("text/plain");
                i.putExtra(Intent.EXTRA_TEXT, text);
                startActivity(Intent.createChooser(i, Lang.t(MainActivity.this, "مشاركة", "Share")));
            });
        }

        @JavascriptInterface
        public void shareHtmlImage(String html, String name) {
            ui.post(() -> capture(html, name));
        }

        @JavascriptInterface
        public void shareWhatsApp(String html, String name, String text) {
            ui.post(() -> capture(html, name, text == null ? "" : text));
        }

        @JavascriptInterface
        public void printHtml(String html, String name) {
            ui.post(() -> {
                final WebView[] ref = new WebView[1];
                ref[0] = hiddenPage(html, ViewGroup.LayoutParams.MATCH_PARENT, () -> {
                    if (ref[0] != printView) return;
                    PrintManager pm = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                    PrintDocumentAdapter ad = ref[0].createPrintDocumentAdapter(name);
                    pm.print(name, ad, new PrintAttributes.Builder()
                            .setMediaSize(PrintAttributes.MediaSize.ISO_A4).build());
                });
                if (printView != null) {
                    root.removeView(printView);
                    printView.destroy();
                }
                printView = ref[0];
            });
        }

        @JavascriptInterface
        public void saveFile(String name, String b64, String mime) {
            ui.post(() -> {
                pendingSave = Base64.decode(b64, Base64.DEFAULT);
                Intent i = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType(mime);
                i.putExtra(Intent.EXTRA_TITLE, name);
                try {
                    startActivityForResult(i, REQ_SAVE);
                } catch (ActivityNotFoundException e) {
                    pendingSave = null;
                    shareFile(name, b64, mime);
                }
            });
        }

        @JavascriptInterface
        public void shareFile(String name, String b64, String mime) {
            ui.post(() -> {
                try {
                    sendFile(MainActivity.this.shareFile(name, Base64.decode(b64, Base64.DEFAULT)), mime,
                            Lang.t(MainActivity.this, "حفظ النسخة الاحتياطية", "Save the backup"));
                } catch (Exception e) {
                    toast(Lang.t(MainActivity.this, "تعذّر تجهيز الملف: ", "Couldn't prepare the file: ") + e.getMessage());
                }
            });
        }

        // ── مجلد الحفظ التلقائي ──
        @JavascriptInterface
        public String backupFolder() {
            return BackupFolder.name(MainActivity.this);
        }

        /** مكان الحفظ: {mode: tree·auto·found·none, name, auto: أندرويد 10+} */
        @JavascriptInterface
        public String backupInfo() {
            String m = BackupFolder.mode(MainActivity.this);
            return obj("mode", m, "name", BackupFolder.name(MainActivity.this),
                    "auto", BackupFolder.autoSupported(), "autoName", BackupFolder.AUTO_NAME,
                    "readable", "found".equals(m) && BackupFolder.autoReadable(MainActivity.this)).toString();
        }

        /** الاسترجاع من ملف «ÀUR» مباشرة (حين ما زال للتطبيق) — حدث restore كالمجلد.
         *  وبعد إعادة التثبيت قد يرى النظامُ الملفَّ لحظةَ عرض الترحيب ثم يمنع قراءته
         *  عند اللمس: حينها تُفتح نافذة المجلد على «ÀUR» نفسه — فلا ينتهي «استرجاع
         *  بياناتي» برسالة خطأ ونسختُه موجودة. */
        @JavascriptInterface
        public void restoreAuto() {
            bg.execute(() -> {
                String[] r = null;
                try {
                    r = BackupFolder.autoReadLatest(MainActivity.this);
                } catch (Exception ignored) { }
                if (r == null) {
                    ui.post(() -> openTree(REQ_RESTORE, "restore"));
                } else {
                    emit("restore", obj("ok", true, "file", r[0], "text", r[1], "name", BackupFolder.AUTO_NAME));
                }
            });
        }

        /** «ابدأ من جديد» فوق ملف «ÀUR» سابق — نسخته تبقى باسمٍ آخر */
        @JavascriptInterface
        public void startFresh() {
            BackupFolder.startFresh(MainActivity.this);
        }

        /** «ابدأ»: الحفظ في مجلد «ÀUR» التلقائي من الآن (ولو وُجد مجلدٌ من تثبيتٍ سابق) */
        @JavascriptInterface
        public void startAuto() {
            BackupFolder.startAuto(MainActivity.this);
        }

        @JavascriptInterface
        public void pickBackupFolder() {
            ui.post(() -> openTree(REQ_TREE, "backupFolder"));
        }

        @JavascriptInterface
        public void restoreFromFolder() {
            ui.post(() -> openTree(REQ_RESTORE, "restore"));
        }

        // ── صور الأطقم في المجلد (gold-photos) ──
        @JavascriptInterface
        public void savePhoto(String id, String b64) {
            if (!BackupFolder.validId(id) || b64 == null || b64.isEmpty()) return;
            backupQ.execute(() -> {
                try {
                    BackupFolder.savePhoto(MainActivity.this, id, Base64.decode(b64, Base64.DEFAULT));
                } catch (Exception e) {
                    emit("backupDone", obj("ok", false, "error", String.valueOf(e.getMessage())));
                }
            });
        }

        /** يقارن صور التطبيق بما في المجلد، ويطلب ما نقص منه (حدث photosMissing). */
        @JavascriptInterface
        public void syncPhotos(String idsJson) {
            backupQ.execute(() -> {
                try {
                    if (!BackupFolder.active(MainActivity.this)) return;
                    Set<String> have = BackupFolder.photoIds(MainActivity.this);
                    JSONArray want = new JSONArray(idsJson), missing = new JSONArray();
                    for (int i = 0; i < want.length(); i++) {
                        String id = want.optString(i);
                        if (BackupFolder.validId(id) && !have.contains(id)) missing.put(id);
                    }
                    if (missing.length() > 0) emit("photosMissing", obj("ids", missing));
                } catch (Exception ignored) { }
            });
        }

        /** بعد الاسترجاع من المجلد: كل صورةٍ فيه حدثٌ «photo»، ثم «photosDone». */
        @JavascriptInterface
        public void restorePhotos() {
            bg.execute(() -> {
                int n = 0;
                try {
                    for (String id : BackupFolder.photoIds(MainActivity.this)) {
                        byte[] b = BackupFolder.readPhoto(MainActivity.this, id);
                        if (b == null) continue;
                        emit("photo", obj("id", id, "b64", Base64.encodeToString(b, Base64.NO_WRAP)));
                        n++;
                    }
                } catch (Exception ignored) { }
                emit("photosDone", obj("n", n));
            });
        }

        @JavascriptInterface
        public void autoBackup(String json) {
            backupQ.execute(() -> {
                try {
                    long at = BackupFolder.write(MainActivity.this, json);
                    emit("backupDone", obj("ok", true, "at", at));
                } catch (Exception e) {
                    emit("backupDone", obj("ok", false, "error", String.valueOf(e.getMessage())));
                }
            });
        }

        // ── التحديث ──
        @JavascriptInterface
        public String updateState() {
            // نسخة المتجر: التحديث من Google Play — فلا زرّ ولا قناة في التطبيق
            if (!BuildConfig.SELF_UPDATE) {
                return obj("unsupported", true, "store", "play", "version", BuildConfig.VERSION_NAME).toString();
            }
            return Updater.state(MainActivity.this).toString();
        }

        @JavascriptInterface
        public void checkUpdate() {
            if (!BuildConfig.SELF_UPDATE) return;
            bg.execute(() -> {
                try {
                    Updater.fetchPointer(MainActivity.this);
                    emit("update", Updater.state(MainActivity.this));
                } catch (Exception e) {
                    Updater.prefs(MainActivity.this).edit()
                            .putString("lastError", String.valueOf(e.getMessage())).apply();
                    JSONObject s = Updater.state(MainActivity.this);
                    try {
                        s.put("error", "تعذّر الاتصال بقناة التحديث — تحقّق من الإنترنت");
                    } catch (Exception ignored) { }
                    emit("update", s);
                }
            });
        }

        @JavascriptInterface
        public void installUpdate() {
            if (!BuildConfig.SELF_UPDATE) return;
            bg.execute(() -> {
                try {
                    JSONObject p = Updater.cachedPointer(MainActivity.this);
                    if (p == null || !Updater.newer(MainActivity.this, p)) p = Updater.fetchPointer(MainActivity.this);
                    if (!Updater.newer(MainActivity.this, p)) {
                        emit("update", Updater.state(MainActivity.this));
                        return;
                    }
                    File f = Updater.download(MainActivity.this, p,
                            pct -> emit("updateProgress", obj("pct", pct)));
                    emit("update", Updater.state(MainActivity.this));
                    installFile(f);
                } catch (Exception e) {
                    emit("update", obj("error", String.valueOf(e.getMessage())));
                }
            });
        }

        @JavascriptInterface
        public void requestNotifications() {
            // الإشعار لـ«التحديث جاهز» وحده — ونسخة المتجر لا تحتاجه
            if (BuildConfig.SELF_UPDATE && Build.VERSION.SDK_INT >= 33 && !Updater.canNotify(MainActivity.this)) {
                ui.post(() -> requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_NOTIFY));
            }
        }

        // ── لنسخة الاختبار وحدها (debuggable): تجربة سلسلة التحديث آلياً ──
        @JavascriptInterface
        public void _testInstall(String url, String sha, String version) {
            if (!debuggable() || !BuildConfig.SELF_UPDATE) return;
            bg.execute(() -> {
                try {
                    File f = Updater.apkFile(MainActivity.this, 999999);
                    File dir = f.getParentFile();
                    if (dir != null && !dir.exists()) dir.mkdirs();
                    Updater.fetchTo(url, f, pct -> emit("updateProgress", obj("pct", pct)));
                    String got = Updater.sha256(f);
                    if (!got.equalsIgnoreCase(sha)) throw new Exception("sha mismatch " + got);
                    Updater.notifyReady(MainActivity.this, obj("version", version));
                    emit("testInstall", obj("ok", true, "sha", got));
                    installFile(f);
                } catch (Exception e) {
                    emit("testInstall", obj("ok", false, "error", String.valueOf(e.getMessage())));
                }
            });
        }
    }
}
