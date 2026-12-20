// ===========================================================================
// 檔案 File：BatchExperiment.cs
// 中文：批次實驗控制器：依實驗計畫逐批生成魚群、送出每尾真值、收樣後結束該批
// English: Batch-experiment controller: spawns each planned batch of fish, sends ground truth, samples, then ends the batch
// 執行／位置 Usage：Unity 專案 Assets/Script（Play 後自動建立）
// ===========================================================================
using UnityEngine;
using UnityEngine.Networking;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

/// <summary>
/// 批次實驗控制器（本專題核心：一次估出一整批魚的體型）
///
/// 不用手動掛：場景有 BoidManager 時，Play 後自動建立。
/// 平常不做事，只每 2 秒問後端有沒有指令；在 Dashboard「批次實驗」分頁按「開始」後：
///   1. 依實驗計畫逐批重新生成魚群（每批尾數、平均體長、標準差不同；每尾大小不一、真值已知）
///   2. 把這一批每尾魚的真實體長送後端（POST /api/batch/start）
///   3. 暖機幾秒後，YOLOv8 偵測（YoloDetectionOverlay）與體型估測（SizeEstimator）照常運作，
///      後端自動把估測結果記為這一批的樣本
///   4. 時間到 → POST /api/batch/end → 換下一批；Dashboard 即時顯示「真實 vs 估測」
/// </summary>
public class BatchExperiment : MonoBehaviour
{
    public string backendUrl = "http://localhost:5000";
    public float pollInterval = 2f;
    [Tooltip("AI_Fish_完整系統 資料夾（批次實驗自動開始時，若後端沒開會從這裡啟動）")]
    public string systemFolder = @"D:\AI_Fish_完整系統";
    [Tooltip("Unity 1 單位 = 幾公尺（與 SizeEstimator 相同）")]
    public float worldScale = FishGeom.DefaultWorldScale;

    [System.Serializable] public class BatchCfg { public string name; public int count; public float mean_cm; public float sd_cm; public int rep; }
    [System.Serializable] class Cmd { public string command; public string run_id; public int seconds; public int warmup; public BatchCfg[] plan; }

    bool running, stopRequested;
    public string status = "待命";

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void AutoCreate()
    {
        if (FindObjectOfType<BatchExperiment>() == null && FindObjectOfType<BoidManager>() != null)
            new GameObject("BatchExperiment").AddComponent<BatchExperiment>();
    }

    IEnumerator Start()
    {
        Debug.Log("[批次實驗] 控制器就緒：到 Dashboard「批次實驗」分頁按「開始」");
        var wait = new WaitForSeconds(pollInterval);
        while (true)
        {
            // 也可以不用 Dashboard：在 Script 資料夾放 BATCH_START.flag（內容例：repeats=3;seconds=60）就自動開始；
            // 內容 backend_only=1 → 只在後端沒開時自動啟動後端，不開始實驗
            string flag = System.IO.Path.Combine(Application.dataPath, "Assets/Script/BATCH_START.flag");
            if (!running && System.IO.File.Exists(flag))
            {
                // 後端沒開時，自動用 啟動系統 的方式開後端（只在有 BATCH_START.flag 時才會做）
                using (var ping = UnityWebRequest.Get(backendUrl + "/health"))
                {
                    ping.timeout = 2;
                    yield return ping.SendWebRequest();
                    if (ping.result != UnityWebRequest.Result.Success && System.IO.Directory.Exists(systemFolder))
                    {
                        Debug.Log("[批次實驗] 後端沒開 → 自動啟動 " + systemFolder + "\\2_後端_Backend\\03_flask_backend.py");
                        // 用 run_backend.bat 啟動：後端若意外停止會在 3 秒內自動重新啟動
                        var psi = new System.Diagnostics.ProcessStartInfo("cmd.exe",
                            "/c start \"AI Fish 後端\" cmd /c 2_後端_Backend\\run_backend.bat")
                        { WorkingDirectory = systemFolder, UseShellExecute = true };
                        try { System.Diagnostics.Process.Start(psi); } catch (System.Exception e) { Debug.LogWarning("[批次實驗] 無法啟動後端：" + e.Message); }
                        for (int k = 0; k < 40; k++)       // 最多等 80 秒（第一次載入 YOLO 較慢）
                        {
                            yield return new WaitForSeconds(2f);
                            using (var p2 = UnityWebRequest.Get(backendUrl + "/health"))
                            {
                                p2.timeout = 2;
                                yield return p2.SendWebRequest();
                                if (p2.result == UnityWebRequest.Result.Success) break;
                            }
                        }
                    }
                }
                int reps = 1, secs = 60; bool backendOnly = false;
                try
                {
                    foreach (var kv in System.IO.File.ReadAllText(flag).Split(';'))
                    {
                        var p = kv.Split('=');
                        if (p.Length != 2) continue;
                        if (p[0].Trim() == "repeats") int.TryParse(p[1].Trim(), out reps);
                        if (p[0].Trim() == "seconds") int.TryParse(p[1].Trim(), out secs);
                        if (p[0].Trim() == "backend_only") backendOnly = p[1].Trim() == "1";
                    }
                    System.IO.File.Delete(flag);
                    if (System.IO.File.Exists(flag + ".meta")) System.IO.File.Delete(flag + ".meta");
                }
                catch { }
                if (backendOnly)
                    Debug.Log("[批次實驗] BATCH_START.flag（backend_only=1）→ 只啟動後端，不開始實驗");
                else
                {
                    Debug.Log($"[批次實驗] 偵測到 BATCH_START.flag → 開始（重複 {reps} 次，每批 {secs} 秒）");
                    yield return Post("/api/batch/command", $"{{\"cmd\":\"start\",\"repeats\":{reps},\"seconds\":{secs}}}");
                }
            }

            using (var req = UnityWebRequest.Get(backendUrl + "/api/batch/command"))
            {
                req.timeout = 3;
                yield return req.SendWebRequest();
                if (req.result == UnityWebRequest.Result.Success)
                {
                    Cmd c = null;
                    try { c = JsonUtility.FromJson<Cmd>(req.downloadHandler.text); } catch { }
                    if (c != null && c.command == "start" && !running && c.plan != null && c.plan.Length > 0)
                        StartCoroutine(RunPlan(c));
                    else if (c != null && c.command == "stop" && running)
                        stopRequested = true;
                }
            }
            yield return wait;
        }
    }

    IEnumerator RunPlan(Cmd c)
    {
        running = true; stopRequested = false;
        int secs = c.seconds > 0 ? c.seconds : 60, warm = Mathf.Max(0, c.warmup);
        for (int i = 0; i < c.plan.Length && !stopRequested; i++)
        {
            var b = c.plan[i];
            status = $"第 {i + 1}/{c.plan.Length} 批：{b.name}（第 {(b.rep > 0 ? b.rep : 1)} 輪）";
            Debug.Log($"[批次實驗] {status}（{b.count} 尾，{b.mean_cm:F1} ± {b.sd_cm:F1} cm）");

            // 1) 重新生成魚群：尾數依各 BoidManager 平分
            var mgrs = FindObjectsOfType<BoidManager>();
            int left = b.count;
            for (int m = 0; m < mgrs.Length; m++)
            {
                int n = (m == mgrs.Length - 1) ? left : b.count / mgrs.Length;
                left -= n;
                mgrs[m].Respawn(n, b.mean_cm, b.sd_cm);
            }
            yield return null; yield return null;            // 等兩幀讓舊魚刪除、新魚就位

            // 2) 送這一批每尾魚的真值
            string json = BuildStartJson(c.run_id, i + 1, c.plan.Length, b, warm, mgrs);
            yield return Post("/api/batch/start", json);

            // 3) 等暖機 + 收樣本時間（每秒檢查是否被停止）
            for (int t = 0; t < warm + secs && !stopRequested; t++)
                yield return new WaitForSeconds(1f);

            // 4) 結束這一批
            yield return Post("/api/batch/end", "{}");
        }
        status = stopRequested ? "已停止" : "完成";
        Debug.Log($"[批次實驗] {status}");
        running = false;
    }

    string BuildStartJson(string runId, int idx, int total, BatchCfg b, int warm, BoidManager[] mgrs)
    {
        var ci = CultureInfo.InvariantCulture;
        var sb = new StringBuilder();
        sb.Append("{\"run_id\":\"").Append(runId).Append("\",\"idx\":").Append(idx).Append(",\"total\":").Append(total)
          .Append(",\"name\":\"").Append(b.name).Append("\",\"mean_cm\":").Append(b.mean_cm.ToString("0.###", ci))
          .Append(",\"sd_cm\":").Append(b.sd_cm.ToString("0.###", ci)).Append(",\"warmup\":").Append(warm)
          .Append(",\"rep\":").Append(b.rep > 0 ? b.rep : 1)
          .Append(",\"fish\":[");
        bool first = true;
        Mesh tmp = null;
        foreach (var m in mgrs)
            foreach (var boid in m.allBoids)
            {
                if (boid == null || boid.isBackground) continue;     // 背景魚不列入這一批的真值
                float len = FishGeom.WorldLength(boid, ref tmp) * worldScale * 100f;
                if (len <= 0f) continue;
                if (!first) sb.Append(',');
                first = false;
                sb.Append("{\"species\":\"").Append(boid.speciesType).Append("\",\"true_cm\":")
                  .Append(len.ToString("0.##", ci)).Append('}');
            }
        if (tmp != null) Destroy(tmp);
        return sb.Append("]}").ToString();
    }

    IEnumerator Post(string path, string json)
    {
        using (var req = new UnityWebRequest(backendUrl + path, "POST"))
        {
            req.uploadHandler = new UploadHandlerRaw(Encoding.UTF8.GetBytes(json));
            req.downloadHandler = new DownloadHandlerBuffer();
            req.SetRequestHeader("Content-Type", "application/json");
            req.timeout = 5;
            yield return req.SendWebRequest();
            if (req.result != UnityWebRequest.Result.Success)
                Debug.LogWarning($"[批次實驗] {path} 失敗：{req.error}");
        }
    }

    void OnGUI()
    {
        if (!running) return;
        GUI.Label(new Rect(10, Screen.height - 28, 600, 24), "批次實驗　" + status);
    }
}
