// ===========================================================================
// 檔案 File：YoloDetectionOverlay.cs
// 中文：YOLO 偵測疊層：每秒把畫面送後端 YOLOv8 偵測，畫出框與標籤（彩色＝列入量測、灰框＝不列入），框跟著魚移動
// English: YOLO detection overlay: sends a frame to the backend every second and draws boxes/labels (colour = measured, grey = excluded) that follow the fish
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using UnityEngine.Networking;
using System.Collections;
using System.Collections.Generic;
using System.Text;

/// <summary>
/// 真 YOLO 影像偵測疊層（路線 A）
///
/// 與舊的 BoidBoundingBoxDrawer 本質不同：
///   舊版 = 直接把魚的 3D 座標投影畫框（等於「貼答案」，永遠完美命中）
///   本版 = 把攝影機畫面 render 成影像 → POST 給後端 YOLOv8 → 收「真正推論出來的」bbox → 畫回螢幕
///          框會有信心度、會漏抓、有延遲 —— 這才是影像辨識。
///
/// 誠實提醒：YOLOv8 未微調前，對合成魚可能抓不到或抓錯類別（回傳 COCO 類別）。
///          微調（P0-D）完成後換上魚類權重即準確。這支管線本身不需再改。
///
/// 送畫面時一併附上每隻魚的「引擎投影框 + 深度 + 真實體長」(gt)：
///   後端把 YOLO 框和 gt 配對 → 用引擎深度算體長/體重 → 回傳並存成 Dashboard 虛擬端畫面。
///   畫面標籤顯示：類別 L_體長 W_體重 信心度（例：Red_Tilapia L_25.3cm W_320g 0.91）
///   框線：四邊實線完整矩形（外加白色細邊，深色背景也看得清楚）
///   只有「列入量測」的魚（後端判定：信心度夠、側面姿態、校正後體長合理）才標 L_ W_，體長為姿態校正後的值；
///   其餘畫灰色細框、只標類別與信心度（與本方法的篩選一致，畫面不會出現不合理的公分數）
///   穩定性：請求有逾時、失敗自動放慢重試；後端停掉時框會淡出，不會留在畫面上和魚分開
///   另附一張與 Game 畫面同解析度的高畫質畫面（display_b64）給 Dashboard／監測站顯示，偵測仍用 captureWidth
///
/// 用法：掛在一個空物件上，指定 captureCamera（通常就是 Main Camera）與 manager（BoidManager）。
/// </summary>
public class YoloDetectionOverlay : MonoBehaviour
{
    [Header("後端")]
    public string backendUrl = "http://localhost:5000";
    [Tooltip("每隔幾秒送一張畫面去辨識（YOLO 有延遲，不必每幀送）")]
    public float detectInterval = 0.5f;
    [Tooltip("信心度門檻，未微調時建議 0.25，微調後可調高")]
    [Range(0.05f, 0.9f)] public float confThreshold = 0.25f;

    [Header("效能（錄影時避免卡頓）")]
    [Tooltip("偵測間隔下限（秒）：每秒最多偵測 1 次，減輕後端負擔；框有追蹤，不影響貼合")]
    public float minDetectInterval = 1.0f;
    [Tooltip("Unity 遊戲畫面幀率上限（錄影 30fps 就夠，省下的效能給錄影軟體）；0 = 不限制")]
    public int targetFrameRate = 30;

    [Header("擷取")]
    public Camera captureCamera;
    [Tooltip("魚群管理器（提供每隻魚的引擎深度與真實體長）")]
    public BoidManager manager;
    [Tooltip("真實體長校正係數（與 11_SizeEstimator 相同）")]
    public float lengthScale = 1.0f;
    [Tooltip("Unity 1 單位 = 幾公尺（與 SizeEstimator 相同，0.32 → 魚身約 21~33 cm）")]
    public float worldScale = FishGeom.DefaultWorldScale;
    private Mesh gtBake;
    [Tooltip("送去辨識的影像寬度（等比縮放，越小越快）")]
    public int captureWidth = 640;
    [Tooltip("給 Dashboard／監測站顯示用的高畫質畫面寬度；0 = 與 Unity Game 畫面同解析度（最多 1920）。偵測仍用 captureWidth，不影響實驗結果")]
    public int displayWidth = 0;
    [Range(60, 100)] public int displayJpgQuality = 85;
    [Tooltip("displayWidth = 0 時，高畫質畫面的最大寬度（1280 夠清楚，又不會拖慢 Unity）")]
    public int maxAutoDisplayWidth = 1280;
    private byte[] detRaw, dispRaw;
    private static bool? asyncEncode;   // null = 尚未檢查；true = 背景執行緒壓縮；false = 主執行緒壓縮（舊行為）

    [Header("框線外觀（四邊實線框）")]
    public Color blackTilapiaColor = new Color(0.17f, 0.19f, 0.22f);   // Black_Tilapia（O. niloticus）：深炭黑（與 Dashboard 一致）
    public Color redTilapiaColor = new Color(0.91f, 0.27f, 0.37f);     // Red_Tilapia（O. mossambicus x niloticus）：紅
    [Tooltip("（舊版框角長度，現改畫四邊實線，保留欄位以相容場景設定）")]
    public float cornerLength = 14f;
    public float lineWidth = 2.5f;
    [Tooltip("框內半透明填充濃度，0 = 不填")]
    [Range(0f, 0.3f)] public float fillAlpha = 0.08f;
    public int fontSize = 13;

    [Header("偵測＋追蹤（框鎖定魚身、大小不跳動）")]
    [Tooltip("開啟：YOLO 框配對到魚後，框會跟著魚即時移動（補償辨識延遲），大小用平滑濾波")]
    public bool trackBoxes = true;
    [Tooltip("平滑程度：越小越穩（0.2~0.4 建議）")]
    [Range(0.05f, 1f)] public float smoothing = 0.3f;
    [Tooltip("魚暫時沒被偵測到時，框保留幾秒")]
    public float holdSeconds = 1.2f;
    [Tooltip("YOLO 框與魚身投影框 IoU 至少多少才算同一隻魚")]
    [Range(0.1f, 0.9f)] public float matchIoU = 0.3f;

    [Header("顯示：只標列入量測的魚")]
    [Tooltip("不列入量測的框（信心度不足、姿態不正、體長不合理）是否畫灰色細框；關閉則完全不畫")]
    public bool showExcludedBoxes = true;
    public Color excludedColor = new Color(0.62f, 0.66f, 0.71f, 0.85f);
    [Tooltip("沒有配對到魚的偵測框（多半是兩尾重疊被框成一個）只顯示幾秒，避免框停在原地和魚分開")]
    public float looseHoldSeconds = 0.6f;

    [Header("連線穩定")]
    [Tooltip("送出畫面等候後端回應的秒數上限（逾時就放棄這一張，下一輪再送）")]
    public int requestTimeout = 6;

    // 內部
    private RenderTexture rt;
    private Texture2D readTex;
    private RenderTexture rtDisp;
    private Texture2D readDisp;
    private Texture2D lineTex;
    private GUIStyle labelStyle;
    private float timer;
    private bool busy;
    private float busySince;
    private int failCount;
    private float looseTime;
    private int frameCounter;

    // 後端回傳的偵測結果（影像座標系，左上原點）
    private List<Detection> detections = new List<Detection>();

    // 追蹤：送畫面當下每隻魚的影像框（左上原點），回傳後用來配對
    private readonly List<Boid> snapBoids = new List<Boid>();
    private readonly List<Rect> snapRects = new List<Rect>();
    private class Track
    {
        public Detection det;
        public Vector4 rel;          // YOLO 框相對魚身投影框：(dx/w, dy/h, w比, h比)
        public float len, wt, conf;
        public float lastSeen;
        public bool ok;              // 最近一次是否列入量測
    }
    private readonly Dictionary<Boid, Track> tracks = new Dictionary<Boid, Track>();
    private readonly List<Detection> loose = new List<Detection>();   // 沒配對到魚的偵測（照原樣畫）
    private int detImgW = 1, detImgH = 1;

    [System.Serializable]
    private class Detection
    {
        [SerializeField]
        public string species;
        [SerializeField]
        public float confidence;
        [SerializeField]
        public int class_id;
        [SerializeField]
        public float[] bbox;   // [x1,y1,x2,y2] 影像座標
        [SerializeField]
        public string name;
        [SerializeField]
        public float length_cm;
        [SerializeField]
        public float weight_g;
        // 後端判定：是否列入量測、姿態校正後的體長體重、是否為背景魚
        public bool ok;
        public float len_c;
        public float wt_c;
        public bool bg;
    }

    [System.Serializable]
    private class DetectionResponse
    {
        public int frame_id;
        public int image_w;
        public int image_h;
        public int detection_count;
        public Detection[] detections;
    }

    void Start()
    {
        if (captureCamera == null) captureCamera = Camera.main;
        if (manager == null) manager = FindObjectOfType<BoidManager>();
        lineTex = new Texture2D(1, 1);
        lineTex.SetPixel(0, 0, Color.white);
        lineTex.Apply();
        detectInterval = Mathf.Max(detectInterval, minDetectInterval);
        if (targetFrameRate > 0) { QualitySettings.vSyncCount = 0; Application.targetFrameRate = targetFrameRate; }
        Debug.Log($"[YOLO] 偵測間隔 {detectInterval:F1}s、畫面上限 {targetFrameRate} fps");
        Debug.Log($"[YOLO] 偵測疊層啟動：偵測＋追蹤 {(trackBoxes ? "ON" : "OFF")}（平滑 {smoothing:F2}）");
    }

    void Update()
    {
        // 保險：萬一某次請求一直沒結束（例如後端被暫停），15 秒後解除，下一輪照常送
        if (busy && Time.realtimeSinceStartup - busySince > requestTimeout + 9f) busy = false;
        timer += Time.deltaTime;
        // 連續失敗時放慢重試（最多每 4 秒一次），後端恢復後自動回到原本頻率
        float interval = failCount > 0 ? Mathf.Min(4f, detectInterval * (1 + failCount)) : detectInterval;
        if (timer >= interval && !busy && captureCamera != null)
        {
            timer = 0f;
            StartCoroutine(CaptureAndDetect());
        }
    }

    IEnumerator CaptureAndDetect()
    {
        busy = true;
        busySince = Time.realtimeSinceStartup;
        try
        {
        // 等這一幀畫完才擷取，畫面才完整
        yield return new WaitForEndOfFrame();

        int w = captureWidth;
        int h = Mathf.RoundToInt(captureWidth * (float)Screen.height / Screen.width);

        if (rt == null || rt.width != w || rt.height != h)
        {
            if (rt != null) rt.Release();
            if (readTex != null) Destroy(readTex);          // 視窗大小改變時釋放舊貼圖，長時間執行不累積記憶體
            rt = new RenderTexture(w, h, 24);
            readTex = new Texture2D(w, h, TextureFormat.RGB24, false);
        }

        // 效能：攝影機只 render 一次（高畫質顯示用），偵測用的小圖由同一張縮小（GPU Blit，幾乎不花時間）；
        // 舊版每秒 render 兩次（640 + 全螢幕），等於每秒多畫一整幀，畫面會頓一下
        bool hasDisp = PrepareDisplay(w, out int dw, out int dh);
        RenderTexture prev = captureCamera.targetTexture;
        captureCamera.targetTexture = hasDisp ? rtDisp : rt;
        captureCamera.Render();
        captureCamera.targetTexture = prev;
        if (hasDisp) Graphics.Blit(rtDisp, rt);

        RenderTexture prevActive = RenderTexture.active;
        RenderTexture.active = rt;
        readTex.ReadPixels(new Rect(0, 0, w, h), 0, 0, false);
        RenderTexture.active = prevActive;
        var detNa = readTex.GetRawTextureData<byte>();
        if (detRaw == null || detRaw.Length != detNa.Length) detRaw = new byte[detNa.Length];
        detNa.CopyTo(detRaw);
        var detFmt = readTex.graphicsFormat;

        if (hasDisp)
        {
            RenderTexture.active = rtDisp;
            readDisp.ReadPixels(new Rect(0, 0, dw, dh), 0, 0, false);
            RenderTexture.active = prevActive;
            var dispNa = readDisp.GetRawTextureData<byte>();
            if (dispRaw == null || dispRaw.Length != dispNa.Length) dispRaw = new byte[dispNa.Length];
            dispNa.CopyTo(dispRaw);
        }
        var dispFmt = hasDisp ? readDisp.graphicsFormat : detFmt;

        // JPG 壓縮與 Base64 移到背景執行緒（舊版在主執行緒壓 1920 寬 JPG，每秒卡 30~60 ms）
        string b64 = null, dispB64 = null;
        string gtJson = BuildGtJson(w, h);   // 真值框要用「同一幀」的魚位置（render 與量測在同一幀，沒有 yield）
        if (asyncEncode != false)
        {
            byte[] detBuf = detRaw, dispBuf = dispRaw; int q = displayJpgQuality;
            byte[] detJpg = null;
            var enc = System.Threading.Tasks.Task.Run(() =>
            {
                detJpg = ImageConversion.EncodeArrayToJPG(detBuf, detFmt, (uint)w, (uint)h, 0, 80);
                b64 = System.Convert.ToBase64String(detJpg);
                if (hasDisp) dispB64 = System.Convert.ToBase64String(ImageConversion.EncodeArrayToJPG(dispBuf, dispFmt, (uint)dw, (uint)dh, 0, q));
            });
            while (!enc.IsCompleted) yield return null;
            if (enc.IsFaulted) asyncEncode = false;
            else if (asyncEncode == null)
            {
                // 第一次：和原本的主執行緒壓縮比對一次，結果完全相同才改用背景壓縮（確保影像方向與內容不變）
                readTex.Apply(false);
                byte[] refJpg = readTex.EncodeToJPG(80);
                asyncEncode = refJpg != null && detJpg != null && System.Linq.Enumerable.SequenceEqual(refJpg, detJpg);
                Debug.Log($"[YOLO] 背景壓縮 {(asyncEncode == true ? "啟用（畫面更順）" : "與原本結果不同 → 改回主執行緒壓縮")}");
            }
        }
        if (asyncEncode == false)
        {
            readTex.Apply(false);
            b64 = System.Convert.ToBase64String(readTex.EncodeToJPG(80));
            dispB64 = null;
            if (hasDisp) { readDisp.Apply(false); dispB64 = System.Convert.ToBase64String(readDisp.EncodeToJPG(displayJpgQuality)); }
        }

        // 相機水平 FOV（Unity fieldOfView 是垂直 FOV）
        float vfov = captureCamera.fieldOfView * Mathf.Deg2Rad;
        float hfov = 2f * Mathf.Atan(Mathf.Tan(vfov / 2f) * captureCamera.aspect) * Mathf.Rad2Deg;

        // 組 JSON 送後端（含引擎 gt：每隻魚投影框、深度、真實體長）
        string json = "{\"image_b64\":\"" + b64 + "\",\"frame_id\":" + frameCounter
                    + ",\"conf\":" + F(confThreshold)
                    + ",\"fov_h\":" + F(hfov)
                    + ",\"gt\":" + gtJson
                    + (dispB64 != null ? ",\"display_b64\":\"" + dispB64 + "\"" : "") + "}";
        frameCounter++;

        using (UnityWebRequest req = new UnityWebRequest(backendUrl + "/api/yolo-detect", "POST"))
        {
            byte[] body = Encoding.UTF8.GetBytes(json);
            req.uploadHandler = new UploadHandlerRaw(body);
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");
            req.timeout = Mathf.Max(2, requestTimeout);     // 後端沒回應時不會一直等（舊版沒設逾時，後端卡住時框會停在原地）

            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
                failCount = 0;
                try
                {
                    var resp = JsonUtility.FromJson<DetectionResponse>(req.downloadHandler.text);
                    detections.Clear();
                    detImgW = Mathf.Max(1, resp.image_w);
                    detImgH = Mathf.Max(1, resp.image_h);
                    if (resp.detections != null)
                        detections.AddRange(resp.detections);
                    UpdateTracks(w, h);
                }
                catch (System.Exception e)
                {
                    Debug.LogWarning($"[YOLO] parse failed: {e.Message}");
                }
            }
            else
            {
                failCount = Mathf.Min(failCount + 1, 10);
                loose.Clear();                              // 後端沒回應：清掉沒配對的框，追蹤框會在 holdSeconds 內淡出
                if (failCount == 1 || failCount == 10)
                    Debug.LogWarning($"[YOLO] request failed（第 {failCount} 次）：{req.error}；後端恢復後會自動繼續");
            }
        }
        }
        finally { busy = false; }      // 發生例外也一定解除 busy，偵測不會停住
    }

    // 高畫質顯示畫面（給儀表板／監測站看）：與 Game 畫面同寬高比；預設最寬 1280（夠清楚、壓縮快），比偵測影像大時才另外輸出
    bool PrepareDisplay(int detW, out int dw, out int dh)
    {
        dw = displayWidth > 0 ? displayWidth : Mathf.Min(Screen.width, maxAutoDisplayWidth);
        dh = Mathf.RoundToInt(dw * (float)Screen.height / Screen.width);
        if (dw <= detW) return false;
        if (rtDisp == null || rtDisp.width != dw || rtDisp.height != dh)
        {
            if (rtDisp != null) rtDisp.Release();
            if (readDisp != null) Destroy(readDisp);
            rtDisp = new RenderTexture(dw, dh, 24) { antiAliasing = Mathf.Max(1, QualitySettings.antiAliasing) };
            readDisp = new Texture2D(dw, dh, TextureFormat.RGB24, false);
        }
        return true;
    }

    static float IoU(Rect a, Rect b)
    {
        float ix = Mathf.Max(0f, Mathf.Min(a.xMax, b.xMax) - Mathf.Max(a.xMin, b.xMin));
        float iy = Mathf.Max(0f, Mathf.Min(a.yMax, b.yMax) - Mathf.Max(a.yMin, b.yMin));
        float inter = ix * iy, uni = a.width * a.height + b.width * b.height - inter;
        return uni > 0f ? inter / uni : 0f;
    }

    // YOLO 結果 → 配對到送出當下的魚（IoU 最大），更新每隻魚的追蹤狀態
    void UpdateTracks(int imgW, int imgH)
    {
        loose.Clear();
        float k = smoothing;
        float kp = Mathf.Max(smoothing, 0.6f);   // 位置用較快的平滑，框更貼魚（體長體重仍用 smoothing 平穩）
        var used = new HashSet<int>();
        foreach (var d in detections)
        {
            if (d.bbox == null || d.bbox.Length < 4) continue;
            // 偵測框換到送出影像的座標（後端回傳的影像尺寸可能不同）
            float fx = (float)imgW / detImgW, fy = (float)imgH / detImgH;
            Rect yb = Rect.MinMaxRect(d.bbox[0] * fx, d.bbox[1] * fy, d.bbox[2] * fx, d.bbox[3] * fy);
            int best = -1; float bestIoU = matchIoU;
            for (int i = 0; i < snapRects.Count; i++)
            {
                if (used.Contains(i)) continue;
                float v = IoU(yb, snapRects[i]);
                if (v > bestIoU) { bestIoU = v; best = i; }
            }
            if (best < 0 || snapBoids[best] == null) { loose.Add(d); continue; }
            float dLen = d.ok ? (d.len_c > 0 ? d.len_c : d.length_cm) : 0f;      // 只有列入量測的框才更新顯示的體長體重
            float dWt = d.ok ? (d.wt_c > 0 ? d.wt_c : d.weight_g) : 0f;
            used.Add(best);
            Rect g = snapRects[best];
            var rel = new Vector4((yb.x - g.x) / g.width, (yb.y - g.y) / g.height, yb.width / g.width, yb.height / g.height);
            if (!tracks.TryGetValue(snapBoids[best], out Track t))
            {
                t = new Track { rel = rel, len = dLen, wt = dWt, conf = d.confidence };
                tracks[snapBoids[best]] = t;
            }
            else
            {
                t.rel = Vector4.Lerp(t.rel, rel, kp);
                if (dLen > 0) { t.len = t.len > 0 ? Mathf.Lerp(t.len, dLen, k) : dLen; t.wt = t.wt > 0 ? Mathf.Lerp(t.wt, dWt, k) : dWt; }
                t.conf = Mathf.Lerp(t.conf, d.confidence, k);
            }
            t.ok = d.ok;
            t.det = d; t.lastSeen = Time.time;
        }
        looseTime = Time.time;
        // 清掉太久沒看到或已消失的魚
        var dead = new List<Boid>();
        foreach (var kv in tracks) if (kv.Key == null || Time.time - kv.Value.lastSeen > holdSeconds) dead.Add(kv.Key);
        foreach (var b in dead) tracks.Remove(b);
    }

    void OnGUI()
    {
        if (Event.current.type != EventType.Repaint) return;
        if (trackBoxes) { DrawTracked(); return; }
        if (detections.Count == 0) return;

        if (labelStyle == null)
        {
            labelStyle = new GUIStyle(GUI.skin.label);
            labelStyle.fontStyle = FontStyle.Bold;
            labelStyle.alignment = TextAnchor.MiddleLeft;
            labelStyle.padding = new RectOffset(4, 4, 1, 1);
        }
        labelStyle.fontSize = fontSize;

        // 影像座標 → 螢幕座標的縮放
        float sx = (float)Screen.width / detImgW;
        float sy = (float)Screen.height / detImgH;

        foreach (var d in detections)
        {
            if (d.bbox == null || d.bbox.Length < 4) continue;

            float x = d.bbox[0] * sx;
            float y = d.bbox[1] * sy;                 // 後端 bbox 已是左上原點，直接用
            float bw = (d.bbox[2] - d.bbox[0]) * sx;
            float bh = (d.bbox[3] - d.bbox[1]) * sy;
            Rect box = new Rect(x, y, bw, bh);

            DrawOne(box, d.species, d.ok ? (d.len_c > 0 ? d.len_c : d.length_cm) : 0f,
                    d.ok ? (d.wt_c > 0 ? d.wt_c : d.weight_g) : 0f, d.confidence, 1f, d.ok);
        }
    }

    void EnsureStyle()
    {
        if (labelStyle == null)
        {
            labelStyle = new GUIStyle(GUI.skin.label);
            labelStyle.fontStyle = FontStyle.Bold;
            labelStyle.alignment = TextAnchor.MiddleLeft;
            labelStyle.padding = new RectOffset(4, 4, 1, 1);
        }
        labelStyle.fontSize = fontSize;
    }

    // 偵測＋追蹤：框 = 魚「現在」的投影框 × YOLO 相對偏移（平滑），所以框會黏著魚走、大小穩定
    void DrawTracked()
    {
        if (tracks.Count == 0 && loose.Count == 0) return;
        EnsureStyle();
        // 兩輪：先畫不列入量測的灰框，再畫列入量測的彩色框，彩色框與標籤在最上層
        for (int pass = 0; pass < 2; pass++)
        foreach (var kv in tracks)
        {
            Boid b = kv.Key; Track t = kv.Value;
            if (b == null || t.det == null) continue;
            if ((t.ok && t.len > 0f) != (pass == 1)) continue;
            float age = Time.time - t.lastSeen;
            if (age > holdSeconds) continue;
            // 框 = 魚「現在」的投影框 × YOLO 相對偏移 → 框永遠跟著魚走；
            // 投影失敗（魚游出畫面、太靠近鏡頭）就不畫，避免舊座標的框留在原地和魚分開
            if (!FishGeom.ScreenRectCached(b, captureCamera, out Rect sr) || sr.width <= 2f) continue;   // 顯示用快取外形：每幀不再 BakeMesh，100 尾魚也順
            Rect g = new Rect(sr.xMin, Screen.height - sr.yMax, sr.width, sr.height);   // 轉成 GUI 左上原點
            Rect box = new Rect(g.x + t.rel.x * g.width, g.y + t.rel.y * g.height, t.rel.z * g.width, t.rel.w * g.height);
            float alpha = age < holdSeconds * 0.6f ? 1f : Mathf.Clamp01(1f - (age - holdSeconds * 0.6f) / (holdSeconds * 0.4f));
            DrawOne(box, t.det.species, t.len, t.wt, t.conf, alpha, t.ok);
        }
        // 沒配對到魚的框（不列入量測）：只顯示很短的時間，避免停在原地和魚分開
        if (!showExcludedBoxes || Time.time - looseTime > looseHoldSeconds) return;
        float sx = (float)Screen.width / detImgW, sy = (float)Screen.height / detImgH;
        foreach (var d in loose)
        {
            if (d.bbox == null || d.bbox.Length < 4) continue;
            Rect box = new Rect(d.bbox[0] * sx, d.bbox[1] * sy, (d.bbox[2] - d.bbox[0]) * sx, (d.bbox[3] - d.bbox[1]) * sy);
            DrawOne(box, d.species, 0f, 0f, d.confidence, 0.85f, false);
        }
    }

    // ok = 列入量測：品種色實線框＋「類別 L_體長 W_體重 信心度」（體長為姿態校正後）
    // 不列入：灰色細框＋「類別 信心度」，不顯示不可靠的體長體重
    void DrawOne(Rect box, string species, float len, float wt, float conf, float alpha, bool ok)
    {
        string name = ClassName(species);
        if (!ok || len <= 0f)
        {
            if (!showExcludedBoxes) return;
            Color g = excludedColor; g.a *= alpha;
            DrawThinBox(box, g, Mathf.Max(1f, lineWidth * 0.5f));
            DrawLabel(box, $"{name} {conf:F2}", new Color(0.35f, 0.39f, 0.44f, 0.85f * alpha));
            return;
        }
        Color c = (species == "black") ? blackTilapiaColor : redTilapiaColor;
        c.a = alpha;
        if (fillAlpha > 0f) DrawFill(box, c, fillAlpha * alpha);
        DrawBox(box, c, lineWidth);
        DrawLabel(box, $"{name} L_{len:F1}cm W_{wt:F0}g {conf:F2}", c);
    }

    // 不列入量測的灰色細框（不加白邊，視覺上退到後面）
    void DrawThinBox(Rect r, Color color, float w)
    {
        Color prev = GUI.color;
        GUI.color = color;
        GUI.DrawTexture(new Rect(r.x, r.y, r.width, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.yMax - w, r.width, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.y, w, r.height), lineTex);
        GUI.DrawTexture(new Rect(r.xMax - w, r.y, w, r.height), lineTex);
        GUI.color = prev;
    }

    // YOLO 標籤類別名（與資料集 classes.txt、Dashboard 一致）
    static string ClassName(string species) => species == "black" ? "Black_Tilapia" : "Red_Tilapia";

    // 四邊實線完整矩形：外圈 1px 白邊（深色水底也看得清楚）＋內圈品種色實線
    void DrawBox(Rect r, Color color, float w)
    {
        Color prev = GUI.color;
        GUI.color = new Color(1f, 1f, 1f, 0.85f * color.a);
        Rect o = new Rect(r.x - 1f, r.y - 1f, r.width + 2f, r.height + 2f);
        GUI.DrawTexture(new Rect(o.x, o.y, o.width, w + 2f), lineTex);
        GUI.DrawTexture(new Rect(o.x, o.yMax - w - 2f, o.width, w + 2f), lineTex);
        GUI.DrawTexture(new Rect(o.x, o.y, w + 2f, o.height), lineTex);
        GUI.DrawTexture(new Rect(o.xMax - w - 2f, o.y, w + 2f, o.height), lineTex);
        GUI.color = color;
        GUI.DrawTexture(new Rect(r.x, r.y, r.width, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.yMax - w, r.width, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.y, w, r.height), lineTex);
        GUI.DrawTexture(new Rect(r.xMax - w, r.y, w, r.height), lineTex);
        GUI.color = prev;
    }

    // （舊版）只畫四個 L 形框角 —— 已改用 DrawBox，保留備查
    void DrawCorners(Rect r, Color color, float w, float len)
    {
        Color prev = GUI.color;
        GUI.color = color;
        len = Mathf.Min(len, r.width * 0.45f, r.height * 0.45f);

        // 左上
        GUI.DrawTexture(new Rect(r.x, r.y, len, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.y, w, len), lineTex);
        // 右上
        GUI.DrawTexture(new Rect(r.xMax - len, r.y, len, w), lineTex);
        GUI.DrawTexture(new Rect(r.xMax - w, r.y, w, len), lineTex);
        // 左下
        GUI.DrawTexture(new Rect(r.x, r.yMax - w, len, w), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.yMax - len, w, len), lineTex);
        // 右下
        GUI.DrawTexture(new Rect(r.xMax - len, r.yMax - w, len, w), lineTex);
        GUI.DrawTexture(new Rect(r.xMax - w, r.yMax - len, w, len), lineTex);

        GUI.color = prev;
    }

    void DrawFill(Rect r, Color color, float alpha)
    {
        Color prev = GUI.color;
        GUI.color = new Color(color.r, color.g, color.b, alpha);
        GUI.DrawTexture(r, lineTex);
        GUI.color = prev;
    }

    void DrawLabel(Rect box, string text, Color boxColor)
    {
        Vector2 size = labelStyle.CalcSize(new GUIContent(text));
        float ly = box.y - size.y - 1f;
        if (ly < 0f) ly = box.y + 1f;                       // 魚貼近畫面頂端時，標籤改放框內，不被切掉
        float lx = Mathf.Clamp(box.x - 1f, 0f, Mathf.Max(0f, Screen.width - size.x));
        Rect labelRect = new Rect(lx, ly, size.x, size.y);
        Color prev = GUI.color;
        GUI.color = boxColor;
        GUI.DrawTexture(labelRect, lineTex);
        GUI.color = prev;
        labelStyle.normal.textColor = Color.white;
        GUI.Label(labelRect, text, labelStyle);
    }

    string F(float v)
    {
        if (float.IsNaN(v) || float.IsInfinity(v)) return "0";
        return v.ToString("0.####", System.Globalization.CultureInfo.InvariantCulture);
    }

    // 每隻魚：3D 包圍盒投影成影像框（左上原點，與送出的影像同尺寸）+ 深度 + 真實體長
    string BuildGtJson(int imgW, int imgH)
    {
        var sb = new StringBuilder("[");
        snapBoids.Clear(); snapRects.Clear();
        if (manager == null || manager.allBoids == null) return "[]";
        bool first = true;
        var all = new List<Boid>();                       // 場景可能有多個 BoidManager（批次實驗會平分魚）
        foreach (var m in FindObjectsOfType<BoidManager>()) if (m.allBoids != null) all.AddRange(m.allBoids);
        foreach (Boid boid in all)
        {
            if (boid == null) continue;
            float depth = Vector3.Dot(boid.transform.position - captureCamera.transform.position, captureCamera.transform.forward);
            if (depth < 0.1f) continue;
            // 投影魚模型頂點 → 貼合魚身的影像框（v1 用 3D 包圍盒 8 角，框偏大、和 YOLO 框配對 IoU 偏低）
            if (!FishGeom.ScreenRect(boid, captureCamera, ref gtBake, out Rect sr)) continue;
            float minX = sr.xMin / Screen.width * imgW, maxX = sr.xMax / Screen.width * imgW;
            float minY = (Screen.height - sr.yMax) / Screen.height * imgH;   // 轉成左上原點
            float maxY = (Screen.height - sr.yMin) / Screen.height * imgH;
            if (maxX - minX < 4f) continue;
            snapBoids.Add(boid); snapRects.Add(Rect.MinMaxRect(minX, minY, maxX, maxY));
            depth *= worldScale;                                                   // Unity 單位 → 公尺
            float trueCm = FishGeom.WorldLength(boid, ref gtBake) * worldScale * lengthScale * 100f;

            if (!first) sb.Append(',');
            first = false;
            sb.Append("{\"species\":\"").Append(boid.speciesType).Append('"')
              .Append(",\"bbox\":[").Append(F(minX)).Append(',').Append(F(minY)).Append(',')
              .Append(F(maxX)).Append(',').Append(F(maxY)).Append(']')
              .Append(",\"depth_m\":").Append(F(depth))
              .Append(",\"length_true_cm\":").Append(F(trueCm))
              .Append(",\"side\":").Append(FishGeom.IsSideView(boid, captureCamera, 0.42f) ? "true" : "false")
              .Append(boid.isBackground ? ",\"bg\":true" : "").Append('}');            // 背景魚：照常顯示，不列入這一批
        }
        return sb.Append(']').ToString();
    }

    void OnDestroy()
    {
        if (rt != null) rt.Release();
        if (rtDisp != null) rtDisp.Release();
        if (readTex != null) Destroy(readTex);
        if (readDisp != null) Destroy(readDisp);
        if (lineTex != null) Destroy(lineTex);
    }
}
