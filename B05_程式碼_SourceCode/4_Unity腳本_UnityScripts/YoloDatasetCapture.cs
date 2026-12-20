// ===========================================================================
// 檔案 File：YoloDatasetCapture.cs
// 中文：YOLO 合成訓練資料擷取：自動拍攝並產生 YOLO 格式標註
// English: Synthetic YOLO dataset capture: renders frames and writes YOLO-format labels automatically
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Text;

/// <summary>
/// YOLO 訓練資料自動擷取器（合成資料標註）— v3（框＝模型頂點投影，貼合魚身）
///
/// v2 修正：
///   1. 用「專屬擷取相機」直接 render 到 640×640 RenderTexture，標註框用同一台相機投影
///      → 影像與框完全對齊（v1 用螢幕 16:9 投影、影像卻是正方形，框會整批錯位）
///   2. 相機貼近魚群、以「側面」為主拍攝（70% 側面 + 30% 隨機角度），距離 1.2~5 m 隨機
///      → 魚夠大、和 Roboflow 真魚側面照的視角一致；相機限制在池內（水下）
///   3. 魚被畫面切掉超過一半就不標，避免殘缺框
///
/// 輸出：Application.dataPath/../YoloDataset/
///         images/frame_00000.jpg ...   labels/frame_00000.txt ...（YOLO：class cx cy w h，0-1）
///         classes.txt（0=Black_Tilapia, 1=Red_Tilapia）
///
/// 用法：掛在任一物件（或專案根目錄放 CAPTURE_DATASET.flag，由 AutoDatasetCapture 自動掛上），按 Play，
///       擷取到 targetFrames 張後自動停止。不會動到主相機畫面。
/// </summary>
public class YoloDatasetCapture : MonoBehaviour
{
    [Header("來源")]
    [Tooltip("複製這台相機的畫面設定（不填 = Main Camera）；實際拍攝用另建的擷取相機")]
    public Camera captureCamera;
    public BoidManager manager;

    [Header("擷取設定")]
    public int captureWidth = 640;
    public int captureHeight = 640;
    [Tooltip("要擷取幾張（建議 1000~3000）")]
    public int targetFrames = 1500;
    [Tooltip("每隔幾秒擷取一張")]
    public float captureInterval = 0.15f;
    [Tooltip("框太小（像素）就跳過")]
    public float minBoxPixels = 8f;
    [Tooltip("魚在畫面內的比例低於此值就不標（被切掉太多）")]
    [Range(0f, 1f)] public float minVisibleRatio = 0.5f;

    [Header("鏡頭（資料多樣性）")]
    public float minDistance = 1.2f;
    public float maxDistance = 5f;
    [Range(0f, 1f)] public float sideViewRatio = 0.7f;
    public float fieldOfView = 60f;
    [Tooltip("相機離池邊界至少多遠（保持在水下）")]
    public float boundsMargin = 0.2f;

    private Camera cam;
    private RenderTexture rt;
    private Texture2D tex;
    private string imgDir, lblDir, rootDir;
    private int saved;
    private float timer;
    private bool busy;
    private readonly List<Boid> boids = new List<Boid>();
    private readonly Dictionary<Boid, Renderer[]> rendererCache = new Dictionary<Boid, Renderer[]>();
    private Vector3 bMin, bMax;

    void Start()
    {
        if (captureCamera == null) captureCamera = Camera.main;
        if (manager == null) manager = FindObjectOfType<BoidManager>();

        rootDir = Path.GetFullPath(Path.Combine(Application.dataPath, "../YoloDataset"));
        imgDir = Path.Combine(rootDir, "images");
        lblDir = Path.Combine(rootDir, "labels");
        Directory.CreateDirectory(imgDir);
        Directory.CreateDirectory(lblDir);
        File.WriteAllText(Path.Combine(rootDir, "classes.txt"), "Black_Tilapia\nRed_Tilapia\n");
        saved = Directory.GetFiles(imgDir, "*.jpg").Length;           // 接續編號，不覆蓋舊圖

        rt = new RenderTexture(captureWidth, captureHeight, 24);
        tex = new Texture2D(captureWidth, captureHeight, TextureFormat.RGB24, false);

        var go = new GameObject("DatasetCaptureCamera");
        cam = go.AddComponent<Camera>();
        if (captureCamera != null) cam.CopyFrom(captureCamera);
        cam.enabled = false;                                             // 只手動 Render
        cam.fieldOfView = fieldOfView;
        cam.targetTexture = rt;                                          // 投影與影像同一個解析度
        cam.nearClipPlane = 0.05f;

        Debug.Log($"[DatasetCapture] 開始擷取，目標 {targetFrames} 張 → {rootDir}");
    }

    void CollectBoids()
    {
        boids.Clear();
        foreach (var m in FindObjectsOfType<BoidManager>())
        {
            foreach (var b in m.allBoids) if (b != null && !boids.Contains(b)) boids.Add(b);
            if (manager == null) manager = m;
        }
        if (manager != null) { bMin = manager.boundsMin; bMax = manager.boundsMax; }
        if (!templatesHidden)
        {
            // BoidManager 的 prefab 若是「場景裡的物件」（fish02 / fish03 樣板魚），它們不是 Boid、不會被標註
            // → 擷取期間隱藏，避免畫面出現沒標註的魚
            foreach (var m in FindObjectsOfType<BoidManager>())
                foreach (var t in new[] { m.blackFishPrefab, m.redFishPrefab })
                    if (t != null && t.scene.IsValid() && t.activeSelf) { t.SetActive(false); hiddenTemplates.Add(t); }
            templatesHidden = true;
        }
    }
    private bool templatesHidden;
    private readonly List<GameObject> hiddenTemplates = new List<GameObject>();

    void Update()
    {
        if (saved >= targetFrames || busy) return;
        timer += Time.deltaTime;
        if (timer >= captureInterval)
        {
            timer = 0f;
            StartCoroutine(CaptureFrame());
        }
    }

    Vector3 ClampInside(Vector3 p)
    {
        return new Vector3(Mathf.Clamp(p.x, bMin.x + boundsMargin, bMax.x - boundsMargin),
                           Mathf.Clamp(p.y, bMin.y + boundsMargin, bMax.y - boundsMargin),
                           Mathf.Clamp(p.z, bMin.z + boundsMargin, bMax.z - boundsMargin));
    }

    void PlaceCamera()
    {
        Boid target = boids[Random.Range(0, boids.Count)];
        Vector3 tp = target.transform.position;
        Vector3 fwd = target.velocity.sqrMagnitude > 1e-4f ? target.velocity.normalized : target.transform.forward;
        Vector3 dir;
        if (Random.value < sideViewRatio)
        {
            dir = Vector3.Cross(Vector3.up, fwd).normalized;              // 魚的側面
            if (dir.sqrMagnitude < 1e-4f) dir = Vector3.right;
            if (Random.value < 0.5f) dir = -dir;
            dir = Quaternion.AngleAxis(Random.Range(-20f, 20f), Vector3.up) * dir;
            dir.y = Random.Range(-0.15f, 0.2f);
        }
        else dir = Random.onUnitSphere;
        float d = Random.Range(minDistance, maxDistance);
        cam.transform.position = ClampInside(tp + dir.normalized * d);
        cam.transform.LookAt(tp + Random.insideUnitSphere * 0.3f);
    }

    IEnumerator CaptureFrame()
    {
        busy = true;
        yield return new WaitForEndOfFrame();
        CollectBoids();
        if (boids.Count == 0) { busy = false; yield break; }

        PlaceCamera();
        cam.Render();

        RenderTexture prevActive = RenderTexture.active;
        RenderTexture.active = rt;
        tex.ReadPixels(new Rect(0, 0, captureWidth, captureHeight), 0, 0);
        tex.Apply();
        RenderTexture.active = prevActive;

        StringBuilder sb = new StringBuilder();
        int boxCount = 0;
        foreach (Boid boid in boids)
        {
            if (!TryGetYoloBox(boid, out int cls, out float cx, out float cy, out float w, out float h)) continue;
            sb.AppendLine(string.Format(System.Globalization.CultureInfo.InvariantCulture,
                "{0} {1:F6} {2:F6} {3:F6} {4:F6}", cls, cx, cy, w, h));
            boxCount++;
        }

        if (boxCount > 0)
        {
            string stem = $"frame_{saved:D5}";
            File.WriteAllBytes(Path.Combine(imgDir, stem + ".jpg"), tex.EncodeToJPG(90));
            File.WriteAllText(Path.Combine(lblDir, stem + ".txt"), sb.ToString());
            saved++;
            if (saved % 100 == 0) Debug.Log($"[DatasetCapture] 已存 {saved}/{targetFrames} 張");
            if (saved >= targetFrames)
            {
                File.WriteAllText(Path.Combine(rootDir, "DONE.txt"), saved.ToString());
                Debug.Log($"[DatasetCapture] ✓ 完成！{saved} 張 → {rootDir}");
            }
        }
        busy = false;
    }

    Renderer[] GetRenderers(Boid b)
    {
        if (rendererCache.TryGetValue(b, out var r) && r != null && r.Length > 0) return r;
        r = b.GetComponentsInChildren<Renderer>();
        rendererCache[b] = r;
        return r;
    }

    private Mesh bakeMesh;
    private readonly List<Vector3> verts = new List<Vector3>();
    private readonly Dictionary<Mesh, Vector3[]> vertCache = new Dictionary<Mesh, Vector3[]>();

    // 每 step 個頂點取一個（低多邊形魚模型取樣後仍很貼合，且夠快）
    static Vector3[] Sample(Vector3[] v, int maxCount)
    {
        if (v.Length <= maxCount) return v;
        int step = Mathf.CeilToInt(v.Length / (float)maxCount);
        var o = new Vector3[(v.Length + step - 1) / step];
        for (int i = 0, k = 0; i < v.Length; i += step, k++) o[k] = v[i];
        return o;
    }

    // 投影魚模型「實際頂點」→ 貼合魚身的 YOLO 框（v2 用包圍盒，魚轉向時框會被撐大）
    bool TryGetYoloBox(Boid boid, out int cls, out float cx, out float cy, out float w, out float h)
    {
        cls = 0; cx = cy = w = h = 0;
        if (bakeMesh == null) bakeMesh = new Mesh();
        float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
        int n = 0;
        foreach (var r in GetRenderers(boid))
        {
            if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) continue;
            Vector3[] local; Matrix4x4 m;
            if (r is SkinnedMeshRenderer smr && smr.sharedMesh != null)
            {
                smr.BakeMesh(bakeMesh, true);                                  // 含骨架動畫的當下姿態
                local = Sample(bakeMesh.vertices, 300);
                m = Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
            }
            else if (r is MeshRenderer)
            {
                var mf = r.GetComponent<MeshFilter>();
                if (mf == null || mf.sharedMesh == null) continue;
                if (!vertCache.TryGetValue(mf.sharedMesh, out local))
                {
                    local = Sample(mf.sharedMesh.vertices, 300);
                    vertCache[mf.sharedMesh] = local;
                }
                m = r.transform.localToWorldMatrix;
            }
            else continue;

            foreach (var lv in local)
            {
                Vector3 sp = cam.WorldToScreenPoint(m.MultiplyPoint3x4(lv));
                if (sp.z < cam.nearClipPlane) return false;                     // 魚有一部分在鏡頭後方 → 不標
                minX = Mathf.Min(minX, sp.x); maxX = Mathf.Max(maxX, sp.x);
                minY = Mathf.Min(minY, sp.y); maxY = Mathf.Max(maxY, sp.y);
                n++;
            }
        }
        if (n == 0) return false;

        float fullArea = Mathf.Max(1f, (maxX - minX) * (maxY - minY));
        float x1 = Mathf.Clamp(minX, 0, captureWidth), x2 = Mathf.Clamp(maxX, 0, captureWidth);
        float y1 = Mathf.Clamp(minY, 0, captureHeight), y2 = Mathf.Clamp(maxY, 0, captureHeight);
        float bw = x2 - x1, bh = y2 - y1;
        if (bw < minBoxPixels || bh < minBoxPixels) return false;
        if (bw * bh / fullArea < minVisibleRatio) return false;

        cls = (boid.speciesType == "black") ? 0 : 1;
        cx = (x1 + x2) * 0.5f / captureWidth;
        cy = 1f - (y1 + y2) * 0.5f / captureHeight;                           // 左下原點 → 左上原點
        w = bw / captureWidth;
        h = bh / captureHeight;
        return true;
    }

    void OnDestroy()
    {
        if (bakeMesh != null) Destroy(bakeMesh);
        foreach (var t in hiddenTemplates) if (t != null) t.SetActive(true);
        if (cam != null) Destroy(cam.gameObject);
        if (rt != null) rt.Release();
    }
}
