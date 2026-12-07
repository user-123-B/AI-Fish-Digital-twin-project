// ===========================================================================
// 檔案 File：BoidManager.cs
// 中文：魚群管理：生成黑／紅吳郭魚、體型隨機分布；批次實驗換魚群時保留背景魚
// English: Fish-school manager: spawns black/red tilapia with random sizes; keeps background fish when a new batch is spawned
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections.Generic;

public class BoidManager : MonoBehaviour
{
    // =====================================================
    // 模擬情境設定 (顯示用，不影響模擬行為)
    // =====================================================
    [Header("模擬魚種：台灣鯛 (Tilapia)")]
    [Header("黑魚對應魚種")]
    public string blackFishSpecies = "尼羅吳郭魚 (Oreochromis niloticus)";
    [Header("紅魚對應魚種")]
    public string redFishSpecies = "台灣鯛改良種 (Taiwan Tilapia)";

    [Header("養殖池參考參數")]
    [Header("吳郭魚池深度 1.5–3 m")]
    public float poolDepth = 2.5f;
    [Header("吳郭魚最適水溫 26–30°C")]
    public float optimalTemp = 28f;
    [Header("吳郭魚常見養殖密度 15–25 尾/m³")]
    public float densityPerM3 = 15f;



    [Header("Prefabs")]
    public GameObject blackFishPrefab;   // ★ 拖 fish02（黑魚）進來
    public GameObject redFishPrefab;   // ★ 拖 fish03（紅魚）進來

    [Header("數量")]
    public int numberOfBoids = 50;       // 總數（會自動黑白各半）

    [Header("體型分布（批次實驗：每尾魚大小不同，真值已知）")]
    [Tooltip("開啟：每尾魚依常態分布隨機大小（平均 ± 標準差，限制在各魚種正常範圍內）。\n關閉：維持模型原始大小（舊行為）")]
    public bool randomSize = false;
    public float sizeMeanCm = 26f;
    public float sizeSdCm = 3f;
    [Tooltip("Unity 1 單位 = 幾公尺（與 SizeEstimator 相同）")]
    public float worldScale = FishGeom.DefaultWorldScale;

    [Header("Flocking Weights")]
    [Range(0f, 5f)] public float separationWeight = 2.5f;   // 分離
    [Range(0f, 5f)] public float alignmentWeight = 0.5f;    // 對齊
    [Range(0f, 5f)] public float cohesionWeight = 2.0f;     // 內聚
    [Range(0f, 5f)] public float obstacleAvoidanceWeight = 2.0f; // 避障
    [Range(0f, 5f)] public float boundsWeight = 2.0f;       // 邊界控制
    [Range(0f, 5f)] public float wanderWeight = 0.3f;       // 隨機游動
    public float maxSpeed = 1.8f;

    [Header("Environment Bounds")]
    public Vector3 boundsMin = new Vector3(-15, 0, -15);
    public Vector3 boundsMax = new Vector3(15, 5, 15);

    // 改為 public，未來 AI 分析層(YOLO/CNN)需要抓取所有魚的資料會比較方便
    public List<Boid> allBoids = new List<Boid>();

    [Header("批次實驗：保留背景魚")]
    [Tooltip("開啟：批次實驗換魚群時，場景原本的魚留下來當「背景魚」繼續游（畫面不會變少），\n只有新生成的這一批魚列入真值與統計。關閉：舊行為（清空後只留這一批）")]
    public bool keepBackgroundFish = true;
    [Tooltip("每個 BoidManager 最多保留幾尾背景魚（避免魚太多拖慢畫面）")]
    public int maxBackgroundFish = 60;
    bool batchSpawned;          // 是否已進入批次實驗（第一次換魚群時，原本的魚轉為背景魚）
    static bool captureStarted;   // 場景有兩個 BoidManager 時只掛一次擷取器

    void Start()
    {
        EnsureTemplates();
        SpawnBoids();

        // 合成資料集擷取：專案根目錄有 CAPTURE_DATASET.flag 時自動掛上 YoloDatasetCapture
        string capFlag = System.IO.Path.Combine(Application.dataPath, "../CAPTURE_DATASET.flag");
        if (System.IO.File.Exists(capFlag) && !captureStarted)
        {
            captureStarted = true;
            var cap = gameObject.AddComponent<YoloDatasetCapture>();
            cap.manager = this;
            Debug.Log("[DatasetCapture] (BoidManager) 偵測到 CAPTURE_DATASET.flag → 開始擷取合成資料集");
        }

        float pondVolume = (boundsMax.x - boundsMin.x)
                     * (boundsMax.z - boundsMin.z)
                     * poolDepth;
        float actualDensity = numberOfBoids / pondVolume;
        Debug.Log($"[Setup] 模擬密度: {actualDensity:F2} 尾/m³ (產業參考: {densityPerM3} 尾/m³)");
    }

    void SpawnBoids()
    {
        if (blackFishPrefab == null || redFishPrefab == null)
        {
            Debug.LogError("請在 BoidManager 指定 blackFishPrefab(fish02) 與 whiteFishPrefab(fish03)！");
            return;
        }

        for (int i = 0; i < numberOfBoids; i++)
        {
            // 偶數→黑魚(fish02)，奇數→白魚(fish03)，保證各半
            bool isBlack = (i % 2 == 0);
            GameObject prefab = isBlack ? (blackTpl != null ? blackTpl : blackFishPrefab) : (redTpl != null ? redTpl : redFishPrefab);

            // 在 bounds 範圍內隨機生成 3D 座標
            Vector3 spawnPosition = new Vector3(
                Random.Range(boundsMin.x, boundsMax.x),
                Random.Range(boundsMin.y, boundsMax.y),
                Random.Range(boundsMin.z, boundsMax.z)
            );

            GameObject boidGO = Instantiate(prefab, spawnPosition, Quaternion.identity);
            if (!boidGO.activeSelf) boidGO.SetActive(true);      // 範本是隱藏的，生成後要打開

            Boid boid = boidGO.GetComponent<Boid>();

            if (boid != null)
            {
                boid.SetManager(this);
                if (randomSize) ApplySize(boid, SampleLengthCm(isBlack));

                // 依生成的 prefab 指派魚種
                boid.speciesType = isBlack ? "black" : "red";

                // 改名方便除錯，Hierarchy 一眼看出黑白（批次實驗的魚加上 Batch_ 前綴，和背景魚區分）
                boidGO.name = (batchSpawned ? "Batch_" : "") + (isBlack ? $"Fish_Black_{i}" : $"Fish_Red_{i}");

                allBoids.Add(boid);
            }
            else
            {
                Debug.LogError($"{prefab.name} 沒有掛 Boid.cs !");
            }
        }
    }

    // 取得鄰居魚（感知範圍）- 效能優化版
    public List<Boid> GetNeighbors(Boid boid, float radius)
    {
        List<Boid> neighbors = new List<Boid>();
        float radiusSqr = radius * radius;
        Vector3 currentPos = boid.transform.position;

        foreach (Boid other in allBoids)
        {
            if (other == boid) continue;

            Vector3 offset = currentPos - other.transform.position;
            float sqrDist = offset.sqrMagnitude;

            if (sqrDist < radiusSqr)
            {
                neighbors.Add(other);
            }
        }

        return neighbors;
    }

    void OnDrawGizmos()
    {
        Gizmos.color = Color.green;
        Gizmos.DrawWireCube(
            (boundsMin + boundsMax) / 2,
            boundsMax - boundsMin
        );
    }

    // ================================================================ 批次實驗
    /// <summary>依魚種正常範圍抽一個體長（常態分布，Box-Muller）</summary>
    float SampleLengthCm(bool isBlack)
    {
        float u1 = Mathf.Max(1e-6f, Random.value), u2 = Random.value;
        float z = Mathf.Sqrt(-2f * Mathf.Log(u1)) * Mathf.Cos(2f * Mathf.PI * u2);
        float lo = isBlack ? 13f : 14f, hi = isBlack ? 40f : 35f;   // 與後端 size_estimator 的正常範圍一致
        return Mathf.Clamp(sizeMeanCm + z * sizeSdCm, lo, hi);
    }

    /// <summary>把魚縮放到指定體長（公分）：依目前模型實際身長等比例縮放</summary>
    void ApplySize(Boid boid, float lengthCm)
    {
        Mesh tmp = null;
        float cur = FishGeom.WorldLength(boid, ref tmp);
        if (tmp != null) Destroy(tmp);
        if (cur <= 0f) cur = FishGeom.ModelLength(boid);
        if (cur <= 0f) return;
        float target = lengthCm / 100f / Mathf.Max(1e-4f, worldScale);
        boid.transform.localScale *= target / cur;
    }

    // 魚的「範本」：Inspector 指定的 fish02 / fish03 若是場景物件（不是 Prefab 檔），
    // 重新生成魚群時可能被一起刪掉 → 一開始先複製一份隱藏的範本，之後都從範本生成。
    GameObject blackTpl, redTpl;
    void EnsureTemplates()
    {
        if (blackTpl == null && blackFishPrefab != null) blackTpl = MakeTemplate(blackFishPrefab);
        if (redTpl == null && redFishPrefab != null) redTpl = MakeTemplate(redFishPrefab);
    }
    GameObject MakeTemplate(GameObject src)
    {
        if (!src.scene.IsValid()) return src;                 // 真正的 Prefab 檔：直接用
        bool was = src.activeSelf;
        src.SetActive(false);                                  // 先關掉再複製，範本不會執行 Boid 的 Start/Update
        GameObject t = Instantiate(src);
        src.SetActive(was);
        t.name = src.name + "_範本";
        t.hideFlags = HideFlags.HideInHierarchy;
        return t;
    }

    /// <summary>批次實驗：換上新的一批魚（依尾數與體型分布生成）。
    /// keepBackgroundFish 開啟時，場景原本的魚留下來當背景魚（畫面魚數不會變少），只刪上一批的實驗魚；
    /// 背景魚照常被偵測、顯示，但不列入這一批的真值與統計（BatchExperiment、SizeEstimator、YoloDetectionOverlay 會排除）。</summary>
    public void Respawn(int count, float meanCm, float sdCm)
    {
        EnsureTemplates();
        var keep = new List<Boid>();
        foreach (var b in allBoids)
        {
            if (b == null) continue;
            GameObject g = b.gameObject;
            // 場景原本那兩尾（fish02/fish03，同時被當成生成範本）不能刪，只隱藏，避免干擾實驗（沒有真值）
            if (g == blackFishPrefab || g == redFishPrefab) { g.SetActive(false); continue; }
            if (g == blackTpl || g == redTpl) continue;
            bool background = keepBackgroundFish && (b.isBackground || !batchSpawned) && keep.Count < maxBackgroundFish;
            if (background) { b.isBackground = true; keep.Add(b); continue; }
            Destroy(g);
        }
        allBoids.Clear();
        allBoids.AddRange(keep);
        batchSpawned = true;
        numberOfBoids = Mathf.Max(0, count);
        randomSize = true; sizeMeanCm = meanCm; sizeSdCm = sdCm;
        SpawnBoids();               // 新的一批魚接在背景魚後面（isBackground = false）
    }

    // 新增 ResetBoids 方法
    public void ResetBoids()
    {
        // 這裡根據您的需求重設 Boid 狀態
        // 例如清除現有 Boid 並重新產生
        // allBoids.Clear();
        // SpawnBoids();
    }
}