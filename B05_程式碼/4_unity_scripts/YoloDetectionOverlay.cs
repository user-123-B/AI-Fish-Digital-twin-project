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
    [Range(60, 100)] public int displayJpgQuality = 92;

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

    // 內部
    private RenderTexture rt;
    private Texture2D readTex;
    private RenderTexture rtDisp;
    private Texture2D readDisp;
    private Texture2D lineTex;
    private GUIStyle labelStyle;
    private float timer;
    private bool busy;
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
        timer += Time.deltaTime;
        if (timer >= detectInterval && !busy && captureCamera != null)
        {
            timer = 0f;
            StartCoroutine(CaptureAndDetect());
        }
    }

    IEnumerator CaptureAndDetect()
    {
        busy = true;

        // 等這一幀畫完才擷取，畫面才完整
        yield return new WaitForEndOfFrame();

        int w = captureWidth;
        int h = Mathf.RoundToInt(captureWidth * (float)Screen.height / Screen.width);

        if (rt == null || rt.width != w || rt.height != h)
        {
            if (rt != null) rt.Release();
            rt = new RenderTexture(w, h, 24);
            readTex = new Texture2D(w, h, TextureFormat.RGB24, false);
        }

        // 把攝影機畫面 render 到 RenderTexture
        RenderTexture prev = captureCamera.targetTexture;
        captureCamera.targetTexture = rt;
        captureCamera.Render();
        captureCamera.targetTexture = prev;

        RenderTexture prevActive = RenderTexture.active;
        RenderTexture.active = rt;
        readTex.ReadPixels(new Rect(0, 0, w, h), 0, 0);
        readTex.Apply();
        RenderTexture.active = prevActive;

        byte[] jpg = readTex.EncodeToJPG(80);
        string b64 = System.Convert.ToBase64String(jpg);
        string dispB64 = CaptureDisplay(w);   // 同一幀再拍一張高畫質畫面，只給儀表板顯示（與 Unity 畫面同比例、無黑邊）

        // 相機水平 FOV（Unity fieldOfView 是垂直 FOV）
        float vfov = captureCamera.fieldOfView * Mathf.Deg2Rad;
        float hfov = 2f * Mathf.Atan(Mathf.Tan(vfov / 2f) * captureCamera.aspect) * Mathf.Rad2Deg;

        // 組 JSON 送後端（含引擎 gt：每隻魚投影框、深度、真實體長）
        string json = "{\"image_b64\":\"" + b64 + "\",\"frame_id\":" + frameCounter
                    + ",\"conf\":" + F(confThreshold)
                    + ",\"fov_h\":" + F(hfov)
                    + ",\"gt\":" + BuildGtJson(w, h)
                    + (dispB64 != null ? ",\"display_b64\":\"" + dispB64 + "\"" : "") + "}";
        frameCounter++;

        using (UnityWebRequest req = new UnityWebRequest(backendUrl + "/api/yolo-detect", "POST"))
        {
            byte[] body = Encoding.UTF8.GetBytes(json);
            req.uploadHandler = new UploadHandlerRaw(body);
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");

            yield return req.SendWebRequest();

            if (req.result == UnityWebRequest.Result.Success)
            {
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
                Debug.LogWarning($"[YOLO] request failed: {req.error}");
            }
        }

        busy = false;
    }

    // 高畫質顯示畫面：與 Game 畫面同寬高比；比偵測影像大時才另外拍
    string CaptureDisplay(int detW)
    {
        int dw = displayWidth > 0 ? displayWidth : Mathf.Min(Screen.width, 1920);
        if (dw <= detW) return null;
        int dh = Mathf.RoundToInt(dw * (float)Screen.height / Screen.width);
        if (rtDisp == null || rtDisp.width != dw || rtDisp.height != dh)
        {
            if (rtDisp != null) rtDisp.Release();
            rtDisp = new RenderTexture(dw, dh, 24) { antiAliasing = Mathf.Max(1, QualitySettings.antiAliasing) };
            readDisp = new Texture2D(dw, dh, TextureFormat.RGB24, false);
        }
        RenderTexture prev = captureCamera.targetTexture;
        captureCamera.targetTexture = rtDisp;
        captureCamera.Render();
        captureCamera.targetTexture = prev;
        RenderTexture prevActive = RenderTexture.active;
        RenderTexture.active = rtDisp;
        readDisp.ReadPixels(new Rect(0, 0, dw, dh), 0, 0);
        readDisp.Apply();
        RenderTexture.active = prevActive;
        return System.Convert.ToBase64String(readDisp.EncodeToJPG(displayJpgQuality));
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
            used.Add(best);
            Rect g = snapRects[best];
            var rel = new Vector4((yb.x - g.x) / g.width, (yb.y - g.y) / g.height, yb.width / g.width, yb.height / g.height);
            if (!tracks.TryGetValue(snapBoids[best], out Track t))
            {
                t = new Track { rel = rel, len = d.length_cm, wt = d.weight_g, conf = d.confidence };
                tracks[snapBoids[best]] = t;
            }
            else
            {
                t.rel = Vector4.Lerp(t.rel, rel, kp);
                if (d.length_cm > 0) { t.len = t.len > 0 ? Mathf.Lerp(t.len, d.length_cm, k) : d.length_cm; t.wt = t.wt > 0 ? Mathf.Lerp(t.wt, d.weight_g, k) : d.weight_g; }
                t.conf = Mathf.Lerp(t.conf, d.confidence, k);
            }
            t.det = d; t.lastSeen = Time.time;
        }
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

            Color c = (d.species == "black") ? blackTilapiaColor : redTilapiaColor;

            if (fillAlpha > 0f) DrawFill(box, c, fillAlpha);
            DrawBox(box, c, lineWidth);

            // 標籤：類別 L_體長 W_體重 信心度
            string name = ClassName(d.species);
            string label = d.length_cm > 0
                ? $"{name} L_{d.length_cm:F1}cm W_{d.weight_g:F0}g {d.confidence:F2}"
                : $"{name} {d.confidence:F2}";
            DrawLabel(box, label, c);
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
        foreach (var kv in tracks)
        {
            Boid b = kv.Key; Track t = kv.Value;
            if (b == null || t.det == null) continue;
            Rect box;
            if (FishGeom.ScreenRect(b, captureCamera, ref gtBake, out Rect sr) && sr.width > 2f)
            {
                Rect g = new Rect(sr.xMin, Screen.height - sr.yMax, sr.width, sr.height);   // 轉成 GUI 左上原點
                box = new Rect(g.x + t.rel.x * g.width, g.y + t.rel.y * g.height, t.rel.z * g.width, t.rel.w * g.height);
            }
            else   // 魚太靠近鏡頭等投影失敗時，退回畫 YOLO 原始框
            {
                float fx = (float)Screen.width / detImgW, fy = (float)Screen.height / detImgH;
                box = new Rect(t.det.bbox[0] * fx, t.det.bbox[1] * fy, (t.det.bbox[2] - t.det.bbox[0]) * fx, (t.det.bbox[3] - t.det.bbox[1]) * fy);
            }
            float age = Time.time - t.lastSeen;
            if (age > holdSeconds) continue;
            float alpha = age < holdSeconds * 0.6f ? 1f : Mathf.Clamp01(1f - (age - holdSeconds * 0.6f) / (holdSeconds * 0.4f));
            DrawOne(box, t.det.species, t.len, t.wt, t.conf, alpha);
        }
        float sx = (float)Screen.width / detImgW, sy = (float)Screen.height / detImgH;
        foreach (var d in loose)
        {
            Rect box = new Rect(d.bbox[0] * sx, d.bbox[1] * sy, (d.bbox[2] - d.bbox[0]) * sx, (d.bbox[3] - d.bbox[1]) * sy);
            DrawOne(box, d.species, d.length_cm, d.weight_g, d.confidence, 0.85f);
        }
    }

    void DrawOne(Rect box, string species, float len, float wt, float conf, float alpha)
    {
        Color c = (species == "black") ? blackTilapiaColor : redTilapiaColor;
        c.a = alpha;
        if (fillAlpha > 0f) DrawFill(box, c, fillAlpha * alpha);
        DrawBox(box, c, lineWidth);
        string name = ClassName(species);
        // 體長超出該品種正常範圍（多半是魚斜對鏡頭或被擋住，框量不準）→ 不顯示體長體重，只顯示類別與信心度
        bool inRange = species == "black" ? (len >= 13f && len <= 40f) : (len >= 14f && len <= 35f);
        string label = (len > 0 && inRange) ? $"{name} L_{len:F1}cm W_{wt:F0}g {conf:F2}" : $"{name} {conf:F2}";
        DrawLabel(box, label, c);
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
              .Append(",\"side\":").Append(FishGeom.IsSideView(boid, captureCamera, 0.42f) ? "true" : "false").Append('}');
        }
        return sb.Append(']').ToString();
    }

    void OnDestroy()
    {
        if (rt != null) rt.Release();
        if (rtDisp != null) rtDisp.Release();
    }
}
