// ===========================================================================
// 檔案 File：SizeEstimator.cs
// 中文：體型估測（虛擬端）：量測側面魚的投影框寬與深度，連同真值送後端算體長體重
// English: Simulated-side size estimator: measures side-view fish box widths and depths and sends them with ground truth to the backend
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using UnityEngine.Networking;
using System.Collections;
using System.Collections.Generic;
using System.Text;
using System.Globalization;

/// <summary>
/// 體型估測（虛擬端，主題核心）— v2
///
/// 對每隻「側面朝向相機」的魚：
///   1. 投影魚模型頂點 → 貼合魚身的框寬（像素）＝ YOLO 偵測框寬的等價量
///   2. 深度：魚到相機沿光軸的距離（Unity 引擎真值）× worldScale → 公尺
///   3. 真實體長：魚模型身長（與游動方向無關）× worldScale → 公分（供 MAE / MAPE 驗證）
///   4. 一批 POST /api/size-estimate；後端用針孔模型 + 異速公式算體長體重並和真值比對
///
/// v2 修正（v1 的 MAPE 高達 90% 以上）：
///   - v1 用 3D 包圍盒 8 角投影，框把魚身「深度方向」也算進去 → 估測體長約大 1.7 倍
///   - v1 真值用世界包圍盒最長軸，魚斜游時會被撐大最多 1.4 倍
///   - v1 正面、斜角的魚也量 → 框寬不等於體長（實務上養殖場也只量側面魚）
///   - v1 沒有尺度換算 → 魚身 65~100 cm、體重上百公斤；v2 加 worldScale（預設 0.32）
///
/// 用法：掛在空物件，指定 captureCamera（Main Camera）與 manager（BoidManager）。
/// </summary>
public class SizeEstimator : MonoBehaviour
{
    [Header("後端")]
    public string backendUrl = "http://localhost:5000";
    [Tooltip("每隔幾秒估一次全池體型")]
    public float estimateInterval = 1.0f;

    [Header("來源")]
    public Camera captureCamera;
    public BoidManager manager;
    [Tooltip("估測用影像寬（像素基準，高度依螢幕比例自動換算）")]
    public int imageWidth = 640;

    [Header("尺度與篩選")]
    [Tooltip("Unity 1 單位 = 幾公尺（0.32 → 魚身約 21~33 cm）")]
    public float worldScale = FishGeom.DefaultWorldScale;
    [Tooltip("（相容舊版）額外體長係數，通常保持 1")]
    public float lengthScale = 1.0f;
    [Tooltip("只量側面魚：游動方向與視線夾角 |cos| 上限（0.42 ≈ 偏離垂直 25° 內）")]
    [Range(0.1f, 1f)] public float sideViewMaxCos = 0.42f;
    [Tooltip("框太小（像素）不量")]
    public float minBoxPx = 12f;
    [Tooltip("側面姿態品質門檻：框高/框寬 的下限與上限。吳郭魚模型正側面約 0.40~0.50；\n超出代表魚上下傾斜、翻身或斜對鏡頭，框寬不等於體長 → 不量")]
    public float sideAspectMin = 0.38f;
    public float sideAspectMax = 0.52f;

    private float timer;
    private bool busy;
    private int failCount;          // 連續失敗次數：只在第 1 次與每 30 次印警告，後端停掉時不會洗版拖慢 Unity
    private int frameCounter;
    private Mesh bake;

    private class SizeSample
    {
        public string species;
        public float bbox_w_px, bbox_h_px, depth_m, length_true_cm;
    }

    void Start()
    {
        if (captureCamera == null) captureCamera = Camera.main;
        if (manager == null) manager = FindObjectOfType<BoidManager>();
    }

    void Update()
    {
        timer += Time.deltaTime;
        if (timer >= estimateInterval && !busy)
        {
            timer = 0f;
            StartCoroutine(EstimateBatch());
        }
    }

    IEnumerator EstimateBatch()
    {
        busy = true;
        try
        {
        var samples = new List<SizeSample>();
        foreach (var m in FindObjectsOfType<BoidManager>())
            foreach (Boid boid in m.allBoids)
                if (boid != null && !boid.isBackground && TryMeasure(boid, out var s)) samples.Add(s);   // 背景魚不列入

        if (samples.Count > 0)
        {
            // Unity fieldOfView 是垂直 FOV → 換算水平 FOV
            float vfov = captureCamera.fieldOfView * Mathf.Deg2Rad;
            float hfov = 2f * Mathf.Atan(Mathf.Tan(vfov / 2f) * captureCamera.aspect) * Mathf.Rad2Deg;
            string json = BuildJson(samples, hfov);
            frameCounter++;
            using (UnityWebRequest req = new UnityWebRequest(backendUrl + "/api/size-estimate", "POST"))
            {
                req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
                req.downloadHandler = new DownloadHandlerBuffer();
                req.SetRequestHeader("Content-Type", "application/json");
                req.timeout = 10;                       // 後端同時在跑 YOLO 時回應較慢，多等一下避免資料遺失
                yield return req.SendWebRequest();
                if (req.result != UnityWebRequest.Result.Success)
                {
                    if (failCount++ % 30 == 0)
                        Debug.LogWarning($"[SizeEstimator] 送出失敗（{samples.Count} 筆，連續第 {failCount} 次）：{req.error}；後端恢復後會自動繼續");
                }
                else failCount = 0;
            }
        }
        }
        finally { busy = false; }       // 發生例外也一定解除 busy，下一輪照常送（不會卡住不再送）
    }

    string F(float v)
    {
        if (float.IsNaN(v) || float.IsInfinity(v)) return "0";
        return v.ToString("0.####", CultureInfo.InvariantCulture);
    }

    string BuildJson(List<SizeSample> samples, float hfov)
    {
        var sb = new StringBuilder();
        sb.Append("{\"frame_id\":").Append(frameCounter)
          .Append(",\"image_w\":").Append(imageWidth)
          .Append(",\"fov_h\":").Append(F(hfov))
          .Append(",\"samples\":[");
        for (int i = 0; i < samples.Count; i++)
        {
            var s = samples[i];
            if (i > 0) sb.Append(',');
            sb.Append("{\"species\":\"").Append(s.species).Append('"')
              .Append(",\"bbox_w_px\":").Append(F(s.bbox_w_px))
              .Append(",\"bbox_h_px\":").Append(F(s.bbox_h_px))
              .Append(",\"depth_m\":").Append(F(s.depth_m))
              .Append(",\"length_true_cm\":").Append(F(s.length_true_cm))
              .Append('}');
        }
        sb.Append("]}");
        return sb.ToString();
    }

    bool TryMeasure(Boid boid, out SizeSample s)
    {
        s = null;
        if (!FishGeom.IsSideView(boid, captureCamera, sideViewMaxCos)) return false;   // 只量側面魚

        float depthUnits = Vector3.Dot(boid.transform.position - captureCamera.transform.position,
                                       captureCamera.transform.forward);
        if (depthUnits < 0.1f) return false;

        if (!FishGeom.ScreenRect(boid, captureCamera, ref bake, out Rect r)) return false;
        // 被畫面切到的魚不量（框寬會變小、低估體長）
        int pw = captureCamera.pixelWidth, ph = captureCamera.pixelHeight;   // 相機實際成像尺寸（可能是 RenderTexture，不一定等於 Game 視窗）
        if (r.xMin < 0 || r.xMax > pw || r.yMin < 0 || r.yMax > ph) return false;

        float k = imageWidth / (float)pw;                             // 相機像素 → 估測影像像素（等比例）
        float bw = r.width * k, bh = r.height * k;
        if (bw < minBoxPx) return false;
        float aspect = bh / bw;
        if (aspect < sideAspectMin || aspect > sideAspectMax) return false;   // 姿態不正（傾斜/翻身）的魚不量

        float lenUnits = FishGeom.WorldLength(boid, ref bake);   // 真值：畫面上實際呈現的魚身長
        if (lenUnits <= 0f) return false;

        s = new SizeSample
        {
            species = boid.speciesType,
            bbox_w_px = bw,
            bbox_h_px = bh,
            depth_m = depthUnits * worldScale,
            length_true_cm = lenUnits * worldScale * lengthScale * 100f
        };
        return true;
    }

    void OnDestroy() { if (bake != null) Destroy(bake); }
}
