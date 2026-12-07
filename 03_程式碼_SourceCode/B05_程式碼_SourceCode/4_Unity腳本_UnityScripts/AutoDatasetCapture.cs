// ===========================================================================
// 檔案 File：AutoDatasetCapture.cs
// 中文：自動掛上合成資料擷取器：專案根目錄有 CAPTURE_DATASET.flag 時，按 Play 自動擷取訓練資料
// English: Auto-attaches the dataset capturer when CAPTURE_DATASET.flag exists in the Unity project root
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.IO;

/// <summary>
/// 自動掛上合成資料擷取器：專案根目錄有 CAPTURE_DATASET.flag 時，按 Play 就自動開始擷取。
/// 不用改場景；擷取完把 flag 刪掉即可恢復正常 Play。
/// </summary>
public static class AutoDatasetCapture
{
    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void Init()
    {
        string flag = Path.GetFullPath(Path.Combine(Application.dataPath, "../CAPTURE_DATASET.flag"));
        if (!File.Exists(flag)) return;
        if (Object.FindObjectOfType<YoloDatasetCapture>() != null) return;
        var go = new GameObject("AutoDatasetCapture");
        var cap = go.AddComponent<YoloDatasetCapture>();
        int n;
        if (int.TryParse(File.ReadAllText(flag).Trim(), out n) && n > 0) cap.targetFrames = n;
        Debug.Log("[AutoDatasetCapture] 偵測到 CAPTURE_DATASET.flag → 自動擷取合成資料集");
    }
}
